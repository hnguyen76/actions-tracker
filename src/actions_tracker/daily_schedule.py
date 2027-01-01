"""Daily Eastern-time slate. An ESPN fixture never creates an expert pick or an Action game."""

import json
import logging
import math
import unicodedata
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from actions_tracker import game_context, live, player_rankings, weather
from actions_tracker.config import TZ
from actions_tracker.matching import normalize


_LOG = logging.getLogger(__name__)
_EASTERN = ZoneInfo(TZ)
_LEAGUES = ("nba", "ncaaf", "nfl")
# Keep an ESPN-only fixture addressable by numeric clients, outside both providers' ID ranges.
_SCHEDULE_BASE = 10_000_000_000
# Tomorrow's game summaries change slowly: read them at most every few hours.
NEXT_DAY_REFRESH_H = 4.0
# Exact alternate full names used by Action and ESPN on the college board.
_COLLEGE_NAMES = {
    "sam houston state bearkats": "sam houston bearkats",
    "umass minutemen": "massachusetts minutemen",
    "app state mountaineers": "appalachian state mountaineers",
}
_COLUMNS = [
    "game_id", "schedule_id", "espn_event_id", "league", "season", "week", "start_time", "et_date",
    "away_location", "home_location",
    "away_name", "home_name", "away_abbr", "home_abbr", "status", "detail", "away_score", "home_score",
    "venue", "away_record", "home_record", "away_rank", "home_rank", "pregame_lines",
    "line_provider", "line_captured_at", "updated_at",
]


