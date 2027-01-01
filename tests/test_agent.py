"""Runs the real Anthropic SDK against a made-up server, so the requests are checked too. Costs nothing."""

import argparse
import json

import anthropic
import httpx2
import pytest

from fpl.__main__ import chat, use_claude
from fpl.agent import MAX_ROUNDS, NOTHING_LOOKED_UP, AgentError, Conversation, ask


def text(value, *cited):
    citations = [
        {
            "type": "search_result_location",
            "source": source,
            "title": "t",
            "cited_text": quote,
            "search_result_index": 0,
            "start_block_index": 0,
            "end_block_index": 1,
        }
        for source, quote in cited
    ]
    return {"type": "text", "text": value, "citations": citations or None}


def call(name, _id="toolu_1", **arguments):
    return {"type": "tool_use", "id": _id, "name": name, "input": arguments}


class FakeClaude:
    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        transport = httpx2.MockTransport(self.answer)
        self.client = anthropic.Anthropic(
            api_key="test", max_retries=0, http_client=anthropic.DefaultHttpxClient(transport=transport)
        )

    def answer(self, request):
        self.requests.append(json.loads(request.content))
        stop, content = self.replies.pop(0)
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-opus-5-6",
                "content": content,
                "stop_reason": stop,
                "stop_sequence": None,
                "usage": {"input_tokens": 100, "output_tokens": 10},
            },
        )

    def tool_results(self, request=-1):
        return self.requests[request]["messages"][-1]["content"]


def test_a_rule_gets_a_source(tools):
    quote = "All transfers in the gameweek are free"
    claude = FakeClaude(
        ("tool_use", [call("search_rules", query="wildcard")]),
        ("end_turn", [text("They are free.", ("rules#wildcard", quote)), text(" Good luck.")]),
    )
    answer = ask("What does a wildcard do?", tools, claude.client)
    assert answer.text == "They are free. [1] Good luck."
    assert answer.sources == [("rules#wildcard", quote)]
    assert answer.steps == ["search_rules(query=wildcard)"]
    assert (answer.input_tokens, answer.output_tokens) == (200, 20)

    first = claude.requests[0]
    assert {t["name"] for t in first["tools"]} == {f.__name__ for f in tools.all()}
    [result] = claude.tool_results()
    assert result["tool_use_id"] == "toolu_1"
    assert "rules#wildcard" in [r["source"] for r in result["content"]]
    assert all(r["type"] == "search_result" and r["citations"] == {"enabled": True} for r in result["content"])


def test_numbers_are_sent_as_json(tools):
    claude = FakeClaude(("tool_use", [call("get_fixtures", club="Colby")]), ("end_turn", [text("Easy.")]))
    ask("?", tools, claude.client)
    [result] = claude.tool_results()
    assert json.loads(result["content"])["club"] == "Colby"


def test_an_answer_from_memory_gets_a_warning(tools):
    answer = ask("Who is best?", tools, FakeClaude(("end_turn", [text("Haaland.")])).client)
    assert NOTHING_LOOKED_UP in str(answer)


def test_the_same_source_gets_one_number(tools):
    a, b = ("a#a", "one"), ("b#b", "two")
    reply = ("end_turn", [text("X.", a), text(" Y.", b, a), text(" Z.", a)])
    answer = ask("?", tools, FakeClaude(reply).client)
    assert answer.text == "X. [1] Y. [2][1] Z. [1]"
    assert len(answer.sources) == 2


def test_several_tool_calls_are_answered_in_one_message(tools):
    calls = [call("search_rules", "toolu_1", query="price"), call("get_my_team", "toolu_2")]
    claude = FakeClaude(("tool_use", calls), ("end_turn", [text("Done.")]))
    ask("?", tools, claude.client)
    assert [r["tool_use_id"] for r in claude.tool_results()] == ["toolu_1", "toolu_2"]


