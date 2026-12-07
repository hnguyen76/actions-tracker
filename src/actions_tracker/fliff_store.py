"""Store the two sides displayed together on a Fliff NFL Summary card."""

import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

MARKET_SIDES = {"ml": ("away", "home"), "spread": ("away", "home"), "total": ("over", "under")}
_SCHEMA = """CREATE TABLE IF NOT EXISTS observations (
    game_id INTEGER NOT NULL, away_abbr TEXT NOT NULL, home_abbr TEXT NOT NULL,
    start_time TEXT NOT NULL, market TEXT NOT NULL, captured_at TEXT NOT NULL, time_basis TEXT NOT NULL,
    first_picks INTEGER NOT NULL, first_coins INTEGER NOT NULL,
    second_picks INTEGER NOT NULL, second_coins INTEGER NOT NULL,
    PRIMARY KEY (game_id, market, captured_at))"""


def utc_stamp(value: str) -> str:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("Giờ chụp và giờ bắt đầu cần có múi giờ.")
    return stamp.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _path(data_dir: Path) -> Path:
    return data_dir / "private" / "fliff_splits.sqlite3"


def store_fliff_observation(data_dir: Path, *, game_id: int, away_abbr: str, home_abbr: str,
                            start_time: str, market: str, captured_at: str,
                            sides: dict[str, tuple[int, int]], time_basis: str = "explicit") -> bool:
    """Insert a complete pregame card. Exact retries succeed without creating another observation."""
    if market not in MARKET_SIDES or set(sides) != set(MARKET_SIDES[market]):
        raise ValueError("Ảnh Fliff phải có đủ hai bên của cùng một kèo.")
    first, second = (sides[key] for key in MARKET_SIDES[market])
    if not all(isinstance(pair, (list, tuple)) and len(pair) == 2 for pair in (first, second)):
        raise ValueError("Mỗi bên phải có % Picks và % Coins.")
    if any(type(v) is not int or not 0 <= v <= 100 for v in (*first, *second)):
        raise ValueError("Tỷ lệ Fliff không hợp lệ.")
    if any(a + b != 100 for a, b in zip(first, second)):
        raise ValueError("Tỷ lệ của hai bên không cộng thành 100%.")
    start_time, captured_at = utc_stamp(start_time), utc_stamp(captured_at)
    if captured_at >= start_time or time_basis not in {"explicit", "assumed_et"}:
        raise ValueError("Cần thời điểm chụp rõ ràng trước giờ thi đấu.")
    if not away_abbr or not home_abbr or away_abbr == home_abbr or not isinstance(game_id, int) or game_id <= 0:
        raise ValueError("Không xác định được trận của ảnh Fliff.")
    values = (game_id, away_abbr, home_abbr, start_time, market, captured_at, time_basis, *first, *second)
    path = _path(data_dir)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(_SCHEMA)
        last = conn.execute("SELECT * FROM observations WHERE game_id=? AND market=? AND captured_at=?",
                            (game_id, market, captured_at)).fetchone()
        if last is not None:
            if last != values:
                raise ValueError("Hai ảnh cùng thời điểm có dữ liệu khác nhau.")
            return False
        conn.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?,?,?,?,?)", values)
    return True


def side_rows(observation):
    """A screenshot capture time is an observation time; Fliff gives no publication time."""
    teams = MARKET_SIDES[observation["market"]]
    for side, prefix in zip(teams, ("first", "second")):
        yield {
            "game_id": int(observation["game_id"]), "away_abbr": observation["away_abbr"],
            "home_abbr": observation["home_abbr"], "start_time": observation["start_time"],
            "market": observation["market"], "side": side, "captured_at": observation["captured_at"],
            "source_updated_at": observation["captured_at"], "time_basis": observation["time_basis"],
            "picks_pct": int(observation[f"{prefix}_picks"]), "coins_pct": int(observation[f"{prefix}_coins"]),
        }


def read_fliff_splits(data_dir: Path) -> list[dict]:
    path = _path(data_dir)
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
            conn.row_factory = sqlite3.Row
            return [row for card in conn.execute("SELECT * FROM observations ORDER BY captured_at") for row in side_rows(card)]
    except (sqlite3.Error, OSError, ValueError, KeyError) as exc:
        logging.getLogger(__name__).warning("Chưa đọc được lịch sử Fliff (%s).", type(exc).__name__)
        return []
