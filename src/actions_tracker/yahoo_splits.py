"""Store pregame Yahoo Sports ticket and money percentages as separate source observations."""

import csv
import json
import logging
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from actions_tracker.config import TZ
from actions_tracker.public_split_store import market_pair, timestamp

_LOG = logging.getLogger(__name__)
_SCHEMA = """CREATE TABLE IF NOT EXISTS snapshots (
    game_id INTEGER NOT NULL, away_abbr TEXT NOT NULL, home_abbr TEXT NOT NULL, start_time TEXT NOT NULL,
    market TEXT NOT NULL, captured_at TEXT NOT NULL, last_captured_at TEXT NOT NULL,
    bets_captured_at TEXT NOT NULL, money_captured_at TEXT NOT NULL, source_url TEXT NOT NULL, provider TEXT,
    quotes TEXT NOT NULL, PRIMARY KEY(game_id,market,captured_at))"""


_LEAGUES = ("nfl", "nba", "ncaaf")


def _store_path(data_dir, league):
    filename = "yahoo_splits.sqlite3" if league == "nfl" else f"yahoo_{league}_splits.sqlite3"
    return data_dir / "private" / filename


def store_yahoo_splits(data_dir: Path, game, rows, *, bets_captured_at: str, money_captured_at: str,
                       source_url: str, provider: str | None = None, count_confirmed=False) -> int:
    """Persist one source response for a matched game and coalesce unchanged observations.

    Both percentages must be on the same quote. The web collector reads them in one
    response; historical app observations retain the separate times shown on each tab.
    """
    bets_at, money_at = timestamp(bets_captured_at), timestamp(money_captured_at)
    captured = max(bets_at, money_at)
    kickoff = timestamp(game["start_time"])
    if captured >= kickoff:
        return 0
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["market"]].append(row)
    complete = [(market, q) for market, rows in grouped.items() if (q := market_pair(market, rows))]
    if not complete:
        return 0
    league = game.get("league", "nfl")
    if league not in _LEAGUES:
        return 0
    path = _store_path(data_dir, league)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    added = 0
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(_SCHEMA)
        for market, quotes in complete:
            key = game["id"], market
            packed = json.dumps(quotes, separators=(",", ":"))
            latest = db.execute("""SELECT captured_at,last_captured_at,quotes,provider FROM snapshots
                                 WHERE game_id=? AND market=? ORDER BY captured_at DESC LIMIT 1""", key).fetchone()
            if latest and captured <= latest[1]:
                continue
            if latest and packed == latest[2] and provider == latest[3]:
                db.execute("""UPDATE snapshots SET last_captured_at=?
                            WHERE game_id=? AND market=? AND captured_at=?""", (captured, *key, latest[0]))
                added += int(count_confirmed)
                continue
            db.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (game["id"], game["away_abbr"], game["home_abbr"], kickoff, market, captured,
                        captured, bets_at, money_at, source_url, provider, packed))
            added += 1
    return added


def _web_history(path):
    if not path.is_file():
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        for record in db.execute("SELECT * FROM snapshots ORDER BY captured_at,game_id,market"):
            snapshot = dict(record)
            quotes = json.loads(snapshot.pop("quotes"))
            for quote in quotes:
                yield dict(snapshot, **quote, capture_method="web", time_basis="observed_utc")


def _screen_history(path):
    """Transcribed owner-supplied Yahoo Sports app tabs. No book attribution was shown."""
    if not path.is_file():
        return
    groups = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            bets_at, money_at = timestamp(row["bets_captured_at"]), timestamp(row["money_captured_at"])
            kickoff = timestamp(row["start_time"])
            key = (int(row["game_id"]), row["away_abbr"], row["home_abbr"], kickoff,
                   row["market"], bets_at, money_at)
            groups[key].append(dict(side=row["side"], line=float(row["line"]) if row["line"] else None,
                                    odds=int(row["odds"]) if row["odds"] else None,
                                    tickets_pct=int(row["tickets_pct"]), money_pct=int(row["money_pct"])))
    for (game_id, away, home, kickoff, market, bets_at, money_at), rows in groups.items():
        captured = max(bets_at, money_at)
        if captured >= kickoff:
            continue
        for quote in market_pair(market, rows) or []:
            yield dict(quote, game_id=game_id, away_abbr=away, home_abbr=home, start_time=kickoff,
                       market=market, bets_captured_at=bets_at, money_captured_at=money_at,
                       captured_at=captured, last_captured_at=captured, source_url=None, provider=None,
                       capture_method="screenshot", time_basis="device_clock_et_assumed")


def yahoo_history(data_dir: Path, as_of: str) -> list[dict]:
    """Return market research as known by as_of, without mixing Yahoo and other sources."""
    cutoff = timestamp(as_of)
    records = {}
    sources = [("nfl", _screen_history, data_dir / "yahoo_recorded.csv")]
    sources.extend((league, _web_history, _store_path(data_dir, league)) for league in _LEAGUES)
    for league, reader, path in sources:
        try:
            for row in reader(path):
                captured = row["captured_at"]
                if captured > cutoff:
                    continue
                last = row["last_captured_at"]
                if last > cutoff:
                    last = captured
                prefix = "yahoo" if league == "nfl" else f"yahoo-{league}"
                entry_id = f"{prefix}-{row['game_id']}-{row['market']}-{row['side']}-{captured}"
                et_game = datetime.fromisoformat(row["start_time"]).astimezone(ZoneInfo(TZ))
                records[entry_id] = dict(row, entry_id=entry_id, kind="yahoo", source="Yahoo Sports",
                                         league=league, match=f"{row['away_abbr']}@{row['home_abbr']}",
                                         et_date=et_game.date().isoformat(),
                                         source_updated_at=captured, last_captured_at=last, last_source_updated_at=last)
        except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as exc:
            _LOG.warning("Chưa đọc được lịch sử Yahoo Sports (%s).", type(exc).__name__)
    return list(records.values())
