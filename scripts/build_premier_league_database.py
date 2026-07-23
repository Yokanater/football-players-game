#!/usr/bin/env python3
"""Build the Premier League club-season starting-XI database.

The source records every player appearance and whether it was in the starting
lineup. A club-season's representative XI is the eleven players with the most
league starts, with appearances and name used only as deterministic tie-breaks.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
import tempfile
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SCHEMA_PATH = DATA_DIR / "schema.sql"
SQLITE_PATH = DATA_DIR / "premier_league.sqlite"
JSON_PATH = DATA_DIR / "team_seasons.json"

SOURCE_NAME = "Soccer Dataset — Barclays Premier League"
SOURCE_PAGE = (
    "https://www.kaggle.com/datasets/narekzamanyan/barclays-premier-league"
)
SOURCE_DOWNLOAD = (
    "https://www.kaggle.com/api/v1/datasets/download/"
    "narekzamanyan/barclays-premier-league"
)
SOURCE_START = "1992/93"
SOURCE_END = "2020/21"


def clean(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    if normalized.lower() in {"", "null", r"\n", r"\N".lower()}:
        return None
    return normalized


def as_int(value: str | None) -> int | None:
    normalized = clean(value)
    if normalized is None:
        return None
    return int(float(normalized))


def normalize_position(position: str | None) -> str:
    normalized = (clean(position) or "Unknown").lower()
    mapping = {
        "goalkeeper": "GK",
        "defender": "DEF",
        "midfielder": "MID",
        "forward": "FWD",
    }
    return mapping.get(normalized, normalized.upper())


def read_csv_from_zip(
    archive: zipfile.ZipFile, filename: str, *, skip_bad_header: bool = False
) -> list[dict[str, str]]:
    # The archive contains Windows-1252 names despite some files being ASCII.
    text = io.TextIOWrapper(archive.open(filename), encoding="cp1252", newline="")
    if skip_bad_header:
        # player.csv contains one generic header row followed by the real header.
        next(text)
    return list(csv.DictReader(text))


def download_source() -> tuple[bytes, str]:
    request = urllib.request.Request(
        SOURCE_DOWNLOAD,
        headers={"User-Agent": "football-players-game-data-builder/1.0"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read(), datetime.now(UTC).isoformat()


def atomic_replace(temp_path: Path, destination: Path) -> None:
    os.replace(temp_path, destination)
    destination.chmod(0o644)


def build() -> tuple[int, int, int]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload, retrieved_at = download_source()

    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        club_rows = read_csv_from_zip(archive, "club.csv")
        match_rows = read_csv_from_zip(archive, "match.csv")
        player_rows = read_csv_from_zip(
            archive, "player.csv", skip_bad_header=True
        )
        appearance_rows = read_csv_from_zip(archive, "player_stats.csv")

    clubs = {
        row["club_id"]: {
            "id": row["club_id"],
            "name": clean(row["club_name"]) or row["club_id"],
            "website": clean(row.get("website")),
        }
        for row in club_rows
    }
    players = {
        row["player_id"]: {
            "id": row["player_id"],
            "name": clean(row["player_name"]) or row["player_id"],
            "position": normalize_position(row.get("position")),
            "country": clean(row.get("country")),
            "dateOfBirth": clean(row.get("date_of_birth")),
            "heightCm": as_int(row.get("height")),
        }
        for row in player_rows
    }
    matches = {
        row["match_id"]: {
            "season": row["season"],
            "homeClubId": row["home_team_id"],
            "awayClubId": row["away_team_id"],
        }
        for row in match_rows
    }

    appearances: Counter[tuple[str, str, str]] = Counter()
    starts: Counter[tuple[str, str, str]] = Counter()
    matches_by_team: dict[tuple[str, str], set[str]] = defaultdict(set)

    for match_id, match in matches.items():
        season = match["season"]
        matches_by_team[(season, match["homeClubId"])].add(match_id)
        matches_by_team[(season, match["awayClubId"])].add(match_id)

    missing_players: set[str] = set()
    for row in appearance_rows:
        match = matches.get(row["match_id"])
        if match is None:
            continue
        player_id = row["player_id"]
        if player_id not in players:
            missing_players.add(player_id)
            continue
        is_home = as_int(row.get("is_home_side")) == 1
        club_id = match["homeClubId"] if is_home else match["awayClubId"]
        key = (match["season"], club_id, player_id)
        appearances[key] += 1
        if as_int(row.get("is_in_starting_11")) == 1:
            starts[key] += 1

    if missing_players:
        raise ValueError(f"Appearance rows reference unknown players: {missing_players}")

    rosters: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for (season, club_id, player_id), appearance_count in appearances.items():
        player = players[player_id]
        rosters[(season, club_id)].append(
            {
                "playerId": player_id,
                "name": player["name"],
                "position": player["position"],
                "appearances": appearance_count,
                "starts": starts[(season, club_id, player_id)],
            }
        )

    team_seasons: list[dict[str, Any]] = []
    for (season, club_id), match_ids in sorted(
        matches_by_team.items(), key=lambda item: (item[0][0], clubs[item[0][1]]["name"])
    ):
        ranked = sorted(
            rosters[(season, club_id)],
            key=lambda player: (
                -player["starts"],
                -player["appearances"],
                player["name"].casefold(),
                player["playerId"],
            ),
        )
        for index, player in enumerate(ranked, start=1):
            player["startRank"] = index
            player["selectedInXi"] = index <= 11

        season_start_year = int(season[:4])
        team_season_id = f"PL-{season_start_year}-{club_id}"
        xi = [player for player in ranked if player["selectedInXi"]]
        team_seasons.append(
            {
                "id": team_season_id,
                "competition": "Premier League",
                "season": season,
                "seasonStartYear": season_start_year,
                "club": clubs[club_id],
                "matchesPlayed": len(match_ids),
                "xiComplete": len(xi) == 11,
                "startingXi": xi,
                "_roster": ranked,
            }
        )

    incomplete = [record["id"] for record in team_seasons if not record["xiComplete"]]
    if incomplete:
        raise ValueError(f"Club-seasons without 11 recorded starters: {incomplete}")

    with tempfile.NamedTemporaryFile(
        dir=DATA_DIR, prefix=".premier_league.", suffix=".sqlite", delete=False
    ) as temp_db:
        temp_db_path = Path(temp_db.name)

    try:
        connection = sqlite3.connect(temp_db_path)
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        connection.execute(
            """
            INSERT INTO sources
              (id, name, url, coverage_start, coverage_end, retrieved_at)
            VALUES (1, ?, ?, ?, ?, ?)
            """,
            (SOURCE_NAME, SOURCE_PAGE, SOURCE_START, SOURCE_END, retrieved_at),
        )
        connection.executemany(
            "INSERT INTO clubs (id, name, website) VALUES (?, ?, ?)",
            [
                (club["id"], club["name"], club["website"])
                for club in sorted(clubs.values(), key=lambda club: club["id"])
            ],
        )
        connection.executemany(
            """
            INSERT INTO players
              (id, name, position, country, date_of_birth, height_cm)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    player["id"],
                    player["name"],
                    player["position"],
                    player["country"],
                    player["dateOfBirth"],
                    player["heightCm"],
                )
                for player in sorted(players.values(), key=lambda player: player["id"])
            ],
        )
        for team_season in team_seasons:
            connection.execute(
                """
                INSERT INTO team_seasons
                  (id, season, season_start_year, club_id, club_name, source_id,
                   matches_played, xi_complete)
                VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                """,
                (
                    team_season["id"],
                    team_season["season"],
                    team_season["seasonStartYear"],
                    team_season["club"]["id"],
                    team_season["club"]["name"],
                    team_season["matchesPlayed"],
                    int(team_season["xiComplete"]),
                ),
            )
            connection.executemany(
                """
                INSERT INTO player_team_seasons
                  (team_season_id, player_id, appearances, starts, start_rank,
                   selected_in_xi)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        team_season["id"],
                        player["playerId"],
                        player["appearances"],
                        player["starts"],
                        player["startRank"],
                        int(player["selectedInXi"]),
                    )
                    for player in team_season["_roster"]
                ],
            )
        connection.commit()
        connection.execute("PRAGMA foreign_key_check").fetchall()
        connection.close()
        atomic_replace(temp_db_path, SQLITE_PATH)
    finally:
        temp_db_path.unlink(missing_ok=True)

    public_team_seasons = []
    for team_season in team_seasons:
        public_record = {key: value for key, value in team_season.items() if key != "_roster"}
        public_team_seasons.append(public_record)

    unique_clubs = {team_season["club"]["id"] for team_season in team_seasons}
    json_payload = {
        "metadata": {
            "description": (
                "Representative Premier League starting XI for each club-season, "
                "ranked by recorded league starts."
            ),
            "source": SOURCE_NAME,
            "sourceUrl": SOURCE_PAGE,
            "generatedAt": datetime.now(UTC).isoformat(),
            "coverage": {"start": SOURCE_START, "end": SOURCE_END},
            "pendingCoverage": {"start": "2021/22", "end": "present"},
            "teamSeasonCount": len(team_seasons),
            "clubCount": len(unique_clubs),
            "playersPerTeamSeason": 11,
            "selectionRule": (
                "Most Premier League starts for the club-season; appearances "
                "and player name are deterministic tie-breaks."
            ),
        },
        "teamSeasons": public_team_seasons,
    }

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=DATA_DIR,
        prefix=".team_seasons.",
        suffix=".json",
        delete=False,
    ) as temp_json:
        json.dump(json_payload, temp_json, ensure_ascii=False, separators=(",", ":"))
        temp_json.write("\n")
        temp_json_path = Path(temp_json.name)
    atomic_replace(temp_json_path, JSON_PATH)

    return len(team_seasons), len(unique_clubs), len(players)


if __name__ == "__main__":
    team_season_count, club_count, player_count = build()
    print(f"Wrote {SQLITE_PATH}")
    print(f"Wrote {JSON_PATH}")
    print(f"Team-seasons: {team_season_count}")
    print(f"Premier League clubs: {club_count}")
    print(f"Players in source: {player_count}")
