"""Informational ESPN season category leaders; no inference about availability or odds."""

from decimal import Decimal, InvalidOperation
import sqlite3

import pandas as pd
import requests

from actions_tracker.matching import normalize

URLS = {
    "nfl": "https://site.api.espn.com/apis/site/v3/sports/football/nfl/leaders",
    "ncaaf": "https://site.api.espn.com/apis/site/v3/sports/football/college-football/leaders",
    "nba": "https://site.api.espn.com/apis/site/v3/sports/basketball/nba/leaders",
}
FOOTBALL = {"passingYards", "passingTouchdowns", "rushingYards", "rushingTouchdowns",
            "receivingYards", "receivingTouchdowns", "totalTackles", "sacks", "interceptions"}
NBA = {"pointsPerGame", "assistsPerGame", "reboundsPerGame", "stealsPerGame",
       "blocksPerGame", "3PointsMadePerGame"}
NBA_CODES = {"NY": "NYK", "SA": "SAS", "GS": "GSW", "NO": "NOP", "UTAH": "UTA"}


def _schema(conn: sqlite3.Connection) -> None:
    conn.execute("CREATE TABLE IF NOT EXISTS player_rankings (league TEXT, team TEXT, team_name TEXT, "
                 "player TEXT, athlete_id TEXT, category_key TEXT, category TEXT, rank INTEGER, "
                 "value TEXT, season TEXT, captured_at TEXT, PRIMARY KEY(league, category_key, athlete_id))")
    conn.execute("CREATE TABLE IF NOT EXISTS player_rankings_refresh (league TEXT PRIMARY KEY, captured_at TEXT)")


def parse_leaders(data: dict, league: str, now: str) -> list[dict]:
    allowed = NBA if league == "nba" else FOOTBALL
    season = (data.get("requestedSeason") or {}).get("displayName")
    categories = ((data.get("leaders") or {}).get("categories") or [])
    if not season or not isinstance(categories, list):
        return []
    output = []
    for cat in categories:
        key = cat.get("name")
        leaders = cat.get("leaders")
        if key not in allowed or not isinstance(leaders, list):
            continue
        previous = object()
        rank = 0
        for index, item in enumerate(leaders[:10], 1):
            if not isinstance(item, dict):
                continue
            # ESPN rounds displayValue; its numeric value is needed to detect real ties.
            value = str(item.get("displayValue") or "").strip()
            try:
                tie_value = Decimal(str(item["value"]))
                if not value or not tie_value.is_finite():
                    continue
            except (InvalidOperation, KeyError, ValueError):
                continue
            if tie_value != previous:
                rank, previous = index, tie_value
            athlete = item.get("athlete") or {}
            team = item.get("team") or {}
            player = athlete.get("displayName")
            team_name = team.get("displayName")
            team_abbr = team.get("abbreviation")
            athlete_id = athlete.get("id")
            if not (player and athlete_id and team_name and team_abbr):
                continue
            output.append({"league": league, "team": str(team_abbr), "team_name": str(team_name),
                           "player": str(player), "athlete_id": str(athlete_id), "category_key": key,
                           "category": str(cat.get("displayName") or key), "rank": rank,
                           "value": value, "season": str(season), "captured_at": now})
    return output


def collect_player_rankings(conn: sqlite3.Connection, league: str, now: str, get=requests.get) -> int:
    if league not in URLS:
        return 0
    _schema(conn)
    existing = conn.execute("SELECT captured_at FROM player_rankings_refresh WHERE league=?", (league,)).fetchone()
    current = pd.to_datetime(now, utc=True, errors="coerce")
    last = pd.to_datetime(existing[0], utc=True, errors="coerce") if existing else pd.NaT
    if pd.isna(current) or (pd.notna(last) and pd.Timedelta(0) <= current - last < pd.Timedelta(minutes=30)):
        return 0
    try:
        response = get(URLS[league], timeout=8, headers={"User-Agent": "actions-tracker/1.0"})
        if response.status_code != 200:
            return 0
        rows = parse_leaders(response.json(), league, now)
    except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
        return 0
    if not rows:
        return 0
    columns = ("league", "team", "team_name", "player", "athlete_id", "category_key", "category",
               "rank", "value", "season", "captured_at")
    with conn:
        conn.execute("DELETE FROM player_rankings WHERE league=?", (league,))
        conn.executemany(f"INSERT OR REPLACE INTO player_rankings ({','.join(columns)}) VALUES ({','.join('?' for _ in columns)})",
                         [tuple(row[c] for c in columns) for row in rows])
        conn.execute("INSERT INTO player_rankings_refresh(league,captured_at) VALUES(?,?) "
                     "ON CONFLICT(league) DO UPDATE SET captured_at=excluded.captured_at", (league, now))
    return len(rows)


def ranking_signals(conn: sqlite3.Connection, games: pd.DataFrame, now: str) -> dict:
    """Key by game; stale data is hidden rather than presented as current."""
    _schema(conn)
    current = pd.to_datetime(now, utc=True, errors="coerce")
    if pd.isna(current) or games.empty:
        return {}
    by_league = {}
    for record in conn.execute("SELECT * FROM player_rankings"):
        row = dict(record)
        timestamp = pd.to_datetime(row["captured_at"], utc=True, errors="coerce")
        if pd.notna(timestamp) and pd.Timedelta(0) <= current - timestamp <= pd.Timedelta(hours=2):
            by_league.setdefault(row["league"], []).append(row)
    result = {}
    for game in games.itertuples():
        items = []
        for row in by_league.get(game.league, []):
            for side in ("away", "home"):
                game_name = normalize(getattr(game, side + "_name", None))
                game_abbr = str(getattr(game, side + "_abbr", "") or "").upper()
                rank_abbr = str(row["team"]).upper()
                if row["league"] == "nba":
                    game_abbr, rank_abbr = NBA_CODES.get(game_abbr, game_abbr), NBA_CODES.get(rank_abbr, rank_abbr)
                # Prefer full names when both are present: an abbreviation can collide across college teams.
                rank_name = normalize(row["team_name"])
                match = (game_name == rank_name) if game_name and rank_name else (game_abbr and game_abbr == rank_abbr)
                if match:
                    items.append({"team": game_abbr, "player": row["player"], "rank": row["rank"],
                                  "category": row["category"], "category_key": row["category_key"],
                                  "value": row["value"], "season": row["season"],
                                  "captured_at": row["captured_at"]})
                    break
        if items:
            result[int(game.id)] = sorted(items, key=lambda r: (r["team"], r["rank"], r["category_key"], r["player"]))
    return result
