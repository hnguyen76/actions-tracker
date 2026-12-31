"""Signals for the side being bet: line move, key numbers, rest, QBs, experts, same situation, public money."""

import json

import pandas as pd
import pytest

from actions_tracker.analysis.signals import (SIGNAL_COLS, expert_pick_totals, expert_sides,
                                             include_live_decisions, signals)
from actions_tracker.game_context import key_player_injuries, parse_open, parse_summary, starter_injury


def _df(rows, cols):
    return pd.DataFrame(rows, columns=cols)


def _signal_args(row):
    value = json.loads(row.signal_args)
    assert isinstance(value, dict) and row.signal_kind
    return value


def test_expert_pick_units_count_tickets_and_do_not_look_ahead():
    picks = pd.DataFrame([
        dict(pick_id=1, game_id=7, market="spread", pick_side="away", expert_id=10,
             created_at="2026-12-05T16:00:00Z", start_time="2026-12-05T17:00:00Z"),
        # Same expert's separate ticket must contribute separately.
        dict(pick_id=2, game_id=7, market="spread", pick_side="away", expert_id=10,
             created_at="2026-12-05T16:01:00Z", start_time="2026-12-05T17:00:00Z"),
        dict(pick_id=3, game_id=7, market="spread", pick_side="home", expert_id=11,
             created_at="2026-12-05T16:02:00Z", start_time="2026-12-05T17:00:00Z"),
        dict(pick_id=4, game_id=7, market="spread", pick_side="home", expert_id=12,
             created_at="2026-12-05T17:01:00Z", start_time="2026-12-05T17:00:00Z"),
        dict(pick_id=5, game_id=7, market="total", pick_side="over", expert_id=10,
             created_at="2026-12-05T16:01:00Z", start_time="2026-12-05T17:00:00Z"),
        dict(pick_id=6, game_id=7, market="spread", pick_side="away", expert_id=13,
             created_at=None, start_time="2026-12-05T17:00:00Z"),
        dict(pick_id=7, game_id=7, market="spread", pick_side="away", expert_id=14,
             created_at="2026-12-05T16:45:00Z", start_time="2026-12-05T17:00:00Z"),
    ])
    picks = pd.concat([picks, picks.iloc[[0]]], ignore_index=True)
    units = pd.DataFrame([dict(pick_id=1, pick_units=1.5), dict(pick_id=2, pick_units=None),
                          dict(pick_id=3, pick_units=2), dict(pick_id=4, pick_units=9),
                          dict(pick_id=5, pick_units=3), dict(pick_id=6, pick_units=9),
                          dict(pick_id=7, pick_units=9)])
    totals = expert_pick_totals(picks, units, "2026-12-05T16:30:00Z")
    decisions = pd.DataFrame([dict(game_id=7, market="spread", bet_side="home"),
                              dict(game_id=7, market="total", bet_side="under")])
    games = pd.DataFrame([dict(id=7, league="ncaaf", away_abbr="WF", home_abbr="MIA")])
    got = signals(decisions, **{**_NO, "games": games}, forecast=pd.DataFrame(), pick_totals=totals)
    rows = got[got.signal_kind == "expert_pick_units"]
    spread = json.loads(rows[rows.market == "spread"].iloc[0].signal_args)
    assert spread == {"a_label": "WF", "b_label": "MIA", "a_count": 2, "b_count": 1,
                      "a_units": 1.5, "b_units": 2.0, "a_missing": 1, "b_missing": 0}
    total = json.loads(rows[rows.market == "total"].iloc[0].signal_args)
    assert (total["a_label"], total["a_count"], total["a_units"]) == ("Over", 1, 3.0)
    assert (total["b_label"], total["b_count"], total["b_units"]) == ("Under", 0, 0.0)


def test_expert_pick_units_unknown_is_not_zero():
    picks = pd.DataFrame([dict(pick_id=1, game_id=1, market="ml", pick_side="home",
                               created_at="2026-12-05T16:00:00Z", start_time="2026-12-05T17:00:00Z")])
    units = pd.DataFrame([dict(pick_id=1, pick_units=None)])
    got = expert_pick_totals(picks, units, "2026-12-05T16:30:00Z")
    assert got[(1, "ml", "home")] == {"count": 1, "units": None, "missing": 1}


FC_COLS = ["game_id", "match", "pick", "line", "p_win", "basis_n"]
_NO = dict(games=_df([], ["id", "league"]), current=_df([], ["game_id", "market", "side", "line"]),
           opening=_df([], ["game_id", "market", "side", "line"]),
           context=_df([], ["game_id", "home_rest_days", "away_rest_days", "home_qb", "away_qb"]),
           public=_df([], ["game_id", "market", "side", "tickets_pct", "money_pct"]),
           expert_sides=_df([], ["game_id", "market", "side", "units_30"]))


def test_cover_forecast_is_the_first_signal_for_the_side_bet():
    decisions = _df([dict(game_id=7, market="spread", bet_side="home")], ["game_id", "market", "bet_side"])
    games = _df([dict(id=7, league="nfl")], ["id", "league"])
    current = _df([dict(game_id=7, market="spread", side="home", line=-3.5)], ["game_id", "market", "side", "line"])
    forecast = _df([dict(game_id=7, match="PIT@CIN", pick="CIN", line=-3.5, p_win=0.390244, basis_n=21)], FC_COLS)
    s = signals(decisions, **{**_NO, "games": games, "current": current}, forecast=forecast)
    first = s.sort_values("order").iloc[0]
    assert (first.tone, first.text) == ("⚪", "Dự báo cover CIN -3,5: 39% (21 kèo tương tự) — chưa kiểm chứng")
    assert len(s) == 2  # the key-number signal is still there, after the forecast


def test_cover_forecast_left_out_when_it_is_for_the_other_side():
    decisions = _df([dict(game_id=7, market="spread", bet_side="away")], ["game_id", "market", "bet_side"])
    forecast = _df([dict(game_id=7, match="PIT@CIN", pick="CIN", line=-3.5, p_win=0.39, basis_n=21)], FC_COLS)
    s = signals(decisions, **_NO, forecast=forecast)
    assert s.empty


