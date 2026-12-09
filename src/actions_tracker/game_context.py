"""Context that helps judge the side being bet (free ESPN data, refreshed at most hourly per game).

- opening lines: ESPN lists the opening and the current DraftKings line; the opening one is kept here;
- rest: days since each team's previous game (ESPN game summary "lastFiveGames");
- key injuries: NFL/NCAAF passing, rushing and receiving leaders plus NBA points, assists and rebound leaders;
- backup QB: the NFL depth chart's QB2 when QB1 is out or doubtful, or a QB1 who is not the season's passing leader;
- last meeting this season: NBA from the game summary's season series, NFL/NCAAF from the away team's schedule.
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
SCHEDULE = {"nfl": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/teams/{team}/schedule",
            "ncaaf": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/teams/{team}/schedule"}
REFRESH_H = 1.0
REQUEST_TIMEOUT = 6
MAX_WORKERS = 4
SUMMARY_BUDGET_S = 45
DEPTH_REFRESH_H = 24.0  # NFL depth charts are read at most once a day per team
INJURY_STATUSES = ("Out", "Doubtful", "Questionable", "Day-To-Day")  # current game-status report
CONTEXT_COLS = ["game_id", "home_rest_days", "away_rest_days", "home_qb", "away_qb",
                "home_key_injuries", "away_key_injuries", "updated_at",
                "home_qb_backup", "away_qb_backup", "last_meeting"]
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
    for name in ("home_key_injuries", "away_key_injuries", "technique_json",
                 "home_qb_backup", "away_qb_backup", "last_meeting"):
        if name not in cols:
            conn.execute(f"ALTER TABLE game_context ADD COLUMN {name} TEXT")
    conn.execute("""CREATE TABLE IF NOT EXISTS game_context_attempts(
        event_id TEXT PRIMARY KEY, attempted_at TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS depth_qb(league TEXT, team_id TEXT, qb TEXT, updated_at TEXT,
        PRIMARY KEY(league, team_id))""")
    if "qb2" not in {r[1] for r in conn.execute("PRAGMA table_info(depth_qb)")}:
        conn.execute("ALTER TABLE depth_qb ADD COLUMN qb2 TEXT")
    conn.execute("""CREATE TABLE IF NOT EXISTS team_schedules(league TEXT, team_id TEXT, games_json TEXT,
        updated_at TEXT, PRIMARY KEY(league, team_id))""")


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
           "home_key_players": [], "away_key_players": [], "last_meeting": None}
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
    for series in data.get("seasonseries") or []:
        for ev in series.get("events") or []:
            if not (ev.get("statusType") or {}).get("completed") or not ev.get("date"):
                continue
            teams = {side_of.get(str(c.get("team") if not isinstance(c.get("team"), dict) else c["team"].get("id"))):
                     c for c in ev.get("competitors") or []}
            meeting = _meeting(ev["date"], teams, start)
            if meeting and (out["last_meeting"] is None or meeting["date"] > out["last_meeting"]["date"]):
                out["last_meeting"] = meeting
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


def _meeting(date, teams: dict, start) -> dict | None:
    """A finished game between the two teams before this one: date, the winning side tonight and its score."""
    try:
        when = pd.Timestamp(date)
        scores = {side: int(float((teams[side].get("score") or {}).get("value")
                                  if isinstance(teams[side].get("score"), dict) else teams[side].get("score")))
                  for side in ("home", "away")}
    except (KeyError, TypeError, ValueError):
        return None
    if when >= start - pd.Timedelta(hours=6) or scores["home"] == scores["away"]:
        return None
    winner = max(scores, key=scores.get)
    loser = "home" if winner == "away" else "away"
    return {"date": when.tz_convert("America/New_York").date().isoformat(), "winner": winner,
            "score": f"{scores[winner]}-{scores[loser]}"}


def backup_qb(injuries, qb1, qb2, passer) -> str | None:
    """Who plays QB instead of the usual starter: QB2 when QB1 is out or doubtful,
    or a depth-chart QB1 who is not the season's passing leader."""
    starter = qb1 or passer
    hurt = [status for name, status in injuries if starter and _key(name) == _key(starter)]
    if hurt and hurt[0] in ("Out", "Doubtful"):
        return f"{qb2 or 'QB dự bị'} thay {starter} ({hurt[0]})"
    if qb1 and passer and _key(qb1) != _key(passer):
        return f"{qb1} thay {passer}"
    return None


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
    """Read cached (QB1, QB2) pairs, fetch due depth charts in parallel, then write from the SQLite thread."""
    team_ids = {str(t) for t in team_ids if t}
    starters, due = {}, []
    for team_id in sorted(team_ids):
        row = conn.execute("SELECT qb, updated_at, qb2 FROM depth_qb WHERE league='nfl' AND team_id=?",
                           (team_id,)).fetchone()
        starters[team_id] = (row[0], row[2]) if row else (None, None)
        if not row or pd.Timestamp(now) - pd.Timestamp(row[1]) >= pd.Timedelta(hours=DEPTH_REFRESH_H):
            due.append(team_id)

    def fetch(team_id):
        try:
            r = get(DEPTH.format(team=team_id), timeout=REQUEST_TIMEOUT, headers={"User-Agent": "actions-tracker/1.0"})
            if r.status_code == 200:
                names = next(([athlete.get("displayName") for athlete in athletes[:2]]
                              for chart in r.json().get("depthchart") or []
                              if (athletes := ((chart.get("positions") or {}).get("qb") or {}).get("athletes"))), [])
                names += [None, None]
                return team_id, names[0], now, names[1]
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            pass
        return None

    if due:
        with ThreadPoolExecutor(max_workers=min(len(due), MAX_WORKERS)) as pool:
            records = [result for result in pool.map(fetch, due) if result]
        conn.executemany("INSERT OR REPLACE INTO depth_qb(league, team_id, qb, updated_at, qb2) VALUES ('nfl',?,?,?,?)",
                         records)
        starters.update({tid: (qb, qb2) for tid, qb, _, qb2 in records})
    return starters


def nfl_starter(conn, team_id, now, get):
    return _nfl_starters(conn, [team_id], now, get).get(str(team_id), (None, None))[0]


def _schedule_meetings(conn, league, games, now, get):
    """{game_id: last meeting} from each away team's season schedule, read at most daily per team."""
    if league not in SCHEDULE or not games:
        return {}
    cached, due = {}, []
    for team_id in sorted({away for _, away, _, _ in games}):
        row = conn.execute("SELECT games_json, updated_at FROM team_schedules WHERE league=? AND team_id=?",
                           (league, team_id)).fetchone()
        cached[team_id] = json.loads(row[0]) if row else []
        if not row or pd.Timestamp(now) - pd.Timestamp(row[1]) >= pd.Timedelta(hours=DEPTH_REFRESH_H):
            due.append(team_id)

    def fetch(team_id):
        try:
            r = get(SCHEDULE[league].format(team=team_id), timeout=REQUEST_TIMEOUT,
                    headers={"User-Agent": "actions-tracker/1.0"})
            if r.status_code != 200:
                return None
            played = []
            for ev in r.json().get("events") or []:
                comp = (ev.get("competitions") or [{}])[0]
                if not ((comp.get("status") or {}).get("type") or {}).get("completed"):
                    continue
                by_id = {str((c.get("team") or {}).get("id")): c for c in comp.get("competitors") or []}
                if team_id in by_id and len(by_id) == 2:
                    (opponent,) = set(by_id) - {team_id}
                    score = lambda c: (c.get("score") or {}).get("value") if isinstance(c.get("score"), dict) else c.get("score")
                    played.append([ev.get("date"), opponent, score(by_id[team_id]), score(by_id[opponent])])
            return team_id, played
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            return None

    if due:
        with ThreadPoolExecutor(max_workers=min(len(due), MAX_WORKERS)) as pool:
            records = [result for result in pool.map(fetch, due) if result]
        conn.executemany("INSERT OR REPLACE INTO team_schedules VALUES (?,?,?,?)",
                         [(league, tid, json.dumps(played), now) for tid, played in records])
        cached.update(dict(records))
    out = {}
    for gid, away, home, start in games:
        for date, opponent, mine, theirs in cached.get(away, []):
            if opponent != home:
                continue
            meeting = _meeting(date, {"away": {"score": mine}, "home": {"score": theirs}}, start)
            if meeting and (gid not in out or meeting["date"] > out[gid]["date"]):
                out[gid] = meeting
    return out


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
    """games: {game_id: {"event_id", "start_time", optional "refresh_h"}}; one ESPN summary request per game,
    at most hourly (or every refresh_h hours)."""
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
            if last and pd.Timestamp(now) - pd.Timestamp(last) < pd.Timedelta(hours=g.get("refresh_h", REFRESH_H)):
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
    kickoff = {gid: pd.Timestamp(g["start_time"]) for gid, g in due}
    meetings = _schedule_meetings(conn, league, [(gid, c["away_team_id"], c["home_team_id"], kickoff[gid])
                                                 for gid, c, _ in parsed
                                                 if c["away_team_id"] and c["home_team_id"]], now, get)
    for gid, c, technique in parsed:
        for side in ("home", "away"):
            qb1, qb2 = starters.get(c[f"{side}_team_id"], (None, None))
            starter = qb1 or c[f"{side}_passer"]  # college: the season passing leader stands in for QB1
            c[f"{side}_qb"] = starter_injury(c[f"{side}_qb_injuries"], starter)
            c[f"{side}_qb_backup"] = backup_qb(c[f"{side}_qb_injuries"], qb1, qb2, c[f"{side}_passer"])
            c[f"{side}_key_injuries"] = json.dumps(
                key_player_injuries(c[f"{side}_injuries"], c[f"{side}_key_players"]), ensure_ascii=False)
        meeting = c["last_meeting"] or meetings.get(gid)
        conn.execute("""INSERT OR REPLACE INTO game_context(
            game_id, home_rest_days, away_rest_days, home_qb, away_qb,
            home_key_injuries, away_key_injuries, updated_at, technique_json,
            home_qb_backup, away_qb_backup, last_meeting) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                     (gid, c["home_rest_days"], c["away_rest_days"], c["home_qb"], c["away_qb"],
                      c["home_key_injuries"], c["away_key_injuries"], now, json.dumps(technique, ensure_ascii=False),
                      c["home_qb_backup"], c["away_qb_backup"],
                      json.dumps(meeting, ensure_ascii=False) if meeting else None))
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
