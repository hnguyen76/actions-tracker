"""Pregame Fliff Summary readings, from phone captures or transcribed screenshots."""

import csv
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from actions_tracker.config import TZ
from actions_tracker.fliff_store import MARKET_SIDES, read_fliff_splits, side_rows, utc_stamp


def fliff_history(data_dir: Path, as_of: str) -> list[dict]:
    cutoff = utc_stamp(as_of)
    rows = []
    seed = data_dir / "fliff_recorded.csv"
    if seed.is_file():
        with seed.open(encoding="utf-8", newline="") as file:
            rows.extend(row for card in csv.DictReader(file) for row in side_rows(card))
    rows.extend(read_fliff_splits(data_dir))
    recorded = {}
    for row in rows:
        stamp = row["captured_at"]
        if stamp > cutoff or stamp >= row["start_time"]:
            continue
        entry_id = f"fliff-{row['game_id']}-{row['market']}-{row['side']}-{stamp}"
        recorded[entry_id] = {
            **row, "kind": "fliff", "league": "nfl", "entry_id": entry_id,
            "match": f"{row['away_abbr']}@{row['home_abbr']}",
            "et_date": datetime.fromisoformat(row["start_time"]).astimezone(ZoneInfo(TZ)).date().isoformat(),
        }
    return list(recorded.values())


def latest_fliff_splits(rows: list[dict]) -> dict:
    latest = {}
    for row in rows:
        key = row["game_id"], row["market"]
        captured = row["captured_at"]
        if key not in latest or captured > latest[key]["captured_at"]:
            latest[key] = {"market": row["market"], "captured_at": captured,
                           "source_updated_at": captured, "time_basis": row["time_basis"], "sides": {}}
        if captured == latest[key]["captured_at"]:
            side = row["side"]
            latest[key]["sides"][side] = {"label": row.get(f"{side}_abbr") or side.title(),
                                          "picks_pct": row["picks_pct"], "coins_pct": row["coins_pct"]}
    complete = {}
    for key, card in latest.items():
        pair = MARKET_SIDES[key[1]]
        if set(card["sides"]) == set(pair):
            complete[key] = {**card, "sides": [card["sides"][side] for side in pair]}
    return complete