def test_signals_for_the_side_bet():
    decisions = _df([dict(game_id=1, market="spread", bet_side="home"), dict(game_id=2, market="total", bet_side="under")],
                    ["game_id", "market", "bet_side"])
    games = _df([dict(id=1, league="nfl"), dict(id=2, league="ncaaf")], ["id", "league"])
    current = _df([dict(game_id=1, market="spread", side="home", line=3.5), dict(game_id=2, market="total", side="under", line=48.5)],
                  ["game_id", "market", "side", "line"])
    opening = _df([dict(game_id=1, market="spread", side="home", line=4.5), dict(game_id=2, market="total", side="under", line=50.0)],
                  ["game_id", "market", "side", "line"])
    context = _df([dict(game_id=1, home_rest_days=14.0, away_rest_days=7.0, home_qb=None, away_qb="J. Doe (Out)")],
                  ["game_id", "home_rest_days", "away_rest_days", "home_qb", "away_qb"])
    public = _df([dict(game_id=2, market="total", side="under", tickets_pct=30, money_pct=55)],
                 ["game_id", "market", "side", "tickets_pct", "money_pct"])
    experts = _df([dict(game_id=1, market="spread", side="home", units_30=5), dict(game_id=1, market="spread", side="home", units_30=-4),
                   dict(game_id=1, market="spread", side="away", units_30=1)], ["game_id", "market", "side", "units_30"])
    forecast = _df([dict(game_id=1, match="AAA@BBB", pick="BBB", line=3.5, p_win=0.57, basis_n=36)], FC_COLS)
    s = signals(decisions, games, current, opening, context, public, experts, forecast)
    assert list(s.columns) == SIGNAL_COLS
    assert set(s.signal_kind) >= {"cover_forecast", "line_move_toward", "key_number_receive_clear",
                                  "rest_own_bye", "key_player", "expert_same_side_form", "public_money"}
    assert all(isinstance(_signal_args(row), dict) for row in s.itertuples())
    one = list(zip(s[s.game_id == 1].tone, s[s.game_id == 1].text))
    assert ("🟢", "Line chạy về phía bạn: mở +4,5 → nay +3,5") in one
    assert ("🟢", "Nhận +3,5: qua được số then chốt 3") in one
    assert ("🟢", "Đội bạn sau tuần nghỉ (14 ngày, đối thủ 7)") in one
    assert ("🟢", "CẦU THỦ CHỦ CHỐT · QB chính đối thủ: J. Doe (Out)") in one
    assert s[(s.game_id == 1) & s.text.str.contains("J. Doe")].iloc[0].highlight
    assert any("2 người · 1 đang lời, 1 đang lỗ" in t for _, t in one)
    assert any("57%" in t for _, t in one)
    two = list(zip(s[s.game_id == 2].tone, s[s.game_id == 2].text))
    assert ("🟢", "Line chạy về phía bạn: mở 50 → nay 48,5") in two
    assert ("🟢", "Tiền lớn nghiêng về bạn: vé 30% · tiền 55%") in two


def test_playoff_picture_is_a_highlighted_supporting_signal_not_a_rule():
    decisions = _df([dict(game_id=7, market="spread", bet_side="home")],
                    ["game_id", "market", "bet_side"])
    playoff = pd.DataFrame([
        dict(game_id=7, side="away", abbr="CIN", record="7-3", seed=4, rank=None,
             playoff_prob=.82, picture="field"),
        dict(game_id=7, side="home", abbr="WSH", record="4-5-1", seed=11, rank=None,
             playoff_prob=.18, picture="outside"),
    ])
    got = signals(decisions, **_NO, forecast=pd.DataFrame(), playoff=playoff)
    [row] = got.to_dict("records")
    assert row["tone"] == "🔴" and row["highlight"] is True
    assert row["signal_kind"] == "playoff_hot"
    assert json.loads(row["signal_args"])["mine_abbr"] == "WSH"
    assert row["text"] == ("PLAYOFF NÓNG · Đội bạn WSH 4-5-1 · seed #11 · 18% | "
                           "Đối thủ CIN 7-3 · seed #4 · 82%")


def test_weekday_signal_shows_this_weeks_graded_similar_pick_bucket_only():
    decisions = _df([dict(game_id=9, market="spread", bet_side="home")],
                    ["game_id", "market", "bet_side"])
    plays = pd.DataFrame([
        dict(game_id=9, market="spread", start_time="2026-11-20T01:00:00Z", et_date="2026-11-19",
             day_group="T2-6", votes=8, total_votes=9, result=None),
        dict(game_id=1, market="spread", start_time="2026-11-17T01:00:00Z", et_date="2026-11-16",
             day_group="T2-6", votes=3, total_votes=4, result="win"),
        dict(game_id=2, market="total", start_time="2026-11-18T01:00:00Z", et_date="2026-11-17",
             day_group="T2-6", votes=5, total_votes=6, result="win"),
        dict(game_id=3, market="ml", start_time="2026-11-19T01:00:00Z", et_date="2026-11-18",
             day_group="T2-6", votes=4, total_votes=5, result="loss"),
        # Different pick-share bucket, prior week, and weekend are all excluded.
        dict(game_id=4, market="spread", start_time="2026-11-18T02:00:00Z", et_date="2026-11-17",
             day_group="T2-6", votes=2, total_votes=3, result="loss"),
        dict(game_id=5, market="spread", start_time="2026-11-13T01:00:00Z", et_date="2026-11-12",
             day_group="T2-6", votes=4, total_votes=5, result="loss"),
        dict(game_id=6, market="spread", start_time="2026-11-16T01:00:00Z", et_date="2026-11-15",
             day_group="T7-CN", votes=8, total_votes=9, result="loss"),
    ])
    got = signals(decisions, **_NO, forecast=pd.DataFrame(), method_plays=plays)
    [row] = got.to_dict("records")
    assert row["signal_kind"] == "weekly_ratio_record"
    assert json.loads(row["signal_args"])["pushes"] == 0
    assert (row["tone"], row["text"]) == (
        "🟢", "Tuần này Mon–Fri · pick tương đương 75–90%: 3 trận · 2 thắng · 1 thua")


def test_weekend_signal_uses_prior_graded_weekend_method_plays_only():
    decisions = _df([dict(game_id=9, market="spread", bet_side="home")],
                    ["game_id", "market", "bet_side"])
    weekend = pd.DataFrame([
        dict(game_id=9, market="spread", start_time="2026-11-22T18:00:00Z",
             et_date="2026-11-22", day_group="T7-CN", votes=8, total_votes=9, result=None),
        dict(game_id=1, market="spread", start_time="2026-11-21T18:00:00Z",
             et_date="2026-11-21", day_group="T7-CN", votes=5, total_votes=6, result="win"),
        dict(game_id=2, market="spread", start_time="2026-11-21T20:00:00Z",
             et_date="2026-11-21", day_group="T7-CN", votes=4, total_votes=5, result="loss"),
        # Same bucket but a weekday is excluded.
        dict(game_id=3, market="spread", start_time="2026-11-20T20:00:00Z",
             et_date="2026-11-20", day_group="T2-6", votes=7, total_votes=8, result="loss"),
    ])
    got = signals(decisions, **_NO, forecast=pd.DataFrame(), method_plays=weekend)
    [row] = got.to_dict("records")
    assert row["signal_kind"] == "weekly_ratio_record"
    assert (row["tone"], row["text"]) == (
        "⚪", "Cuối tuần này Sat–Sun · pick tương đương 75–90%: 2 trận · 1 thắng · 1 thua")