@pytest.mark.parametrize(
    "mistake, explanation",
    [
        (call("get_players", names=["Nobody"]), "No player is called"),
        (call("search_rules", wrong="x"), "Invalid input"),
        (call("search_rules", query=" "), "empty"),
        (call("make_transfer", player="Haaland"), "no tool called"),
    ],
)
def test_a_mistake_goes_back_to_the_model(tools, mistake, explanation):
    claude = FakeClaude(("tool_use", [mistake]), ("end_turn", [text("Sorry.")]))
    ask("?", tools, claude.client)
    [result] = claude.tool_results()
    assert result["is_error"] is True
    assert explanation in result["content"]


def test_it_gives_up_when_the_model_never_answers(tools):
    claude = FakeClaude(*[("tool_use", [call("get_my_team")])] * MAX_ROUNDS)
    with pytest.raises(AgentError, match="No answer"):
        ask("?", tools, claude.client)
    assert len(claude.requests) == MAX_ROUNDS


@pytest.mark.parametrize("reason", ["max_tokens", "refusal"])
def test_an_unfinished_answer_is_not_shown(tools, reason):
    with pytest.raises(AgentError, match=reason):
        ask("?", tools, FakeClaude((reason, [text("Half an ans")])).client)


def test_without_a_key_the_program_says_what_to_do(tools, monkeypatch, capsys, tmp_path):
    question = argparse.Namespace(command="ask", question="?")
    assert use_claude(question, tools) == 1  # the sign-in is missing or damaged
    assert "did not accept the key or sign-in" in capsys.readouterr().err

    monkeypatch.delenv("ANTHROPIC_CONFIG_DIR")
    for name in ("APPDATA", "HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    assert use_claude(question, tools) == 1  # never signed in
    assert "No key or sign-in" in capsys.readouterr().err


def test_a_conversation_remembers_and_shows_the_checks_as_they_happen(tools):
    claude = FakeClaude(
        ("tool_use", [call("get_my_team")]),
        ("end_turn", [text("Sell A.")]),
        ("end_turn", [text("Captain B.")]),
    )
    seen = []
    talk = Conversation(tools, claude.client, seen.append)
    talk.ask("Who should I sell?")
    assert seen == ["get_my_team()"]
    # The numbers from the first question are still there, so there is no warning.
    assert str(talk.ask("And the captain?")) == "Captain B."
    first, last = claude.requests[1]["messages"], claude.requests[2]["messages"]
    assert last[: len(first)] == first  # earlier messages are never changed
    assert [m["role"] for m in last] == ["user", "assistant", "user", "assistant", "user"]


def test_a_failed_question_does_not_disturb_the_next_one(tools):
    claude = FakeClaude(("max_tokens", [text("Half")]), ("end_turn", [text("Fine.")]))
    talk = Conversation(tools, claude.client)
    with pytest.raises(AgentError):
        talk.ask("First")
    talk.ask("Second")
    assert claude.requests[1]["messages"] == [{"role": "user", "content": "Second"}]


def test_a_missing_database_goes_back_to_the_model(tools, tmp_path):
    tools.database = tmp_path / "none.db"
    claude = FakeClaude(("tool_use", [call("get_my_team")]), ("end_turn", [text("Update first.")]))
    ask("?", tools, claude.client)
    assert "python -m fpl update" in claude.tool_results()[0]["content"]


def test_a_chat_goes_on_after_a_short_problem(monkeypatch, capsys):
    asked = []

    class Talk:
        def ask(self, question):
            asked.append(question)
            request = httpx2.Request("POST", "http://test")
            if question == "one":
                raise anthropic.RateLimitError("busy", response=httpx2.Response(429, request=request), body=None)
            if question == "two":
                raise anthropic.APIConnectionError(request=request)
            raise anthropic.AuthenticationError("key", response=httpx2.Response(401, request=request), body=None)

    questions = iter(["one", "two", "three"])
    monkeypatch.setattr("fpl.__main__.read_question", lambda: next(questions))
    with pytest.raises(anthropic.AuthenticationError):
        chat(Talk())
    assert asked == ["one", "two", "three"]
    shown = capsys.readouterr().err
    assert "Too many requests" in shown and "Could not reach" in shown
