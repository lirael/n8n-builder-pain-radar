"""The read-only tools, against canned API answers."""
import io
import json
import urllib.error

import pytest

from agent import config, tools

RELEASES = [  # shaped like the real n8n-io/n8n releases, moving tags included
    {"tag_name": "stable", "published_at": "2026-12-17T10:00:00Z", "prerelease": False, "body": "moving tag"},
    {"tag_name": "n8n@3.7.2", "published_at": "2026-12-17T10:00:00Z", "prerelease": True,
     "body": "* **Google Drive Node:** Fix upload to shared drives ([a9c1ae2](https://github.com/x))"},
    {"tag_name": "n8n@3.6.6", "published_at": "2026-12-17T09:00:00Z", "prerelease": False, "body": "Editor fixes"},
    {"tag_name": "n8n@2.50.15", "published_at": "2026-12-17T08:00:00Z", "prerelease": False, "body": "Slack fix"},
    {"tag_name": "n8n@2.50.13", "published_at": "2026-12-16T08:00:00Z", "prerelease": False, "body": "Other"},
]


@pytest.fixture(autouse=True)
def _no_release_cache(monkeypatch):
    monkeypatch.setattr(tools, "_releases_cache", None)


def test_releases_version_position_and_keywords(monkeypatch):
    monkeypatch.setattr(tools, "fetch_json", lambda url: RELEASES)
    out = tools.check_n8n_releases("2.50.13", ["google drive"])
    assert out["releases_checked"] == 4  # the moving "stable" tag is skipped
    assert out["latest_stable"]["version"] == "3.6.6"
    assert out["reported_version"] == {"version": "2.50.13", "behind_latest_stable": True,
                                       "latest_patch_on_same_line": "2.50.15", "patches_behind_on_same_line": 1}
    hit = out["release_note_matches"][0]
    assert hit["version"] == "3.7.2" and "a9c1ae2" not in hit["line"]


def test_old_or_odd_versions(monkeypatch):
    monkeypatch.setattr(tools, "fetch_json", lambda url: RELEASES)
    assert "probably old" in tools.check_n8n_releases("1.20.0", [])["reported_version"]["note"]
    assert "not a version" in tools.check_n8n_releases("latest", [])["reported_version"]["note"]


def test_forum_tool_only_reads_the_n8n_forum():
    for url in ["https://evil.example/t/x", "http://community.n8n.io/t/x", "https://community.n8n.io/admin"]:
        with pytest.raises(tools.ToolError):
            tools.read_forum_thread(url)


def test_forum_thread_shape(monkeypatch):
    seen = []
    topic = {"title": "Drive fails", "reply_count": 1, "tags": ["google-drive"],
             "post_stream": {"posts": [{"cooked": "<p>It &amp; fails</p>"},
                                       {"cooked": "<p>Use the HTTP node</p>", "staff": True, "accepted_answer": True}]}}
    monkeypatch.setattr(tools, "fetch_json", lambda url: seen.append(url) or topic)
    out = tools.read_forum_thread("https://community.n8n.io/t/drive-fails/123/")
    assert seen == ["https://community.n8n.io/t/drive-fails/123.json"]
    assert out["first_post"] == "It & fails"
    assert out["has_accepted_answer"] and out["replies"][0]["by_staff"]


def test_rate_limit_becomes_a_tool_error(monkeypatch):
    def raise_403(*a, **k):
        raise urllib.error.HTTPError("https://api.github.com/x", 403, "rate", {}, io.BytesIO(b""))

    monkeypatch.setattr(tools.urllib.request, "urlopen", raise_403)
    with pytest.raises(tools.ToolError, match="rate limited"):
        tools.http_get_json("https://api.github.com/search/issues?q=x")


def test_long_results_are_cut(monkeypatch):
    monkeypatch.setattr(config, "MAX_TOOL_CHARS", 200)
    monkeypatch.setattr(tools, "fetch_json", lambda url: {"total_count": 1, "items": [
        {"number": i, "title": "x" * 100, "state": "open", "html_url": "u", "labels": []} for i in range(6)]})
    assert len(tools.run_tool("search_github_issues", {"query": "x", "state": "all"})) < 230


def test_unknown_tool_and_empty_query():
    with pytest.raises(tools.ToolError):
        tools.run_tool("delete_repo", {})
    with pytest.raises(tools.ToolError):
        tools.run_tool("search_github_issues", {"query": " ", "state": "all"})


def test_tool_schemas_are_strict_and_complete():
    for t in tools.TOOLS:
        s = t["input_schema"]
        assert t["strict"] and s["additionalProperties"] is False
        assert set(s["required"]) == set(s["properties"]), t["name"]
    json.dumps(tools.TOOLS)