def test_weekday_signal_is_red_when_the_similar_pick_group_is_losing():
    decisions = _df([dict(game_id=9, market="ml", bet_side="home")],
                    ["game_id", "market", "bet_side"])
    plays = pd.DataFrame([
        dict(game_id=9, market="ml", start_time="2026-11-20T01:00:00Z", et_date="2026-11-19",
             day_group="T2-6", votes=2, total_votes=2, result=None),
        dict(game_id=1, market="spread", start_time="2026-11-17T01:00:00Z", et_date="2026-11-16",
             day_group="T2-6", votes=3, total_votes=3, result="loss"),
        dict(game_id=2, market="total", start_time="2026-11-18T01:00:00Z", et_date="2026-11-17",
             day_group="T2-6", votes=4, total_votes=4, result="loss"),
        dict(game_id=3, market="ml", start_time="2026-11-19T01:00:00Z", et_date="2026-11-18",
             day_group="T2-6", votes=11, total_votes=12, result="win"),
    ])
    got = signals(decisions, **_NO, forecast=pd.DataFrame(), method_plays=plays)
    [row] = got.to_dict("records")
    assert (row["tone"], row["text"]) == (
        "🔴", "Tuần này Mon–Fri · pick tương đương 90–100%: 3 trận · 1 thắng · 2 thua")


def test_history_signal_keeps_pick_count_separate_and_follows_on_weekdays():
    decisions = _df([dict(game_id=9, market="ml", bet_side="home")],
                    ["game_id", "market", "bet_side"])
    plays = pd.DataFrame([dict(game_id=9, market="ml", start_time="2026-11-20T01:00:00Z",
                               et_date="2026-11-19", day_group="T2-6", votes=2, total_votes=3,
                               result=None)])
    history = pd.DataFrame([
        dict(day_group="T2-6", market="spread", bucket="60-75", side_result="win", total_votes=3),
        dict(day_group="T2-6", market="total", bucket="60-75", side_result="loss", total_votes=4),
        dict(day_group="T2-6", market="ml", bucket="60-75", side_result="loss", total_votes=5),
        dict(day_group="T2-6", market="spread", bucket="75-90", side_result="win", total_votes=5),
        dict(day_group="T7-CN", market="spread", bucket="60-75", side_result="win", total_votes=5),
    ])
    got = signals(decisions, **_NO, forecast=pd.DataFrame(), method_plays=plays,
                  history_plays=history)
    [row] = got.to_dict("records")
    assert row["signal_kind"] == "season_ratio_record"
    assert json.loads(row["signal_args"])["period"] == "Mon–Fri · follow"
    assert (row["tone"], row["text"]) == (
        "🔴", "Lịch sử mùa NFL/NCAAF (Mon–Fri · follow, pick_count) · 60–75%: 3 trận · 1 thắng · 2 thua")


def test_history_signal_fades_spread_on_weekends():
    decisions = _df([dict(game_id=9, market="spread", bet_side="away")],
                    ["game_id", "market", "bet_side"])
    plays = pd.DataFrame([dict(game_id=9, market="spread", start_time="2026-11-22T18:00:00Z",
                               et_date="2026-11-22", day_group="T7-CN", votes=5, total_votes=6,
                               result=None)])
    history = pd.DataFrame([
        # side_result is the majority result; the weekend method flips it.
        dict(day_group="T7-CN", market="spread", bucket="75-90", side_result="loss", total_votes=6),
        dict(day_group="T7-CN", market="spread", bucket="75-90", side_result="loss", total_votes=9),
        dict(day_group="T7-CN", market="spread", bucket="75-90", side_result="win", total_votes=5),
        dict(day_group="T7-CN", market="spread", bucket="75-90", side_result="push", total_votes=8),
        dict(day_group="T7-CN", market="total", bucket="75-90", side_result="loss", total_votes=6),
        dict(day_group="T2-6", market="spread", bucket="75-90", side_result="loss", total_votes=6),
        # A weekend row below the method's five-pick minimum is excluded.
        dict(day_group="T7-CN", market="spread", bucket="75-90", side_result="loss", total_votes=4),
    ])
    got = signals(decisions, **_NO, forecast=pd.DataFrame(), method_plays=plays,
                  history_plays=history)
    [row] = got.to_dict("records")
    assert (row["tone"], row["text"]) == (
        "🟢", "Lịch sử mùa NFL/NCAAF (Sat–Sun · fade spread, pick_count) · 75–90%: "
             "4 trận · 2 thắng · 1 thua · 1 hòa")


def test_new_weekend_follow_signal_never_mixes_the_old_fade_record():
    decisions = _df([dict(game_id=9, market="spread", bet_side="home")],
                    ["game_id", "market", "bet_side"])
    plays = pd.DataFrame([
        dict(game_id=9, league="nfl", market="spread", start_time="2026-11-29T20:00:00Z",
             et_date="2026-11-29", day_group="T7-CN", method="follow", votes=5, total_votes=6, result=None),
        dict(game_id=1, league="ncaaf", market="spread", start_time="2026-11-28T20:00:00Z",
             et_date="2026-11-28", day_group="T7-CN", method="fade", votes=5, total_votes=6, result="loss"),
    ])
    history = pd.DataFrame([
        dict(day_group="T7-CN", market="spread", bucket="75-90", side_result="win", votes=5, total_votes=6),
        dict(day_group="T7-CN", market="spread", bucket="75-90", side_result="loss", votes=6, total_votes=7),
        dict(day_group="T7-CN", market="spread", bucket="75-90", side_result="loss", votes=4, total_votes=5),
    ])
    radar = pd.DataFrame([
        dict(league="nfl", market="spread", day_group="T7-CN", method="fade", current_n=5,
             current_wins=1, current_losses=4, current_pushes=0, current_roi=-.6, prior_roi=0,
             delta_roi=-.6, trend="down", as_of="2026-11-28"),
    ])
    got = signals(decisions, **_NO, forecast=pd.DataFrame(), method_plays=plays,
                  history_plays=history, trend_radar_history=radar)
    texts = got.text.tolist()
    assert not any(text.startswith("Tuần này") or text.startswith("TREND RADAR") for text in texts)
    assert any("Sat–Sun · follow ≥75%, ≥5 expert" in text and "1 thắng · 1 thua" in text for text in texts)


@pytest.mark.parametrize("date", ["2026-12-05", "2026-12-26"])
def test_current_weekend_signal_uses_same_market_and_five_majority_vote_floor(date):
    decisions = _df([dict(game_id=90, market="total", bet_side="over")],
                    ["game_id", "market", "bet_side"])
    plays = pd.DataFrame([dict(
        game_id=90, league="nba", market="total", start_time=f"{date}T20:00:00Z",
        et_date=date, day_group="T7-CN", method="fade", votes=5, total_votes=8, result=None,
    )])
    history = pd.DataFrame([
        dict(day_group="T7-CN", market="total", bucket="60-75", side_result="loss", votes=5, total_votes=8),
        dict(day_group="T7-CN", market="total", bucket="60-75", side_result="win", votes=6, total_votes=9),
        dict(day_group="T7-CN", market="total", bucket="60-75", side_result="loss", votes=4, total_votes=6),
        dict(day_group="T7-CN", market="spread", bucket="60-75", side_result="loss", votes=7, total_votes=10),
    ])

    got = signals(decisions, **_NO, forecast=pd.DataFrame(), method_plays=plays, history_plays=history)
    row = got[got["signal_kind"] == "season_ratio_record"].iloc[0]
    assert row["text"] == ("Lịch sử mùa NFL/NCAAF (Sat–Sun · fade, ≥5 expert, pick_count) · 60–75%: "
                           "2 trận · 1 thắng · 1 thua")


