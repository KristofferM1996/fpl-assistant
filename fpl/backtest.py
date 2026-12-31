"""Tests the forecast on gameweeks that have been played, using only what was known before each of them."""

from operator import itemgetter

from fpl.forecast import RECENT, Forecast, regular

FIRST_TEST = 4  # a player needs three matches before the forecast can be tested on him
FIRST_UNSEEN = 12  # the settings in forecast.py were chosen on gameweeks 6 to 11
METHODS = ("Forecast", "Average this season", f"Average last {RECENT}")
GROUPS = 8  # equally large, from the lowest forecasts to the highest


def backtest(history: list[dict], first: int = FIRST_TEST) -> list[tuple[str, float, float, int]]:
    """For each method: name, average miss in points, rank correlation and number of forecasts."""
    weeks = by_week(history, first)
    count = sum(w["count"] for w in weeks)
    return [
        (name, sum(w["miss"][i] for w in weeks) / len(weeks), sum(w["order"][i] for w in weeks) / len(weeks), count)
        for i, name in enumerate(METHODS)
        if weeks
    ]


def rmse(weeks: list[dict]) -> list[float]:
    """The typical miss of each method, where big misses count more. This is the fair measure of expected points:
    the average miss is lowest for the middle result, and most players get less than their average."""
    count = sum(w["count"] for w in weeks)
    return [(sum(w["rmse"][i] ** 2 * w["count"] for w in weeks) / count) ** 0.5 for i in range(len(METHODS)) if weeks]


def said_and_got(history: list[dict], first: int = FIRST_TEST) -> list[list[tuple[float, float]]]:
    """For each method: what it said and what the players got, on average in each group of forecasts."""
    rows = [row for _, week in _guesses(history, first) for row in week]
    result = []
    for i in range(len(METHODS) if len(rows) >= GROUPS else 0):
        ordered = sorted(((guesses[i], points) for points, guesses in rows), key=itemgetter(0))
        cuts = [len(ordered) * g // GROUPS for g in range(GROUPS + 1)]
        groups = [ordered[a:b] for a, b in zip(cuts, cuts[1:], strict=False)]
        result.append([tuple(sum(v) / len(group) for v in zip(*group, strict=True)) for group in groups])
    return result


def by_week(history: list[dict], first: int = FIRST_TEST) -> list[dict]:
    """The misses and rank correlation of every method in each gameweek."""
    result = []
    for week, rows in _guesses(history, first):
        actual = [points for points, _ in rows]
        guessed = list(zip(*(guesses for _, guesses in rows), strict=True))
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


def _guesses(history: list[dict], first: int) -> list[tuple[int, list[tuple]]]:
    """The points and what each method guessed, for every regular player in each gameweek."""
    result = []
    for week in sorted({r["gameweek"] for r in history if r["gameweek"] >= first}):
        before = [r for r in history if r["gameweek"] < week]
        forecast = Forecast(before)
        rows = []
        for row in (r for r in history if r["gameweek"] == week):
            past = forecast.players.get(row["player"], [])
            recent = past[-RECENT:]
            if not regular(past):
                continue
            guesses = (
                forecast.points(row["player"], row["opponent"], row["home"]),
                sum(r["points"] for r in past) / len(past),
                sum(r["points"] for r in recent) / len(recent),
            )
            rows.append((row["points"], guesses))
        if len(rows) >= 2:
            result.append((week, rows))
    return result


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
    if not backtest(history):
        return f"There is nothing to test before gameweek {FIRST_TEST} has been played."
    last = max(r["gameweek"] for r in history)
    lines = []
    for first, note in ((FIRST_TEST, ""), (FIRST_UNSEEN, ", which were not used to choose the settings")):
        results = backtest(history, first)
        if results:
            lines += [
                f"Gameweeks {first} to {last}{note}",
                f"{results[0][3]} forecasts for players who start regularly",
                "",
            ]
            lines.append(f"{'method':<22}{'rmse':>8}{'average miss':>15}{'right order':>14}")
            lines += [
                f"{name:<22}{root:>8.2f}{miss:>15.2f}{order:>14.2f}"
                for (name, miss, order, _), root in zip(results, rmse(by_week(history, first)), strict=True)
            ]
            lines += ["", "What each method said, and what the players got"]
            for name, groups in zip(METHODS, said_and_got(history, first), strict=False):
                lines.append(f"{name:<22}" + "".join(f"{said:>5.1f}/{got:.1f}" for said, got in groups))
            lines.append("")
    return "\n".join(
        [*lines, "The misses are in points. Right order is 1 when the ranking is perfect and 0 when random."]
    )
