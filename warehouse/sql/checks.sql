-- Each query counts rows that should not exist. The load fails if one of them finds any.
select 'a player has two rows' as problem, count(*) as found
from (select 1 from season.players group by season, player having count(*) > 1)
union all
select 'a player has two rows for the same match', count(*)
from (select 1 from season.matches group by season, player, fixture having count(*) > 1)
union all
select 'a match belongs to an unknown player', count(*)
from season.matches m left join season.players p using (season, player) where p.player is null
union all
select 'a price is outside 3.0 to 20.0', count(*) from season.matches where price not between 3 and 20 or price is null
union all
select 'a number could not be read', count(*)
from season.matches where points is null or minutes is null or owners is null or bought is null or sold is null
union all
select 'a gameweek is missing between the first and the last', max(gameweek) - min(gameweek) + 1 - count(distinct gameweek)
from season.gameweeks where season = (select max(season) from season.gameweeks);
