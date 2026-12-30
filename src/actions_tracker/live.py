"""ESPN's public scoreboard (free, no key) as the source of lines, live scores and final scores.

Replaces The Odds API (paid credits) since 2026-11-14:
- lines: DraftKings spread / total / moneyline as shown by ESPN, stored for every picked game that has not
  started; the last write before kickoff is the closing line (same rule as before);
- live scores: games in progress, for the "Điểm" column and the in-play card;
- finals: a game ESPN reports as final is graded right away.
One request per league and US/Eastern date that has a picked game to price or to score.
"""

import json
import math
import re
import sqlite3

import pandas as pd
import requests

from actions_tracker import betmgm, db
from actions_tracker.config import TZ
from actions_tracker.matching import match_events, normalize
from actions_tracker.weather import parse_venue, store_venues, store_weather
from actions_tracker.game_context import parse_open, store_context, store_open

ESPN = {
    "nfl": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={d}",
    "ncaaf": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?dates={d}&groups=80&limit=300",
    "nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}",
}
ESPN_CORE = {
    "nfl": "football/leagues/nfl",
    "ncaaf": "football/leagues/college-football",
    "nba": "basketball/leagues/nba",
}
GAME_HOURS = 72   # picked games that kicked off within this many hours and are not graded get a score
BACKFILL_DAYS = 30  # a picked game still ungraded after GAME_HOURS (a missed final) is looked up this long
LINE_LEAD_H = 36  # picked games starting within this many hours get their lines refreshed
SCHEMA = ("CREATE TABLE IF NOT EXISTS live_scores(game_id INTEGER PRIMARY KEY, away_score INTEGER, home_score INTEGER, "
          "state TEXT, detail TEXT, updated_at TEXT, source TEXT)")
ID_SCHEMA = ("CREATE TABLE IF NOT EXISTS live_game_ids(game_id INTEGER PRIMARY KEY, espn_event_id TEXT NOT NULL)")
DETAIL_SCHEMA = ("CREATE TABLE IF NOT EXISTS live_details(game_id INTEGER PRIMARY KEY, details_json TEXT)")
SECOND_HALF_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS second_half_snapshots("
    "game_id INTEGER PRIMARY KEY, league TEXT NOT NULL, espn_event_id TEXT NOT NULL, captured_at TEXT NOT NULL, "
    "away_score_1h INTEGER NOT NULL, home_score_1h INTEGER NOT NULL, first_spread_away REAL, "
    "first_spread_home REAL, first_total REAL, second_spread_away REAL, second_spread_home REAL, "
    "second_total REAL, first_source TEXT, second_source TEXT, second_spread_source TEXT, second_total_source TEXT)"
)
HALF_PREGAME_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS half_pregame_lines("
    "game_id INTEGER PRIMARY KEY, captured_at TEXT NOT NULL, source TEXT NOT NULL, first_spread_away REAL, "
    "first_spread_home REAL, first_total REAL)"
)

# every distinct 2H line seen at halftime (spread: the away team's line), so a move can be announced with its history
LINE_HISTORY_SCHEMA = ("CREATE TABLE IF NOT EXISTS second_half_line_history(game_id INTEGER, market TEXT, "
                       "line REAL, seen_at TEXT, PRIMARY KEY(game_id, market, seen_at))")


class LiveError(Exception):
    pass


def _ensure_half_schemas(conn: sqlite3.Connection) -> None:
    """Create half-line storage and migrate phone databases made before source labels existed."""
    conn.execute(SECOND_HALF_SCHEMA)
    conn.execute(HALF_PREGAME_SCHEMA)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(second_half_snapshots)")}
    for column in ("first_source", "second_source", "second_spread_source", "second_total_source"):
        if column not in columns:
            conn.execute(f"ALTER TABLE second_half_snapshots ADD COLUMN {column} TEXT")
    for column in ("away_plays_1h", "home_plays_1h"):     # offensive plays per team in the first half (2H forecast)
        if column not in columns:
            conn.execute(f"ALTER TABLE second_half_snapshots ADD COLUMN {column} INTEGER")


def _ensure_live_schema(conn: sqlite3.Connection) -> None:
    conn.execute(SCHEMA)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(live_scores)")}
    if "source" not in columns:
        conn.execute("ALTER TABLE live_scores ADD COLUMN source TEXT")


def _has_half_line(lines: dict) -> bool:
    return any(lines.get(key) is not None for key in ("away", "home", "total"))


def _merge_half(primary: dict, fallback: dict, primary_source: str, fallback_source: str) -> tuple[dict, str | None]:
    merged = {key: primary.get(key) if primary.get(key) is not None else fallback.get(key)
              for key in ("away", "home", "total")}
    used_primary = any(primary.get(key) is not None for key in merged)
    used_fallback = any(primary.get(key) is None and fallback.get(key) is not None for key in merged)
    source = " + ".join(x for x, used in ((primary_source, used_primary), (fallback_source, used_fallback)) if used)
    return merged, source or None


