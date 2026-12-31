-- Snowflake remembers which files it has loaded, so running this again does not add anything twice.
copy into raw.players from (
  select metadata$filename, current_timestamp(), $1 from @raw.files/players/
) on_error = abort_statement;

copy into raw.matches from (
  select metadata$filename, current_timestamp(), $1 from @raw.files/matches/
) on_error = abort_statement;