def test_weekday_signal_uses_three_majority_votes_after_dec_26():
    decisions = pd.DataFrame([dict(game_id=90, market="spread", bet_side="away")])
    plays = pd.DataFrame([dict(
        game_id=90, league="nfl", market="spread", start_time="2026-12-28T20:00:00Z",
        et_date="2026-12-28", day_group="T2-6", method="follow", votes=3, total_votes=5, result=None,
    )])
    history = pd.DataFrame([
        dict(day_group="T2-6", market="spread", bucket="60-75", side_result="loss", votes=2, total_votes=3),
        dict(day_group="T2-6", market="spread", bucket="60-75", side_result="win", votes=3, total_votes=5),
    ])
    got = signals(decisions, **_NO, forecast=pd.DataFrame(), method_plays=plays, history_plays=history)
    row = got[got["signal_kind"] == "season_ratio_record"].iloc[0]
    assert row["text"] == ("Lịch sử mùa NFL/NCAAF (Mon–Fri · follow, ≥3 expert, pick_count) · 60–75%: "
                           "1 trận · 1 thắng · 0 thua")


def test_parse_open_and_summary():
    odds = [{"pointSpread": {"home": {"open": {"line": "-1.5", "odds": "-110"}}, "away": {"open": {"line": "+1.5", "odds": "-110"}}},
             "total": {"over": {"open": {"line": "o48.5", "odds": "-110"}}, "under": {"open": {"line": "u48.5"}}}}]
    got = {(x["market"], x["side"]): x["line"] for x in parse_open(odds)}
    assert got == {("spread", "home"): -1.5, ("spread", "away"): 1.5, ("total", "over"): 48.5, ("total", "under"): 48.5}
    summary = {"header": {"competitions": [{"competitors": [{"homeAway": "home", "team": {"id": "6"}},
                                                            {"homeAway": "away", "team": {"id": "25"}}]}]},
               "lastFiveGames": [{"team": {"id": "6"}, "events": [{"gameDate": "2026-11-01T18:00Z"}, {"gameDate": "2026-11-08T18:00Z"}]},
                                 {"team": {"id": "25"}, "events": [{"gameDate": "2026-10-26T18:00Z"}]}],
               "injuries": [{"team": {"id": "25"}, "injuries": [
                   {"athlete": {"displayName": "Brock Purdy", "position": {"abbreviation": "QB"}}, "status": "Questionable"},
                   {"athlete": {"displayName": "Backup", "position": {"abbreviation": "QB"}}, "status": "Injured Reserve"},
                   {"athlete": {"displayName": "Some WR", "position": {"abbreviation": "WR"}}, "status": "Out"}]}]}
    summary["leaders"] = [{"team": {"id": "25"}, "leaders": [{"name": "passingYards",
                                                         "leaders": [{"athlete": {"displayName": "Brock Purdy"}}]}]}]
    c = parse_summary(summary, "2026-11-15T21:25:00Z")
    assert (c["home_rest_days"], c["away_rest_days"]) == (7.1, 20.1)
    assert c["away_qb_injuries"] == [("Brock Purdy", "Questionable")] and c["away_passer"] == "Brock Purdy"
    assert starter_injury(c["away_qb_injuries"], "Brock Purdy") == "Brock Purdy (Questionable)"
    assert starter_injury([("Mac Jones", "Out")], "Brock Purdy") is None          # a backup is ignored


def test_rushing_and_receiving_leaders_are_objective_key_player_injuries():
    injuries = [("Star Runner", "RB", "Out"), ("WR One", "WR", "Questionable"), ("Backup", "RB", "Out")]
    leaders = [("Star Runner", "dẫn đầu rushing"), ("WR One", "dẫn đầu receiving")]
    assert key_player_injuries(injuries, leaders) == [
        "Star Runner (RB · dẫn đầu rushing, Out)", "WR One (WR · dẫn đầu receiving, Questionable)"]

    decisions = _df([dict(game_id=8, market="ml", bet_side="home")], ["game_id", "market", "bet_side"])
    games = _df([dict(id=8, league="nfl", home_abbr="BUF", away_abbr="NYJ")],
                ["id", "league", "home_abbr", "away_abbr"])
    context = _df([dict(game_id=8, home_rest_days=7, away_rest_days=7, home_qb=None, away_qb=None,
                        home_key_injuries='["Star Runner (RB · dẫn đầu rushing, Out)"]',
                        away_key_injuries='[]')],
                  ["game_id", "home_rest_days", "away_rest_days", "home_qb", "away_qb",
                   "home_key_injuries", "away_key_injuries"])
    got = signals(decisions, **{**_NO, "games": games, "context": context}, forecast=pd.DataFrame())
    [row] = got.to_dict("records")
    assert row["tone"] == "🔴" and row["highlight"] is True and "Star Runner" in row["text"]


def test_nba_scoring_leader_day_to_day_is_a_key_injury():
    summary = {
        "header": {"competitions": [{"competitors": [
            {"homeAway": "home", "team": {"id": "2"}},
            {"homeAway": "away", "team": {"id": "17"}},
        ]}]},
        "leaders": [{"team": {"id": "2"}, "leaders": [
            {"name": "points", "leaders": [{"athlete": {"displayName": "Jay Star"}}]},
            {"name": "assists", "leaders": [{"athlete": {"displayName": "Point Guard"}}]},
        ]}],
        "injuries": [{"team": {"id": "2"}, "injuries": [
            {"athlete": {"displayName": "Jay Star", "position": {"abbreviation": "F"}},
             "status": "Day-To-Day"},
            {"athlete": {"displayName": "Bench Player", "position": {"abbreviation": "G"}},
             "status": "Out"},
        ]}],
    }
    context = parse_summary(summary, "2026-11-18T00:30:00Z")
    assert key_player_injuries(context["home_injuries"], context["home_key_players"]) == [
        "Jay Star (F · dẫn đầu ghi điểm, Day-To-Day)"
    ]


def test_expert_sides_latest_pregame_pick_with_form():
    picks = pd.DataFrame([dict(pick_id=1, expert_id=7, expert_name="Ryan", game_id=1, market="spread", pick_side="home",
                               created_at="2026-11-14T10:00Z", start_time="2026-11-15T18:00Z"),
                          dict(pick_id=2, expert_id=7, expert_name="Ryan", game_id=1, market="spread", pick_side="away",
                               created_at="2026-11-15T10:00Z", start_time="2026-11-15T18:00Z")])
    forms = pd.DataFrame([dict(pick_id=2, units_30=-5.0, streak_type="cold", streak_value=4)])
    e = expert_sides(picks, forms)
    assert e.to_dict("records") == [dict(game_id=1, market="spread", side="away", expert_id=7,
                                           expert_name="Ryan", units_30=-5.0, streak_type="cold", streak_value=4)]


