"""Owner-entered tickets kept separate from automated rules and method statistics."""

from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path

import pandas as pd

from actions_tracker.config import TZ
from actions_tracker.grading import grade_side


TICKET_META_COLS = [
    "ticket_id", "ticket_type", "ticket_label", "leg_no", "leg_count", "amount_usd", "risk_usd", "to_win_usd",
    "ticket_status", "ticket_result", "ticket_net_usd",
]
OWNER_BET_COLS = TICKET_META_COLS + [
    "game_id", "league", "start_time", "et_date", "day_group", "match", "market", "bet_side", "pick",
    "line", "odds", "stake_u", "line_source", "basis", "placed_at", "source", "status", "result", "units",
]
OWNER_TICKET_COLS = [
    "ticket_id", "ticket_type", "ticket_label", "placed_at", "et_date", "start_time", "leg_count",
    "graded_legs", "pending_legs", "wins", "losses", "pushes", "amount_usd", "risk_usd", "to_win_usd",
    "status", "result", "net_usd",
]
TICKET_TYPES = {"straight", "parlay", "reverse"}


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


def _money(value, field: str) -> float | None:
    if value is None:
        return None
    amount = float(value)
    if not math.isfinite(amount) or amount < 0:
        raise ValueError(f"Owner ticket {field} must be a non-negative number")
    return amount


def _configured_tickets(payload) -> list[dict]:
    """Normalize grouped tickets plus the original one-row ``bets`` format."""
    if isinstance(payload, list):
        payload = {"bets": payload}
    if not isinstance(payload, dict):
        raise ValueError("Owner bets JSON must be an object or list")
    tickets = list(payload.get("tickets") or [])
    for index, bet in enumerate(payload.get("bets") or [], 1):
        tickets.append({
            "ticket_id": bet.get("ticket_id") or f"legacy-{index}-{bet.get('game_id', 'unknown')}",
            "ticket_type": bet.get("ticket_type", "straight"),
            "ticket_label": bet.get("ticket_label", "Straight"),
            "amount_usd": bet.get("amount_usd"),
            "risk_usd": bet.get("risk_usd"), "to_win_usd": bet.get("to_win_usd"),
            "placed_at": bet.get("placed_at"), "legs": [bet], "_legacy": True,
        })
    return tickets


def _ticket_outcome(rows: list[dict], expected: int, ticket_type: str) -> tuple[str, str | None]:
    """Return ticket status/result; ambiguous reverse settlements are explicitly left for review."""
    results = [row["result"] for row in rows]
    if ticket_type == "parlay" and "loss" in results:
        return "graded", "loss"
    if len(rows) < expected or any(result is None for result in results):
        return "pending", None
    if ticket_type == "straight":
        return "graded", results[0] if len(results) == 1 else "review"
    if ticket_type == "parlay":
        if all(result == "push" for result in results):
            return "graded", "push"
        return "graded", "win"  # every non-push leg won; net stays unknown if a leg pushed
    if all(result == "win" for result in results):
        return "graded", "win"
    if all(result == "loss" for result in results):
        return "graded", "loss"
    return "review", "review"


