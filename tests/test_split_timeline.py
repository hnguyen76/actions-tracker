from datetime import datetime, timedelta, timezone
import json

import pandas as pd

from actions_tracker.analysis.split_timeline import _estimate, split_timeline
from actions_tracker.build_site import build_site


def test_hourly_history_uses_only_observations_available_at_the_hour(tmp_path):
    def pair(stamp, line, tickets, **extra):
        return [dict(league="nba", game_id=7, market="spread", side=side, away_abbr="SAS", home_abbr="MEM",
                     start_time="2026-12-09T02:30:00Z", captured_at=stamp, source_updated_at=stamp,
                     line=line if side == "away" else -line, odds=-110, money_pct=50,
                     tickets_pct=tickets if side == "away" else 100 - tickets,
                     internal_notes="private text", **extra) for side in ("away", "home")]

    rows = (pair("2026-12-08T18:05:00Z", -6.5, 73, last_captured_at="2026-12-08T19:01:00Z")
            + pair("2026-12-08T19:05:00Z", -7, 62)
            + pair("2026-12-08T20:05:00Z", -7.5, 24)
            + pair("2026-12-09T02:30:00Z", -25, 10))
    timeline = split_timeline([dict(rows[0], game_id=7)], {"draftkings": rows}, "2026-12-08T20:00:00Z")
    market = timeline.iloc[0]["markets"]["spread"]
    points = market["history"]["draftkings"]
    assert [r[1]["sides"][0]["tickets_pct"] for r in points] == [73, 73, 62]
    assert points[1][1]["captured_at"] == "2026-12-08T18:05:00+00:00"
    assert not market["forecasts"]
    build_site({"Split_Timeline": timeline, "Research_Journal": pd.DataFrame([{"note": "private text"}])},
               [], tmp_path, None, "2026-12-08T20:00:00Z")
    data = json.loads((tmp_path / "snapshot-data.json").read_text())
    assert not data["tables"]
    content = (tmp_path / data["table_files"]["Split_Timeline"]["7"]).read_text()
    assert "private text" not in content
    assert "spread" in json.loads(content)


def test_forecast_requires_earlier_samples_and_beats_no_change_on_holdout():
    start = datetime(2026, 10, 1, tzinfo=timezone.utc)
    samples = []
    for i in range(32):
        close = start + timedelta(days=i)
        movement = (i % 5) - 2
        samples.append((close, close - timedelta(hours=1), [1, 0, movement], movement * 2))
    assert _estimate(samples, start + timedelta(days=5), 60, [1, 0, 2], "tickets_pct") is None
    model = _estimate(samples, start + timedelta(days=42), 60, [1, 0, 2], "tickets_pct")
    assert model["value"] == 64
    assert model["low"] <= model["value"] <= model["high"]
    assert model["mae"] < model["baseline_mae"]
    constant = [(close, mark, features, 0) for close, mark, features, _ in samples]
    assert _estimate(constant, start + timedelta(days=42), 60, [1, 0, 2], "tickets_pct") is None


def test_history_keeps_final_ten_minute_timestamps_and_ignores_kickoff_quote():
    fixture = {"league": "nba", "game_id": 7, "start_time": "2026-12-09T02:10:00Z"}
    rows = [
        dict(fixture, market="spread", side=side, away_abbr="SAS", home_abbr="MEM", line=line, odds=-110,
             captured_at=stamp, source_updated_at=stamp, tickets_pct=50, money_pct=50)
        for stamp in ("2026-12-09T01:00:00Z", "2026-12-09T02:00:00Z", "2026-12-09T02:08:00Z", fixture["start_time"])
        for side, line in (("away", -4.5), ("home", 4.5))
    ]
    table = split_timeline([fixture], {"draftkings": rows}, "2026-12-09T02:20:00Z")
    points = table.iloc[0]["markets"]["spread"]["history"]["draftkings"]
    assert [point[0] for point in points] == [
        "2026-12-09T01:00:00+00:00", "2026-12-09T02:00:00+00:00", "2026-12-09T02:08:00+00:00",
    ]
