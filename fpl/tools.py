"""What the assistant can do. Every tool only reads, and none of them can change your real team.

The agent and the MCP server use the same functions. The language model sees their names,
parameters and descriptions, so the descriptions are written for the model.
"""

import unicodedata
from collections import Counter
from collections.abc import Callable
from functools import cached_property
from pathlib import Path
from typing import Literal

from fpl.database import query, sql
from fpl.documents import Section
from fpl.forecast import Forecast, regular
from fpl.search import SearchIndex
from fpl.team import best_eleven, check_transfers, selling_price

STATUS = {
    "a": "available",
    "d": "doubtful",
    "i": "injured",
    "s": "suspended",
    "u": "has left the club",
    "n": "cannot play this match",
}
# Column to sort by. None means that it is not in the database, but worked out afterwards.
SORT = {
    "points": "points",
    "form": "form",
    "last5_points": "last5_points",
    "last5_xg": "last5_xg",
    "price": "price",
    "expected_points": None,
}
Position = Literal["GKP", "DEF", "MID", "FWD"]


class ToolProblem(ValueError):
    """The question cannot be answered as it was asked. The text tells the model what to do instead."""


def plain(text: str) -> str:
    """Lower case without accents, so that Odegaard finds Ødegaard."""
    text = text.casefold().replace("ø", "o").replace("æ", "ae").replace("ł", "l").replace("ß", "ss")
    text = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return " ".join(text.split())


def _rounded(values: list[float]) -> list[float]:
    return [round(v, 1) for v in values]


