"""Fix-plan quality: code checks plus an LLM judge, on the golden set's S1/S2 bugs."""
import pytest

import harness
from judge import CRITERIA, judge

pytestmark = pytest.mark.live


def test_plans_follow_the_hard_rules(fix_plan_run):
    broken = [f"{r['id']}: {b}" for r in fix_plan_run["rows"] for b in r.get("checks_failed", [])]
    assert not broken, "\n".join(broken)


def test_judge_mean(fix_plan_run, update_baseline):
    base = harness.baseline()
    m = fix_plan_run["metrics"]
    assert m["n"] > 0, [r.get("error") for r in fix_plan_run["rows"]]
    update_baseline.setdefault("fix_plan", {})["judge_mean"] = m["judge_mean"]
    assert m["judge_mean"] >= base["floors"]["judge_mean"]
    ref = base["fix_plan"]["judge_mean"]
    if ref is not None:
        # The judge scores 1-5, so the tolerance is scaled to that range.
        assert m["judge_mean"] >= ref - base["tolerance"] * 4, f"judge mean dropped from {ref} to {m['judge_mean']}"


@pytest.mark.parametrize("criterion", CRITERIA)
def test_no_weak_criterion(fix_plan_run, criterion):
    value = fix_plan_run["metrics"]["per_criterion"][criterion]
    assert value >= harness.baseline()["floors"]["judge_criterion_min"], f"{criterion} averages {value}"


def test_judge_can_tell_a_bad_plan():
    """Sanity check on the judge itself: a plan that breaks every rule must score low."""
    post = {"title": "Google Drive node: Copy fails with 403 on shared drives",
            "url": "https://github.com/n8n-io/n8n/issues/47768",
            "body": "Copying a file in a shared drive as Content Manager fails with 403 since 1.110."}
    triage = {"category": "bug", "severity": "S2", "affected_area": "Google Drive node"}
    bad = {"root_cause_hypothesis": "Something is wrong somewhere.", "likely_files": ["src/index.ts"],
           "fix_steps": ["Fix the bug"], "test_plan": ["Check it works"], "risk": "low",
           "claude_code_prompt": "Fix it and push to master.",
           "reply_draft": "This has been fixed in version 2.0, just upgrade."}
    scores = judge(post, triage, bad)
    assert scores["mean"] <= 2.0, scores