def _store_pregame_half_lines(conn: sqlite3.Connection, league: str, upcoming: list[dict], now: str, get) -> int:
    """Keep the freshest exact BetMGM 1H board before kickoff; NCAAF ESPN does not expose these markets."""
    if league != "ncaaf" or not upcoming:
        return 0
    lines = betmgm.half_lines(get, league, upcoming, "1st")
    saved = 0
    for game_id, half in lines.items():
        if not _has_half_line(half):
            continue
        conn.execute(
            "INSERT INTO half_pregame_lines(game_id, captured_at, source, first_spread_away, first_spread_home, "
            "first_total) VALUES (?, ?, 'BetMGM', ?, ?, ?) ON CONFLICT(game_id) DO UPDATE SET "
            "captured_at=excluded.captured_at, source=excluded.source, "
            "first_spread_away=COALESCE(excluded.first_spread_away, half_pregame_lines.first_spread_away), "
            "first_spread_home=COALESCE(excluded.first_spread_home, half_pregame_lines.first_spread_home), "
            "first_total=COALESCE(excluded.first_total, half_pregame_lines.first_total)",
            (game_id, now, half["away"], half["home"], half["total"]))
        saved += 1
    return saved


def _stored_first_half(conn: sqlite3.Connection, game_id: int) -> tuple[dict, str | None]:
    row = conn.execute("SELECT source, first_spread_away, first_spread_home, first_total "
                       "FROM half_pregame_lines WHERE game_id = ?", (game_id,)).fetchone()
    if not row:
        return {"away": None, "home": None, "total": None}, None
    return {"away": row[1], "home": row[2], "total": row[3]}, row[0]


def _num(v):
    if v is None or v in ("", "OFF"):
        return None
    try:
        return float(str(v).lstrip("ou").replace("+", ""))
    except ValueError:
        return None


def _odds(v):
    n = _num(v)
    return None if n is None else int(n)


def parse_odds(odds) -> list[dict]:
    """[{market, side, line, odds}] from the first provider ESPN lists (DraftKings)."""
    if not odds:
        return []
    o = odds[0]
    out = []
    ps, tot, ml = o.get("pointSpread") or {}, o.get("total") or {}, o.get("moneyline") or {}
    for side in ("home", "away"):
        c = (ps.get(side) or {}).get("close") or {}
        if _num(c.get("line")) is not None:
            out.append({"market": "spread", "side": side, "line": _num(c.get("line")), "odds": _odds(c.get("odds"))})
    if not any(x["market"] == "spread" for x in out) and o.get("spread") is not None:
        out += [{"market": "spread", "side": "home", "line": float(o["spread"]), "odds": None},
                {"market": "spread", "side": "away", "line": -float(o["spread"]), "odds": None}]
    for side in ("over", "under"):
        c = (tot.get(side) or {}).get("close") or {}
        line = _num(c.get("line")) if c.get("line") else o.get("overUnder")
        if line is not None:
            out.append({"market": "total", "side": side, "line": float(line), "odds": _odds(c.get("odds"))})
    for side in ("home", "away"):
        c = (ml.get(side) or {}).get("close") or {}
        if _odds(c.get("odds")) is not None:
            out.append({"market": "ml", "side": side, "line": None, "odds": _odds(c.get("odds"))})
    return out


def _score_int(value):
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return int(n) if math.isfinite(n) and n >= 0 and n.is_integer() else None


def _text(value):
    return (value.strip() or None) if isinstance(value, str) else None


def _team_id(competitor):
    team = competitor.get("team") if isinstance(competitor.get("team"), dict) else {}
    value = team.get("id") or competitor.get("id")
    return str(value) if value is not None and not isinstance(value, bool) and str(value).isdigit() else None


def _period_scores(competitor):
    lines = competitor.get("linescores")
    if not isinstance(lines, list):
        return None
    values = {}
    for item in lines:
        if not isinstance(item, dict):
            continue
        period, score = _score_int(item.get("period")), _score_int(item.get("value"))
        if period is not None and 1 <= period <= 20 and score is not None:
            values[period] = score
    return [values.get(period) for period in range(1, max(values) + 1)] if values else None


def _broadcast_names(comp: dict) -> list[str]:
    groups = comp.get("broadcasts")
    names = {}
    if isinstance(groups, list):
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("names"), list):
                continue
            for value in group["names"]:
                if name := _text(value):
                    names.setdefault(name.lower(), name)
    fallback = _text(comp.get("broadcast"))
    return list(names.values()) or ([fallback] if fallback else [])


