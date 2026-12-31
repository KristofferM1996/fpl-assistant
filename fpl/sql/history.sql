-- One row for each player in each match his club has played, with what the forecast needs.
-- Left out: double gameweeks, and matches a player had for a former club.
SELECT
    a.gameweek, a.player, p.position, p.club,
    CASE WHEN p.club = f.home THEN f.away ELSE f.home END AS opponent,
    p.club = f.home AS home,
    a.minutes, a.points, a.goals, a.assists, a.clean_sheets, a.conceded, a.xg, a.xa
FROM appearances AS a
JOIN players AS p ON p.id = a.player
JOIN fixtures AS f ON f.id = a.fixture AND p.club IN (f.home, f.away)
WHERE f.finished
ORDER BY a.gameweek
