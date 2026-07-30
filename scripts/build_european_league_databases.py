#!/usr/bin/env python3
"""Build La Liga, Bundesliga, and Ligue 1 club-season XI databases.

The European Soccer Database records each match's starting players and their
X/Y formation coordinates. For every club-season, this builder finds the most
common broad starting shape and fills it with the players who started most
often in the corresponding goalkeeper, defender, midfielder, and forward
lines. Detailed role labels are derived from the recorded coordinates.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import ssl
import tempfile
import urllib.request
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SCHEMA_PATH = DATA_DIR / "schema.sql"

SOURCE_NAME = "European Soccer Database"
SOURCE_PAGE = "https://www.kaggle.com/datasets/hugomathien/soccer"
SOURCE_DOWNLOAD = (
    "https://www.kaggle.com/api/v1/datasets/download/hugomathien/soccer"
)
SOURCE_START = "2008/09"
SOURCE_END = "2015/16"

BROAD_POSITION_ORDER = ("GK", "DEF", "MID", "FWD")
BROAD_POSITION_PRIORITY = {"GK": 0, "DEF": 1, "MID": 2, "FWD": 3}
ROLE_PRIORITY = {
    "GK": 0,
    "LB": 1,
    "LWB": 2,
    "CB": 3,
    "RB": 4,
    "RWB": 5,
    "LM": 6,
    "CDM": 7,
    "CM": 8,
    "CAM": 9,
    "RM": 10,
    "LW": 11,
    "ST": 12,
    "RW": 13,
}


@dataclass(frozen=True)
class LeagueConfig:
    argument: str
    competition: str
    source_league_name: str
    code: str
    file_stem: str

    @property
    def sqlite_path(self) -> Path:
        return DATA_DIR / f"{self.file_stem}.sqlite"

    @property
    def json_path(self) -> Path:
        return DATA_DIR / f"{self.file_stem}_team_seasons.json"


LEAGUES = {
    config.argument: config
    for config in (
        LeagueConfig(
            "la-liga",
            "La Liga",
            "Spain LIGA BBVA",
            "LL",
            "la_liga",
        ),
        LeagueConfig(
            "bundesliga",
            "Bundesliga",
            "Germany 1. Bundesliga",
            "BL",
            "bundesliga",
        ),
        LeagueConfig(
            "ligue-1",
            "Ligue 1",
            "France Ligue 1",
            "L1",
            "ligue_1",
        ),
    )
}


def clean(value: Any) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip()
    return normalized or None


def normalize_season(season: str) -> str:
    start, end = season.split("/", maxsplit=1)
    return f"{start}/{end[-2:]}"


def source_id(prefix: str, value: int | str) -> str:
    return f"ESD-{prefix}-{value}"


def shape_label(shape: tuple[int, int, int]) -> str:
    return "-".join(str(value) for value in shape)


def dominant(
    counts: Counter[str],
    priority: dict[str, int],
    fallback: str,
) -> str:
    if not counts:
        return fallback
    return max(
        counts,
        key=lambda value: (counts[value], -priority.get(value, 999), value),
    )


def broad_position(slot: int, y: int | None) -> str | None:
    if slot == 1 or y == 1:
        return "GK"
    if y is None:
        return None
    if y <= 5:
        return "DEF"
    if y <= 9:
        return "MID"
    return "FWD"


def roles_for_line(
    position: str,
    players: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], str]]:
    """Assign tactical roles using one match's recorded line coordinates."""

    ordered = sorted(
        players,
        key=lambda player: (
            player["x"] if player["x"] is not None else 5,
            player["slot"],
        ),
    )
    count = len(ordered)
    if position == "GK":
        roles = ["GK"] * count
    elif position == "DEF":
        if count <= 3:
            roles = ["CB"] * count
        elif count == 4:
            # The source X axis is mirrored relative to a standard lineup view.
            roles = ["RB", "CB", "CB", "LB"]
        else:
            roles = ["RWB", *(["CB"] * (count - 2)), "LWB"]
    elif position == "FWD":
        if count <= 2:
            roles = ["ST"] * count
        else:
            roles = ["RW", *(["ST"] * (count - 2)), "LW"]
    else:
        roles = []
        for player in ordered:
            x = player["x"] if player["x"] is not None else 5
            y = player["y"] if player["y"] is not None else 7
            if count >= 4 and x <= 3:
                roles.append("RM")
            elif count >= 4 and x >= 7:
                roles.append("LM")
            elif y <= 6:
                roles.append("CDM")
            elif y >= 8:
                roles.append("CAM")
            else:
                roles.append("CM")
    return list(zip(ordered, roles, strict=True))


