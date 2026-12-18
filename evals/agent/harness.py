"""Runs the agent over the golden set once per pytest session and keeps the results.

Reuses evals/run_eval.py for loading posts (cached per day) and for the scorer,
so the n8n eval and the Python agent eval are measured the same way.
"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

import run_eval  # noqa: E402  (the existing stdlib eval: fetch_post, score, fnv1a)

from agent import config, tools  # noqa: E402
from agent.fix_plan import fix_plan  # noqa: E402
from agent.triage import TriageFailed, triage_post  # noqa: E402

from judge import code_checks, judge  # noqa: E402

GOLDEN = ROOT / "evals" / "golden.jsonl"
BASELINE = HERE / "baseline.json"
RESULTS = HERE / "results"
WORKERS = int(os.environ.get("RADAR_EVAL_WORKERS", "4"))


def load_golden() -> list[dict]:
    return [json.loads(l) for l in GOLDEN.read_text().splitlines() if l.strip()]


def agent_version(model: str) -> str:
    """Changes when the prompt, the tools or the model change: compare scores within a version."""
    return run_eval.fnv1a(config.prompt("agent-triage-system.txt") + json.dumps(tools.TOOLS, sort_keys=True)
                          + "|" + model)


def _post(item: dict, cache: Path) -> dict:
    p = run_eval.fetch_post(item, str(cache))
    return {"source": item["source"], "url": item["url"], "title": p["title"], "body": p["body"],
            "labels": p["labels"]}


def run_triage(golden: list[dict]) -> dict:
    cache = ROOT / "evals" / ".cache" / date.today().isoformat()
    cache.mkdir(parents=True, exist_ok=True)

    def one(item):
        try:
            post = _post(item, cache)
        except Exception as e:
            return {"id": item["id"], "error": f"could not load post: {e}"[:200]}
        try:
            out = triage_post(post)
            return {"id": item["id"], "post": post, "expected": item["expected"], "ambiguous": item.get("ambiguous"),
                    "predicted": out["triage"], "trace": out["trace"]}
        except TriageFailed as e:
            return {"id": item["id"], "post": post, "error": str(e), "trace": e.trace}

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(one, golden))
    done = [r for r in rows if "predicted" in r]
    metrics = run_eval.score([(r["expected"], r["predicted"], r["ambiguous"]) for r in done])
    traces = [r["trace"] for r in rows if r.get("trace")]
    metrics.update({
        "errors": len(rows) - len(done),
        "duplicates_named": sum(bool(r["predicted"].get("duplicate_of")) for r in done),
        "avg_tool_calls": round(sum(t["tool_calls"] for t in traces) / max(len(traces), 1), 2),
        "avg_latency_s": round(sum(t["latency_ms"] for t in traces) / max(len(traces), 1) / 1000, 1),
        "cost_usd_estimate": round(sum(t["cost_usd_estimate"] for t in traces), 3),
    })
    return {"version": agent_version(config.AGENT_MODEL), "model": config.AGENT_MODEL,
            "golden_version": run_eval.fnv1a(GOLDEN.read_text()), "metrics": metrics, "rows": rows}


def run_fix_plans(triage_run: dict) -> dict:
    """Fix plans for the golden S1/S2 bugs, always the same cases, using the agent's triage and evidence."""
    cases = [r for r in triage_run["rows"] if "predicted" in r
             and r["expected"]["category"] == "bug" and r["expected"]["severity"] in ("S1", "S2")]

    def one(r):
        try:
            plan = fix_plan(r["post"], r["predicted"])
            return {"id": r["id"], "checks_failed": code_checks(plan), "judge": judge(r["post"], r["predicted"], plan),
                    "plan": {k: v for k, v in plan.items() if k != "_trace"}}
        except Exception as e:
            return {"id": r["id"], "error": str(e)[:200]}

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(one, cases))
    judged = [r for r in rows if "judge" in r]
    from judge import CRITERIA
    per = {c: round(sum(r["judge"][c]["score"] for r in judged) / max(len(judged), 1), 2) for c in CRITERIA}
    return {"model": config.FIX_MODEL, "judge_model": config.JUDGE_MODEL,
            "metrics": {"n": len(judged), "errors": len(rows) - len(judged),
                        "judge_mean": round(sum(r["judge"]["mean"] for r in judged) / max(len(judged), 1), 2),
                        "per_criterion": per,
                        "code_check_failures": sum(len(r["checks_failed"]) for r in judged)},
            "rows": rows}


def baseline() -> dict:
    return json.loads(BASELINE.read_text())


def save(name: str, data: dict) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{datetime.now():%Y-%m-%d_%H%M}_{name}.json"
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str))
    return path


def step_summary(lines: list[str]):
    """Shows the scores on the GitHub Actions run page."""
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    text = "\n".join(lines) + "\n"
    print(text)
    if target:
        with open(target, "a") as f:
            f.write(text)
