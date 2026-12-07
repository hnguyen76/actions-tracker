"""Store pregame Yahoo Sports NFL ticket and money percentages as separate source observations."""

import csv
import json
import logging
import math
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from actions_tracker.config import TZ

_LOG = logging.getLogger(__name__)
_PAIRS = {"spread": ("away", "home"), "ml": ("away", "home"), "total": ("over", "under")}
_SCHEMA = """CREATE TABLE IF NOT EXISTS snapshots (
    game_id INTEGER NOT NULL, away_abbr TEXT NOT NULL, home_abbr TEXT NOT NULL, start_time TEXT NOT NULL,
    market TEXT NOT NULL, captured_at TEXT NOT NULL, last_captured_at TEXT NOT NULL,
    bets_captured_at TEXT NOT NULL, money_captured_at TEXT NOT NULL, source_url TEXT NOT NULL, provider TEXT,
    quotes TEXT NOT NULL, PRIMARY KEY(game_id,market,captured_at))"""


def _stamp(value) -> str:
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() is None:
        raise ValueError("capture time must include timezone")
    return instant.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _store_path(data_dir):
    return data_dir / "private" / "yahoo_splits.sqlite3"


def _pair(market, rows):
    """Require complete, complementary tabs for exactly the same two priced selections."""
    pair = _PAIRS.get(market)
    by_side = {r["side"]: r for r in rows}
    if not pair or len(rows) != 2 or set(by_side) != set(pair):
        return None
    quotes = []
    for side in pair:
        row = by_side[side]
        pct = [row.get(col) for col in ("tickets_pct", "money_pct")]
        if any(type(x) not in (int, float) or not 0 <= x <= 100 for x in pct):
            return None
        price, line = row.get("odds"), row.get("line")
        if price is not None and (type(price) is not int or abs(price) < 100):
            return None
        if market == "ml":
            if line is not None:
                return None
        elif type(line) not in (float, int) or not math.isfinite(line):
            return None
        elif market == "total" and line <= 0:
            return None
        quotes.append(dict(side=side, line=line, odds=price, tickets_pct=pct[0], money_pct=pct[1]))
    if any(not math.isclose(sum(q[col] for q in quotes), 100, abs_tol=0.1) for col in ("tickets_pct", "money_pct")):
        return None
    a, b = (q["line"] for q in quotes)
    if (market == "spread" and a != -b) or (market == "total" and a != b):
        return None
    return quotes


def store_yahoo_splits(data_dir: Path, game, rows, *, bets_captured_at: str, money_captured_at: str,
                       source_url: str, provider: str | None = None) -> int:
    """Persist one source response for a matched game and coalesce unchanged observations.

    Both percentages must be on the same quote. The web collector reads them in one
    response; historical app observations retain the separate times shown on each tab.
    """
    bets_at, money_at = _stamp(bets_captured_at), _stamp(money_captured_at)
    captured = max(bets_at, money_at)
    kickoff = _stamp(game["start_time"])
    if captured >= kickoff:
        return 0
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["market"]].append(row)
    complete = [(market, q) for market, rows in grouped.items() if (q := _pair(market, rows))]
    if not complete:
        return 0
    path = _store_path(data_dir)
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
            bets_at, money_at = _stamp(row["bets_captured_at"]), _stamp(row["money_captured_at"])
            kickoff = _stamp(row["start_time"])
            key = (int(row["game_id"]), row["away_abbr"], row["home_abbr"], kickoff,
                   row["market"], bets_at, money_at)
            groups[key].append(dict(side=row["side"], line=float(row["line"]) if row["line"] else None,
                                    odds=int(row["odds"]) if row["odds"] else None,
                                    tickets_pct=int(row["tickets_pct"]), money_pct=int(row["money_pct"])))
    for (game_id, away, home, kickoff, market, bets_at, money_at), rows in groups.items():
        captured = max(bets_at, money_at)
        if captured >= kickoff:
            continue
        for quote in _pair(market, rows) or []:
            yield dict(quote, game_id=game_id, away_abbr=away, home_abbr=home, start_time=kickoff,
                       market=market, bets_captured_at=bets_at, money_captured_at=money_at,
                       captured_at=captured, last_captured_at=captured, source_url=None, provider=None,
                       capture_method="screenshot", time_basis="device_clock_et_assumed")


def yahoo_history(data_dir: Path, as_of: str) -> list[dict]:
    """Return market research as known by as_of, without mixing Yahoo and other sources."""
    cutoff = _stamp(as_of)
    records = {}
    for reader, path in ((_screen_history, data_dir / "yahoo_recorded.csv"),
                         (_web_history, _store_path(data_dir))):
        try:
            for row in reader(path):
                captured = row["captured_at"]
                if captured > cutoff:
                    continue
                last = row["last_captured_at"]
                if last > cutoff:
                    last = captured
                entry_id = f"yahoo-{row['game_id']}-{row['market']}-{row['side']}-{captured}"
                et_game = datetime.fromisoformat(row["start_time"]).astimezone(ZoneInfo(TZ))
                records[entry_id] = dict(row, entry_id=entry_id, kind="yahoo", source="Yahoo Sports",
                                         league="nfl", match=f"{row['away_abbr']}@{row['home_abbr']}",
                                         et_date=et_game.date().isoformat(),
                                         source_updated_at=captured, last_captured_at=last, last_source_updated_at=last)
        except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as exc:
            _LOG.warning("Chưa đọc được lịch sử Yahoo Sports (%s).", type(exc).__name__)
    return list(records.values())
