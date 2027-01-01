-- One row for each player in each finished match of the club he was at then, with what the forecast needs.
SELECT
    a.gameweek, a.player, p.position, a.club,
    CASE WHEN a.club = f.home THEN f.away ELSE f.home END AS opponent,
    a.club = f.home AS home,
    a.minutes, a.points, a.goals, a.assists, a.clean_sheets, a.conceded, a.xg, a.xa,
    -- 0 while the gameweek is being played. The forecast uses those matches too, but it is not tested on them yet.
    NOT EXISTS (SELECT 1 FROM fixtures AS o WHERE o.gameweek = a.gameweek AND NOT o.finished) AS whole_week
FROM appearances AS a
JOIN players AS p ON p.id = a.player
JOIN fixtures AS f ON f.id = a.fixture
WHERE f.finished
ORDER BY a.gameweek, f.kickoff, f.id
