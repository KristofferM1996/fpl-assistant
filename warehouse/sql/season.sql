-- One row for each player and day: what he cost and how many owned him.
create or replace table season.days as
select
  data:season::int                                      as season,
  data:player.id::int                                   as player,
  data:read_at::timestamp_tz::date                      as day,
  data:player.web_name::string                          as name,
  data:club::string                                     as club,
  decode(data:player.element_type::int, 1, 'GKP', 2, 'DEF', 3, 'MID', 4, 'FWD') as position,
  (data:player.now_cost::int / 10)::number(4, 1)                        as price,
  (data:player.cost_change_start::int / 10)::number(4, 1)               as price_change,
  data:player.selected_by_percent::float                as owned_percent,
  data:player.transfers_in_event::int                   as bought_this_gameweek,
  data:player.transfers_out_event::int                  as sold_this_gameweek,
  data:player.total_points::int                         as points
from raw.players
qualify row_number() over (partition by season, player, day order by data:read_at::timestamp_tz desc) = 1;

-- The newest name, club and price of each player.
create or replace table season.players as
select * exclude day
from season.days
qualify row_number() over (partition by season, player order by day desc) = 1;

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

-- One row for each player and gameweek. A club can play twice, and then FPL repeats the transfers for both matches.
create or replace table season.gameweeks as
select
  season, player, gameweek,
  max(price)        as price,
  max(owners)       as owners,
  max(bought)       as bought,
  max(sold)         as sold,
  max(bought - sold) as net_bought,
  sum(minutes)      as minutes,
  sum(points)       as points,
  count(*)          as matches
from season.matches
group by all;
