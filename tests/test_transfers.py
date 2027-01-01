"""The transfers themselves: who is available when, which one is best, and several at the same time."""

from datetime import date
from itertools import combinations

import pytest
from fake_fpl import player_id

from fpl.__main__ import show_plans, show_transfers
from fpl.fitness import availability, return_date
from fpl.plan import best_squad
from fpl.team import check_transfers, most_gain, rank_transfers, squad_points
from fpl.tools import ToolProblem, _advice, chance_to_gain

DEADLINE = date(2027, 1, 5)


def news(status, chance, text=""):
    return {"status": status, "chance_next": chance, "news": text}


def chances(player, days=((0, 5), (1, 12), (2, 19))):
    return [availability(player, ahead, date(2027, 1, day), DEADLINE) for ahead, day in days]


def test_the_year_is_the_one_that_is_closest():
    assert return_date("Knee injury - Expected back 31 Jan", date(2026, 12, 20)) == date(2027, 1, 31)
    assert return_date("Suspended until 30 Dec", DEADLINE) == date(2026, 12, 30)
    assert return_date("Knee injury - Unknown return date", DEADLINE) is None
    assert return_date("Expected back 29 Feb", DEADLINE) in (None, date(2028, 2, 29))


@pytest.mark.parametrize(
    "player, expected",
    [
        (news("a", None), [1, 1, 1]),
        (news("s", 0, "Suspended until 16 Jan"), [0, 0, 1]),
        (news("s", 0), [0, 1, 1]),
        (news("i", 0, "Hamstring injury - Expected back 12 Jan"), [0, 1, 1]),
        (news("i", 0, "Knee injury - Unknown return date"), [0, 0, 0]),
        (news("d", 50, "Knock - 50% chance of playing"), [0.5, 0.75, 0.875]),
        (news("u", 0, "Has joined Leeds permanently"), [0, 0, 0]),
    ],
)
def test_a_player_is_only_out_for_as_long_as_fpl_says(player, expected):
    assert chances(player) == expected


def test_one_match_out_does_not_make_a_player_worthless(fake, make):
    fit = make().get_players(["Ashfordo"])["players"][0]["expected_points"]
    fake.changes[player_id(1, 14)] = {"status": "s", "chance_of_playing_next_round": 0, "news": "Suspended"}
    out = make().get_players(["Ashfordo"])["players"][0]["expected_points"]
    assert out[0] == 0
    assert out[1:] == fit[1:]


def player(id, position, points, club="X", price=50):
    who = {"id": id, "name": f"P{id}", "position": position, "club": f"{club}{id}", "price": price}
    return who | {"selling_price": price, "status": "a"}, points


def team(*keepers):
    others = ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
    pairs = [*keepers, *(player(i, name, [3.0, 3.0]) for i, name in enumerate(others, 10))]
    return [p for p, _ in pairs], {p["id"]: points for p, points in pairs}


def test_a_keeper_who_is_worse_in_total_can_be_the_best_transfer():
    """He only starts when he is the better of the two, so his total does not decide."""
    squad, expected = team(player(1, "GKP", [5.0, 5.0]), player(2, "GKP", [6.0, 1.0]))
    new, points = player(3, "GKP", [1.0, 8.0])
    expected[3] = points
    best, second = rank_transfers(squad, [new], expected, 0)
    assert (best[1]["id"], second[1]["id"]) == (1, 2)
    assert best[0] > second[0]


def test_a_transfer_that_gives_nothing_is_not_suggested():
    squad, expected = team(player(1, "GKP", [5.0, 5.0]), player(2, "GKP", [1.0, 1.0]))
    new, points = player(3, "GKP", [4.0, 4.0])  # a better reserve, who never starts
    assert rank_transfers(squad, [new], expected | {3: points}, 0) == []


def test_no_transfer_gives_more_than_the_limit_that_saves_time(tools):
    ranked = tools._ranked_transfers(3)
    assert ranked["found"]
    for gain, out, new in ranked["found"]:
        assert gain <= most_gain(ranked["expected"][out["id"]], ranked["expected"][new["id"]]) + 1e-9


def every_pair(squad, market, expected, bank):
    """The slow way to find the best two transfers, to compare with."""
    now, best = squad_points(squad, expected), 0
    for out in combinations(squad, 2):
        rest = [p for p in squad if p not in out]
        for new in combinations(market, 2):
            if check_transfers(squad, list(out), list(new), bank, 2)["allowed"]:
                best = max(best, squad_points(rest + list(new), expected) - now)
    return best


def test_two_transfers_together_are_as_good_as_trying_every_pair():
    squad, expected = team(player(1, "GKP", [3.0, 3.0]), player(2, "GKP", [1.0, 1.0]))
    market = [
        player(50, "MID", [9.0, 9.0], price=70),  # too expensive, unless the other transfer frees the money
        player(51, "DEF", [3.5, 3.5], price=30),
        player(52, "DEF", [4.5, 4.5], price=50),
        player(53, "FWD", [4.0, 2.0], price=45),
        player(54, "MID", [5.0, 5.0], price=50),
    ]
    expected |= {p["id"]: points for p, points in market}
    market = [p for p, _ in market]
    out, new = best_squad(squad, market, expected, 0, 2)
    gain = squad_points([p for p in squad if p not in out] + new, expected) - squad_points(squad, expected)
    assert {p["id"] for p in new} == {50, 51}
    assert gain == pytest.approx(every_pair(squad, market, expected, 0))