def atomic_replace(temp_path: Path, destination: Path) -> None:
    os.replace(temp_path, destination)
    destination.chmod(0o644)


def download_source(destination: Path) -> str:
    request = urllib.request.Request(
        SOURCE_DOWNLOAD,
        headers={"User-Agent": "football-players-game-data-builder/2.0"},
    )
    context = ssl.create_default_context()
    if context.get_ca_certs() == [] and Path("/etc/ssl/cert.pem").is_file():
        context = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
    with urllib.request.urlopen(request, timeout=180, context=context) as response:
        with destination.open("wb") as archive_file:
            shutil.copyfileobj(response, archive_file)
    return datetime.now(UTC).isoformat()


def extract_database(archive_path: Path, destination_dir: Path) -> Path:
    with zipfile.ZipFile(archive_path) as archive:
        if "database.sqlite" not in archive.namelist():
            raise ValueError("European Soccer Database archive has no database.sqlite")
        archive.extract("database.sqlite", destination_dir)
    return destination_dir / "database.sqlite"


def load_source_players(connection: sqlite3.Connection) -> dict[int, dict[str, Any]]:
    return {
        row["player_api_id"]: {
            "id": source_id("P", row["player_api_id"]),
            "name": clean(row["player_name"]) or str(row["player_api_id"]),
            "dateOfBirth": clean(row["birthday"]),
            "heightCm": (
                int(round(row["height"])) if row["height"] is not None else None
            ),
        }
        for row in connection.execute(
            """
            SELECT player_api_id, player_name, birthday, height
            FROM Player
            WHERE player_api_id IS NOT NULL
            """
        )
    }


