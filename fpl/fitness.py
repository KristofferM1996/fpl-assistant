"""How likely a player is to be available for each of the next matches.

FPL only gives a number for the next gameweek. Used for every gameweek, it would make a player who is suspended for
one match look worthless for a month. So the date in the news is used for the matches after that."""

import re
from datetime import date

MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
RECOVERY = 0.5  # a doubtful player without a date gets back half of what he lacks each gameweek. A guess, not measured


def return_date(news: str, near: date) -> date | None:
    """The day in "Expected back 31 Jan" or "Suspended until 6 Jan". FPL leaves out the year, so the closest counts."""
    found = re.search(r"(?:back|until) (\d{1,2}) ([A-Za-z]{3})", news)
    if not found or found[2].lower() not in MONTHS:
        return None
    days = []
    for year in (near.year - 1, near.year, near.year + 1):
        try:
            days.append(date(year, MONTHS.index(found[2].lower()) + 1, int(found[1])))
        except ValueError:  # 29 February in most years
            continue
    return min(days, key=lambda day: abs(day - near), default=None)


def availability(player: dict, weeks_ahead: int, match_day: date, next_deadline: date) -> float:
    """From 0 to 1. weeks_ahead is 0 for the next gameweek, where FPL's own number is used."""
    status, chance = player["status"], player["chance_next"]
    now = (1.0 if status == "a" else 0.0) if chance is None else chance / 100
    if weeks_ahead == 0 or status == "u":  # u has left the club
        return now
    if back := return_date(player["news"], next_deadline):
        return 1.0 if match_day >= back else now
    if status in ("s", "n"):  # suspended, or not allowed to meet the club that owns him
        return 1.0
    if now == 0:  # injured, and nobody knows for how long
        return 0.0
    return 1 - (1 - now) * RECOVERY**weeks_ahead