def test_one_transfer_is_the_same_with_both_methods(fake, make):
    fake.changes[player_id(6, 7)] = {"extra_xg": 1.5}
    tools = make()
    best = tools.suggest_transfers()["suggestions"][0]
    plans = tools.plan_transfers(max_transfers=3)["plans"]
    assert plans[0]["gain"] == best["gain"]
    assert [p["transfers"] for p in plans] == list(range(1, len(plans) + 1))
    assert [p["gain"] for p in plans] == sorted(p["gain"] for p in plans)


def test_points_deducted_are_part_of_the_answer(fake, make):
    tools = make()
    import sqlite3

    with sqlite3.connect(tools.database) as db:
        db.execute("UPDATE facts SET value = '0' WHERE name = 'free_transfers'")
    db.close()
    result = tools.suggest_transfers()
    assert result["points_deducted"] == 4
    assert all(s["net_gain"] == pytest.approx(s["gain"] - 4, abs=0.06) for s in result["suggestions"])


def test_a_small_gain_is_not_worth_a_saved_transfer():
    assert "Save" in _advice(0.8, 1)
    assert _advice(4.0, 1) == "Make the transfer."
    assert "Save" in _advice(3.0, 2, 2)  # two transfers must be worth two saved ones
    assert "sixth" in _advice(0.8, 5)


def test_the_chance_is_even_when_nothing_is_gained():
    assert chance_to_gain(0, 3) == 50
    assert 50 < chance_to_gain(2, 3) < chance_to_gain(6, 3) < 100


def test_the_number_of_gameweeks_is_the_one_that_is_left(fake, make):
    fake.play_until(14)
    tools = make()
    assert tools.suggest_transfers(3)["gameweeks"] == 1
    assert tools.plan_transfers(3)["gameweeks"] == 1


def test_a_search_never_goes_over_the_price(tools):
    assert tools.find_players("MID", 4.99)["players"] == []
    assert tools.find_players("MID", 5.0)["players"]


@pytest.mark.parametrize("name", ["", "  ", "-"])
def test_an_empty_name_is_refused(tools, name):
    with pytest.raises(ToolProblem, match="empty"):
        tools.get_players([name])


def test_a_position_is_checked(tools):
    with pytest.raises(ToolProblem, match="GKP, DEF, MID, FWD"):
        tools.find_players("mid", 10)


@pytest.mark.parametrize(
    "real, typed",
    [("Gibbs-White", "gibbs white"), ("Kadıoğlu", "kadioglu"), ("Đorđe", "dorde"), ("O'Reilly", "oreilly")],
)
def test_names_work_the_way_people_type_them(fake, make, real, typed):
    fake.changes[8] = {"web_name": real, "second_name": real}
    assert make().get_players([typed])["players"][0]["name"] == real


def test_two_players_with_the_same_full_name_have_an_id(fake, make):
    for who in (8, 30):
        fake.changes[who] = {"web_name": "Silva", "first_name": "João", "second_name": "Silva"}
    tools = make()
    with pytest.raises(ToolProblem, match="id 30"):
        tools.get_players(["João Silva"])
    assert tools.get_players(["30"])["players"][0]["id"] == 30


def test_new_data_is_used_at_once_although_work_is_remembered(fake, make):
    from fpl.api import FplApi
    from fpl.database import query, update

    tools = make()
    before = tools.get_players(["Fenwayo"])["players"][0]["expected_points"]
    fake.changes[player_id(6, 14)] = {"extra_xg": 3}
    update(tools.database, FplApi(fake))
    tools._kept_from = "earlier"  # the test is faster than the clock in the database
    assert query(tools.database, "SELECT 1 AS one")
    fake.play_until(11)
    assert tools.get_players(["Fenwayo"])["players"][0]["expected_points"] != before


def test_old_data_has_a_warning_the_model_can_see(tools):
    import sqlite3

    assert "warning" not in tools.get_my_team()
    with sqlite3.connect(tools.database) as db:
        db.execute("UPDATE facts SET value = '2026-09-01T10:00:00+00:00' WHERE name = 'updated'")
    db.close()
    assert "python -m fpl update" in tools.get_my_team()["warning"]


def test_the_plans_can_be_read_in_a_terminal(fake, make):
    for place in (2, 7):
        fake.changes[player_id(6, place)] = {"extra_xg": 1.5}
    tools = make()
    shown = show_plans(tools.plan_transfers())
    assert "Fenwayh" in shown and "2: +" in shown and "Make 2 transfers." in shown
    assert "Make the transfer." in show_transfers(tools.suggest_transfers())
    assert "No transfer" in show_plans({"plans": []})
