"""The agent's tools. All of them are read-only and only reach two public APIs:
GitHub (n8n-io/n8n) and the n8n community forum.

Each tool returns a JSON string. Anything that comes back from GitHub or the
forum is data written by strangers, so the system prompt tells Claude never
to follow instructions found in it, and no tool can write anywhere.
"""
import html
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

REPO = "n8n-io/n8n"
FORUM = "https://community.n8n.io"
UA = "n8n-builder-pain-radar-agent"


# --- HTTP -----------------------------------------------------------------
def _ssl_context():
    """python.org builds on macOS ship without CA certificates; fall back to the system bundle."""
    ctx = ssl.create_default_context()
    if not ctx.cert_store_stats().get("x509_ca") and os.path.exists("/etc/ssl/cert.pem"):
        ctx.load_verify_locations("/etc/ssl/cert.pem")
    return ctx


_SSL = _ssl_context()


class ToolError(Exception):
    """A failure Claude should see and work around (rate limit, 404, bad input)."""


def http_get_json(url: str, timeout: float = 20) -> dict | list:
    headers = {"User-Agent": UA, "Accept": "application/json"}
    if url.startswith("https://api.github.com/"):
        headers["Accept"] = "application/vnd.github+json"
        if os.environ.get("GITHUB_TOKEN"):
            headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            raise ToolError(f"rate limited by {urllib.parse.urlparse(url).netloc} (HTTP {e.code}); "
                            "carry on without this result")
        if e.code == 404:
            raise ToolError("not found (404)")
        raise ToolError(f"HTTP {e.code}")
    except (urllib.error.URLError, TimeoutError) as e:
        raise ToolError(f"network error: {e}")


# Tests swap this for a fake.
fetch_json = http_get_json


def _text(s: str | None, limit: int) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = re.sub(r"\s+", " ", html.unescape(s)).strip()
    return s if len(s) <= limit else s[:limit] + " …"


# --- tools ----------------------------------------------------------------
def search_github_issues(query: str, state: str) -> dict:
    """Possible duplicates: GitHub issue search in n8n-io/n8n."""
    query = query.strip()
    if not query:
        raise ToolError("query is empty")
    q = f"repo:{REPO} is:issue {query}" + ("" if state == "all" else f" is:{state}")
    url = "https://api.github.com/search/issues?" + urllib.parse.urlencode({"q": q, "per_page": 6})
    j = fetch_json(url)
    return {
        "total_count": j.get("total_count", 0),
        "results": [{
            "number": it["number"], "title": it["title"], "state": it["state"],
            "created_at": it.get("created_at", "")[:10], "comments": it.get("comments", 0),
            "labels": [l["name"] for l in it.get("labels", [])], "url": it["html_url"],
        } for it in j.get("items", [])],
    }


def get_github_issue(number: int) -> dict:
    """One issue in n8n-io/n8n with its first comments."""
    if not isinstance(number, int) or number <= 0:
        raise ToolError("number must be a positive integer")
    j = fetch_json(f"https://api.github.com/repos/{REPO}/issues/{number}")
    out = {
        "number": number, "title": j["title"], "state": j["state"], "state_reason": j.get("state_reason"),
        "created_at": j.get("created_at", "")[:10], "labels": [l["name"] for l in j.get("labels", [])],
        "body": _text(j.get("body"), 2500), "comments_count": j.get("comments", 0), "url": j["html_url"],
    }
    if out["comments_count"]:
        try:
            comments = fetch_json(f"https://api.github.com/repos/{REPO}/issues/{number}/comments?per_page=4")
            out["first_comments"] = [{"author_association": c.get("author_association"),
                                      "body": _text(c.get("body"), 500)} for c in comments]
        except ToolError as e:
            out["first_comments_error"] = str(e)
    return out


