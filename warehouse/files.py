"""Reads FPL and writes files with one JSON object per line, which is what Snowflake loads."""

import gzip
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from fpl.api import FplApi, FplError

PAUSE = 0.05  # seconds between players, to be kind to FPL's server


def write_files(api: FplApi, folder: Path, now: datetime | None = None, pause: float = PAUSE) -> dict[str, Path]:
    """The players are one request, and their matches are one request each. That is about 700 in total."""
    now = now or datetime.now(UTC)
    season = api.season()
    head = {"read_at": now.isoformat(timespec="seconds"), "season": season["events"][0]["deadline_time"][:4]}
    folder.mkdir(parents=True, exist_ok=True)
    clubs = {c["id"]: {"club": c["name"], "club_code": c["short_name"]} for c in season["teams"]}
    players = [head | clubs[p["team"]] | {"player": p} for p in season["elements"]]
    # Points can still change until FPL has checked the gameweek, so only checked ones are kept.
    final = {e["id"] for e in season["events"] if e["finished"] and e["data_checked"]}
    matches = []
    for player in season["elements"]:
        history = _patient(lambda p=player["id"]: api.player_history(p))["history"]
        matches += [head | {"match": match} for match in history if match["round"] in final]
        time.sleep(pause)
    return {
        kind: _write(folder / f"{kind}_{now:%Y%m%dT%H%M%S}.json.gz", rows)
        for kind, rows in (("players", players), ("matches", matches))
    }


def _patient(get: Callable[[], dict], tries: int = 3) -> dict:
    """One lost answer out of 700 should not waste the others."""
    for attempt in range(1, tries + 1):
        try:
            return get()
        except FplError:
            if attempt == tries:
                raise
            time.sleep(attempt)


def _write(path: Path, rows: list[dict]) -> Path:
    with gzip.open(path, "wt", encoding="utf-8") as file:
        file.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    return path
