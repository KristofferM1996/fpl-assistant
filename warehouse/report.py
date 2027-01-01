"""Does it pay to buy the players everyone else is buying? Snowflake finds the numbers, and this sums them up."""

import random
from collections import defaultdict
from datetime import UTC, datetime
from statistics import mean


def make_report(crowd: list, twins: list, bandwagons: list, matches: int) -> dict:
    weeks = {side: [row[1:] for row in crowd if row[0] == side] for side in ("bought", "sold")}
    low, high = likely_range(twins)
    return {
        "made": datetime.now(UTC).date().isoformat(),
        "matches": matches,
        "weeks": [{"gameweek": w, "before": round(b, 2), "after": round(a, 2)} for w, _, b, a in weeks["bought"]],
        **{side: _total(rows) for side, rows in weeks.items()},
        "twins": {
            "times": len(twins),
            "crowd": round(mean(row[2] for row in twins), 2),
            "others": round(mean(row[3] for row in twins), 2),
            "crowd_minutes": round(mean(row[4] for row in twins)),
            "others_minutes": round(mean(row[5] for row in twins)),
            "low": round(low, 1),
            "high": round(high, 1),
        },
        "bandwagons": [
            {"name": n, "club": c, "gameweek": w, "net_bought": net, "before": round(b, 1), "after": round(a, 1)}
            for n, c, w, net, b, a in bandwagons
        ],
    }


def _total(rows: list) -> dict:
    if not rows:
        return {"times": 0, "before": 0.0, "after": 0.0}
    times = sum(row[1] for row in rows)
    before, after = (sum(row[1] * row[i] for row in rows) / times for i in (2, 3))
    return {"times": times, "before": round(before, 2), "after": round(after, 2)}


def likely_range(twins: list, rounds: int = 5000) -> tuple[float, float]:
    """A 95% range for the lead of the crowd, from drawing whole gameweeks at random again and again.

    Players in the same gameweek share luck, so drawing single players would make the answer look too certain."""
    weeks = defaultdict(list)
    for gameweek, _, crowd, others, *_ in twins:
        weeks[gameweek].append(crowd - others)
    draw, groups = random.Random(1), list(weeks.values())
    leads = sorted(mean(x for week in draw.choices(groups, k=len(groups)) for x in week) for _ in range(rounds))
    return leads[round(rounds * 0.025)], leads[round(rounds * 0.975) - 1]


def show(report: dict) -> str:
    twins = report["twins"]
    lines = [f"{'Points per gameweek':<22}{'before':>8}{'after':>8}"]
    lines += [
        f"{f'Most {side}':<22}{report[side]['before']:>8.2f}{report[side]['after']:>8.2f}"
        for side in ("bought", "sold")
    ]
    lines += [
        "",
        f"The most bought got {twins['crowd']:.2f} afterwards, and similar players few bought {twins['others']:.2f}.",
        f"The lead is likely between {twins['low']} and {twins['high']} points ({twins['times']} comparisons).",
        "",
        "Biggest rushes",
    ]
    lines += [
        f"  GW{b['gameweek']:<3}{b['name']:<14}{b['net_bought'] / 1e6:>4.1f}m {b['before']:>6.1f}{b['after']:>6.1f}"
        for b in report["bandwagons"]
    ]
    return "\n".join(lines)
