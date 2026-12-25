"""Collect independently labeled sportsbook boards, published reports and contest picks."""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from actions_tracker import (
    splits_covers, splits_espn_pickem, splits_fox, splits_sbd, splits_scoresandodds, splits_vsin,
    splits_thespread, splits_wagertalk, splits_yahoo_pickem,
)
from actions_tracker.config import TZ
from actions_tracker.split_http import BoardReader, error_label
from actions_tracker.daily_schedule import schedule_games
from actions_tracker.public_split_store import store_public_splits

_LOG = logging.getLogger(__name__)
# One entry per underlying source. A mirror of an existing sportsbook is not a new sample.
BOARDS = {
    "circa": ("VSiN", "sportsbook", "board", splits_vsin.fetch_splits),
    "covers": ("Covers", "community", "board", splits_covers.fetch_splits),
    "scoresandodds": ("ScoresAndOdds", "aggregate", "board", splits_scoresandodds.fetch_splits),
    "thespread": ("TheSpread", "aggregate", "board", splits_thespread.fetch_splits),
    "wagertalk": ("WagerTalk", "unattributed", "board", splits_wagertalk.fetch_splits),
    "sbd": ("Sports Betting Dime", "aggregate", "article", splits_sbd.fetch_splits),
    "fox": ("FOX Sports", "unattributed", "board", splits_fox.fetch_splits),
    "espn_pickem": ("ESPN NFL Pick’em", "community", "board", splits_espn_pickem.fetch_splits),
    "yahoo_pickem": ("Yahoo Fantasy Pick’em", "community", "board", splits_yahoo_pickem.fetch_splits),
}


_LEAGUES = ("nfl", "nba", "ncaaf")
_CORE_BOARDS = {"circa", "covers", "scoresandodds", "fox", "thespread"}
_SUPPORTED_BOARDS = {"nfl": set(BOARDS), "nba": _CORE_BOARDS | {"wagertalk"}, "ncaaf": _CORE_BOARDS}


def upcoming_public_games(conn, current, league="nfl"):
    """Use canonical ESPN/Action fixtures on the daily slate and upcoming Action games beyond it."""
    if league not in _LEAGUES:
        return []
    start, end = current.isoformat(), (current + timedelta(days=8)).isoformat()
    has_live = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_scores'").fetchone()
    pregame = ("""AND NOT EXISTS (SELECT 1 FROM live_scores s WHERE s.game_id=g.id
                   AND s.state IN ('live','in','post','final'))""" if has_live else "")
    rows = conn.execute(f"""SELECT g.* FROM games g WHERE g.league=?
            AND (g.status IS NULL OR g.status IN ('pre','scheduled'))
            AND julianday(g.start_time)>julianday(?) AND julianday(g.start_time)<=julianday(?) {pregame}""",
                        (league, start, end))
    existing = {row["id"]: dict(row) for row in rows}
    games = existing.copy()
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_schedule_events'").fetchone():
        eastern = current.astimezone(ZoneInfo(TZ))
        tomorrow = eastern + timedelta(days=1)
        # The device caches both ET dates. Use the canonical slate even when an old Action kickoff was moved.
        games = {gid: g for gid, g in existing.items()
                 if datetime.fromisoformat(g["start_time"]).astimezone(eastern.tzinfo).date() > tomorrow.date()}
        # Passing tomorrow's date as "now" would mark its earlier kickoffs as stale.
        for item in schedule_games(conn, current):
            if (item["league"] != league or item["status"] != "scheduled"
                    or datetime.fromisoformat(item["start_time"]) <= current):
                continue
            gid = item["id"]
            if gid not in existing and gid != item.get("schedule_id"):
                # An explicitly live/finished Action game is ineligible even if ESPN still says scheduled.
                continue
            games[gid] = {**existing.get(gid, {}), **item}
    return sorted(games.values(), key=lambda game: (game["start_time"], game["id"]))


def upcoming_nfl_games(conn, current):
    return upcoming_public_games(conn, current, "nfl")


def collect_public_boards(conn, data_dir, now, *, boards=None, clock=None, leagues=_LEAGUES,
                          candidates=None, count_confirmed=False):
    """Read the public pages concurrently and write complete fixtures on the calling thread."""
    if candidates is None:
        candidates = {league: upcoming_public_games(conn, datetime.fromisoformat(now), league)
                      for league in dict.fromkeys(leagues) if league in _LEAGUES}
    boards = BOARDS if boards is None else boards
    jobs = [(league, slug) for league, games in candidates.items() if games
            for slug in boards if slug in _SUPPORTED_BOARDS[league]]
    if not jobs:
        return 0
    clock = clock or (lambda: datetime.now(timezone.utc).isoformat(timespec="milliseconds"))

    readers = {fn: BoardReader(data_dir) for fn in (
        splits_vsin.fetch_splits, splits_covers.fetch_splits, splits_thespread.fetch_splits)}

    def scan(league, slug):
        label, sample, source_type, fetch = boards[slug]
        games = candidates[league]
        if fetch in readers:
            rows = fetch(games, now, league=league, get_text=readers[fetch])
            provider = rows[0]["provider"] if rows else slug
            print(f"[{provider}] {league} khớp {len(rows) // 2} thị trường trước trận.")
        else:
            rows = fetch(games, now) if league == "nfl" else fetch(games, now, league=league)
        captured = clock()
        return [dict(row, source_label=label, sample_type=sample, source_type=source_type, league=league)
                for row in rows if row.get("source") == slug], captured

    changed = 0
    with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as workers:
        tasks = {workers.submit(scan, league, slug): (league, slug) for league, slug in jobs}
        for future in as_completed(tasks):
            league, slug = tasks[future]
            try:
                rows, captured = future.result()
                changed += store_public_splits(data_dir, candidates[league], rows, captured,
                                               count_confirmed=count_confirmed)
            except Exception as exc:  # An unavailable board must not interrupt the other sources or the regular update.
                _LOG.warning("Nguồn %s %s chưa cập nhật được (%s).", league, slug, error_label(exc))
    return changed
