"""Grading for fix plans: cheap code checks first, then Claude as a judge.

Code checks catch rule breaks that must never happen (a reply that claims a fix
shipped, a Claude Code prompt that may push). The judge scores what code can't:
is the root cause plausible, are the steps concrete. Each criterion has its own
score and reason, so a drop points at what got worse.
"""
import json
import re

from agent import config, llm

CRITERIA = ["grounded", "root_cause", "actionable", "test_first", "reply"]

SCHEMA = {
    "type": "object",
    "properties": {
        **{c: {"type": "object",
               "properties": {"score": {"type": "integer", "enum": [1, 2, 3, 4, 5]}, "reason": {"type": "string"}},
               "required": ["score", "reason"], "additionalProperties": False} for c in CRITERIA},
    },
    "required": CRITERIA,
    "additionalProperties": False,
}

SHIPPED = re.compile(r"\b(has been|was|is now|we('ve| have)) (fixed|released|shipped|merged)\b|\bfixed in (v|version )?\d",
                     re.I)


def code_checks(plan: dict) -> list[str]:
    """Rules from the fix-plan prompt that code can check. Returns the broken ones."""
    broken = []
    prompt = plan.get("claude_code_prompt", "").lower()
    if not re.search(r"failing test|test that fails|reproduc", prompt):
        broken.append("claude_code_prompt does not ask for a failing test first")
    if not re.search(r"(stop|do not|don't|never)[^.]{0,60}(push|pull request|\bpr\b)", prompt):
        broken.append("claude_code_prompt does not say to stop before pushing or opening a PR")
    if SHIPPED.search(plan.get("reply_draft", "")):
        broken.append("reply_draft claims a fix has shipped")
    if not plan.get("test_plan"):
        broken.append("test_plan is empty")
    return broken


def judge(post: dict, triage: dict, plan: dict, model: str | None = None) -> dict:
    model = model or config.JUDGE_MODEL
    shown = {k: v for k, v in plan.items() if not k.startswith("_") and k != "claude_command"}
    user = (f"<bug>\nTitle: {post.get('title', '')}\nURL: {post.get('url', '')}\n\n{post.get('body') or ''}\n</bug>\n\n"
            f"<triage>\n{json.dumps(triage, ensure_ascii=False, indent=1)}\n</triage>\n\n"
            f"<plan>\n{json.dumps(shown, ensure_ascii=False, indent=1)}\n</plan>")
    resp = llm.create(model, effort="high", max_tokens=8000, system=config.prompt("judge-fix-plan.txt"),
                      messages=[{"role": "user", "content": user}],
                      output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
    if resp.stop_reason == "refusal":
        raise RuntimeError("judge declined")
    scores = json.loads(next(b.text for b in resp.content if b.type == "text"))
    scores["mean"] = round(sum(scores[c]["score"] for c in CRITERIA) / len(CRITERIA), 2)
    return scores