def test_expert_day_signals_use_weekday_losing_streak_and_weekend_hot_form():
    decisions = _df([dict(game_id=1, market="spread", bet_side="home"),
                     dict(game_id=2, market="spread", bet_side="away")], ["game_id", "market", "bet_side"])
    games = _df([dict(id=1, league="nfl"), dict(id=2, league="nfl")], ["id", "league"])
    experts = pd.DataFrame([
        dict(game_id=1, market="spread", side="home", expert_id=7, expert_name="Ryan",
             units_30=-4.0, streak_type="cold", streak_value=4),
        dict(game_id=2, market="spread", side="away", expert_id=8, expert_name="Mia",
             units_30=5.5, streak_type="hot", streak_value=2),
    ])
    method = pd.DataFrame([
        dict(game_id=1, market="spread", day_group="T2-6"),
        dict(game_id=2, market="spread", day_group="T7-CN"),
    ])
    history = pd.DataFrame([
        dict(league="nfl", market="spread", day_group="T2-6", dim="streak", bucket="cold_long", win_pct=.771, n=35),
        dict(league="nfl", market="spread", day_group="T7-CN", dim="units_30", bucket="hot", win_pct=.55, n=240),
    ])
    got = signals(decisions, **{**_NO, "games": games, "expert_sides": experts}, forecast=pd.DataFrame(),
                  method_plays=method, expert_form_history=history)
    texts = got[got.highlight].text.tolist()
    assert "EXPERT THEO NGÀY · Ryan đang thua 4 liên tiếp · lịch sử 77.1% (n=35)" in texts
    assert "EXPERT THEO NGÀY · Mia cuối tuần đang xanh +5.5u · lịch sử 55.0% (n=240)" in texts
    assert set(got[got.highlight].signal_kind) == {"expert_day_cold", "expert_day_hot"}


def test_profitable_consensus_bucket_is_highlighted_only_when_play_follows_crowd():
    decisions = _df([dict(game_id=1, market="spread", bet_side="home"),
                     dict(game_id=2, market="spread", bet_side="away")], ["game_id", "market", "bet_side"])
    method = pd.DataFrame([
        dict(game_id=1, league="nfl", market="spread", day_group="T2-6", method="follow",
             votes=6, total_votes=9),
        dict(game_id=2, league="nfl", market="spread", day_group="T7-CN", method="fade",
             votes=6, total_votes=9),
    ])
    consensus = pd.DataFrame([dict(league="nfl", market="spread", bucket="60-75", wins=48, losses=27,
                                        win_pct=.64, roi=.219, low_sample=False)])
    got = signals(decisions, **_NO, forecast=pd.DataFrame(), method_plays=method,
                  consensus_history=consensus)
    green = got[got.text.str.startswith("ĐÁM ĐÔNG ĐANG XANH")]
    assert green.game_id.tolist() == [1]
    assert "60–75% expert cùng phía · 48-27 · Win 64.0% · ROI +21.9%" in green.iloc[0].text
    assert green.iloc[0].highlight
    assert green.iloc[0].signal_kind == "green_consensus"


def test_trend_radar_signal_explains_support_and_warning_for_the_matching_pick_group():
    decisions = _df([dict(game_id=1, market="spread", bet_side="home"),
                     dict(game_id=2, market="total", bet_side="under")], ["game_id", "market", "bet_side"])
    method = pd.DataFrame([
        dict(game_id=1, league="nfl", market="spread", day_group="T2-6"),
        dict(game_id=2, league="ncaaf", market="total", day_group="T7-CN"),
    ])
    radar = pd.DataFrame([
        dict(league="nfl", market="spread", day_group="T2-6", current_n=7, current_wins=5,
             current_losses=2, current_pushes=0, current_roi=.30, prior_roi=-.10, delta_roi=.40, trend="up",
             as_of="2026-11-25"),
        dict(league="ncaaf", market="total", day_group="T7-CN", current_n=5, current_wins=1,
             current_losses=4, current_pushes=0, current_roi=-.62, prior_roi=.05, delta_roi=-.67, trend="down"),
    ])
    got = signals(decisions, **_NO, forecast=pd.DataFrame(), method_plays=method, trend_radar_history=radar)
    rows = got[got.text.str.startswith("TREND RADAR")].set_index("game_id")
    assert rows.loc[1].tone == "🟢" and "5-2 · ROI +30.0%" in rows.loc[1].text
    assert "đổi +40.0 điểm ROI · đến 2026-11-25 · đang tăng và có lời → hỗ trợ pick" in rows.loc[1].text
    assert rows.loc[2].tone == "🔴" and "đang giảm và đang lỗ → cảnh báo" in rows.loc[2].text
    assert rows.highlight.all()
    assert set(rows.signal_kind) == {"trend_radar"}
    assert json.loads(rows.loc[1].signal_args)["verdict"] == "up_profit"


def test_live_plays_remain_signal_inputs_after_kickoff():
    upcoming = pd.DataFrame([dict(game_id=1, market="spread", bet_side="home")])
    live = pd.DataFrame([
        dict(game_id=2, market="spread", bet_side="away", source="Cách của bạn"),
        dict(game_id=3, market="spread", bet_side="home", source="Quy tắc"),
    ])
    got = include_live_decisions(upcoming, live)
    assert got[["game_id", "market", "bet_side"]].to_dict("records") == [
        dict(game_id=1, market="spread", bet_side="home"),
        dict(game_id=2, market="spread", bet_side="away"),
    ]



def test_store_context_uses_nfl_depth_chart_starter(tmp_path):
    from actions_tracker import db
    from actions_tracker.game_context import store_context

    class R:
        def __init__(self, d):
            self._d, self.status_code = d, 200

        def json(self):
            return self._d
    summary = {"header": {"competitions": [{"competitors": [{"homeAway": "home", "team": {"id": "5"}},
                                                            {"homeAway": "away", "team": {"id": "34"}}]}]},
               "injuries": [{"team": {"id": "5"}, "injuries": [
                   {"athlete": {"displayName": "Dillon Gabriel", "position": {"abbreviation": "QB"}}, "status": "Out"}]},
                            {"team": {"id": "34"}, "injuries": [
                   {"athlete": {"displayName": "C.J. Stroud", "position": {"abbreviation": "QB"}}, "status": "Doubtful"}]}]}
    depth = {"5": "Deshaun Watson", "34": "C.J. Stroud"}

    def get(url, params=None, **k):
        if "depthcharts" in url:
            team = url.split("/teams/")[1].split("/")[0]
            return R({"depthchart": [{"positions": {"qb": {"athletes": [{"displayName": depth[team]}]}}}]})
        return R(summary)
    c = db.connect(tmp_path / "a.db")
    assert store_context(c, "nfl", {1: {"event_id": "9", "start_time": "2026-11-15T18:00:00Z"}}, "2026-11-15T12:00:00Z", get) == 1
    row = dict(c.execute("SELECT home_qb, away_qb FROM game_context WHERE game_id=1").fetchone())
    assert row == {"home_qb": None, "away_qb": "C.J. Stroud (Doubtful)"}    # CLE's injured QB is the backup


