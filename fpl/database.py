"""The local SQLite database: filled from the FPL API, and opened read-only by the assistant."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from fpl.api import FplApi, FplError
from fpl.team import free_transfers, purchase_prices

DATABASE = Path(__file__).parent.parent / "data" / "fpl.db"
VERSION = 3  # raise this when schema.sql changes, and the next update builds the database again
SQL = Path(__file__).parent / "sql"
POSITIONS = {1: "GKP", 2: "DEF", 3: "MID", 4: "FWD"}


def sql(name: str) -> str:
    return (SQL / f"{name}.sql").read_text(encoding="utf-8")


def query(path: Path, statement: str, values: tuple = ()) -> list[dict]:
    """Runs one query on a connection that SQLite itself keeps from changing anything."""
    if not path.exists():
        raise FplError("There is no data yet. Run: python -m fpl update")
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        # 0 means that the first update failed, so the file is empty
        if (version := db.execute("PRAGMA user_version").fetchone()[0]) != VERSION:
            what = "The data is from another version of the program" if version else "There is no data yet"
            raise FplError(f"{what}. Run: python -m fpl update")
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(statement, values)]


def update(path: Path, api: FplApi, team: int | None = None) -> str:
    """Gets new data. Everything is saved in one transaction, so a failure leaves the old data as it was."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN")
        known_team = _prepare(db)
        team = team or known_team
        season, fixtures = api.season(), api.fixtures()
        start = season["events"][0]["deadline_time"]
        # Player and team numbers are used again next season, so the old team could be someone else's now.
        new_season = _fact(db, "season") not in (None, start)
        if new_season:
            for table in ("appearances", "squad", "facts"):
                db.execute(f"DELETE FROM {table}")
        _save_season(db, season, fixtures)
        new = _save_appearances(db, season["events"], api)
        team = team or int(_fact(db, "team") or 0)
        if team:
            _save_team(db, api, team)
        now = datetime.now(UTC).isoformat(timespec="seconds")
        _set_facts(db, season=start, updated=now)
    weeks = f"{new} gameweek{'' if new == 1 else 's'}"
    return f"Read {len(season['elements'])} players, {len(fixtures)} fixtures and {weeks}" + (
        " and your team."
        if team
        else ".\nThis is a new season, and FPL gives teams new numbers. Add yours: python -m fpl update --team NUMBER"
        if new_season
        else "."
    )


def _prepare(db: sqlite3.Connection) -> int | None:
    """Creates the tables, and replaces those from an older version of the program. Returns the known team."""
    team = None
    if db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
        tables = [name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        if "facts" in tables:
            team = int(_fact(db, "team") or 0) or None
        for table in tables:
            db.execute(f"DROP TABLE {table}")
        db.execute(f"PRAGMA user_version = {VERSION}")
    for statement in sql("schema").split(";\n"):
        db.execute(statement)
    return team


def _fact(db: sqlite3.Connection, name: str) -> str | None:
    row = db.execute("SELECT value FROM facts WHERE name = ?", (name,)).fetchone()
    return row[0] if row else None


def _set_facts(db: sqlite3.Connection, **facts) -> None:
    db.executemany("INSERT OR REPLACE INTO facts VALUES (?, ?)", facts.items())


def _replace(db: sqlite3.Connection, table: str, rows: list[tuple]) -> None:
    db.execute(f"DELETE FROM {table}")
    if rows:
        db.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * len(rows[0]))})", rows)


def _save_season(db: sqlite3.Connection, season: dict, fixtures: list) -> None:
    _replace(db, "clubs", [(c["id"], c["name"], c["short_name"]) for c in season["teams"]])
    _replace(
        db,
        "players",
        [
            (
                p["id"],
                p["code"],
                p["web_name"],
                f"{p['first_name']} {p['second_name']}",
                p.get("known_name") or "",
                p["team"],
                POSITIONS[p["element_type"]],
                p["now_cost"],
                p["now_cost"] - p["cost_change_start"],
                p["total_points"],
                float(p["form"]),
                float(p["selected_by_percent"]),
                p["status"],
                p["chance_of_playing_next_round"],
                p["news"],
                p.get("penalties_order"),
            )
            for p in season["elements"]
            if p["element_type"] in POSITIONS  # FPL has had managers in the same list
        ],
    )
    _replace(
        db,
        "gameweeks",
        [
            (e["id"], e["deadline_time"], e["is_current"], e["is_next"], e["finished"] and e["data_checked"])
            for e in season["events"]
        ],
    )
    _replace(
        db,
        "fixtures",
        [(f["id"], f["event"], f["kickoff_time"], f["team_h"], f["team_a"], f["finished"]) for f in fixtures],
    )