def collect_league(
    source: sqlite3.Connection,
    source_players: dict[int, dict[str, Any]],
    config: LeagueConfig,
) -> tuple[
    dict[int, dict[str, Any]],
    list[dict[str, Any]],
    set[int],
    dict[int, Counter[str]],
]:
    league_row = source.execute(
        "SELECT id FROM League WHERE name = ?",
        (config.source_league_name,),
    ).fetchone()
    if league_row is None:
        raise ValueError(f"Source league not found: {config.source_league_name}")
    league_id = league_row["id"]

    teams = {
        row["team_api_id"]: {
            "id": source_id("T", row["team_api_id"]),
            "name": clean(row["team_long_name"]) or str(row["team_api_id"]),
            "website": None,
        }
        for row in source.execute(
            """
            SELECT DISTINCT t.team_api_id, t.team_long_name
            FROM Team t
            JOIN (
              SELECT home_team_api_id AS team_api_id FROM Match WHERE league_id = ?
              UNION
              SELECT away_team_api_id AS team_api_id FROM Match WHERE league_id = ?
            ) league_teams ON league_teams.team_api_id = t.team_api_id
            """,
            (league_id, league_id),
        )
    }

    matches_by_team: dict[tuple[str, int], set[int]] = defaultdict(set)
    starts: Counter[tuple[str, int, int]] = Counter()
    broad_counts: dict[tuple[str, int, int], Counter[str]] = defaultdict(Counter)
    role_counts: dict[tuple[str, int, int], Counter[str]] = defaultdict(Counter)
    formation_counts: dict[tuple[str, int], Counter[tuple[int, int, int]]] = (
        defaultdict(Counter)
    )

    for match in source.execute(
        "SELECT * FROM Match WHERE league_id = ? ORDER BY date, id",
        (league_id,),
    ):
        season = normalize_season(match["season"])
        for side in ("home", "away"):
            team_id = match[f"{side}_team_api_id"]
            matches_by_team[(season, team_id)].add(match["id"])
            lineup: list[dict[str, Any]] = []
            for slot in range(1, 12):
                player_id = match[f"{side}_player_{slot}"]
                if player_id is None or player_id not in source_players:
                    continue
                x = match[f"{side}_player_X{slot}"]
                y = match[f"{side}_player_Y{slot}"]
                position = broad_position(slot, y)
                key = (season, team_id, player_id)
                starts[key] += 1
                if position is None:
                    continue
                broad_counts[key][position] += 1
                lineup.append(
                    {
                        "playerId": player_id,
                        "slot": slot,
                        "x": x,
                        "y": y,
                        "position": position,
                    }
                )

            lineup_shape = Counter(player["position"] for player in lineup)
            shape = (
                lineup_shape["DEF"],
                lineup_shape["MID"],
                lineup_shape["FWD"],
            )
            if (
                len(lineup) == 11
                and lineup_shape["GK"] == 1
                and sum(shape) == 10
            ):
                formation_counts[(season, team_id)][shape] += 1
            for position in BROAD_POSITION_ORDER:
                line = [
                    player
                    for player in lineup
                    if player["position"] == position
                ]
                for player, role in roles_for_line(position, line):
                    role_counts[(season, team_id, player["playerId"])][role] += 1

    rosters: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    league_player_ids: set[int] = set()
    career_positions: dict[int, Counter[str]] = defaultdict(Counter)
    for (season, team_id, player_id), start_count in starts.items():
        position = dominant(
            broad_counts[(season, team_id, player_id)],
            BROAD_POSITION_PRIORITY,
            "MID",
        )
        role = dominant(
            role_counts[(season, team_id, player_id)],
            ROLE_PRIORITY,
            position,
        )
        league_player_ids.add(player_id)
        career_positions[player_id].update(
            broad_counts[(season, team_id, player_id)]
        )
        rosters[(season, team_id)].append(
            {
                "playerId": source_players[player_id]["id"],
                "name": source_players[player_id]["name"],
                "position": position,
                "dominantRole": role,
                "appearances": start_count,
                "starts": start_count,
            }
        )

    team_seasons: list[dict[str, Any]] = []
    for (season, team_id), match_ids in sorted(
        matches_by_team.items(),
        key=lambda item: (item[0][0], teams[item[0][1]]["name"]),
    ):
        ranked = sorted(
            rosters[(season, team_id)],
            key=lambda player: (
                -player["starts"],
                player["name"].casefold(),
                player["playerId"],
            ),
        )
        for index, player in enumerate(ranked, start=1):
            player["startRank"] = index
            player["selectedInXi"] = False
            player["formationRole"] = None
            player["roleSource"] = None

        shapes = formation_counts[(season, team_id)]
        if not shapes:
            raise ValueError(
                f"{config.competition} {season} {teams[team_id]['name']} "
                "has no complete recorded lineup"
            )
        shape = max(
            shapes,
            key=lambda candidate: (
                shapes[candidate],
                -abs(candidate[0] - 4),
                -abs(candidate[1] - 4),
                candidate,
            ),
        )
        quotas = {
            "GK": 1,
            "DEF": shape[0],
            "MID": shape[1],
            "FWD": shape[2],
        }
        xi: list[dict[str, Any]] = []
        for position in BROAD_POSITION_ORDER:
            candidates = [
                player for player in ranked if player["position"] == position
            ]
            for player in candidates[: quotas[position]]:
                player["selectedInXi"] = True
                player["formationRole"] = player["dominantRole"]
                player["roleSource"] = "derived-from-match-lineup-coordinates"
                xi.append(player)

        if len(xi) < 11:
            selected_ids = {player["playerId"] for player in xi}
            for player in ranked:
                if player["playerId"] in selected_ids:
                    continue
                player["selectedInXi"] = True
                player["formationRole"] = player["dominantRole"]
                player["roleSource"] = "fallback-most-starts"
                xi.append(player)
                if len(xi) == 11:
                    break

        season_start_year = int(season[:4])
        team_seasons.append(
            {
                "id": f"{config.code}-{season_start_year}-{team_id}",
                "competition": config.competition,
                "season": season,
                "seasonStartYear": season_start_year,
                "club": teams[team_id],
                "matchesPlayed": len(match_ids),
                "formation": shape_label(shape),
                "formationSource": "most-common-complete-match-starting-shape",
                "formationMatches": shapes[shape],
                "xiComplete": len(xi) == 11,
                "startingXi": xi,
                "_roster": ranked,
            }
        )

    incomplete = [
        record["id"] for record in team_seasons if not record["xiComplete"]
    ]
    if incomplete:
        raise ValueError(
            f"{config.competition} club-seasons without 11 starters: {incomplete}"
        )
    return teams, team_seasons, league_player_ids, career_positions


