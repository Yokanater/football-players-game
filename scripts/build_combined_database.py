#!/usr/bin/env python3
"""Merge the four generated league archives into the app's canonical database."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SCHEMA_PATH = DATA_DIR / "schema.sql"
SQLITE_PATH = DATA_DIR / "football.sqlite"
JSON_PATH = DATA_DIR / "team_seasons.json"

INPUTS = (
    ("Premier League", "premier_league"),
    ("La Liga", "la_liga"),
    ("Bundesliga", "bundesliga"),
    ("Ligue 1", "ligue_1"),
)


def json_path(file_stem: str) -> Path:
    return DATA_DIR / f"{file_stem}_team_seasons.json"


def database_path(file_stem: str) -> Path:
    return DATA_DIR / f"{file_stem}.sqlite"


def atomic_replace(temp_path: Path, destination: Path) -> None:
    os.replace(temp_path, destination)
    destination.chmod(0o644)


def require_inputs() -> None:
    missing = [
        path
        for _, stem in INPUTS
        for path in (database_path(stem), json_path(stem))
        if not path.is_file()
    ]
    if missing:
        formatted = "\n".join(f"- {path}" for path in missing)
        raise FileNotFoundError(f"Generate all league archives first:\n{formatted}")


def canonical_source_name(url: str, fallback: str) -> str:
    if "hugomathien/soccer" in url:
        return "European Soccer Database"
    return fallback


def build_sqlite() -> tuple[int, int, int]:
    source_records: dict[str, dict[str, Any]] = {}
    for _, stem in INPUTS:
        source = sqlite3.connect(database_path(stem))
        source.row_factory = sqlite3.Row
        try:
            for row in source.execute("SELECT * FROM sources"):
                url = row["url"]
                existing = source_records.get(url)
                record = {
                    "name": canonical_source_name(url, row["name"]),
                    "url": url,
                    "coverageStart": row["coverage_start"],
                    "coverageEnd": row["coverage_end"],
                    "retrievedAt": row["retrieved_at"],
                }
                if existing is None:
                    source_records[url] = record
                else:
                    existing["coverageStart"] = min(
                        existing["coverageStart"], record["coverageStart"]
                    )
                    existing["coverageEnd"] = max(
                        existing["coverageEnd"], record["coverageEnd"]
                    )
                    existing["retrievedAt"] = max(
                        existing["retrievedAt"], record["retrievedAt"]
                    )
        finally:
            source.close()

    source_ids = {
        url: index
        for index, url in enumerate(sorted(source_records), start=1)
    }

    with tempfile.NamedTemporaryFile(
        dir=DATA_DIR,
        prefix=".football.",
        suffix=".sqlite",
        delete=False,
    ) as temp_db:
        temp_db_path = Path(temp_db.name)

    try:
        output = sqlite3.connect(temp_db_path)
        output.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        output.executemany(
            """
            INSERT INTO sources
              (id, name, url, coverage_start, coverage_end, retrieved_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    source_ids[url],
                    record["name"],
                    url,
                    record["coverageStart"],
                    record["coverageEnd"],
                    record["retrievedAt"],
                )
                for url, record in sorted(source_records.items())
            ],
        )

        for _, stem in INPUTS:
            source = sqlite3.connect(database_path(stem))
            source.row_factory = sqlite3.Row
            try:
                local_source_urls = {
                    row["id"]: row["url"]
                    for row in source.execute("SELECT id, url FROM sources")
                }
                output.executemany(
                    "INSERT OR IGNORE INTO clubs (id, name, website) VALUES (?, ?, ?)",
                    [
                        tuple(row)
                        for row in source.execute(
                            "SELECT id, name, website FROM clubs"
                        )
                    ],
                )
                output.executemany(
                    """
                    INSERT OR IGNORE INTO players
                      (id, name, position, country, date_of_birth, height_cm)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [
                        tuple(row)
                        for row in source.execute(
                            """
                            SELECT id, name, position, country, date_of_birth, height_cm
                            FROM players
                            """
                        )
                    ],
                )
                for row in source.execute("SELECT * FROM team_seasons"):
                    output.execute(
                        """
                        INSERT INTO team_seasons
                          (id, competition, season, season_start_year, club_id,
                           club_name, source_id, matches_played, formation,
                           formation_source, xi_complete)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            row["id"],
                            row["competition"],
                            row["season"],
                            row["season_start_year"],
                            row["club_id"],
                            row["club_name"],
                            source_ids[local_source_urls[row["source_id"]]],
                            row["matches_played"],
                            row["formation"],
                            row["formation_source"],
                            row["xi_complete"],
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
                        tuple(row)
                        for row in source.execute(
                            """
                            SELECT team_season_id, player_id, appearances, starts,
                                   start_rank, formation_role, role_source,
                                   selected_in_xi
                            FROM player_team_seasons
                            """
                        )
                    ],
                )
            finally:
                source.close()

        output.commit()
        integrity = output.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_errors = output.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()
        bad_xi_counts = output.execute(
            """
            SELECT COUNT(*)
            FROM (
              SELECT team_season_id
              FROM player_team_seasons
              WHERE selected_in_xi = 1
              GROUP BY team_season_id
              HAVING COUNT(*) != 11
            )
            """
        ).fetchone()[0]
        team_season_count = output.execute(
            "SELECT COUNT(*) FROM team_seasons"
        ).fetchone()[0]
        club_count = output.execute("SELECT COUNT(*) FROM clubs").fetchone()[0]
        player_count = output.execute("SELECT COUNT(*) FROM players").fetchone()[0]
        output.close()
        if integrity != "ok" or foreign_key_errors or bad_xi_counts:
            raise ValueError("Combined football database failed validation")
        atomic_replace(temp_db_path, SQLITE_PATH)
    finally:
        temp_db_path.unlink(missing_ok=True)

    return team_season_count, club_count, player_count


