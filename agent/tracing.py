"""Light step logging: every model call and tool call becomes one JSON line.

A run is one post. Each event carries the run id, the step number, how long it
took and, for model calls, the tokens. The summary at the end adds them up and
estimates the cost, so you can see what one triage costs and where the time goes.

Lines go to agent_runs/YYYY-MM-DD.jsonl (git-ignored) and to the `radar.agent`
logger, so `uvicorn` shows them in its console too.
"""
import json
import logging
import threading
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from . import config

log = logging.getLogger("radar.agent")
_lock = threading.Lock()  # tool calls run in parallel threads

# USD per million tokens (input, output), list prices when this was written.
# Only used for the cost estimate in the trace; check current prices before relying on it.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}


class Tracer:
    def __init__(self, kind: str, subject: str = "", trace_dir: Path | None = None, write: bool = True):
        self.run_id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.subject = subject
        self.events: list[dict] = []
        self.started = time.perf_counter()
        self.trace_dir = trace_dir or config.TRACE_DIR
        self.write = write
        self.tokens = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
        self.cost_usd = 0.0
        self.tool_calls = 0
        self.model_calls = 0

    # -- events ------------------------------------------------------------
    def model_call(self, step: int, model: str, usage, latency_ms: float, stop_reason: str | None,
                   tool_names: list[str]):
        u = {
            "input": getattr(usage, "input_tokens", 0) or 0,
            "output": getattr(usage, "output_tokens", 0) or 0,
            "cache_read": getattr(usage, "cache_read_input_tokens", 0) or 0,
            "cache_write": getattr(usage, "cache_creation_input_tokens", 0) or 0,
        }
        for k, v in u.items():
            self.tokens[k] += v
        pin, pout = PRICES.get(model, (0.0, 0.0))
        # Cache reads bill at about a tenth of input, cache writes at about 1.25x.
        cost = (u["input"] + 0.1 * u["cache_read"] + 1.25 * u["cache_write"]) * pin / 1e6 + u["output"] * pout / 1e6
        self.cost_usd += cost
        self.model_calls += 1
        self._emit({"event": "model_call", "step": step, "model": model, "latency_ms": round(latency_ms),
                    "stop_reason": stop_reason, "tool_requests": tool_names, "tokens": u,
                    "cost_usd": round(cost, 5)})

    def tool_call(self, step: int, name: str, args: dict, latency_ms: float, ok: bool, result_chars: int,
                  error: str | None = None):
        self.tool_calls += 1
        self._emit({"event": "tool_call", "step": step, "tool": name, "args": args, "latency_ms": round(latency_ms),
                    "ok": ok, "result_chars": result_chars, **({"error": error} if error else {})})

    def note(self, step: int, message: str, **extra):
        self._emit({"event": "note", "step": step, "message": message, **extra})

    def summary(self, outcome: str, **extra) -> dict:
        s = {"event": "run_summary", "outcome": outcome,
             "latency_ms": round((time.perf_counter() - self.started) * 1000),
             "model_calls": self.model_calls, "tool_calls": self.tool_calls, "tokens": self.tokens,
             "cost_usd_estimate": round(self.cost_usd, 4), **extra}
        self._emit(s)
        return {"run_id": self.run_id, **{k: v for k, v in s.items() if k != "event"}}

    # -- output ------------------------------------------------------------
    def _emit(self, event: dict):
        event = {"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "run_id": self.run_id,
                 "kind": self.kind, "subject": self.subject, **event}
        with _lock:
            self._write(event)

    def _write(self, event: dict):
        self.events.append(event)
        log.info(json.dumps(event, ensure_ascii=False))
        if self.write:
            try:
                self.trace_dir.mkdir(parents=True, exist_ok=True)
                with open(self.trace_dir / f"{date.today().isoformat()}.jsonl", "a", encoding="utf-8") as f:
                    f.write(json.dumps(event, ensure_ascii=False) + "\n")
            except OSError as e:  # logging must never break a triage
                log.warning("could not write trace: %s", e)
