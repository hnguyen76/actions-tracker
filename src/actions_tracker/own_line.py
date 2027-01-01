"""🧪 Line mình: the tracker's own spread, total and fair moneyline for every scheduled game (owner 2027-01-01).

Tracked only, never a bet. A book builds a line from its own team ratings carried from week to week, a home edge and
news (CLAUDE.md, "What the line is made of"). This module does the same from public numbers:
- market ratings: each team's strength fitted to the season's earlier DraftKings closing lines (newer lines count more),
- result ratings: the same fit on the final margins and points,
- ESPN's matchup-predictor win % turned into points,
blended with weights fitted to the closing line, the most accurate number there is. The moneyline is the blended margin
turned into a win chance, without the book's margin.

Back-test (2,913 games of two seasons; weights fitted on the first half of the dates, tested on the second half,
NFL / NCAAF / NBA): spread 1.7 / 2.6 / 2.3 points from the closing line and 9.2 / 12.5 / 11.4 from the final margin (the
closing line: 8.9 / 12.1 / 11.1); total 2.4 / 2.4 / 3.5 from the close and 10.6 / 12.5 / 14.6 from the final points
(close: 10.0 / 12.1 / 14.2). Where this line and the close were 3+ points apart, this line's side went 7-14, 55-57 and
104-92 on spreads and 20-22, 48-49 and 178-175 on totals: a gap is not a signal. Every line is frozen before kickoff
in `own_lines` and graded against the result.
"""

import csv
import json
import math
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from actions_tracker import db, live
from actions_tracker.config import TZ
from actions_tracker.game_context import SUMMARY

SEED = "season_lines_seed.csv"       # the 2026 season up to the day this went live, read from ESPN in the research
HALF_LIFE = {"nfl": 35.0, "ncaaf": 35.0, "nba": 25.0}   # days after which an older game counts half
MIN_GAMES = 3                        # both teams need this many earlier games with a closing line
RIDGE_MARKET, RIDGE_RESULT = 0.3, 2.0
ESPN_SCALE = {"nfl": 6.5, "ncaaf": 7.7, "nba": 5.8}     # points per unit of log-odds, as on the page's ESPN projection
# Home margin = c + a * market + b * results (+ e * ESPN points) + h * (not a neutral site). Fitted to the close.
SPREAD = {
    "nfl": {"espn": (0.361, 0.305, 0.175, 0.573, -0.028), "plain": (0.448, 0.731, 0.39, -0.379)},
    "ncaaf": {"espn": (-0.043, 0.131, -0.055, 0.904, 0.341), "plain": (0.295, 0.724, 0.299, -5.52)},
    "nba": {"espn": (-0.277, 0.266, 0.006, 1.044, 0.288), "plain": (-0.448, 0.826, 0.257, 0.405)},
}
TOTAL = {"nfl": (-5.542, 0.842, 0.269), "ncaaf": (-10.025, 0.748, 0.423), "nba": (-12.011, 0.716, 0.33)}   # c + a * market + b * results
WIN_SCALE = {"nfl": 6.85, "ncaaf": 7.55, "nba": 7.95}   # P(home wins) = 1 / (1 + exp(-margin / scale))
LEAN_MIN = 3.0                       # this far from the closing line is graded as a lean (tracked only)
COLLECT_EVERY_H = 3.0
RECENT_DAYS = 14
COLLECT_DAYS, COLLECT_GAMES = 14, 80   # per league and run: a long gap is caught up over several runs
_EASTERN = ZoneInfo(TZ)

LINE_COLS = ["event_id", "league", "start_time", "et_date", "spread_home", "total", "p_home", "ml_home", "ml_away",
             "basis", "close_home", "close_total", "home_score", "away_score", "lean_spread", "result_spread",
             "lean_total", "result_total"]
SUMMARY_COLS = ["league", "games", "spread_error", "close_spread_error", "spread_gap", "total_error",
                "close_total_error", "total_gap", "spread_wins", "spread_losses", "spread_pushes", "total_wins",
                "total_losses", "total_pushes"]


