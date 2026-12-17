"""Fix plan for serious bugs: one structured-output call, no tools.

It takes the agent's triage, including the evidence it gathered, so the plan
can build on a duplicate or a release note instead of guessing from scratch.
"""
import json
import time

from . import config, llm
from .tracing import Tracer

SCHEMA = {
    "type": "object",
    "properties": {
        "root_cause_hypothesis": {"type": "string"},
        "likely_files": {"type": "array", "items": {"type": "string"}},
        "fix_steps": {"type": "array", "items": {"type": "string"}},
        "test_plan": {"type": "array", "items": {"type": "string"}},
        "risk": {"type": "string", "enum": ["low", "medium", "high"]},
        "claude_code_prompt": {"type": "string"},
        "reply_draft": {"type": "string"},
    },
    "required": ["root_cause_hypothesis", "likely_files", "fix_steps", "test_plan", "risk",
                 "claude_code_prompt", "reply_draft"],
    "additionalProperties": False,
}


def wants_fix_plan(triage: dict) -> bool:
    """Same rule as the n8n flow: S1/S2 product bugs only."""
    return triage.get("category") == "bug" and triage.get("severity") in ("S1", "S2") and bool(triage.get("needs_fix"))


def fix_plan(post: dict, triage: dict, model: str | None = None, write_trace: bool = True) -> dict:
    model = model or config.FIX_MODEL
    tracer = Tracer("fix_plan", post.get("url", ""), write=write_trace)
    user = (f"<bug>\nIssue: {post.get('title', '')}\nURL: {post.get('url', '')}\n\n{post.get('body') or ''}\n</bug>\n\n"
            f"<triage>\n{json.dumps(triage, ensure_ascii=False, indent=1)}\n</triage>")
    t0 = time.perf_counter()
    resp = llm.create(model, effort="high", max_tokens=16000, system=config.prompt("fix-plan-system.txt"),
                      messages=[{"role": "user", "content": user}],
                      output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
    tracer.model_call(1, resp.model, resp.usage, (time.perf_counter() - t0) * 1000, resp.stop_reason, [])
    if resp.stop_reason == "refusal":
        tracer.summary("refusal")
        raise RuntimeError("Claude declined to draft a fix plan")
    text = next(b.text for b in resp.content if b.type == "text")
    plan = json.loads(text)
    plan["claude_command"] = ("cd n8n && git switch -c fix/radar && claude "
                              + json.dumps(f"Fix GitHub issue {post.get('url', '')}\n\n{plan['claude_code_prompt']}"))
    plan["_trace"] = tracer.summary("ok", model=model)
    return plan
