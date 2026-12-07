import json
import shutil
from pathlib import Path

import pandas as pd
import pytest

from actions_tracker.analysis.fliff import fliff_history, latest_fliff_splits
from actions_tracker.analysis.signals import signals
from actions_tracker.fliff_store import read_fliff_splits, store_fliff_observation


CARD = {"game_id": 291021, "away_abbr": "DAL", "home_abbr": "SEA", "market": "spread",
        "start_time": "2026-12-08T01:15:00Z", "captured_at": "2026-12-07T18:19:00-05:00",
        "sides": {"away": (60, 65), "home": (40, 35)}}


def test_store_complete_pregame_card_retains_old_captures_and_handles_retries(tmp_path):
    assert store_fliff_observation(tmp_path, **CARD)
    assert not store_fliff_observation(tmp_path, **CARD)
    with pytest.raises(ValueError):
        store_fliff_observation(tmp_path, **{**CARD, "sides": {"away": (50, 60), "home": (50, 40)}})
    assert store_fliff_observation(tmp_path, **{**CARD, "captured_at": "2026-12-07T17:10:00-05:00"})
    assert len(read_fliff_splits(tmp_path)) == 4
    rows = fliff_history(tmp_path, "2026-12-07T18:18:00-05:00")
    assert len(rows) == 2
    assert {r["captured_at"] for r in rows} == {"2026-12-07T22:10:00.000Z"}


@pytest.mark.parametrize("invalid", [
    {"sides": {"home": (10, 50)}},
    {"sides": {"away": (58, 63), "home": (42, 39)}},
    {"sides": {"away": (58, 163), "home": (42, -63)}},
    {"market": "total"},
    {"captured_at": "2026-12-07T18:18"},
    {"captured_at": CARD["start_time"]},
])
def test_invalid_screenshot_never_creates_store(tmp_path, invalid):
    with pytest.raises(ValueError):
        store_fliff_observation(tmp_path, **{**CARD, **invalid})
    assert not (tmp_path / "private").exists()


def test_seed_and_phone_merge_only_same_market_and_mark_issued_signals(tmp_path):
    seed = Path(__file__).resolve().parents[1] / "data" / "fliff_recorded.csv"
    shutil.copyfile(seed, tmp_path / seed.name)
    assert fliff_history(tmp_path, "2026-12-07T23:17:59Z") == []
    store_fliff_observation(tmp_path, **CARD)
    rows = fliff_history(tmp_path, "2026-12-07T23:20:00Z")
    assert len(rows) == 8
    quotes = latest_fliff_splits(rows)
    assert quotes[(291021, "spread")]["sides"][0] == {"label": "DAL", "picks_pct": 60, "coins_pct": 65}
    assert quotes[(291021, "ml")]["sides"][0] == {"label": "DAL", "picks_pct": 34, "coins_pct": 43}
    assert quotes[(291021, "total")]["sides"][1] == {"label": "Under", "picks_pct": 37, "coins_pct": 32}
    assert quotes[(291021, "ml")]["time_basis"] == "assumed_et"
    assert quotes[(291021, "spread")]["time_basis"] == "explicit"
    # If a future reader supplies only half a new card, do not join it with an older side.
    partial = dict(rows[-1], captured_at="2026-12-07T23:20:00.000Z")
    assert (291021, partial["market"]) not in latest_fliff_splits([*rows, partial])
    decisions = pd.DataFrame([dict(game_id=291021, market="ml", action="skip", stake_u=0., bet_side="away"),
                              dict(game_id=291021, market="total", action="mine", stake_u=1., bet_side="over")])
    empty = pd.DataFrame()
    result = signals(decisions, empty, empty, empty, empty, empty, empty, empty, fliff=quotes)
    [signal] = result.itertuples()
    assert (signal.signal_kind, signal.game_id, signal.market) == ("fliff_public", 291021, "total")
    assert "money" not in signal.signal_args and "line" not in signal.signal_args
    assert json.loads(signal.signal_args)["sides"] == quotes[(291021, "total")]["sides"]
