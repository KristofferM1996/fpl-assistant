"""Plays the season again with different ways of choosing transfers, to see if the assistant gives more points.

Every strategy starts with the same squads and the same money, and only sees what was known before each deadline.
FPL does not say who was injured back then, so nobody knows that, and no strategy uses chips."""

import json
import random
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import product
from pathlib import Path

from fpl.api import FplApi
from fpl.database import POSITIONS
from fpl.forecast import RECENT, Forecast, regular
from fpl.team import HIT, LINE_UP, MAX_FREE, MAX_PER_CLUB, best_line_up, most_gain, selling_price, squad_points

FIRST = 4  # the first gameweek with a forecast
TUNED_TO = 11  # the value of a saved transfer was chosen on the gameweeks up to this one
AHEAD = 3  # gameweeks
SQUADS = 100
BUDGET = 1000
SHAPE = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}
ASSISTANT = "FPL Assistant"
STRATEGIES = {  # how players are judged, and whether points are spent on extra transfers
    ASSISTANT: ("forecast", False),
    "FPL Assistant, also for 4 points": ("forecast", True),
    "No transfers": ("forecast", None),
    "Best season average": ("average", False),
    "Best form": ("form", False),
    "Most bought": ("bought", False),
}


def read_season(api: FplApi, pause: float = 0.05) -> dict:
    """Every match of every player, with the price and the transfers at that time. About 700 requests."""
    season, matches = api.season(), []
    clubs = {f["id"]: (f["team_h"], f["team_a"]) for f in api.fixtures()}
    final = {e["id"] for e in season["events"] if e["finished"] and e["data_checked"]}
    players = {p["id"]: POSITIONS[p["element_type"]] for p in season["elements"] if p["element_type"] in POSITIONS}
    for player, position in players.items():
        for m in api.player_history(player)["history"]:
            if m["round"] in final:
                home, away = clubs[m["fixture"]]
                matches.append(
                    {
                        "gameweek": m["round"],
                        "player": player,
                        "position": position,
                        "club": home if m["was_home"] else away,
                        "opponent": away if m["was_home"] else home,
                        "home": m["was_home"],
                        "minutes": m["minutes"],
                        "points": m["total_points"],
                        "goals": m["goals_scored"],
                        "assists": m["assists"],
                        "clean_sheets": m["clean_sheets"],
                        "conceded": m["goals_conceded"],
                        "xg": float(m["expected_goals"]),
                        "xa": float(m["expected_assists"]),
                        "price": m["value"],
                        "bought": m["transfers_in"] - m["transfers_out"],
                    }
                )
        time.sleep(pause)
    return {"year": season["events"][0]["deadline_time"][:4], "matches": sorted(matches, key=lambda m: m["gameweek"])}


class Season:
    """What was known before each deadline, and what happened afterwards."""

    def __init__(self, matches: list[dict]) -> None:
        self.matches = matches
        self.last = max(m["gameweek"] for m in matches)
        self.played = defaultdict(list)  # (player, gameweek) -> his matches
        self.games = defaultdict(set)  # (club, gameweek) -> opponents and if it was at home
        for m in matches:
            self.played[m["player"], m["gameweek"]].append(m)
            self.games[m["club"], m["gameweek"]].add((m["opponent"], m["home"]))
        self.known: dict = {}

    def before(self, week: int) -> dict:
        if week not in self.known:
            self.known[week] = self._before(week)
        return self.known[week]

    def _before(self, week: int) -> dict:
        past = defaultdict(list)
        for m in self.matches:
            if m["gameweek"] < week:
                past[m["player"]].append(m)
        forecast = Forecast([m for rows in past.values() for m in rows])
        weeks = range(week, min(week + AHEAD, self.last + 1))
        market, values = [], {"forecast": {}, "average": {}, "form": {}}
        for player, rows in past.items():
            now = self.played.get((player, week))
            latest = now[0] if now else rows[-1]
            club, recent = latest["club"], rows[-RECENT:]
            market.append(
                {
                    "id": player,
                    "position": latest["position"],
                    "club": club,
                    "price": latest["price"],
                    "bought": latest["bought"] if now else 0,
                    "regular": regular(rows),
                }
            )
            games = [self.games.get((club, w), ()) for w in weeks]
            values["forecast"][player] = [
                sum(forecast.points(player, against, home, club) or 0 for against, home in week) for week in games
            ]
            for name, own in (("average", rows), ("form", recent)):
                mean = sum(m["points"] for m in own) / len(own) if any(m["minutes"] for m in recent) else 0
                values[name][player] = [mean * len(week) for week in games]
        values["bought"] = values["average"]  # popularity only chooses the transfers
        return {"market": {p["id"]: p for p in market}, "values": values}

    def result(self, player: int, week: int) -> tuple[int, int]:
        rows = self.played.get((player, week), ())
        return sum(m["points"] for m in rows), sum(m["minutes"] for m in rows)


