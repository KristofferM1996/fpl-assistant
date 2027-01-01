"""Makes one web page with the team, the best transfers and the fixtures. It works without a server or internet."""

import json
import sqlite3
import webbrowser
from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from fpl.backtest import FIRST_UNSEEN, backtest, by_week, rmse, said_and_got, usual_range
from fpl.database import query, sql
from fpl.record import read, summary
from fpl.team import MAX_PER_CLUB, best_line_up
from fpl.tools import SAVED, Tools

HERE = Path(__file__).parent
EXAMPLE = HERE / "example.json"
CROWD = HERE.parent / "record" / "crowd.json"
MANAGER = HERE.parent / "record" / "manager.json"
TOGETHER = 3  # transfers
AHEAD = 3  # gameweeks


def make_page(tools: Tools, example_file: str | None = None, record_file: str | None = None) -> Path:
    if not example_file:
        path = tools.database.parent / "page.html"
        path.write_text(render(collect(tools) | _found()), encoding="utf-8", newline="\n")
        webbrowser.open(path.resolve().as_uri())
        return path
    example = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    path = Path(example_file)
    with TemporaryDirectory() as folder:
        data = collect(example_tools(tools, example, Path(folder) / "example.db"))
    data |= {
        "example": True,
        "conversations": example["conversations"],
        "answered": example["answered"],
        "answered_gameweek": example["gameweek"],
    } | _found()
    if record_file:
        data["record"] = summary(read(Path(record_file)))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(data), encoding="utf-8", newline="\n")
    return path


def example_tools(tools: Tools, example: dict, path: Path) -> Tools:
    """The same data with the example team, in a copy, so that your own team is neither shown nor changed."""
    squad = example_squad(query(tools.database, sql("players")), example["squad"])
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
    result = Tools(path, tools.sections, tools.embedder)
    # The best line-up starts, as it would for someone who looks after the team.
    team = line_up([_card(p) for p in result.get_my_team()["players"]])
    order = [p["id"] for p in team["starts"] + team["bench"]]
    with closing(sqlite3.connect(path)) as db, db:
        db.executemany(
            "UPDATE squad SET slot = ?, is_captain = ?, is_vice = ? WHERE player = ?",
            [(slot, slot == 1, slot == 2, player) for slot, player in enumerate(order, 1)],
        )
    return result


def example_squad(players: list[dict], wanted: list[dict]) -> list[int]:
    """The example players, found by the number they keep from season to season. One who is no longer in the league is
    replaced by the most popular player in his position, so that the page is still made every day."""
    by_code = {p["code"]: p for p in players}
    squad = {w["code"]: by_code[w["code"]] for w in wanted if w["code"] in by_code}
    popular = sorted(players, key=lambda p: -p["selected_by"])
    for w in wanted:
        if w["code"] not in squad:
            clubs = Counter(p["club_id"] for p in squad.values())
            taken = {p["id"] for p in squad.values()}
            squad[w["code"]] = next(
                p
                for p in popular
                if p["position"] == w["position"] and p["id"] not in taken and clubs[p["club_id"]] < MAX_PER_CLUB
            )
    return [squad[w["code"]]["id"] for w in wanted]


def collect(tools: Tools) -> dict:
    """Everything the page shows."""
    team = tools.get_my_team()
    squad = [_card(p) for p in team["players"]]
    cards = {p["id"]: p for p in squad}

    def after(out: list[int], new: list[dict]) -> dict:
        cards.update((p["id"], p) for p in new)
        return _ids(line_up([p for p in squad if p["id"] not in out] + new))

    transfers = []
    for option in tools.transfer_options(AHEAD, 4):
        new = _card(option["in"])
        transfers.append(option | {"in": new["id"], "team": after([option["out"]], [new])})
    plans = []
    for plan in tools.transfer_plans(AHEAD, TOGETHER, fewest=2):
        out, new = [p["id"] for p in plan["out"]], [_card(p) for p in tools.show_players(plan["in"], AHEAD)]
        plans.append(
            {"out": out, "in": [p["id"] for p in new], "team": after(out, new), "bank": plan["bank"] / 10}
            | {"gain": round(plan["gain"], 1), "cost": plan["cost"], "net_gain": round(plan["net_gain"], 1)}
        )
    tested = tools.tested()
    for card in cards.values():
        if card["status"] == "available" and len(card["next_fixtures"]) and " and " not in card["next_fixtures"][0]:
            card["range"] = usual_range(tested, card["expected_points"][0]) if card["expected_points"][0] else None
    weeks = by_week(tested)
    unseen = [w for w in weeks if w["gameweek"] >= FIRST_UNSEEN]
    return {
        "example": False,
        "gameweek": team["next_gameweek"],
        "deadline": team["next_deadline"],
        "data_from": team["data_from"],
        "bank": team["bank"],
        "free_transfers": team["free_transfers_next_gameweek"],
        "ahead": len(team["players"][0]["expected_points"]),
        "saved": SAVED,
        "players": cards,
        "team": _ids(line_up(squad)),
        "transfers": transfers,
        "plans": plans,
        "fixtures": tools.fixture_grid(6),
        "backtest": {
            "unseen_from": FIRST_UNSEEN,
            "weeks": [{"gameweek": w["gameweek"], "rmse": [round(m, 3) for m in w["rmse"]]} for w in weeks],
            "unseen": [round(m, 2) for m in rmse(unseen)],
            "said_and_got": [[[round(v, 2) for v in g] for g in groups] for groups in said_and_got(tested)],
            "methods": [
                {"name": name, "rmse": round(root, 2), "miss": round(miss, 2), "order": round(order, 2), "count": count}
                for (name, miss, order, count), root in zip(backtest(weeks), rmse(weeks), strict=True)
            ],
        },
        "conversations": [],
        "record": None,
        "crowd": None,
        "manager": None,
    }


def _found() -> dict:
    """What python -m warehouse report and python -m fpl simulate found. The page does not do that work itself."""
    return {
        name: json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        for name, path in (("crowd", CROWD), ("manager", MANAGER))
    }


def _ids(team: dict) -> dict:
    """The line-up with numbers only, since the same player is in many of them."""
    return team | {k: [p["id"] for p in team[k]] for k in ("starts", "bench")}


def _card(player: dict) -> dict:
    keep = ("id", "name", "full_name", "club", "position", "price", "status", "news")
    keep += ("expected_points", "next_fixtures")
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
