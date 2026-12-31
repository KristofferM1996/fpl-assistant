"""Tests the forecast on gameweeks that have been played, using only what was known before each of them."""

from fpl.forecast import RECENT, Forecast

FIRST_TEST = 12  # the settings in forecast.py were chosen on the gameweeks before this
REGULAR = 0.6  # played an hour in at least 3 of the last 5 matches


def backtest(history: list[dict], first: int = FIRST_TEST) -> list[tuple[str, float, float, int]]:
    """For each method: name, average miss in points, rank correlation and number of forecasts."""
    methods = {"Forecast": [], "Average this season": [], f"Average last {RECENT}": []}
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
        for i, results in enumerate(methods.values()):
            guessed = [guesses[i] for _, guesses in rows]
            miss = sum(abs(a - g) for a, g in zip(actual, guessed, strict=True)) / len(rows)
            results.append((miss, correlation(ranks(guessed), ranks(actual)), len(rows)))
    return [
        (name, sum(r[0] for r in rs) / len(rs), sum(r[1] for r in rs) / len(rs), sum(r[2] for r in rs))
        for name, rs in methods.items()
        if rs
    ]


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
    results = backtest(history)
    if not results:
        return f"There is nothing to test before gameweek {FIRST_TEST} has been played."
    weeks = max(r["gameweek"] for r in history)
    lines = [f"Gameweeks {FIRST_TEST} to {weeks}, {results[0][3]} forecasts for players who start regularly", ""]
    lines.append(f"{'method':<22}{'average miss':>13}{'right order':>13}")
    lines += [f"{name:<22}{miss:>13.2f}{order:>13.2f}" for name, miss, order, _ in results]
    return "\n".join(
        [*lines, "", "Average miss is in points. Right order is 1 when the ranking is perfect and 0 when random."]
    )
