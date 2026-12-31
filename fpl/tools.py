"""What the assistant can do. Every tool only reads, and none of them can change your real team.

The agent and the MCP server use the same functions. The language model sees their names,
parameters and descriptions, so the descriptions are written for the model.
"""

import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from fpl.database import query, sql
from fpl.documents import Section
from fpl.search import SearchIndex
from fpl.team import check_transfers, selling_price

STATUS = {
    "a": "available",
    "d": "doubtful",
    "i": "injured",
    "s": "suspended",
    "u": "has left the club",
    "n": "cannot play this match",
}
SORT = {"points": "points", "form": "form", "last5_points": "last5_points", "last5_xg": "last5_xg", "price": "price"}
Position = Literal["GKP", "DEF", "MID", "FWD"]


class ToolProblem(ValueError):
    """The question cannot be answered as it was asked. The text tells the model what to do instead."""


def plain(text: str) -> str:
    """Lower case without accents, so that Odegaard finds Ødegaard."""
    text = text.casefold().replace("ø", "o").replace("æ", "ae").replace("ł", "l").replace("ß", "ss")
    text = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return " ".join(text.split())


class Tools:
    def __init__(self, database: Path, rules: list[Section], embedder: Callable | None = None) -> None:
        self.database = database
        self.rules = SearchIndex(rules, embedder)

    def all(self) -> list[Callable]:
        return [
            self.get_my_team,
            self.get_players,
            self.find_players,
            self.get_fixtures,
            self.check_transfer,
            self.search_rules,
        ]

    def get_my_team(self) -> dict:
        """Get the user's squad with captain, bench, selling prices, money in the bank, free transfers, chips used,
        injuries and each player's next three fixtures. Transfers made for the next gameweek are not included,
        because FPL keeps them secret until the deadline."""
        squad = self._squad()
        facts = self._facts()
        fixtures = self._fixtures(3)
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
                        "next_fixtures": self._for_position(fixtures[p["club_id"]], p["position"]),
                    }
                    for p in squad
                ],
            }
        )

    def get_players(self, names: list[str]) -> dict:
        """Get price, points, form, expected goals and assists, injuries and the next five fixtures for up to
        six players. Use it to compare players."""
        if not 1 <= len(names) <= 6:
            raise ToolProblem("Give one to six names.")
        fixtures = self._fixtures(5)
        return self._stamp(
            {
                "players": [
                    self._show(p) | {"next_fixtures": self._for_position(fixtures[p["club_id"]], p["position"])}
                    for p in self._find(names)
                ]
            }
        )

    def find_players(
        self,
        position: Position,
        max_price: float,
        sort_by: Literal["points", "form", "last5_points", "last5_xg", "price"] = "last5_points",
        club: str | None = None,
    ) -> dict:
        """Find the ten best players in a position up to a price in millions, for example to replace someone.
        Only players who are available and have played in the last five gameweeks are included."""
        if sort_by not in SORT:
            raise ToolProblem(f"Sort by one of: {', '.join(SORT)}")
        club_id = self._club(club)["id"] if club else None
        rows = query(
            self.database,
            f"""SELECT * FROM ({sql("players")})
                WHERE position = ? AND price <= ? AND status = 'a' AND last5_minutes > 0 AND (? IS NULL OR club_id = ?)
                ORDER BY {SORT[sort_by]} DESC, points DESC, id LIMIT 10""",
            (position, round(max_price * 10), club_id, club_id),
        )
        fixtures = self._fixtures(3)
        return self._stamp(
            {
                "sorted_by": sort_by,
                "players": [
                    self._show(p) | {"next_fixtures": self._for_position(fixtures[p["club_id"]], p["position"])}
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

    # What the tools above are made of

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
