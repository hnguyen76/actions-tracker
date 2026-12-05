import pandas as pd

from actions_tracker import db, live
from actions_tracker.analysis.second_half import (
    ACTIVE_STRATEGY_ID,
    LEGACY_STRATEGY_ID,
    STRATEGY_EFFECTIVE_AT,
    second_half_plays,
    second_half_summary,
    sync_second_half_decisions,
)


def _database(tmp_path):
    conn = db.connect(tmp_path / "second-half.db")
    db.upsert_games(conn, [
        dict(id=1, league="ncaaf", start_time="2026-11-23T00:30:00.000Z", away_abbr="AWY", home_abbr="HOM",
             away_name="Away", home_name="Home", status="complete", away_score=30, home_score=28),
        dict(id=2, league="nba", start_time="2026-11-23T02:00:00.000Z", away_abbr="A2", home_abbr="H2",
             away_name="Away 2", home_name="Home 2"),
    ], "t")
    conn.execute(live.SECOND_HALF_SCHEMA)
    conn.executemany(
        "INSERT INTO second_half_snapshots(game_id, league, espn_event_id, captured_at, away_score_1h, "
        "home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, "
        "second_spread_home, second_total) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (1, "ncaaf", "101", "2026-11-23T01:45:00.000Z", 10, 14, 2.5, -2.5, 27.5, 4.5, -4.5, 24.5),
            (2, "nba", "102", "2026-11-23T03:15:00.000Z", 50, 50, 1.5, -1.5, 100.0, 2.5, -2.5, 110.5),
        ])
    conn.commit()
    return conn


def test_second_half_plays_grade_from_saved_half_score_and_final(tmp_path):
    plays = second_half_plays(_database(tmp_path))
    game = plays[plays.game_id == 1].set_index("market")
    assert set(game.index) == {"spread", "total"}
    assert game.loc["spread", "pick"] == "AWY" and game.loc["spread", "line"] == 4.5
    assert game.loc["spread", "score_1h"] == "10-14" and game.loc["spread", "score_2h"] == "20-14"
    assert (game.loc["spread", "first_result_code"], game.loc["spread", "first_result_team"]) == (
        "spread_loss", "AWY")
    assert game.loc["spread", "result"] == "win" and game.loc["spread", "units"] == 10 / 11
    assert game.loc["total", "pick_side"] == "over" and game.loc["total", "result"] == "win"
    assert game.loc["total", "first_result_code"] == "under" and pd.isna(
        game.loc["total", "first_result_team"])
    assert set(game.strategy_id) == {LEGACY_STRATEGY_ID}
    assert set(game.action) == {"track"} and set(game.stake_u) == {0.0}
    pending = plays[plays.game_id == 2]
    assert len(pending) == 1  # 1H total push creates no total play
    assert pending.iloc[0].result == "pending" and pd.isna(pending.iloc[0].score_2h)
    assert set(plays.et_date) == {"2026-11-22"}  # game dates are grouped in Eastern time


def test_second_half_summary_keeps_daily_cumulative_and_splits(tmp_path):
    summary = second_half_summary(second_half_plays(_database(tmp_path)))
    daily = summary.query("scope == 'day' and league == 'ALL' and market == 'ALL'").iloc[0]
    assert (daily.wins, daily.losses, daily.pushes, daily.pending, daily.tracked) == (2, 0, 0, 1, 3)
    assert daily.win_pct == 1 and daily.units == 20 / 11 and daily.roi == 10 / 11
    cumulative = summary.query("scope == 'all' and league == 'ALL' and market == 'ALL'").iloc[0]
    assert cumulative.et_date == "ALL" and cumulative.tracked == 3
    assert len(summary.query("scope == 'day' and league == 'ncaaf' and market == 'spread'")) == 1


def test_second_half_analysis_empty_without_snapshots(tmp_path):
    conn = db.connect(tmp_path / "empty.db")
    assert second_half_plays(conn).empty
    assert second_half_summary(second_half_plays(conn)).empty


def _new_strategy_database(tmp_path):
    conn = db.connect(tmp_path / "immutable-second-half.db")
    db.upsert_games(conn, [
        dict(id=11, league="nfl", start_time="2026-11-29T18:00:00.000Z", away_abbr="NYJ", home_abbr="LAC",
             away_name="New York Jets", home_name="Los Angeles Chargers", status="complete",
             away_score=30, home_score=28),
        dict(id=12, league="nba", start_time="2026-11-29T20:00:00.000Z", away_abbr="BOS", home_abbr="MIA",
             away_name="Boston Celtics", home_name="Miami Heat"),
    ], "t")
    conn.execute(live.SECOND_HALF_SCHEMA)
    conn.executemany(
        "INSERT INTO second_half_snapshots(game_id,league,espn_event_id,captured_at,away_score_1h,home_score_1h,"
        "first_spread_away,first_spread_home,first_total,second_spread_away,second_spread_home,second_total,"
        "first_source,second_source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            (11, "nfl", "401", STRATEGY_EFFECTIVE_AT, 10, 14, 2.5, -2.5, 27.5, 4.5, -4.5, 24.5,
             "ESPN", "WagerHub"),
            (12, "nba", "402", STRATEGY_EFFECTIVE_AT, 50, 55, 3.5, -3.5, 104.5, 4.5, -4.5, 109.5,
             "ESPN", "WagerHub"),
        ])
    conn.execute("UPDATE second_half_snapshots SET second_spread_source='WagerHub',second_total_source='WagerHub'")
    conn.commit()
    return conn