class Tools:
    def __init__(self, database: Path, rules: list[Section], embedder: Callable | None = None) -> None:
        self.database = database
        self.sections = rules
        self.embedder = embedder

    @cached_property
    def rules(self) -> SearchIndex:
        """Made at the first search, because it loads a model that nothing else needs."""
        return SearchIndex(self.sections, self.embedder)

    def all(self) -> list[Callable]:
        return [
            self.get_my_team,
            self.get_players,
            self.find_players,
            self.get_fixtures,
            self.suggest_transfers,
            self.check_transfer,
            self.search_rules,
        ]

    def get_my_team(self) -> dict:
        """Get the user's squad with captain, bench, selling prices, money in the bank, free transfers, chips used,
        injuries and each player's next three fixtures with the points he is expected to get. Transfers made for the
        next gameweek are not included, because FPL keeps them secret until the deadline."""
        squad = self._squad()
        facts = self._facts()
        fixtures = self._fixtures(3)
        expected = self._expected(squad, 3)
        return self._stamp(
            {
                "squad_from_gameweek": int(facts["squad_gameweek"]),
                "bank": int(facts["bank"]) / 10,
                "free_transfers_next_gameweek": int(facts["free_transfers"]),
                "chips_used": facts["chips_used"] or "none",
                "players": [
                    self._show(p)
                    | {
                        "place": "starts" if p["slot"] <= 11 else f"bench {p['slot'] - 11}",
                        "role": "captain" if p["is_captain"] else "vice-captain" if p["is_vice"] else None,
                        "selling_price": p["selling_price"] / 10,
                        "expected_points": _rounded(expected[p["id"]]),
                        "next_fixtures": self._for_position(fixtures[p["club_id"]], p["position"]),
                    }
                    for p in squad
                ],
            }
        )

    def get_players(self, names: list[str]) -> dict:
        """Get price, points, form, expected goals and assists, injuries, and fixtures with expected points
        for the next five gameweeks, for up to six players. Use it to compare players."""
        if not 1 <= len(names) <= 6:
            raise ToolProblem("Give one to six names.")
        return self._stamp({"players": self._with_forecast(self._find(names), 5)})

    def find_players(
        self,
        position: Position,
        max_price: float,
        sort_by: Literal["expected_points", "points", "form", "last5_points", "last5_xg", "price"] = "expected_points",
        club: str | None = None,
    ) -> dict:
        """Find the ten best players in a position up to a price in millions, for example to replace someone.
        Only players who are available and have played in the last five gameweeks are included.
        expected_points is a forecast for the next three gameweeks together."""
        if sort_by not in SORT:
            raise ToolProblem(f"Sort by one of: {', '.join(SORT)}")
        club_id = self._club(club)["id"] if club else None
        rows = query(
            self.database,
            f"""SELECT * FROM ({sql("players")})
                WHERE position = ? AND price <= ? AND status = 'a' AND last5_minutes > 0 AND (? IS NULL OR club_id = ?)
                ORDER BY {SORT[sort_by] or "points"} DESC, points DESC, id""",
            (position, round(max_price * 10), club_id, club_id),
        )
        fixtures = self._fixtures(3)
        expected = self._expected(rows, 3)
        if sort_by == "expected_points":
            rows.sort(key=lambda p: -sum(expected[p["id"]]))
        rows = rows[:10]
        return self._stamp(
            {
                "sorted_by": sort_by,
                "players": [
                    self._show(p)
                    | {
                        "expected_points": _rounded(expected[p["id"]]),
                        "next_fixtures": self._for_position(fixtures[p["club_id"]], p["position"]),
                    }
                    for p in rows
                ],
            }
        )

    def get_fixtures(self, club: str, gameweeks: int = 5) -> dict:
        """Get a club's next matches. attack is how hard the match is for its midfielders and forwards, and defence
        how hard it is for its goalkeeper and defenders, from 1 (easiest) to 5 (hardest). They come from the expected
        goals the opponent has created and conceded at home or away this season. It is not FPL's own rating."""
        if not 1 <= gameweeks <= 10:
            raise ToolProblem("Ask for 1 to 10 gameweeks.")
        found = self._club(club)
        return self._stamp({"club": found["name"], "gameweeks": self._fixtures(gameweeks)[found["id"]]})

    def suggest_transfers(self, gameweeks: int = 3, count: int = 5) -> dict:
        """Find the best single transfers for the user's team. Every allowed transfer is tried. gain is how many more
        points the best line-up is expected to give over the gameweeks, before any points deducted. It is a forecast
        from chances, playing time and opponents, and it misses by more than two points per player and match. So a small
        gain means that it is just as good to save the transfer. It does not know about news from today."""
        if not 1 <= gameweeks <= 8 or not 1 <= count <= 10:
            raise ToolProblem("Ask for 1 to 8 gameweeks and 1 to 10 suggestions.")
        ranked = self._ranked_transfers(gameweeks)
        expected, free, bank = ranked["expected"], ranked["free"], ranked["bank"]
        return self._stamp(
            {
                "gameweeks": gameweeks,
                "expected_points_without_transfer": round(ranked["now"], 1),
                "free_transfers": free,
                "points_deducted": 0 if free else 4,
                "suggestions": [
                    {
                        "out": out["name"],
                        "out_full_name": out["full_name"],
                        "in": new["name"],
                        "in_full_name": new["full_name"],
                        "club": new["club"],
                        "gain": round(gain, 1),
                        "bank_after": (bank + out["selling_price"] - new["price"]) / 10,
                        "expected_points_out": _rounded(expected[out["id"]]),
                        "expected_points_in": _rounded(expected[new["id"]]),
                    }
                    for gain, out, new in ranked["found"][:count]
                ],
            }
        )

    def check_transfer(self, players_out: list[str], players_in: list[str]) -> dict:
        """Check if transfers in the user's team are allowed by the rules and the budget, and how many points they
        cost. Always use this before you recommend a transfer."""
        out, new = self._find(players_out), self._find(players_in)
        facts = self._facts()
        result = check_transfers(self._squad(), out, new, int(facts["bank"]), int(facts["free_transfers"]))
        return self._stamp(result)

    def search_rules(self, query: str) -> list[Section]:
        """Search the FPL rules, for example about chips, points or prices. Returns the closest sections, best first.
        There are always results, also when the rules have no answer, so check that they answer the question."""
        if not query.strip():
            raise ToolProblem("The query is empty. Write what you want to know.")
        return self.rules.search(query)

    # Not for the language model, but for the page in page.py

    def fixture_grid(self, gameweeks: int) -> list[dict]:
        """Every club's next matches."""
        fixtures = self._fixtures(gameweeks)
        clubs = query(self.database, "SELECT * FROM clubs ORDER BY name")
        return [{"name": c["name"], "code": c["code"], "gameweeks": fixtures[c["id"]]} for c in clubs]

    def transfer_options(self, gameweeks: int, per_player: int) -> list[dict]:
        """The best replacements for every player in the squad, best first, when they make the team better."""
        ranked = self._ranked_transfers(gameweeks)
        options, count = [], Counter()
        for gain, out, new in ranked["found"]:
            if gain >= 0.05 and count[out["id"]] < per_player:
                count[out["id"]] += 1
                bank = (ranked["bank"] + out["selling_price"] - new["price"]) / 10
                options.append({"out": out, "in": new, "gain": round(gain, 1), "bank": bank})
        incoming = list({o["in"]["id"]: o["in"] for o in options}.values())
        shown = {p["id"]: s for p, s in zip(incoming, self._with_forecast(incoming, gameweeks), strict=True)}
        return [o | {"out": o["out"]["full_name"], "in": shown[o["in"]["id"]]} for o in options]

    def next_forecasts(self) -> dict:
        """What the forecast and the season average say about the next match of everyone who starts regularly.
        Left out: players who may not play, and clubs with no match or two."""
        rows = query(self.database, sql("history"))
        matches = {club: weeks[0]["matches"] for club, weeks in self._fixtures(1).items() if weeks}
        past = {}
        for row in rows:
            past.setdefault(row["player"], []).append(row)
        players = [
            p
            for p in query(self.database, sql("players"))
            if p["status"] == "a" and len(matches.get(p["club_id"], ())) == 1 and regular(past.get(p["id"], []))
        ]
        expected = self._expected(players, 1)
        return {
            p["id"]: (expected[p["id"]][0], sum(r["points"] for r in past[p["id"]]) / len(past[p["id"]]))
            for p in players
        }

    # What the tools above are made of

    def _ranked_transfers(self, gameweeks: int) -> dict:
        """Every allowed transfer to a better player, and what it does for the best line-up."""
        squad, facts = self._squad(), self._facts()
        bank, free = int(facts["bank"]), int(facts["free_transfers"])
        players = query(self.database, sql("players"))
        expected = self._expected(players, gameweeks)

        def total(team: list[dict]) -> float:
            weeks = range(len(expected[team[0]["id"]]))
            return sum(best_eleven([(p["position"], expected[p["id"]][w]) for p in team]) for w in weeks)

        now = total(squad)
        found = []
        for out in squad:
            rest = [p for p in squad if p is not out]
            for new in players:
                if (
                    new["position"] == out["position"]
                    and new["status"] == "a"
                    and new["price"] <= out["selling_price"] + bank
                    and sum(expected[new["id"]]) > sum(expected[out["id"]])
                    and check_transfers(squad, [out], [new], bank, free)["allowed"]
                ):
                    found.append((total([*rest, new]) - now, out, new))
        found.sort(key=lambda f: -f[0])
        return {"now": now, "found": found, "expected": expected, "free": free, "bank": bank}

    def _with_forecast(self, players: list[dict], gameweeks: int) -> list[dict]:
        fixtures, expected = self._fixtures(gameweeks), self._expected(players, gameweeks)
        return [
            self._show(p)
            | {
                "expected_points": _rounded(expected[p["id"]]),
                "next_fixtures": self._for_position(fixtures[p["club_id"]], p["position"]),
            }
            for p in players
        ]

    def _expected(self, players: list[dict], gameweeks: int) -> dict[int, list[float]]:
        """Expected points for each of the next gameweeks. An injured player gets less, and 0 if he cannot play."""
        forecast = Forecast(query(self.database, sql("history")))
        clubs = {c["code"]: c["id"] for c in query(self.database, "SELECT id, code FROM clubs")}
        fixtures = self._fixtures(gameweeks)
        result = {}
        for p in players:
            fit = (100 if p["status"] == "a" else 0) if p["chance_next"] is None else p["chance_next"]
            result[p["id"]] = [
                sum(
                    fit / 100 * (forecast.points(p["id"], clubs[m["opponent"]], m["venue"] == "home") or 0)
                    for m in week["matches"]
                )
                for week in fixtures[p["club_id"]]
            ]
        return result

    def _facts(self) -> dict:
        return {f["name"]: f["value"] for f in query(self.database, "SELECT * FROM facts")}

    def _stamp(self, result: dict) -> dict:
        [week] = query(self.database, "SELECT number, deadline FROM gameweeks WHERE is_next") or [None]
        return {
            "data_from": self._facts()["updated"],
            "next_gameweek": week and week["number"],
            "next_deadline": week and week["deadline"],
        } | result

    def _squad(self) -> list[dict]:
        rows = query(
            self.database,
            f"""SELECT p.*, s.slot, s.is_captain, s.is_vice, s.bought_for
                FROM squad AS s JOIN ({sql("players")}) AS p ON p.id = s.player ORDER BY s.slot""",
        )
        if not rows:
            raise ToolProblem("The user has not added a team. It is done with: python -m fpl update --team NUMBER")
        return [p | {"selling_price": selling_price(p["bought_for"], p["price"])} for p in rows]

    def _find(self, names: list[str]) -> list[dict]:
        """Exactly one player per name, or an explanation. It never guesses between two players."""
        players = query(self.database, sql("players"))
        found = []
        for name in names:
            wanted = plain(name)
            columns = ("name", "full_name", "known_name")
            matches = [p for p in players if wanted in {plain(p[c]) for c in columns}]
            if not matches:
                words = set(wanted.split())
                parts = [(p, set(plain(" ".join(p[c] for c in columns)).split())) for p in players]
                matches = [p for p, own in parts if words and words <= own]
            if not matches:
                raise ToolProblem(f"No player is called '{name}'. Check the spelling.")
            if len(matches) > 1:
                options = ", ".join(f"{p['full_name']} ({p['club']}, {p['position']})" for p in matches[:8])
                raise ToolProblem(f"'{name}' can be several players. Use the full name: {options}")
            found.append(matches[0])
        return found

    def _club(self, name: str) -> dict:
        clubs = query(self.database, "SELECT * FROM clubs ORDER BY name")
        for club in clubs:
            if plain(name) in (plain(club["name"]), plain(club["code"])):
                return club
        raise ToolProblem(f"No club is called '{name}'. Use one of: {', '.join(c['name'] for c in clubs)}")

    def _fixtures(self, count: int) -> dict[int, list[dict]]:
        """The next gameweeks for every club. A gameweek without a match is included, with an empty list."""
        clubs = {c["id"]: c["code"] for c in query(self.database, "SELECT id, code FROM clubs")}
        difficulty = {(d["club"], d["venue"]): d for d in query(self.database, sql("difficulty"))}
        weeks = query(
            self.database,
            "SELECT number FROM gameweeks WHERE number >= (SELECT number FROM gameweeks WHERE is_next) "
            "ORDER BY number LIMIT ?",
            (count,),
        )
        result = {c: [{"gameweek": w["number"], "matches": []} for w in weeks] for c in clubs}
        if not weeks:
            return result
        first, last = weeks[0]["number"], weeks[-1]["number"]
        for f in query(
            self.database, "SELECT * FROM fixtures WHERE gameweek BETWEEN ? AND ? ORDER BY kickoff, id", (first, last)
        ):
            for club, opponent, venue, opponent_venue in (
                (f["home"], f["away"], "home", "away"),
                (f["away"], f["home"], "away", "home"),
            ):
                rating = difficulty.get((opponent, opponent_venue), {})
                match = {"opponent": clubs[opponent], "venue": venue}
                match |= {side: rating.get(side) for side in ("attack", "defence")}
                result[club][f["gameweek"] - first]["matches"].append(match)
        return result

    @staticmethod
    def _for_position(weeks: list[dict], position: str) -> list[str]:
        """Short form with the rating that matters for the player, such as 'GW19: TOT home, difficulty 4'."""
        side = "defence" if position in ("GKP", "DEF") else "attack"
        lines = []
        for week in weeks:
            matches = [f"{m['opponent']} {m['venue']}, difficulty {m[side] or 'unknown'}" for m in week["matches"]] or [
                "no match"
            ]
            lines.append(f"GW{week['gameweek']}: {' and '.join(matches)}")
        return lines

    @staticmethod
    def _show(p: dict) -> dict:
        keep = ("name", "full_name", "club", "position", "points", "form", "minutes", "goals", "assists", "xg", "xa")
        keep += ("last5_minutes", "last5_points", "last5_xg", "last5_xa")
        chance = p["chance_next"]
        return {k: p[k] for k in keep} | {
            "price": p["price"] / 10,
            "selected_by_percent": p["selected_by"],
            "status": STATUS.get(p["status"], p["status"]),
            "chance_of_playing_percent": 100 if chance is None and p["status"] == "a" else chance,
            "news": p["news"] or None,
        }
