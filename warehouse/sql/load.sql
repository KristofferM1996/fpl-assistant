-- Snowflake remembers which files it has loaded, but only for 64 days. So each file is removed once it is in the table,
-- and running this again does not add anything twice.
copy into raw.players from (
  select metadata$filename, current_timestamp(), $1 from @raw.files/players/
) on_error = abort_statement purge = true;

copy into raw.matches from (
  select metadata$filename, current_timestamp(), $1 from @raw.files/matches/
) on_error = abort_statement purge = true;
