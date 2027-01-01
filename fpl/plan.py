"""Finds the best transfers when several are made together.

Two transfers can be worth more than the best single ones, for example when one frees the money for the other. There
are far too many combinations to try, so this is solved as a whole-number problem, which still gives the best answer."""

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_array

from fpl.team import LINE_UP, MAX_PER_CLUB

SMALL = 0.01  # points. A transfer that gives less than this is not worth listing


def best_squad(
    squad: list[dict], market: list[dict], expected: dict[int, list[float]], bank: int, count: int
) -> tuple[list[dict], list[dict]] | None:
    """Players out and in for the best squad with at most this many transfers, or None if no squad is allowed."""
    owned = {p["id"] for p in squad}
    players = squad + [p for p in market if p["id"] not in owned and any(expected[p["id"]])]
    weeks = len(expected[squad[0]["id"]])
    n, points = len(players), np.array([expected[p["id"]] for p in players]).T.reshape(weeks, -1)
    # The unknowns, each 0 or 1: who is in the squad, then who starts and who is captain in each gameweek.
    starts, captain = (lambda w: n * (1 + 2 * w)), (lambda w: n * (2 + 2 * w))
    size = n * (1 + 2 * weeks)
    rows, columns, values, low, high = [], [], [], [], []

    def rule(where, numbers, at_least, at_most):
        rows.extend([len(low)] * len(where))
        columns.extend(where)
        values.extend(numbers)
        low.append(at_least)
        high.append(at_most)

    new = np.array([p["id"] not in owned for p in players])
    price = np.array([p["price"] if fresh else p["selling_price"] for p, fresh in zip(players, new, strict=True)])
    everyone = np.arange(n)
    rule(everyone, price, 0, bank + price[~new].sum())
    rule(everyone[new], np.ones(new.sum()), 0, count)
    places = {name: np.array([i for i, p in enumerate(players) if p["position"] == name]) for name in LINE_UP}
    for name, where in places.items():
        have = sum(p["position"] == name for p in squad)
        rule(where, np.ones(len(where)), have, have)
    for club in {p["club"] for p in players}:
        where = [i for i, p in enumerate(players) if p["club"] == club]
        rule(where, [1] * len(where), 0, MAX_PER_CLUB)
    for w in range(weeks):
        rule(starts(w) + everyone, np.ones(n), 11, 11)
        rule(captain(w) + everyone, np.ones(n), 1, 1)
        for name, (fewest, most) in LINE_UP.items():
            rule(starts(w) + places[name], np.ones(len(places[name])), fewest, most)
        for i in range(n):
            rule((starts(w) + i, i), (1, -1), -1, 0)  # only the squad can start
            rule((captain(w) + i, starts(w) + i), (1, -1), -1, 0)  # only a starter can be captain

    gain = np.concatenate([-SMALL * new, *(points[w] for w in range(weeks) for _ in range(2))])
    result = milp(
        -gain,
        integrality=np.ones(size),
        bounds=Bounds(0, 1),
        constraints=LinearConstraint(coo_array((values, (rows, columns)), shape=(len(low), size)).tocsr(), low, high),
        options={"time_limit": 30},
    )
    if result.status != 0:
        return None
    chosen = result.x[:n] > 0.5
    order = list(LINE_UP)
    out = [p for p, keep, fresh in zip(players, chosen, new, strict=True) if not keep and not fresh]
    into = [p for p, keep, fresh in zip(players, chosen, new, strict=True) if keep and fresh]
    return tuple(sorted(side, key=lambda p: order.index(p["position"])) for side in (out, into))
