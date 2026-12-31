-- Does it pay to buy the players everyone else is buying?
-- For each gameweek: the 20 most bought and the 20 most sold, with their points in the 3 gameweeks before
-- (what the managers had seen) and the 3 after the transfer (what they got). Players in the same form
-- that few bought or sold are the comparison, because a very good run rarely lasts for anyone.
with around as (
  select
    *,
    avg(points) over (partition by season, player order by gameweek rows between 3 preceding and 1 preceding) as before,
    avg(points) over (partition by season, player order by gameweek rows between current row and 2 following) as after,
    count(*) over (partition by season, player order by gameweek rows between 3 preceding and 2 following)   as weeks,
    row_number() over (partition by season, gameweek order by net_bought desc) as bought_rank,
    row_number() over (partition by season, gameweek order by net_bought)      as sold_rank
  from season.gameweeks
),
grouped as (
  select *, case
    when bought_rank <= 20 then 'Most bought'
    when sold_rank <= 20 then 'Most sold'
    when before between 5 and 8 then 'Same form, few bought'
  end as players
  from around
  where weeks = 6
)
select
  players,
  count(*)                    as times,
  round(avg(before), 2)       as points_before,
  round(avg(after), 2)        as points_after,
  round(100 * count_if(after > before) / count(*)) as percent_that_improved
from grouped
where players is not null
group by all
order by players;
