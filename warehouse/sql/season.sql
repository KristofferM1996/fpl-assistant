-- One row for each player, from the newest file.
create or replace table season.players as
select
  data:season::int            as season,
  data:player.id::int         as player,
  data:player.web_name::string as name,
  data:club::string           as club,
  data:club_code::string      as club_code,
  decode(data:player.element_type::int, 1, 'GKP', 2, 'DEF', 3, 'MID', 4, 'FWD') as position
from raw.players
qualify row_number() over (partition by season, player order by data:read_at::timestamp_tz desc) = 1;

-- One row for each player and match. FPL can correct old points, so the newest answer counts.
create or replace table season.matches as
select
  data:season::int                    as season,
  data:match.element::int             as player,
  data:match.round::int               as gameweek,
  data:match.fixture::int             as fixture,
  (data:match.value::int / 10)::number(4, 1)          as price,
  data:match.selected::int            as owners,
  data:match.transfers_in::int        as bought,
  data:match.transfers_out::int       as sold,
  data:match.minutes::int             as minutes,
  data:match.total_points::int        as points,
  data:match.expected_goals::float    as xg,
  data:match.expected_assists::float  as xa
from raw.matches
qualify row_number() over (partition by season, player, fixture order by data:read_at::timestamp_tz desc) = 1;

-- One row for each player and gameweek from his first one, also when his club had no match and he got 0 points.
-- A club can play twice, and then FPL repeats the transfers for both matches.
create or replace table season.gameweeks as
with weeks as (
  select distinct season, gameweek from season.matches
),
arrived as (
  select season, player, min(gameweek) as first_gameweek from season.matches group by all
)
select
  arrived.season, arrived.player, weeks.gameweek,
  max(m.price)                     as price,
  max(m.owners)                    as owners,
  coalesce(max(m.bought), 0)       as bought,
  coalesce(max(m.sold), 0)         as sold,
  coalesce(max(m.bought - m.sold), 0) as net_bought,
  coalesce(sum(m.minutes), 0)      as minutes,
  coalesce(sum(m.points), 0)       as points,
  count(m.fixture)                 as matches
from arrived
join weeks on weeks.season = arrived.season and weeks.gameweek >= arrived.first_gameweek
left join season.matches as m
  on m.season = arrived.season and m.player = arrived.player and m.gameweek = weeks.gameweek
group by all;

-- Every gameweek with 3 gameweeks before it and 3 from it on. The points before are what the managers had seen
-- when they made their transfers, and the points after are what they got. The ranking comes last, so that it is always
-- among players who can be compared. Someone new has no points from before.
create or replace table season.transfers as
with compared as (
select
  *,
  avg(points) over (partition by season, player order by gameweek rows between 3 preceding and 1 preceding)          as points_before,
  avg(points) over (partition by season, player order by gameweek rows between current row and 2 following)          as points_after,
  sum(minutes) over (partition by season, player order by gameweek rows between 3 preceding and 1 preceding)         as minutes_before,
  sum(minutes) over (partition by season, player order by gameweek rows between current row and 2 following)         as minutes_after
from season.gameweeks
qualify count(*) over (partition by season, player order by gameweek rows between 3 preceding and 2 following) = 6
)
select
  *,
  row_number() over (partition by season, gameweek order by net_bought desc, player) as bought_rank,
  row_number() over (partition by season, gameweek order by net_bought, player)      as sold_rank
from compared
where matches > 0;
