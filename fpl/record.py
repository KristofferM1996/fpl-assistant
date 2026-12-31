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
    record = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    done = _score(tools, record)
    for week in query(tools.database, "SELECT number, deadline FROM gameweeks WHERE is_next"):
        left = datetime.fromisoformat(week["deadline"]) - now
        if timedelta() < left <= EARLIEST:
            forecasts = {str(p): [round(f, 2), round(a, 2)] for p, (f, a) in tools.next_forecasts().items()}
            if forecasts:
                record[str(week["number"])] = {
                    "saved": now.isoformat(timespec="minutes"),
                    "deadline": week["deadline"],
                    "forecasts": forecasts,
                }
                done.append(f"saved {len(forecasts)} forecasts for gameweek {week['number']}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_text(record), encoding="utf-8", newline="\n")
    return ("Record: " + ", ".join(done) if done else "Record: nothing new") + "."


def _score(tools: Tools, record: dict) -> list[str]:
    """Compares the saved forecasts with the points, once FPL has checked them."""
    done = []
    final = {str(r["number"]) for r in query(tools.database, "SELECT number FROM gameweeks WHERE final")}
    for number, week in record.items():
        if number not in final or "result" in week:
            continue
        rows = query(
            tools.database,
            "SELECT player, points FROM appearances WHERE gameweek = ? AND fixture IS NOT NULL",
            (int(number),),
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
    lines = [f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in sorted(record.items(), key=lambda i: int(i[0]))]
    return "{\n" + ",\n".join(lines) + "\n}\n"


def summary(record: dict) -> list[dict]:
    """What the page shows about each gameweek."""
    return [
        {"gameweek": int(number), "saved": w["saved"], "count": len(w["forecasts"]), "result": w.get("result")}
        for number, w in record.items()
    ]
