# Football Players Game

Historical Premier League team-season data for a football version of Missing
Rotation.

## Database status

- Premier League seasons covered: 1992/93 through 2020/21
- One record per club-season
- The representative starting XI is the 11 players with the most recorded
  league starts for that club in that season
- Every selected player retains their total starts, appearances, position, and
  rank so the selection is auditable
- Seasons from 2021/22 onward are the next import tranche

The build produces:

- `data/premier_league.sqlite` — normalized SQLite database
- `data/team_seasons.json` — app-friendly export

## Build

Python 3 is the only requirement.

```bash
python3 scripts/build_premier_league_database.py
```

The script downloads the public match-lineup dataset described on Kaggle,
validates that every club-season has 11 selected players, and replaces the two
generated database files atomically.

## Definition of “starting XI”

Football clubs rarely use one unchanged XI for a whole season. For the game,
the season XI means the eleven players who accumulated the most Premier League
starts for that club-season. This mirrors the NBA game’s use of season-long
starting totals and avoids choosing one arbitrary match.

## Source

Narek Zamanyan, “Soccer Dataset — Barclays Premier League,” distributed on
Kaggle. The source contains Premier League matches, players, and match starting
squads from 1992/93 through 2020/21.

The generated records include source identifiers and provenance metadata.
Before public redistribution, confirm the source dataset’s current license and
attribution requirements on its Kaggle page.
