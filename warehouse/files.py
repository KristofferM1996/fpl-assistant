"""Reads FPL and writes files with one JSON object per line, which is what Snowflake loads."""

import gzip
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from fpl.api import FplApi, FplError

PAUSE = 0.05  # seconds between players, to be kind to FPL's server


def write_files(
    api: FplApi, folder: Path, with_matches: bool = True, now: datetime | None = None, pause: float = PAUSE
) -> dict[str, Path]:
    """Players today are one request. Their matches are one request each, about 800 in total."""
    now = now or datetime.now(UTC)
    season = api.season()
    head = {"read_at": now.isoformat(timespec="seconds"), "season": season["events"][0]["deadline_time"][:4]}
    folder.mkdir(parents=True, exist_ok=True)
    clubs = {c["id"]: c["name"] for c in season["teams"]}
    files = {
        "players": _write(
            folder / f"players_{now:%Y%m%dT%H%M%S}.json.gz",
            [head | {"club": clubs[p["team"]], "player": p} for p in season["elements"]],
        )
    }
    if with_matches:
        final = [e["id"] for e in season["events"] if e["finished"] and e["data_checked"]]
        rows = []
        for player in season["elements"]:
            history = _patient(lambda p=player["id"]: api.player_history(p))["history"]
            # Points can still change until FPL has checked the gameweek, so only checked ones are kept.
            rows += [head | {"match": match} for match in history if match["round"] in final]
            time.sleep(pause)
        if rows:
            files["matches"] = _write(folder / f"matches_{now:%Y%m%dT%H%M%S}.json.gz", rows)
    return files


def _patient(get: Callable[[], dict], tries: int = 3) -> dict:
    """One lost answer out of 800 should not waste the others."""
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