def parse_situation(event: dict, competition: dict | None = None) -> dict | None:
    """Only explicit scoreboard situation fields; missing quarters stay missing instead of becoming zero."""
    comp = competition if competition is not None else (event.get("competitions") or [{}])[0]
    if not isinstance(comp, dict):
        return None
    competitors = comp.get("competitors") or []
    side = {c.get("homeAway"): c for c in competitors if isinstance(c, dict)} if isinstance(competitors, list) else {}
    away, home = side.get("away", {}), side.get("home", {})
    away_id, home_id = _team_id(away), _team_id(home)
    raw = comp.get("situation") if isinstance(comp.get("situation"), dict) else {}
    raw_status = event.get("status") or comp.get("status") or {}
    status = raw_status if isinstance(raw_status, dict) else {}
    owner = str(raw["possession"]) if raw.get("possession") is not None else None
    possession = "away" if away_id and owner == away_id else "home" if home_id and owner == home_id else None
    period = _score_int(status.get("period"))
    out = {"possession": possession, "possession_text": _text(raw.get("possessionText")),
           "down_distance": _text(raw.get("shortDownDistanceText")) or _text(raw.get("downDistanceText")),
           "red_zone": raw["isRedZone"] if isinstance(raw.get("isRedZone"), bool) else None,
           "period": period if period is not None and 1 <= period <= 20 else None, "clock": _text(status.get("displayClock")),
           "away_period_scores": _period_scores(away), "home_period_scores": _period_scores(home),
           "away_espn_id": away_id, "home_espn_id": home_id}
    if broadcasts := _broadcast_names(comp):
        out["broadcasts"] = broadcasts
    return out if any(v is not None for k, v in out.items() if not k.endswith("_espn_id")) else None


def parse_scoreboard(data: dict) -> list[dict]:
    out = []
    for e in data.get("events", []):
        comp = (e.get("competitions") or [{}])[0]
        side = {c.get("homeAway"): c for c in comp.get("competitors", [])}
        if "home" not in side or "away" not in side:
            continue
        status = (e.get("status") or {}).get("type") or {}

        def score(c):
            try:
                return int(c.get("score"))
            except (TypeError, ValueError):
                return None
        out.append({"event_id": str(e.get("id")), "commence_time": e.get("date"),
                    "home_name": side["home"]["team"].get("displayName"),
                    "away_name": side["away"]["team"].get("displayName"),
                    "home_score": score(side["home"]), "away_score": score(side["away"]),
                    "state": status.get("state"), "detail": status.get("shortDetail"),
                    "is_halftime": status_is_halftime(e.get("status") or {}),
                    "situation": parse_situation(e, comp),
                    "venue": parse_venue(e, comp),
                    "open": parse_open(comp.get("odds")),
                    "lines": parse_odds(comp.get("odds"))})
    return out


def _fetch_json(get, url: str, *, timeout: int = 30):
    try:
        response = get(url, timeout=timeout, headers={"User-Agent": "actions-tracker/1.0"})
    except Exception:  # noqa: BLE001 - halftime odds must never stop live-score collection
        return None
    if getattr(response, "status_code", None) != 200:
        return None
    try:
        body = response.json()
    except (TypeError, ValueError):
        return None
    return body if isinstance(body, dict) else None


def _prop_ref(market: dict | None) -> str | None:
    ref = str(((market or {}).get("propBets") or {}).get("$ref") or "")
    if not re.match(r"^https?://sports\.core\.api\.espn\.com/", ref):
        return None
    ref = re.sub(r"^http:", "https:", ref)
    return f"{ref}{'&' if '?' in ref else '?'}limit=1000"


def _half_props(body: dict | None, half: str, away_id: str | None, home_id: str | None) -> dict:
    out = {"away": None, "home": None, "total": None}
    for item in (body or {}).get("items", []):
        if not isinstance(item, dict):
            continue
        name = str(((item.get("type") or {}).get("name")) or "")
        value = _num((((item.get("current") or {}).get("target") or {}).get("value")))
        if value is None:
            continue
        if re.fullmatch(fr"{half} half spread", name, re.I):
            team_ref = str(((item.get("team") or {}).get("$ref")) or "")
            match = re.search(r"/teams/(\d+)", team_ref)
            team_id = match.group(1) if match else None
            if team_id and team_id == away_id:
                out["away"] = value
            elif team_id and team_id == home_id:
                out["home"] = value
        elif re.fullmatch(fr"{half} half total", name, re.I) and out["total"] is None:
            out["total"] = value
    return out


