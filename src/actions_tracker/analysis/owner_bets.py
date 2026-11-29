"""Owner-entered bets kept separate from automated rules and method statistics."""

from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path

import pandas as pd

from actions_tracker.config import TZ
from actions_tracker.grading import grade_side


OWNER_BET_COLS = [
    "game_id", "league", "start_time", "et_date", "day_group", "match", "market", "bet_side", "pick",
    "line", "odds", "stake_u", "line_source", "basis", "placed_at", "source", "status", "result", "units",
]


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=OWNER_BET_COLS).astype(object)


def _profit(odds: int | None, stake: float | None, result: str | None) -> float | None:
    if result is None or stake is None or odds is None:
        return None
    if result == "loss":
        return -stake
    if result == "push":
        return 0.0
    return stake * (100 / abs(odds) if odds < 0 else odds / 100)


def owner_bets(conn: sqlite3.Connection, path: Path | None) -> pd.DataFrame:
    """Load fixed ticket lines from JSON and grade only against the ticket's own line.

    These rows deliberately never read ``closing_lines``: the owner's ticket must not
    move when a book's live or closing total changes.
    """
    if path is None or not path.exists():
        return _empty()
    payload = json.loads(path.read_text("utf-8"))
    configured = payload.get("bets", []) if isinstance(payload, dict) else payload
    rows = []
    for bet in configured:
        game_id = int(bet["game_id"])
        game = conn.execute(
            "SELECT id,league,start_time,status,home_abbr,away_abbr,home_score,away_score FROM games WHERE id=?",
            (game_id,),
        ).fetchone()
        if game is None:
            continue
        market, side = str(bet["market"]).lower(), str(bet["bet_side"]).lower()
        line = None if bet.get("line") is None else float(bet["line"])
        if market not in {"spread", "total", "ml"}:
            raise ValueError(f"Unsupported owner bet market: {market}")
        valid_sides = {"total": {"over", "under"}, "spread": {"home", "away"}, "ml": {"home", "away"}}
        if side not in valid_sides[market]:
            raise ValueError(f"Unsupported owner bet side {side!r} for market {market!r}")
        if market != "ml" and (line is None or not math.isfinite(line)):
            raise ValueError(f"Owner bet {game_id} {market} is missing its ticket line")
        result = None
        if game["status"] == "complete" and game["home_score"] is not None and game["away_score"] is not None:
            result = grade_side(market, side, line, int(game["home_score"]), int(game["away_score"]))
        local = pd.Timestamp(game["start_time"])
        if local.tzinfo is None:
            local = local.tz_localize("UTC")
        local = local.tz_convert(TZ)
        pick = (game["home_abbr"] if side == "home" else game["away_abbr"] if side == "away" else side.title())
        odds = bet.get("odds")
        odds = None if odds is None else int(odds)
        stake = bet.get("stake_u")
        stake = None if stake is None else float(stake)
        rows.append({
            "game_id": game_id, "league": game["league"], "start_time": game["start_time"],
            "et_date": local.strftime("%Y-%m-%d"), "day_group": "T2-6" if local.day_of_week <= 4 else "T7-CN",
            "match": f"{game['away_abbr']}@{game['home_abbr']}", "market": market, "bet_side": side,
            "pick": pick, "line": line, "odds": odds, "stake_u": stake,
            "line_source": bet.get("line_source", "owner_pregame"),
            "basis": bet.get("basis", "Pregame · Total cả trận"), "placed_at": bet.get("placed_at"),
            "source": "Bet của bạn", "status": "graded" if result is not None else "pending", "result": result,
            "units": _profit(odds, stake, result),
        })
    return pd.DataFrame(rows, columns=OWNER_BET_COLS).astype(object)
