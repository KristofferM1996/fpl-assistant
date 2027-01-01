"""Saves the forecast before the deadline and scores it afterwards, so that anyone can see whether it was right.

The file is kept in Git, where the history shows when each forecast was made."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fpl.backtest import correlation, ranks
from fpl.database import query
from fpl.tools import Tools

EARLIEST = timedelta(days=2)  # before the deadline, so that the forecast knows the latest matches


def update_record(tools: Tools, path: Path, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    record = read(path) if path.exists() else {}
    season = _season(tools)
    done = _score(tools, record, season)
    for week in query(tools.database, "SELECT number, deadline FROM gameweeks WHERE is_next"):
        left = datetime.fromisoformat(week["deadline"]) - now
        if timedelta() < left <= EARLIEST:
            forecasts = {str(p): [round(f, 2), round(a, 2)] for p, (f, a) in tools.next_forecasts().items()}
            key = f"{season}-{week['number']}"
            # An unchanged forecast keeps its time, so that Git only shows real changes.
            # FPL only says who takes the penalties now, so it is saved here to be tested later.
            takers = [p["id"] for p in query(tools.database, "SELECT id FROM players WHERE penalties = 1 ORDER BY id")]
            new = {"forecasts": forecasts, "penalty_takers": takers}
            if forecasts and new != {name: record.get(key, {}).get(name) for name in new}:
                record[key] = {
                    "saved": now.isoformat(timespec="minutes"),
                    "deadline": week["deadline"],
                    **new,
                }
                done.append(f"saved {len(forecasts)} forecasts for gameweek {week['number']}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_text(record), encoding="utf-8", newline="\n")
    return ("Record: " + ", ".join(done) if done else "Record: nothing new") + "."


def read(path: Path) -> dict:
    """The saved gameweeks, named by the year the season started, such as 2026-19. The first ones had only a number."""
    record = json.loads(path.read_text(encoding="utf-8"))
    return {key if "-" in key else f"{_started(week['deadline'])}-{key}": week for key, week in record.items()}


def _started(deadline: str) -> int:
    day = datetime.fromisoformat(deadline)
    return day.year if day.month >= 7 else day.year - 1


def _season(tools: Tools) -> int:
    [first] = query(tools.database, "SELECT value FROM facts WHERE name = 'season'")
    return _started(first["value"])


def _order(key: str) -> tuple[int, int]:
    year, week = key.split("-")
    return int(year), int(week)


def _score(tools: Tools, record: dict, season: int) -> list[str]:
    """Compares the saved forecasts with the points, once FPL has checked them."""
    done = []
    final = {r["number"] for r in query(tools.database, "SELECT number FROM gameweeks WHERE final")}
    for key, week in record.items():
        year, number = _order(key)
        if year != season or number not in final or "result" in week:
            continue
        rows = query(
            tools.database,
            "SELECT player, SUM(points) AS points FROM appearances WHERE gameweek = ? "
            "GROUP BY player HAVING COUNT(*) = 1",
            (number,),
        )
        points = {str(r["player"]): r["points"] for r in rows}
        players = [p for p in week["forecasts"] if p in points]
        if len(players) < 2:
            continue
        actual = [points[p] for p in players]
        guessed = list(zip(*(week["forecasts"][p] for p in players), strict=True))
        week["result"] = {
            "count": len(players),
            "miss": [
                round(sum(abs(a - g) for a, g in zip(actual, gs, strict=True)) / len(players), 3) for gs in guessed
            ],
            "rmse": [
                round((sum((a - g) ** 2 for a, g in zip(actual, gs, strict=True)) / len(players)) ** 0.5, 3)
                for gs in guessed
            ],
            "order": [round(correlation(ranks(gs), ranks(actual)), 3) for gs in guessed],
        }
        done.append(f"scored gameweek {number}")
    return done


def _text(record: dict) -> str:
    """One line per gameweek, so that a change is easy to see in Git."""
    lines = [f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(record.items(), key=lambda i: _order(i[0]))]
    return "{\n" + ",\n".join(lines) + "\n}\n"


def summary(record: dict) -> list[dict]:
    """What the page shows about each gameweek this season."""
    weeks = sorted((*_order(key), week) for key, week in record.items())
    return [
        {"gameweek": number, "saved": w["saved"], "count": len(w["forecasts"]), "result": w.get("result")}
        for year, number, w in weeks
        if year == weeks[-1][0]
    ]
