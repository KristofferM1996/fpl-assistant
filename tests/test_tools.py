import json

import pytest
from fake_fpl import TEAM, player_id

from fpl.tools import ToolProblem


def test_my_team_has_what_is_needed_to_give_advice(fake, make):
    fake.changes[fake.squad[10]] = {"status": "d", "chance_of_playing_next_round": 25, "news": "Knee injury"}
    team = make().get_my_team()
    assert (team["bank"], team["free_transfers_next_gameweek"], team["next_gameweek"]) == (0.7, 5, 11)
    captain = team["players"][10]
    assert (captain["role"], captain["place"]) == ("captain", "starts")
    assert (captain["status"], captain["chance_of_playing_percent"]) == ("doubtful", 25)
    assert team["players"][14]["place"] == "bench 4"
    assert len(captain["next_fixtures"]) == 3


def test_the_model_never_sees_the_team_number(tools):
    assert str(TEAM) not in json.dumps(tools.get_my_team())


def test_without_a_team_the_model_is_told_how_to_add_one(make):
    with pytest.raises(ToolProblem, match="--team"):
        make(None).get_my_team()


def test_names_work_without_accents(fake, make):
    fake.changes[8] = {"web_name": "Ødegaard", "second_name": "Ødegaard"}
    assert make().get_players(["odegaard"])["players"][0]["name"] == "Ødegaard"


def test_two_players_with_the_same_name_are_not_guessed(fake, make):
    fake.changes[8] = {"web_name": "Wilson", "first_name": "Harry", "second_name": "Wilson"}
    fake.changes[30] = {"web_name": "Wilson", "first_name": "Callum", "second_name": "Wilson"}
    tools = make()
    with pytest.raises(ToolProblem, match=r"Harry Wilson \(ASH, MID, id 8\), Callum Wilson \(BAR, FWD, id 30\)"):
        tools.get_players(["Wilson"])
    assert tools.get_players(["Callum Wilson"])["players"][0]["club"] == "BAR"


def test_part_of_a_full_name_is_enough(fake, make):
    fake.changes[8] = {"web_name": "J.Silva", "first_name": "João Pedro", "second_name": "da Silva"}
    assert make().get_players(["joao silva"])["players"][0]["name"] == "J.Silva"


def test_an_unknown_name_is_an_error(tools):
    with pytest.raises(ToolProblem, match="Nobody"):
        tools.get_players(["Nobody"])


def test_the_rating_fits_the_position(tools):
    """A defender cares about what the opponent creates, and a forward about what it gives away."""
    [week] = tools.get_fixtures("Barton", 1)["gameweeks"]
    [match] = week["matches"]
    keeper, forward = tools.get_players(["Bartona", "Bartono"])["players"]
    assert match["attack"] != match["defence"]
    assert keeper["next_fixtures"][0].endswith(f"difficulty {match['defence']}")
    assert forward["next_fixtures"][0].endswith(f"difficulty {match['attack']}")


def test_no_match_and_two_matches_in_a_gameweek_are_shown(fake, make):
    moved = next(f for f in fake.fixtures if f["event"] == 11 and 1 in (f["team_h"], f["team_a"]))
    moved["event"] = 12
    first, second = make().get_fixtures("ASH", 2)["gameweeks"]
    assert (len(first["matches"]), len(second["matches"])) == (0, 2)


def test_search_leaves_out_injured_and_expensive_players(fake, make):
    fake.changes[player_id(1, 12)] = {"status": "i"}
    fake.changes[player_id(2, 12)] = {"now_cost": 61}
    fake.changes[player_id(3, 12)] = {"now_cost": 60, "total_points": 200}
    names = [p["name"] for p in make().find_players("FWD", 6.0, "points")["players"]]
    assert names[0] == "Colbym"
    assert not {"Ashfordm", "Bartonm"} & set(names)


def test_search_in_one_club(tools):
    assert {p["club"] for p in tools.find_players("DEF", 10, club="den")["players"]} == {"DEN"}


def test_sorting_only_accepts_known_columns(tools):
    with pytest.raises(ToolProblem):
        tools.find_players("DEF", 10, "id; DROP TABLE players")


def test_a_transfer_is_checked_against_the_real_squad(fake, make):
    fake.changes[player_id(6, 12)] = {"now_cost": 58}
    tools = make()
    result = tools.check_transfer(["Colbym"], ["Fenwaym"])
    assert result["problems"] == ["It costs 0.1 million too much."]
    assert tools.check_transfer(["Colbym"], ["Fenwayn"])["allowed"]


def test_a_player_from_a_search_can_be_used_in_a_transfer(fake, make):
    """The short name can fit two players, so the search has to give the full name as well."""
    fake.changes[player_id(6, 12)] = {"web_name": "Gomez", "first_name": "Diego", "second_name": "Gomez"}
    fake.changes[player_id(6, 2)] = {"web_name": "Gomez", "first_name": "Joe", "second_name": "Gomez"}
    tools = make()
    found = next(p for p in tools.find_players("FWD", 6.0, club="Fenway")["players"] if p["name"] == "Gomez")
    assert tools.check_transfer(["Colbym"], [found["full_name"]])["allowed"]
