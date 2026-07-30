# Football Players Game

Historical Premier League, La Liga, Bundesliga, and Ligue 1 team-season data
for a football version of Missing Rotation.

## First UI

The current prototype is a responsive React/Vite game called **Missing XI**.
It includes a featured Daily puzzle, random Practice puzzles, player
autocomplete, three-strike scoring, reveal controls, and formation rows driven
by the database.

```bash
bun install
bun run dev
```

The local app runs at `http://localhost:3001`.

## Database status

- Premier League seasons covered: 1992/93 through 2020/21
- La Liga seasons covered: 2008/09 through 2015/16
- Bundesliga seasons covered: 2008/09 through 2015/16
- Ligue 1 seasons covered: 2008/09 through 2015/16
- One record per club-season
- Each representative XI follows the club-season's most common recorded broad
  formation and uses the most frequent starters in each line
- Every selected player retains their total starts, appearances, position, and
  rank so the selection is auditable
- Seasons after each listed coverage window are not yet included

The build produces:

- `data/football.sqlite` — combined normalized four-league database
- `data/team_seasons.json` — combined app export
- `data/premier_league.sqlite` and `data/premier_league_team_seasons.json`
- `data/la_liga.sqlite` and `data/la_liga_team_seasons.json`
- `data/bundesliga.sqlite` and `data/bundesliga_team_seasons.json`
- `data/ligue_1.sqlite` and `data/ligue_1_team_seasons.json`

## Build all databases

Python 3, Bash, and an internet connection are the only requirements.

```bash
./scripts/generate_databases.sh
```

You can also regenerate selected leagues:

```bash
./scripts/generate_databases.sh la-liga bundesliga
./scripts/generate_databases.sh premier-league
```

To reuse an existing European Soccer Database download:

```bash
EUROPEAN_SOCCER_ARCHIVE=/path/to/source.zip \
  ./scripts/generate_databases.sh la-liga ligue-1
```

The scripts download the public match-lineup datasets, validate that every
club-season has 11 selected players, run SQLite integrity checks, and replace
generated files atomically.

## Definition of “starting XI”

Football clubs rarely use one unchanged XI for a whole season. For the game,
the most common defender-midfielder-forward count across complete starting
lineups defines the representative formation. The players with the most starts
within those lines fill the XI. This mirrors the NBA game's season-long totals
without choosing one arbitrary match.

La Liga, Bundesliga, and Ligue 1 role labels such as `LB`, `CB`, `CDM`, `CAM`,
and `RW` are derived from the source's match formation coordinates. That source
does not include complete substitute appearance lists, so its `appearances`
field equals recorded starts.

## Source

[Narek Zamanyan, “Soccer Dataset — Barclays Premier League”](https://www.kaggle.com/datasets/narekzamanyan/barclays-premier-league)
contains Premier League matches, players, and match starting squads from
1992/93 through 2020/21.

[Hugo Mathien, “European Soccer Database”](https://www.kaggle.com/datasets/hugomathien/soccer)
contains match starting lineups and formation coordinates for La Liga,
Bundesliga, and Ligue 1 from 2008/09 through 2015/16.

The generated records include source identifiers and provenance metadata.
Before public or commercial redistribution, review each source's current
license and attribution requirements on its Kaggle page. The European Soccer
Database description explicitly asks that the data not be used commercially.
