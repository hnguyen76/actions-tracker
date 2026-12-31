"""Pregame DraftKings research history. The S21 keeps this database outside tracked game data."""

import json
import logging
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from actions_tracker.matching import normalize
from actions_tracker.public_boards import upcoming_public_games
from actions_tracker.public_split_teams import board_team_code, college_side_matches


_SIDES = {"ml": {"away", "home"}, "spread": {"away", "home"}, "total": {"over", "under"}}
_FIELDS = ("side", "line", "odds", "tickets_pct", "money_pct")
_SCHEMA = """CREATE TABLE IF NOT EXISTS snapshots(
    game_id INTEGER NOT NULL, away_abbr TEXT NOT NULL, home_abbr TEXT NOT NULL, start_time TEXT NOT NULL,
    market TEXT NOT NULL, source_updated_at TEXT NOT NULL, captured_at TEXT NOT NULL,
    last_source_updated_at TEXT NOT NULL, last_captured_at TEXT NOT NULL, quotes TEXT NOT NULL,
    PRIMARY KEY (game_id, market, source_updated_at))"""


def _path(data_dir: Path, league: str) -> Path:
    filename = "draftkings_splits.sqlite3" if league == "nfl" else f"draftkings_{league}_splits.sqlite3"
    return data_dir / "private" / filename


def _fixture(row, games, league):
    """Resolve both sides, including neutral college matchups listed in reversed order."""
    start = datetime.fromisoformat(row["start_time"])
    # DK posts the tipoff/kickoff, often ten minutes after the published broadcast start
    # (NBA, and college bowls: MIA@UTAH 2026-12-30 was 00:30 on ESPN and 00:40 on DK).
    tolerance = timedelta(minutes=15)
    labels = tuple(normalize(board_team_code(row[side + "_abbr"], league)) for side in ("away", "home"))
    matches = []
    if not all(labels) or labels[0] == labels[1]:
        return None
    for game in games:
        if abs(datetime.fromisoformat(game["start_time"]) - start) > tolerance:
            continue
        teams = [{normalize(board_team_code(game[side + "_abbr"], league)),
                  normalize(game.get(side + "_name")), normalize(game.get(side + "_location"))}
                 for side in ("away", "home")]
        if league == "ncaaf":
            # DK writes college places ("Miami FL"); compare them with ESPN's place and name.
            side = [[labels[i] in teams[j] or college_side_matches(row[("away", "home")[i] + "_abbr"], game, ("away", "home")[j])
                     for j in (0, 1)] for i in (0, 1)]
            if side[0][0] and side[1][1]:
                matches.append((game, False))
            elif side[0][1] and side[1][0]:
                matches.append((game, True))
        elif labels[0] in teams[0] and labels[1] in teams[1]:
            matches.append((game, False))
    return matches[0] if len(matches) == 1 else None


def store_draftkings_splits(conn, data_dir: Path, rows: list[dict], captured_at: str, *,
                           candidates=None, count_confirmed=False) -> int:
    """Store complete market pairs, using fetch completion time to enforce the pregame cutoff.

    Unchanged observations extend the last snapshot's validity. An older page or retry cannot
    overwrite a later one. Each fetch is committed as one transaction in the private store.
    """
    if not rows:
        return 0
    captured = datetime.fromisoformat(captured_at)
    by_league = defaultdict(list)
    for row in rows:
        league = row.get("league", "nfl")
        if league in {"nfl", "nba", "ncaaf"}:
            by_league[league].append(row)
    changed = 0
    for league, quotes in by_league.items():
        games = (upcoming_public_games(conn, captured, league) if candidates is None
                 else [game for game in candidates.get(league, ()) if captured < datetime.fromisoformat(game["start_time"])])
        groups = defaultdict(list)
        matched = {}
        for row in quotes:
            if not datetime.fromisoformat(row["source_updated_at"]) <= captured < datetime.fromisoformat(row["start_time"]):
                continue
            key = (row["away_abbr"], row["home_abbr"], row["start_time"])
            if key not in matched:
                matched[key] = _fixture(row, games, league)
            if not matched[key]:
                continue
            game, reverse = matched[key]
            if reverse and row["side"] in ("away", "home"):
                row = dict(row, side="home" if row["side"] == "away" else "away")
            groups[(row["source_updated_at"], game["id"], game["away_abbr"], game["home_abbr"],
                    game["start_time"], row["market"])].append(row)
        if groups:
            changed += _write(_path(data_dir, league), groups, captured_at, count_confirmed)
    return changed


def _write(path, groups, captured_at, count_confirmed=False):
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
            last = history.execute("""SELECT source_updated_at, last_source_updated_at, quotes, last_captured_at FROM snapshots
                                      WHERE game_id=? AND market=? ORDER BY source_updated_at DESC LIMIT 1""",
                                   (game_id, market)).fetchone()
            if last and (source_at < last[1] or source_at == last[1]
                         and (not count_confirmed or quotes != last[2] or captured_at <= last[3])):
                continue
            if last and quotes == last[2]:
                history.execute("""UPDATE snapshots SET last_source_updated_at=?, last_captured_at=?
                                   WHERE game_id=? AND market=? AND source_updated_at=?""",
                                (source_at, captured_at, game_id, market, last[0]))
                changed += int(count_confirmed)
            else:
                history.execute("INSERT INTO snapshots VALUES (?,?,?,?,?,?,?,?,?,?)",
                                (game_id, away, home, kickoff, market, source_at, captured_at,
                                 source_at, captured_at, quotes))
                changed += 1
    return changed


def read_draftkings_splits(data_dir: Path) -> list[dict]:
    """Return each change with its original timestamp and last confirmed timestamp, newest first."""
    rows = (row for league in ("nfl", "nba", "ncaaf") for row in _history(_path(data_dir, league), league))
    return sorted(rows, key=lambda row: row["source_updated_at"], reverse=True)


def _history(path, league):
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
                rows.extend({**event, **quote, "league": league} for quote in quotes)
            return rows
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError) as exc:
        logging.getLogger(__name__).warning("Chưa đọc được lịch sử DraftKings (%s).", type(exc).__name__)
        return []