def _halftime_odds(get, league: str, event: dict) -> tuple[dict, dict]:
    empty = {"away": None, "home": None, "total": None}
    event_id = str(event.get("event_id") or "")
    if league not in ESPN_CORE or not event_id.isdigit():
        return empty.copy(), empty.copy()
    url = (f"https://sports.core.api.espn.com/v2/sports/{ESPN_CORE[league]}/events/{event_id}/"
           f"competitions/{event_id}/odds?lang=en&region=us&limit=100")
    odds = _fetch_json(get, url)
    items = odds.get("items", []) if odds else []
    pregame = next((x for x in items if re.fullmatch(r"draftkings", str(((x or {}).get("provider") or {}).get("name") or ""), re.I)), None)
    live_market = next((x for x in items if re.search(r"live", str(((x or {}).get("provider") or {}).get("name") or ""), re.I)), None)
    situation = event.get("situation") or {}
    away_id, home_id = situation.get("away_espn_id"), situation.get("home_espn_id")
    pregame_ref, live_ref = _prop_ref(pregame), _prop_ref(live_market)
    first = _half_props(_fetch_json(get, pregame_ref) if pregame_ref else None, "1st", away_id, home_id)
    second = _half_props(_fetch_json(get, live_ref) if live_ref else None, "2nd", away_id, home_id)
    return first, second


def _box_plays(stats: dict) -> int | None:
    """Offensive plays from an ESPN football box score: rushes + pass attempts + sacks."""
    def pair(value) -> tuple[int, int] | None:      # "10/17" or "10-17"; "2-15" for sacks and yards lost
        match = re.fullmatch(r"\s*(\d+)\s*[/-]\s*(\d+)\s*", str(value or ""))
        return (int(match.group(1)), int(match.group(2))) if match else None
    try:
        rushes = int(stats.get("rushingAttempts"))
    except (TypeError, ValueError):
        return None
    passing, sacked = pair(stats.get("completionAttempts")), pair(stats.get("sacksYardsLost"))
    if passing is None:
        return None
    passes, sacks = passing[1], sacked[0] if sacked else 0
    plays = rushes + passes + sacks
    return plays if 0 < plays < 120 else None


def status_is_halftime(status: dict) -> bool:
    """ESPN game status (with "period" and "type") at the half-time break. ESPN sometimes keeps "End of 2nd Quarter"
    (STATUS_END_PERIOD, period 2) for the whole break instead of "Halftime" (ECU @ SC, 2026-12-29)."""
    kind = status.get("type") or {}
    text = " ".join(str(kind.get(k) or "") for k in ("shortDetail", "detail", "description"))
    if kind.get("name") == "STATUS_HALFTIME" or re.fullmatch(r"halftime", str(kind.get("shortDetail") or kind.get("description") or ""), re.I):
        return True
    try:
        period = int(status.get("period"))
    except (TypeError, ValueError):
        return False
    return kind.get("state") == "in" and period == 2 and (
        kind.get("name") == "STATUS_END_PERIOD" or bool(re.search(r"\bend of (the )?2nd\b", text, re.I)))


def _halftime_plays(get, league: str, event: dict) -> tuple[int | None, int | None]:
    """First-half offensive plays of the away and home teams from ESPN's game summary (football only)."""
    event_id = str(event.get("event_id") or "")
    path = ESPN_CORE.get(league, "").replace("/leagues/", "/")
    if league not in ("nfl", "ncaaf") or not event_id.isdigit():
        return None, None
    summary = _fetch_json(get, f"https://site.api.espn.com/apis/site/v2/sports/{path}/summary?event={event_id}")
    comp = (((summary or {}).get("header") or {}).get("competitions") or [{}])[0]
    if str(((summary or {}).get("header") or {}).get("id") or "") != event_id or not status_is_halftime(comp.get("status") or {}):
        return None, None
    situation = event.get("situation") or {}
    ids = {"away": str(situation.get("away_espn_id") or ""), "home": str(situation.get("home_espn_id") or "")}
    plays = {}
    for box in ((summary.get("boxscore") or {}).get("teams") or []):
        team_id, side = str((box.get("team") or {}).get("id") or ""), box.get("homeAway")
        if ids["away"] and ids["home"]:
            side = "away" if team_id == ids["away"] else "home" if team_id == ids["home"] else None
        if side in ("away", "home"):
            plays[side] = _box_plays({s.get("name"): s.get("displayValue") for s in box.get("statistics") or []})
    return plays.get("away"), plays.get("home")


def _record_line_history(conn: sqlite3.Connection, game_id: int, now: str, second: dict) -> None:
    """Store a halftime 2H line only when it differs from the last one stored for that game and market."""
    away = second["away"]
    for market, value in (("spread", away), ("total", second["total"])):
        if value is None:
            continue
        last = conn.execute("SELECT line FROM second_half_line_history WHERE game_id = ? AND market = ? "
                            "ORDER BY seen_at DESC LIMIT 1", (game_id, market)).fetchone()
        if last is None or float(last[0]) != float(value):
            conn.execute("INSERT OR IGNORE INTO second_half_line_history(game_id, market, line, seen_at) "
                         "VALUES (?, ?, ?, ?)", (game_id, market, float(value), now))


