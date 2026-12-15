from actions_tracker import db
from actions_tracker.analysis.split_results import split_results

START = "2026-12-07T01:20:00.000Z"  # Sunday night ET


def _conn(tmp_path, status="complete", home=20, away=27):
    conn = db.connect(tmp_path / "a.db")
    conn.execute("INSERT INTO games(id, league, start_time, status, home_abbr, away_abbr, home_score, away_score) "
                 "VALUES (1, 'nfl', ?, ?, 'PIT', 'HOU', ?, ?)", (START, status, home, away))
    conn.executemany("INSERT INTO closing_lines(game_id, market, side, line, odds, captured_at) VALUES (1,?,?,?,?,?)", [
        ("spread", "away", -3.0, -110, START), ("spread", "home", 3.0, -110, START),
        ("total", "over", 44.5, -105, START), ("total", "under", 44.5, -115, START),
        ("ml", "away", None, -150, START), ("ml", "home", None, 130, START)])
    return conn


def _row(market, side, tickets, money, at="2026-12-07T00:44:00.000Z", kind="draftkings", line=None, **extra):
    return {"kind": kind, "game_id": 1, "market": market, "side": side, "tickets_pct": tickets,
            "money_pct": money, "captured_at": at, "line": line, "odds": -110, "start_time": START,
            "league": "nfl", "match": "HOU@PIT", "away_abbr": "HOU", "home_abbr": "PIT", **extra}


def _by(rows, **want):
    return [r for r in rows if all(r[k] == v for k, v in want.items())]


def test_last_pregame_reading_graded_by_tickets_money_and_sharp_gap(tmp_path):
    rows = [
        # an earlier reading is replaced by the last one before kickoff
        _row("spread", "away", 40, 40, at="2026-12-06T18:00:00.000Z"), _row("spread", "home", 60, 60, at="2026-12-06T18:00:00.000Z"),
        _row("spread", "away", 70, 86), _row("spread", "home", 30, 14),
        # a reading after kickoff is ignored
        _row("spread", "away", 10, 10, at="2026-12-07T02:00:00.000Z"), _row("spread", "home", 90, 90, at="2026-12-07T02:00:00.000Z"),
        _row("total", "over", 75, 40), _row("total", "under", 25, 60),
        _row("ml", "away", 80, 90), _row("ml", "home", 20, 10),
    ]
    out = split_results(rows, _conn(tmp_path))
    spread = {r["method"]: r for r in _by(out, market="spread")}
    assert {m: (r["pick"], r["line"], r["result"]) for m, r in spread.items()} == {
        "tickets": ("HOU", -3.0, "win"), "money": ("HOU", -3.0, "win"), "sharp": ("HOU", -3.0, "win"),
        "crowd": ("HOU", -3.0, "win")}  # 70% of tickets and 86% of money
    assert spread["tickets"]["tickets_pct"] == 70 and spread["tickets"]["money_pct"] == 86
    assert round(spread["tickets"]["units"], 3) == 0.909
    total = {r["method"]: r for r in _by(out, market="total")}
    # 47 points: over 44.5 wins; money and the sharp gap sit on the under
    assert {m: (r["pick"], r["result"]) for m, r in total.items()} == {
        "tickets": ("Over", "win"), "money": ("Under", "loss"), "sharp": ("Under", "loss")}  # no 🔥: money 40/60
    assert "crowd" not in {r["method"] for r in _by(out, market="ml")}  # never on moneyline
    assert total["money"]["units"] == -1.0
    assert {r["split_source"] for r in out} == {"draftkings"} and {r["day_group"] for r in out} == {"T7-CN"}
    assert {r["kind"] for r in out} == {"split_result"} and {r["et_date"] for r in out} == {"2026-12-06"}


def test_ties_small_gaps_unfinished_games_and_non_split_sources_are_skipped(tmp_path):
    rows = [
        _row("spread", "away", 50, 55), _row("spread", "home", 50, 45),  # tickets tie, gap only 5
        _row("ml", "away", None, None, kind="prediction", price_pct=60),  # Kalshi price, not a split
        _row("ml", "home", None, None, kind="prediction", price_pct=40),
    ]
    out = split_results(rows, _conn(tmp_path))
    assert [(r["market"], r["method"], r["pick"]) for r in out] == [("spread", "money", "HOU")]
    assert split_results(rows, _conn(tmp_path / "x", status=None)) == []


def test_public_boards_use_provider_and_picks_count_as_tickets(tmp_path):
    rows = [
        _row("ml", "away", None, None, kind="public_split", split_source="covers", provider="Covers", picks_pct=35),
        _row("ml", "home", None, None, kind="public_split", split_source="covers", provider="Covers", picks_pct=65),
        _row("ml", "away", None, None, kind="fliff", picks_pct=58, coins_pct=90),
        _row("ml", "home", None, None, kind="fliff", picks_pct=42, coins_pct=10),
    ]
    out = split_results(rows, _conn(tmp_path))
    # Fliff coins are play money, so Fliff only grades its picks share
    assert sorted((r["split_source"], r["source_label"], r["method"], r["pick"], r["result"], r["odds"]) for r in out) == [
        ("covers", "Covers", "tickets", "PIT", "loss", 130), ("fliff", "Fliff", "tickets", "HOU", "win", -150)]


def test_pregame_split_averages_real_money_sources_for_past_plays(tmp_path):
    from actions_tracker.analysis.split_results import pregame_splits
    rows = [
        _row("spread", "away", 70, 80), _row("spread", "home", 30, 20),
        _row("spread", "away", 60, 70, kind="yahoo"), _row("spread", "home", 40, 30, kind="yahoo"),
        # Fliff coins and pick'em polls are not real money; a later post-kickoff reading is ignored.
        _row("spread", "away", 99, None, kind="fliff", picks_pct=99, coins_pct=99),
        _row("spread", "home", 1, None, kind="fliff", picks_pct=1, coins_pct=1),
        _row("spread", "away", 90, 90, kind="public_split", split_source="covers", sample_type="community"),
        _row("spread", "home", 10, 10, kind="public_split", split_source="covers", sample_type="community"),
        _row("spread", "away", 5, 5, kind="yahoo", at="2026-12-07T02:00:00.000Z"),
        _row("spread", "home", 95, 95, kind="yahoo", at="2026-12-07T02:00:00.000Z"),
        _row("total", "over", 55, None), _row("total", "under", 45, None),  # no money share
    ]
    got = pregame_splits(rows, _conn(tmp_path))
    assert got == {(1, "spread"): {"away": (65.0, 75.0), "home": (35.0, 25.0), "sources": 2}}


def test_past_plays_get_the_majority_side_pregame_split():
    import pandas as pd
    from actions_tracker.analysis import with_pregame_split
    past = pd.DataFrame([{"game_id": 1, "market": "spread", "side": "home"},
                         {"game_id": 1, "market": "total", "side": "over"},
                         {"game_id": None, "market": "spread", "side": "away"}])
    got = with_pregame_split(past, {(1, "spread"): {"away": (65.0, 75.0), "home": (35.0, 25.0), "sources": 2}})
    assert got["split_tickets"].tolist()[0] == 35.0 and pd.isna(got["split_tickets"].tolist()[1])
    assert got["split_money"].tolist()[0] == 25.0
    assert got["split_sources"].tolist()[0] == 2
    assert pd.isna(got["split_sources"].tolist()[1])
