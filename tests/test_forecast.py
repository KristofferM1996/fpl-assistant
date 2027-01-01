import sqlite3

import pytest
from fake_fpl import TEAM, player_id

from fpl.api import FplApi
from fpl.backtest import (
    FIRST_TEST,
    GROUPS,
    METHODS,
    backtest,
    by_week,
    correlation,
    guesses,
    ranks,
    report,
    rmse,
    said_and_got,
    usual_range,
)
from fpl.database import query, sql, update
from fpl.forecast import Forecast, lost_for_goals
from fpl.tools import ToolProblem


def row(gameweek, player, position="MID", club=1, opponent=2, home=True, **numbers):
    usual = {"minutes": 90, "points": 2, "goals": 0, "assists": 0, "clean_sheets": 0, "conceded": 0, "xg": 0, "xa": 0}
    who = {"gameweek": gameweek, "player": player, "position": position, "club": club}
    return who | {"opponent": opponent, "home": home} | usual | numbers


def history(tools):
    return query(tools.database, sql("history"))


def test_points_lost_for_goals():
    assert lost_for_goals(0) == 0
    # Two goals or three cost 1 point and four or five cost 2, added up with the Poisson chances for 2 goals.
    assert lost_for_goals(2) == pytest.approx(0.7546, abs=0.001)


def test_a_player_who_only_plays_scores_two_points():
    rows = [row(week, 1) for week in range(1, 6)]
    assert Forecast(rows).points(1, 2, True) == pytest.approx(2 + 0, abs=0.4)


def test_chances_count_and_not_lucky_goals():
    rows = []
    for week in range(1, 11):
        rows.append(row(week, 1, xg=0.6))
        rows.append(row(week, 2, xg=0.1, goals=1, points=7))
    forecast = Forecast(rows)
    assert forecast.points(1, 2, True) > forecast.points(2, 2, True)


def test_one_good_match_does_not_decide():
    rows = [row(week, player, xg=0.1) for week in range(1, 11) for player in range(1, 20)]
    rows.append(row(10, 99, xg=2.0))
    forecast = Forecast(rows)
    assert forecast.points(99, 2, True) < 2 + 5 * 1.0


def test_a_player_who_has_stopped_playing_has_no_forecast():
    rows = [row(week, 1, minutes=90 if week < 5 else 0) for week in range(1, 11)]
    assert Forecast(rows).points(1, 2, True) is None
    assert Forecast(rows).points(12345, 2, True) is None


def test_weak_opponents_are_better_for_forwards_and_defenders(tools):
    forecast = Forecast(history(tools))
    forward, defender = player_id(3, 14), player_id(3, 3)
    fenway, ashford = 6, 1  # the worst and the best club
    assert forecast.points(forward, fenway, True) > forecast.points(forward, ashford, True)
    assert forecast.points(defender, fenway, True) > forecast.points(defender, ashford, True)


def test_the_test_never_looks_at_the_answer(fake, make):
    """Changing what happens in the last gameweek must not change the forecast for it."""
    fake.play_until(14)
    rows = history(make())
    seen = []
    changed = [r | ({"xg": 9.0} if r["gameweek"] == 14 else {}) for r in rows]
    for version in (rows, changed):
        seen.append([(name, round(miss, 9), count) for name, miss, _, count in backtest(by_week(guesses(version, 14)))])
    assert seen[0] == seen[1]
    assert seen[0][0][2] == 90


def test_the_report_needs_enough_gameweeks(fake, make):
    assert str(FIRST_TEST) in report(history(make()))
    fake.play_until(13)
    assert "Forecast" in report(history(make()))


def test_ranks_and_correlation():
    assert ranks([5, 1, 5]) == [1.5, 0, 1.5]
    assert correlation([1, 2, 3], [2, 4, 6]) == pytest.approx(1)
    assert correlation([1, 1], [2, 3]) == 0


def test_the_best_transfer_is_found_and_allowed(fake, make):
    star = player_id(6, 7)  # a midfielder who suddenly gets all the chances
    fake.changes[star] = {"extra_xg": 1.5}
    tools = make()
    best = tools.suggest_transfers()["suggestions"][0]
    assert best["in"] == "Fenwayh"
    assert best["gain"] > 3
    assert tools.check_transfer([best["out"]], [best["in_full_name"]])["allowed"]


def test_injured_and_expensive_players_are_not_suggested(fake, make):
    fake.changes[player_id(6, 7)] = {"extra_xg": 1.5, "status": "i", "chance_of_playing_next_round": 0}
    fake.changes[player_id(6, 8)] = {"extra_xg": 1.5, "now_cost": 58}  # 5.0 + 0.7 in the bank is not enough
    names = {s["in"] for s in make().suggest_transfers(count=10)["suggestions"]}
    assert not {"Fenwayh", "Fenwayi"} & names


