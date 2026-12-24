"""Private pregame splits published by additional books and public betting boards."""

import json
import logging
import math
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from actions_tracker.config import TZ

_SIDES = {"ml": ("away", "home"), "spread": ("away", "home"), "total": ("over", "under")}
_METRICS = ("tickets_pct", "money_pct")
_COMMUNITY_MARKETS = {"covers": ("spread", "total", "ml"), "espn_pickem": ("ml", "spread"), "yahoo_pickem": ("ml", "spread")}
_LEAGUES = {"nfl", "nba", "ncaaf"}
_SCHEMA = """CREATE TABLE IF NOT EXISTS snapshots (
    split_source TEXT NOT NULL, league TEXT NOT NULL, game_id INTEGER NOT NULL, market TEXT NOT NULL,
    captured_at TEXT NOT NULL, last_captured_at TEXT NOT NULL, published_at TEXT, last_published_at TEXT,
    away_abbr TEXT NOT NULL, home_abbr TEXT NOT NULL, start_time TEXT NOT NULL,
    source_label TEXT, provider TEXT NOT NULL, source_url TEXT NOT NULL, sample_type TEXT NOT NULL,
    source_type TEXT NOT NULL, quotes TEXT NOT NULL,
    PRIMARY KEY (split_source,league,game_id,market,captured_at))"""


def timestamp(value: str) -> str:
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() is None:
        raise ValueError("timestamp must include timezone")
    return instant.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def market_pair(market, rows, *, allow_partial=False, community=False):
    """Return two coherent, complementary sides. A source may omit an entire metric or line."""
    pair = _SIDES.get(market)
    by_side = {r.get("side"): r for r in rows}
    if not pair or len(rows) != 2 or set(by_side) != set(pair):
        return None
    fields = ("side", "line", "odds", *_METRICS)
    if community:
        fields += ("picks_pct", "pick_count")
    if any("tickets_derived" in r or "money_derived" in r for r in rows):
        fields += ("tickets_derived", "money_derived")
    quotes = [{k: by_side[s].get(k) for k in fields} for s in pair]
    if community:
        if any(q[k] is not None for q in quotes for k in _METRICS):
            return None
        counts = [q["pick_count"] for q in quotes]
        if counts != [None, None] and any(type(n) is not int or n < 0 for n in counts):
            return None
    populated = 0
    for metric in (("picks_pct",) if community else _METRICS):
        values = [q[metric] for q in quotes]
        if allow_partial and values == [None, None]:
            continue
        if any(type(v) not in (int, float) or not 0 <= v <= 100 for v in values):
            return None
        if not math.isclose(sum(values), 100, abs_tol=0.1):
            return None
        populated += 1
    if not populated:
        return None
    for q in quotes:
        price = q["odds"]
        if price is not None and (type(price) is not int or abs(price) < 100):
            return None
    lines = [q["line"] for q in quotes]
    if market == "ml" or (allow_partial and lines == [None, None]):
        return quotes if lines == [None, None] else None
    if any(type(n) not in (int, float) or not math.isfinite(n) for n in lines):
        return None
    a, b = lines
    if (market == "spread" and a != -b) or (market == "total" and (a != b or a <= 0)):
        return None
    return quotes


def _valid_sample_market(source, sample, market):
    if source in _COMMUNITY_MARKETS:
        return sample == "community" and market in _COMMUNITY_MARKETS[source]
    return sample != "community"


def _path(data_dir):
    return data_dir / "private" / "public_splits.sqlite3"


def _prepare_store(db):
    columns = [r["name"] for r in db.execute("PRAGMA table_info(snapshots)")]
    if columns and "league" not in columns:
        # The original phone archive contains NFL observations only. Preserve every
        # capture, attribution, and deduplicated observation interval on upgrade.
        db.execute("ALTER TABLE snapshots RENAME TO nfl_snapshots")
        db.execute(_SCHEMA)
        db.execute("""INSERT INTO snapshots
                      SELECT split_source, 'nfl', game_id, market, captured_at, last_captured_at,
                             published_at, last_published_at, away_abbr, home_abbr, start_time,
                             source_label, provider, source_url, sample_type, source_type, quotes
                      FROM nfl_snapshots""")
        db.execute("DROP TABLE nfl_snapshots")
    else:
        db.execute(_SCHEMA)
    db.execute("""CREATE TABLE IF NOT EXISTS fixture_aliases (
                  league TEXT NOT NULL, schedule_id INTEGER NOT NULL, game_id INTEGER NOT NULL,
                  PRIMARY KEY (league, schedule_id))""")


