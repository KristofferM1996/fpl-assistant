"""Works out how many points a player can be expected to get in a match.

The idea: goals are partly luck, while chances say more about the next match. So the forecast uses
expected goals (xG) and expected assists (xA), and adjusts them for the opponent and for home or away.
"""

from collections import defaultdict
from math import exp

GOAL = {"GKP": 10, "DEF": 6, "MID": 5, "FWD": 4}
CLEAN_SHEET = {"GKP": 4, "DEF": 4, "MID": 1, "FWD": 0}
ASSIST = 3

# Chosen on gameweeks 6 to 11. Later gameweeks are kept for testing, see backtest.py.
PLAYER_WEIGHT = 8  # a player starts with 8 average matches for his position, so one good match does not decide
CLUB_WEIGHT = 3  # the same for clubs
HOME = 1.1  # home clubs usually create about this much more than an average club
HOME_WEIGHT = 20  # matches. Without it, one early match could decide how much it means to play at home
RECENT = 5  # matches used to judge playing time


class Forecast:
    def __init__(self, history: list[dict]) -> None:
        """history is the rows from history.sql. To test the forecast, give it only the gameweeks before."""
        self.players: dict[int, list[dict]] = defaultdict(list)
        for row in history:
            self.players[row["player"]].append(row)
        self._rate_clubs(history)
        self._rate_positions(history)

    def _rate_clubs(self, history: list[dict]) -> None:
        """How much each club creates and gives away compared with an average club (1.0)."""
        chances: dict[tuple, float] = defaultdict(float)
        for row in history:
            chances[row["gameweek"], row["club"], row["opponent"], row["home"]] += row["xg"]
        self.average = _mean(chances.values()) or 1.0
        at_home = [xg / self.average for key, xg in chances.items() if key[3]]
        self.home_factor = (sum(at_home) + HOME * HOME_WEIGHT) / (len(at_home) + HOME_WEIGHT)
        created, conceded = defaultdict(list), defaultdict(list)
        for (_, club, opponent, home), xg in chances.items():
            xg /= self.average * self._venue(home)
            created[club].append(xg)
            conceded[opponent].append(xg)
        self.attack = {c: (sum(v) + CLUB_WEIGHT) / (len(v) + CLUB_WEIGHT) for c, v in created.items()}
        self.leaks = {c: (sum(v) + CLUB_WEIGHT) / (len(v) + CLUB_WEIGHT) for c, v in conceded.items()}

    def _rate_positions(self, history: list[dict]) -> None:
        """What an average player in each position does per 90 minutes."""
        self.positions = {}
        for position in GOAL:
            rows = [r for r in history if r["position"] == position]
            matches = sum(r["minutes"] for r in rows) / 90 or 1
            self.positions[position] = [sum(v) / matches for v in _columns(rows)]

    def _venue(self, home: bool) -> float:
        return self.home_factor if home else 2 - self.home_factor

    def points(self, player: int, opponent: int, home: bool, club: int | None = None) -> float | None:
        """Expected points in one match if the player is fit, or None when he has not played lately.

        club is the one he plays for now, which is not always the one in his last match."""
        rows = self.players.get(player, [])
        recent = rows[-RECENT:]
        if not any(r["minutes"] for r in recent):
            return None
        position, club = rows[-1]["position"], club or rows[-1]["club"]
        plays = _mean(r["minutes"] > 0 for r in recent)
        plays_60 = _mean(r["minutes"] >= 60 for r in recent)
        matches = _mean(r["minutes"] for r in recent) / 90

        played = sum(r["minutes"] for r in rows) / 90
        xg, xa, other = (
            (sum(own) + usual * PLAYER_WEIGHT) / (played + PLAYER_WEIGHT)
            for own, usual in zip(_columns(rows), self.positions[position], strict=True)
        )
        chances = self.leaks.get(opponent, 1) * self._venue(home)
        against = self.average * self.attack.get(opponent, 1) * self.leaks.get(club, 1) * self._venue(not home)
        lost = lost_for_goals(against) if position in ("GKP", "DEF") else 0
        return (
            plays
            + plays_60  # 1 point for playing and 1 more for an hour
            + matches * (chances * (GOAL[position] * xg + ASSIST * xa) + other)
            + plays_60 * CLEAN_SHEET[position] * exp(-against)
            - matches * lost  # also for those who play less than an hour
        )


def lost_for_goals(expected: float) -> float:
    """Average points lost when 1 point goes for every 2 goals, if goals follow a Poisson distribution."""
    return expected / 2 - (1 - exp(-2 * expected)) / 4


def _columns(rows: list[dict]) -> tuple[list, list, list]:
    return [r["xg"] for r in rows], [r["xa"] for r in rows], [_other_points(r) for r in rows]


def _other_points(row: dict) -> float:
    """Bonus, saves, defensive contributions and cards: what is left when the rest is taken away."""
    position = row["position"]
    known = (row["minutes"] > 0) + (row["minutes"] >= 60)
    known += GOAL[position] * row["goals"] + ASSIST * row["assists"] + CLEAN_SHEET[position] * row["clean_sheets"]
    if position in ("GKP", "DEF"):
        known -= row["conceded"] // 2
    return row["points"] - known


def _mean(values) -> float:
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def regular(matches: list[dict]) -> bool:
    """Has played an hour in at least 3 of the last 5 matches. The forecast is only tested on such players."""
    recent = matches[-RECENT:]
    return len(matches) >= 3 and sum(r["minutes"] >= 60 for r in recent) >= 0.6 * len(recent)
