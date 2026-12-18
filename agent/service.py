"""HTTP service that n8n calls from an HTTP Request node.

n8n keeps what it is good at: the schedule, retries, error alerts, storage and
the dashboard. This service does one thing per request: triage one post, and
draft a fix plan when the post is a serious bug.

    uvicorn agent.service:app --host 127.0.0.1 --port 8787

POST /triage  {"url": "...", "title": "...", "body": "...", "source": "...", "labels": [...]}
              Only "url" is required; the post is fetched if title/body are missing.
GET  /healthz
"""
import hmac
import logging

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config
from .fix_plan import fix_plan, wants_fix_plan
from .posts import fetch_post
from .triage import TriageFailed, triage_post

logging.basicConfig(level=logging.INFO, format="%(message)s")
app = FastAPI(title="n8n builder pain radar: triage agent", version="0.1.0")


class Post(BaseModel):
    url: str
    title: str | None = None
    body: str | None = None
    source: str | None = None
    labels: list[str] = Field(default_factory=list)
    fix_plan: bool = True


def check_token(authorization: str | None = Header(default=None)):
    if not config.SERVICE_TOKEN:
        return  # no token set: only safe when listening on 127.0.0.1
    if not authorization or not hmac.compare_digest(authorization, f"Bearer {config.SERVICE_TOKEN}"):
        raise HTTPException(status_code=401, detail="missing or wrong bearer token")


@app.get("/healthz")
def healthz():
    return {"ok": True, "model": config.AGENT_MODEL}


@app.post("/triage", dependencies=[Depends(check_token)])
def triage(req: Post):
    post = req.model_dump(exclude={"fix_plan"})
    if not post.get("title"):
        try:
            post = {**fetch_post(req.url), **{k: v for k, v in post.items() if v}}
        except Exception as e:
            raise HTTPException(status_code=422, detail=f"could not load the post: {e}")
    try:
        out = triage_post(post)
    except TriageFailed as e:
        # 502 so n8n's retry-on-fail and error workflow treat it as a failed call; the trace says why.
        return JSONResponse(status_code=502, content={"error": str(e), "trace": e.trace})
    out["fix_plan"] = None
    if req.fix_plan and wants_fix_plan(out["triage"]):
        try:
            out["fix_plan"] = fix_plan(post, out["triage"])
        except Exception as e:  # the triage is still useful without a plan
            out["fix_plan"] = {"failed": True, "error": str(e)[:300]}
    return out
