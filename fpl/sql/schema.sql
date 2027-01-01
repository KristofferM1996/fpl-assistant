-- Prices are stored the way FPL sends them: 85 means 8.5 million.
CREATE TABLE IF NOT EXISTS clubs (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL,
    code  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS players (
    id              INTEGER PRIMARY KEY,  -- a new one every season
    code            INTEGER NOT NULL,  -- the same in every season
    name            TEXT NOT NULL,     -- the short name shown in the game
    full_name       TEXT NOT NULL,
    known_name      TEXT NOT NULL,
    club            INTEGER NOT NULL REFERENCES clubs (id),
    position        TEXT NOT NULL CHECK (position IN ('GKP', 'DEF', 'MID', 'FWD')),
    price           INTEGER NOT NULL,
    start_price     INTEGER NOT NULL,
    points          INTEGER NOT NULL,
    form            REAL NOT NULL,
    selected_by     REAL NOT NULL,
    status          TEXT NOT NULL,     -- a: available, d: doubtful, i: injured, s: suspended, u: has left
    chance_next     INTEGER,           -- NULL when FPL has not said anything
    news            TEXT NOT NULL,
    penalties       INTEGER            -- 1 takes them, 2 is next in line, and NULL when FPL has not said
);

CREATE TABLE IF NOT EXISTS gameweeks (
    number      INTEGER PRIMARY KEY,
    deadline    TEXT NOT NULL,
    is_current  INTEGER NOT NULL,
    is_next     INTEGER NOT NULL,
    final       INTEGER NOT NULL       -- all matches played and the points checked by FPL
);

CREATE TABLE IF NOT EXISTS fixtures (
    id        INTEGER PRIMARY KEY,
    gameweek  INTEGER,                 -- NULL when a match is postponed without a new date
    kickoff   TEXT,
    home      INTEGER NOT NULL REFERENCES clubs (id),
    away      INTEGER NOT NULL REFERENCES clubs (id),
    finished  INTEGER NOT NULL
);

-- One row for each player in each match of the club he was at then, also when he did not play.
CREATE TABLE IF NOT EXISTS appearances (
    player    INTEGER NOT NULL REFERENCES players (id),
    gameweek  INTEGER NOT NULL,
    fixture   INTEGER NOT NULL REFERENCES fixtures (id),
    club      INTEGER NOT NULL REFERENCES clubs (id),
    starts    INTEGER NOT NULL,
    minutes   INTEGER NOT NULL,
    points    INTEGER NOT NULL,
    goals     INTEGER NOT NULL,
    assists   INTEGER NOT NULL,
    xg        REAL NOT NULL,
    xa        REAL NOT NULL,
    clean_sheets  INTEGER NOT NULL,
    conceded      INTEGER NOT NULL,
    PRIMARY KEY (player, fixture)
);

-- The squad of the person who uses the program.
CREATE TABLE IF NOT EXISTS squad (
    player        INTEGER PRIMARY KEY REFERENCES players (id),
    slot          INTEGER NOT NULL,    -- 1 to 11 start, 12 to 15 are on the bench
    is_captain    INTEGER NOT NULL,
    is_vice       INTEGER NOT NULL,
    bought_for    INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS facts (
    name   TEXT PRIMARY KEY,
    value  TEXT
);
