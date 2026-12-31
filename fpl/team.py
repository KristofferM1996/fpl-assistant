"""The arithmetic of a squad: free transfers, selling prices and whether a transfer is allowed.

A language model is bad at this, so it is done here and the model only gets the result.
"""

from collections import Counter

MAX_FREE = 5
MAX_PER_CLUB = 3
HIT = 4
UNLIMITED = ("wildcard", "freehit")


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