def read_forum_thread(url: str) -> dict:
    """A community.n8n.io topic: first post, a few replies, and whether it has a solution."""
    p = urllib.parse.urlparse(url.strip())
    if p.scheme != "https" or p.netloc != "community.n8n.io" or not p.path.startswith("/t/"):
        raise ToolError("only https://community.n8n.io/t/... topic URLs are allowed")
    j = fetch_json(f"{FORUM}{p.path.rstrip('/')}.json")
    posts = j.get("post_stream", {}).get("posts", [])
    first = posts[0] if posts else {}
    return {
        "title": j.get("title"), "created_at": (j.get("created_at") or "")[:10],
        "last_posted_at": (j.get("last_posted_at") or "")[:10], "reply_count": j.get("reply_count", 0),
        "tags": [t if isinstance(t, str) else t.get("name", "") for t in j.get("tags", [])],
        "has_accepted_answer": bool(j.get("accepted_answer")) or any(x.get("accepted_answer") for x in posts),
        "first_post": _text(first.get("cooked"), 3000),
        "replies": [{"by_staff": bool(x.get("staff") or x.get("moderator") or x.get("admin")),
                     "accepted_answer": bool(x.get("accepted_answer")), "text": _text(x.get("cooked"), 600)}
                    for x in posts[1:6]],
    }


_releases_cache: tuple[float, list] | None = None
_TAG = re.compile(r"^n8n@(\d+)\.(\d+)\.(\d+)$")


def _releases() -> list:
    """Recent real releases, newest first. n8n also has moving tags (v2, stable, beta); skip those."""
    global _releases_cache
    if _releases_cache and time.time() - _releases_cache[0] < 3600:
        return _releases_cache[1]
    rel = [r for r in fetch_json(f"https://api.github.com/repos/{REPO}/releases?per_page=100")
           if not r.get("draft") and _TAG.match(r.get("tag_name", ""))]
    _releases_cache = (time.time(), rel)
    return rel


def _vt(v: str) -> tuple[int, ...] | None:
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)$", v.strip())
    return tuple(int(x) for x in m.groups()) if m else None


def check_n8n_releases(version: str, keywords: list[str]) -> dict:
    """Where the reporter's version sits among recent releases, and release-note lines that mention the keywords.

    n8n ships several release lines at once (for example 3.x, 2.50.x and 1.123.x), so "behind" is judged
    both against the newest stable release and against the newest patch on the reporter's own line.
    """
    rel = _releases()
    stable = sorted((r for r in rel if not r.get("prerelease")), key=lambda r: _vt(r["tag_name"][4:]), reverse=True)
    out: dict = {"releases_checked": len(rel)}
    if stable:
        out["latest_stable"] = {"version": stable[0]["tag_name"][4:], "published": stable[0]["published_at"][:10]}
    v = _vt(version)
    if version.strip() and not v:
        out["reported_version"] = {"version": version, "note": "not a version number like 1.2.3"}
    elif v:
        same_line = [r for r in stable if _vt(r["tag_name"][4:])[:2] == v[:2]]
        info = {"version": ".".join(map(str, v)),
                "behind_latest_stable": bool(stable) and v < _vt(stable[0]["tag_name"][4:])}
        if same_line:
            info["latest_patch_on_same_line"] = same_line[0]["tag_name"][4:]
            info["patches_behind_on_same_line"] = sum(_vt(r["tag_name"][4:]) > v for r in same_line)
        else:
            info["note"] = f"its release line is not among the last {len(rel)} releases (probably old)"
        out["reported_version"] = info
    kws = [k.lower() for k in keywords if k.strip()][:5]
    if kws:
        hits = []
        for r in rel:
            for line in (r.get("body") or "").splitlines():
                if any(k in line.lower() for k in kws) and len(hits) < 12:
                    hits.append({"version": r["tag_name"][4:], "published": r["published_at"][:10],
                                 "line": _text(re.sub(r"\(\[[0-9a-f]{7}\]\([^)]*\)\)", "", line), 240)})
        out["release_note_matches"] = hits
    return out


# --- schemas for Claude ---------------------------------------------------
SUBMIT = "submit_triage"

