"""Nightly cleanup of data/actions.db on the phone: drop what nothing reads and give the space back.

GitHub refuses files over 100 MiB and every collection run commits the whole file, so its size also decides how
much the phone writes and uploads each day. Picks, results, line moves, splits and news are never removed.
"""
import shutil
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
NIGHT_HOURS = (3, 4, 5)      # after the last West Coast final, before the first European kickoff
DONE_KEY = "db_cleaned_on"
KEEP_DAYS = 2
# "This address was read at ..." notes; the collectors only ask whether that was less than an hour ago.
SCAN_CACHES = ("match_news_refresh", "media_ats_refresh", "media_picks_refresh")
VACUUM_FREE_SHARE = 0.10

# Inside a run of identical quotes only the first and last rows carry information: when the price appeared and when
# it was last seen. Every change, each game's opening and closing quote, and both ends of every run stay.
_REPEATED_LINES = """DELETE FROM line_snapshots WHERE rowid IN (
    SELECT rowid FROM (
        SELECT s.rowid, s.line, s.odds, s.tickets_pct, s.money_pct, s.source,
               ROW_NUMBER() OVER w AS seq,
               LAG(s.rowid) OVER w AS prev_id, LEAD(s.rowid) OVER w AS next_id
        FROM line_snapshots s JOIN games g ON g.id = s.game_id
        WHERE julianday(g.start_time) < julianday(?)
        WINDOW w AS (PARTITION BY s.game_id, s.market, s.side ORDER BY s.captured_at)
    ) x
    WHERE EXISTS (SELECT 1 FROM line_snapshots p WHERE p.rowid = x.prev_id AND p.line IS x.line AND p.odds IS x.odds
                  AND p.tickets_pct IS x.tickets_pct AND p.money_pct IS x.money_pct AND p.source IS x.source)
      AND EXISTS (SELECT 1 FROM line_snapshots n WHERE n.rowid = x.next_id AND n.line IS x.line AND n.odds IS x.odds
                  AND n.tickets_pct IS x.tickets_pct AND n.money_pct IS x.money_pct AND n.source IS x.source))"""


def _utc(now: str) -> datetime:
    return datetime.fromisoformat(now.replace("Z", "+00:00"))


def clean(conn: sqlite3.Connection, now: str) -> dict:
    """Remove stale scan notes and repeated quotes of games that started over KEEP_DAYS ago."""
    before = (_utc(now) - timedelta(days=KEEP_DAYS)).isoformat()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.commit()
    try:
        notes = sum(conn.execute(f"DELETE FROM {t} WHERE julianday(attempted_at) < julianday(?)", (before,)).rowcount
                    for t in SCAN_CACHES if t in tables)
        lines = conn.execute(_REPEATED_LINES, (before,)).rowcount
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise
    return {"scan_notes": notes, "repeated_lines": lines}


def _shrink(conn: sqlite3.Connection, path: Path) -> None:
    """Rewrite the file when enough of it is empty and the disk has room for the temporary copies."""
    pages = conn.execute("PRAGMA page_count").fetchone()[0]
    empty = conn.execute("PRAGMA freelist_count").fetchone()[0]
    if empty >= pages * VACUUM_FREE_SHARE and shutil.disk_usage(path.parent).free > 4 * path.stat().st_size:
        conn.execute("VACUUM")


def nightly(conn: sqlite3.Connection, db_path: Path, now: str) -> dict | None:
    """Once per ET night. Returns what was removed, or None when it is not time or already done."""
    from actions_tracker import db

    local = _utc(now).astimezone(ET)
    day = local.date().isoformat()
    if local.hour not in NIGHT_HOURS or db.get_meta(conn, DONE_KEY) == day:
        return None
    path = Path(db_path)
    size = path.stat().st_size
    out = clean(conn, now)
    db.set_meta(conn, DONE_KEY, day)
    _shrink(conn, path)
    return out | {"before_mb": size / 1e6, "after_mb": path.stat().st_size / 1e6}