def _save_appearances(db: sqlite3.Connection, events: list, api: FplApi) -> int:
    """Gets each finished gameweek once. The current one is read again, because the points still change.

    FPL adds the numbers together when a club plays twice, and does not say which club a player was at. Both are
    in the player's own history, so that is read for those who need it."""
    club_now = dict(db.execute("SELECT id, club FROM players"))
    sides = {f: (home, away) for f, home, away in db.execute("SELECT id, home, away FROM fixtures")}
    histories: dict[int, dict] = {}

    def own(player: int, fixture: int) -> dict | None:
        if player not in histories:
            histories[player] = {m["fixture"]: m for m in api.player_history(player)["history"]}
        return histories[player].get(fixture)

    done = {int(n) for n in (_fact(db, "final_gameweeks") or "").split()}
    wanted = [e for e in events if (e["is_current"] or e["finished"]) and e["id"] not in done]
    weeks = {
        e["id"]: [
            (p["id"], p["stats"], sorted({m["fixture"] for m in p["explain"]} & sides.keys()))
            for p in api.gameweek(e["id"])["elements"]
            if p["id"] in club_now
        ]
        for e in wanted
    }
    # Everyone who has had a match without his club of today. He may also have met that club, with the other one.
    saved = db.execute("SELECT DISTINCT player, club FROM appearances")
    moved = {who for who, club in saved if club_now.get(who, club) != club}
    moved |= {who for week in weeks.values() for who, _, ids in week for f in ids if club_now[who] not in sides[f]}
    for event in wanted:
        rows = []
        for who, total, matches in weeks[event["id"]]:
            for fixture in matches:
                stats, there = total, club_now[who]
                if len(matches) > 1 or who in moved:
                    match = own(who, fixture)
                    if not match:
                        continue  # FPL has not added the match to his history yet
                    there = sides[fixture][0 if match["was_home"] else 1]
                    stats = match if len(matches) > 1 else total
                rows.append(_appearance(who, event["id"], fixture, there, stats))
        db.execute("DELETE FROM appearances WHERE gameweek = ?", (event["id"],))
        db.executemany("INSERT OR REPLACE INTO appearances VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        if event["finished"] and event["data_checked"]:
            done.add(event["id"])
    _set_facts(db, final_gameweeks=" ".join(map(str, sorted(done))))
    return len(wanted)


def _appearance(player: int, gameweek: int, fixture: int, club: int, stats: dict) -> tuple:
    return (
        player,
        gameweek,
        fixture,
        club,
        stats["starts"],
        stats["minutes"],
        stats["total_points"],
        stats["goals_scored"],
        stats["assists"],
        float(stats["expected_goals"]),
        float(stats["expected_assists"]),
        stats["clean_sheets"],
        stats["goals_conceded"],
    )


def _save_team(db: sqlite3.Connection, api: FplApi, team: int) -> None:
    history = api.team_history(team)
    if not history["current"]:
        raise FplError("This team has not played a gameweek yet.")
    chips = {c["event"]: c["name"] for c in history["chips"]}
    newest = history["current"][-1]["event"]
    # After a Free Hit the squad goes back to what it was the gameweek before.
    basis = newest - 1 if chips.get(newest) == "freehit" else newest
    picks = api.team_picks(team, basis)
    transfers, owned = api.team_transfers(team), [p["element"] for p in picks["picks"]]
    start_prices = dict(db.execute("SELECT id, start_price FROM players"))
    if (first := history["current"][0]["event"]) > 1:  # the first squad was bought at the prices of that gameweek
        for player in set(owned) - {t["element_in"] for t in transfers}:
            prices = {m["round"]: m["value"] for m in api.player_history(player)["history"]}
            start_prices[player] = prices.get(first, start_prices[player])
    paid = purchase_prices(transfers, chips, start_prices)
    _replace(
        db,
        "squad",
        [
            (p["element"], p["position"], p["is_captain"], p["is_vice_captain"], paid[p["element"]])
            for p in picks["picks"]
        ],
    )
    _set_facts(
        db,
        team=team,
        bank=picks["entry_history"]["bank"],
        squad_gameweek=basis,
        free_transfers=free_transfers(history["current"], chips),
        chips_used=", ".join(f"{name} in gameweek {gw}" for gw, name in sorted(chips.items())),
    )
