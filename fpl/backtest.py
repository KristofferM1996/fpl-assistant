"""Tests the forecast on gameweeks that have been played, using only what was known before each of them."""

from fpl.forecast import RECENT, Forecast

FIRST_TEST = 4  # a player needs three matches before the forecast can be tested on him
FIRST_UNSEEN = 12  # the settings in forecast.py were chosen on gameweeks 6 to 11
REGULAR = 0.6  # played an hour in at least 3 of the last 5 matches
METHODS = ("Forecast", "Average this season", f"Average last {RECENT}")


def backtest(history: list[dict], first: int = FIRST_TEST) -> list[tuple[str, float, float, int]]:
    """For each method: name, average miss in points, rank correlation and number of forecasts."""
    weeks = by_week(history, first)
    count = sum(w["count"] for w in weeks)
    return [
        (name, sum(w["miss"][i] for w in weeks) / len(weeks), sum(w["order"][i] for w in weeks) / len(weeks), count)
        for i, name in enumerate(METHODS)
        if weeks
    ]


def by_week(history: list[dict], first: int = FIRST_TEST) -> list[dict]:
    """The average miss and rank correlation of every method in each gameweek."""
    result = []
    for week in sorted({r["gameweek"] for r in history if r["gameweek"] >= first}):
        before = [r for r in history if r["gameweek"] < week]
        forecast = Forecast(before)
        rows = []
        for row in (r for r in history if r["gameweek"] == week):
            past = forecast.players.get(row["player"], [])
            recent = past[-RECENT:]
            if len(past) < 3 or sum(r["minutes"] >= 60 for r in recent) < REGULAR * len(recent):
                continue
            guesses = (
                forecast.points(row["player"], row["opponent"], row["home"]),
                sum(r["points"] for r in past) / len(past),
                sum(r["points"] for r in recent) / len(recent),
            )
            rows.append((row["points"], guesses))
        if len(rows) < 2:
            continue
        actual = [points for points, _ in rows]
        guessed = list(zip(*(guesses for _, guesses in rows), strict=True))
        result.append(
            {
                "gameweek": week,
                "count": len(rows),
                "miss": [sum(abs(a - g) for a, g in zip(actual, gs, strict=True)) / len(rows) for gs in guessed],
                "order": [correlation(ranks(gs), ranks(actual)) for gs in guessed],
            }
        )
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
            lines.append(f"{'method':<22}{'average miss':>13}{'right order':>13}")
            lines += [f"{name:<22}{miss:>13.2f}{order:>13.2f}" for name, miss, order, _ in results] + [""]
    return "\n".join(
        [*lines, "Average miss is in points. Right order is 1 when the ranking is perfect and 0 when random."]
    )
