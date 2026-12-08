"""Collect independently labeled NFL sportsbook boards, published reports and contest picks."""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

from actions_tracker import (
    splits_covers, splits_espn_pickem, splits_fox, splits_sbd, splits_scoresandodds, splits_vsin,
    splits_wagertalk, splits_yahoo_pickem,
)
from actions_tracker.public_split_store import store_public_splits

_LOG = logging.getLogger(__name__)
# One entry per underlying source. A mirror of an existing sportsbook is not a new sample.
BOARDS = {
    "circa": ("VSiN", "sportsbook", "board", splits_vsin.fetch_splits),
    "covers": ("Covers", "community", "board", splits_covers.fetch_splits),
    "scoresandodds": ("ScoresAndOdds", "aggregate", "board", splits_scoresandodds.fetch_splits),
    "wagertalk": ("WagerTalk", "unattributed", "board", splits_wagertalk.fetch_splits),
    "sbd": ("Sports Betting Dime", "aggregate", "article", splits_sbd.fetch_splits),
    "fox": ("FOX Sports", "unattributed", "board", splits_fox.fetch_splits),
    "espn_pickem": ("ESPN NFL Pick’em", "community", "board", splits_espn_pickem.fetch_splits),
    "yahoo_pickem": ("Yahoo Fantasy Pick’em", "community", "board", splits_yahoo_pickem.fetch_splits),
}


def upcoming_nfl_games(conn, current):
    has_live = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_scores'").fetchone()
    pregame = ("""AND NOT EXISTS (SELECT 1 FROM live_scores s WHERE s.game_id=g.id
                   AND s.state IN ('live','in','post','final'))""" if has_live else "")
    start, end = current.isoformat(), (current + timedelta(days=8)).isoformat()
    return [dict(r) for r in conn.execute(f"""SELECT g.* FROM games g WHERE league='nfl'
            AND (status IS NULL OR status IN ('pre','scheduled'))
            AND julianday(start_time)>julianday(?) AND julianday(start_time)<=julianday(?) {pregame}
            ORDER BY start_time,id""", (start, end))]


def collect_public_boards(conn, data_dir, now, *, boards=None, clock=None):
    """Read the public pages concurrently and write complete fixtures on the calling thread."""
    games = upcoming_nfl_games(conn, datetime.fromisoformat(now))
    boards = BOARDS if boards is None else boards
    if not games or not boards:
        return 0
    clock = clock or (lambda: datetime.now(timezone.utc).isoformat(timespec="milliseconds"))

    def scan(slug):
        label, sample, source_type, fetch = boards[slug]
        rows = fetch(games, now)
        captured = clock()
        return [dict(row, source_label=label, sample_type=sample, source_type=source_type)
                for row in rows if row.get("source") == slug], captured

    changed = 0
    with ThreadPoolExecutor(max_workers=min(4, len(boards))) as workers:
        tasks = {workers.submit(scan, slug): slug for slug in boards}
        for future in as_completed(tasks):
            try:
                rows, captured = future.result()
                changed += store_public_splits(data_dir, games, rows, captured)
            except Exception as exc:  # An unavailable board must not interrupt the other sources or the regular update.
                _LOG.warning("Nguồn NFL %s chưa cập nhật được (%s).", tasks[future], type(exc).__name__)
    return changed
