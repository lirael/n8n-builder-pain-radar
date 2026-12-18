"""Golden-set eval for the triage agent: 30 labelled n8n posts.

Two kinds of gate:
- floors: the absolute minimum (same thresholds as the n8n regression eval);
- no regression: a score may not drop more than `tolerance` below the last accepted baseline.
"""
import pytest

import harness

pytestmark = pytest.mark.live
METRICS = ["categoryAgreement", "kappa", "severityWithinOne"]


@pytest.mark.parametrize("metric", METRICS)
def test_floor(triage_run, metric):
    floor = harness.baseline()["floors"][metric]
    value = triage_run["metrics"][metric]
    assert value >= floor, f"{metric} {value} is below the floor {floor}"


@pytest.mark.parametrize("metric", METRICS)
def test_no_regression(triage_run, metric, update_baseline):
    base = harness.baseline()
    value = triage_run["metrics"][metric]
    update_baseline.setdefault("triage", {"version": triage_run["version"], "model": triage_run["model"]})[metric] = value
    ref = base["triage"][metric]
    if ref is None:
        pytest.skip("no baseline yet: run with --update-baseline once you trust a run")
    assert value >= ref - base["tolerance"], (
        f"{metric} dropped from {ref} to {value} (baseline set on version {base['triage']['version']})")


def test_few_failed_runs(triage_run):
    share = triage_run["metrics"]["errors"] / len(triage_run["rows"])
    errors = [f"{r['id']}: {r['error']}" for r in triage_run["rows"] if "error" in r]
    assert share <= harness.baseline()["floors"]["max_error_share"], "\n".join(errors)


def test_the_agent_uses_its_tools(triage_run):
    """An agent that never investigates is just the old one-shot prompt with extra steps."""
    assert triage_run["metrics"]["avg_tool_calls"] >= 1


def test_named_duplicates_are_real_issue_urls(triage_run):
    for r in triage_run["rows"]:
        dup = r.get("predicted", {}).get("duplicate_of")
        if dup:
            assert dup.startswith("https://github.com/n8n-io/n8n/issues/"), f"{r['id']}: {dup}"
