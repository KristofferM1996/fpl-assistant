import sqlite3

import pytest
from fake_fpl import TEAM, player_id

from fpl.api import FplApi
from fpl.backtest import FIRST_TEST, GROUPS, METHODS, backtest, by_week, correlation, ranks, report, rmse, said_and_got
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
        seen.append([(name, round(miss, 9), count) for name, miss, _, count in backtest(version, first=14)])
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
    weeks = by_week(rows)
    assert [w["gameweek"] for w in weeks] == list(range(FIRST_TEST, 15))
    assert backtest(rows)[0][3] == sum(w["count"] for w in weeks)


def test_a_big_miss_counts_more_in_the_typical_miss():
    weeks = [{"count": 3, "rmse": [1.0, 2.0, 0.0]}, {"count": 1, "rmse": [5.0, 2.0, 0.0]}]
    assert [round(m, 3) for m in rmse(weeks)] == [2.646, 2.0, 0.0]  # the square root of (3 * 1 + 1 * 25) / 4
    assert rmse([]) == []


def test_every_forecast_is_in_one_group(fake, make):
    fake.play_until(14)
    rows = history(make())
    weeks, groups = by_week(rows), said_and_got(rows)
    assert len(groups) == len(METHODS)
    for method, points in enumerate(groups):
        said = [s for s, _ in points]
        assert len(points) == GROUPS and said == sorted(said), method
    count = sum(w["count"] for w in weeks)
    sizes = [count * (g + 1) // GROUPS - count * g // GROUPS for g in range(GROUPS)]
    totals = [sum(got * n for (_, got), n in zip(points, sizes, strict=True)) for points in groups]
    assert max(totals) - min(totals) < 1e-6  # the same matches, only in another order
    assert said_and_got(rows, first=99) == []
