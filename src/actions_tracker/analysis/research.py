"""Private, password-gated daily research journal.

The journal contains observations and immutable pick outcomes only. It deliberately excludes ticket amounts,
credentials and the owner's private betting playbook. ``build_site`` removes this table from the public page
payload and serves it only through the password-checked Pages Worker endpoint.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


COLS = [
    "entry_id", "et_date", "start_time", "game_id", "league", "match", "kind", "market", "method",
    "pick", "line", "odds", "votes", "total_votes", "status", "result", "units", "title",
    "observation", "hypothesis", "follow_up", "source",
]


def _value(value):
    return None if value is None or pd.isna(value) else value


def _units(result, odds, stake) -> float | None:
    if result not in {"win", "loss", "push"}:
        return None
    if result == "loss":
        return -float(stake or 1.0)
    if result == "push":
        return 0.0
    price = int(odds) if odds is not None and not pd.isna(odds) else -110
    return float(stake or 1.0) * (price / 100 if price > 0 else 100 / abs(price))


def _manual_notes(path: Path | None) -> list[dict]:
    if path is None or not path.exists():
        return []
    payload = json.loads(path.read_text("utf-8"))
    notes = payload.get("notes", []) if isinstance(payload, dict) else []
    if not isinstance(notes, list):
        raise ValueError("research_notes.json field 'notes' must be a list")
    return [note for note in notes if isinstance(note, dict)]


def research_journal(decisions: pd.DataFrame, second_half: pd.DataFrame, owner_bets: pd.DataFrame,
                     notes_path: Path | None = None) -> pd.DataFrame:
    """Combine daily method, 2H and owner-ticket outcomes with owner-entered research notes."""
    rows: list[dict] = []

    for r in decisions.itertuples(index=False) if decisions is not None and not decisions.empty else []:
        corrected = getattr(r, "line_source", None) == "owner_correction"
        if r.status == "unverified":
            result = "unverified"
        elif corrected:
            result = _value(getattr(r, "corrected_result", None)) or "pending"
        else:
            result = _value(r.result) or "pending"
        rows.append({
            "entry_id": f"pregame-{int(r.game_id)}-{r.market}", "et_date": r.et_date,
            "start_time": r.start_time, "game_id": int(r.game_id), "league": r.league,
            "match": r.match, "kind": "pregame", "market": r.market, "method": r.method,
            "pick": r.pick, "line": _value(r.line), "odds": _value(r.odds), "votes": int(r.votes),
            "total_votes": int(r.total_votes), "status": r.status, "result": result,
            "units": None if corrected and _value(r.odds) is None else _units(result, _value(r.odds), _value(r.stake_u)), "title": None,
            "observation": "Line -3 điều chỉnh theo yêu cầu; line gốc -2,75 là trung vị, odds chưa xác minh" if corrected else None,
            "hypothesis": None, "follow_up": None, "source": "Điều chỉnh theo yêu cầu" if corrected else "Cách của bạn",
        })

    for r in second_half.itertuples(index=False) if second_half is not None and not second_half.empty else []:
        result = _value(r.result) or "pending"
        rows.append({
            "entry_id": f"2h-{int(r.game_id)}-{r.market}", "et_date": r.et_date,
            "start_time": r.start_time, "game_id": int(r.game_id), "league": r.league,
            "match": r.match, "kind": "2h", "market": r.market, "method": r.action,
            "pick": r.pick, "line": _value(r.line), "odds": None, "votes": None, "total_votes": None,
            "status": "graded" if result in {"win", "loss", "push"} else "pending", "result": result,
            "units": _value(r.units), "title": None,
            "observation": f"1H {r.score_1h}; 2H {r.score_2h or 'pending'}",
            "hypothesis": None, "follow_up": None, "source": r.second_source,
        })

    for r in owner_bets.itertuples(index=False) if owner_bets is not None and not owner_bets.empty else []:
        result = _value(r.result) or "pending"
        rows.append({
            "entry_id": f"owner-{r.ticket_id}-{int(r.leg_no)}", "et_date": r.et_date,
            "start_time": r.start_time, "game_id": int(r.game_id), "league": r.league,
            "match": r.match, "kind": "owner", "market": r.market, "method": r.ticket_type,
            "pick": r.pick, "line": _value(r.line), "odds": _value(r.odds), "votes": None,
            "total_votes": None, "status": r.status, "result": result, "units": _value(r.units),
            "title": r.ticket_label, "observation": r.basis, "hypothesis": None, "follow_up": None,
            "source": "Vé của bạn",
        })

    for index, note in enumerate(_manual_notes(notes_path), 1):
        rows.append({
            "entry_id": str(note.get("id") or f"note-{index}"), "et_date": str(note.get("et_date") or ""),
            "start_time": note.get("start_time"), "game_id": note.get("game_id"),
            "league": str(note.get("league") or ""), "match": str(note.get("match") or ""),
            "kind": "note", "market": note.get("market"), "method": note.get("decision"),
            "pick": note.get("pick"), "line": note.get("line"), "odds": note.get("odds"),
            "votes": note.get("votes"), "total_votes": note.get("total_votes"),
            "status": str(note.get("status") or "hypothesis"), "result": note.get("result"),
            "units": note.get("units"), "title": str(note.get("title") or "Ghi chú nghiên cứu"),
            "observation": str(note.get("observation") or ""),
            "hypothesis": str(note.get("hypothesis") or ""),
            "follow_up": str(note.get("follow_up") or ""), "source": "Ghi chú của owner",
        })

    if not rows:
        return pd.DataFrame(columns=COLS).astype(object)
    out = pd.DataFrame(rows, columns=COLS).astype(object)
    out["_sort_time"] = pd.to_datetime(out["start_time"], utc=True, errors="coerce")
    out = out.sort_values(["et_date", "_sort_time", "entry_id"], ascending=[False, False, False],
                          kind="stable", na_position="last").drop(columns="_sort_time")
    return out.reset_index(drop=True).astype(object)
