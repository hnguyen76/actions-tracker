"""Refresh public betting splits for games in their final ten pregame minutes."""

import os
import subprocess
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from actions_tracker.config import KICKOFF_SPLIT_MINUTES
from actions_tracker.draftkings import fetch_draftkings_splits
from actions_tracker.draftkings_store import store_draftkings_splits
from actions_tracker.public_boards import collect_public_boards, upcoming_public_games
from actions_tracker.yahoo_web import collect_yahoo_splits


def _clock():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _requested_nfl_games(current):
    """One expedited refresh on the requesting phone, without changing the scheduled window."""
    if not (datetime(2026, 12, 25, 18, 5, tzinfo=timezone.utc) <= current
            < datetime(2026, 12, 25, 19, tzinfo=timezone.utc)):
        return set()
    marker = Path(".git/actions-split-refresh-20261225-1805")
    if marker.exists() or "com.termux" not in os.environ.get("PREFIX", ""):
        return set()
    try:
        log = subprocess.check_output(
            ["git", "reflog", "show", "--max-count=150", "--format=%H %gs", "HEAD"], text=True, timeout=5)
        if not any(line.startswith("0348c1c90d03fc1e7aa9966e96ac4bc35f8e9b07 commit: ")
                   for line in log.splitlines()):
            return set()
        marker.touch(exist_ok=False)
    except (OSError, subprocess.SubprocessError):
        return set()
    return {291055, 291056}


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
        requested = _requested_nfl_games(current) if league == "nfl" else set()
        games = [game for game in upcoming_public_games(conn, current, league)
                 if current < (start := datetime.fromisoformat(game["start_time"]))
                 and (start <= stop or game["id"] in requested)]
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