def _observations(games, rows, captured):
    fixtures = {}
    leagues_by_id = defaultdict(set)
    for game in games:
        league = game.get("league", "nfl")
        if league in _LEAGUES:
            fixtures[league, game["id"]] = game
            leagues_by_id[game["id"]].add(league)
    groups = defaultdict(list)
    for row in rows:
        source = row.get("source")
        game_id = row.get("game_id")
        leagues = leagues_by_id.get(game_id, ())
        league = row.get("league")
        if league is None and len(leagues) == 1:
            league = next(iter(leagues))
        if isinstance(source, str) and re.fullmatch(r"[a-z][a-z0-9_]*", source) and (league, game_id) in fixtures:
            groups[source, league, game_id, row.get("market")].append(row)
    for key, group in groups.items():
        source, league, game_id, market = key
        game = fixtures[league, game_id]
        # Accept one source observation per game/market; never join sides across articles or dates.
        meta = {(r.get('source_label'), r.get('provider'), r.get('source_url'), r.get('source_updated_at'),
                 r.get('sample_type', 'sportsbook'), r.get('source_type', 'board')) for r in group}
        if len(meta) != 1:
            continue
        label, provider, url, published, sample, source_type = meta.pop()
        if not _valid_sample_market(source, sample, market) or (source_type == 'article' and not published):
            continue
        if not provider or not isinstance(url, str) or not url.startswith('https://'):
            continue
        try:
            start = timestamp(game['start_time'])
            published = timestamp(published) if published is not None else None
        except (ValueError, TypeError, KeyError):
            continue
        if start <= captured or (published is not None and published > captured):
            continue
        quotes = market_pair(market, group, allow_partial=True, community=sample == 'community')
        if quotes:
            yield key, game, start, published, (label, provider, url, sample, source_type), quotes


def store_public_splits(data_dir, games, rows, captured_at: str, *, count_confirmed=False) -> int:
    """Atomically store complete observations available by fetch completion and before kickoff."""
    captured = timestamp(captured_at)
    observations = list(_observations(games, rows, captured))
    if not observations:
        return 0
    path = _path(data_dir)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    changed = 0
    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE')
        _prepare_store(db)
        for key, game, start, published, attribution, quotes in observations:
            source, league, game_id, market = key
            schedule_id = game.get("schedule_id")
            if schedule_id is not None and schedule_id != game_id:
                db.execute('''INSERT INTO fixture_aliases(league,schedule_id,game_id) VALUES(?,?,?)
                              ON CONFLICT(league,schedule_id) DO NOTHING''', (league, schedule_id, game_id))
            if schedule_id is not None:
                alias = db.execute('SELECT game_id FROM fixture_aliases WHERE league=? AND schedule_id=?',
                                   (league, schedule_id)).fetchone()
                if alias:
                    if game_id not in (alias['game_id'], schedule_id):
                        continue
                    game_id = alias['game_id']
            last = db.execute('''SELECT * FROM snapshots WHERE split_source=? AND league=?
                                 AND game_id IN (?,?) AND market=? ORDER BY captured_at DESC LIMIT 1''',
                              (source, league, game_id, schedule_id, market)).fetchone()
            if last and captured <= last['last_captured_at']:
                continue
            if last and published and last['last_published_at'] and published < last['last_published_at']:
                continue
            fields = ('source_label', 'provider', 'source_url', 'sample_type', 'source_type')
            same_source = last and tuple(last[k] for k in fields) == attribution
            same_fixture = last and (last['away_abbr'], last['home_abbr'], last['start_time']) == (
                game['away_abbr'], game['home_abbr'], start)
            if same_source and same_fixture and json.loads(last['quotes']) == quotes and bool(last['published_at']) == bool(published):
                db.execute('''UPDATE snapshots SET last_captured_at=?,last_published_at=?
                              WHERE split_source=? AND league=? AND game_id=? AND market=? AND captured_at=?''',
                           (captured, published, source, league, last['game_id'], market, last['captured_at']))
                changed += int(count_confirmed)
                continue
            # Same dated article replayed with a conflicting value is ambiguous until a new release.
            if published and last and published == last['last_published_at']:
                continue
            db.execute('INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (source, league, game_id, market, captured, captured, published, published,
                        game['away_abbr'], game['home_abbr'],
                        start, *attribution, json.dumps(quotes, separators=(',', ':'))))
            changed += 1
    return changed


