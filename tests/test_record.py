import json
from datetime import UTC, datetime, timedelta

from fpl.database import query
from fpl.record import summary, update_record


def deadline(tools) -> datetime:
    [row] = query(tools.database, "SELECT deadline FROM gameweeks WHERE is_next")
    return datetime.fromisoformat(row["deadline"]).astimezone(UTC)


def test_forecasts_are_saved_only_in_the_two_days_before_the_deadline(make, tmp_path):
    tools, path = make(), tmp_path / "record.json"
    for wrong in (timedelta(days=3), timedelta(0), timedelta(hours=-1)):
        update_record(tools, path, deadline(tools) - wrong)
        assert json.loads(path.read_text(encoding="utf-8")) == {}
    update_record(tools, path, deadline(tools) - timedelta(hours=5))
    [week] = summary(json.loads(path.read_text(encoding="utf-8")))
    assert (week["gameweek"], week["result"]) == (11, None)
    assert week["count"] > 50


def test_a_saved_forecast_is_scored_once_and_never_changed(fake, make, tmp_path):
    tools, path = make(), tmp_path / "record.json"
    now = deadline(tools)
    update_record(tools, path, now - timedelta(hours=5))
    before = json.loads(path.read_text(encoding="utf-8"))["2026-11"]
    fake.play_until(11)
    assert "scored" not in update_record(make(), path, now + timedelta(days=2))  # FPL has not checked the points yet
    fake.play_until(12)
    tools = make()
    assert "scored gameweek 11" in update_record(tools, path, now + timedelta(days=4))
    after = json.loads(path.read_text(encoding="utf-8"))["2026-11"]
    assert after["forecasts"] == before["forecasts"]
    rows = query(tools.database, "SELECT player, points FROM appearances WHERE gameweek = 11")
    points = {str(r["player"]): r["points"] for r in rows}
    miss = sum(abs(points[p] - f[0]) for p, f in before["forecasts"].items()) / len(before["forecasts"])
    assert abs(after["result"]["miss"][0] - miss) < 0.001
    squares = [(points[p] - f[0]) ** 2 for p, f in before["forecasts"].items()]
    assert abs(after["result"]["rmse"][0] - (sum(squares) / len(squares)) ** 0.5) < 0.01
    assert "scored" not in update_record(tools, path, now + timedelta(days=4))


def test_players_who_may_not_play_are_left_out(fake, make):
    everyone = make().next_forecasts()
    injured = next(iter(everyone))
    fake.changes[injured] = {"status": "d", "chance_of_playing_next_round": 50}
    assert injured not in make().next_forecasts()


def test_an_unchanged_forecast_keeps_its_time(make, tmp_path):
    tools, path = make(), tmp_path / "record.json"
    update_record(tools, path, deadline(tools) - timedelta(hours=9))
    before = path.read_bytes()
    assert "nothing new" in update_record(tools, path, deadline(tools) - timedelta(hours=5))
    assert path.read_bytes() == before


def test_seasons_are_kept_apart(fake, make, tmp_path):
    path = tmp_path / "record.json"
    old = {
        "saved": "2026-01-01T10:00+00:00",
        "deadline": "2026-01-02T18:30:00Z",
        "forecasts": {"1": [2, 2], "2": [2, 2]},
    }
    path.write_text(json.dumps({"5": old}), encoding="utf-8")  # the first ones were saved without the season
    tools = make()
    assert "scored" not in update_record(tools, path, deadline(tools) - timedelta(hours=5))
    record = json.loads(path.read_text(encoding="utf-8"))
    assert list(record) == ["2025-5", "2026-11"]
    assert [w["gameweek"] for w in summary(record)] == [11]


def test_the_penalty_takers_are_saved_with_the_forecast(fake, make, tmp_path):
    fake.changes[8], fake.changes[9] = {"penalties_order": 1}, {"penalties_order": 2}
    tools, path = make(), tmp_path / "record.json"
    update_record(tools, path, deadline(tools) - timedelta(hours=9))
    assert json.loads(path.read_text(encoding="utf-8"))["2026-11"]["penalty_takers"] == [8]
    fake.changes[8], fake.changes[9] = {"penalties_order": 2}, {"penalties_order": 1}
    assert "saved" in update_record(make(), path, deadline(tools) - timedelta(hours=5))
    assert json.loads(path.read_text(encoding="utf-8"))["2026-11"]["penalty_takers"] == [9]
