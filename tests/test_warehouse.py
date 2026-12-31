import gzip
import json
from datetime import UTC, datetime

import pytest

from fpl.api import FplApi, FplError
from warehouse.__main__ import QUESTIONS, SQL, LoadProblem, ask, load
from warehouse.files import write_files

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


def lines(path):
    with gzip.open(path, "rt", encoding="utf-8") as file:
        return [json.loads(line) for line in file]


def files(fake, folder, **choices):
    return write_files(FplApi(fake), folder, now=NOW, pause=0, **choices)


class Answer(list):
    description = [("PLAYERS",), ("POINTS_AFTER",)]


class FakeSnowflake:
    """Remembers what it was asked to do. The SQL itself is tested in Snowflake by checks.sql."""

    def __init__(self, problems=0):
        self.problems, self.done = problems, []

    def cursor(self):
        return self

    def execute(self, statement):
        self.done.append(statement)
        return [(90, 900, 1)]

    def execute_string(self, text, remove_comments):
        name = next(p.stem for p in SQL.glob("*.sql") if p.read_text(encoding="utf-8") == text)
        self.done.append(name)
        return [Answer([("two rows", self.problems)] if name == "checks" else [("Most bought", 4.11), ("Few", None)])]


def test_every_player_and_checked_match_is_written_with_the_time_it_was_read(fake, tmp_path):
    written = files(fake, tmp_path)
    players, matches = lines(written["players"]), lines(written["matches"])
    assert len(players) == 90
    assert players[0]["read_at"] == "2026-12-31T12:00:00+00:00"
    assert players[0]["club"] == "Ashford"
    # The current gameweek is not checked yet, so its points could still change.
    assert {row["match"]["round"] for row in matches} == set(range(1, fake.current))
    assert len(matches) == 90 * (fake.current - 1)


def test_prices_alone_need_one_request(fake, tmp_path):
    assert list(files(fake, tmp_path, with_matches=False)) == ["players"]
    assert len(fake.asked) == 1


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
    assert "900 player matches and prices from 1 day." in load(db, files(fake, tmp_path))
    steps = ["put" if s.startswith("put") else s for s in db.done[:-1]]
    assert steps == ["tables", "put", "put", "load", "season", "checks"]


def test_a_failed_check_stops_the_load(fake, tmp_path):
    with pytest.raises(LoadProblem, match=r"two rows \(3\)"):
        load(FakeSnowflake(problems=3), files(fake, tmp_path, with_matches=False))


def test_an_answer_is_shown_as_a_table():
    assert ask(FakeSnowflake(), QUESTIONS[0]).splitlines() == [
        "players      points after",
        "Most bought  4.11",
        "Few",
    ]