def schema(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS season_lines(
        event_id TEXT PRIMARY KEY, league TEXT NOT NULL, season INTEGER, start_time TEXT NOT NULL,
        home_id TEXT NOT NULL, away_id TEXT NOT NULL, neutral INTEGER NOT NULL DEFAULT 0,
        home_score INTEGER NOT NULL, away_score INTEGER NOT NULL, close_home REAL, close_total REAL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS season_lines_league ON season_lines(league, season)")
    conn.execute("""CREATE TABLE IF NOT EXISTS own_lines(
        event_id TEXT PRIMARY KEY, league TEXT NOT NULL, start_time TEXT NOT NULL, computed_at TEXT NOT NULL,
        spread_home REAL NOT NULL, total REAL, p_home REAL NOT NULL, basis TEXT NOT NULL)""")


def _instant(value) -> datetime:
    stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _day(value) -> int:
    """ET calendar day as an ordinal: games of one slate share a day and never feed each other's ratings."""
    return _instant(value).astimezone(_EASTERN).date().toordinal()


def _number(text) -> float | None:
    """ESPN writes lines as '-6.5', 'o44.5', 'PK'."""
    if isinstance(text, (int, float)):
        return float(text) if math.isfinite(text) else None
    text = str(text or "").strip().upper()
    if text in ("PK", "EVEN", "PICK"):
        return 0.0
    digits = "".join(ch for ch in text if ch in "0123456789.+-")
    try:
        return float(digits)
    except ValueError:
        return None


# ---------------------------------------------------------------------------------------------- the model

def _fit(rows: list[tuple], day: int, half_life: float, ridge: float, total: bool) -> tuple[dict, float]:
    """Ridge team ratings from (day, home, away, neutral, value): value = home - away + edge, or home + away + mean."""
    teams = sorted({team for row in rows for team in row[1:3]})
    index = {team: i for i, team in enumerate(teams)}
    n = len(teams)
    design = np.zeros((len(rows), n + 1))
    value = np.array([row[4] for row in rows], dtype=float)
    weight = np.array([0.5 ** ((day - row[0]) / half_life) for row in rows])
    for k, (_, home, away, neutral, _) in enumerate(rows):
        design[k, index[home]] = 1.0
        design[k, index[away]] = 1.0 if total else -1.0
        design[k, n] = 1.0 if total or not neutral else 0.0
    penalty = np.eye(n + 1) * ridge
    penalty[n, n] = 1e-9
    solved = np.linalg.lstsq(design.T @ (design * weight[:, None]) + penalty, design.T @ (weight * value), rcond=None)[0]
    return {team: float(solved[i]) for team, i in index.items()}, float(solved[n])


class Ratings:
    """Team ratings of one league on one day, from the season's games before that day."""

    def __init__(self, league: str, games: list[dict], day: int):
        self.league = league
        prior = [g for g in games if g["day"] < day]
        half = HALF_LIFE[league]
        lined = [g for g in prior if g["close_home"] is not None]
        totals = [g for g in prior if g["close_total"] is not None]
        row = lambda g, value: (g["day"], g["home_id"], g["away_id"], bool(g["neutral"]), value)  # noqa: E731
        self.lined = {}
        for g in lined:
            for side in ("home_id", "away_id"):
                self.lined[g[side]] = self.lined.get(g[side], 0) + 1
        self.market = _fit([row(g, -g["close_home"]) for g in lined], day, half, RIDGE_MARKET, False) if lined else None
        self.results = _fit([row(g, g["home_score"] - g["away_score"]) for g in prior], day, half * 2, RIDGE_RESULT,
                            False) if prior else None
        self.market_total = _fit([row(g, g["close_total"]) for g in totals], day, half, RIDGE_MARKET, True) if totals else None
        self.result_total = _fit([row(g, g["home_score"] + g["away_score"]) for g in prior], day, half * 2,
                                 RIDGE_RESULT, True) if prior else None

    def parts(self, home: str, away: str, neutral: bool) -> dict | None:
        """The ingredients for one game, or None until both teams have enough earlier lines."""
        if min(self.lined.get(home, 0), self.lined.get(away, 0)) < MIN_GAMES:
            return None
        def margin(fit):
            teams, edge = fit
            return teams[home] - teams[away] + (0.0 if neutral else edge)
        def points(fit):
            teams, mean = fit
            return teams[home] + teams[away] + mean if home in teams and away in teams else None
        return {"market": margin(self.market), "results": margin(self.results),
                "market_total": points(self.market_total) if self.market_total else None,
                "result_total": points(self.result_total), "home": 0.0 if neutral else 1.0}


def espn_points(league: str, home_pct) -> float | None:
    try:
        p = float(home_pct)
    except (TypeError, ValueError):
        return None
    if not 0 < p < 1:
        return None
    p = min(0.995, max(0.005, p))
    return ESPN_SCALE[league] * math.log(p / (1 - p))


def win_chance(league: str, margin: float) -> float:
    return 1.0 / (1.0 + math.exp(-margin / WIN_SCALE[league]))


def american(p: float) -> int | None:
    """Fair American odds for a win chance (no margin), rounded to 5."""
    if not 0.0 < p < 1.0:
        return None
    odds = -100 * p / (1 - p) if p >= 0.5 else 100 * (1 - p) / p
    return int(round(max(-9995.0, min(9995.0, odds)) / 5.0) * 5) if abs(odds) >= 100 else (-100 if p >= 0.5 else 100)


def fair(league: str, parts: dict | None, espn_home=None) -> dict | None:
    """Own line from the ingredients: home spread (negative = home favored), total, home win chance."""
    if parts is None:
        return None
    espn = espn_points(league, espn_home)
    if espn is None:
        c, a, b, h = SPREAD[league]["plain"]
        margin, basis = c + a * parts["market"] + b * parts["results"] + h * parts["home"], "ratings"
    else:
        c, a, b, e, h = SPREAD[league]["espn"]
        margin, basis = c + a * parts["market"] + b * parts["results"] + e * espn + h * parts["home"], "espn"
    total = None
    if parts["market_total"] is not None and parts["result_total"] is not None:
        c, a, b = TOTAL[league]
        total = c + a * parts["market_total"] + b * parts["result_total"]
    return {"spread_home": -margin, "total": total, "p_home": win_chance(league, margin), "basis": basis}


# ------------------------------------------------------------------------------------------- season games

def load_games(conn: sqlite3.Connection, league: str, season=None) -> list[dict]:
    if season is None:
        season = conn.execute("SELECT max(season) FROM season_lines WHERE league=?", (league,)).fetchone()[0]
    rows = conn.execute("""SELECT event_id, start_time, home_id, away_id, neutral, home_score, away_score, close_home,
                           close_total FROM season_lines WHERE league=? AND season=?""", (league, season))
    names = ("event_id", "start_time", "home_id", "away_id", "neutral", "home_score", "away_score", "close_home", "close_total")
    games = [dict(zip(names, row)) for row in rows]
    for g in games:
        g["day"] = _day(g["start_time"])
    return games


def load_seed(conn: sqlite3.Connection, path: Path) -> int:
    """First run: the season so far, so the phone does not have to read 1,700 game pages."""
    schema(conn)
    if not path.exists() or conn.execute("SELECT 1 FROM season_lines LIMIT 1").fetchone():
        return 0
    with path.open(newline="", encoding="utf-8") as handle:
        rows = [(r["event_id"], r["league"], int(r["season"]), r["start_time"], r["home_id"], r["away_id"],
                 int(r["neutral"]), int(r["home_score"]), int(r["away_score"]), _number(r["close_home"]) if r["close_home"] else None,
                 _number(r["close_total"]) if r["close_total"] else None) for r in csv.DictReader(handle)]
    with conn:
        conn.executemany("INSERT OR IGNORE INTO season_lines VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def parse_close(summary: dict) -> tuple[float | None, float | None]:
    """DraftKings closing home spread and total from an ESPN game summary."""
    books = summary.get("pickcenter") or []
    book = next((b for b in books if (b.get("provider") or {}).get("name") == "DraftKings"), None) or (books[0] if books else {})
    spread, total = book.get("pointSpread") or {}, book.get("total") or {}
    home = _number(((spread.get("home") or {}).get("close") or {}).get("line"))
    points = _number(((total.get("over") or {}).get("close") or {}).get("line"))
    if home is None and book.get("spread") is not None:
        home = _number(book["spread"])
    if points is None and book.get("overUnder") is not None:
        points = _number(book["overUnder"])
    return home, (points if points and points > 0 else None)


def parse_final(event: dict, league: str) -> dict | None:
    """A finished regular-season or playoff game from an ESPN scoreboard event."""
    comp = (event.get("competitions") or [{}])[0]
    status = ((event.get("status") or comp.get("status") or {}).get("type") or {})
    sides = {c.get("homeAway"): c for c in comp.get("competitors") or []}
    season = event.get("season") or {}
    if not status.get("completed") or season.get("type") == 1 or set(sides) != {"home", "away"}:
        return None
    try:
        year = int(season["year"]) - (1 if league == "nba" else 0)
        return {"event_id": str(event["id"]), "league": league, "season": year,
                "start_time": _instant(event.get("date") or comp["date"]).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                "home_id": str(sides["home"]["team"]["id"]), "away_id": str(sides["away"]["team"]["id"]),
                "neutral": int(bool(comp.get("neutralSite"))), "home_score": int(sides["home"]["score"]),
                "away_score": int(sides["away"]["score"])}
    except (KeyError, TypeError, ValueError):
        return None


def collect(conn: sqlite3.Connection, now: str, get=requests.get, force: bool = False) -> int:
    """Add the games finished since the newest stored one, each with its closing line."""
    schema(conn)
    key = "season_lines_checked"
    last = db.get_meta(conn, key)
    if not force and last and _instant(now) - _instant(last) < timedelta(hours=COLLECT_EVERY_H):
        return 0
    today = _instant(now).astimezone(_EASTERN).date()
    added = 0
    for league in ("nfl", "ncaaf", "nba"):
        newest = conn.execute("SELECT max(start_time) FROM season_lines WHERE league=?", (league,)).fetchone()[0]
        if not newest:
            continue
        first = _instant(newest).astimezone(_EASTERN).date() - timedelta(days=1)   # a game missed the run before
        days = [first + timedelta(days=i) for i in range(min((today - first).days + 1, COLLECT_DAYS))]
        budget = COLLECT_GAMES
        for target in days:
            body = live._fetch_json(get, live.ESPN[league].format(d=target.strftime("%Y%m%d")), timeout=8)
            for event in (body or {}).get("events") or []:
                game = parse_final(event, league)
                if not game or budget <= 0 or conn.execute("SELECT 1 FROM season_lines WHERE event_id=?",
                                                           (game["event_id"],)).fetchone():
                    continue
                budget -= 1
                summary = live._fetch_json(get, f"{SUMMARY[league]}?event={game['event_id']}", timeout=8)
                if not isinstance(summary, dict):
                    continue            # read again on the next run
                game["close_home"], game["close_total"] = parse_close(summary)
                conn.execute("""INSERT OR IGNORE INTO season_lines(event_id, league, season, start_time, home_id, away_id,
                                neutral, home_score, away_score, close_home, close_total)
                                VALUES (:event_id,:league,:season,:start_time,:home_id,:away_id,:neutral,:home_score,
                                        :away_score,:close_home,:close_total)""", game)
                added += 1
    db.set_meta(conn, key, now)
    conn.commit()
    return added


# ------------------------------------------------------------------------------- freeze before kickoff, grade

def _espn_home(conn: sqlite3.Connection, ids: list) -> float | None:
    marks = ",".join("?" for _ in ids)
    try:
        row = conn.execute(f"""SELECT technique_json FROM game_context WHERE game_id IN ({marks})
                               ORDER BY julianday(updated_at) DESC LIMIT 1""", ids).fetchone()
        pct = {t.get("side"): t.get("espn_win_pct") for t in json.loads(row[0] or "[]")} if row else {}
        home, away = float(pct["home"]), float(pct["away"])
    except (sqlite3.Error, KeyError, TypeError, ValueError):
        return None
    return home / (home + away) if home > 0 and away > 0 else None


def sync(conn: sqlite3.Connection, now: str) -> int:
    """Write the own line of every scheduled game that has not started. A started game keeps its last line."""
    from actions_tracker.daily_schedule import schedule_games
    schema(conn)
    clock = _instant(now)
    fixtures = [g for g in schedule_games(conn, now) if g.get("espn_event_id") and g.get("home_id") and g.get("away_id")
                and g.get("status") == "scheduled" and _instant(g["start_time"]) > clock]
    games, ratings, written = {}, {}, 0
    for g in fixtures:
        league, day = g["league"], _day(g["start_time"])
        if league not in games:
            games[league] = load_games(conn, league)
        if (league, day) not in ratings:
            ratings[league, day] = Ratings(league, games[league], day) if games[league] else None
        model = ratings[league, day]
        if model is None:
            continue
        ids = [i for i in (g.get("game_id"), g.get("schedule_id")) if i]
        line = fair(league, model.parts(str(g["home_id"]), str(g["away_id"]), bool((g.get("venue") or {}).get("neutral_site"))),
                    _espn_home(conn, ids))
        if line is None:
            continue
        conn.execute("""INSERT INTO own_lines(event_id, league, start_time, computed_at, spread_home, total, p_home, basis)
                        VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(event_id) DO UPDATE SET start_time=excluded.start_time,
                        computed_at=excluded.computed_at, spread_home=excluded.spread_home, total=excluded.total,
                        p_home=excluded.p_home, basis=excluded.basis""",
                     (str(g["espn_event_id"]), league, g["start_time"], now, round(line["spread_home"], 2),
                      None if line["total"] is None else round(line["total"], 2), round(line["p_home"], 4), line["basis"]))
        written += 1
    conn.commit()
    return written


def update(conn: sqlite3.Connection, now: str, seed: Path | None = None, get=requests.get) -> dict:
    """The collection run's step: season games, then the lines of the games still to be played."""
    seeded = load_seed(conn, seed) if seed is not None else 0
    return {"seeded": seeded, "finals": collect(conn, now, get=get) if get is not None else 0, "lines": sync(conn, now)}


def _graded(side: str | None, edge: float) -> str | None:
    if side is None:
        return None
    return "push" if edge == 0 else "win" if edge > 0 else "loss"


def lines_table(conn: sqlite3.Connection) -> pd.DataFrame:
    """Every frozen line; finished games carry the closing line, the score and the graded lean."""
    try:
        rows = conn.execute("""SELECT o.event_id, o.league, o.start_time, o.spread_home, o.total, o.p_home, o.basis,
                               s.close_home, s.close_total, s.home_score, s.away_score
                               FROM own_lines o LEFT JOIN season_lines s ON s.event_id=o.event_id
                               ORDER BY o.start_time, o.event_id""").fetchall()
    except sqlite3.Error:
        return pd.DataFrame(columns=LINE_COLS)
    out = []
    for event_id, league, start, spread, total, p_home, basis, close_home, close_total, home_score, away_score in rows:
        row = {"event_id": event_id, "league": league, "start_time": start,
               "et_date": _instant(start).astimezone(_EASTERN).date().isoformat(), "spread_home": spread, "total": total,
               "p_home": p_home, "ml_home": american(p_home), "ml_away": american(1 - p_home), "basis": basis,
               "close_home": close_home, "close_total": close_total, "home_score": home_score, "away_score": away_score,
               "lean_spread": None, "result_spread": None, "lean_total": None, "result_total": None}
        if home_score is not None and close_home is not None and abs(spread - close_home) >= LEAN_MIN:
            row["lean_spread"] = "home" if spread < close_home else "away"       # my number likes that side more
            edge = home_score - away_score + close_home
            row["result_spread"] = _graded(row["lean_spread"], edge if row["lean_spread"] == "home" else -edge)
        if home_score is not None and total is not None and close_total is not None and abs(total - close_total) >= LEAN_MIN:
            row["lean_total"] = "over" if total > close_total else "under"
            edge = home_score + away_score - close_total
            row["result_total"] = _graded(row["lean_total"], edge if row["lean_total"] == "over" else -edge)
        out.append(row)
    return pd.DataFrame(out, columns=LINE_COLS)


def summary_table(lines: pd.DataFrame) -> pd.DataFrame:
    """Per league: mean error of this line and of the closing line against the score, and the graded leans."""
    done = lines[lines["home_score"].notna()] if len(lines) else lines
    out = []
    for league, part in [("ALL", done), *done.groupby("league")] if len(done) else []:
        margin, points = part["home_score"] - part["away_score"], part["home_score"] + part["away_score"]
        lined, totals = part[part["close_home"].notna()], part[part["close_total"].notna() & part["total"].notna()]
        mean = lambda series: None if series.empty else round(float(series.abs().mean()), 2)  # noqa: E731
        count = lambda key, result: int((part[key] == result).sum())  # noqa: E731
        out.append({"league": league, "games": int(len(part)),
                    "spread_error": mean(margin + part["spread_home"]),
                    "close_spread_error": mean((margin + lined["close_home"]).dropna()),
                    "spread_gap": mean(lined["spread_home"] - lined["close_home"]),
                    "total_error": mean((points - part["total"]).dropna()),
                    "close_total_error": mean((points - totals["close_total"]).dropna()),
                    "total_gap": mean(totals["total"] - totals["close_total"]),
                    **{f"{market}_{name}": count(f"result_{market}", result) for market in ("spread", "total")
                       for name, result in (("wins", "win"), ("losses", "loss"), ("pushes", "push"))}})
    return pd.DataFrame(out, columns=SUMMARY_COLS)


def tables(conn: sqlite3.Connection) -> dict:
    """The record counts every graded line; the page only needs the lines of the last two weeks."""
    lines = lines_table(conn)
    recent = lines
    if len(lines):
        floor = (_instant(lines["start_time"].max()) - timedelta(days=RECENT_DAYS)).strftime("%Y-%m-%d")
        recent = lines[lines["start_time"] >= floor].reset_index(drop=True)
    return {"Own_Lines": recent, "Own_Line_Summary": summary_table(lines)}