def first_squad(season: Season, week: int, seed: int) -> dict[int, int]:
    """A squad someone could have had: in each place the best season average of five random regular players."""
    draw, known = random.Random(seed), season.before(week)
    average = known["values"]["average"]
    players = [p for p in known["market"].values() if p["regular"]]
    cheapest = {name: min(p["price"] for p in players if p["position"] == name) for name in SHAPE}
    while True:
        places = [name for name, count in SHAPE.items() for _ in range(count)]
        draw.shuffle(places)
        squad, left, clubs = {}, BUDGET, Counter()
        for i, place in enumerate(places):
            most = left - sum(cheapest[p] for p in places[i + 1 :])
            fits = [
                p
                for p in players
                if p["position"] == place
                and p["price"] <= most
                and p["id"] not in squad
                and clubs[p["club"]] < MAX_PER_CLUB
            ]
            if not fits:
                break
            best = max(draw.sample(fits, min(5, len(fits))), key=lambda p: average[p["id"]][0])
            squad[best["id"]] = best["price"]
            clubs[best["club"]] += 1
            left -= best["price"]
        if len(squad) == len(places):
            return squad


def allowed(squad: list[dict], out: dict, new: dict, bank: int) -> bool:
    return (
        new["position"] == out["position"]
        and new["price"] <= out["selling_price"] + bank
        and sum(p["club"] == new["club"] for p in squad if p is not out) < MAX_PER_CLUB
    )


def best_transfer(squad: list[dict], market: list[dict], expected: dict, bank: int) -> tuple | None:
    """The transfer with the largest gain. The most promising come first, so most of them are never worked out."""
    now, best = squad_points(squad, expected), (0.0, None, None)
    pairs = [
        (limit, i, j)
        for (i, out), (j, new) in product(enumerate(squad), enumerate(market))
        if new["position"] == out["position"] and (limit := most_gain(expected[out["id"]], expected[new["id"]])) > 0
    ]
    for limit, i, j in sorted(pairs, reverse=True):
        if limit <= best[0]:
            break
        if allowed(squad, squad[i], market[j], bank):
            gain = squad_points([p for p in squad if p is not squad[i]] + [market[j]], expected) - now
            best = max(best, (gain, squad[i], market[j]), key=lambda b: b[0])
    return best if best[1] else None


def popular_transfer(squad: list[dict], market: list[dict], form: dict, bank: int) -> tuple | None:
    """The player most people bought, for the one with the worst form he can replace."""
    for new in sorted(market, key=lambda p: -p["bought"]):
        sellable = [out for out in squad if allowed(squad, out, new, bank)]
        if sellable:
            return 99.0, min(sellable, key=lambda p: form[p["id"]][0]), new
    return None


def score(line_up: list[dict], bench: list[dict], season: Season, week: int) -> dict:
    """The points of the team, with automatic substitutions. The captain comes first and the vice-captain second."""
    got = {p["id"]: season.result(p["id"], week) for p in line_up + bench}
    playing = [p for p in line_up if got[p["id"]][1]]
    left = [p for p in bench if got[p["id"]][1]]
    for missing in (p for p in line_up if not got[p["id"]][1]):
        for new in left:
            if (missing["position"] == "GKP") != (new["position"] == "GKP"):
                continue
            count = Counter(p["position"] for p in playing if p is not new)
            absent = Counter(p["position"] for p in line_up if p is not missing and p not in playing)
            count.update([new["position"]])
            # The formation must still be legal when the others who did not play are counted
            if all(count[name] + absent[name] >= fewest for name, (fewest, _) in LINE_UP.items()):
                playing.append(new)
                left.remove(new)
                break
    captain = next((got[p["id"]][0] for p in line_up[:2] if got[p["id"]][1]), 0)
    return {
        "points": sum(got[p["id"]][0] for p in playing) + captain,
        "captain": captain,
        "bench": sum(got[p["id"]][0] for p in left),
    }


def play(season: Season, squad: dict[int, int], strategy: str, saved: float, first: int, last: int) -> list[dict]:
    """One manager from the first gameweek to the last. saved is the gain a transfer must have to be worth making."""
    method, spend = STRATEGIES[strategy]
    bought_for, bank, free, weeks = dict(squad), BUDGET - sum(squad.values()), 1, []
    for week in range(first, last + 1):
        known = season.before(week)
        market, expected = known["market"], known["values"][method]
        made = paid = 0
        while spend is not None and made < MAX_FREE + 1:
            team = [
                market[p] | {"selling_price": selling_price(cost, market[p]["price"])} for p, cost in bought_for.items()
            ]
            others = [p for p in market.values() if p["id"] not in bought_for and (method != "bought" or p["regular"])]
            cost = 0 if made < free else HIT
            if cost and not spend:
                break
            if method == "bought":
                found = popular_transfer(team, others, known["values"]["form"], bank)
            else:
                found = best_transfer(team, others, expected, bank)
            if not found or found[0] < saved + cost:
                break
            _, out, new = found
            bank += out["selling_price"] - new["price"]
            del bought_for[out["id"]]
            bought_for[new["id"]] = new["price"]
            made, paid = made + 1, paid + cost
        free = min(MAX_FREE, max(0, free - made) + 1)
        team = [market[p] for p in bought_for]
        chosen = best_line_up([(p["position"], expected[p["id"]][0]) for p in team])
        bench = sorted((p for i, p in enumerate(team) if i not in chosen), key=lambda p: -expected[p["id"]][0])
        result = score([team[i] for i in chosen], bench, season, week)
        weeks.append(result | {"gameweek": week, "points": result["points"] - paid, "paid": paid, "transfers": made})
    return weeks


