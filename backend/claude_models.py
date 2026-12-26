"""Which Claude model answers, and how to read its replies safely.

Models are set by environment variables so a model change needs no code change:
  CLAUDE_MODEL  the everyday model (planner, summaries, fit notes). Default: Claude Haiku 5.5.
  DEEP_MODEL    the stronger model for "Deep answers" on paid plans. Default: Claude Sonnet 5.6.
                (The plan limits and the button are built separately; nothing here checks plans.)

Newer models can begin a reply with "thinking" blocks and can stop with a "refusal", so replies are
read by block type, never by position. See docs/AI_MODEL_EVAL.md for the evaluation behind the defaults.
"""

import os

DEFAULT_MODEL = "claude-haiku-5-5"
DEFAULT_DEEP_MODEL = "claude-sonnet-5-6"

# Models that reject a forced tool_choice ("any" / a named tool) with a 400: they get "auto" plus a
# prompt line that says to always call a tool.
_NO_FORCED_TOOLS = ("claude-sonnet-5-5", "claude-sonnet-5-6", "claude-opus-5-5", "claude-opus-5-6",
                    "claude-fable-5-1", "claude-fable-5-2", "claude-mythos-5-1", "claude-mythos-5-2")
# Models without the effort setting (sending it is a 400).
_NO_EFFORT = ("claude-haiku-4", "claude-sonnet-4-5", "claude-opus-4-1", "claude-3")


def default_model() -> str:
    return os.getenv("CLAUDE_MODEL", "").strip() or DEFAULT_MODEL


def deep_model() -> str:
    return os.getenv("DEEP_MODEL", "").strip() or DEFAULT_DEEP_MODEL


def _base(model: str) -> str:
    for prefix in ("global.", "us.", "eu.", "anthropic."):
        model = model.removeprefix(prefix)
    return model


def allows_forced_tools(model: str) -> bool:
    return not _base(model).startswith(_NO_FORCED_TOOLS)


def supports_effort(model: str) -> bool:
    return not _base(model).startswith(_NO_EFFORT)


def effort_options(model: str, effort: str | None) -> dict:
    """{"output_config": {"effort": ...}} where the model has effort and one is set, else {}."""
    if effort and supports_effort(model):
        return {"output_config": {"effort": effort}}
    return {}


def response_text(message) -> str:
    """The reply's visible text: all text blocks joined, skipping thinking and any other block type."""
    parts = [getattr(block, "text", "") or "" for block in getattr(message, "content", None) or []
             if getattr(block, "type", "text") == "text"]
    return "".join(parts).strip()


def refused(message) -> bool:
    return getattr(message, "stop_reason", None) == "refusal"