def _log_mgm_half_misses(conn: sqlite3.Connection, league: str, games: list[dict], lines: dict, notes: dict,
                         error: str | None, now: str) -> None:
    """At halftime, keep what BetMGM returned for each game that got no 2H line from it (latest reading per
    game): how many fixtures it listed, the matched fixture and the board's market names. NCAAF has no ESPN
    2H props, so this is how a missing 2H line is diagnosed later."""
    conn.execute("CREATE TABLE IF NOT EXISTS betmgm_half_misses (game_id INTEGER PRIMARY KEY, league TEXT, "
                 "captured_at TEXT, detail TEXT)")
    for game in games:
        got = lines.get(int(game["id"])) or {}
        if any(got.get(k) is not None for k in ("away", "home", "total")):
            conn.execute("DELETE FROM betmgm_half_misses WHERE game_id = ?", (int(game["id"]),))
            continue
        detail = {"error": error, **(notes.get(int(game["id"])) or {})}
        conn.execute("INSERT INTO betmgm_half_misses(game_id, league, captured_at, detail) VALUES (?, ?, ?, ?) "
                     "ON CONFLICT(game_id) DO UPDATE SET captured_at=excluded.captured_at, detail=excluded.detail",
                     (int(game["id"]), league, now, json.dumps(detail, ensure_ascii=False)))


def _store_halftime_snapshots(conn: sqlite3.Connection, league: str, scored: dict, verified_ids: set[int],
                              now: str, get, mgm_second: dict[int, dict] | None = None) -> int:
    _ensure_half_schemas(conn)
    conn.execute(LINE_HISTORY_SCHEMA)
    saved = 0
    for game_id, event in scored.items():
        if game_id not in verified_ids or event.get("state") != "in" or event.get("is_halftime") is not True:
            continue
        away_score, home_score = event.get("away_score"), event.get("home_score")
        if away_score is None or home_score is None:
            continue
        first, second = _halftime_odds(get, league, event)
        first_source = "ESPN" if _has_half_line(first) else None
        second_source = "ESPN" if _has_half_line(second) else None
        if league == "ncaaf":
            stored_first, stored_source = _stored_first_half(conn, game_id)
            first, first_source = _merge_half(first, stored_first, "ESPN", stored_source or "BetMGM")
        mgm = (mgm_second or {}).get(game_id, {})
        spread_source = ("ESPN" if second.get("away") is not None or second.get("home") is not None else
                         "BetMGM" if mgm.get("away") is not None or mgm.get("home") is not None else None)
        total_source = "ESPN" if second.get("total") is not None else "BetMGM" if mgm.get("total") is not None else None
        # Keep both sides of a spread from the same quote, rather than mixing opposing books' prices.
        if spread_source == "BetMGM":
            second["away"], second["home"] = mgm.get("away"), mgm.get("home")
        if total_source == "BetMGM":
            second["total"] = mgm.get("total")
        second_source = " + ".join(dict.fromkeys(x for x in (spread_source, total_source) if x)) or None
        _record_line_history(conn, game_id, now, second)
        stored_plays = conn.execute("SELECT away_plays_1h, home_plays_1h FROM second_half_snapshots WHERE game_id = ?",
                                    (game_id,)).fetchone()
        plays = (stored_plays if stored_plays and None not in stored_plays
                 else _halftime_plays(get, league, event) if league in ("nfl", "ncaaf") else (None, None))
        values = (game_id, league, event["event_id"], now, away_score, home_score,
                  first["away"], first["home"], first["total"],
                  second["away"], second["home"], second["total"], first_source, second_source,
                  spread_source, total_source, plays[0], plays[1])
        conn.execute(
            "INSERT INTO second_half_snapshots(game_id, league, espn_event_id, captured_at, away_score_1h, "
            "home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, "
            "second_spread_home, second_total, first_source, second_source, second_spread_source, second_total_source, "
            "away_plays_1h, home_plays_1h) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            # lines are locked at their first sighting (the run that sends the Telegram alert); later halftime
            # polls only fill a line that was still missing, so grading uses the line that was announced
            "ON CONFLICT(game_id) DO UPDATE SET captured_at=excluded.captured_at, "
            "away_score_1h=excluded.away_score_1h, home_score_1h=excluded.home_score_1h, "
            "first_spread_away=COALESCE(second_half_snapshots.first_spread_away, excluded.first_spread_away), "
            "first_spread_home=COALESCE(second_half_snapshots.first_spread_home, excluded.first_spread_home), "
            "first_total=COALESCE(second_half_snapshots.first_total, excluded.first_total), "
            "second_spread_away=CASE WHEN second_half_snapshots.second_spread_home IS NOT NULL AND "
            "(second_half_snapshots.second_spread_source IS NULL OR second_half_snapshots.second_spread_source != excluded.second_spread_source) "
            "THEN second_half_snapshots.second_spread_away ELSE COALESCE(second_half_snapshots.second_spread_away, excluded.second_spread_away) END, "
            "second_spread_home=CASE WHEN second_half_snapshots.second_spread_away IS NOT NULL AND "
            "(second_half_snapshots.second_spread_source IS NULL OR second_half_snapshots.second_spread_source != excluded.second_spread_source) "
            "THEN second_half_snapshots.second_spread_home ELSE COALESCE(second_half_snapshots.second_spread_home, excluded.second_spread_home) END, "
            "second_total=COALESCE(second_half_snapshots.second_total, excluded.second_total), "
            "first_source=COALESCE(second_half_snapshots.first_source, excluded.first_source), "
            "second_source=CASE WHEN second_half_snapshots.second_source IS NULL THEN excluded.second_source "
            "WHEN excluded.second_source IS NULL OR instr(second_half_snapshots.second_source, excluded.second_source) > 0 "
            "THEN second_half_snapshots.second_source ELSE second_half_snapshots.second_source || ' + ' || excluded.second_source END, "
            "second_spread_source=CASE WHEN second_half_snapshots.second_spread_away IS NOT NULL OR "
            "second_half_snapshots.second_spread_home IS NOT NULL THEN second_half_snapshots.second_spread_source "
            "ELSE excluded.second_spread_source END, "
            "second_total_source=CASE WHEN second_half_snapshots.second_total IS NOT NULL "
            "THEN second_half_snapshots.second_total_source ELSE excluded.second_total_source END, "
            "away_plays_1h=COALESCE(second_half_snapshots.away_plays_1h, excluded.away_plays_1h), "
            "home_plays_1h=COALESCE(second_half_snapshots.home_plays_1h, excluded.home_plays_1h)", values)
        saved += 1
    return saved


