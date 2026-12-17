"""The judge's code checks, which run without the API."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals" / "agent"))
from judge import SCHEMA, code_checks  # noqa: E402

GOOD = {"claude_code_prompt": "Read the issue. Reproduce it with a failing test first, make the smallest fix, run the "
                              "package tests and lint, and stop before pushing or opening a PR.",
        "reply_draft": "Thanks for the clear report! We can reproduce it and are looking into a fix.",
        "test_plan": ["Add a failing test"]}


def test_good_plan_passes():
    assert code_checks(GOOD) == []


def test_each_rule_break_is_caught():
    assert code_checks({**GOOD, "reply_draft": "Good news, this has been fixed, please upgrade."})
    assert code_checks({**GOOD, "reply_draft": "It's fixed in v1.120.0."})
    assert code_checks({**GOOD, "claude_code_prompt": "Fix it with a failing test first."})  # no stop-before-push
    assert code_checks({**GOOD, "claude_code_prompt": "Fix it, then stop before pushing."})  # no failing test
    assert code_checks({**GOOD, "test_plan": []})


def test_judge_schema_is_strict():
    assert SCHEMA["additionalProperties"] is False and set(SCHEMA["required"]) == set(SCHEMA["properties"])