def owner_bets(conn: sqlite3.Connection, path: Path | None) -> pd.DataFrame:
    """Load fixed ticket legs and grade each one against the ticket's own line.

    These rows never read ``closing_lines``: the owner's ticket must not move when a
    book's live or closing line changes. Ticket metadata keeps duplicate legs from
    separate straight/parlay/reverse wagers distinct in the UI.
    """
    if path is None or not path.exists():
        return _empty()
    tickets = _configured_tickets(json.loads(path.read_text("utf-8")))
    ids: set[str] = set()
    rows: list[dict] = []
    ticket_rows: dict[str, list[dict]] = {}
    expected: dict[str, int] = {}
    for ticket_index, ticket in enumerate(tickets, 1):
        ticket_id = str(ticket.get("ticket_id") or f"owner-ticket-{ticket_index}").strip()
        if not ticket_id or ticket_id in ids:
            raise ValueError(f"Owner ticket id is empty or duplicated: {ticket_id!r}")
        ids.add(ticket_id)
        ticket_type = str(ticket.get("ticket_type", "straight")).lower()
        if ticket_type not in TICKET_TYPES:
            raise ValueError(f"Unsupported owner ticket type: {ticket_type}")
        legs = ticket.get("legs") or []
        if not isinstance(legs, list) or not legs:
            raise ValueError(f"Owner ticket {ticket_id} has no legs")
        if ticket_type == "straight" and len(legs) != 1:
            raise ValueError(f"Straight owner ticket {ticket_id} must have exactly one leg")
        risk = _money(ticket.get("risk_usd"), "risk_usd")
        to_win = _money(ticket.get("to_win_usd"), "to_win_usd")
        amount = _money(ticket.get("amount_usd"), "amount_usd")
        label = str(ticket.get("ticket_label") or ticket_type.title())
        expected[ticket_id] = len(legs)
        ticket_rows[ticket_id] = []
        for leg_no, bet in enumerate(legs, 1):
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
            pick = game["home_abbr"] if side == "home" else game["away_abbr"] if side == "away" else side.title()
            odds = bet.get("odds")
            odds = None if odds is None else int(odds)
            stake = bet.get("stake_u") if ticket.get("_legacy") else None
            stake = None if stake is None else float(stake)
            row = {
                "ticket_id": ticket_id, "ticket_type": ticket_type, "ticket_label": label,
                "leg_no": leg_no, "leg_count": len(legs), "amount_usd": amount,
                "risk_usd": risk, "to_win_usd": to_win,
                "ticket_status": None, "ticket_result": None, "ticket_net_usd": None,
                "game_id": game_id, "league": game["league"], "start_time": game["start_time"],
                "et_date": local.strftime("%Y-%m-%d"), "day_group": "T2-6" if local.day_of_week <= 4 else "T7-CN",
                "match": f"{game['away_abbr']}@{game['home_abbr']}", "market": market, "bet_side": side,
                "pick": pick, "line": line, "odds": odds, "stake_u": stake,
                "line_source": bet.get("line_source", "owner_pregame"),
                "basis": bet.get("basis", "Pregame · Vé của bạn"),
                "placed_at": ticket.get("placed_at") or bet.get("placed_at"),
                "source": "Bet của bạn", "status": "graded" if result is not None else "pending", "result": result,
                "units": _profit(odds, stake, result),
            }
            rows.append(row)
            ticket_rows[ticket_id].append(row)
    for ticket_id, mine in ticket_rows.items():
        if not mine:
            continue
        status, result = _ticket_outcome(mine, expected[ticket_id], mine[0]["ticket_type"])
        net = None
        if result == "win" and all(row["result"] == "win" for row in mine):
            net = mine[0]["to_win_usd"]
        elif result == "loss":
            net = None if mine[0]["risk_usd"] is None else -mine[0]["risk_usd"]
        elif result == "push":
            net = 0.0
        for row in mine:
            row.update(ticket_status=status, ticket_result=result, ticket_net_usd=net)
    return pd.DataFrame(rows, columns=OWNER_BET_COLS).astype(object)


def owner_tickets(legs: pd.DataFrame) -> pd.DataFrame:
    """One row per grouped ticket for the owner's dashboard ledger."""
    if legs.empty:
        return pd.DataFrame(columns=OWNER_TICKET_COLS).astype(object)
    rows = []
    for _, group in legs.groupby("ticket_id", sort=False, dropna=False):
        first = group.iloc[0]
        results = list(group["result"])
        graded = sum(result in {"win", "loss", "push"} for result in results)
        rows.append({
            "ticket_id": first.ticket_id, "ticket_type": first.ticket_type, "ticket_label": first.ticket_label,
            "placed_at": first.placed_at, "et_date": min(group["et_date"]), "start_time": min(group["start_time"]),
            "leg_count": int(first.leg_count), "graded_legs": graded,
            "pending_legs": int(first.leg_count) - graded, "wins": results.count("win"),
            "losses": results.count("loss"), "pushes": results.count("push"),
            "amount_usd": first.amount_usd, "risk_usd": first.risk_usd, "to_win_usd": first.to_win_usd,
            "status": first.ticket_status, "result": first.ticket_result, "net_usd": first.ticket_net_usd,
        })
    return pd.DataFrame(rows, columns=OWNER_TICKET_COLS).astype(object)
