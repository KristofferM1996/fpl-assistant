from fake_fpl import TEAM, player_id

from fpl.api import FplApi
from fpl.database import query, sql
from fpl.manager import ASSISTANT, STRATEGIES, Season, first_squad, play, read_season, report, score, simulate


def season(fake) -> dict:
    fake.play_until(12)
    return read_season(FplApi(fake), pause=0)


def test_the_season_is_the_same_as_in_the_database(fake, make):
    read = season(fake)["matches"]
    rows = query(make(TEAM).database, sql("history"))
    who = ("gameweek", "player", "club", "opponent", "position")
    assert {tuple(m[k] for k in who) for m in read} == {
        tuple(r[k] for k in who)
        for r in rows
        if r["gameweek"] < 12  # the last one is not checked yet
    }


def test_nobody_sees_the_future(fake):
    matches = season(fake)["matches"]
    changed = [m | ({"points": 50, "xg": 9.0, "minutes": 1} if m["gameweek"] >= 8 else {}) for m in matches]
    assert Season(matches).before(8)["values"] == Season(changed).before(8)["values"]


def test_a_manager_follows_the_rules(fake):
    fake.changes[player_id(6, 7)] = {"extra_xg": 1.5}
    data = Season(season(fake)["matches"])
    squad = first_squad(data, 4, seed=1)
    assert len(squad) == 15
    assert sum(squad.values()) <= 1000
    assert squad == first_squad(data, 4, seed=1)
    weeks = {name: play(data, squad, name, 0.05, 4, 11) for name in STRATEGIES}
    assert all(len(w) == 8 for w in weeks.values())
    assert sum(w["transfers"] for w in weeks["No transfers"]) == 0
    made = [w["transfers"] for w in weeks[ASSISTANT]]
    assert all(sum(made[:n]) <= n for n in range(1, 9))
    assert sum(w["paid"] for w in weeks[ASSISTANT]) == 0


class Results:
    def __init__(self, **played):
        self.played = played

    def result(self, player, week):
        return self.played.get(player, (2, 90))


def players(text):
    return [{"id": f"{name}{i}", "position": name} for i, name in enumerate(text.split())]


def test_the_bench_comes_in_when_the_formation_allows_it():
    line_up = players("MID GKP DEF DEF DEF MID MID MID MID FWD FWD")
    bench = [{"id": "keeper", "position": "GKP"}, {"id": "mid", "position": "MID"}, {"id": "def", "position": "DEF"}]
    # A defender is missing with only three in the team, so the midfielder who is first on the bench must wait.
    result = score(line_up, bench, Results(DEF2=(0, 0), mid=(9, 90), **{"def": (5, 90)}), 1)
    assert result == {"points": 10 * 2 + 5 + 2, "captain": 2, "bench": 2 + 9}


def test_the_vice_captain_takes_over():
    line_up = players("FWD MID GKP DEF DEF DEF DEF MID MID MID FWD")
    result = score(line_up, [], Results(FWD0=(0, 0), MID1=(7, 90)), 1)
    assert result["captain"] == 7
    assert result["points"] == 9 * 2 + 7 + 7


def test_the_report_is_saved(fake, tmp_path):
    data = season(fake)
    text = report(data, 0.05, tmp_path / "manager.json", squads=2, workers=1)
    assert all(name in text for name in STRATEGIES)
    assert (tmp_path / "manager.json").exists()
    runs = simulate(data["matches"], (0.05, 5.0), 4, 6, squads=1, workers=1)
    assert (ASSISTANT, 5.0) in runs and ("Best form", 5.0) not in runs
    assert "nothing to play" in report(data | {"matches": []}, 1, tmp_path / "none.json")