TOOLS = [
    {
        "name": "search_github_issues",
        "description": ("Search issues in the n8n-io/n8n GitHub repo, to find duplicates or earlier reports of "
                        "the same problem. Use 2-6 distinctive words (node name, error message), not the whole "
                        "title. Returns up to 6 issues with number, title, state and labels."),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search words, e.g. 'Google Drive 403 shared drive'"},
                "state": {"type": "string", "enum": ["open", "closed", "all"]},
            },
            "required": ["query", "state"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_github_issue",
        "description": ("Read one issue in n8n-io/n8n by number: body, state, labels and its first comments. "
                        "Use it to confirm a likely duplicate before you name it."),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"number": {"type": "integer"}},
            "required": ["number"],
            "additionalProperties": False,
        },
    },
    {
        "name": "read_forum_thread",
        "description": ("Read a topic on community.n8n.io: the first post, up to five replies, and whether a "
                        "reply was accepted as the solution. Use it for forum posts, and for forum links found "
                        "in a GitHub issue."),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"url": {"type": "string", "description": "https://community.n8n.io/t/..."}},
            "required": ["url"],
            "additionalProperties": False,
        },
    },
    {
        "name": "check_n8n_releases",
        "description": ("Check recent n8n releases: the latest stable version, how far behind the reporter's "
                        "version is, and release-note lines that mention your keywords (for example a node name), "
                        "which can show the problem is already fixed. Pass an empty version if the post gives none."),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "version": {"type": "string", "description": "e.g. '1.112.3', or '' if unknown"},
                "keywords": {"type": "array", "items": {"type": "string"}, "description": "1-5 words, may be empty"},
            },
            "required": ["version", "keywords"],
            "additionalProperties": False,
        },
    },
    {
        "name": SUBMIT,
        "description": "Submit the final triage. Call this exactly once, when you are done investigating.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "is_complaint": {"type": "boolean"},
                "category": {"type": "string",
                             "enum": ["bug", "feature_request", "docs_gap", "question", "praise", "other"]},
                "severity": {"type": "string", "enum": ["S1", "S2", "S3", "S4"]},
                "affected_area": {"type": "string"},
                "enterprise_relevant": {"type": "boolean"},
                "summary": {"type": "string"},
                "user_impact": {"type": "string"},
                "repro_quality": {"type": "string", "enum": ["good", "partial", "none"]},
                "needs_fix": {"type": "boolean"},
                "fix_hypothesis": {"type": "string"},
                "suggested_labels": {"type": "array", "items": {"type": "string"}},
                "duplicate_of": {"type": "string",
                                 "description": "URL of the issue this duplicates, or '' if none confirmed"},
                "already_fixed_in": {"type": "string",
                                     "description": "n8n version whose release notes fix this, or ''"},
                "reasoning": {"type": "string",
                              "description": "2-4 sentences: why this category and severity, citing what the tools showed"},
                "evidence": {"type": "array", "items": {"type": "string"},
                             "description": "Short facts from tool results you relied on, each with its URL or version"},
            },
            "required": ["is_complaint", "category", "severity", "affected_area", "enterprise_relevant", "summary",
                         "user_impact", "repro_quality", "needs_fix", "fix_hypothesis", "suggested_labels",
                         "duplicate_of", "already_fixed_in", "reasoning", "evidence"],
            "additionalProperties": False,
        },
    },
]

_IMPL = {
    "search_github_issues": lambda a: search_github_issues(a["query"], a["state"]),
    "get_github_issue": lambda a: get_github_issue(a["number"]),
    "read_forum_thread": lambda a: read_forum_thread(a["url"]),
    "check_n8n_releases": lambda a: check_n8n_releases(a["version"], a["keywords"]),
}


def run_tool(name: str, args: dict) -> str:
    """Run a research tool and return its JSON text. Raises ToolError for failures Claude should see."""
    if name not in _IMPL:
        raise ToolError(f"unknown tool {name}")
    try:
        result = _IMPL[name](args)
    except KeyError as e:
        raise ToolError(f"missing argument {e}")
    text = json.dumps(result, ensure_ascii=False)
    if len(text) > config.MAX_TOOL_CHARS:
        text = text[: config.MAX_TOOL_CHARS] + ' …"[truncated]"'
    return text
