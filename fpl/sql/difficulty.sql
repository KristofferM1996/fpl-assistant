-- How hard is it to meet each club, at home and away? 1 is easiest and 5 is hardest.
--   attack:  hard for your midfielders and forwards when the club gives away few chances
--   defence: hard for your goalkeeper and defenders when the club creates many chances
WITH chances AS (  -- xG per club in each match, added up from the players
    SELECT a.fixture, p.club, SUM(a.xg) AS xg
    FROM appearances AS a
    JOIN players AS p ON p.id = a.player
    JOIN fixtures AS f ON f.id = a.fixture
    WHERE f.finished
    GROUP BY a.fixture, p.club
),
matches AS (  -- drops players who have changed club since, because their club now was not in the match
    SELECT f.home AS club, 'home' AS venue, h.xg AS created, a.xg AS conceded
    FROM fixtures AS f
    JOIN chances AS h ON h.fixture = f.id AND h.club = f.home
    JOIN chances AS a ON a.fixture = f.id AND a.club = f.away
    UNION ALL
    SELECT f.away, 'away', a.xg, h.xg
    FROM fixtures AS f
    JOIN chances AS h ON h.fixture = f.id AND h.club = f.home
    JOIN chances AS a ON a.fixture = f.id AND a.club = f.away
),
averages AS (
    SELECT club, venue, COUNT(*) AS played, AVG(created) AS created, AVG(conceded) AS conceded
    FROM matches
    GROUP BY club, venue
    HAVING COUNT(*) >= 3  -- fewer matches say too little
)
SELECT
    club,
    venue,
    played,
    ROUND(created, 2) AS created,
    ROUND(conceded, 2) AS conceded,
    NTILE(5) OVER (PARTITION BY venue ORDER BY conceded DESC) AS attack,
    NTILE(5) OVER (PARTITION BY venue ORDER BY created) AS defence
FROM averages
