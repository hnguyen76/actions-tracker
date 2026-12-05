"""Import the owner's private WagerHub score feed with strict, exact matching.

WagerHub wins only when its private snapshot is fresh and both teams match in
away@home order. ESPN remains the fallback for every missing or ambiguous row.
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import pandas as pd

from actions_tracker.matching import normalize

MAX_AGE_MINUTES = 8
LIVE_FILE = Path("data/private/wagerhub_live.json")
PERIOD_LINES_FILE = Path("data/private/wagerhub_period_lines.json")
PERIOD_LOCK_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS second_half_source_locks("
    "game_id INTEGER NOT NULL, market TEXT NOT NULL CHECK(market IN ('spread','total')), "
    "source TEXT NOT NULL, locked_at TEXT NOT NULL, PRIMARY KEY(game_id,market))"
)


def _field(row: dict, names: tuple[str, ...]):
    for key, value in row.items():
        clean = re.sub(r"[^a-z0-9]+", " ", str(key).lower()).strip()
        if any(name == clean or name in clean for name in names):
            return value
    return None


def _event(row: dict, captured_at: str) -> dict | None:
    matchup = str(_field(row, ("match", "matchup", "event", "game", "teams", "description")) or "").strip()
    parts = re.split(r"\s+(?:@|at)\s+", matchup, maxsplit=1, flags=re.I)
    if len(parts) != 2:
        return None  # "vs" orientation is not safe enough to overwrite a score
    score_text = str(_field(row, ("score", "current score", "result")) or "")
    score = re.search(r"(?<!\d)(\d{1,3})\s*[-:]\s*(\d{1,3})(?!\d)", score_text)
    if not score:
        return None
    status = " ".join(str(x) for x in (_field(row, ("status", "state", "period", "clock")), row.get("_source"))).lower()
    if re.search(r"\b(scheduled|pregame|not started|upcoming)\b", status):
        return None
    if score.group(1) == "0" and score.group(2) == "0" and not re.search(
            r"\b(live|in play|1st|2nd|3rd|4th|q[1-4]|half|ot|final|finished|complete|ended)\b", status):
        return None
    state = "post" if re.search(r"\b(final|finished|complete|ended)\b", status) else "in"
    return {"away_name": parts[0].strip(), "home_name": parts[1].strip(),
            "away_score": int(score.group(1)), "home_score": int(score.group(2)),
            "state": state, "detail": str(_field(row, ("detail", "status", "period", "clock")) or "Live"),
            "captured_at": captured_at}


def load_events(root: Path, now: str) -> list[dict]:
    path = Path(root) / LIVE_FILE
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text("utf-8"))
        captured = str(payload["updated_at"])
        age = pd.Timestamp(now) - pd.Timestamp(captured)
        if age < pd.Timedelta(0) or age > pd.Timedelta(minutes=MAX_AGE_MINUTES):
            return []
        return [event for row in payload.get("records", []) if isinstance(row, dict)
                if (event := _event(row, captured)) is not None]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def apply_scores(conn: sqlite3.Connection, root: Path, now: str) -> dict:
    events = load_events(root, now)
    if not events:
        return {"available": 0, "matched": 0, "live": 0, "final": 0}
    conn.execute("CREATE TABLE IF NOT EXISTS live_scores(game_id INTEGER PRIMARY KEY, away_score INTEGER, "
                 "home_score INTEGER, state TEXT, detail TEXT, updated_at TEXT, source TEXT)")
    columns = {row[1] for row in conn.execute("PRAGMA table_info(live_scores)")}
    if "source" not in columns:
        conn.execute("ALTER TABLE live_scores ADD COLUMN source TEXT")
    start = (pd.Timestamp(now) - pd.Timedelta(hours=16)).isoformat().replace("+00:00", "Z")
    end = (pd.Timestamp(now) + pd.Timedelta(hours=2)).isoformat().replace("+00:00", "Z")
    games = [dict(row) for row in conn.execute(
        "SELECT id, away_name, home_name, away_abbr, home_abbr, status, start_time FROM games "
        "WHERE (status IS NULL OR status != 'complete') AND start_time >= ? AND start_time <= ?", (start, end))]
    by_pair = {}
    for game in games:
        for away, home in ((game.get("away_name"), game.get("home_name")),
                           (game.get("away_abbr"), game.get("home_abbr"))):
            pair = (normalize(away), normalize(home))
            if pair[0] and pair[1]:
                by_pair.setdefault(pair, []).append(game)
    matched = []
    for event in events:
        candidates = list({int(game["id"]): game for game in
                           by_pair.get((normalize(event["away_name"]), normalize(event["home_name"])), [])}.values())
        if len(candidates) == 1:
            matched.append((candidates[0], event))
    safe = []
    for game, event in matched:
        old = conn.execute("SELECT away_score,home_score,state,updated_at FROM live_scores WHERE game_id=?",
                           (game["id"],)).fetchone()
        # Never let a delayed/private snapshot move a live game backwards or reopen a final. ESPN remains
        # visible until WagerHub catches up; this is the main protection against a stale book screen.
        if old:
            if old[2] == "post" and event["state"] != "post":
                continue
            if old[0] is not None and old[1] is not None:
                if event["away_score"] < old[0] or event["home_score"] < old[1]:
                    continue
        safe.append((game, event))
    rows = [(game["id"], event["away_score"], event["home_score"], event["state"],
             event["detail"], event["captured_at"], "WagerHub") for game, event in safe]
    conn.executemany(
        "INSERT INTO live_scores(game_id, away_score, home_score, state, detail, updated_at, source) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(game_id) DO UPDATE SET "
        "away_score=excluded.away_score, home_score=excluded.home_score, state=excluded.state, "
        "detail=excluded.detail, updated_at=excluded.updated_at, source='WagerHub'", rows)
    finals = [(event["home_score"], event["away_score"], game["id"]) for game, event in safe
              if event["state"] == "post"]
    conn.executemany("UPDATE games SET status='complete', home_score=?, away_score=? WHERE id=?", finals)
    conn.commit()
    return {"available": len(events), "matched": len(safe),
            "live": sum(event["state"] == "in" for _, event in safe), "final": len(finals)}


def _number(value) -> float | None:
    text = str(value or "").replace("−", "-").replace(",", ".")
    found = re.findall(r"[-+]?\d+(?:\.\d+)?", text)
    return float(found[-1]) if found else None


def _period_records(root: Path, now: str) -> list[dict]:
    path = Path(root) / PERIOD_LINES_FILE
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text("utf-8"))
        age = pd.Timestamp(now) - pd.Timestamp(payload["updated_at"])
        if age < pd.Timedelta(0) or age > pd.Timedelta(minutes=MAX_AGE_MINUTES):
            return []
        return [{**row, "_captured_at": str(payload["updated_at"])} for row in payload.get("records", [])
                if isinstance(row, dict) and str(row.get("period", "")).upper() == "2H"]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _pair(value) -> tuple[str, str] | None:
    parts = re.split(r"\s+(?:@|at)\s+", str(value or "").strip(), maxsplit=1, flags=re.I)
    return (normalize(parts[0]), normalize(parts[1])) if len(parts) == 2 else None


def _best(rows: list[dict]) -> dict | None:
    """Main market row: American price nearest -110; stable first row when the book omits a price."""
    priced = [(abs(abs(price) - 110), index, row) for index, row in enumerate(rows)
              if (price := _number(row.get("odds"))) is not None]
    return min(priced, default=(0, 0, rows[0] if rows else None))[2]


def apply_period_lines(conn: sqlite3.Connection, root: Path, now: str) -> dict:
    """Make a fresh, exact WagerHub 2H board authoritative for already-verified halftime snapshots."""
    records = _period_records(root, now)
    if not records:
        return {"available": 0, "matched": 0, "updated": 0}
    from actions_tracker import live  # local import: live does not depend on this private optional feed
    from actions_tracker.analysis.second_half import ensure_decision_schema
    live._ensure_half_schemas(conn)
    conn.execute(live.LINE_HISTORY_SCHEMA)
    conn.execute(PERIOD_LOCK_SCHEMA)
    ensure_decision_schema(conn)
    games = [dict(row) for row in conn.execute(
        "SELECT s.game_id,s.captured_at,s.second_spread_away,s.second_spread_home,s.second_total,s.second_source,"
        "g.away_name,g.home_name,g.away_abbr,g.home_abbr FROM second_half_snapshots s "
        "JOIN games g ON g.id=s.game_id WHERE s.captured_at = ?", (now,))]
    aliases: dict[tuple[str, str], list[dict]] = {}
    for game in games:
        for away, home in ((game.get("away_name"), game.get("home_name")),
                           (game.get("away_abbr"), game.get("home_abbr"))):
            key = (normalize(away), normalize(home))
            if all(key):
                aliases.setdefault(key, []).append(game)
    grouped: dict[int, list[dict]] = {}
    for row in records:
        candidates = list({int(game["game_id"]): game for game in aliases.get(_pair(row.get("matchup")), [])}.values())
        if len(candidates) == 1:
            grouped.setdefault(int(candidates[0]["game_id"]), []).append(row)
    updated = 0
    for game_id, rows in grouped.items():
        game = next(game for game in games if int(game["game_id"]) == game_id)
        away_names = {normalize(game.get("away_name")), normalize(game.get("away_abbr"))}
        home_names = {normalize(game.get("home_name")), normalize(game.get("home_abbr"))}
        belongs = lambda row, names: any(name and (normalize(row.get("selection")) == name
                                                   or normalize(row.get("selection")).startswith(name + " "))
                                         for name in names)
        spread = [row for row in rows if row.get("market") == "spread" and _number(row.get("line")) is not None]
        away_rows = [row for row in spread if belongs(row, away_names)]
        home_rows = [row for row in spread if belongs(row, home_names)]
        away = _number((_best(away_rows) or {}).get("line"))
        home = _number((_best(home_rows) or {}).get("line"))
        if away is not None and home is not None and abs(away + home) > 0.001:
            away = home = None
        total_rows = [row for row in rows if row.get("market") == "total" and _number(row.get("line")) is not None]
        total = _number((_best(total_rows) or {}).get("line"))
        if away is None and home is None and total is None:
            continue
        # A collector may run every few seconds against the same private snapshot. Record only a genuine
        # numeric move; a repeated timestamp/line must never become a false Telegram line-change alert.
        seen = str(rows[0].get("_captured_at") or now)
        live._record_line_history(conn, game_id, seen, {"away": away, "home": home, "total": total})
        # ESPN/BetMGM is only the fallback. The first fresh WagerHub quote is the source lock for each market
        # and may replace a provisional fallback decision. Telegram delivery is a separate commit point only
        # for a fallback decision that was already announced: after that we preserve the announced decision
        # for an auditable forward record, while the current board/history may show WagerHub evidence.
        old_source = str(game.get("second_source") or "").strip()
        locked = {str(row[0]) for row in conn.execute(
            "SELECT market FROM second_half_source_locks WHERE game_id=? AND source='WagerHub'", (game_id,))}
        # Legacy rows had one source label shared by both markets, and decisions copied that same ambiguous
        # label. Do not infer per-market locks from either one: the next fresh exact WagerHub quote establishes
        # the first reliable lock for each market.
        first_spread = (away is not None or home is not None) and "spread" not in locked
        first_total = total is not None and "total" not in locked
        use_away, use_home = (away, home) if first_spread else (None, None)
        use_total = total if first_total else None
        if any(value is not None for value in (use_away, use_home, use_total)):
            if first_spread:
                conn.execute("INSERT OR IGNORE INTO second_half_source_locks VALUES (?,?,?,?)",
                             (game_id, "spread", "WagerHub", seen))
                locked.add("spread")
            if first_total:
                conn.execute("INSERT OR IGNORE INTO second_half_source_locks VALUES (?,?,?,?)",
                             (game_id, "total", "WagerHub", seen))
                locked.add("total")
            present_spread = first_spread or game.get("second_spread_away") is not None \
                or game.get("second_spread_home") is not None
            present_total = first_total or game.get("second_total") is not None
            retained_fallback = (present_spread and "spread" not in locked) or \
                (present_total and "total" not in locked)
            fallback = " + ".join(part.strip() for part in old_source.split("+")
                                  if part.strip() and part.strip() != "WagerHub")
            source = f"WagerHub + {fallback or 'ESPN'}" if retained_fallback else "WagerHub"
            conn.execute(
                "UPDATE second_half_snapshots SET captured_at=?,"
                "second_spread_away=CASE WHEN ? THEN ? ELSE second_spread_away END,"
                "second_spread_home=CASE WHEN ? THEN ? ELSE second_spread_home END,"
                "second_total=COALESCE(?,second_total),second_source=?,"
                "second_spread_source=CASE WHEN ? IS NOT NULL OR ? IS NOT NULL THEN 'WagerHub' ELSE second_spread_source END,"
                "second_total_source=CASE WHEN ? IS NOT NULL THEN 'WagerHub' ELSE second_total_source END "
                "WHERE game_id=?",
                (now, first_spread, use_away, first_spread, use_home, use_total, source, use_away, use_home, use_total, game_id))

            # Replace only provisional fallback decisions. If Telegram already announced a market, changing
            # it would silently rewrite the line the owner may have actually bet. Failed/disabled alerts leave
            # no row, so the retry naturally upgrades to WagerHub first.
            alerted = set()
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='second_half_alerts'").fetchone():
                alerted = {str(row[0]) for row in conn.execute(
                    "SELECT market FROM second_half_alerts WHERE game_id=?", (game_id,))}
            if first_spread and "spread" not in alerted:
                decision = conn.execute(
                    "SELECT pick_side FROM second_half_decisions WHERE game_id=? AND market='spread'",
                    (game_id,)).fetchone()
                if decision:
                    own_line = use_away if str(decision[0]) == "away" else use_home
                    if own_line is not None:
                        conn.execute(
                            "UPDATE second_half_decisions SET line=?,second_source='WagerHub',decided_at=? "
                            "WHERE game_id=? AND market='spread'",
                            (own_line, seen, game_id))
            if first_total and use_total is not None and "total" not in alerted:
                conn.execute(
                    "UPDATE second_half_decisions SET line=?,second_source='WagerHub',decided_at=? "
                    "WHERE game_id=? AND market='total'",
                    (use_total, seen, game_id))
            updated += 1
    conn.commit()
    return {"available": len(records), "matched": len(grouped), "updated": updated}
