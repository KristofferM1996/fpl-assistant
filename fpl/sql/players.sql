-- Season totals and the last five gameweeks for every player.
WITH recent AS (
    SELECT
        player,
        SUM(minutes) AS minutes,
        SUM(points) AS points,
        ROUND(SUM(xg), 2) AS xg,
        ROUND(SUM(xa), 2) AS xa
    FROM appearances
    WHERE gameweek > (SELECT MAX(gameweek) FROM appearances) - 5
    GROUP BY player
),
season AS (
    SELECT
        player,
        SUM(minutes) AS minutes,
        SUM(goals) AS goals,
        SUM(assists) AS assists,
        ROUND(SUM(xg), 2) AS xg,
        ROUND(SUM(xa), 2) AS xa
    FROM appearances
    GROUP BY player
)
SELECT
    p.id, p.name, p.full_name, p.known_name, p.club AS club_id, c.code AS club, p.position, p.price,
    p.points, p.form, p.selected_by, p.status, p.chance_next, p.news,
    COALESCE(s.minutes, 0) AS minutes,
    COALESCE(s.goals, 0) AS goals,
    COALESCE(s.assists, 0) AS assists,
    COALESCE(s.xg, 0) AS xg,
    COALESCE(s.xa, 0) AS xa,
    COALESCE(r.minutes, 0) AS last5_minutes,
    COALESCE(r.points, 0) AS last5_points,
    COALESCE(r.xg, 0) AS last5_xg,
    COALESCE(r.xa, 0) AS last5_xa
FROM players AS p
JOIN clubs AS c ON c.id = p.club
LEFT JOIN season AS s ON s.player = p.id
LEFT JOIN recent AS r ON r.player = p.id
