"""
Model switch safety: replies are read by block type (thinking blocks first, refusals), models that reject a
forced tool call get tool_choice "auto", effort is sent only to models that have it, and the planner loop
copes with text-only and cut-off replies. No API calls: a fake client returns scripted replies.
"""

from types import SimpleNamespace

import pytest

import answering
import claude_models
import planner
import pro_features
from claude_models import allows_forced_tools, effort_options, response_text, supports_effort


def block(kind, **fields):
    return SimpleNamespace(type=kind, **fields)


def reply(*content, stop_reason="end_turn"):
    usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_creation_input_tokens=0,
                            cache_read_input_tokens=0)
    return SimpleNamespace(content=list(content), stop_reason=stop_reason, usage=usage)


class FakeClient:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.replies.pop(0)


def test_response_text_skips_thinking_and_unknown_blocks():
    message = reply(block("thinking", thinking="", signature="sig"), block("text", text="Yale's rate is 4.6%."),
                    block("some_future_block"))
    assert response_text(message) == "Yale's rate is 4.6%."
    assert response_text(reply(block("thinking", thinking="", signature="sig"))) == ""
    assert response_text(SimpleNamespace(content=[SimpleNamespace(text="old-style fake")])) == "old-style fake"


@pytest.mark.parametrize("model,forced,effort", [
    ("claude-haiku-4-5", True, False),
    ("claude-haiku-5-5", True, True),
    ("claude-sonnet-5-6", False, True),
    ("global.anthropic.claude-sonnet-5-6", False, True),
    ("claude-opus-5-6", False, True),
])
def test_model_capabilities(model, forced, effort):
    assert allows_forced_tools(model) is forced
    assert supports_effort(model) is effort
    assert bool(effort_options(model, "low")) is effort
    assert effort_options(model, None) == {}


def test_models_come_from_env(monkeypatch):
    monkeypatch.delenv("CLAUDE_MODEL", raising=False)
    monkeypatch.delenv("DEEP_MODEL", raising=False)
    assert claude_models.default_model() == "claude-haiku-5-5"
    assert claude_models.deep_model() == "claude-sonnet-5-6"
    monkeypatch.setenv("CLAUDE_MODEL", "claude-haiku-4-5")
    monkeypatch.setenv("DEEP_MODEL", "claude-opus-5-6")
    assert claude_models.default_model() == "claude-haiku-4-5"
    assert claude_models.deep_model() == "claude-opus-5-6"


@pytest.fixture
def no_db(monkeypatch):
    monkeypatch.setattr(planner, "get_schema", lambda: "schema")
    monkeypatch.setattr(planner, "get_latest_year", lambda: "2024-25")
    monkeypatch.setattr(planner, "programs_years", lambda: [])
    monkeypatch.setattr(planner, "run_readonly_query", lambda sql: [{"id": 1, "name": "Yale", "admission_rate": 0.05}])

    def install(*replies):
        client = FakeClient(*replies)
        monkeypatch.setattr(planner, "_get_client", lambda: client)
        return client
    return install


def tool(name, tool_id, **args):
    return block("tool_use", name=name, id=tool_id, input=args)


def test_planner_reads_tool_calls_after_thinking_and_keeps_the_thinking(no_db):
    thinking = block("thinking", thinking="", signature="sig")
    client = no_db(
        reply(thinking, tool("run_query", "t1", sql="SELECT id, name, admission_rate FROM schools"),
              stop_reason="tool_use"),
        reply(block("thinking", thinking="", signature="sig2"), tool("submit_answer", "t2", kind="result",
                                                                       result_id="r1"), stop_reason="tool_use"),
    )
    answer = planner.plan_answer("Yale's acceptance rate?", model="claude-haiku-5-5", think=True)
    assert answer.kind == "result" and answer.rows[0]["name"] == "Yale"
    assert answer.calls == 2 and answer.model == "claude-haiku-5-5" and answer.usage["input_tokens"] == 20
    second = client.calls[1]
    assert second["tool_choice"] == {"type": "auto"} and second["output_config"] == {"effort": "low"}
    assert second["messages"][1]["content"][0] is thinking  # sent back unchanged


