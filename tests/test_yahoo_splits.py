from pathlib import Path
from shutil import copyfile

import pytest

from actions_tracker.yahoo_splits import store_yahoo_splits, yahoo_history

GAME = {"id": 291021, "away_abbr": "DAL", "home_abbr": "SEA", "start_time": "2026-12-08T01:15:00Z"}
SOURCE = "https://sports.yahoo.com/nfl/dallas-cowboys-seattle-seahawks/"
FIRST = "2026-12-07T23:20:00Z"
LAST = "2026-12-07T23:25:00Z"
REPO = Path(__file__).resolve().parents[1]


def spread():
    return [dict(market="spread", side="away", line=6, odds=-108, tickets_pct=64.2, money_pct=59.41),
            dict(market="spread", side="home", line=-6, odds=-110, tickets_pct=35.8, money_pct=40.59)]


def store(data_dir, rows, stamp=FIRST):
    return store_yahoo_splits(data_dir, GAME, rows, bets_captured_at=stamp, money_captured_at=stamp,
                              source_url=SOURCE, provider="Action Network")


def test_recorded_app_tabs_distinguish_money_bets_and_capture_times(tmp_path):
    copyfile(REPO / "data" / "yahoo_recorded.csv", tmp_path / "yahoo_recorded.csv")
    assert yahoo_history(tmp_path, "2026-12-07T18:18:59-05:00") == []
    rows = yahoo_history(tmp_path, "2026-12-07T18:19:00-05:00")
    assert len(rows) == 6
    assert len({row["entry_id"] for row in rows}) == 6
    assert all(r["bets_captured_at"] == "2026-12-07T23:18:00.000Z" for r in rows)
    assert all(r["money_captured_at"] == "2026-12-07T23:19:00.000Z" for r in rows)
    assert all(r["capture_method"] == "screenshot" and r["provider"] is None for r in rows)
    assert all(r["et_date"] == "2026-12-07" and r["kind"] == "yahoo" for r in rows)
    values = {(r["market"], r["side"]): (r["line"], r["odds"], r["tickets_pct"], r["money_pct"]) for r in rows}
    assert values["spread", "away"] == (6, -108, 64, 59)
    assert values["ml", "away"] == (None, 212, 18, 41)
    assert values["total", "over"] == (51.5, -104, 70, 81)


def test_web_snapshots_store_decimals_and_coalesce_consistently(tmp_path):
    first = spread()
    assert store(tmp_path, first) == 1
    assert store(tmp_path, list(reversed(first))) == 0
    assert store(tmp_path, first, LAST) == 0
    assert yahoo_history(tmp_path, "2026-12-07T23:19:59Z") == []
    records = yahoo_history(tmp_path, LAST)
    assert len(records) == 2
    for r in records:
        assert r["capture_method"] == "web" and r["provider"] == "Action Network"
        assert r["source_url"] == SOURCE
        assert r["source_updated_at"] == "2026-12-07T23:20:00.000Z"
        assert r["last_source_updated_at"] == "2026-12-07T23:25:00.000Z"
    assert records[0]["money_pct"] == 59.41
    assert records[0]["tickets_pct"] == 64.2
    assert yahoo_history(tmp_path, FIRST)[0]["last_source_updated_at"] == "2026-12-07T23:20:00.000Z"
    first[0]["line"], first[1]["line"] = 5.5, -5.5
    assert store(tmp_path, first, "2026-12-07T23:28:00Z") == 1
    new = yahoo_history(tmp_path, "2026-12-07T23:30:00Z")
    assert len(new) == 4
    assert all(abs(q["line"]) == 5.5 for q in new if q["captured_at"] > "2026-12-07T23:25:00.000Z")


@pytest.mark.parametrize("source_rows", [
    spread()[:1], [dict(q, money_pct=None) for q in spread()],
    [dict(q, tickets_pct=0) for q in spread()], [dict(q, line=6) for q in spread()],
    [dict(q, market="ml") for q in spread()], [dict(q, line=float('nan')) for q in spread()],
])
def test_invalid_source_market_never_enters_history(source_rows, tmp_path):
    assert store(tmp_path, source_rows) == 0
    assert not (tmp_path / "private").exists()


def test_skips_kickoff_and_survives_unreadable_private_store(tmp_path):
    assert store(tmp_path, spread(), "2026-12-07T20:15:00-05:00") == 0
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "yahoo_splits.sqlite3").write_text("bad archive")
    copyfile(REPO / "data" / "yahoo_recorded.csv", tmp_path / "yahoo_recorded.csv")
    assert len(yahoo_history(tmp_path, LAST)) == 6
