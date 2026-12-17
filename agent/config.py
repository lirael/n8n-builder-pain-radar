"""Settings, read from the environment so nothing secret lives in the code.

Credentials: the Anthropic SDK finds them itself (ANTHROPIC_API_KEY, or an
`ant auth login` profile). GITHUB_TOKEN is optional and only raises GitHub's
rate limit for the read-only tools.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "prompts"

# Models. Override per environment, e.g. RADAR_AGENT_MODEL=claude-haiku-5-5 to
# match the cost of the n8n flow.
AGENT_MODEL = os.environ.get("RADAR_AGENT_MODEL", "claude-opus-5-5")
FIX_MODEL = os.environ.get("RADAR_FIX_MODEL", "claude-opus-5-5")
JUDGE_MODEL = os.environ.get("RADAR_JUDGE_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("RADAR_AGENT_EFFORT", "medium")

# Guard rails for the loop.
MAX_STEPS = int(os.environ.get("RADAR_AGENT_MAX_STEPS", "8"))  # model turns per post
MAX_TOOL_CHARS = 6000  # a tool result is cut to this many characters

# Where step traces go (JSON lines). Git-ignored.
TRACE_DIR = Path(os.environ.get("RADAR_TRACE_DIR", ROOT / "agent_runs"))

# Optional shared secret for the HTTP service, so only your n8n can call it.
SERVICE_TOKEN = os.environ.get("RADAR_AGENT_TOKEN", "")


def prompt(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")
