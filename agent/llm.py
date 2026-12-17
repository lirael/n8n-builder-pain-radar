"""One place that calls the Claude API, so every call gets the same settings."""
import anthropic

# Models that take the server-side refusal fallback. On a policy decline the API
# re-runs the request on a fallback model inside the same call.
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2"}

_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    """Credentials come from the environment: ANTHROPIC_API_KEY or an `ant auth login` profile."""
    global _client
    if _client is None:
        _client = anthropic.Anthropic(max_retries=3)
    return _client


def create(model: str, effort: str | None = None, **kwargs):
    extra = {}
    if model in _FALLBACK_MODELS:
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    if effort:
        kwargs["output_config"] = {**kwargs.get("output_config", {}), "effort": effort}
    return client().beta.messages.create(model=model, **extra, **kwargs)
