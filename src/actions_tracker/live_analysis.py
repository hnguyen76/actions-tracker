"""Public NFL analysis checkpoints collected by the existing live-score job."""

import json
import math
import re

import pandas as pd
import requests

SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary"
SCHEMA = """CREATE TABLE IF NOT EXISTS live_analysis (
    game_id INTEGER NOT NULL,
    captured_at TEXT NOT NULL,
    phase TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    PRIMARY KEY (game_id, captured_at, phase)
)"""
METRICS = {
    "totalYards": "yards",
    "totalOffensivePlays": "plays",
    "rushingYards": "rush",
    "totalDrives": "drives",
    "turnovers": "turnovers",
    "thirdDownEff": "third",
    "sacksYardsLost": "sacks",
}


def _integer(value):
    return int(value) if re.fullmatch(r"-?\d{1,6}", str(value)) else None


def _box_score(body, event):
    competitions = (body.get("header") or {}).get("competitions") or []
    competition = competitions[0] if competitions else {}
    opponents = {row.get("homeAway"): row for row in competition.get("competitors", [])}
    match_stats = {
        str(row["team"]["id"]): {stat.get("name"): stat.get("displayValue") for stat in row.get("statistics", [])}
        for row in (body.get("boxscore") or {}).get("teams", [])
    }
    teams = {}
    drives = (body.get("drives") or {}).get("previous", [])
    for side in ("away", "home"):
        opponent = opponents.get(side, {})
        if _integer(opponent.get("score")) != event[f"{side}_score"]:
            return None
        raw = match_stats.get(str(opponent.get("id")))
        if not raw:
            return None
        numbers = {key: _integer(str(raw.get(name)).split("-", 1)[0] if key == "sacks" else raw.get(name))
                   for name, key in METRICS.items() if key != "third"}
        third = re.fullmatch(r"(\d{1,3})-(\d{1,3})", str(raw.get("thirdDownEff")))
        numbers["third"] = [int(value) for value in third.groups()] if third else None
        numbers["td_drives"] = [
            yards for drive in drives
            if str((drive.get("team") or {}).get("id")) == str(opponent.get("id"))
            and drive.get("result") == "TD" and (yards := _integer(drive.get("yards"))) is not None
        ][-2:]
        teams[side] = numbers
    return teams if any(team["yards"] is not None for team in teams.values()) else None


def _scoring_flow(body, score):
    """Keep the score at each side's biggest lead, using only verified scoring plays."""
    checkpoints = []
    for play in body.get("scoringPlays") or []:
        away, home = _integer(play.get("awayScore")), _integer(play.get("homeScore"))
        if away is None or home is None or not 0 <= away <= score[0] or not 0 <= home <= score[1]:
            continue
        checkpoints.append([away, home])
    if not checkpoints or checkpoints[-1] != score:
        return None
    return {
        "away": max(checkpoints, key=lambda points: points[0] - points[1]),
        "home": max(checkpoints, key=lambda points: points[1] - points[0]),
    }


def _spread(conn, game_id):
    row = conn.execute(
        "SELECT line FROM closing_lines WHERE game_id=? AND market='spread' AND side='home'",
        (game_id,),
    ).fetchone()
    return row[0] if row and row[0] is not None and math.isfinite(row[0]) else None


def collect(conn, scored, verified, games, now, get):
    """Save opening/live/halftime/final reads with a ten-minute cadence during play."""
    conn.execute(SCHEMA)
    current = pd.Timestamp(now)
    for game_id, event in scored.items():
        if game_id not in verified or event["state"] not in ("in", "post"):
            continue
        if event["away_score"] is None or event["home_score"] is None:
            continue
        age = current - pd.Timestamp(games[game_id]["start_time"])
        if age < pd.Timedelta(0) or age > pd.Timedelta(hours=8):
            continue
        phase = "final" if event["state"] == "post" else "halftime" if event["is_halftime"] else "live"
        last = conn.execute(
            "SELECT captured_at, phase, snapshot FROM live_analysis WHERE game_id=? ORDER BY captured_at DESC, phase DESC LIMIT 1",
            (game_id,),
        ).fetchone()
        if last and (last[1] == "final" or phase == last[1] == "halftime"):
            continue
        if last and phase == "live" and last[1] == "live" and current - pd.Timestamp(last[0]) < pd.Timedelta(minutes=10):
            continue
        score = [event["away_score"], event["home_score"]]
        stats, flow = None, None
        try:
            response = get(SUMMARY, params={"event": event["event_id"]}, timeout=5,
                           headers={"User-Agent": "actions-tracker/1.0"})
            if response.status_code == 200:
                body = response.json()
                stats = _box_score(body, event)
                if stats is not None:
                    flow = _scoring_flow(body, score)
        except (requests.RequestException, ValueError, TypeError, KeyError, AttributeError):
            pass
        # At final, the scoreboard can still close the history if the box score is delayed.
        if stats is None and phase != "final":
            continue
        previous = json.loads(last[2]) if last else {}
        if phase == "live" and previous.get("score") == score and previous.get("stats") == stats:
            continue
        snapshot = {
            "score": score,
            "period": (event.get("situation") or {}).get("period"),
            "clock": (event.get("situation") or {}).get("clock"),
            "spread": previous.get("spread") if last else _spread(conn, game_id),
            "stats": stats,
        }
        if flow is not None:
            snapshot["flow"] = flow
        conn.execute("INSERT OR IGNORE INTO live_analysis VALUES (?, ?, ?, ?)",
                     (game_id, now, phase, json.dumps(snapshot, separators=(",", ":"), allow_nan=False)))
    conn.commit()


def table(conn, now):
    """Expose only recent games in the dashboard payload. Keep the history in SQLite."""
    columns = ["game_id", "entries"]
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='live_analysis'").fetchone() is None:
        return pd.DataFrame(columns=columns)
    cutoff = (pd.Timestamp(now) - pd.Timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")
    games = {}
    for game_id, captured, phase, raw in conn.execute(
        "SELECT game_id, captured_at, phase, snapshot FROM live_analysis WHERE captured_at>=? ORDER BY captured_at, phase",
        (cutoff,),
    ):
        games.setdefault(game_id, []).append(json.loads(raw) | {"at": captured, "phase": phase})
    return pd.DataFrame(games.items(), columns=columns)
