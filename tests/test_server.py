import argparse
import asyncio
import json

from mcp import Client

from fpl.__main__ import run
from fpl.documents import load
from fpl.server import make_server
from fpl.tools import Tools


def use(tools, name, arguments):
    async def run():
        async with Client(make_server(tools)) as client:
            return (await client.list_tools()).tools, await client.call_tool(name, arguments)

    return asyncio.run(run())


def test_the_tools_only_read_and_are_explained(tools):
    listed, result = use(tools, "get_fixtures", {"club": "Colby", "gameweeks": 2})
    assert {t.name for t in listed} == {f.__name__ for f in tools.all()}
    assert all(t.annotations.read_only_hint and t.description for t in listed)
    assert len(json.loads(result.content[0].text)["gameweeks"]) == 2


def test_rules_have_a_source(tools):
    _, result = use(tools, "search_rules", {"query": "wildcard"})
    assert "rules#wildcard" in [s["source"] for s in json.loads(result.content[0].text)["sections"]]


def test_the_model_gets_to_know_what_was_wrong(tools):
    _, result = use(tools, "get_players", {"names": ["Nobody"]})
    assert result.is_error
    assert "No player is called 'Nobody'" in result.content[0].text


def test_the_server_starts_without_data_and_explains(monkeypatch, tmp_path, capsys):
    started = []
    monkeypatch.setattr("fpl.__main__.DATABASE", tmp_path / "none.db")
    monkeypatch.setattr("mcp.server.mcpserver.MCPServer.run", lambda self: started.append(self))
    assert run(argparse.Namespace(command="serve")) == 0
    assert started
    assert "no data yet" in capsys.readouterr().err
    _, result = use(Tools(tmp_path / "none.db", load()), "get_my_team", {})
    assert result.is_error and "python -m fpl update" in result.content[0].text
