"""Context that helps judge the side being bet (free ESPN data, refreshed at most hourly per game).

- opening lines: ESPN lists the opening and the current DraftKings line; the opening one is kept here;
- rest: days since each team's previous game (ESPN game summary "lastFiveGames");
- key injuries: NFL/NCAAF passing, rushing and receiving leaders plus NBA points, assists and rebound leaders.
"""

import json
import math
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import pandas as pd
import requests

SUMMARY = {"nfl": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary",
           "ncaaf": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/summary",
           "nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary"}
DEPTH = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{team}/depthcharts"
REFRESH_H = 1.0
REQUEST_TIMEOUT = 6
MAX_WORKERS = 4
SUMMARY_BUDGET_S = 45
DEPTH_REFRESH_H = 24.0  # NFL depth charts are read at most once a day per team
INJURY_STATUSES = ("Out", "Doubtful", "Questionable", "Day-To-Day")  # current game-status report
CONTEXT_COLS = ["game_id", "home_rest_days", "away_rest_days", "home_qb", "away_qb",
                "home_key_injuries", "away_key_injuries", "updated_at"]
OPEN_COLS = ["game_id", "market", "side", "line", "odds"]
_KEY_LEADER_ROLES = {
    "rushingYards": "dẫn đầu rushing", "receivingYards": "dẫn đầu receiving",
    "sacks": "dẫn đầu sacks", "totalTackles": "dẫn đầu tackles",
    "points": "dẫn đầu ghi điểm", "avgPoints": "dẫn đầu ghi điểm", "pointsPerGame": "dẫn đầu ghi điểm",
    "assists": "dẫn đầu kiến tạo", "rebounds": "dẫn đầu rebound",
}


