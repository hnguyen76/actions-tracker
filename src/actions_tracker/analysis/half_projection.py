"""Tracked-only second-half forecast for NFL/NCAAF, shown in the live score box from halftime (owner, 2026-12-29).

Each team's 2H points start from the pregame closing line: the full-game line less the pregame 1H line (without a
1H line: 50% of the total, 42% of the spread, the NFL average split). They are then adjusted for the first-half
workload: a team that ran many plays scores a little less after the break, a team whose defense had to face many
plays scores a little more. Play counts are compared with the league's average per half.

Back-test before it went live (73 finished NFL/NCAAF games, 146 team halves, leave-one-game-out):
- pregame closing line split into halves: mean error 5.08 points per team half;
- adding first-half yards against season averages: no gain (best weight 0), so yards are not used;
- adding the play-count terms below: 5.03, within noise;
- season averages instead of the line: 5.41; "2H = 1H points": 7.97.
Against the book's halftime 2H line (77 NFL games) no version had an edge: book 7.01 vs 7.04 mean total error;
leaning 1.5+ points off the line went 13-11 on totals and 20-22 on spreads. So this is never a bet: rows are
graded only to keep measuring it (owner: judge after 100 graded leans).
"""

import sqlite3

import pandas as pd

from actions_tracker.config import TZ

PLAY_AVG = {"nfl": 30.5, "ncaaf": 33.0}    # offensive plays per team per half, back-test games
OWN_PLAYS = -0.15     # per +100% own 1H plays: the team's 2H points change by this share
DEF_PLAYS = 0.30      # per +100% plays its defense faced in the 1H
PLAY_CAP = 0.4        # play counts beyond ±40% of the average count as ±40%
TOTAL_2H_SHARE, SPREAD_2H_SHARE = 0.50, 0.42
LEAN_MIN = 1.5        # forecast this far off the 2H line is recorded as a lean (tracked only)

COLS = ["game_id", "league", "start_time", "et_date", "match", "away_abbr", "home_abbr", "away_plays_1h",
        "home_plays_1h", "pre_spread_home", "pre_total", "base_away", "base_home", "away_2h", "home_2h",
        "total_2h", "spread_home_2h", "line_total", "line_spread_home", "edge_total", "edge_spread",
        "lean_total", "lean_spread", "actual_total_2h", "actual_margin_2h", "result_total", "result_spread"]


def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(number) else number


def project(league: str, pre_spread_home, pre_total, first_spread_home, first_total, away_plays, home_plays) -> dict | None:
    """2H points of both teams. pre_*: full-game closing lines (home spread, total); first_*: pregame 1H lines."""
    pre_spread_home, pre_total = _num(pre_spread_home), _num(pre_total)
    first_spread_home, first_total = _num(first_spread_home), _num(first_total)
    away_plays, home_plays = _num(away_plays), _num(home_plays)
    if league not in PLAY_AVG or pre_spread_home is None or pre_total is None or not pre_total > 0:
        return None
    total = pre_total - first_total if first_total is not None and 0 < first_total < pre_total else pre_total * TOTAL_2H_SHARE
    spread = (pre_spread_home - first_spread_home if first_spread_home is not None
              else pre_spread_home * SPREAD_2H_SHARE)                      # the home team's 2H spread
    base_home, base_away = (total - spread) / 2, (total + spread) / 2
    out = {"base_away": base_away, "base_home": base_home}
    if away_plays is None or home_plays is None or away_plays <= 0 or home_plays <= 0:
        out.update(away_2h=base_away, home_2h=base_home)
    else:
        load = lambda plays: max(-PLAY_CAP, min(PLAY_CAP, plays / PLAY_AVG[league] - 1))  # noqa: E731
        out["away_2h"] = base_away * (1 + OWN_PLAYS * load(away_plays)) * (1 + DEF_PLAYS * load(home_plays))
        out["home_2h"] = base_home * (1 + OWN_PLAYS * load(home_plays)) * (1 + DEF_PLAYS * load(away_plays))
    out["total_2h"] = out["away_2h"] + out["home_2h"]
    out["spread_home_2h"] = out["away_2h"] - out["home_2h"]
    return {k: round(v, 2) for k, v in out.items()}


