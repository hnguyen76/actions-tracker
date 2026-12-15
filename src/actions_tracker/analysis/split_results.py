"""Private research: how each public split source's side did once the game was graded.

For every finished game, market and source the last reading taken before kickoff is graded four ways:
the side with more tickets, the side with more money, the side whose money share beats its ticket share
by at least ``SHARP_GAP`` points, and (spread / total) the side holding at least ``CROWD_HEAVY`` % of both
tickets and money (the 🔥 signal). Closing lines (ESPN/DraftKings) grade the side; the source's own line is
the fallback. Results go to the password-gated Research journal only. Research numbers, not a betting rule.
"""

from __future__ import annotations

import math
import sqlite3

import pandas as pd

from actions_tracker.config import TZ
from actions_tracker.grading import grade_side

SHARP_GAP = 10
CROWD_HEAVY = 70
SIDES = {"spread": ("away", "home"), "ml": ("away", "home"), "total": ("over", "under")}
LABELS = {"draftkings": "DraftKings", "yahoo": "Yahoo Sports", "fliff": "Fliff"}


def _num(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def _source(row: dict) -> str | None:
    kind = row.get("kind")
    if kind in LABELS:
        return kind
    if kind == "public_split" and row.get("split_source"):
        return str(row["split_source"])
    return None  # prediction markets give a price, not who bet


def _tickets(row: dict) -> float | None:
    value = _num(row.get("tickets_pct"))
    return value if value is not None else _num(row.get("picks_pct"))


def _units(result: str, odds: float | None) -> float:
    if result == "loss":
        return -1.0
    if result == "push":
        return 0.0
    price = odds if odds is not None else -110.0
    return price / 100 if price > 0 else 100 / abs(price)


def _pick_side(a: tuple[str, dict], b: tuple[str, dict], method: str) -> str | None:
    (side_a, row_a), (side_b, row_b) = a, b
    ta, tb, ma, mb = _tickets(row_a), _tickets(row_b), _num(row_a.get("money_pct")), _num(row_b.get("money_pct"))
    if method == "tickets":
        return None if ta is None or tb is None or ta == tb else side_a if ta > tb else side_b
    if method == "money":
        return None if ma is None or mb is None or ma == mb else side_a if ma > mb else side_b
    if None in (ta, tb, ma, mb):
        return None
    if method == "crowd":
        return side_a if min(ta, ma) >= CROWD_HEAVY else side_b if min(tb, mb) >= CROWD_HEAVY else None
    return side_a if ma - ta >= SHARP_GAP else side_b if mb - tb >= SHARP_GAP else None


def _finished_games(conn: sqlite3.Connection) -> dict[int, dict]:
    return {int(r[0]): {"start": pd.Timestamp(r[1]), "home_score": r[2], "away_score": r[3]}
            for r in conn.execute("SELECT id, start_time, home_score, away_score FROM games "
                                  "WHERE status='complete' AND home_score IS NOT NULL AND away_score IS NOT NULL "
                                  "AND start_time IS NOT NULL")}


def _latest_pregame(rows: list[dict], games: dict[int, dict]) -> dict[tuple, tuple[str, dict]]:
    """(source, game_id, market) -> (stamp, {side: row}) for the last two-sided reading before kickoff."""
    readings: dict[tuple, dict[str, dict]] = {}
    for row in rows:
        source, market, side = _source(row), row.get("market"), row.get("side")
        try:
            game_id = int(row.get("game_id"))
        except (TypeError, ValueError):
            continue
        game = games.get(game_id)
        stamp = row.get("captured_at") or row.get("source_updated_at")
        if (not source or market not in SIDES or side not in SIDES[market] or game is None
                or not isinstance(stamp, str) or pd.Timestamp(stamp) >= game["start"]):
            continue
        readings.setdefault((source, game_id, market, stamp), {})[side] = row

    latest: dict[tuple, tuple[str, dict]] = {}
    for (source, game_id, market, stamp), sides in readings.items():
        key = (source, game_id, market)
        if len(sides) == 2 and (key not in latest or pd.Timestamp(stamp) > pd.Timestamp(latest[key][0])):
            latest[key] = (stamp, sides)
    return latest


def pregame_splits(rows: list[dict], conn: sqlite3.Connection) -> dict[tuple, dict]:
    """(game_id, market) -> {side: (tickets %, money %), "sources": n}: the last pregame reading of every
    real-money source (ticket and money shares both given; no Fliff coins or pick'em polls), averaged."""
    groups: dict[tuple, list[dict]] = {}
    for (source, game_id, market), (_, sides) in _latest_pregame(rows, _finished_games(conn)).items():
        if source == "fliff" or any(r.get("sample_type") == "community" for r in sides.values()):
            continue
        values = {side: (_num(r.get("tickets_pct")), _num(r.get("money_pct"))) for side, r in sides.items()}
        if all(v is not None for pair in values.values() for v in pair):
            groups.setdefault((game_id, market), []).append(values)
    return {key: {**{side: tuple(round(sum(g[side][k] for g in group) / len(group), 1) for k in (0, 1))
                     for side in SIDES[key[1]]}, "sources": len(group)}
            for key, group in groups.items()}


def split_results(rows: list[dict], conn: sqlite3.Connection) -> list[dict]:
    games = _finished_games(conn)
    closing = {(int(r[0]), r[1], r[2]): (_num(r[3]), _num(r[4]))
               for r in conn.execute("SELECT game_id, market, side, line, odds FROM closing_lines")}
    latest = _latest_pregame(rows, games)

    out = []
    for (source, game_id, market), (stamp, sides) in sorted(latest.items(), key=lambda item: (item[1][0], item[0])):
        game, first = games[game_id], next(iter(sides.values()))
        a, b = SIDES[market]
        local = game["start"].tz_convert(TZ)
        for method in ("tickets", "money", "sharp", "crowd"):
            if method == "crowd" and market == "ml":
                continue  # moneyline favourites always draw the crowd
            side = _pick_side((a, sides[a]), (b, sides[b]), method)
            if side is None:
                continue
            row = sides[side]
            close_line, close_odds = closing.get((game_id, market, side), (None, None))
            line = close_line if close_line is not None else _num(row.get("line"))
            odds = close_odds if close_odds is not None else _num(row.get("odds"))
            if market != "ml" and line is None or market == "ml" and odds is None:
                continue
            result = grade_side(market, side, line, game["home_score"], game["away_score"])
            pick = (first.get("home_abbr") if side == "home" else first.get("away_abbr")) if market != "total" else side.title()
            out.append({
                "kind": "split_result", "entry_id": f"sr-{source}-{game_id}-{market}-{method}",
                "et_date": local.date().isoformat(), "day_group": "T2-6" if local.day_of_week <= 4 else "T7-CN",
                "start_time": first.get("start_time"), "game_id": game_id, "league": first.get("league"),
                "match": first.get("match"), "market": market, "method": method, "split_source": source,
                "source_label": LABELS.get(source) or first.get("provider") or first.get("source_label") or source,
                "bet_side": side, "pick": pick, "line": None if market == "ml" else line,
                "odds": int(odds) if odds is not None else None, "tickets_pct": _tickets(row),
                "money_pct": _num(row.get("money_pct")), "captured_at": stamp, "result": result,
                "units": round(_units(result, odds), 4),
            })
    return out
