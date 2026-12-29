import pytest

from actions_tracker import db, live
from actions_tracker.analysis.half_projection import LEAN_MIN, half_projection_table, project


def test_forecast_starts_from_the_pregame_line_and_adjusts_for_first_half_plays():
    # ECU @ SC, 2026-12-29: closing SC -14.5 / 48.5, no 1H line, 1H plays ECU 39 and SC 42 (NCAAF average 33)
    f = project("ncaaf", -14.5, 48.5, None, None, 39, 42)
    assert (f["base_away"], f["base_home"]) == (9.08, 15.17)          # 50% of the total, 42% of the spread
    away = 9.08 * (1 - 0.15 * (39 / 33 - 1)) * (1 + 0.30 * (42 / 33 - 1))
    home = 15.17 * (1 - 0.15 * (42 / 33 - 1)) * (1 + 0.30 * (39 / 33 - 1))
    assert f["away_2h"] == round(away, 2) == 9.56 and f["home_2h"] == round(home, 2) == 15.34
    assert f["total_2h"] == round(away + home, 2) == 24.9 and f["spread_home_2h"] == round(away - home, 2) == -5.79


def test_pregame_first_half_lines_replace_the_average_split_and_missing_plays_keep_the_base():
    f = project("nfl", -6.5, 44.5, -3.5, 22.0, None, 30)
    assert (f["base_away"], f["base_home"]) == (9.75, 12.75)          # 2H total 22.5, home 2H spread -3
    assert (f["away_2h"], f["home_2h"], f["total_2h"], f["spread_home_2h"]) == (9.75, 12.75, 22.5, -3.0)


def test_play_counts_are_capped_and_bad_inputs_give_no_forecast():
    capped = project("nfl", 0, 40, None, None, 200, 30.5)
    assert capped["away_2h"] == round(10 * (1 - 0.15 * 0.4), 2) and capped["home_2h"] == round(10 * 1.12, 2)
    assert project("nba", -3, 220, None, None, 40, 40) is None
    assert project("nfl", None, 44, None, None, 30, 30) is None and project("nfl", -3, 0, None, None, 30, 30) is None


def _db(tmp_path, status="complete", away_final=31, home_final=35):
    c = db.connect(tmp_path / "a.db")
    db.upsert_games(c, [dict(id=1, league="ncaaf", start_time="2026-12-29T19:00:00.000Z", away_abbr="ECU",
                             home_abbr="SC", status=status, away_score=away_final, home_score=home_final)], "t")
    c.execute("CREATE TABLE IF NOT EXISTS line_snapshots(game_id INTEGER, market TEXT, side TEXT, line REAL, odds REAL, "
              "tickets_pct REAL, money_pct REAL, captured_at TEXT, source TEXT)")
    c.executemany("INSERT INTO line_snapshots(game_id, market, side, line, captured_at, source) VALUES (1,?,?,?,?, 'ESPN')",
                  [("spread", "home", -11.5, "2026-12-28T05:00:00.000Z"), ("spread", "home", -14.5, "2026-12-29T18:45:00.000Z"),
                   ("total", "over", 48.5, "2026-12-29T18:45:00.000Z"),
                   ("spread", "home", -3.5, "2026-12-29T20:30:00.000Z")])     # live line after kickoff: ignored
    live._ensure_half_schemas(c)
    c.execute("INSERT INTO second_half_snapshots(game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, "
              "second_spread_away, second_spread_home, second_total, away_plays_1h, home_plays_1h) "
              "VALUES (1, 'ncaaf', '401874424', '2026-12-29T20:55:00.000Z', 24, 21, 8.5, -8.5, 27.5, 39, 42)")
    c.commit()
    return c


def test_table_uses_the_closing_line_records_leans_and_grades_them_after_the_final(tmp_path):
    row = half_projection_table(_db(tmp_path)).iloc[0]
    assert (row["match"], row["et_date"], row["pre_spread_home"], row["pre_total"]) == ("ECU@SC", "2026-12-29", -14.5, 48.5)
    assert (row["away_2h"], row["home_2h"], row["total_2h"]) == (9.56, 15.34, 24.9)
    assert row["edge_total"] == pytest.approx(24.9 - 27.5) and row["lean_total"] == "under"
    assert row["edge_spread"] == pytest.approx(-8.5 - -5.79) and row["lean_spread"] == "away"   # ECU +8.5
    # 2H: ECU 7, SC 14 -> total 21 (under 27.5 wins), SC by 7 (ECU +8.5 wins)
    assert (row["actual_total_2h"], row["actual_margin_2h"], row["result_total"], row["result_spread"]) == (21, 7, "win", "win")


def test_table_leaves_unfinished_games_ungraded_and_small_edges_without_a_lean(tmp_path):
    c = _db(tmp_path, status=None, away_final=None, home_final=None)
    c.execute("UPDATE second_half_snapshots SET second_total = 25.5, second_spread_home = -5.5")
    row = half_projection_table(c).iloc[0]
    assert abs(row["edge_total"]) < LEAN_MIN and row["lean_total"] is None and row["lean_spread"] is None
    assert row["result_total"] is None and row["actual_total_2h"] is None


def test_table_is_empty_without_snapshots(tmp_path):
    c = db.connect(tmp_path / "a.db")
    assert half_projection_table(c).empty