def schema(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS opening_lines(game_id INTEGER, market TEXT, side TEXT, line REAL,
        odds INTEGER, captured_at TEXT, PRIMARY KEY(game_id, market, side))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS game_context(game_id INTEGER PRIMARY KEY, home_rest_days REAL,
        away_rest_days REAL, home_qb TEXT, away_qb TEXT, home_key_injuries TEXT,
        away_key_injuries TEXT, updated_at TEXT)""")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(game_context)")}
    for name in ("home_key_injuries", "away_key_injuries", "technique_json"):
        if name not in cols:
            conn.execute(f"ALTER TABLE game_context ADD COLUMN {name} TEXT")
    conn.execute("""CREATE TABLE IF NOT EXISTS game_context_attempts(
        event_id TEXT PRIMARY KEY, attempted_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS depth_qb(league TEXT, team_id TEXT, qb TEXT, updated_at TEXT,
        PRIMARY KEY(league, team_id))""")


def _num(v):
    if v is None or v in ("", "OFF"):
        return None
    try:
        return float(str(v).lstrip("ou").replace("+", ""))
    except ValueError:
        return None


def parse_open(odds) -> list[dict]:
    """Opening spread / total from ESPN's odds block (DraftKings)."""
    if not odds:
        return []
    o = odds[0]
    out = []
    for market, block, sides in (("spread", o.get("pointSpread") or {}, ("home", "away")),
                                 ("total", o.get("total") or {}, ("over", "under"))):
        for side in sides:
            c = (block.get(side) or {}).get("open") or {}
            line = _num(c.get("line"))
            if line is not None:
                odds_v = _num(c.get("odds"))
                out.append({"market": market, "side": side, "line": line, "odds": None if odds_v is None else int(odds_v)})
    return out


def store_open(conn: sqlite3.Connection, rows: dict, now: str) -> None:
    """rows: {game_id: [parse_open(...) items]} - the opening line never changes, so it is written once."""
    schema(conn)
    conn.executemany("INSERT OR IGNORE INTO opening_lines VALUES (?,?,?,?,?,?)",
                     [(gid, x["market"], x["side"], x["line"], x["odds"], now) for gid, xs in rows.items() for x in xs])


def parse_summary(data: dict, kickoff: str) -> dict:
    comp = ((data.get("header") or {}).get("competitions") or [{}])[0]
    side_of = {str(c.get("team", {}).get("id")): c.get("homeAway") for c in comp.get("competitors", [])}
    out = {"home_rest_days": None, "away_rest_days": None, "home_qb": None, "away_qb": None,
           "home_team_id": None, "away_team_id": None, "home_passer": None, "away_passer": None,
           "home_qb_injuries": [], "away_qb_injuries": [], "home_injuries": [], "away_injuries": [],
           "home_key_players": [], "away_key_players": []}
    for tid, side in side_of.items():
        if side in ("home", "away"):
            out[f"{side}_team_id"] = tid
    for team in data.get("leaders") or []:  # before kickoff these are season leaders
        side = side_of.get(str((team.get("team") or {}).get("id")))
        for cat in team.get("leaders") or []:
            if not cat.get("leaders") or side not in ("home", "away"):
                continue
            athlete = cat["leaders"][0].get("athlete") or {}
            if cat.get("name") == "passingYards":
                out[f"{side}_passer"] = athlete.get("displayName")
            elif cat.get("name") in _KEY_LEADER_ROLES and athlete.get("displayName"):
                out[f"{side}_key_players"].append((athlete["displayName"], _KEY_LEADER_ROLES[cat["name"]]))
    start = pd.Timestamp(kickoff)
    for team in data.get("lastFiveGames") or []:
        side = side_of.get(str((team.get("team") or {}).get("id")))
        dates = [pd.Timestamp(ev["gameDate"]) for ev in team.get("events") or [] if ev.get("gameDate")]
        dates = [d for d in dates if d < start - pd.Timedelta(hours=6)]
        if side in ("home", "away") and dates:
            out[f"{side}_rest_days"] = round((start - max(dates)).total_seconds() / 86400, 1)
    for team in data.get("injuries") or []:
        side = side_of.get(str((team.get("team") or {}).get("id")))
        injuries = [((i.get("athlete") or {}).get("displayName"),
                     ((i.get("athlete") or {}).get("position") or {}).get("abbreviation"), i.get("status"))
                    for i in team.get("injuries") or [] if i.get("status") in INJURY_STATUSES]
        qbs = [(name, status) for name, pos, status in injuries if pos == "QB"]
        if side in ("home", "away"):
            out[f"{side}_qb_injuries"] = qbs
            out[f"{side}_injuries"] = injuries
    return out


def _key(name) -> str:
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def starter_injury(injuries, starter):
    """'Name (Status)' when the starting QB is on the injury report; backups are ignored."""
    if not starter:
        return None
    hit = [f"{n} ({st})" for n, st in injuries if _key(n) == _key(starter)]
    return hit[0] if hit else None


def key_player_injuries(injuries, leaders) -> list[str]:
    """Explicit injury status for supported season leaders; no subjective star guesses."""
    by_name = {_key(name): (name, position, status) for name, position, status in injuries if name}
    out, seen = [], set()
    for name, role in leaders:
        hit = by_name.get(_key(name))
        if hit is None or _key(name) in seen:
            continue
        seen.add(_key(name))
        actual, position, status = hit
        label = f"{position} · {role}" if position else role
        out.append(f"{actual} ({label}, {status})")
    return out


def _nfl_starters(conn, team_ids, now, get):
    """Read cached QB1s, fetch due depth charts in parallel, then write from the SQLite thread."""
    team_ids = {str(t) for t in team_ids if t}
    starters, due = {}, []
    for team_id in sorted(team_ids):
        row = conn.execute("SELECT qb, updated_at FROM depth_qb WHERE league='nfl' AND team_id=?", (team_id,)).fetchone()
        starters[team_id] = row[0] if row else None
        if not row or pd.Timestamp(now) - pd.Timestamp(row[1]) >= pd.Timedelta(hours=DEPTH_REFRESH_H):
            due.append(team_id)

    def fetch(team_id):
        try:
            r = get(DEPTH.format(team=team_id), timeout=REQUEST_TIMEOUT, headers={"User-Agent": "actions-tracker/1.0"})
            if r.status_code == 200:
                qb = next((athlete.get("displayName") for chart in r.json().get("depthchart") or []
                           for athlete in (((chart.get("positions") or {}).get("qb") or {}).get("athletes") or [])[:1]), None)
                return team_id, qb, now
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            pass
        return None

    if due:
        with ThreadPoolExecutor(max_workers=min(len(due), MAX_WORKERS)) as pool:
            records = [result for result in pool.map(fetch, due) if result]
        conn.executemany("INSERT OR REPLACE INTO depth_qb VALUES ('nfl',?,?,?)", records)
        starters.update({tid: qb for tid, qb, _ in records})
    return starters


def nfl_starter(conn, team_id, now, get):
    return _nfl_starters(conn, [team_id], now, get).get(str(team_id))


def _text(value, size: int = 90) -> str | None:
    return " ".join(str(value).split())[:size] if value not in (None, "") else None


def _number(value):
    try:
        number = float(str(value).replace(",", ""))
        return round(number, 1) if math.isfinite(number) else None
    except (TypeError, ValueError):
        return _text(value, 20)


def parse_technique(data: dict, match: str) -> list[dict]:
    """Both teams of one ESPN game summary, the away team first: record, ESPN's win %, season numbers per game,
    the last five results (oldest first), statistical leaders and the injury report."""
    comp = ((data.get("header") or {}).get("competitions") or [{}])[0]
    teams: dict[str, dict] = {}
    for c in comp.get("competitors") or []:
        team, side = c.get("team") or {}, c.get("homeAway")
        records = {r.get("type"): r.get("summary") for r in c.get("record") or []}
        teams[str(team.get("id"))] = {
            "match": match, "team": _text(team.get("abbreviation"), 6), "side": side,
            "record": _text(records.get("total"), 12),
            "record_here": _text(records.get("home" if side == "home" else "road"), 12),   # home or road record
            "espn_win_pct": None, "per_game": {}, "last_five": [], "leaders": [], "injuries": []}
    of = lambda block: teams.get(str((block.get("team") or {}).get("id")))
    predictor = data.get("predictor") or {}
    for key in ("homeTeam", "awayTeam"):
        row = teams.get(str((predictor.get(key) or {}).get("id")))
        if row:
            row["espn_win_pct"] = _number(predictor[key].get("gameProjection"))
    for block in (data.get("boxscore") or {}).get("teams") or []:
        if row := of(block):
            row["per_game"] = {_text(s.get("name"), 40): _number(s.get("displayValue"))
                               for s in (block.get("statistics") or [])[:14] if s.get("name")}
    for block in data.get("lastFiveGames") or []:
        if row := of(block):
            for ev in (block.get("events") or [])[-5:]:
                opponent = (ev.get("opponent") or {}).get("abbreviation")
                row["last_five"].append(_text(f"{str(ev.get('gameDate') or '')[5:10]} {ev.get('atVs')} {opponent} "
                                              f"{ev.get('gameResult')} {ev.get('score')}", 40))
    for block in data.get("leaders") or []:
        if row := of(block):
            for cat in (block.get("leaders") or [])[:6]:
                top = (cat.get("leaders") or [{}])[0]
                name = (top.get("athlete") or {}).get("displayName")
                if name:
                    row["leaders"].append(_text(f"{cat.get('name')}: {name} {top.get('displayValue') or ''}"))
    for block in data.get("injuries") or []:
        if row := of(block):
            for injury in (block.get("injuries") or [])[:10]:
                athlete = injury.get("athlete") or {}
                where = (injury.get("details") or {}).get("type")
                row["injuries"].append(_text(f"{athlete.get('displayName')} "
                                             f"{(athlete.get('position') or {}).get('abbreviation') or ''} "
                                             f"{injury.get('status')}" + (f" ({where})" if where else "")))
    return sorted((t for t in teams.values() if t["team"]), key=lambda t: t["side"] != "away")


def store_context(conn: sqlite3.Connection, league: str, games: dict, now: str, get=requests.get) -> int:
    """games: {game_id: {"event_id", "start_time"}}; one ESPN summary request per game, at most hourly."""
    schema(conn)
    if league not in SUMMARY:
        return 0
    # Reserve only due events, briefly. The picked-game collector and the schedule can visit
    # the same event in one pass, including when ESPN temporarily has no usable summary.
    due = []
    attempted_at = {}
    with conn:
        for gid, g in games.items():
            if pd.Timestamp(now) >= pd.Timestamp(g["start_time"]):
                continue
            last, attempted = conn.execute("""SELECT (SELECT updated_at FROM game_context WHERE game_id=?),
                        (SELECT attempted_at FROM game_context_attempts WHERE event_id=?)""", (gid, str(g["event_id"]))).fetchone()
            if last and pd.Timestamp(now) - pd.Timestamp(last) < pd.Timedelta(hours=REFRESH_H):
                continue
            claimed = conn.execute("""INSERT INTO game_context_attempts(event_id,attempted_at) VALUES (?,?)
                ON CONFLICT(event_id) DO UPDATE SET attempted_at=excluded.attempted_at
                WHERE julianday(excluded.attempted_at)-julianday(attempted_at) >= 10.0/1440""", (str(g["event_id"]), now))
            if claimed.rowcount:
                attempted_at[gid] = attempted or ""
                due.append((gid, g))
    if not due:
        return 0

    due.sort(key=lambda item: (attempted_at[item[0]], item[1]["start_time"], item[0]))
    deadline = monotonic() + SUMMARY_BUDGET_S
    deferred = object()

    def fetch(item):
        if monotonic() >= deadline:
            return deferred
        gid, g = item
        try:
            r = get(SUMMARY[league], params={"event": g["event_id"]}, timeout=REQUEST_TIMEOUT,
                    headers={"User-Agent": "actions-tracker/1.0"})
            if r.status_code != 200:
                return None
            summary = r.json()
            competition = ((summary.get("header") or {}).get("competitions") or [{}])[0]
            if not competition.get("competitors"):
                return None
            state = ((competition.get("status") or {}).get("type") or {}).get("state")
            if state and state != "pre":
                return None
            context = parse_summary(summary, g["start_time"])
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
            return None
        try:
            technique = parse_technique(summary, g.get("match", ""))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
            technique = []
        return gid, context, technique

    parsed, unrequested, previous_attempts = [], [], []
    with ThreadPoolExecutor(max_workers=min(len(due), MAX_WORKERS)) as pool:
        for (gid, g), result in zip(due, pool.map(fetch, due)):
            if result is deferred:
                if attempted_at[gid]:
                    previous_attempts.append((attempted_at[gid], str(g["event_id"]), now))
                else:
                    unrequested.append((str(g["event_id"]), now))
            elif result:
                parsed.append(result)
    # Restore the original retry position for fixtures outside this pass's network budget.
    with conn:
        conn.executemany("UPDATE game_context_attempts SET attempted_at=? WHERE event_id=? AND attempted_at=?",
                         previous_attempts)
        conn.executemany("DELETE FROM game_context_attempts WHERE event_id=? AND attempted_at=?", unrequested)
    starters = {}
    if league == "nfl":
        team_ids = {c[f"{side}_team_id"] for _, c, _ in parsed for side in ("home", "away")}
        starters = _nfl_starters(conn, team_ids, now, get)
    for gid, c, technique in parsed:
        for side in ("home", "away"):
            starter = starters.get(c[f"{side}_team_id"])
            starter = starter or c[f"{side}_passer"]  # college: the season passing leader stands in for QB1
            c[f"{side}_qb"] = starter_injury(c[f"{side}_qb_injuries"], starter)
            c[f"{side}_key_injuries"] = json.dumps(
                key_player_injuries(c[f"{side}_injuries"], c[f"{side}_key_players"]), ensure_ascii=False)
        conn.execute("""INSERT OR REPLACE INTO game_context(
            game_id, home_rest_days, away_rest_days, home_qb, away_qb,
            home_key_injuries, away_key_injuries, updated_at, technique_json) VALUES (?,?,?,?,?,?,?,?,?)""",
                     (gid, c["home_rest_days"], c["away_rest_days"], c["home_qb"], c["away_qb"],
                      c["home_key_injuries"], c["away_key_injuries"], now, json.dumps(technique, ensure_ascii=False)))
    conn.commit()
    return len(parsed)


def context_tables(conn: sqlite3.Connection) -> tuple[pd.DataFrame, pd.DataFrame]:
    schema(conn)
    ctx = pd.DataFrame([dict(r) for r in conn.execute("SELECT * FROM game_context")], columns=CONTEXT_COLS)
    opn = pd.DataFrame([dict(r) for r in conn.execute("SELECT game_id, market, side, line, odds FROM opening_lines")],
                       columns=OPEN_COLS)
    return ctx, opn


def dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False)
