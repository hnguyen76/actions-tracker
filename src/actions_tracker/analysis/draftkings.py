"""Pregame DraftKings observations used by the private journal and issued picks."""

import csv
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from actions_tracker.config import TZ
from actions_tracker.draftkings_store import read_draftkings_splits


def _recorded_splits(path: Path):
    """Initial public board readings saved before the phone collector was installed."""
    if path.exists():
        with path.open(encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file):
                yield {**row, "game_id": int(row["game_id"]), "captured_at": row["captured_at"] or None,
                       "line": float(row["line"]) if row["line"] else None, "odds": int(row["odds"]),
                       "tickets_pct": int(row["tickets_pct"]), "money_pct": int(row["money_pct"])}


def draftkings_history(data_dir: Path, as_of: str) -> list[dict]:
    cutoff = datetime.fromisoformat(as_of).timestamp()
    records = {}
    for row in [*_recorded_splits(data_dir / "draftkings_recorded.csv"), *read_draftkings_splits(data_dir)]:
        source = row["source_updated_at"]
        first = row.get("captured_at") or source
        if datetime.fromisoformat(first).timestamp() > cutoff:
            continue
        if row.get("last_captured_at") and datetime.fromisoformat(row["last_captured_at"]).timestamp() > cutoff:
            row = {**row, "last_captured_at": first, "last_source_updated_at": source}
        league = row.get("league", "nfl")
        prefix = "dk" if league == "nfl" else f"dk-{league}"
        entry_id = f"{prefix}-{row['game_id']}-{row['market']}-{row['side']}-{source}"
        records[entry_id] = {
            **row, "entry_id": entry_id, "kind": "draftkings", "league": league,
            "match": f"{row['away_abbr']}@{row['home_abbr']}",
            "et_date": datetime.fromisoformat(row["start_time"]).astimezone(ZoneInfo(TZ)).date().isoformat(),
        }
    return list(records.values())


def latest_market_splits(rows: list[dict], *, league: str | None = None) -> dict:
    """Select both sides of the same most recent market observation."""
    latest = {}
    leagues = {}
    ambiguous = set()
    for row in rows:
        sport = row.get("league", "nfl")
        if league is not None and league != sport:
            continue
        key = row["game_id"], row["market"]
        if leagues.setdefault(key, sport) != sport:
            ambiguous.add(key)
            continue
        stamp = row.get("last_source_updated_at") or row["source_updated_at"]
        captured = row.get("last_captured_at") or row.get("captured_at")
        order = (stamp, captured or "")
        if key not in latest or order > latest[key]["order"]:
            latest[key] = {"market": row["market"], "source_updated_at": stamp,
                           "captured_at": captured, "order": order, "sides": {}}
            for field in ("bets_captured_at", "money_captured_at", "provider", "time_basis", "split_source", "source_label",
                          "source_url", "source_type", "sample_type", "published_at"):
                if row.get(field):
                    latest[key][field] = row[field]
            if row.get("last_published_at"):
                latest[key]["published_at"] = row["last_published_at"]
        if order == latest[key]["order"]:
            side = row["side"]
            label = row.get(f"{side}_abbr") or side.title()
            latest[key]["sides"][side] = {"label": label, "line": row["line"],
                                          "tickets_pct": row["tickets_pct"], "money_pct": row["money_pct"]}
            for flag in ("tickets_derived", "money_derived"):
                if row.get(flag):
                    latest[key]["sides"][side][flag] = True
            if row.get("sample_type") == "community":
                latest[key]["sides"][side].update(picks_pct=row["picks_pct"], pick_count=row.get("pick_count"))
    result = {}
    for key, quote in latest.items():
        pair = ("over", "under") if key[1] == "total" else ("away", "home")
        if key not in ambiguous and all(side in quote["sides"] for side in pair):
            del quote["order"]
            result[key] = {**quote, "sides": [quote["sides"][s] for s in pair]}
    return result