def test_draftkings_split_only_for_issued_pick_and_its_own_market(tmp_path):
    import shutil
    from pathlib import Path
    from actions_tracker.analysis.draftkings import draftkings_history, latest_market_splits

    seed = Path(__file__).resolve().parents[1] / "data" / "draftkings_recorded.csv"
    shutil.copyfile(seed, tmp_path / seed.name)
    before = draftkings_history(tmp_path, "2026-12-07T23:05:06Z")
    assert not any(r["game_id"] == 291021 for r in before)
    rows = draftkings_history(tmp_path, "2026-12-07T23:07:00Z")
    assert {r["et_date"] for r in rows} == {"2026-12-06", "2026-12-07"}
    splits = latest_market_splits(rows)
    decisions = pd.DataFrame([
        dict(game_id=291021, market="spread", action="mine", stake_u=1.0, bet_side="away"),
        dict(game_id=291021, market="ml", action="skip", stake_u=0.0, bet_side="away"),
        dict(game_id=291020, market="spread", action="paper", stake_u=0.0, bet_side="away"),
    ])
    out = signals(decisions, **_NO, forecast=pd.DataFrame(), draftkings=splits)
    # Money over tickets and a 70%+ crowd are flagged on every pick card; the raw split stays on the issued pick only.
    gap = out[out.signal_kind.str.startswith("money_gap")]
    assert list(zip(gap.game_id, gap.market)) == [(291021, "ml"), (291020, "spread")]
    [signal] = list(out[~out.signal_kind.str.contains("money_gap|crowd_heavy")].itertuples())
    assert (signal.game_id, signal.market, signal.signal_kind) == (291021, "spread", "draftkings_public")
    args = _signal_args(signal)
    assert args["sides"] == [
        {"label": "DAL", "line": 6.0, "tickets_pct": 48, "money_pct": 43},
        {"label": "SEA", "line": -6.0, "tickets_pct": 52, "money_pct": 57},
    ]
    assert args["source_updated_at"] == "2026-12-07T23:05:05.000Z"
    # A newer incomplete snapshot cannot silently combine sides from different observations.
    later = dict(rows[-1], source_updated_at="2026-12-07T23:07:00.000Z")
    assert (later["game_id"], later["market"]) not in latest_market_splits([*rows, later])


def test_revenge_motivation_backup_qb_and_prediction_markets_are_signals():
    decisions = _df([dict(game_id=5, market="spread", bet_side="home", action="mine", stake_u=1.0)],
                    ["game_id", "market", "bet_side", "action", "stake_u"])
    games = _df([dict(id=5, league="nfl", away_abbr="NO", home_abbr="CAR")], ["id", "league", "away_abbr", "home_abbr"])
    context = _df([dict(game_id=5, home_rest_days=7.0, away_rest_days=7.0, home_qb=None, away_qb="Tyler Shough (Out)",
                        away_qb_backup="Spencer Rattler thay Tyler Shough (Out)", home_qb_backup=None,
                        last_meeting=json.dumps({"date": "2026-11-15", "winner": "away", "score": "20-17"}))],
                  ["game_id", "home_rest_days", "away_rest_days", "home_qb", "away_qb", "away_qb_backup",
                   "home_qb_backup", "last_meeting"])
    playoff = pd.DataFrame([dict(game_id=5, side="away", abbr="NO", record="3-10", seed=None, rank=None,
                                 playoff_prob=.0, picture="out"),
                            dict(game_id=5, side="home", abbr="CAR", record="7-6", seed=7, rank=None,
                                 playoff_prob=.41, picture="field")])
    prediction = {"kalshi": {(5, "ml"): {"volume_usd": 787000, "sides": [{"label": "NO", "price_pct": 31.5},
                                                                          {"label": "CAR", "price_pct": 68.5}]}}}
    args = {**_NO, "games": games, "context": context}
    got = signals(decisions, **args, forecast=pd.DataFrame(), playoff=playoff, prediction=prediction)
    rows = {row.signal_kind: row for row in got.itertuples()}
    assert (rows["revenge_mine"].tone, rows["revenge_mine"].text) == ("⚪", "PHỤC THÙ · Đội bạn thua 17-20 ngày 15/11")
    assert (rows["motivation_mine"].tone, rows["motivation_mine"].text) == (
        "🟢", "ĐỘNG LỰC · Đội bạn còn đua playoff (41%), đối thủ hết cơ hội")
    assert (rows["backup_qb"].tone, rows["backup_qb"].text) == (
        "🟢", "QB DỰ BỊ · đối thủ: Spencer Rattler thay Tyler Shough (Out)")
    assert _signal_args(rows["backup_qb"]) == {"label": "đối thủ", "replacement": "Spencer Rattler",
                                                "starter": "Tyler Shough", "status": " (Out)"}
    assert "key_player" not in rows, "the backup line already names the injured starter"
    assert rows["prediction_market"].text == "Kalshi · NO 31.5% | CAR 68.5% · $787K giao dịch"
    assert all(rows[k].highlight for k in ("revenge_mine", "motivation_mine", "backup_qb"))
    # Betting the away side turns each one around; a college game has no motivation line.
    away = signals(decisions.assign(bet_side="away"), **args, forecast=pd.DataFrame(), playoff=playoff)
    kinds = dict(zip(away.signal_kind, away.tone))
    assert kinds["revenge_opponent"] == "⚪" and kinds["motivation_opponent"] == "🔴" and kinds["backup_qb"] == "🔴"
    college = signals(decisions, **{**args, "games": games.assign(league="ncaaf")}, forecast=pd.DataFrame(),
                      playoff=playoff)
    assert not college.signal_kind.str.startswith("motivation").any()


def test_backup_qb_and_last_meeting_from_espn():
    from actions_tracker.game_context import backup_qb
    assert backup_qb([("Tyler Shough", "Out")], "Tyler Shough", "Spencer Rattler", "Tyler Shough") == \
        "Spencer Rattler thay Tyler Shough (Out)"
    assert backup_qb([("Tyler Shough", "Questionable")], "Tyler Shough", "Spencer Rattler", "Tyler Shough") is None
    assert backup_qb([], "Joe Flacco", "Jake Browning", "Joe Burrow") == "Joe Flacco thay Joe Burrow"
    assert backup_qb([("Star Passer", "Doubtful")], None, None, "Star Passer") == "QB dự bị thay Star Passer (Doubtful)"
    summary = {"header": {"competitions": [{"competitors": [{"homeAway": "home", "team": {"id": "1"}},
                                                            {"homeAway": "away", "team": {"id": "2"}}]}]},
               "seasonseries": [{"events": [
                   {"date": "2026-11-28T00:30Z", "statusType": {"completed": True},
                    "competitors": [{"team": {"id": "1"}, "score": "87"}, {"team": {"id": "2"}, "score": "86"}]},
                   {"date": "2026-12-10T00:30Z", "statusType": {"completed": False},
                    "competitors": [{"team": {"id": "1"}, "score": "0"}, {"team": {"id": "2"}, "score": "0"}]}]}]}
    c = parse_summary(summary, "2026-12-10T00:30:00Z")
    assert c["last_meeting"] == {"date": "2026-11-27", "winner": "home", "score": "87-86"}


