"""Refresh public betting splits for games in their final ten pregame minutes."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from actions_tracker.config import KICKOFF_SPLIT_MINUTES
from actions_tracker.draftkings import fetch_draftkings_splits
from actions_tracker.draftkings_store import store_draftkings_splits
from actions_tracker.public_boards import collect_public_boards, upcoming_public_games
from actions_tracker.yahoo_web import collect_yahoo_splits


def _clock():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def refresh_kickoff_splits(conn, data_dir, leagues, now, *, clock=None, draftkings_fetch=None,
                           yahoo_collect=None, boards_collect=None):
    clock = clock or _clock
    draftkings_fetch = draftkings_fetch or fetch_draftkings_splits
    yahoo_collect = yahoo_collect or collect_yahoo_splits
    boards_collect = boards_collect or collect_public_boards
    current = datetime.fromisoformat(now)
    stop = current + timedelta(minutes=KICKOFF_SPLIT_MINUTES)
    candidates = {}
    for league in dict.fromkeys(leagues):
        games = [game for game in upcoming_public_games(conn, current, league)
                 if current < datetime.fromisoformat(game["start_time"]) <= stop]
        if games:
            candidates[league] = games
    if not candidates:
        return 0

    def draftkings():
        rows = draftkings_fetch(now, leagues=tuple(candidates))
        return store_draftkings_splits(None, data_dir, rows, clock(), candidates=candidates, count_confirmed=True)

    options = {"clock": clock, "candidates": candidates, "count_confirmed": True}
    scans = {
        "DraftKings": (draftkings, (), {}),
        "Yahoo Sports": (yahoo_collect, (None, data_dir, now), options),
        "Public splits": (boards_collect, (None, data_dir, now), options),
    }
    updated = 0
    # Each source writes to a different archive. Shared fixture lookup stays on the calling thread.
    with ThreadPoolExecutor(max_workers=len(scans)) as pool:
        jobs = {name: pool.submit(fn, *args, **kwargs) for name, (fn, args, kwargs) in scans.items()}
        for name, task in jobs.items():
            try:
                updated += task.result()
            except Exception as exc:  # Other sources can still finish and publish.
                print(f"[{name}] Chưa cập nhật được tỷ lệ sát giờ ({type(exc).__name__}).")
    return updated
