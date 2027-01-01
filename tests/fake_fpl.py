"""A made-up FPL with six clubs, so the tests need no internet and always give the same answer."""

import httpx2

CLUBS = ["Ashford", "Barton", "Colby", "Denham", "Elmwick", "Fenway"]
# Expected goals per match. Ashford attacks best, and Fenway gives away most.
CREATES = [2.4, 2.0, 1.6, 1.2, 0.8, 0.4]
GIVES_AWAY = [0.5, 1.1, 0.7, 1.3, 0.9, 1.5]
SHAPE = [1, 1, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3, 4, 4, 4]
LETTERS = "abcdefghijklmno"
TEAM = 7654321


def player_id(club: int, place: int) -> int:
    """club is 1 to 6 and place is 0 to 14."""
    return (club - 1) * 15 + place + 1


class FakeFpl(httpx2.MockTransport):
    def __init__(self) -> None:
        super().__init__(self.answer)
        self.asked: list[str] = []
        self.year = 2026
        self.broken: set[str] = set()
        self.current = 10
        self.started = 1  # the first gameweek of the team
        self.chips: list[dict] = []
        self.transfers: list[dict] = []
        self.changes: dict[int, dict] = {}  # player id -> fields that differ from the usual
        # Every club plays every other club once at home and once away, in ten gameweeks. Then it starts again.
        rounds = []
        order = list(range(1, 7))
        for _ in range(5):
            rounds.append([(order[i], order[5 - i]) for i in range(3)])
            order = [order[0], order[-1], *order[1:-1]]
        rounds += [[(b, a) for a, b in r] for r in rounds]
        self.fixtures = [
            {
                "id": week * 10 + i,
                "event": week,
                "kickoff_time": f"2026-09-{week:02}T14:00:00Z",
                "team_h": home,
                "team_a": away,
                "finished": week <= self.current,
            }
            for week in range(1, 16)
            for i, (home, away) in enumerate(rounds[(week - 1) % 10])
        ]
        # Two players from each of the first five clubs and five from the last ones, in the right positions.
        clubs = [1, 2, 1, 2, 3, 4, 5, 1, 2, 3, 4, 5, 3, 4, 5]
        self.squad = [player_id(club, place) for place, club in enumerate(clubs)]

    def play_until(self, week: int) -> None:
        self.current = week
        for fixture in self.fixtures:
            fixture["finished"] = fixture["event"] <= week

    def players(self) -> list[dict]:
        return [
            {
                "id": player_id(club, place),
                "code": 1000 + player_id(club, place),
                "web_name": f"{CLUBS[club - 1]}{LETTERS[place]}",
                "first_name": "Test",
                "second_name": f"{CLUBS[club - 1]}{LETTERS[place]}",
                "known_name": "",
                "team": club,
                "element_type": position,
                "now_cost": 50,
                "cost_change_start": 0,
                "total_points": 20,
                "form": "2.0",
                "selected_by_percent": "5.0",
                "status": "a",
                "chance_of_playing_next_round": None,
                "news": "",
            }
            | self.changes.get(player_id(club, place), {})
            for club in range(1, 7)
            for place, position in enumerate(SHAPE)
        ]

    def games(self, p: dict, week: int) -> tuple[int, list[dict]]:
        club = self.changes.get(p["id"], {}).get("played_for", p["team"])
        return club, [f for f in self.fixtures if f["event"] == week and club in (f["team_h"], f["team_a"])]

    def live(self, week: int) -> list[dict]:
        result = []
        for p in self.players():
            club, games = self.games(p, week)
            played = [f for f in games if f["finished"] or week < self.current]
            xg = 0.0
            for f in played:
                other = f["team_a"] if f["team_h"] == club else f["team_h"]
                xg += (CREATES[club - 1] + GIVES_AWAY[other - 1]) / 15
            xg += self.changes.get(p["id"], {}).get("extra_xg", 0)
            stats = {
                "minutes": 90 * len(played),
                "starts": len(played),
                "total_points": 2,
                "goals_scored": 0,
                "assists": 0,
                "expected_goals": f"{xg:.4f}",
                "expected_assists": "0.10",
                "clean_sheets": 0,
                "goals_conceded": 1,
            }
            result.append({"id": p["id"], "stats": stats, "explain": [{"fixture": f["id"]} for f in games]})
        return result

    def player_history(self, player: int) -> list[dict]:
        p = next(p for p in self.players() if p["id"] == player)
        return [
            {
                "element": player,
                "round": week,
                "fixture": f["id"],
                "was_home": f["team_h"] == club,
                "value": 50,
                "transfers_in": 10,
                "transfers_out": player,
                "minutes": 90,
                "starts": 1,
                "total_points": 2 + player % 3,
                "goals_scored": 0,
                "assists": 0,
                "expected_goals": "0.10",
                "expected_assists": "0.10",
                "clean_sheets": 0,
                "goals_conceded": 1,
            }
            for week in range(1, self.current + 1)
            for club, games in [self.games(p, week)]
            for f in games
        ]

    def history(self) -> dict:
        weeks = [{"event": w, "event_transfers": 0} for w in range(self.started, self.current + 1)]
        return {"current": weeks, "chips": self.chips}

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path.removeprefix("/api/").strip("/")
        self.asked.append(path)
        if path in self.broken:
            return httpx2.Response(503)
        match path.split("/"):
            case ["bootstrap-static"]:
                events = [
                    {
                        "id": w,
                        "deadline_time": f"{self.year}-09-{w:02}T12:30:00Z",
                        "is_current": w == self.current,
                        "is_next": w == self.current + 1,
                        "finished": w <= self.current,
                        "data_checked": w < self.current,
                    }
                    for w in range(1, 16)
                ]
                teams = [{"id": i, "name": n, "short_name": n[:3].upper()} for i, n in enumerate(CLUBS, 1)]
                return httpx2.Response(200, json={"events": events, "teams": teams, "elements": self.players()})
            case ["fixtures"]:
                return httpx2.Response(200, json=self.fixtures)
            case ["event", week, "live"]:
                return httpx2.Response(200, json={"elements": self.live(int(week))})
            case ["element-summary", player]:
                return httpx2.Response(200, json={"history": self.player_history(int(player))})
            case ["entry", _, "history"]:
                return httpx2.Response(200, json=self.history())
            case ["entry", _, "transfers"]:
                return httpx2.Response(200, json=self.transfers)
            case ["entry", _, "event", _, "picks"]:
                picks = [
                    {"element": p, "position": i, "is_captain": i == 11, "is_vice_captain": i == 10}
                    for i, p in enumerate(self.squad, 1)
                ]
                return httpx2.Response(200, json={"picks": picks, "entry_history": {"bank": 7}})
        return httpx2.Response(404)
