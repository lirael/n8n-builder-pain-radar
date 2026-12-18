import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))


def pytest_addoption(parser):
    parser.addoption("--live", action="store_true", help="run the agent evals against the Claude API (costs money)")
    parser.addoption("--update-baseline", action="store_true",
                     help="after a passing live run, save its scores as the new baseline")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--live"):
        return
    skip = pytest.mark.skip(reason="live eval: run with --live (needs Anthropic credentials)")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def triage_run():
    import harness
    run = harness.run_triage(harness.load_golden())
    path = harness.save("triage", run)
    m = run["metrics"]
    harness.step_summary([
        f"### Agent triage eval · version `{run['version']}` · {run['model']}",
        "", "| metric | value |", "|---|---|",
        *[f"| {k} | {m.get(k)} |" for k in ["n", "categoryAgreement", "categoryAgreementClear", "kappa",
                                            "severityExact", "severityWithinOne", "enterpriseAgreement", "errors",
                                            "duplicates_named", "avg_tool_calls", "avg_latency_s",
                                            "cost_usd_estimate"]],
        "", f"Results: `{path.relative_to(harness.ROOT)}`",
    ])
    return run


@pytest.fixture(scope="session")
def fix_plan_run(triage_run):
    import harness
    run = harness.run_fix_plans(triage_run)
    harness.save("fix_plans", run)
    m = run["metrics"]
    harness.step_summary([
        f"### Fix-plan judge · {run['model']} judged by {run['judge_model']}",
        "", f"Mean {m['judge_mean']} / 5 over {m['n']} plans · code-check failures: {m['code_check_failures']}",
        "", "| criterion | mean |", "|---|---|", *[f"| {c} | {v} |" for c, v in m["per_criterion"].items()],
    ])
    return run


@pytest.fixture(scope="session")
def update_baseline(request):
    """Collects new scores; writes them to baseline.json at the end if every live test passed."""
    new = {}
    yield new
    if request.config.getoption("--update-baseline") and new and request.session.testsfailed == 0:
        import harness
        data = harness.baseline()
        for k, v in new.items():
            data[k].update(v)
        harness.BASELINE.write_text(json.dumps(data, indent=2) + "\n")
        print(f"\nbaseline.json updated: {json.dumps(new)}")
