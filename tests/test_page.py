import json
import re

from fake_fpl import player_id

from fpl.database import query
from fpl.page import collect, example_tools, line_up, make_page, render


def shown(html: str) -> dict:
    return json.loads(re.search(r'id="data">(.*?)</script>', html, re.DOTALL).group(1))


def test_the_page_has_the_team_transfers_and_fixtures(fake, make, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    fake.changes[player_id(6, 7)] = {"extra_xg": 1.5}
    path = make_page(make())
    assert opened == [path.resolve().as_uri()]
    data = shown(path.read_text(encoding="utf-8"))
    assert (len(data["team"]["starts"]), len(data["team"]["bench"])) == (11, 4)
    assert len(data["fixtures"]) == 6
    best = data["transfers"][0]
    after = {p["name"] for p in best["team"]["starts"] + best["team"]["bench"]}
    assert best["in"] in after
    assert best["out"] not in after
    assert len(after) == 15


def test_text_from_fpl_cannot_become_code_on_the_page(fake, make):
    fake.changes[fake.squad[0]] = {"news": "</script><script>alert(1)</script>"}
    html = render(collect(make()))
    assert "<script>alert" not in html
    assert any(p["news"] and "alert" in p["news"] for p in shown(html)["team"]["starts"] + shown(html)["team"]["bench"])


def test_the_example_neither_shows_nor_changes_the_real_team(fake, make, tmp_path):
    tools = make()
    before = query(tools.database, "SELECT * FROM squad")
    clubs = [6, 6, 6, 5, 4, 3, 2, 5, 4, 3, 2, 1, 4, 3, 1]  # other players than in the real team
    squad = [player_id(club, place) for place, club in enumerate(clubs)]
    names = {r["id"]: r["name"] for r in query(tools.database, "SELECT id, name FROM players")}
    example = example_tools(tools, {"squad": [names[p] for p in squad], "bank": 2}, tmp_path / "example.db")
    team = example.get_my_team()
    assert {p["name"] for p in team["players"]} == {names[p] for p in squad}
    assert [p["role"] for p in team["players"][:3]] == ["captain", "vice-captain", None]
    assert query(tools.database, "SELECT * FROM squad") == before
    assert not query(example.database, "SELECT * FROM facts WHERE name = 'team'")


def test_the_page_works_after_the_season(fake, make):
    fake.play_until(15)
    data = collect(make())
    assert data["gameweek"] is None
    assert data["transfers"] == []


def test_the_captain_is_the_best_player():
    def player(position, points):
        return {"position": position, "expected_points": [points]}

    squad = [player("GKP", 3), player("GKP", 4), *[player("DEF", 2)] * 5, *[player("MID", 5)] * 5, player("FWD", 9)]
    team = line_up(squad)
    assert team["starts"][0]["position"] == "FWD"
    assert team["points"] == 4 + 4 * 2 + 5 * 5 + 9 * 2
    assert team["bench"][0]["position"] == "GKP"