def test_new_strategy_recommends_only_nfl_spread_at_half_unit_and_tracks_everything_else(tmp_path):
    conn = _new_strategy_database(tmp_path)
    assert sync_second_half_decisions(conn, STRATEGY_EFFECTIVE_AT) == 4
    decisions = {(r["game_id"], r["market"]): dict(r) for r in conn.execute(
        "SELECT * FROM second_half_decisions ORDER BY game_id,market")}
    nfl_spread = decisions[(11, "spread")]
    assert (nfl_spread["strategy_id"], nfl_spread["action"], nfl_spread["stake_u"]) == (
        ACTIVE_STRATEGY_ID, "bet", 0.5)
    assert (nfl_spread["pick_side"], nfl_spread["pick"], nfl_spread["line"]) == ("away", "NYJ", 4.5)
    for key in ((11, "total"), (12, "spread"), (12, "total")):
        assert decisions[key]["action"] == "track" and decisions[key]["stake_u"] == 0
    assert sync_second_half_decisions(conn, "2026-11-29T05:05:00.000Z") == 0

    play = second_half_plays(conn).query("game_id == 11 and market == 'spread'").iloc[0]
    assert play.action == "bet" and bool(play.recommended) and play.units == 5 / 11
    summary = second_half_summary(second_half_plays(conn))
    row = summary.query("scope == 'all' and league == 'nfl' and market == 'spread'").iloc[0]
    assert row.units == 5 / 11 and row.roi == 10 / 11


def test_configured_wagerhub_gets_one_poll_cycle_before_espn_fallback_is_committed(tmp_path):
    conn = _new_strategy_database(tmp_path)
    conn.execute("UPDATE second_half_snapshots SET second_source='ESPN',second_spread_source='ESPN' WHERE game_id=11")
    conn.execute(live.LINE_HISTORY_SCHEMA)
    conn.execute("INSERT INTO second_half_line_history VALUES (11,'spread',4.5,?)",
                 (STRATEGY_EFFECTIVE_AT,))
    conn.commit()

    # Research-only markets still materialize, but the real-money NFL spread waits briefly for WagerHub.
    assert sync_second_half_decisions(conn, STRATEGY_EFFECTIVE_AT, prefer_wagerhub=True) == 3
    assert conn.execute(
        "SELECT 1 FROM second_half_decisions WHERE game_id=11 AND market='spread'").fetchone() is None

    later = "2026-11-29T05:05:00.000Z"
    conn.execute("UPDATE second_half_snapshots SET captured_at=? WHERE game_id=11", (later,))
    conn.commit()
    assert sync_second_half_decisions(conn, later, prefer_wagerhub=True) == 1
    saved = conn.execute(
        "SELECT line,second_source,decided_at FROM second_half_decisions WHERE game_id=11 AND market='spread'"
    ).fetchone()
    assert tuple(saved) == (4.5, "ESPN", later)


def test_wagerhub_line_during_the_grace_window_is_committed_immediately(tmp_path):
    conn = _new_strategy_database(tmp_path)
    conn.execute("UPDATE second_half_snapshots SET second_source='ESPN',second_spread_source='ESPN' WHERE game_id=11")
    conn.execute(live.LINE_HISTORY_SCHEMA)
    conn.execute("INSERT INTO second_half_line_history VALUES (11,'spread',4.5,?)",
                 (STRATEGY_EFFECTIVE_AT,))
    conn.commit()
    assert sync_second_half_decisions(conn, STRATEGY_EFFECTIVE_AT, prefer_wagerhub=True) == 3

    wagerhub_at = "2026-11-29T05:02:00.000Z"
    conn.execute("UPDATE second_half_snapshots SET captured_at=?,second_spread_away=5.5,"
                 "second_spread_home=-5.5,second_source='WagerHub',second_spread_source='WagerHub' WHERE game_id=11", (wagerhub_at,))
    conn.commit()
    assert sync_second_half_decisions(conn, wagerhub_at, prefer_wagerhub=True) == 1
    saved = conn.execute(
        "SELECT line,second_source,decided_at FROM second_half_decisions WHERE game_id=11 AND market='spread'"
    ).fetchone()
    assert tuple(saved) == (5.5, "WagerHub", wagerhub_at)


def test_materialized_decision_never_changes_with_later_snapshot_edits(tmp_path):
    conn = _new_strategy_database(tmp_path)
    sync_second_half_decisions(conn, STRATEGY_EFFECTIVE_AT)
    before = dict(conn.execute("SELECT * FROM second_half_decisions WHERE game_id=11 AND market='spread'").fetchone())
    conn.execute("UPDATE second_half_snapshots SET away_score_1h=40,home_score_1h=3,first_spread_away=-20,"
                 "first_spread_home=20,second_spread_away=9.5,second_spread_home=-9.5,second_source='Changed' "
                 "WHERE game_id=11")
    conn.commit()
    assert sync_second_half_decisions(conn, "2026-11-29T05:10:00.000Z") == 0
    after = dict(conn.execute("SELECT * FROM second_half_decisions WHERE game_id=11 AND market='spread'").fetchone())
    assert after == before
    play = second_half_plays(conn).query("game_id == 11 and market == 'spread'").iloc[0]
    assert (play.pick, play.line, play.score_1h, play.second_source) == ("NYJ", 4.5, "10-14", "WagerHub")
