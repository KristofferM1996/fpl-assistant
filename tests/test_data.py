import sqlite3

import httpx2
import pytest
from fake_fpl import TEAM, player_id

from fpl.__main__ import show_team
from fpl.api import FplApi, FplError
from fpl.database import query, sql, update


def difficulty(tools) -> dict:
    return {(d["club"], d["venue"]): d for d in query(tools.database, sql("difficulty"))}


def test_final_gameweeks_are_only_read_once(fake, make):
    make()
    first = [p for p in fake.asked if p.startswith("event")]
    assert len(first) == 10
    fake.asked.clear()
    make()
    assert [p for p in fake.asked if p.startswith("event")] == ["event/10/live"]


def test_a_failure_halfway_keeps_the_old_data(fake, make):
    tools = make()
    before = query(tools.database, "SELECT * FROM players")
    fake.changes[1] = {"now_cost": 99}
    fake.broken.add("event/10/live")
    with pytest.raises(FplError, match="closes for a while"):
        update(tools.database, FplApi(fake), TEAM)
    assert query(tools.database, "SELECT * FROM players") == before


def test_no_connection_gives_a_message(tmp_path):
    def fail(request):
        raise httpx2.ConnectError("no network")

    with pytest.raises(FplError, match="Could not read"):
        update(tmp_path / "x.db", FplApi(httpx2.MockTransport(fail)))


def test_the_assistant_cannot_change_the_database(tools):
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        query(tools.database, "DELETE FROM players")


def test_a_missing_database_says_what_to_do(tmp_path):
    with pytest.raises(FplError, match="python -m fpl update"):
        query(tmp_path / "none.db", "SELECT 1")


def test_difficulty_comes_from_what_the_opponent_creates_and_gives_away(tools):
    ratings = difficulty(tools)
    assert ratings[(6, "home")]["attack"] == 1  # Fenway gives away most, so it is easy to score there
    assert ratings[(1, "home")]["attack"] == 5
    assert ratings[(1, "away")]["defence"] == 5  # Ashford creates most, so a clean sheet is hard
    assert ratings[(6, "away")]["defence"] == 1


def test_goals_from_a_former_club_are_not_given_to_the_new_one(fake, make):
    # He is at Fenway now, but played every match for Ashford.
    fake.changes[player_id(6, 14)] = {"played_for": 1}
    fenway = difficulty(make())[(6, "home")]
    assert fenway["played"] == 5
    # 14 of 15 players are left, and only the match against Ashford can have him on the wrong side.
    assert fenway["created"] < 1.4 + 0.05


def test_two_matches_in_one_gameweek_are_left_out_of_the_averages(fake, make):
    extra = dict(fake.fixtures[0], id=999, event=2)
    fake.fixtures.append(extra)
    tools = make()
    [row] = query(
        tools.database,
        "SELECT COUNT(*) AS n FROM appearances WHERE gameweek = 2 AND fixture IS NULL AND player = ?",
        (player_id(extra["team_h"], 0),),
    )
    assert row["n"] == 1


def test_after_a_free_hit_the_old_squad_is_used(fake, make):
    fake.chips = [{"event": 10, "name": "freehit"}]
    make()
    assert f"entry/{TEAM}/event/9/picks" in fake.asked


def test_the_team_number_is_remembered(fake, make):
    make()
    fake.asked.clear()
    make(None)
    assert f"entry/{TEAM}/history" in fake.asked


def test_a_wrong_team_number_is_explained():
    api = FplApi(httpx2.MockTransport(lambda request: httpx2.Response(404)))
    with pytest.raises(FplError, match="no team with that number"):
        api.team_history(1)


def test_everything_still_works_after_the_last_gameweek(fake, make):
    fake.current = 15
    for fixture in fake.fixtures:
        fixture["finished"] = True
    team = make().get_my_team()
    assert team["next_gameweek"] is None
    assert "the season is over" in show_team(team)
