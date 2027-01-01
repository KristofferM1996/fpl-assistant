"""The arithmetic of a squad: free transfers, selling prices and whether a transfer is allowed.

A language model is bad at this, so it is done here and the model only gets the result.
"""

from collections import Counter

MAX_FREE = 5
MAX_PER_CLUB = 3
HIT = 4
UNLIMITED = ("wildcard", "freehit")
# Fewest and most of each position in a legal line-up. 2 midfielders, since there are only 5 defenders and 3 forwards.
LINE_UP = {"GKP": (1, 1), "DEF": (3, 5), "MID": (2, 5), "FWD": (1, 3)}


def free_transfers(gameweeks: list[dict], chips: dict[int, str]) -> int:
    """Free transfers for the next gameweek, counted from the first one the team played."""
    free = 0  # the transfers before the first deadline are unlimited and do not count
    for week in gameweeks:
        if chips.get(week["event"]) in UNLIMITED:
            continue  # saved transfers are kept, but no new one is added
        free = min(MAX_FREE, max(0, free - week["event_transfers"]) + 1)
    return free


def purchase_prices(transfers: list[dict], chips: dict[int, str], start_prices: dict[int, int]) -> dict[int, int]:
    """What each player was bought for. Players from the first squad cost what they did at the start."""
    prices = dict(start_prices)
    for transfer in sorted(transfers, key=lambda t: t["time"]):
        if chips.get(transfer["event"]) != "freehit":  # those players are given back
            prices[transfer["element_in"]] = transfer["element_in_cost"]
    return prices


def selling_price(bought_for: int, price: int) -> int:
    """You keep half of a rise, rounded down to 0.1 million, and take the whole fall."""
    return bought_for + (price - bought_for) // 2 if price > bought_for else price


def best_line_up(players: list[tuple[str, float]]) -> list[int]:
    """The places in the list of the 11 who give most points in a legal line-up, best first. The best is captain."""
    best_first = sorted(range(len(players)), key=lambda i: -players[i][1])
    by_position = {p: [i for i in best_first if players[i][0] == p] for p in LINE_UP}
    chosen = {i for p, (fewest, _) in LINE_UP.items() for i in by_position[p][:fewest]}
    rest = [i for i in best_first if i not in chosen and players[i][0] != "GKP"]
    chosen.update(rest[: 11 - len(chosen)])
    return [i for i in best_first if i in chosen]


def best_eleven(players: list[tuple[str, float]]) -> float:
    """The points of the best line-up, with the captain counted twice."""
    points = [players[i][1] for i in best_line_up(players)]
    return sum(points) + points[0] if points else 0.0


def squad_points(team: list[dict], expected: dict[int, list[float]]) -> float:
    """The points of the best line-up in each gameweek, added together."""
    weeks = range(len(expected[team[0]["id"]]))
    return sum(best_eleven([(p["position"], expected[p["id"]][w]) for p in team]) for w in weeks)


def most_gain(out: list[float], new: list[float]) -> float:
    """A transfer can never give more than this: he starts as captain in every gameweek where he is the better one."""
    return sum(2 * max(0.0, n - o) for o, n in zip(out, new, strict=True))


def rank_transfers(
    squad: list[dict], market: list[dict], expected: dict[int, list[float]], bank: int, worth: float = 0.05
) -> list[tuple[float, dict, dict]]:
    """Every allowed transfer that makes the best line-up better, as (gain, out, in) with the best first.

    The total of each player is not compared first: someone who is worse in total can still be better in the one
    gameweek where he would start."""
    now = squad_points(squad, expected)
    found = []
    for out in squad:
        rest = [p for p in squad if p is not out]
        for new in market:
            if (
                new["position"] == out["position"]
                and new["price"] <= out["selling_price"] + bank
                and most_gain(expected[out["id"]], expected[new["id"]]) >= worth
                and check_transfers(squad, [out], [new], bank, 1)["allowed"]
                and (gain := squad_points([*rest, new], expected) - now) >= worth
            ):
                found.append((gain, out, new))
    return sorted(found, key=lambda f: -f[0])


def check_transfers(squad: list[dict], out: list[dict], new: list[dict], bank: int, free: int) -> dict:
    """Says if the transfers are allowed, why not, and what they cost."""
    problems = []
    owned = {p["id"] for p in squad}
    if len(out) != len(new) or not out:
        problems.append("The number of players out and in must be the same, and at least one.")
    if len({p["id"] for p in out}) < len(out) or len({p["id"] for p in new}) < len(new):
        problems.append("The same player is named twice.")
    problems += [f"{p['name']} is not in the squad." for p in out if p["id"] not in owned]
    problems += [f"{p['name']} is already in the squad." for p in new if p["id"] in owned]
    problems += [f"{p['name']} has left the Premier League." for p in new if p["status"] == "u"]
    if Counter(p["position"] for p in out) != Counter(p["position"] for p in new):
        problems.append("Players in must have the same positions as the players out.")

    leaving = {p["id"] for p in out}
    after = [p for p in squad if p["id"] not in leaving] + new
    problems += [
        f"That gives {count} players from {club}. The limit is {MAX_PER_CLUB}."
        for club, count in Counter(p["club"] for p in after).items()
        if count > MAX_PER_CLUB
    ]
    sold = sum(p["selling_price"] for p in squad if p["id"] in leaving)
    left = bank + sold - sum(p["price"] for p in new)
    if left < 0:
        problems.append(f"It costs {-left / 10:.1f} million too much.")
    extra = max(0, len(new) - free)
    return {
        "allowed": not problems,
        "problems": problems,
        "bank_after": left / 10,
        "free_transfers_used": min(len(new), free),
        "points_deducted": extra * HIT,
    }
