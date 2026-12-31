-- The biggest rushes for one player, with his busiest gameweek only.
select name, club_code, gameweek, net_bought, points_before::float as points_before, points_after::float as points_after
from season.transfers join season.players using (season, player)
where season = (select max(season) from season.transfers)
qualify row_number() over (partition by player order by net_bought desc) = 1
order by net_bought desc
limit 6;