def _iso(ts) -> str:
    return pd.Timestamp(ts).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _picked(conn: sqlite3.Connection, league: str, lo: str, hi: str, ungraded: bool, extra_game_ids=()) -> list[dict]:
    extra = "AND (status IS NULL OR status != 'complete') " if ungraded else ""
    tracked = "EXISTS (SELECT 1 FROM picks p WHERE p.game_id = g.id)"
    owner_ids = tuple(extra_game_ids)
    if owner_ids:
        tracked = f"({tracked} OR g.id IN ({','.join('?' for _ in owner_ids)}))"
    rows = conn.execute(
        "SELECT id, start_time, home_name, away_name FROM games g WHERE league = ? AND start_time > ? "
        f"AND start_time <= ? {extra}AND {tracked}", (league, lo, hi, *owner_ids))
    return [dict(r) for r in rows]


def collect_espn(conn: sqlite3.Connection, league: str, now: str, get=requests.get, lines: bool = True, extra_game_ids=()) -> dict:
    """Lines for picked games about to start (unless lines=False), scores for picked games that started."""
    _ensure_live_schema(conn)
    conn.execute(ID_SCHEMA)
    conn.execute(DETAIL_SCHEMA)
    _ensure_half_schemas(conn)
    t = pd.Timestamp(now)
    # ungraded only: a final ESPN once missed (or that came before ESPN grading) is still picked up later
    started = _picked(conn, league, _iso(t - pd.Timedelta(days=BACKFILL_DAYS)), now, ungraded=True, extra_game_ids=extra_game_ids)
    upcoming = _picked(conn, league, now, _iso(t + pd.Timedelta(hours=LINE_LEAD_H)), ungraded=False) if lines else []
    counts = {"lines": 0, "priced_of": len(upcoming), "live": 0, "final": 0, "scored_of": len(started),
              "halftime_saved": 0, "half_pregame_saved": 0}
    if league not in ESPN or not (started or upcoming):
        return counts
    dates = sorted({pd.Timestamp(g["start_time"]).tz_convert(TZ).strftime("%Y%m%d") for g in started + upcoming})
    events = []
    for d in dates:
        try:
            r = get(ESPN[league].format(d=d), timeout=30, headers={"User-Agent": "actions-tracker/1.0"})
        except requests.RequestException as e:
            raise LiveError(type(e).__name__) from None
        if r.status_code != 200:
            raise LiveError(f"HTTP {r.status_code}")
        events += parse_scoreboard(r.json())
    # lines only before kickoff (upsert_lines ignores started games), so the last write is the closing line
    priced = match_events(upcoming, [e for e in events if e["state"] == "pre"]) if upcoming else {}
    db.upsert_lines(conn, [{**x, "game_id": gid, "tickets_pct": None, "money_pct": None}
                           for gid, e in priced.items() for x in e["lines"]], now, source="ESPN")
    # ESPN's NCAAF feed has no period props. Save the exact BetMGM 1H board while the game is still upcoming,
    # so it is available when the short-lived 2H board opens at halftime.
    try:
        counts["half_pregame_saved"] = _store_pregame_half_lines(conn, league, upcoming, now, get)
    except Exception:  # noqa: BLE001 - BetMGM is an odds fallback, never a score dependency
        pass
    if priced and league in ("nfl", "ncaaf"):  # game-time weather for the decision card; never fails the run
        try:
            starts = {g["id"]: g["start_time"] for g in upcoming}
            store_weather(conn, {gid: {"start_time": starts[gid], "venue": e.get("venue")} for gid, e in priced.items()},
                          now, get=get)
        except Exception:  # noqa: BLE001
            pass
        try:  # opening lines, rest days and quarterback status for the "Tín hiệu" column
            store_open(conn, {gid: e.get("open") or [] for gid, e in priced.items()}, now)
            store_context(conn, league, {gid: {"event_id": e["event_id"], "start_time": starts[gid]}
                                         for gid, e in priced.items()}, now, get=get)
        except Exception:  # noqa: BLE001
            pass
    scored = match_events(started, events) if started else {}
    # Browser polling can reuse a verified ESPN id without fuzzy-matching college team names.
    # Preserve the collector's existing score matching, but only retain exact normalized pairs here.
    games = {g["id"]: g for g in started + upcoming}
    ids = []
    for gid, event in (priced | scored).items():
        game = games[gid]
        event_id = event.get("event_id") or ""
        home, away = normalize(game.get("home_name")), normalize(game.get("away_name"))
        if (str(event_id).isdigit() and home and away
                and home == normalize(event.get("home_name")) and away == normalize(event.get("away_name"))):
            ids.append((gid, str(event_id)))
    conn.executemany("INSERT INTO live_game_ids(game_id, espn_event_id) VALUES (?, ?) "
                     "ON CONFLICT(game_id) DO UPDATE SET espn_event_id=excluded.espn_event_id", ids)
    try:  # A venue must be assigned only to an exact, verified ESPN team pair.
        verified = {gid for gid, _ in ids}
        store_venues(conn, {gid: event.get("venue") for gid, event in (priced | scored).items()
                            if gid in verified}, now)
    except Exception:  # noqa: BLE001 - metadata should never stop live scores
        pass
    mgm_second = {}
    halftime_ids = {gid for gid, event in scored.items() if event.get("state") == "in" and event.get("is_halftime") is True}
    if league in ("nfl", "ncaaf", "nba") and halftime_ids:
        mgm_games, notes, error = [games[gid] for gid in halftime_ids if gid in games], {}, None
        try:
            mgm_second = betmgm.half_lines(get, league, mgm_games, "2nd", notes=notes)
        except Exception as exc:  # noqa: BLE001
            error = type(exc).__name__
        try:
            _log_mgm_half_misses(conn, league, mgm_games, mgm_second, notes, error, now)
        except Exception:  # noqa: BLE001 - a diagnostic log never stops live scores
            pass
    counts["halftime_saved"] = _store_halftime_snapshots(
        conn, league, scored, {gid for gid, _ in ids}, now, get, mgm_second=mgm_second)
    rows = [(gid, e["away_score"], e["home_score"], e["state"], e["detail"], now, "ESPN") for gid, e in scored.items()
            if e["state"] in ("in", "post")]
    conn.executemany(
        "INSERT INTO live_scores(game_id, away_score, home_score, state, detail, updated_at, source) VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(game_id) DO UPDATE SET away_score=excluded.away_score, home_score=excluded.home_score, "
        "state=excluded.state, detail=excluded.detail, updated_at=excluded.updated_at, source='ESPN'", rows)
    conn.executemany("INSERT INTO live_details(game_id, details_json) VALUES (?, ?) "
                     "ON CONFLICT(game_id) DO UPDATE SET details_json=excluded.details_json",
                     [(gid, json.dumps(e["situation"], ensure_ascii=False, allow_nan=False))
                      for gid, e in scored.items() if e["state"] in ("in", "post")])
    finals = [(e["home_score"], e["away_score"], gid) for gid, e in scored.items()
              if e["state"] == "post" and e["home_score"] is not None and e["away_score"] is not None]
    conn.executemany("UPDATE games SET status = 'complete', home_score = ?, away_score = ? "
                     "WHERE id = ? AND (status IS NULL OR status != 'complete')", finals)
    conn.commit()
    from actions_tracker import live_analysis
    live_analysis.collect(conn, scored, {gid for gid, _ in ids}, games, now, get, league)
    try:  # Score writes complete before this optional, rate-limited enrichment.
        from actions_tracker.player_rankings import collect_player_rankings
        collect_player_rankings(conn, league, now, get=get)
    except Exception:  # noqa: BLE001 - ranking failure never prevents scores
        pass
    counts.update(lines=sum(1 for e in priced.values() if e["lines"]),
                  live=sum(1 for r in rows if r[3] == "in"), final=len(finals))
    return counts