def build_json() -> int:
    team_seasons: list[dict[str, Any]] = []
    competitions: list[dict[str, Any]] = []
    source_urls: dict[str, str] = {}
    club_ids: set[str] = set()

    for competition, stem in INPUTS:
        payload = json.loads(json_path(stem).read_text(encoding="utf-8"))
        records = payload["teamSeasons"]
        if any(record["competition"] != competition for record in records):
            raise ValueError(f"Unexpected competition in {json_path(stem)}")
        team_seasons.extend(records)
        club_ids.update(record["club"]["id"] for record in records)
        metadata = payload["metadata"]
        competitions.append(
            {
                "name": competition,
                "coverage": metadata["coverage"],
                "teamSeasonCount": len(records),
                "clubCount": metadata["clubCount"],
            }
        )
        source_urls[metadata["source"]] = metadata["sourceUrl"]

    team_seasons.sort(
        key=lambda record: (
            record["seasonStartYear"],
            record["competition"],
            record["club"]["name"].casefold(),
            record["id"],
        )
    )
    payload = {
        "metadata": {
            "description": (
                "Representative starting XIs for Premier League, La Liga, "
                "Bundesliga, and Ligue 1 club-seasons."
            ),
            "generatedAt": datetime.now(UTC).isoformat(),
            "teamSeasonCount": len(team_seasons),
            "clubCount": len(club_ids),
            "playersPerTeamSeason": 11,
            "competitions": competitions,
            "sources": [
                {"name": name, "url": url}
                for name, url in sorted(source_urls.items())
            ],
        },
        "teamSeasons": team_seasons,
    }
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=DATA_DIR,
        prefix=".team_seasons.",
        suffix=".json",
        delete=False,
    ) as temp_json:
        json.dump(payload, temp_json, ensure_ascii=False, separators=(",", ":"))
        temp_json.write("\n")
        temp_json_path = Path(temp_json.name)
    atomic_replace(temp_json_path, JSON_PATH)
    return len(team_seasons)


def main() -> None:
    require_inputs()
    team_seasons, clubs, players = build_sqlite()
    json_team_seasons = build_json()
    if json_team_seasons != team_seasons:
        raise ValueError("SQLite and JSON team-season counts do not match")
    print(f"Wrote {SQLITE_PATH}")
    print(f"Wrote {JSON_PATH}")
    print(
        f"Combined archive: {team_seasons} team-seasons, "
        f"{clubs} clubs, {players} player records"
    )


if __name__ == "__main__":
    main()
