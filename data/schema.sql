PRAGMA foreign_keys = ON;

CREATE TABLE sources (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  url TEXT NOT NULL UNIQUE,
  coverage_start TEXT NOT NULL,
  coverage_end TEXT NOT NULL,
  retrieved_at TEXT NOT NULL
);

CREATE TABLE clubs (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  website TEXT
);

CREATE TABLE players (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  position TEXT NOT NULL,
  country TEXT,
  date_of_birth TEXT,
  height_cm INTEGER
);

CREATE TABLE team_seasons (
  id TEXT PRIMARY KEY,
  competition TEXT NOT NULL,
  season TEXT NOT NULL,
  season_start_year INTEGER NOT NULL,
  club_id TEXT NOT NULL REFERENCES clubs(id),
  club_name TEXT NOT NULL,
  source_id INTEGER NOT NULL REFERENCES sources(id),
  matches_played INTEGER NOT NULL,
  formation TEXT NOT NULL,
  formation_source TEXT NOT NULL,
  xi_complete INTEGER NOT NULL CHECK (xi_complete IN (0, 1)),
  UNIQUE (season, club_id)
);

CREATE TABLE player_team_seasons (
  team_season_id TEXT NOT NULL REFERENCES team_seasons(id) ON DELETE CASCADE,
  player_id TEXT NOT NULL REFERENCES players(id),
  appearances INTEGER NOT NULL,
  starts INTEGER NOT NULL,
  start_rank INTEGER NOT NULL,
  formation_role TEXT,
  role_source TEXT,
  selected_in_xi INTEGER NOT NULL CHECK (selected_in_xi IN (0, 1)),
  PRIMARY KEY (team_season_id, player_id)
);

CREATE INDEX idx_team_seasons_season ON team_seasons(season_start_year);
CREATE INDEX idx_team_seasons_competition ON team_seasons(competition);
CREATE INDEX idx_team_seasons_club ON team_seasons(club_id);
CREATE INDEX idx_player_team_seasons_xi
  ON player_team_seasons(team_season_id, selected_in_xi, start_rank);
CREATE INDEX idx_players_name ON players(name);
