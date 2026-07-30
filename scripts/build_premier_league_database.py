#!/usr/bin/env python3
"""Build the Premier League club-season starting-XI database.

The source records every player appearance and whether it was in the starting
lineup. The representative XI uses the club-season's most common broad starting
shape and selects the most-used players within its goalkeeper, defender,
midfielder, and forward lines.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
import ssl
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
JSON_PATH = DATA_DIR / "premier_league_team_seasons.json"

SOURCE_NAME = "Soccer Dataset — Barclays Premier League"
SOURCE_PAGE = (
    "https://www.kaggle.com/datasets/narekzamanyan/barclays-premier-league"
)
SOURCE_DOWNLOAD = (
    "https://www.kaggle.com/api/v1/datasets/download/"
    "narekzamanyan/barclays-premier-league?datasetVersionNumber=8"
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


def formation_roles(position: str, count: int) -> list[str]:
    """Return rough tactical slots for one broad positional line.

    Historical source rows only distinguish goalkeeper, defender, midfielder,
    and forward. Central/wide/left/right slots are therefore derived labels,
    not claimed as source-recorded player roles.
    """

    templates = {
        "GK": {
            1: ["GK"],
            2: ["GK", "GK"],
        },
        "DEF": {
            1: ["CB"],
            2: ["CB", "CB"],
            3: ["CB", "CB", "CB"],
            4: ["CB", "CB", "LB", "RB"],
            5: ["CB", "CB", "CB", "LWB", "RWB"],
            6: ["CB", "CB", "CB", "CB", "LWB", "RWB"],
            7: ["CB", "CB", "CB", "CB", "CB", "LWB", "RWB"],
        },
        "MID": {
            1: ["CM"],
            2: ["CDM", "CM"],
            3: ["CDM", "CM", "CAM"],
            4: ["LM", "CDM", "CM", "RM"],
            5: ["CM", "CDM", "CAM", "LM", "RM"],
            6: ["CM", "CDM", "CM", "CAM", "LM", "RM"],
            7: ["CM", "CDM", "CM", "CM", "CAM", "LM", "RM"],
        },
        "FWD": {
            1: ["ST"],
            2: ["ST", "ST"],
            3: ["ST", "LW", "RW"],
            4: ["ST", "ST", "LW", "RW"],
            5: ["ST", "ST", "ST", "LW", "RW"],
        },
    }
    known = templates.get(position, {}).get(count)
    if known is not None:
        return known
    return [position] * count


def shape_label(shape: tuple[int, int, int]) -> str:
    return "-".join(str(value) for value in shape)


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
    context = ssl.create_default_context()
    if context.get_ca_certs() == [] and Path("/etc/ssl/cert.pem").is_file():
        context = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
    with urllib.request.urlopen(request, timeout=120, context=context) as response:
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
    lineup_positions: dict[tuple[str, str, str], Counter[str]] = defaultdict(Counter)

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
            lineup_positions[
                (match["season"], club_id, row["match_id"])
            ][players[player_id]["position"]] += 1

    if missing_players:
        raise ValueError(f"Appearance rows reference unknown players: {missing_players}")

    formation_counts: dict[tuple[str, str], Counter[tuple[int, int, int]]] = (
        defaultdict(Counter)
    )
    for (season, club_id, _match_id), counts in lineup_positions.items():
        shape = (counts["DEF"], counts["MID"], counts["FWD"])
        if counts["GK"] == 1 and sum(shape) == 10:
            formation_counts[(season, club_id)][shape] += 1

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
            player["selectedInXi"] = False
            player["formationRole"] = None
            player["roleSource"] = None

        shapes = formation_counts[(season, club_id)]
        if shapes:
            # Prefer the most frequently observed starting shape. Conventional
            # four-player defences break exact ties deterministically.
            shape = max(
                shapes,
                key=lambda candidate: (
                    shapes[candidate],
                    -abs(candidate[0] - 4),
                    -abs(candidate[1] - 4),
                    candidate,
                ),
            )
        else:
            fallback = Counter(player["position"] for player in ranked[:11])
            shape = (fallback["DEF"], fallback["MID"], fallback["FWD"])

        quotas = {
            "GK": 1,
            "DEF": shape[0],
            "MID": shape[1],
            "FWD": shape[2],
        }
        xi: list[dict[str, Any]] = []
        for position in ("GK", "DEF", "MID", "FWD"):
            candidates = [player for player in ranked if player["position"] == position]
            selected = candidates[: quotas[position]]
            roles = formation_roles(position, len(selected))
            for player, role in zip(selected, roles, strict=True):
                player["selectedInXi"] = True
                player["formationRole"] = role
                player["roleSource"] = "derived-from-most-used-shape"
                xi.append(player)

        if len(xi) < 11:
            selected_ids = {player["playerId"] for player in xi}
            for player in ranked:
                if player["playerId"] in selected_ids:
                    continue
                player["selectedInXi"] = True
                player["formationRole"] = player["position"]
                player["roleSource"] = "fallback-broad-position"
                xi.append(player)
                if len(xi) == 11:
                    break

        season_start_year = int(season[:4])
        team_season_id = f"PL-{season_start_year}-{club_id}"
        team_seasons.append(
            {
                "id": team_season_id,
                "competition": "Premier League",
                "season": season,
                "seasonStartYear": season_start_year,
                "club": clubs[club_id],
                "matchesPlayed": len(match_ids),
                "formation": shape_label(shape),
                "formationSource": "most-common-match-starting-shape",
                "formationMatches": shapes[shape],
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
            connection.executemany(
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
                "Representative Premier League XI for each club-season, fitted "
                "to its most commonly recorded broad starting shape."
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
                "The most common defender-midfielder-forward count across actual "
                "match starting lineups sets the shape. The players with the most "
                "starts in each broad line fill that representative XI."
            ),
            "roleRule": (
                "GK/DEF/MID/FWD are source positions. Detailed roles such as LB, "
                "CB, CDM, CAM, and RW are derived tactical slots within the shape "
                "and do not claim a source-recorded side for each player."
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