def test_store_context_keeps_qb2_backup_and_the_schedule_meeting(tmp_path):
    from actions_tracker import db
    from actions_tracker.game_context import store_context

    class R:
        def __init__(self, d):
            self._d, self.status_code = d, 200

        def json(self):
            return self._d
    summary = {"header": {"competitions": [{"competitors": [{"homeAway": "home", "team": {"id": "29"}},
                                                            {"homeAway": "away", "team": {"id": "18"}}]}]},
               "injuries": [{"team": {"id": "18"}, "injuries": [
                   {"athlete": {"displayName": "Tyler Shough", "position": {"abbreviation": "QB"}}, "status": "Out"}]}]}
    depth = {"29": ["Bryce Young", "Andy Dalton"], "18": ["Tyler Shough", "Spencer Rattler"]}
    schedule = {"events": [{"date": "2026-11-15T18:00Z", "competitions": [{"status": {"type": {"completed": True}},
                "competitors": [{"team": {"id": "18"}, "score": {"value": 17.0}},
                                {"team": {"id": "29"}, "score": {"value": 20.0}}]}]}]}
    calls = []

    def get(url, params=None, **k):
        calls.append(url)
        if "depthcharts" in url:
            team = url.split("/teams/")[1].split("/")[0]
            return R({"depthchart": [{"positions": {"wr": {"athletes": [{"displayName": "WR"}]}}},
                                     {"positions": {"qb": {"athletes": [{"displayName": n} for n in depth[team]]}}}]})
        if url.endswith("/schedule"):
            return R(schedule)
        return R(summary)
    c = db.connect(tmp_path / "a.db")
    games = {1: {"event_id": "9", "start_time": "2026-12-14T18:00:00Z"}}
    assert store_context(c, "nfl", games, "2026-12-14T12:00:00Z", get) == 1
    row = dict(c.execute("SELECT away_qb_backup, home_qb_backup, last_meeting FROM game_context WHERE game_id=1").fetchone())
    assert row["away_qb_backup"] == "Spencer Rattler thay Tyler Shough (Out)" and row["home_qb_backup"] is None
    assert json.loads(row["last_meeting"]) == {"date": "2026-11-15", "winner": "home", "score": "20-17"}
    assert sum(u.endswith("/teams/18/schedule") for u in calls) == 1


def test_game_signals_name_teams_without_a_bet_side():
    from actions_tracker.analysis.signals import game_signals
    game = {"league": "nfl", "away_abbr": "MIN", "home_abbr": "NE"}
    context = {"away_qb_backup": None, "home_qb_backup": "Tommy DeVito thay Drake Maye (Out)",
               "last_meeting": json.dumps({"date": "2026-10-05", "winner": "away", "score": "27-20"}),
               "away_rest_days": 10.0, "home_rest_days": 4.0}
    prices = {"spread": [{"side": "away", "line": -4.5, "open_line": 4.5}, {"side": "home", "line": 4.5, "open_line": -4.5}],
              "total": [{"side": "over", "line": 39.5, "open_line": 43.5}], "ml": []}
    playoff = [{"side": "away", "playoff_prob": 1.0}, {"side": "home", "playoff_prob": .53}]
    prediction = {"kalshi": {"volume_usd": 790000, "sides": [{"label": "MIN", "price_pct": 68.5},
                                                             {"label": "NE", "price_pct": 31.5}]}}
    got = game_signals(game, context, prices, playoff, prediction)
    assert [s["text"] for s in got] == [
        "Spread: MIN +4,5 → -4,5", "Total: 43,5 → 39,5", "Kalshi · MIN 68.5% | NE 31.5% · $790K giao dịch",
        "QB DỰ BỊ · NE: Tommy DeVito thay Drake Maye (Out)", "PHỤC THÙ · NE thua 20-27 ngày 05/10",
        "ĐỘNG LỰC · NE còn đua playoff (53%), MIN gần chắc suất", "Nghỉ: MIN 10 · NE 4 ngày"]
    assert all(s["tone"] == "⚪" for s in got)
    assert [s["signal_kind"] for s in got if s["highlight"]] == ["backup_qb", "game_revenge", "game_motivation_clinched"]
    assert json.loads(got[0]["signal_args"]) == {"market": "Spread", "now": "-4,5", "opened": "+4,5", "team": "MIN"}
    # A small move, an NBA game and missing context give nothing.
    calm = game_signals({**game, "league": "nba"}, {}, {"spread": [{"side": "away", "line": 2.0, "open_line": 2.0}]},
                        playoff, {})
    assert calm == []


def _quote(away, home, *, sample_type="book"):
    """A two-sided split reading: (label, tickets %, money %) per side."""
    return {"sample_type": sample_type, "sides": [dict(zip(("label", "tickets_pct", "money_pct"), s)) for s in (away, home)]}


def test_money_gap_averages_real_money_sources_and_needs_ten_points():
    from actions_tracker.analysis.signals import money_gap
    quotes = {"draftkings": _quote(("KC", 38, 61), ("CIN", 62, 39)),
              "yahoo": _quote(("KC", 40, 55), ("CIN", 60, 45)),
              # Fliff coins, pick'em polls and prediction prices are not real money splits.
              "fliff": _quote(("KC", 10, 90), ("CIN", 90, 10)),
              "covers": _quote(("KC", 5, 95), ("CIN", 95, 5), sample_type="community"),
              "kalshi": {"sides": [{"label": "KC", "price_pct": 55}, {"label": "CIN", "price_pct": 45}]},
              "circa": {"sample_type": "book", "sides": [{"label": "KC", "tickets_pct": 50, "money_pct": None},
                                                         {"label": "CIN", "tickets_pct": 50, "money_pct": None}]}}
    assert money_gap("spread", quotes) == {"side": "away", "label": "KC", "tickets": 39, "money": 58, "gap": 19,
                                           "sources": 2}
    under = {"draftkings": _quote(("Over", 70, 52), ("Under", 30, 48))}
    assert money_gap("total", under) == {"side": "under", "label": "Under", "tickets": 30, "money": 48, "gap": 18,
                                         "sources": 1}
    assert money_gap("spread", {"draftkings": _quote(("KC", 45, 54), ("CIN", 55, 46))}) is None
    assert money_gap("spread", {}) is None
    # The gap is the difference of the two shares as shown: 40.5 -> 41 and 58 read +17 (the average gap is 17.5).
    halves = {"draftkings": _quote(("KC", 40, 58), ("CIN", 60, 42)), "yahoo": _quote(("KC", 41, 58), ("CIN", 59, 42))}
    found = money_gap("spread", halves)
    assert (found["tickets"], found["money"], found["gap"]) == (41, 58, 17)
    # The second side is what the chart leaves of 100: FLA money 38.5 reads 39, so NEB reads 61 (not 62).
    second = {"draftkings": _quote(("FLA", 58, 38), ("NEB", 42, 62)), "yahoo": _quote(("FLA", 58, 39), ("NEB", 42, 61))}
    found = money_gap("spread", second)
    assert (found["label"], found["tickets"], found["money"], found["gap"]) == ("NEB", 42, 61, 19)


