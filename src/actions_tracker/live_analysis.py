"""Public analysis checkpoints collected by the existing live-score job."""

import json
import math
import re

import pandas as pd
import requests

SPORTS = {"nfl": "football/nfl", "ncaaf": "football/college-football", "nba": "basketball/nba"}
SUMMARY = "https://site.api.espn.com/apis/site/v2/sports/{sport}/summary"
SCHEMA = """CREATE TABLE IF NOT EXISTS live_analysis (
    game_id INTEGER NOT NULL,
    captured_at TEXT NOT NULL,
    phase TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    PRIMARY KEY (game_id, captured_at, phase)
)"""
FOOTBALL_METRICS = {
    "totalYards": "yards",
    "totalOffensivePlays": "plays",
    "rushingYards": "rush",
    "totalDrives": "drives",
    "turnovers": "turnovers",
    "thirdDownEff": "third",
    "sacksYardsLost": "sacks",
}
NBA_METRICS = {
    "fieldGoalPct": "fg_pct",
    "threePointFieldGoalPct": "three_pct",
    "totalRebounds": "rebounds",
    "offensiveRebounds": "offensive_rebounds",
    "assists": "assists",
    "totalTurnovers": "turnovers",
    "pointsInPaint": "paint",
}


# More of the team box score, the same keys and kinds as the browser (live-scores.js LIVE_STATS):
# "int", "num" (decimal), "pair" ("4-9" or "15/22" -> [4, 9]), "time" ("31:12").
FOOTBALL_EXTRA = {
    "firstDowns": ("first_downs", "int"), "fourthDownEff": ("fourth", "pair"), "redZoneAttempts": ("red_zone", "pair"),
    "yardsPerPlay": ("yards_per_play", "num"), "netPassingYards": ("pass", "int"),
    "completionAttempts": ("completions", "pair"), "rushingAttempts": ("rush_attempts", "int"),
    "yardsPerRushAttempt": ("yards_per_rush", "num"), "totalPenaltiesYards": ("penalties", "pair"),
    "possessionTime": ("possession", "time"),
}
NBA_EXTRA = {
    "freeThrowsMade-freeThrowsAttempted": ("ft", "pair"), "steals": ("steals", "int"), "blocks": ("blocks", "int"),
    "fastBreakPoints": ("fast_break", "int"), "turnoverPoints": ("points_off_turnovers", "int"),
    "largestLead": ("largest_lead", "int"), "fouls": ("fouls", "int"),
}


def _typed(kind, raw):
    text = str(raw if raw is not None else "").strip()
    pair = re.fullmatch(r"(\d{1,4})\s*[-/]\s*(\d{1,4})", text)
    if kind == "pair":
        return [int(pair.group(1)), int(pair.group(2))] if pair else None
    if kind == "int":
        return _integer(text)
    if kind == "num":
        return float(text) if re.fullmatch(r"-?\d{1,4}(\.\d{1,3})?", text) else None
    if kind == "time":
        return text if re.fullmatch(r"\d{1,2}:\d{2}", text) else None
    return None


def _extra(raw, spec):
    return {key: value for name, (key, kind) in spec.items() if (value := _typed(kind, raw.get(name))) is not None}


def _integer(value):
    return int(value) if re.fullmatch(r"-?\d{1,6}", str(value)) else None


def _passing_line(groups, team_id):
    for box in groups:
        if str((box.get("team") or {}).get("id")) != team_id:
            continue
        for group in box.get("statistics", []):
            if group.get("name") != "passing" or "completions/passingAttempts" not in group.get("keys", []):
                continue
            index = group["keys"].index("completions/passingAttempts")
            sacks_index = group["keys"].index("sacks-sackYardsLost") if "sacks-sackYardsLost" in group["keys"] else None
            passing = []
            for row in group.get("athletes", []):
                name = (row.get("athlete") or {}).get("displayName")
                stats = row.get("stats") or []
                mark = re.fullmatch(r"(\d{1,3})/(\d{1,3})", str(stats[index])) if index < len(stats) else None
                if isinstance(name, str) and name and mark:
                    sacks = _integer(str(stats[sacks_index]).split("-", 1)[0]) if sacks_index is not None and sacks_index < len(stats) else None
                    passing.append({"name": name[:60], "made": int(mark[1]), "attempts": int(mark[2]), "sacks": sacks})
            if passing:
                return max(passing, key=lambda row: row["attempts"])
    return None