def write_database(
    config: LeagueConfig,
    retrieved_at: str,
    teams: dict[int, dict[str, Any]],
    team_seasons: list[dict[str, Any]],
    league_player_ids: set[int],
    career_positions: dict[int, Counter[str]],
    source_players: dict[int, dict[str, Any]],
) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=DATA_DIR,
        prefix=f".{config.file_stem}.",
        suffix=".sqlite",
        delete=False,
    ) as temp_db:
        temp_db_path = Path(temp_db.name)

    try:
        output = sqlite3.connect(temp_db_path)
        output.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        output.execute(
            """
            INSERT INTO sources
              (id, name, url, coverage_start, coverage_end, retrieved_at)
            VALUES (1, ?, ?, ?, ?, ?)
            """,
            (
                f"{SOURCE_NAME} — {config.competition}",
                SOURCE_PAGE,
                SOURCE_START,
                SOURCE_END,
                retrieved_at,
            ),
        )
        output.executemany(
            "INSERT INTO clubs (id, name, website) VALUES (?, ?, ?)",
            [
                (team["id"], team["name"], team["website"])
                for team in sorted(teams.values(), key=lambda item: item["id"])
            ],
        )
        output.executemany(
            """
            INSERT INTO players
              (id, name, position, country, date_of_birth, height_cm)
            VALUES (?, ?, ?, NULL, ?, ?)
            """,
            [
                (
                    source_players[player_id]["id"],
                    source_players[player_id]["name"],
                    dominant(
                        career_positions[player_id],
                        BROAD_POSITION_PRIORITY,
                        "MID",
                    ),
                    source_players[player_id]["dateOfBirth"],
                    source_players[player_id]["heightCm"],
                )
                for player_id in sorted(league_player_ids)
            ],
        )
        for team_season in team_seasons:
            output.execute(
                """
                INSERT INTO team_seasons
                  (id, competition, season, season_start_year, club_id, club_name, source_id,
                   matches_played, formation, formation_source, xi_complete)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                """,
                (
                    team_season["id"],
                    team_season["competition"],
                    team_season["season"],
                    team_season["seasonStartYear"],
                    team_season["club"]["id"],
                    team_season["club"]["name"],
                    team_season["matchesPlayed"],
                    team_season["formation"],
                    team_season["formationSource"],
                    int(team_season["xiComplete"]),
                ),
            )
            output.executemany(
                """
                INSERT INTO player_team_seasons
                  (team_season_id, player_id, appearances, starts, start_rank,
                   formation_role, role_source, selected_in_xi)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        team_season["id"],
                        player["playerId"],
                        player["appearances"],
                        player["starts"],
                        player["startRank"],
                        player["formationRole"],
                        player["roleSource"],
                        int(player["selectedInXi"]),
                    )
                    for player in team_season["_roster"]
                ],
            )
        output.commit()
        foreign_key_errors = output.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()
        integrity = output.execute("PRAGMA integrity_check").fetchone()[0]
        output.close()
        if foreign_key_errors or integrity != "ok":
            raise ValueError(
                f"{config.competition} output database failed integrity checks"
            )
        atomic_replace(temp_db_path, config.sqlite_path)
    finally:
        temp_db_path.unlink(missing_ok=True)


def write_json(
    config: LeagueConfig,
    teams: dict[int, dict[str, Any]],
    team_seasons: list[dict[str, Any]],
) -> None:
    public_team_seasons = [
        {
            key: value
            for key, value in team_season.items()
            if key != "_roster"
        }
        for team_season in team_seasons
    ]
    payload = {
        "metadata": {
            "description": (
                f"Representative {config.competition} XI for each club-season, "
                "fitted to its most common complete recorded starting shape."
            ),
            "source": SOURCE_NAME,
            "sourceUrl": SOURCE_PAGE,
            "generatedAt": datetime.now(UTC).isoformat(),
            "coverage": {"start": SOURCE_START, "end": SOURCE_END},
            "teamSeasonCount": len(team_seasons),
            "clubCount": len(teams),
            "playersPerTeamSeason": 11,
            "appearanceCaveat": (
                "The source records starting lineups but not complete substitute "
                "appearance lists; appearances therefore equal recorded starts."
            ),
            "selectionRule": (
                "The most common defender-midfielder-forward count across complete "
                "match starting lineups sets the shape. The players with the most "
                "recorded starts in each broad line fill the representative XI."
            ),
            "roleRule": (
                "GK/DEF/MID/FWD and detailed roles such as LB, CB, CDM, CAM, "
                "and RW are derived from source-recorded match formation coordinates."
            ),
        },
        "teamSeasons": public_team_seasons,
    }
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=DATA_DIR,
        prefix=f".{config.file_stem}_team_seasons.",
        suffix=".json",
        delete=False,
    ) as temp_json:
        json.dump(payload, temp_json, ensure_ascii=False, separators=(",", ":"))
        temp_json.write("\n")
        temp_json_path = Path(temp_json.name)
    atomic_replace(temp_json_path, config.json_path)


def build_league(
    source: sqlite3.Connection,
    source_players: dict[int, dict[str, Any]],
    config: LeagueConfig,
    retrieved_at: str,
) -> tuple[int, int, int]:
    teams, team_seasons, league_player_ids, career_positions = collect_league(
        source,
        source_players,
        config,
    )
    write_database(
        config,
        retrieved_at,
        teams,
        team_seasons,
        league_player_ids,
        career_positions,
        source_players,
    )
    write_json(config, teams, team_seasons)
    return len(team_seasons), len(teams), len(league_player_ids)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build La Liga, Bundesliga, and Ligue 1 databases."
    )
    parser.add_argument(
        "--leagues",
        nargs="+",
        choices=sorted(LEAGUES),
        default=list(LEAGUES),
        help="Leagues to build (default: all three).",
    )
    parser.add_argument(
        "--source-zip",
        type=Path,
        help="Use an existing European Soccer Database zip instead of downloading.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    requested = list(dict.fromkeys(args.leagues))
    with tempfile.TemporaryDirectory(prefix="football-leagues-") as temp_name:
        temp_dir = Path(temp_name)
        archive_path = temp_dir / "source.zip"
        if args.source_zip:
            source_archive = args.source_zip.expanduser().resolve()
            if not source_archive.is_file():
                raise FileNotFoundError(source_archive)
            shutil.copy2(source_archive, archive_path)
            retrieved_at = datetime.fromtimestamp(
                source_archive.stat().st_mtime,
                UTC,
            ).isoformat()
        else:
            retrieved_at = download_source(archive_path)

        source_database = extract_database(archive_path, temp_dir)
        source = sqlite3.connect(
            f"file:{source_database}?mode=ro",
            uri=True,
        )
        source.row_factory = sqlite3.Row
        source_players = load_source_players(source)
        try:
            for league_name in requested:
                config = LEAGUES[league_name]
                team_seasons, clubs, players = build_league(
                    source,
                    source_players,
                    config,
                    retrieved_at,
                )
                print(f"Wrote {config.sqlite_path}")
                print(f"Wrote {config.json_path}")
                print(
                    f"{config.competition}: {team_seasons} team-seasons, "
                    f"{clubs} clubs, {players} players"
                )
        finally:
            source.close()


if __name__ == "__main__":
    main()
