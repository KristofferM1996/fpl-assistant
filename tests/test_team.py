import pytest

from fpl.team import best_eleven, check_transfers, free_transfers, purchase_prices, selling_price


def weeks(*used):
    return [{"event": i, "event_transfers": n} for i, n in enumerate(used, 1)]


@pytest.mark.parametrize(
    "used, chips, expected",
    [
        ([0], {}, 1),  # the first gameweek gives one
        ([0, 0], {}, 2),
        ([0, 1], {}, 1),
        ([0, 3], {}, 1),  # two of them cost points, and that does not follow you
        ([0] * 9, {}, 5),  # never more than five
        ([0, 0, 12], {3: "wildcard"}, 2),  # kept, but no new one
        ([0, 0, 12, 0], {3: "freehit"}, 3),
        ([0, 0, 1], {3: "3xc"}, 2),  # other chips change nothing
    ],
)
def test_free_transfers(used, chips, expected):
    assert free_transfers(weeks(*used), chips) == expected


@pytest.mark.parametrize("bought, now, sells", [(75, 78, 76), (75, 76, 75), (75, 77, 76), (75, 70, 70), (75, 75, 75)])
def test_you_keep_half_of_a_rise_and_all_of_a_fall(bought, now, sells):
    assert selling_price(bought, now) == sells


def test_the_last_purchase_counts_and_free_hit_players_are_given_back():
    transfers = [
        {"time": "3", "event": 5, "element_in": 1, "element_in_cost": 90},
        {"time": "1", "event": 2, "element_in": 1, "element_in_cost": 70},
        {"time": "2", "event": 4, "element_in": 2, "element_in_cost": 99},
    ]
    assert purchase_prices(transfers, {4: "freehit"}, {1: 60, 2: 50, 3: 40}) == {1: 90, 2: 50, 3: 40}


def player(id, club="AAA", position="MID", price=50, status="a"):
    return {
        "id": id,
        "name": f"P{id}",
        "club": club,
        "position": position,
        "price": price,
        "status": status,
        "selling_price": price,
    }


SQUAD = [player(1), player(2), player(3, "BBB"), player(4, "BBB", "DEF")]


def test_a_transfer_that_is_fine():
    result = check_transfers(SQUAD, [SQUAD[2]], [player(9, "CCC", price=55)], bank=10, free=1)
    assert result == {
        "allowed": True,
        "problems": [],
        "bank_after": 0.5,
        "free_transfers_used": 1,
        "points_deducted": 0,
    }


def test_transfers_beyond_the_free_ones_cost_four_points_each():
    out, new = SQUAD[:3], [player(7, "CCC"), player(8, "CCC"), player(9, "CCC")]
    assert check_transfers(SQUAD, out, new, bank=0, free=1)["points_deducted"] == 8


@pytest.mark.parametrize(
    "out, new, problem",
    [
        ([SQUAD[0]], [player(9, "CCC", price=61)], "0.1 million too much"),
        ([SQUAD[0]], [player(9, "CCC", "FWD")], "same positions"),
        ([SQUAD[2]], [player(9, "AAA"), player(10, "AAA")], "must be the same"),
        ([SQUAD[2], SQUAD[3]], [player(9, "AAA"), player(10, "AAA", "DEF")], "4 players from AAA"),
        ([SQUAD[0]], [SQUAD[1]], "already in the squad"),
        ([player(9)], [player(10, "CCC")], "not in the squad"),
        ([SQUAD[0]], [player(9, "CCC", status="u")], "has left"),
        ([SQUAD[0], SQUAD[0]], [player(8, "CCC"), player(9, "CCC")], "named twice"),
        ([], [], "at least one"),
    ],
)
def test_a_transfer_that_breaks_a_rule_says_why(out, new, problem):
    result = check_transfers(SQUAD, out, new, bank=10, free=1)
    assert not result["allowed"]
    assert any(problem in p for p in result["problems"])


def test_the_best_line_up_is_legal_and_counts_the_captain_twice():
    squad = [("GKP", 9), ("GKP", 8), *[("DEF", 1)] * 5, *[("MID", 5)] * 5, *[("FWD", 4)] * 3]
    # 1 goalkeeper, 3 defenders, 5 midfielders and 2 forwards. The second goalkeeper must sit out.
    assert best_eleven(squad) == 9 + 3 * 1 + 5 * 5 + 2 * 4 + 9
