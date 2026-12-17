"""Load a post (GitHub issue or forum topic) into the shape the agent takes."""
import re
import urllib.parse

from . import tools


def fetch_post(url: str) -> dict:
    p = urllib.parse.urlparse(url)
    m = re.match(r"^/n8n-io/n8n/issues/(\d+)", p.path)
    if p.netloc == "github.com" and m:
        j = tools.fetch_json(f"https://api.github.com/repos/n8n-io/n8n/issues/{m.group(1)}")
        return {"source": "GitHub issue", "url": url, "title": j["title"], "body": (j.get("body") or "")[:4000],
                "labels": [l["name"] for l in j.get("labels", [])]}
    if p.netloc == "community.n8n.io" and p.path.startswith("/t/"):
        j = tools.fetch_json(f"https://community.n8n.io{p.path.rstrip('/')}.json")
        first = (j.get("post_stream", {}).get("posts") or [{}])[0]
        return {"source": "Forum", "url": url, "title": j.get("title", ""),
                "body": tools._text(first.get("cooked"), 4000),
                "labels": [t if isinstance(t, str) else t.get("name", "") for t in j.get("tags", [])]}
    raise ValueError("give a github.com/n8n-io/n8n/issues/N or community.n8n.io/t/... URL")
