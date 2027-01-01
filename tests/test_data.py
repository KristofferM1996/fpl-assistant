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


def test_two_matches_in_one_gameweek_are_two_rows(fake, make):
    extra = dict(fake.fixtures[0], id=999, event=2)
    fake.fixtures.append(extra)
    tools, who = make(), player_id(extra["team_h"], 0)
    double = [r for r in rows_for(tools, who) if r["gameweek"] == 2]
    assert len(double) == 2
    assert {r["minutes"] for r in double} == {90}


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
    fake.play_until(15)
    team = make().get_my_team()
    assert team["next_gameweek"] is None
    assert "the season is over" in show_team(team)


def rows_for(tools, player):
    return query(tools.database, "SELECT * FROM appearances WHERE player = ? ORDER BY fixture", (player,))


def test_an_empty_database_after_a_failed_first_update_says_what_to_do(fake, tmp_path):
    path = tmp_path / "fpl.db"
    fake.broken.add("fixtures")
    with pytest.raises(FplError):
        update(path, FplApi(fake))
    with pytest.raises(FplError, match="There is no data yet"):
        query(path, "SELECT * FROM facts")


def test_data_from_an_older_version_says_what_to_do(tools):
    with sqlite3.connect(tools.database) as db:
        db.execute("PRAGMA user_version = 1")
    db.close()
    with pytest.raises(FplError, match="another version"):
        tools.get_my_team()


def test_fpl_is_asked_again_when_it_is_busy():
    answers = [503, 429, 200]
    api = FplApi(httpx2.MockTransport(lambda request: httpx2.Response(answers.pop(0), json={"fine": 1})))
    assert api.season() == {"fine": 1}


def test_the_last_five_matches_do_not_count_one_that_is_not_played(fake, make):
    for fixture in fake.fixtures:
        if fixture["event"] == 10 and 1 in (fixture["team_h"], fixture["team_a"]):
            playing = {fixture["team_h"], fixture["team_a"]}
        elif fixture["event"] == 10:
            fixture["finished"] = False
    waiting = next(c for c in range(1, 7) if c not in playing)
    players = {p["id"]: p for p in query(make().database, sql("players"))}
    assert players[player_id(1, 5)]["last5_minutes"] == players[player_id(waiting, 5)]["last5_minutes"] == 450


def test_a_gameweek_is_not_whole_before_every_match_is_played(fake, make):
    fake.fixtures[9 * 3]["finished"] = False  # one match in gameweek 10
    rows = query(make().database, sql("history"))
    assert {r["gameweek"] for r in rows if not r["whole_week"]} == {10}


def test_matches_for_a_former_club_keep_that_club_also_against_the_new_one(fake, make):
    who = player_id(6, 14)
    fake.changes[who] = {"played_for": 1}
    tools = make()
    assert {r["club"] for r in rows_for(tools, who)} == {1}
    history = [r for r in query(tools.database, sql("history")) if r["player"] == who]
    assert len(history) == 10
    assert sum(r["opponent"] == 6 for r in history) == 2


def test_nothing_strange_from_fpl_stops_the_update(fake, make):
    fake.changes[90] = {"element_type": 5}  # FPL had managers as players one season
    fake.fixtures = [f for f in fake.fixtures if f["event"] != 15]
    players = query(make().database, "SELECT id FROM players")
    assert len(players) == 89
    fake.current, fake.fixtures = 0, []
    fake.year = 2027
    make(None)


def test_a_new_season_forgets_the_team_since_the_number_can_be_someone_elses(fake, make):
    tools = make()
    fake.year = 2027
    fake.asked.clear()
    assert "new season" in update(tools.database, FplApi(fake))
    assert not [p for p in fake.asked if p.startswith("entry")]


def test_a_team_that_started_late_bought_at_the_prices_then(fake, make):
    fake.changes[fake.squad[0]] = {"now_cost": 60, "cost_change_start": 20}
    started_first = make().get_my_team()["players"][0]
    fake.started = 4  # when the made-up history says he cost 5.0, and not 4.0
    started_late = make().get_my_team()["players"][0]
    assert (started_first["selling_price"], started_late["selling_price"]) == (5.0, 5.5)