def test_haiku_4_5_keeps_forced_tool_calls_and_gets_no_effort(no_db):
    client = no_db(reply(tool("submit_answer", "t1", kind="cannot_answer"), stop_reason="tool_use"))
    planner.plan_answer("Best dorms?", model="claude-haiku-4-5", think=True)
    assert client.calls[0]["tool_choice"] == {"type": "any"} and "output_config" not in client.calls[0]


def test_sonnet_never_gets_a_forced_tool_call(no_db):
    client = no_db(reply(tool("submit_answer", "t1", kind="cannot_answer"), stop_reason="tool_use"))
    planner.plan_answer("Best dorms?", model="claude-sonnet-5-6", effort="medium", think=False)
    call = client.calls[0]
    assert call["tool_choice"] == {"type": "auto"} and call["output_config"] == {"effort": "medium"}
    assert "Every reply must be a tool call" in call["system"][0]["text"]


def test_text_only_reply_is_nudged_and_cut_off_reply_is_dropped(no_db):
    client = no_db(
        reply(block("text", text="Let me look that up.")),
        reply(block("thinking", thinking="", signature="s"), stop_reason="max_tokens"),
        reply(tool("submit_answer", "t1", kind="clarify", clarification="Which Columbia?"), stop_reason="tool_use"),
    )
    answer = planner.plan_answer("Columbia College graduation rate?", model="claude-sonnet-5-6")
    assert answer.kind == "clarify" and answer.calls == 3
    last = client.calls[2]["messages"]
    assert last[-1] == {"role": "user", "content": "Call a tool. Finish by calling submit_answer."}
    assert len(last) == 3  # the cut-off reply was not kept


def test_refusal_becomes_cannot_answer(no_db):
    no_db(reply(stop_reason="refusal"))
    answer = planner.plan_answer("something declined", model="claude-haiku-5-5")
    assert answer.kind == "cannot_answer" and answer.refused


@pytest.mark.parametrize("question,direction", [
    ("5 colleges like UW in Oregon that are less selective", "easier"),
    ("Schools similar to UCLA but easier to get into", "easier"),
    ("Colleges like Ohio State that are more selective", "harder"),
    ("Schools like Rice", None),
])
def test_admission_direction(question, direction):
    assert planner.admission_direction(question) == direction


def test_summary_reads_text_after_thinking(monkeypatch):
    text = block("text", text="Yale's rate is 4.6%.")
    client = FakeClient(reply(block("thinking", thinking="", signature="s"), text))
    monkeypatch.setattr(answering, "_get_client", lambda: client)
    monkeypatch.setattr(answering, "school_aliases", lambda rows: {1: ["Yale"]})
    stats = {}
    summary = answering.write_summary("Yale acceptance rate", [{"id": 1, "name": "Yale", "admission_rate": 0.046}],
                                      "", stats=stats)
    assert summary == "Yale's rate is 4.6%." and stats["outcome"] == "passed_first" and stats["calls"] == 1


def test_summary_falls_back_on_refusal_or_empty_text(monkeypatch):
    client = FakeClient(reply(stop_reason="refusal"))
    monkeypatch.setattr(answering, "_get_client", lambda: client)
    stats = {}
    rows = [{"id": 1, "name": "Yale", "admission_rate": 0.046}]
    assert answering.write_summary("Yale acceptance rate", rows, "", stats=stats) == answering.fallback_summary(rows)
    assert stats["refused"] and stats["outcome"] == "fallback"


def test_fit_summary_reads_text_blocks():
    facts = {"school": {"name": "Yale"}, "chance": "Reach", "checks": [{"area": "Cost", "status": "good"}]}
    client = FakeClient(reply(block("thinking", thinking="", signature="s"), block("text", text="A reach, but fine.")))
    assert pro_features.fit_summary(facts, client) == "A reach, but fine."
    assert pro_features.fit_summary(facts, FakeClient(reply(stop_reason="refusal"))) is None
