-- Who has risen most in price, and were they worth it? Only what happened after the start of the season counts.
select name, club, position, price - price_change as start_price, price, price_change, points,
       round(points / price, 1) as points_per_million
from season.players
qualify season = max(season) over ()
order by price_change desc, points desc
limit 10;