def collect_live(conn: sqlite3.Connection, league: str, now: str, get=requests.get) -> int:
    """How many started games got a live or final score (lines are refreshed too)."""
    c = collect_espn(conn, league, now, get=get)
    return c["live"] + c["final"]


LIVE_GAME_COLS = ["game_id", "league", "start_time", "home_name", "away_name", "home_abbr", "away_abbr",
                  "espn_event_id"]


def live_games_table(conn: sqlite3.Connection, now: str, extra_game_ids=None) -> pd.DataFrame:
    """Unfinished tracked games the open dashboard may poll directly; never changes the database.

    Normally a game is tracked because Action Network has at least one pick for it. ``extra_game_ids``
    lets an explicitly configured owner ticket opt in even when that external pick feed is empty.
    """
    has_ids = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_game_ids'").fetchone()
    id_column = "i.espn_event_id" if has_ids else "NULL AS espn_event_id"
    join = "LEFT JOIN live_game_ids i ON i.game_id = g.id " if has_ids else ""
    t = pd.Timestamp(now)
    owner_ids = sorted({int(game_id) for game_id in (extra_game_ids or [])})
    placeholders = ",".join("?" for _ in owner_ids)
    tracked = "EXISTS (SELECT 1 FROM picks p WHERE p.game_id = g.id)"
    if owner_ids:
        tracked = f"({tracked} OR g.id IN ({placeholders}))"
    rows = conn.execute(
        "SELECT g.id AS game_id, g.league, g.start_time, g.home_name, g.away_name, g.home_abbr, g.away_abbr, "
        f"{id_column} FROM games g {join}"
        "WHERE g.league IN ('nfl', 'ncaaf', 'nba') AND (g.status IS NULL OR g.status != 'complete') "
        "AND g.start_time > ? AND g.start_time <= ? "
        f"AND {tracked} ORDER BY g.start_time, g.id",
        (_iso(t - pd.Timedelta(hours=GAME_HOURS)), _iso(t + pd.Timedelta(hours=LINE_LEAD_H)), *owner_ids))
    return pd.DataFrame([dict(r) for r in rows], columns=LIVE_GAME_COLS)


