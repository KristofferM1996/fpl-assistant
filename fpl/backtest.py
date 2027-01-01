"""Tests the forecast on gameweeks that have been played, using only what was known before each of them."""

from itertools import pairwise
from operator import itemgetter

from fpl.forecast import RECENT, Forecast, regular

FIRST_TEST = 4  # a player needs three matches before the forecast can be tested on him
FIRST_UNSEEN = 12  # the settings in forecast.py were chosen on gameweeks 6 to 11
METHODS = ("Forecast", "Average this season", f"Average last {RECENT}")
GROUPS = 8  # equally large, from the lowest forecasts to the highest


Weeks = list[tuple[int, list[tuple]]]  # gameweek, and (points, what each method guessed) for each player


def guesses(history: list[dict], first: int = FIRST_TEST) -> Weeks:
    """The points and what each method guessed, for every regular player in each gameweek that is over."""
    result = []
    for week in sorted({r["gameweek"] for r in history if r["gameweek"] >= first and r.get("whole_week", True)}):
        forecast = Forecast([r for r in history if r["gameweek"] < week])
        rows = []
        for row in (r for r in history if r["gameweek"] == week):
            past = forecast.players.get(row["player"], [])
            recent = past[-RECENT:]
            if not regular(past):
                continue
            said = (
                forecast.points(row["player"], row["opponent"], row["home"], row["club"]),
                sum(r["points"] for r in past) / len(past),
                sum(r["points"] for r in recent) / len(recent),
            )
            rows.append((row["points"], said))
        if len(rows) >= 2:
            result.append((week, rows))
    return result


def since(weeks: Weeks, first: int) -> Weeks:
    return [(week, rows) for week, rows in weeks if week >= first]


def by_week(weeks: Weeks) -> list[dict]:
    """The misses and rank correlation of every method in each gameweek."""
    result = []
    for week, rows in weeks:
        actual = [points for points, _ in rows]
        guessed = list(zip(*(said for _, said in rows), strict=True))
        result.append(
            {
                "gameweek": week,
                "count": len(rows),
                "miss": [sum(abs(a - g) for a, g in zip(actual, gs, strict=True)) / len(rows) for gs in guessed],
                "rmse": [
                    (sum((a - g) ** 2 for a, g in zip(actual, gs, strict=True)) / len(rows)) ** 0.5 for gs in guessed
                ],
                "order": [correlation(ranks(gs), ranks(actual)) for gs in guessed],
            }
        )
    return result


def backtest(weeks: list[dict]) -> list[tuple[str, float, float, int]]:
    """From by_week, for each method: name, average miss in points, rank correlation and number of forecasts.
    Every forecast counts the same, so a gameweek with few matches counts less."""
    count = sum(w["count"] for w in weeks)
    return [
        (name, *(sum(w[what][i] * w["count"] for w in weeks) / count for what in ("miss", "order")), count)
        for i, name in enumerate(METHODS)
        if weeks
    ]


def rmse(weeks: list[dict]) -> list[float]:
    """The typical miss of each method, where big misses count more. This is the fair measure of expected points:
    the average miss is lowest for the middle result, and most players get less than their average."""
    count = sum(w["count"] for w in weeks)
    return [(sum(w["rmse"][i] ** 2 * w["count"] for w in weeks) / count) ** 0.5 for i in range(len(METHODS)) if weeks]


def _groups(weeks: Weeks, method: int) -> list[list[tuple[float, float]]]:
    """What the method said and what the players got, in equally large groups from the lowest forecasts."""
    ordered = sorted(((said[method], points) for _, rows in weeks for points, said in rows), key=itemgetter(0))
    if len(ordered) < GROUPS:
        return []
    cuts = [len(ordered) * g // GROUPS for g in range(GROUPS + 1)]
    return [ordered[a:b] for a, b in pairwise(cuts)]


def said_and_got(weeks: Weeks) -> list[list[tuple[float, float]]]:
    """For each method: what it said and what the players got, on average in each group of forecasts."""
    result = [
        [tuple(sum(v) / len(group) for v in zip(*group, strict=True)) for group in _groups(weeks, i)]
        for i in range(len(METHODS))
    ]
    return [groups for groups in result if groups]


def usual_range(weeks: Weeks, said: float) -> tuple[int, int] | None:
    """What 8 of 10 players got when the forecast said about the same. None when too little has been tested."""
    groups = _groups(weeks, 0)
    if not groups or len(groups[0]) < 50:
        return None
    group = next((g for g in groups if said <= g[-1][0]), groups[-1])
    points = sorted(got for _, got in group)
    return points[len(points) // 10], points[-1 - len(points) // 10]


def ranks(values: list[float]) -> list[float]:
    """Places from lowest to highest. Equal values share the average place."""
    order = sorted(range(len(values)), key=values.__getitem__)
    result = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        for i in order[start : end + 1]:
            result[i] = (start + end) / 2
        start = end + 1
    return result


def correlation(a: list[float], b: list[float]) -> float:
    mean_a, mean_b = sum(a) / len(a), sum(b) / len(b)
    top = sum((x - mean_a) * (y - mean_b) for x, y in zip(a, b, strict=True))
    size = (sum((x - mean_a) ** 2 for x in a) * sum((y - mean_b) ** 2 for y in b)) ** 0.5
    return top / size if size else 0.0


def report(history: list[dict]) -> str:
    weeks = guesses(history)
    if not weeks:
        return f"There is nothing to test before gameweek {FIRST_TEST} has been played."
    last = weeks[-1][0]
    lines = []
    for first, note in ((FIRST_TEST, ""), (FIRST_UNSEEN, ", which were not used to choose the settings")):
        tested = since(weeks, first)
        if tested:
            misses = by_week(tested)
            results = backtest(misses)
            lines += [
                f"Gameweeks {first} to {last}{note}",
                f"{results[0][3]} forecasts for players who start regularly",
                "",
            ]
            lines.append(f"{'method':<22}{'rmse':>8}{'average miss':>15}{'right order':>14}")
            lines += [
                f"{name:<22}{root:>8.2f}{miss:>15.2f}{order:>14.2f}"
                for (name, miss, order, _), root in zip(results, rmse(misses), strict=True)
            ]
            lines += ["", "What each method said, and what the players got"]
            for name, groups in zip(METHODS, said_and_got(tested), strict=False):
                lines.append(f"{name:<22}" + "".join(f"{said:>5.1f}/{got:.1f}" for said, got in groups))
            lines.append("")
    return "\n".join(
        [*lines, "The misses are in points. Right order is 1 when the ranking is perfect and 0 when random."]
    )
