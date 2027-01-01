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
    after = {*best["team"]["starts"], *best["team"]["bench"]}
    assert best["in"] in after
    assert best["out"] not in after
    assert len(after) == 15
    assert {str(p) for p in after} <= set(data["players"])


def test_every_player_has_his_own_best_replacements(fake, make):
    for place in (2, 7, 12):  # a better defender, midfielder and forward at club 6
        fake.changes[player_id(6, place)] = {"extra_xg": 1.5}
    tools = make()
    options = tools.transfer_options(3, per_player=2)
    outs = [o["out"] for o in options]
    assert len(set(outs)) > 1
    assert max(outs.count(o) for o in outs) <= 2
    assert [o["gain"] for o in options] == sorted((o["gain"] for o in options), reverse=True)
    best = tools.suggest_transfers()["suggestions"][0]
    [out] = tools.get_players([best["out_full_name"]])["players"]
    assert (options[0]["out"], options[0]["in"]["full_name"]) == (out["id"], best["in_full_name"])


def test_text_from_fpl_cannot_become_code_on_the_page(fake, make):
    fake.changes[fake.squad[0]] = {"news": "</script><script>alert(1)</script>"}
    html = render(collect(make()))
    assert "<script>alert" not in html
    assert any(p["news"] and "alert" in p["news"] for p in shown(html)["players"].values())


def test_the_example_neither_shows_nor_changes_the_real_team(fake, make, tmp_path):
    tools = make()
    before = query(tools.database, "SELECT * FROM squad")
    clubs = [6, 6, 6, 5, 4, 3, 2, 5, 4, 3, 2, 1, 4, 3, 1]  # other players than in the real team
    squad = [player_id(club, place) for place, club in enumerate(clubs)]
    names = {r["id"]: r["name"] for r in query(tools.database, "SELECT id, name FROM players")}
    example = example_tools(tools, {"squad": [{"code": 1000 + p} for p in squad], "bank": 2}, tmp_path / "example.db")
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


def test_several_transfers_are_on_the_page(fake, make):
    for place in (2, 7, 12):
        fake.changes[player_id(6, place)] = {"extra_xg": 1.5}
    data = collect(make())
    assert [len(p["in"]) for p in data["plans"]] == [2, 3]
    for plan in data["plans"]:
        after = {*plan["team"]["starts"], *plan["team"]["bench"]}
        assert set(plan["in"]) <= after and not set(plan["out"]) & after


def test_two_players_with_the_same_name_are_two_players_on_the_page(fake, make):
    for who in fake.squad[2:4]:
        fake.changes[who] = {"web_name": "Silva", "first_name": "João", "second_name": "Silva"}
    data = collect(make())
    assert {*data["team"]["starts"], *data["team"]["bench"]} == set(fake.squad)


def test_an_example_player_who_has_left_is_replaced(fake, make, tmp_path):
    clubs = [6, 6, 6, 5, 4, 3, 2, 5, 4, 3, 2, 1, 4, 3, 1]
    places = ["GKP"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
    squad = [
        {"code": 1000 + player_id(club, place), "position": name}
        for place, (club, name) in enumerate(zip(clubs, places, strict=True))
    ]
    squad[4]["code"] = 99999
    team = example_tools(make(), {"squad": squad, "bank": 2}, tmp_path / "example.db").get_my_team()["players"]
    assert sorted(p["position"] for p in team) == sorted(places)
    assert max([p["club"] for p in team].count(p["club"]) for p in team) <= 3


def test_the_page_says_how_many_gameweeks_it_looks_ahead(fake, make):
    fake.play_until(14)
    assert collect(make())["ahead"] == 1