def _instant(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("A timezone is required for a game timestamp")
    return value.astimezone(timezone.utc)


def _iso(value):
    return _instant(value).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _exists(conn, name):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _status(typ):
    name = str(typ.get("name") or "").upper()
    for word, status in (("POSTPON", "postponed"), ("CANCEL", "canceled"), ("SUSPEND", "suspended"),
                         ("DELAY", "delayed"), ("ABANDON", "canceled")):
        if word in name:
            return status
    if typ.get("completed") is True or name.startswith("STATUS_FINAL"):
        return "final"
    return {"pre": "scheduled", "in": "live", "post": "unknown"}.get(typ.get("state"), "unknown")


def _fixture(event, league, now):
    event_id = str(event.get("id") or "")
    if not event_id.isdecimal() or len(event_id) > 12:
        return None
    comp = (event.get("competitions") or [{}])[0]
    sides = {c.get("homeAway"): c for c in comp.get("competitors") or []}
    if not all((sides.get(side) or {}).get("team") for side in ("away", "home")):
        return None
    start = _instant(event.get("date") or comp["date"])
    typ = (event.get("status") or comp.get("status") or {}).get("type") or {}
    status = _status(typ)
    season = live._score_int((event.get("season") or {}).get("year"))
    if season and league == "nba":
        season -= 1  # games.season identifies the NBA season by starting year; ESPN uses ending year.
    row = {"season": season, "week": live._score_int((event.get("week") or {}).get("number")),
           "espn_event_id": event_id, "schedule_id": _SCHEDULE_BASE + int(event_id), "league": league,
           "start_time": _iso(start), "et_date": start.astimezone(_EASTERN).date().isoformat(),
           "status": status, "detail": typ.get("shortDetail") or typ.get("description"),
           "updated_at": now, "venue": weather.parse_venue(event, comp)}
    for side in ("home", "away"):
        competitor = sides[side]
        team = competitor["team"]
        abbr = team.get("abbreviation")
        row[side + "_name"] = team.get("displayName") or team.get("shortDisplayName") or abbr or "TBD"
        row[side + "_location"] = team.get("location")
        row[side + "_id"] = str(team["id"]) if team.get("id") else None      # own_line's ratings are keyed by it
        row[side + "_abbr"] = player_rankings.NBA_CODES.get(abbr, abbr) if league == "nba" else abbr
        row[side + "_score"] = (live._score_int(competitor.get("score"))
                                if status in ("live", "final", "suspended") else None)
        rank = live._score_int((competitor.get("curatedRank") or {}).get("current"))
        row[side + "_rank"] = rank if rank and rank <= 25 else None
        row[side + "_record"] = next((r.get("summary") for r in competitor.get("records") or []
                                      if r.get("type") == "total" or r.get("name") == "overall"), None)
    odds = comp.get("odds") or []
    # Never relabel in-play lines as pregame, even if the next scan first sees a game in progress.
    try:
        row["pregame_lines"] = live.parse_odds(odds) if status == "scheduled" and _instant(now) < start else []
        row["pregame_lines"] = [q for q in row["pregame_lines"] if q["line"] is None or math.isfinite(q["line"])]
        row["opening_lines"] = game_context.parse_open(odds) if row["pregame_lines"] else []
        row["opening_lines"] = [q for q in row["opening_lines"] if math.isfinite(q["line"])]
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        row["pregame_lines"], row["opening_lines"] = [], []
    provider = (odds[0].get("provider") or {}).get("name") if row["pregame_lines"] else None
    row["line_provider"] = (provider or "ESPN") if row["pregame_lines"] else None
    row["line_captured_at"] = now if row["pregame_lines"] else None
    return row


def _store(conn, fixture):
    previous = conn.execute("SELECT payload FROM daily_schedule_events WHERE espn_event_id=?",
                            (fixture["espn_event_id"],)).fetchone()
    if previous:
        old = json.loads(previous[0])
        if old["updated_at"] > fixture["updated_at"]:
            return
        if not fixture["pregame_lines"]:
            for key in ("pregame_lines", "opening_lines", "line_provider", "line_captured_at"):
                fixture[key] = old.get(key)
    conn.execute("""INSERT INTO daily_schedule_events(espn_event_id,league,et_date,payload)
                    VALUES (?,?,?,?) ON CONFLICT(espn_event_id) DO UPDATE SET
                    league=excluded.league,et_date=excluded.et_date,payload=excluded.payload""",
                 (fixture["espn_event_id"], fixture["league"], fixture["et_date"], json.dumps(fixture)))


def _same_team(a, b, side):
    word = side + "_name"
    def team_name(game):
        ascii_name = unicodedata.normalize("NFKD", game.get(word) or "").encode("ascii", "ignore").decode()
        full = normalize(ascii_name)
        return _COLLEGE_NAMES.get(full, full) if game["league"] == "ncaaf" else full
    left, right = team_name(a), team_name(b)
    if left and right and left == right and left not in ("tbd", "to be determined"):
        return True
    # Two college schools can have the same abbreviation. Prefer a separate record to a false join.
    if a["league"] == "ncaaf" and left and right:
        return False
    word = side + "_abbr"
    aliases = player_rankings.NBA_CODES if a["league"] == "nba" else {}
    left, right = str(a.get(word) or "").upper(), str(b.get(word) or "").upper()
    return bool(left and right and left != "TBD" and aliases.get(left, left) == aliases.get(right, right))


def _games_on(conn, day, league):
    lo = datetime.combine(day, time.min, _EASTERN)
    hi = datetime.combine(day + timedelta(days=1), time.min, _EASTERN)
    linked = _exists(conn, "live_game_ids")
    stored = _exists(conn, "daily_schedule_events")
    has_live = _exists(conn, "live_scores")
    query = ("SELECT g.*, " + ("i.espn_event_id" if linked else "NULL AS espn_event_id") + ", "
             + ("l.away_score AS live_away, l.home_score AS live_home, l.state AS live_state, "
                "l.detail AS live_detail" if has_live else
                "NULL AS live_away, NULL AS live_home, NULL AS live_state, NULL AS live_detail")
             + " FROM games g " + ("LEFT JOIN live_game_ids i ON i.game_id=g.id " if linked else "")
             + ("LEFT JOIN live_scores l ON l.game_id=g.id " if has_live else "")
             + "WHERE julianday(g.start_time) >= julianday(?) AND julianday(g.start_time) < julianday(?) "
             + "AND g.league IN ('nba','ncaaf','nfl')")
    args = [_iso(lo - timedelta(hours=12)), _iso(hi + timedelta(hours=12))]
    if league:
        query += " AND g.league=?"
        args.append(league)
    local = {r["id"]: dict(r) for r in conn.execute(query, args)}
    events = {}
    if stored:
        select = "SELECT payload FROM daily_schedule_events WHERE et_date=?"
        for r in conn.execute(select + (" AND league=?" if league else ""), (str(day), league) if league else (str(day),)):
            e = json.loads(r[0])
            events[e["espn_event_id"]] = e
    by_id = {g["espn_event_id"]: g for g in local.values() if g["espn_event_id"]}
    # Preserve a known match across postponements that move the original kickoff outside this day's window.
    missing_ids = sorted(events.keys() - by_id.keys()) if linked else []
    if missing_ids:
        placeholders = ",".join("?" for _ in missing_ids)
        hits = conn.execute(f"SELECT g.*, i.espn_event_id FROM live_game_ids i JOIN games g ON g.id=i.game_id "
                            f"WHERE i.espn_event_id IN ({placeholders})", missing_ids)
        for hit in hits:
            event_id = hit["espn_event_id"]
            if hit["league"] == events[event_id]["league"]:
                by_id[event_id] = dict(hit)
    matched = set()
    result = []
    for event_id, event in events.items():
        game = by_id.get(event_id)
        if not game:
            candidates = [(abs((_instant(g["start_time"]) - _instant(event["start_time"])).total_seconds()), gid)
                          for gid, g in local.items() if gid not in matched and not g["espn_event_id"]
                          and g["league"] == event["league"] and _same_team(g, event, "home") and _same_team(g, event, "away")]
            candidates.sort()
            if (candidates and candidates[0][0] <= 12 * 3600
                    and (len(candidates) == 1 or candidates[0][0] < candidates[1][0])):
                game = local[candidates[0][1]]
        event["id"] = event["game_id"] = game["id"] if game else event["schedule_id"]
        if game:
            matched.add(game["id"])
            for key in ("home_abbr", "away_abbr", "season", "week"):
                event[key] = game.get(key) or event.get(key)
        result.append(event)
    for gid, g in local.items():
        if gid in matched or _instant(g["start_time"]).astimezone(_EASTERN).date() != day:
            continue
        event_id = g["espn_event_id"]
        if stored and event_id and conn.execute("SELECT 1 FROM daily_schedule_events WHERE espn_event_id=? AND et_date<>?",
                                                (event_id, str(day))).fetchone():
            continue
        state = str(g["status"] or "").lower()
        if state in ("", "scheduled", "pre", "unknown"):
            state = str(g["live_state"] or state).lower()
        status = {"complete": "final", "post": "final", "in": "live", "pre": "scheduled",
                  "cancelled": "canceled"}.get(state, state or "scheduled")
        fixture = {key: g.get(key) for key in _COLUMNS}
        fixture.update(id=gid, game_id=gid, start_time=_iso(g["start_time"]), schedule_id=_SCHEDULE_BASE + int(event_id) if str(event_id).isdigit() else None,
                       status=status, et_date=str(day), detail=g["live_detail"], pregame_lines=[],
                       home_score=g["home_score"] if g["home_score"] is not None else g["live_home"],
                       away_score=g["away_score"] if g["away_score"] is not None else g["live_away"])
        result.append(fixture)
    return sorted(result, key=lambda r: (r["start_time"], r["league"], r["game_id"]))


def today_games(conn, now, league=None):
    """Collector candidates with normal game fields; zero picks, canceled and completed games all survive."""
    current = _instant(now)
    games = _games_on(conn, current.astimezone(_EASTERN).date(), league)
    for game in games:
        # A pregame observation can survive an outage. Avoid showing it as current after kickoff.
        if game["status"] == "scheduled" and _instant(game["start_time"]) <= current:
            as_of = game.get("updated_at")
            if not as_of or _instant(as_of) < _instant(game["start_time"]):
                game["status"] = "unknown"
    return games


def schedule_games(conn, now, days=2):
    """The dashboard's schedule: today's ET slate and the next day's (both cached by the collector)."""
    current = _instant(now)
    games = today_games(conn, now)
    seen = {g["game_id"] for g in games}
    for ahead in range(1, days):
        day = (current.astimezone(_EASTERN) + timedelta(days=ahead)).date()
        games += [g for g in _games_on(conn, day, None) if g["game_id"] not in seen]
        seen |= {g["game_id"] for g in games}
    return games


def today_schedule_table(conn, now):
    """Dashboard export for the ET date of 'now', also safe against pre-migration databases."""
    return pd.DataFrame(today_games(conn, now), columns=_COLUMNS)


def collect_daily_schedule(conn, league, now, get=requests.get):
    """Cache the current and next ET slate. Date/league failures leave previous snapshots intact."""
    day = _instant(now).astimezone(_EASTERN).date()
    now = _iso(now)
    counts = {"events": 0, "feeds_ok": 0, "feeds_failed": 0}
    if league not in _LEAGUES:
        return counts
    conn.execute("""CREATE TABLE IF NOT EXISTS daily_schedule_events (
                    espn_event_id TEXT PRIMARY KEY, league TEXT, et_date TEXT, payload TEXT NOT NULL)""")
    conn.execute("CREATE INDEX IF NOT EXISTS daily_schedule_date ON daily_schedule_events(et_date,league)")
    conn.execute(live.ID_SCHEMA)
    seen = set()
    for target in (day, day + timedelta(days=1)):
        url = live.ESPN[league].format(d=target.strftime("%Y%m%d"))
        # FBS, FCS and the combined Division II/III scoreboard. ESPN accepts limit=300;
        # larger unsupported limits (e.g. 1000) silently return just its default first 25.
        boards = [url.replace("groups=80", f"groups={group}") for group in (80, 81, 35)] if league == "ncaaf" else [url]
        for board in boards:
            body = live._fetch_json(get, board, timeout=8)
            if not isinstance((body or {}).get("events"), list):
                counts["feeds_failed"] += 1
                _LOG.warning("ESPN schedule unavailable for %s %s (%s)", league, target, board)
                continue
            counts["feeds_ok"] += 1
            for event in body["events"]:
                try:
                    row = _fixture(event, league, now)
                except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError):
                    continue
                if row is None or row["espn_event_id"] in seen:
                    continue
                seen.add(row["espn_event_id"])
                _store(conn, row)
    counts["events"] = len(seen)
    conn.commit()

    # Record only verified identity mappings. Do not insert a synthetic pick/game into the Action ledger.
    games = _games_on(conn, day, league) + _games_on(conn, day + timedelta(days=1), league)
    verified = [g for g in games if g["espn_event_id"] in seen]
    with conn:
        conn.executemany("INSERT INTO live_game_ids(game_id,espn_event_id) VALUES (?,?) "
                         "ON CONFLICT(game_id) DO UPDATE SET espn_event_id=excluded.espn_event_id",
                         [(g["id"], g["espn_event_id"]) for g in verified if g["id"] != g["schedule_id"]])
        weather.store_venues(conn, {g["id"]: g["venue"] for g in verified}, now)
        game_context.store_open(conn, {g["id"]: g.get("opening_lines") or [] for g in verified}, now)
    # Today's and tomorrow's games are both on the dashboard's schedule; tomorrow's refresh less often.
    pregame = [g for g in verified if g["status"] == "scheduled" and _instant(g["start_time"]) > _instant(now)
               and g["et_date"] in (str(day), str(day + timedelta(days=1)))]
    if pregame:
        contexts = {g["id"]: {"event_id": g["espn_event_id"], "start_time": g["start_time"],
                              "match": f'{g["away_abbr"]} @ {g["home_abbr"]}',
                              "refresh_h": game_context.REFRESH_H if g["et_date"] == str(day) else NEXT_DAY_REFRESH_H}
                    for g in pregame}
        game_context.store_context(conn, league, contexts, now, get=get)
        if league in ("nfl", "ncaaf"):
            weather.store_weather(conn, {g["id"]: {"venue": g["venue"], "start_time": g["start_time"]}
                                         for g in pregame}, now, get=get)
    if any(g["et_date"] in (str(day), str(day + timedelta(days=1))) for g in verified):
        player_rankings.collect_player_rankings(conn, league, now, get=get)
        player_rankings.capture_game_rankings(conn, pregame, player_rankings.observation_time(now, get))
    return counts
