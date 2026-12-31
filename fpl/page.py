"""Makes one web page with the team, the best transfers and the fixtures. It works without a server or internet."""

import copy
import json
import sqlite3
import webbrowser
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from fpl.backtest import FIRST_UNSEEN, backtest, by_week, rmse, said_and_got
from fpl.database import query, sql
from fpl.record import summary
from fpl.team import best_line_up
from fpl.tools import Tools

HERE = Path(__file__).parent
EXAMPLE = HERE / "example.json"
CROWD = HERE.parent / "record" / "crowd.json"
AHEAD = 3  # gameweeks


def make_page(tools: Tools, example_file: str | None = None, record_file: str | None = None) -> Path:
    if not example_file:
        path = tools.database.parent / "page.html"
        path.write_text(render(collect(tools) | {"crowd": _crowd()}), encoding="utf-8", newline="\n")
        webbrowser.open(path.resolve().as_uri())
        return path
    example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    path = Path(example_file)
    with TemporaryDirectory() as folder:
        data = collect(example_tools(tools, example, Path(folder) / "example.db"))
    data |= {
        "crowd": _crowd(),
        "example": True,
        "conversations": example["conversations"],
        "answered": example["answered"],
    }
    if record_file:
        data["record"] = summary(json.loads(Path(record_file).read_text(encoding="utf-8")))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(data), encoding="utf-8", newline="\n")
    return path


def example_tools(tools: Tools, example: dict, path: Path) -> Tools:
    """The same data with the example team, in a copy, so that your own team is neither shown nor changed."""
    squad = [p["id"] for p in tools._find(example["squad"])]
    with closing(sqlite3.connect(tools.database)) as source, closing(sqlite3.connect(path)) as target:
        source.backup(target)
        with target:
            target.execute("DELETE FROM squad")
            target.executemany(
                "INSERT INTO squad SELECT id, ?, 0, 0, price FROM players WHERE id = ?",
                [(slot, player) for slot, player in enumerate(squad, 1)],
            )
            target.execute("DELETE FROM facts WHERE name = 'team'")
            target.executemany(
                "INSERT OR REPLACE INTO facts VALUES (?, ?)",
                [("bank", example["bank"]), ("free_transfers", 1), ("chips_used", ""), ("squad_gameweek", 0)],
            )
    result = copy.copy(tools)
    result.database = path
    # The best line-up starts, as it would for someone who looks after the team.
    team = line_up([_card(p) for p in result.get_my_team()["players"]])
    order = [p["full_name"] for p in team["starts"] + team["bench"]]
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany(
            "UPDATE squad SET slot = ?, is_captain = ?, is_vice = ? "
            "WHERE player = (SELECT s.player FROM squad AS s JOIN players AS p ON p.id = s.player WHERE full_name = ?)",
            [(slot, slot == 1, slot == 2, name) for slot, name in enumerate(order, 1)],
        )
    return result


def collect(tools: Tools) -> dict:
    """Everything the page shows."""
    team = tools.get_my_team()
    squad = [_card(p) for p in team["players"]]
    cards = {p["full_name"]: p for p in squad}
    transfers = []
    for option in tools.transfer_options(AHEAD, 4):
        new = _card(option["in"])
        cards[new["full_name"]] = new
        after = [p for p in squad if p["full_name"] != option["out"]] + [new]
        transfers.append(option | {"in": new["full_name"], "team": _names(line_up(after))})
    history = query(tools.database, sql("history"))
    weeks = by_week(history)
    unseen = [w for w in weeks if w["gameweek"] >= FIRST_UNSEEN]
    return {
        "example": False,
        "gameweek": team["next_gameweek"],
        "deadline": team["next_deadline"],
        "data_from": team["data_from"],
        "bank": team["bank"],
        "free_transfers": team["free_transfers_next_gameweek"],
        "ahead": AHEAD,
        "players": cards,
        "team": _names(line_up(squad)),
        "transfers": transfers,
        "fixtures": tools.fixture_grid(6),
        "backtest": {
            "unseen_from": FIRST_UNSEEN,
            "weeks": [{"gameweek": w["gameweek"], "rmse": [round(m, 3) for m in w["rmse"]]} for w in weeks],
            "unseen": [round(m, 2) for m in rmse(unseen)],
            "said_and_got": [[[round(v, 2) for v in g] for g in groups] for groups in said_and_got(history)],
            "methods": [
                {"name": name, "rmse": round(root, 2), "miss": round(miss, 2), "order": round(order, 2), "count": count}
                for (name, miss, order, count), root in zip(backtest(history), rmse(weeks), strict=True)
            ],
        },
        "conversations": [],
        "record": None,
        "crowd": None,
    }


def _crowd() -> dict | None:
    """What python -m warehouse report found. The page does not need Snowflake itself."""
    return json.loads(CROWD.read_text(encoding="utf-8")) if CROWD.exists() else None


def _names(team: dict) -> dict:
    """The line-up with names only, since the same player is in many of them."""
    return team | {k: [p["full_name"] for p in team[k]] for k in ("starts", "bench")}


def _card(player: dict) -> dict:
    keep = ("name", "full_name", "club", "position", "price", "news", "expected_points", "next_fixtures")
    card = {k: player[k] for k in keep}
    return card | {k: card[k][:AHEAD] for k in ("expected_points", "next_fixtures")}


def line_up(squad: list[dict]) -> dict:
    """The best line-up for the next gameweek, with the captain first."""

    def points(player: dict) -> float:
        return next(iter(player["expected_points"]), 0)

    chosen = best_line_up([(p["position"], points(p)) for p in squad])
    starts = [squad[i] for i in chosen]
    bench = sorted(
        (p for i, p in enumerate(squad) if i not in chosen), key=lambda p: (p["position"] != "GKP", -points(p))
    )
    return {"starts": starts, "bench": bench, "points": round(sum(map(points, starts)) + points(starts[0]), 1)}


def render(data: dict) -> str:
    # Inside a script element, < could end it too early. Everywhere else the page only uses text, never HTML.
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return (HERE / "page.html").read_text(encoding="utf-8").replace("__DATA__", text)
