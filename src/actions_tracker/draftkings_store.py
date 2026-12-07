"""Pregame DraftKings research history. The S21 keeps this database outside tracked game data."""

import json
import logging
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from actions_tracker.media_ats import _team_code


_SIDES = {"ml": {"away", "home"}, "spread": {"away", "home"}, "total": {"over", "under"}}
_FIELDS = ("side", "line", "odds", "tickets_pct", "money_pct")
_SCHEMA = """CREATE TABLE IF NOT EXISTS snapshots(
    game_id INTEGER NOT NULL, away_abbr TEXT NOT NULL, home_abbr TEXT NOT NULL, start_time TEXT NOT NULL,
    market TEXT NOT NULL, source_updated_at TEXT NOT NULL, captured_at TEXT NOT NULL,
    last_source_updated_at TEXT NOT NULL, last_captured_at TEXT NOT NULL, quotes TEXT NOT NULL,
    PRIMARY KEY (game_id, market, source_updated_at))"""


def _path(data_dir: Path) -> Path:
    return data_dir / "private" / "draftkings_splits.sqlite3"


def _game_key(away, home, start_time):
    return _team_code(away, "nfl"), _team_code(home, "nfl"), start_time[:16]


def store_draftkings_splits(conn, data_dir: Path, rows: list[dict], captured_at: str) -> int:
    """Store complete market pairs, using fetch completion time to enforce the pregame cutoff.

    Unchanged observations extend the last snapshot's validity. An older page or retry cannot
    overwrite a later one. Each fetch is committed as one transaction in the private store.
    """
    if not rows:
        return 0
    has_live = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_scores'").fetchone()
    not_started = ("AND NOT EXISTS (SELECT 1 FROM live_scores l WHERE l.game_id=g.id "
                   "AND l.state IN ('in','post','live','final'))"
                   if has_live else "")
    games = defaultdict(list)
    for game in conn.execute(f"""SELECT id, away_abbr, home_abbr, start_time FROM games g
                                 WHERE league='nfl' AND start_time > ?
                                   AND (status IS NULL OR status IN ('pre','scheduled')) {not_started}""",
                             (captured_at,)):
        games[_game_key(game["away_abbr"], game["home_abbr"], game["start_time"])].append(game)

    groups = defaultdict(list)
    for row in rows:
        if not (row["source_updated_at"] <= captured_at < row["start_time"]):
            continue
        matches = games.get(_game_key(row["away_abbr"], row["home_abbr"], row["start_time"]), [])
        if len(matches) == 1:
            g = matches[0]
            groups[(row["source_updated_at"], g["id"], g["away_abbr"], g["home_abbr"],
                    g["start_time"], row["market"])].append(row)
    if not groups:
        return 0

    path = _path(data_dir)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    changed = 0
    with closing(sqlite3.connect(path)) as history, history:
        history.execute("BEGIN IMMEDIATE")
        history.execute(_SCHEMA)
        for (source_at, game_id, away, home, kickoff, market), group in sorted(groups.items()):
            if len(group) != 2 or {q["side"] for q in group} != _SIDES.get(market):
                continue
            quotes = json.dumps([{k: q[k] for k in _FIELDS} for q in sorted(group, key=lambda q: q["side"])],
                                separators=(",", ":"))
            last = history.execute("""SELECT source_updated_at, last_source_updated_at, quotes FROM snapshots
                                      WHERE game_id=? AND market=? ORDER BY source_updated_at DESC LIMIT 1""",
                                   (game_id, market)).fetchone()
            if last and source_at <= last[1]:
                continue
            if last and quotes == last[2]:
                history.execute("""UPDATE snapshots SET last_source_updated_at=?, last_captured_at=?
                                   WHERE game_id=? AND market=? AND source_updated_at=?""",
                                (source_at, captured_at, game_id, market, last[0]))
            else:
                history.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?)",
                                (game_id, away, home, kickoff, market, source_at, captured_at,
                                 source_at, captured_at, quotes))
                changed += 1
    return changed


def read_draftkings_splits(data_dir: Path) -> list[dict]:
    """Return each change with its original timestamp and last confirmed timestamp, newest first."""
    path = _path(data_dir)
    try:
        if not path.exists():
            return []
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as history:
            history.row_factory = sqlite3.Row
            if not history.execute("SELECT 1 FROM sqlite_master WHERE name='snapshots'").fetchone():
                return []
            rows = []
            for entry in history.execute("SELECT * FROM snapshots ORDER BY source_updated_at DESC, game_id, market"):
                event = dict(entry)
                quotes = json.loads(event.pop("quotes"))
                rows.extend({**event, **quote} for quote in quotes)
            return rows
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError) as exc:
        logging.getLogger(__name__).warning("Chưa đọc được lịch sử DraftKings (%s).", type(exc).__name__)
        return []
