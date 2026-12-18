"""The HTTP contract n8n relies on."""
import pytest
from fastapi.testclient import TestClient

from agent import config, service
from agent.triage import TriageFailed
from fakes import TRIAGE

BODY = {"url": "https://github.com/n8n-io/n8n/issues/1", "title": "Drive fails", "body": "403", "source": "GitHub issue"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(service, "triage_post", lambda post: {"triage": dict(TRIAGE), "trace": {"run_id": "r1"}})
    monkeypatch.setattr(service, "fix_plan", lambda post, tri: {"risk": "low"})
    return TestClient(service.app)


def test_triage_with_fix_plan(client):
    r = client.post("/triage", json=BODY)
    assert r.status_code == 200
    assert r.json()["triage"]["severity"] == "S2" and r.json()["fix_plan"] == {"risk": "low"}


def test_no_fix_plan_for_minor_posts(client, monkeypatch):
    monkeypatch.setattr(service, "triage_post", lambda post: {"triage": {**TRIAGE, "severity": "S4"}, "trace": {}})
    assert client.post("/triage", json=BODY).json()["fix_plan"] is None


def test_failed_triage_is_a_502_with_its_trace(client, monkeypatch):
    def fail(post):
        raise TriageFailed("no triage after 8 steps", {"outcome": "step_limit"})

    monkeypatch.setattr(service, "triage_post", fail)
    r = client.post("/triage", json=BODY)
    assert r.status_code == 502 and r.json()["trace"]["outcome"] == "step_limit"


def test_token_is_checked_when_set(client, monkeypatch):
    monkeypatch.setattr(config, "SERVICE_TOKEN", "s3cret")
    assert client.post("/triage", json=BODY).status_code == 401
    assert client.post("/triage", json=BODY, headers={"Authorization": "Bearer s3cret"}).status_code == 200


def test_fix_plan_rule():
    from agent.fix_plan import wants_fix_plan
    assert wants_fix_plan(TRIAGE)
    assert not wants_fix_plan({**TRIAGE, "severity": "S3"})
    assert not wants_fix_plan({**TRIAGE, "category": "feature_request"})
    assert not wants_fix_plan({**TRIAGE, "needs_fix": False})
