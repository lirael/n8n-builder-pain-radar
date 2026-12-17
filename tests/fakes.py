"""Scripted stand-ins for Claude responses, so the loop can be tested without an API key."""
from types import SimpleNamespace as NS


def usage(i=100, o=50):
    return NS(input_tokens=i, output_tokens=o, cache_read_input_tokens=0, cache_creation_input_tokens=0)


def tool_use(name, args, id_="tu_1"):
    return NS(type="tool_use", name=name, input=args, id=id_)


def text(t):
    return NS(type="text", text=t)


def response(*blocks, stop="tool_use", model="claude-opus-5-5"):
    return NS(content=list(blocks), stop_reason=stop, usage=usage(), model=model)


TRIAGE = {
    "is_complaint": True, "category": "bug", "severity": "S2", "affected_area": "Google Drive node",
    "enterprise_relevant": False, "summary": "Upload fails.", "user_impact": "Cannot upload files.",
    "repro_quality": "good", "needs_fix": True, "fix_hypothesis": "Scope missing.",
    "suggested_labels": ["node:google-drive"], "duplicate_of": "", "already_fixed_in": "",
    "reasoning": "Core node broken.", "evidence": ["#123 similar"],
}


class Script:
    """Returns the scripted responses in order and records every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, model, effort=None, **kwargs):
        self.calls.append({"model": model, **kwargs, "messages": list(kwargs["messages"])})
        return self.responses.pop(0)