def test_a_doubtful_player_is_expected_to_get_less(fake, make):
    who = ["Ashfordo"]
    fit = make().get_players(who)["players"][0]["expected_points"]
    fake.changes[player_id(1, 14)] = {"status": "d", "chance_of_playing_next_round": 50}
    doubtful = make().get_players(who)["players"][0]["expected_points"]
    assert doubtful[0] == pytest.approx(fit[0] / 2, abs=0.06)


def test_strange_numbers_are_refused(tools):
    with pytest.raises(ToolProblem):
        tools.suggest_transfers(gameweeks=0)


def test_a_database_from_an_older_version_is_built_again(fake, make):
    tools = make()
    with sqlite3.connect(tools.database) as db:
        db.execute("ALTER TABLE appearances DROP COLUMN conceded")
        db.execute("PRAGMA user_version = 1")
    db.close()
    fake.asked.clear()
    update(tools.database, FplApi(fake))
    assert "event/1/live" in fake.asked
    assert f"entry/{TEAM}/history" in fake.asked  # the team is still known
    assert tools.suggest_transfers()["expected_points_without_transfer"] > 0


def test_every_gameweek_with_enough_matches_before_it_is_tested(fake, make):
    fake.play_until(14)
    rows = history(make())
    weeks = by_week(guesses(rows))
    assert [w["gameweek"] for w in weeks] == list(range(FIRST_TEST, 15))
    assert backtest(weeks)[0][3] == sum(w["count"] for w in weeks)


def test_a_big_miss_counts_more_in_the_typical_miss():
    weeks = [{"count": 3, "rmse": [1.0, 2.0, 0.0]}, {"count": 1, "rmse": [5.0, 2.0, 0.0]}]
    assert [round(m, 3) for m in rmse(weeks)] == [2.646, 2.0, 0.0]  # the square root of (3 * 1 + 1 * 25) / 4
    assert rmse([]) == []


def test_every_forecast_is_in_one_group(fake, make):
    fake.play_until(14)
    rows = history(make())
    tested = guesses(rows)
    weeks, groups = by_week(tested), said_and_got(tested)
    assert len(groups) == len(METHODS)
    for method, points in enumerate(groups):
        said = [s for s, _ in points]
        assert len(points) == GROUPS and said == sorted(said), method
    count = sum(w["count"] for w in weeks)
    sizes = [count * (g + 1) // GROUPS - count * g // GROUPS for g in range(GROUPS)]
    totals = [sum(got * n for (_, got), n in zip(points, sizes, strict=True)) for points in groups]
    assert max(totals) - min(totals) < 1e-6  # the same matches, only in another order
    assert said_and_got(guesses(rows, 99)) == []


def test_a_gameweek_that_is_being_played_is_not_tested_yet(fake, make):
    fake.play_until(14)
    next(f for f in fake.fixtures if f["event"] == 14)["finished"] = False
    assert max(week for week, _ in guesses(history(make()))) == 13


def test_every_forecast_counts_the_same_in_the_average_miss():
    weeks = [{"count": 3, "miss": [1, 1, 1], "order": [0, 0, 0]}, {"count": 1, "miss": [5, 1, 1], "order": [1, 0, 0]}]
    name, miss, order, count = backtest(weeks)[0]
    assert (miss, order, count) == (2, 0.25, 4)


def test_the_first_matches_can_end_without_a_chance_for_the_away_teams():
    forecast = Forecast([row(1, 1, xg=1.0), row(1, 2, club=2, opponent=1, home=False, xg=0)])
    assert 1 < forecast.home_factor < 1.2
    assert forecast.points(1, 2, False) > 0


def test_a_player_who_has_moved_is_judged_with_the_defence_of_his_new_club():
    rows = []
    for week in range(1, 11):
        rows.append(row(week, 1, "DEF", club=1, opponent=3))
        rows += [row(week, 7, club=3, opponent=1, xg=0.2), row(week, 8, club=3, opponent=2, xg=3.0)]
    forecast = Forecast(rows)
    assert forecast.points(1, 3, True, club=1) > forecast.points(1, 3, True, club=2)


def test_the_usual_range_is_wider_than_one_number(fake, make):
    weeks = [(week, [(i % 10, (i / 100, 0, 0)) for i in range(500)]) for week in range(4, 6)]
    low, high = usual_range(weeks, 2.0)
    assert low in (0, 1) and high in (8, 9)  # 0 to 9 are equally common
    assert usual_range([], 2.0) is None
