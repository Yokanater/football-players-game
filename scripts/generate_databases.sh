#!/usr/bin/env bash

set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
project_dir="$(cd -- "$script_dir/.." && pwd)"

usage() {
  echo "Usage: $0 [all|premier-league|la-liga|bundesliga|ligue-1 ...]"
  echo
  echo "With no arguments, all four league databases are generated."
  echo "Set EUROPEAN_SOCCER_ARCHIVE to reuse a downloaded Kaggle source zip."
}

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  usage
  exit 0
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 is required." >&2
  exit 1
fi

requested=("$@")
if [[ ${#requested[@]} -eq 0 || "${requested[0]}" == "all" ]]; then
  requested=("premier-league" "la-liga" "bundesliga" "ligue-1")
fi

build_premier=false
european_leagues=()
for league in "${requested[@]}"; do
  case "$league" in
    premier-league)
      build_premier=true
      ;;
    la-liga|bundesliga|ligue-1)
      european_leagues+=("$league")
      ;;
    *)
      echo "Unknown league: $league" >&2
      usage >&2
      exit 2
      ;;
  esac
done

cd "$project_dir"

if [[ "$build_premier" == true ]]; then
  python3 scripts/build_premier_league_database.py
fi

if [[ ${#european_leagues[@]} -gt 0 ]]; then
  if [[ -n "${EUROPEAN_SOCCER_ARCHIVE:-}" ]]; then
    python3 scripts/build_european_league_databases.py \
      --leagues "${european_leagues[@]}" \
      --source-zip "$EUROPEAN_SOCCER_ARCHIVE"
  else
    python3 scripts/build_european_league_databases.py \
      --leagues "${european_leagues[@]}"
  fi
fi

combined_inputs=(
  data/premier_league.sqlite
  data/premier_league_team_seasons.json
  data/la_liga.sqlite
  data/la_liga_team_seasons.json
  data/bundesliga.sqlite
  data/bundesliga_team_seasons.json
  data/ligue_1.sqlite
  data/ligue_1_team_seasons.json
)
combined_ready=true
for input in "${combined_inputs[@]}"; do
  if [[ ! -f "$input" ]]; then
    combined_ready=false
    break
  fi
done

if [[ "$combined_ready" == true ]]; then
  python3 scripts/build_combined_database.py
else
  echo "Combined archive skipped until all four league outputs exist."
fi