def _recorded_snapshots(path, cutoff):
    """Read vetted public observations without inserting them into the phone's archive."""
    if not path.is_file():
        return
    with path.open(encoding='utf-8') as stream:
        snapshots = json.load(stream)
    if not isinstance(snapshots, list):
        raise ValueError('expected a list of public board observations')
    for item in snapshots:
        try:
            captured = timestamp(item['captured_at'])
            last = timestamp(item.get('last_captured_at') or captured)
            start = timestamp(item['start_time'])
            if captured > cutoff or not captured <= last < start:
                continue
            published = timestamp(item['published_at']) if item.get('published_at') else None
            last_published = timestamp(item['last_published_at']) if item.get('last_published_at') else published
            if published and not (published <= captured and published <= last_published <= last):
                continue
            if not published and (last_published or item['source_type'] == 'article'):
                continue
            fields = ('split_source', 'game_id', 'market', 'away_abbr', 'home_abbr',
                      'source_label', 'provider', 'source_url', 'sample_type', 'source_type')
            row = {key: item[key] for key in fields}
            row["league"] = item.get("league", "nfl")
            if row["league"] not in _LEAGUES:
                continue
            community = row['sample_type'] == 'community'
            if (type(row['game_id']) is not int or not all(isinstance(row[k], str) and row[k].strip()
                    for k in fields if k != 'game_id') or not row['source_url'].startswith('https://')
                    or not re.fullmatch(r'[a-z][a-z0-9_]*', row['split_source'])
                    or not _valid_sample_market(row['split_source'], row['sample_type'], row['market'])):
                continue
            quotes = market_pair(row['market'], item['quotes'], allow_partial=True, community=community)
            if quotes:
                yield dict(row, quotes=quotes, start_time=start, captured_at=captured, last_captured_at=last,
                           published_at=published, last_published_at=last_published)
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            continue


def _stored_snapshots(path, cutoff):
    if not path.is_file():
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        has_aliases = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fixture_aliases'").fetchone()
        query = 'SELECT * FROM snapshots WHERE captured_at<=? ORDER BY captured_at'
        if has_aliases:
            query = '''SELECT s.*, a.game_id AS resolved_id FROM snapshots s
                       LEFT JOIN fixture_aliases a ON a.league=s.league AND a.schedule_id=s.game_id
                       WHERE s.captured_at<=? ORDER BY s.captured_at'''
        for record in db.execute(query, (cutoff,)):
            yield {**record, 'quotes': json.loads(record['quotes'])}


def resolve_schedule_splits(rows, fixtures):
    """Project fixture IDs and team abbreviations by role, preserving the original observation."""
    by_id = {}
    for game in fixtures:
        by_id[game["league"], game["id"]] = game
        if game.get("schedule_id") is not None:
            by_id[game["league"], game["schedule_id"]] = game
    if not by_id:
        return rows
    resolved = []
    for row in rows:
        game = by_id.get((row["league"], row["game_id"]))
        if game:
            # A schedule feed and Action can use different abbreviations (e.g. LAR/LA).
            # The captured away/home roles identify the teams independently of their labels.
            away = game.get("away_abbr") or row["away_abbr"]
            home = game.get("home_abbr") or row["home_abbr"]
            row = dict(row, game_id=game["id"], away_abbr=away, home_abbr=home, match=f"{away}@{home}")
        resolved.append(row)
    return resolved


def public_split_history(data_dir, as_of: str, *, fixtures=()) -> list[dict]:
    """Read the archive at a cutoff, reattaching schedule-only captures to known Action fixtures."""
    cutoff = timestamp(as_of)
    records = {}
    # The phone's own observation wins when both inputs contain the same snapshot.
    for reader, path in ((_recorded_snapshots, data_dir / 'public_boards_recorded.json'),
                         (_stored_snapshots, _path(data_dir))):
        try:
            for r in reader(path, cutoff):
                quotes = r.pop('quotes')
                if r['last_captured_at'] > cutoff:
                    r['last_captured_at'], r['last_published_at'] = r['captured_at'], r['published_at']
                league = r.setdefault("league", "nfl")
                stored_id = r["game_id"]
                r["game_id"] = r.pop("resolved_id", None) or stored_id
                prefix = r["split_source"] if league == "nfl" else f"{r['split_source']}-{league}"
                r.update(kind='public_split', match=f"{r['away_abbr']}@{r['home_abbr']}",
                         et_date=datetime.fromisoformat(r['start_time']).astimezone(ZoneInfo(TZ)).date().isoformat(),
                         time_basis='source_published' if r['published_at'] else 'observed_utc',
                         source_updated_at=r['published_at'] or r['captured_at'],
                         last_source_updated_at=r['last_published_at'] or r['last_captured_at'])
                for quote in quotes:
                    entry = f"{prefix}-{stored_id}-{r['market']}-{quote['side']}-{r['captured_at']}"
                    records[entry] = dict(r, **quote, entry_id=entry)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as exc:
            logging.getLogger(__name__).warning('Chưa đọc được lịch sử tỷ lệ công chúng (%s).', type(exc).__name__)
    return resolve_schedule_splits(sorted(records.values(), key=lambda row: row['captured_at']), fixtures)
