-- Each popular buy against players who looked the same at the time, but whom few bought or sold:
-- same gameweek and position, at most 1 point apart in form and 1.5 million in price, and playing regularly.
select
  crowd.gameweek,
  crowd.player,
  any_value(crowd.points_after)::float as crowd_after,
  avg(twin.points_after)::float        as twins_after,
  any_value(crowd.minutes_after)::float as crowd_minutes,
  avg(twin.minutes_after)::float       as twins_minutes
from season.transfers as crowd
join season.players as crowd_player using (season, player)
join season.transfers as twin
  on twin.season = crowd.season and twin.gameweek = crowd.gameweek
  and abs(twin.points_before - crowd.points_before) <= 1
  and abs(twin.price - crowd.price) <= 1.5
join season.players as twin_player
  on twin_player.season = twin.season and twin_player.player = twin.player
  and twin_player.position = crowd_player.position
where crowd.season = (select max(season) from season.transfers)
  and crowd.bought_rank <= 20 and crowd.minutes_before >= 180
  and twin.bought_rank > 20 and twin.sold_rank > 20 and twin.minutes_before >= 180
group by all
order by all;