_season: Season | None = None  # one for each process, since it takes time to send and prepare


def _prepare(matches: list[dict]) -> None:
    global _season
    _season = Season(matches)


def _play_all(saved: tuple[float, ...], first: int, last: int, seed: int) -> dict:
    squad = first_squad(_season, first, seed)
    return {
        (name, limit): play(_season, squad, name, limit, first, last)
        for name in STRATEGIES
        for limit in (saved if STRATEGIES[name][0] == "forecast" and STRATEGIES[name][1] is not None else saved[:1])
    }


def simulate(
    matches: list[dict], saved: tuple[float, ...], first: int, last: int, squads: int = SQUADS, workers: int = 4
) -> dict[tuple, list[list[dict]]]:
    """For each strategy and value of a saved transfer: the gameweeks of every squad."""
    job = partial(_play_all, saved, first, last)
    if workers < 2:
        _prepare(matches)
        runs = list(map(job, range(squads)))
    else:
        with ProcessPoolExecutor(workers, initializer=_prepare, initargs=(matches,)) as pool:
            runs = list(pool.map(job, range(squads)))
    return {key: [run[key] for run in runs] for key in runs[0]}


def summarize(runs: dict[tuple, list[list[dict]]], saved: float) -> list[dict]:
    """Points per gameweek for each strategy, and how certain the lead of the assistant is."""
    mine = _by_week(runs[ASSISTANT, saved])
    result = []
    for (name, limit), squads in runs.items():
        if limit != saved and (name, saved) in runs:
            continue
        weeks = [w for squad in squads for w in squad]
        lead = [a - b for a, b in zip(mine, _by_week(squads), strict=True)]
        low, high = likely(lead)
        result.append(
            {
                "name": name,
                **{k: round(sum(w[k] for w in weeks) / len(weeks), 2) for k in ("points", "captain", "bench", "paid")},
                "transfers": round(sum(w["transfers"] for w in weeks) / len(weeks), 2),
                "lead": [round(v, 1) for v in (sum(lead) / len(lead), low, high)],
            }
        )
    return result


def _by_week(squads: list[list[dict]]) -> list[float]:
    return [sum(w["points"] for w in week) / len(week) for week in zip(*squads, strict=True)]


def likely(values: list[float], rounds: int = 3000) -> tuple[float, float]:
    """A 95% range for the average, from drawing gameweeks at random again and again. The squads share their luck in a
    gameweek, so many squads do not make up for few gameweeks."""
    draw = random.Random(1)
    means = sorted(sum(draw.choices(values, k=len(values))) / len(values) for _ in range(rounds))
    return means[round(rounds * 0.025)], means[round(rounds * 0.975) - 1]


def report(season: dict, saved: float, path: Path, squads: int = SQUADS, workers: int = 4) -> str:
    matches = season["matches"]
    last = max((m["gameweek"] for m in matches), default=0)
    if last < FIRST:
        return f"There is nothing to play before gameweek {FIRST} is over."
    result = {"year": season["year"], "squads": squads, "first": FIRST, "last": last, "tuned_to": TUNED_TO}
    result["strategies"] = summarize(simulate(matches, (saved,), FIRST, last, squads, workers), saved)
    if last > TUNED_TO:
        result["unseen"] = summarize(simulate(matches, (saved,), TUNED_TO + 1, last, squads, workers), saved)
    path.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    return show(result)


def show(result: dict) -> str:
    lines = [f"{result['squads']} squads, points per gameweek"]
    for key, first in (("strategies", result["first"]), ("unseen", result["tuned_to"] + 1)):
        if key in result:
            lines += ["", f"Gameweeks {first} to {result['last']}"]
            lines.append(f"{'strategy':<34}{'points':>7}{'captain':>9}{'bench':>7}{'transfers':>11}{'lead':>22}")
            for s in result[key]:
                lead, low, high = s["lead"]
                shown = "" if s["name"] == ASSISTANT else f"{lead:+.1f} ({low:+.1f} to {high:+.1f})"
                numbers = f"{s['points']:>7.1f}{s['captain']:>9.1f}{s['bench']:>7.1f}{s['transfers']:>11.2f}"
                lines.append(f"{s['name']:<34}{numbers}{shown:>22}")
    return "\n".join([*lines, "", "The lead is how many more points FPL Assistant got than the strategy."])