def _touchdown_runs(drives):
    runs = []
    for drive in drives:
        for play in drive.get("plays", []):
            if play.get("scoringPlay") is True and (play.get("type") or {}).get("text") == "Rushing Touchdown":
                distance = _integer(play.get("statYardage"))
                if distance is not None and distance > 0:
                    runs.append(distance)
    return runs[-2:]


def _box_score(body, event, league="nfl"):
    competitions = (body.get("header") or {}).get("competitions") or []
    competition = competitions[0] if competitions else {}
    opponents = {row.get("homeAway"): row for row in competition.get("competitors", [])}
    box_score = body.get("boxscore") or {}
    match_stats = {
        str(row["team"]["id"]): {stat.get("name"): stat.get("displayValue") for stat in row.get("statistics", [])}
        for row in box_score.get("teams", [])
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
        if league == "nba":
            numbers = {key: _integer(raw.get(name)) for name, key in NBA_METRICS.items()}
            for key, name in (("fg", "fieldGoalsMade-fieldGoalsAttempted"),
                              ("three", "threePointFieldGoalsMade-threePointFieldGoalsAttempted")):
                made = re.fullmatch(r"(\d{1,3})-(\d{1,3})", str(raw.get(name)))
                numbers[key] = [int(value) for value in made.groups()] if made else None
            teams[side] = numbers | _extra(raw, NBA_EXTRA)
            continue
        numbers = {key: _integer(str(raw.get(name)).split("-", 1)[0] if key == "sacks" else raw.get(name))
                   for name, key in FOOTBALL_METRICS.items() if key != "third"}
        third = re.fullmatch(r"(\d{1,3})-(\d{1,3})", str(raw.get("thirdDownEff")))
        numbers["third"] = [int(value) for value in third.groups()] if third else None
        touchdown_drives = [
            drive for drive in drives
            if str((drive.get("team") or {}).get("id")) == str(opponent.get("id"))
            and drive.get("result") == "TD"
        ][-2:]
        numbers["td_drives"] = [yards for drive in touchdown_drives if (yards := _integer(drive.get("yards"))) is not None]
        numbers["td_runs"] = _touchdown_runs(touchdown_drives)
        numbers["passing"] = _passing_line(box_score.get("players", []), str(opponent.get("id")))
        teams[side] = numbers | _extra(raw, FOOTBALL_EXTRA)
    return teams if any(value is not None for team in teams.values()
                        for key, value in team.items() if key not in ("td_drives", "td_runs")) else None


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


_SCORE_TYPES = {"Rushing Touchdown": "rush_td", "Passing Touchdown": "pass_td", "Field Goal Good": "fg"}
_EMPTY_DRIVES = {"MISSED FG": "miss", "INT": "int", "INTERCEPTION": "int",
                 "FUMBLE": "fumble", "LOST FUMBLE": "fumble", "DOWNS": "downs"}


def _time_in_period(clock):
    match = re.fullmatch(r"(\d{1,2}):(\d{2})(?:\.\d+)?", str(clock))
    return int(match[1]) * 60 + int(match[2]) if match else None


def _football_events(body, score):
    competition = body["header"]["competitions"][0]
    sides = {str(row.get("id")): row.get("homeAway") for row in competition["competitors"]}
    events = []
    for play in body.get("scoringPlays") or []:
        points = [_integer(play.get(key)) for key in ("awayScore", "homeScore")]
        if any(value is None or not 0 <= value <= limit for value, limit in zip(points, score)):
            continue
        kind = _SCORE_TYPES.get((play.get("type") or {}).get("text"), "score")
        side = sides.get(str((play.get("team") or {}).get("id")))
        period = _integer((play.get("period") or {}).get("number"))
        clock = (play.get("clock") or {}).get("displayValue")
        if not period or _time_in_period(clock) is None:
            continue
        event = {"kind": kind, "side": side, "period": period, "clock": clock, "score": points}
        detail = re.match(r"^(.{1,60}?) (\d{1,3}) (?:Yd|Yard)", str(play.get("text") or ""))
        if detail and kind in _SCORE_TYPES.values():
            event.update(player=detail[1], yards=int(detail[2]))
            passer = re.search(r"\bpass from ([^()]{1,60})(?:\(|$)", str(play.get("text") or ""), re.I)
            if kind == "pass_td" and passer:
                event["passer"] = passer[1].strip()
        events.append(event)
    if score != [0, 0] and (not events or events[-1]["score"] != score):
        return []
    for drive in (body.get("drives") or {}).get("previous", []):
        kind = _EMPTY_DRIVES.get(drive.get("result"))
        side = sides.get(str((drive.get("team") or {}).get("id")))
        end = drive.get("end") or {}
        period = _integer((end.get("period") or {}).get("number"))
        clock = (end.get("clock") or {}).get("displayValue")
        if not kind or side not in ("home", "away") or not period or _time_in_period(clock) is None:
            continue
        events.append({"kind": kind, "side": side, "period": period, "clock": clock,
                       "yards": _integer(drive.get("yards"))})
    return sorted(events, key=lambda event: (event["period"], -_time_in_period(event["clock"])))


def _basketball_periods(body, score):
    competition = body["header"]["competitions"][0]
    sides = {row.get("homeAway"): [_integer(item.get("displayValue")) for item in (row.get("linescores") or [])]
             for row in competition["competitors"]}
    away, home = sides.get("away", []), sides.get("home", [])
    if not away or len(away) != len(home) or None in away + home or [sum(away), sum(home)] != score:
        return []
    return [list(pair) for pair in zip(away, home)]


def _basketball_runs(body, score):
    """Largest uninterrupted scoring run in each quarter."""
    points = [0, 0]
    last_side, last_period, streak = None, None, 0
    runs = {}
    for play in body.get("plays") or []:
        if play.get("scoringPlay") is not True:
            continue
        current = [_integer(play.get(key)) for key in ("awayScore", "homeScore")]
        period = _integer((play.get("period") or {}).get("number"))
        if not period or any(value is None or not before <= value <= limit
                             for value, before, limit in zip(current, points, score)):
            continue
        delta = [value - before for value, before in zip(current, points)]
        points = current
        if not any(delta):
            continue
        if min(delta) > 0 or max(delta) > 4:
            last_side, last_period, streak = None, None, 0
            continue
        side = "away" if delta[0] else "home"
        streak = streak + max(delta) if (side, period) == (last_side, last_period) else max(delta)
        last_side, last_period = side, period
        if streak >= 7 and streak > runs.get(str(period), {}).get("points", 0):
            runs[str(period)] = {"side": side, "points": streak}
    return runs if points == score else {}


def _spread(conn, game_id):
    row = conn.execute(
        "SELECT line FROM closing_lines WHERE game_id=? AND market='spread' AND side='home'",
        (game_id,),
    ).fetchone()
    return row[0] if row and row[0] is not None and math.isfinite(row[0]) else None


def collect(conn, scored, verified, games, now, get, league="nfl"):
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
        stats, flow, timeline, runs = None, None, [], {}
        try:
            response = get(SUMMARY.format(sport=SPORTS[league]), params={"event": event["event_id"]}, timeout=5,
                           headers={"User-Agent": "actions-tracker/1.0"})
            if response.status_code == 200:
                body = response.json()
                stats = _box_score(body, event, league)
                if stats is not None:
                    flow = _scoring_flow(body, score)
                    timeline = _basketball_periods(body, score) if league == "nba" else _football_events(body, score)
                    if league == "nba" and timeline:
                        runs = _basketball_runs(body, score)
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
        if timeline:
            snapshot["timeline"] = timeline
        if runs:
            snapshot["runs"] = runs
        conn.execute("INSERT OR IGNORE INTO live_analysis VALUES (?, ?, ?, ?)",
                     (game_id, now, phase, json.dumps(snapshot, separators=(",", ":"), allow_nan=False)))
    conn.commit()


def table(conn, now=None):
    """Group saved snapshots by game for current and archived views."""
    columns = ["game_id", "entries"]
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name='live_analysis'").fetchone() is None:
        return pd.DataFrame(columns=columns)
    cutoff = (pd.Timestamp(now) - pd.Timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S") if now else ""
    games = {}
    for game_id, captured, phase, raw in conn.execute(
        "SELECT game_id, captured_at, phase, snapshot FROM live_analysis WHERE captured_at>=? ORDER BY captured_at, phase",
        (cutoff,),
    ):
        games.setdefault(game_id, []).append(json.loads(raw) | {"at": captured, "phase": phase})
    return pd.DataFrame(games.items(), columns=columns)