def _closing(conn: sqlite3.Connection, game_id: int, start: str, market: str, side: str) -> float | None:
    row = conn.execute("SELECT line FROM line_snapshots WHERE game_id = ? AND market = ? AND side = ? AND line IS NOT NULL "
                       "AND captured_at <= ? ORDER BY captured_at DESC LIMIT 1", (game_id, market, side, start)).fetchone()
    return _num(row[0]) if row else None


def _grade(diff: float, side: int) -> str:
    return "win" if diff * side > 0 else "loss" if diff * side < 0 else "push"


def half_projection_table(conn: sqlite3.Connection) -> pd.DataFrame:
    """One row per NFL/NCAAF game with a halftime snapshot: forecast, 2H line, lean and (after the final) result."""
    has = lambda name: conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()  # noqa: E731
    if not has("second_half_snapshots") or not has("line_snapshots"):
        return pd.DataFrame(columns=COLS)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(second_half_snapshots)")}
    plays = "s.away_plays_1h, s.home_plays_1h" if "away_plays_1h" in columns else "NULL, NULL"
    rows = []
    for (game_id, league, start, away, home, status, away_final, home_final, away_1h, home_1h, first_spread_home,
         first_total, second_spread_home, second_total, away_plays, home_plays) in conn.execute(
            "SELECT g.id, g.league, g.start_time, g.away_abbr, g.home_abbr, g.status, g.away_score, g.home_score, "
            "s.away_score_1h, s.home_score_1h, s.first_spread_home, s.first_total, s.second_spread_home, s.second_total, "
            f"{plays} FROM second_half_snapshots s JOIN games g ON g.id = s.game_id "
            "WHERE g.league IN ('nfl', 'ncaaf') ORDER BY g.start_time DESC, g.id DESC"):
        pre_spread, pre_total = _closing(conn, game_id, start, "spread", "home"), _closing(conn, game_id, start, "total", "over")
        forecast = project(league, pre_spread, pre_total, first_spread_home, first_total, away_plays, home_plays)
        if forecast is None:
            continue
        line_total, line_spread = _num(second_total), _num(second_spread_home)
        edge_total = None if line_total is None else round(forecast["total_2h"] - line_total, 2)
        # > 0: the forecast likes the home team more than the 2H line does
        edge_spread = None if line_spread is None else round(line_spread - forecast["spread_home_2h"], 2)
        lean_total = None if edge_total is None or abs(edge_total) < LEAN_MIN else "over" if edge_total > 0 else "under"
        lean_spread = None if edge_spread is None or abs(edge_spread) < LEAN_MIN else "home" if edge_spread > 0 else "away"
        actual_total = actual_margin = result_total = result_spread = None
        if status == "complete" and None not in (away_final, home_final, away_1h, home_1h):
            away_2h, home_2h = away_final - away_1h, home_final - home_1h
            actual_total, actual_margin = away_2h + home_2h, home_2h - away_2h
            if lean_total:
                result_total = _grade(actual_total - line_total, 1 if lean_total == "over" else -1)
            if lean_spread:
                result_spread = _grade(actual_margin + line_spread, 1 if lean_spread == "home" else -1)
        rows.append({"game_id": game_id, "league": league, "start_time": start,
                     "et_date": pd.Timestamp(start).tz_convert(TZ).strftime("%Y-%m-%d"), "match": f"{away}@{home}",
                     "away_abbr": away, "home_abbr": home, "away_plays_1h": away_plays, "home_plays_1h": home_plays,
                     "pre_spread_home": pre_spread, "pre_total": pre_total, **forecast,
                     "line_total": line_total, "line_spread_home": line_spread, "edge_total": edge_total,
                     "edge_spread": edge_spread, "lean_total": lean_total, "lean_spread": lean_spread,
                     "actual_total_2h": actual_total, "actual_margin_2h": actual_margin,
                     "result_total": result_total, "result_spread": result_spread})
    return pd.DataFrame(rows, columns=COLS).astype(object)
