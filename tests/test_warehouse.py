import gzip
import json
import sys
from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from fpl.api import FplApi, FplError
from fpl.page import make_page
from warehouse.__main__ import SQL, LoadProblem, load, main, report
from warehouse.files import write_files
from warehouse.report import likely_range

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


def lines(path):
    with gzip.open(path, "rt", encoding="utf-8") as file:
        return [json.loads(line) for line in file]


def files(fake, folder, **choices):
    return write_files(FplApi(fake), folder, now=NOW, pause=0, **choices)


ANSWERS = {
    "crowd": [("bought", 4, 20, 6.0, 4.0), ("bought", 5, 10, 9.0, 1.0), ("sold", 4, 20, 2.0, 3.0)],
    "twins": [(4, 1, 5.0, 3.0, 270, 200), (4, 2, 4.0, 4.0, 240, 210), (5, 3, 6.0, 3.0, 240, 190)],
    "bandwagons": [("Groß", "BHA", 6, 1_570_638, 10.67, 3.67)],
}


class FakeSnowflake:
    """Remembers what it was asked to do. The SQL itself is tested in Snowflake by checks.sql."""

    def __init__(self, problems=0):
        self.answers, self.done = ANSWERS | {"checks": [("two rows", problems)]}, []

    def cursor(self):
        return self

    def execute(self, statement):
        self.done.append(statement)
        return [(900,)]

    def execute_string(self, text, remove_comments):
        name = next(p.stem for p in SQL.glob("*.sql") if p.read_text(encoding="utf-8") == text)
        self.done.append(name)
        return [self.answers.get(name, [])]


def test_every_player_and_checked_match_is_written_with_the_time_it_was_read(fake, tmp_path):
    written = files(fake, tmp_path)
    players, matches = lines(written["players"]), lines(written["matches"])
    assert len(players) == 90
    assert players[0]["read_at"] == "2026-12-31T12:00:00+00:00"
    assert players[0]["club"] == "Ashford"
    # The current gameweek is not checked yet, so its points could still change.
    assert {row["match"]["round"] for row in matches} == set(range(1, fake.current))
    assert len(matches) == 90 * (fake.current - 1)


def test_one_lost_answer_is_asked_for_again_but_not_for_ever(fake, tmp_path, monkeypatch):
    monkeypatch.setattr("warehouse.files.time.sleep", lambda seconds: None)
    api = FplApi(fake)
    real, left = api.player_history, [1]

    def unstable(player):
        if left[0]:
            left[0] -= 1
            raise FplError("lost")
        return real(player)

    monkeypatch.setattr(api, "player_history", unstable)
    assert "matches" in write_files(api, tmp_path, now=NOW)
    left[0] = 3
    with pytest.raises(FplError):
        write_files(api, tmp_path, now=NOW)


def test_files_reach_the_stage_before_the_tables_are_made(fake, tmp_path):
    db = FakeSnowflake()
    assert "900 player matches." in load(db, files(fake, tmp_path))
    steps = ["put" if s.startswith("put") else s for s in db.done[:-1]]
    assert steps == ["tables", "put", "put", "load", "season", "checks"]


def test_a_failed_check_stops_the_load(fake, tmp_path):
    with pytest.raises(LoadProblem, match=r"two rows \(3\)"):
        load(FakeSnowflake(problems=3), files(fake, tmp_path))


def test_the_report_weighs_each_transfer_the_same(tmp_path):
    path = tmp_path / "crowd.json"
    text = report(FakeSnowflake(), path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["bought"] == {"times": 30, "before": 7.0, "after": 3.0}
    assert [w["gameweek"] for w in saved["weeks"]] == [4, 5]
    assert (saved["twins"]["crowd"], saved["twins"]["others"]) == (5.0, 3.33)
    assert "Groß" in text


def test_the_likely_range_is_wide_when_gameweeks_differ_and_narrow_when_they_agree():
    low, high = likely_range([(week, player, 5.0, 4.0) for week in range(10) for player in range(5)])
    assert (low, high) == (1.0, 1.0)
    low, high = likely_range([(week, player, 5.0, 4.0 + week % 2 * 2) for week in range(10) for player in range(5)])
    assert low < 0 < high


def test_the_saved_report_is_on_the_page_only_when_there_is_one(make, tmp_path, monkeypatch):
    monkeypatch.setattr("webbrowser.open", lambda address: None)
    monkeypatch.setattr("fpl.page.CROWD", tmp_path / "crowd.json")
    tools = make()
    assert '"crowd":null' in make_page(tools).read_text(encoding="utf-8")
    report(FakeSnowflake(), tmp_path / "crowd.json")
    assert "Groß" in make_page(tools).read_text(encoding="utf-8")


def test_a_report_without_enough_gameweeks_says_so(tmp_path):
    db = FakeSnowflake()
    db.answers = db.answers | {"twins": []}
    with pytest.raises(LoadProblem, match="too few gameweeks"):
        report(db, tmp_path / "crowd.json")
    assert not (tmp_path / "crowd.json").exists()


def test_the_connection_can_be_named_after_the_command(monkeypatch):
    used = []
    connector = SimpleNamespace(connect=lambda **how: used.append(how) or open_fake(), Error=RuntimeError)
    monkeypatch.setitem(sys.modules, "snowflake", SimpleNamespace(connector=connector))
    monkeypatch.setitem(sys.modules, "snowflake.connector", connector)
    monkeypatch.setattr("warehouse.__main__.report", lambda db, path: "done")
    assert main(["report", "--connection", "mine"]) == 0
    assert used[0]["connection_name"] == "mine"


@contextmanager
def open_fake():
    yield FakeSnowflake()