def test_game_signals_flag_money_over_tickets_for_each_market():
    from actions_tracker.analysis.signals import game_signals
    game = {"league": "nba", "away_abbr": "KC", "home_abbr": "CIN"}
    splits = {"spread": {"draftkings": _quote(("KC", 38, 61), ("CIN", 62, 39))},
              "total": {"draftkings": _quote(("Over", 52, 50), ("Under", 48, 50))}}
    got = game_signals(game, {}, {}, [], {}, splits)
    assert [s["text"] for s in got] == ["💰 TIỀN > VÉ · Spread KC: vé 38% · tiền 61% (+23) · 1 nguồn"]
    assert got[0]["highlight"] and got[0]["signal_kind"] == "game_money_gap"
    assert json.loads(got[0]["signal_args"]) == {"gap": "+23", "market": "Spread", "money": "61%", "sources": 1,
                                                 "team": "KC", "tickets": "38%"}


def test_decision_card_says_whose_side_the_big_money_is_on():
    decisions = _df([dict(game_id=1, market="spread", bet_side="home"), dict(game_id=2, market="ml", bet_side="away")],
                    ["game_id", "market", "bet_side"])
    games = _df([dict(id=1, league="nfl"), dict(id=2, league="nba")], ["id", "league"])
    empty = _df([], ["game_id", "market", "side", "line"])
    dk = {(1, "spread"): _quote(("KC", 38, 61), ("CIN", 62, 39))}
    boards = {"circa": {(2, "ml"): _quote(("BOS", 30, 45), ("ATL", 70, 55))}}
    s = signals(decisions, games, empty, empty, _df([], ["game_id"]), _df([], ["game_id", "market", "side"]),
                _df([], ["game_id", "market", "side", "units_30"]), _df([], FC_COLS), draftkings=dk, public_boards=boards)
    gap = s[s.signal_kind.str.startswith("money_gap")]
    assert list(zip(gap.game_id, gap.tone, gap.text)) == [
        (1, "🔴", "💰 TIỀN > VÉ · Bên kia KC: vé 38% · tiền 61% (+23) · 1 nguồn"),
        (2, "🟢", "💰 TIỀN > VÉ · Bên bạn BOS: vé 30% · tiền 45% (+15) · 1 nguồn")]
    assert list(gap.signal_kind) == ["money_gap_opponent", "money_gap_mine"] and gap.highlight.all()


def test_crowd_heavy_needs_seventy_percent_of_tickets_and_money_on_spread_or_total():
    from actions_tracker.analysis.signals import crowd_heavy, game_signals
    quotes = {"draftkings": _quote(("DEN", 82, 74), ("NYJ", 18, 26)), "yahoo": _quote(("DEN", 78, 76), ("NYJ", 22, 24)),
              "covers": _quote(("DEN", 99, 99), ("NYJ", 1, 1), sample_type="community")}
    assert crowd_heavy("spread", quotes) == {"side": "away", "label": "DEN", "tickets": 80, "money": 75, "sources": 2}
    assert crowd_heavy("total", {"fox": _quote(("Over", 71, 69), ("Under", 29, 31))}) is None  # money under 70
    assert crowd_heavy("ml", quotes) is None  # moneyline favourites are always heavy
    got = game_signals({"league": "nfl", "away_abbr": "DEN", "home_abbr": "NYJ"}, {}, {}, [], {}, {"spread": quotes})
    assert [(s["text"], s["signal_kind"], s["highlight"]) for s in got] == [
        ("🔥 ĐÔNG ÁP ĐẢO · Spread DEN: vé 80% · tiền 75% · 2 nguồn", "game_crowd_heavy", True)]
    decisions = _df([dict(game_id=1, market="spread", bet_side="home")], ["game_id", "market", "bet_side"])
    empty = _df([], ["game_id", "market", "side", "line"])
    s = signals(decisions, _df([dict(id=1, league="nfl")], ["id", "league"]), empty, empty, _df([], ["game_id"]),
                _df([], ["game_id", "market", "side"]), _df([], ["game_id", "market", "side", "units_30"]),
                _df([], FC_COLS), draftkings={(1, "spread"): quotes["draftkings"]})
    heavy = s[s.signal_kind.str.startswith("crowd_heavy")]
    assert list(zip(heavy.signal_kind, heavy.tone, heavy.text)) == [
        ("crowd_heavy_opponent", "⚪", "🔥 ĐÔNG ÁP ĐẢO · Bên kia DEN: vé 82% · tiền 74% · 1 nguồn")]


def test_pinnacle_line_shows_when_it_differs_from_draftkings_by_half_a_point():
    from actions_tracker.analysis.signals import game_signals
    game = {"league": "nfl", "away_abbr": "PIT", "home_abbr": "JAX"}
    prices = {"spread": [{"side": "away", "line": 6.0}, {"side": "home", "line": -6.0}],
              "total": [{"side": "over", "line": 37.5}]}
    sharp = {"spread": {"away": {"line": 5.5, "odds": -108}}, "total": {"over": {"line": 38.0, "odds": -110}}}
    got = game_signals(game, {}, prices, [], {}, None, sharp)
    assert [(s["text"], s["signal_kind"], s["highlight"]) for s in got] == [
        ("📌 PINNACLE · Spread PIT +5,5 · DK +6 · DK tốt hơn: PIT +6", "game_sharp_line", True),
        ("📌 PINNACLE · Total 38 · DK 37,5 · DK tốt hơn: Over 37,5", "game_sharp_line", True)]
    sharp["spread"]["away"]["line"] = 6.5   # DraftKings gives the home side the extra half point
    sharp["total"]["over"]["line"] = 37.5   # same number: nothing to show
    got = game_signals(game, {}, prices, [], {}, None, sharp)
    assert [s["text"] for s in got] == ["📌 PINNACLE · Spread PIT +6,5 · DK +6 · DK tốt hơn: JAX -6"]


def test_mckee_pregame_starts_only_for_hou_at_phi():
    from actions_tracker.analysis.signals import game_signals

    game = dict(game_id=291053, league="nfl", away_abbr="HOU", home_abbr="PHI")
    context = dict(home_qb_backup="Tanner McKee thay Joe Milton III", home_qb=None, away_qb=None,
                   home_rest_days=5, away_rest_days=5, game_id=291053)
    row, = game_signals(game, context, {}, [], {})
    assert row["highlight"] and row["signal_kind"] == "qb_start_record"
    stats = json.loads(row["signal_args"])
    assert (stats["career"], stats["season"], stats["record"], stats["ats"]) == ("1–4", 2026, "0–3", "0–3")
    assert (stats["passing"], stats["yards"], stats["td"], stats["interceptions"], stats["sacks"]) == (
        "72/114", 638, 2, 2, 10)
    assert game_signals(game, {}, {}, [], {}) == [row]
    for other, ctx in [({**game, "game_id": 291054}, context),
                       (game, {**context, "home_qb_backup": "Cole Payton thay Tanner McKee"})]:
        fallback, = game_signals(other, ctx, {}, [], {})
        assert fallback["signal_kind"] == "backup_qb"

    decisions = pd.DataFrame([dict(game_id=291053, market=m, bet_side=side)
                              for m, side in [("spread", "home"), ("total", "under"), ("ml", "away")]])
    games = pd.DataFrame([dict(game, id=291053)])
    got = signals(decisions, **{**_NO, "games": games, "context": pd.DataFrame([context])}, forecast=pd.DataFrame())
    records = got[got.signal_kind == "qb_start_record"]
    assert records.text.tolist() == [row["text"]] * 3
    assert records.highlight.all()
