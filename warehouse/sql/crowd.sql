-- The 20 most bought and the 20 most sold players in each gameweek, before and after.
select
  iff(bought_rank <= 20, 'bought', 'sold') as players,
  gameweek,
  count(*)                      as times,
  avg(points_before)::float     as points_before,
  avg(points_after)::float      as points_after
from season.transfers
where season = (select max(season) from season.transfers) and (bought_rank <= 20 or sold_rank <= 20)
group by all
order by players, gameweek;
