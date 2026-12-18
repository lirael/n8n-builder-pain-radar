"""The triage agent: a manual Claude tool-use loop.

Why a manual loop and not the SDK's tool runner: every step is logged with its
tokens and latency, the number of turns is capped, tool failures go back to
Claude as errors it can work around, and the run ends on a structured
`submit_triage` call instead of free text that needs parsing.
"""
import json
import time
from concurrent.futures import ThreadPoolExecutor

from . import config, llm, tools
from .tracing import Tracer


class TriageFailed(Exception):
    def __init__(self, message: str, trace: dict):
        super().__init__(message)
        self.trace = trace


def post_message(post: dict) -> str:
    labels = ", ".join(post.get("labels") or []) or "none"
    return (f"Triage this post.\n\n<post>\nSource: {post.get('source', 'unknown')}\nURL: {post.get('url', '')}\n"
            f"Title: {post.get('title', '')}\nLabels: {labels}\n\n{post.get('body') or '(no body)'}\n</post>")


def _run_one(tracer: Tracer, step: int, block) -> dict:
    t0 = time.perf_counter()
    try:
        text = tools.run_tool(block.name, block.input)
        tracer.tool_call(step, block.name, block.input, (time.perf_counter() - t0) * 1000, True, len(text))
        return {"type": "tool_result", "tool_use_id": block.id, "content": text}
    except tools.ToolError as e:
        tracer.tool_call(step, block.name, block.input, (time.perf_counter() - t0) * 1000, False, 0, str(e))
        return {"type": "tool_result", "tool_use_id": block.id, "content": f"Error: {e}", "is_error": True}
    except Exception as e:  # a bug in a tool must not kill the run
        tracer.tool_call(step, block.name, block.input, (time.perf_counter() - t0) * 1000, False, 0, repr(e))
        return {"type": "tool_result", "tool_use_id": block.id, "content": "Error: the tool failed unexpectedly",
                "is_error": True}


def triage_post(post: dict, model: str | None = None, max_steps: int | None = None, write_trace: bool = True) -> dict:
    """Investigate one post and return {"triage": {...}, "trace": {...}}."""
    model = model or config.AGENT_MODEL
    max_steps = max_steps or config.MAX_STEPS
    tracer = Tracer("triage", post.get("url") or post.get("title", ""), write=write_trace)
    system = config.prompt("agent-triage-system.txt")
    messages: list[dict] = [{"role": "user", "content": post_message(post)}]

    for step in range(1, max_steps + 1):
        t0 = time.perf_counter()
        try:
            resp = llm.create(model, effort=config.EFFORT, max_tokens=16000, system=system, tools=tools.TOOLS,
                              messages=messages, cache_control={"type": "ephemeral"})
        except Exception as e:
            raise TriageFailed(f"Claude API error: {e}", tracer.summary("api_error", error=str(e)[:300]))
        uses = [b for b in resp.content if b.type == "tool_use"]
        tracer.model_call(step, resp.model, resp.usage, (time.perf_counter() - t0) * 1000, resp.stop_reason,
                          [b.name for b in uses])

        if resp.stop_reason == "refusal":
            raise TriageFailed("Claude declined this post", tracer.summary("refusal"))
        if resp.stop_reason == "max_tokens":
            raise TriageFailed("ran out of output tokens", tracer.summary("max_tokens"))

        submit = next((b for b in uses if b.name == tools.SUBMIT), None)
        if submit:
            result = dict(submit.input)
            missing = [k for k in tools.TOOLS[-1]["input_schema"]["required"] if k not in result]
            if missing:
                raise TriageFailed(f"triage is missing {missing}", tracer.summary("invalid_output"))
            trace = tracer.summary("ok", category=result["category"], severity=result["severity"],
                                   steps=step, model=model)
            return {"triage": result, "trace": trace}

        messages.append({"role": "assistant", "content": resp.content})
        if not uses:
            tracer.note(step, "answered in text, asked to submit")
            messages.append({"role": "user", "content": "Call submit_triage now with your triage."})
            continue

        with ThreadPoolExecutor(max_workers=4) as pool:  # parallel tool calls run side by side
            results = list(pool.map(lambda b: _run_one(tracer, step, b), uses))
        if step == max_steps - 1:
            tracer.note(step, "step limit near, asked to submit")
            results.append({"type": "text", "text": "Step limit reached: call submit_triage now with what you have."})
        messages.append({"role": "user", "content": results})

    raise TriageFailed(f"no triage after {max_steps} steps", tracer.summary("step_limit"))


if __name__ == "__main__":
    import argparse, logging, sys

    ap = argparse.ArgumentParser(description="Triage one GitHub issue or forum post")
    ap.add_argument("url", help="https://github.com/n8n-io/n8n/issues/N or https://community.n8n.io/t/...")
    ap.add_argument("--fix-plan", action="store_true", help="also draft a fix plan for S1/S2 bugs")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)

    from .posts import fetch_post
    from .fix_plan import fix_plan, wants_fix_plan

    out = triage_post(fetch_post(a.url))
    if a.fix_plan and wants_fix_plan(out["triage"]):
        out["fix_plan"] = fix_plan(fetch_post(a.url), out["triage"])
    print(json.dumps(out, indent=2, ensure_ascii=False))