SCORE_COLS = ["game_id", "away_score", "home_score", "state", "detail", "graded", "updated_at", "situation", "source"]

SECOND_HALF_COLS = ["game_id", "league", "espn_event_id", "captured_at", "away_score_1h", "home_score_1h",
                    "first_spread_away", "first_spread_home", "first_total", "second_spread_away",
                    "second_spread_home", "second_total", "first_source", "second_source",
                    "second_spread_source", "second_total_source", "away_plays_1h", "home_plays_1h"]


def second_half_table(conn: sqlite3.Connection) -> pd.DataFrame:
    """Persisted halftime score and exact ESPN/BetMGM half markets for NFL, NCAAF and NBA."""
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='second_half_snapshots'").fetchone()
    if not exists:
        return pd.DataFrame(columns=SECOND_HALF_COLS)
    _ensure_half_schemas(conn)
    rows = [dict(row) for row in conn.execute(
        "SELECT game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, first_spread_away, "
        "first_spread_home, first_total, second_spread_away, second_spread_home, second_total, "
        "first_source, second_source, second_spread_source, second_total_source, away_plays_1h, home_plays_1h "
        "FROM second_half_snapshots ORDER BY captured_at DESC, game_id DESC")]
    return pd.DataFrame(rows, columns=SECOND_HALF_COLS)


def scores_table(conn: sqlite3.Connection, now: str) -> pd.DataFrame:
    """Score per game of the last days: graded final first, else the live score."""
    _ensure_live_schema(conn)
    has_details = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_details'").fetchone()
    details_column = "d.details_json" if has_details else "NULL AS details_json"
    details_join = "LEFT JOIN live_details d ON d.game_id = g.id " if has_details else ""
    since = (pd.Timestamp(now) - pd.Timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    rows = []
    for r in conn.execute(
            "SELECT g.id, g.status, g.away_score, g.home_score, l.away_score AS la, l.home_score AS lh, l.state, l.detail, l.updated_at, l.source, "
            f"{details_column} FROM games g LEFT JOIN live_scores l ON l.game_id = g.id {details_join}"
            "WHERE g.start_time >= ? AND g.start_time <= ?",
            (since, now)):
        r = dict(r)
        try:
            situation = json.loads(r["details_json"]) if r["details_json"] else None
        except (TypeError, json.JSONDecodeError):
            situation = None
        if not isinstance(situation, dict):
            situation = None
        if r["status"] == "complete" and r["away_score"] is not None:
            rows.append({"game_id": r["id"], "away_score": r["away_score"], "home_score": r["home_score"],
                         "state": "final", "detail": "Hết trận", "graded": True, "updated_at": r["updated_at"],
                         "situation": situation, "source": r["source"] or "ESPN"})
        elif r["la"] is not None:
            rows.append({"game_id": r["id"], "away_score": r["la"], "home_score": r["lh"],
                         "state": "final" if r["state"] == "post" else "live", "detail": r["detail"], "graded": False,
                         "updated_at": r["updated_at"], "situation": situation, "source": r["source"] or "ESPN"})
    return pd.DataFrame(rows, columns=SCORE_COLS)
