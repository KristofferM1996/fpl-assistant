-- raw keeps exactly what FPL sent, as JSON. season is made from it, and can always be made again.
create schema if not exists raw;
create schema if not exists season;

create stage if not exists raw.files file_format = (type = json);

create table if not exists raw.players (file string, loaded_at timestamp_tz, data variant);
create table if not exists raw.matches (file string, loaded_at timestamp_tz, data variant);
