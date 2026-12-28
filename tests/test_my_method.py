"""The user's dated method, including legacy rules and the weekday/weekend expert thresholds."""

import pandas as pd

from actions_tracker import db
from actions_tracker.analysis.my_method import (DECISION_PLAY_COLS, PLAY_COLS, SEASON_COLS, SUMMARY_COLS,
                                                decision_method_plays, lock_decision_method_plays,
                                                merge_locked_weekend_method, my_method_plays, my_method_summary,
                                                season_plays, season_sensitivity, season_summary)


def _cg(rows):
    base = dict(market="spread", status="complete", side_odds=-110, opp_odds=-110, home_abbr="HOM", away_abbr="AWY")
    return pd.DataFrame([base | r for r in rows])


CG = _cg([
    # Thu 20:15 ET, 5 of 6 on the home side -> follow -> home won ATS
    dict(game_id=1, league="nfl", start_time="2026-11-13T01:15:00.000Z", side="home", votes=5, total_votes=6,
         side_result="win"),
    # Sat 12:00 ET, crowd on the away side -> fade (bet home) -> crowd won, so our bet lost
    dict(game_id=2, league="ncaaf", start_time="2026-11-14T17:00:00.000Z", side="away", votes=6, total_votes=7,
         side_result="win"),
    # Sat, only 4 experts -> not part of the method
    dict(game_id=3, league="ncaaf", start_time="2026-11-14T17:00:00.000Z", side="away", votes=4, total_votes=4,
         side_result="loss"),
    # Sun, upcoming -> pending
    dict(game_id=4, league="nfl", start_time="2026-11-15T18:00:00.000Z", side="home", votes=5, total_votes=5,
         side_result=None, status=None),
    # NBA is not part of it
    dict(game_id=5, league="nba", start_time="2026-11-13T01:00:00.000Z", side="home", votes=6, total_votes=6,
         side_result="win"),
])
PICKS = pd.DataFrame([
    dict(game_id=2, market="spread", pick_side="away", line=6.5, close_line=7.0),
    dict(game_id=1, market="spread", pick_side="home", line=-3.0, close_line=None),
])


def test_plays_follow_on_weekdays_and_fade_on_weekends():
    p = my_method_plays(CG, PICKS).set_index("game_id")
    assert list(p.reset_index().columns) == PLAY_COLS and set(p.index) == {1, 2, 4}
    assert (p.loc[1, "method"], p.loc[1, "pick"], p.loc[1, "line"], p.loc[1, "result"]) == ("follow", "HOM", -3.0, "win")
    # fading the away crowd: bet home at minus the away closing line
    assert (p.loc[2, "method"], p.loc[2, "pick"], p.loc[2, "line"], p.loc[2, "result"]) == ("fade", "HOM", -7.0, "loss")
    assert (p.loc[4, "status"], p.loc[4, "day_group"]) == ("pending", "T7-CN")


def test_decision_method_expands_weekdays_to_two_votes_all_markets_and_nba():
    cg = _cg([
        dict(game_id=10, league="nfl", market="spread", start_time="2026-11-17T01:15:00Z", side="away",
             votes=2, total_votes=3, side_result="win"),
        dict(game_id=11, league="nba", market="total", start_time="2026-11-18T00:00:00Z", side="under",
             votes=2, total_votes=2, side_result="loss", home_abbr="BOS", away_abbr="NYK"),
        dict(game_id=12, league="nba", market="ml", start_time="2026-11-18T01:00:00Z", side="home",
             votes=1, total_votes=1, side_result="win"),
        dict(game_id=13, league="ncaaf", market="spread", start_time="2026-11-21T17:00:00Z", side="home",
             votes=5, total_votes=6, side_result="win"),
        dict(game_id=14, league="nba", market="spread", start_time="2026-11-21T17:00:00Z", side="home",
             votes=6, total_votes=7, side_result="win"),
    ])
    picks = pd.DataFrame([
        dict(game_id=10, market="spread", pick_side="away", line=3.5, close_line=3.0),
        dict(game_id=11, market="total", pick_side="under", line=222.5, close_line=221.5),
        dict(game_id=13, market="spread", pick_side="home", line=-4.5, close_line=-4.0),
    ])
    out = decision_method_plays(cg, picks).set_index("game_id")
    assert list(out.reset_index().columns) == DECISION_PLAY_COLS and set(out.index) == {10, 11, 13}
    assert (out.loc[10, "method"], out.loc[10, "pick"], out.loc[10, "line"]) == ("follow", "AWY", 3.0)
    assert (out.loc[11, "league"], out.loc[11, "market"], out.loc[11, "pick"], out.loc[11, "line"]) == \
        ("nba", "total", "Under", 221.5)
    assert (out.loc[13, "method"], out.loc[13, "pick"], out.loc[13, "result"]) == ("fade", "AWY", "loss")


def test_new_weekend_rule_follows_75_percent_with_five_majority_experts_only():
    cg = _cg([
        dict(game_id=20, league="nfl", start_time="2026-11-29T18:00:00Z", side="home",
             votes=6, total_votes=8, side_result=None, status=None),
        dict(game_id=21, league="nfl", start_time="2026-11-29T18:00:00Z", side="away",
             votes=4, total_votes=5, side_result=None, status=None),
        dict(game_id=22, league="nfl", start_time="2026-11-29T18:00:00Z", side="home",
             votes=5, total_votes=7, side_result=None, status=None),
    ])
    picks = pd.DataFrame([dict(game_id=20, market="spread", pick_side="home", line=-3.0, close_line=-3.5)])
    method = my_method_plays(cg, picks).set_index("game_id")
    decision = decision_method_plays(cg, picks).set_index("game_id")
    assert set(method.index) == {20} and set(decision.index) == {20}
    assert (method.loc[20, "method"], method.loc[20, "pick"], method.loc[20, "line"]) == \
        ("follow", "HOM", -3.5)
    assert method.loc[20, "stake_u"] == .5 and decision.loc[20, "stake_u"] == .5


def test_current_rule_uses_five_majority_experts_all_markets_and_fades_weekends():
    cg = _cg([
        dict(game_id=30, league="nfl", market="spread", start_time="2026-12-01T18:00:00Z", side="home",
             votes=5, total_votes=8, side_result="win"),
        dict(game_id=31, league="nba", market="total", start_time="2026-12-01T23:00:00Z", side="under",
             votes=4, total_votes=7, side_result="win", home_abbr="BOS", away_abbr="NYK"),
        dict(game_id=32, league="nba", market="total", start_time="2026-12-05T18:00:00Z", side="under",
             votes=5, total_votes=9, side_result="win", home_abbr="BOS", away_abbr="NYK"),
        dict(game_id=33, league="ncaaf", market="ml", start_time="2026-12-05T20:00:00Z", side="home",
             votes=5, total_votes=6, side_result="loss"),
    ])
    picks = pd.DataFrame([
        dict(game_id=30, market="spread", pick_side="home", line=-3.0, close_line=-3.5),
        dict(game_id=32, market="total", pick_side="under", line=220.5, close_line=219.5),
    ])

    out = decision_method_plays(cg, picks).set_index("game_id")
    assert set(out.index) == {30, 32, 33}
    assert (out.loc[30, "method"], out.loc[30, "pick"], out.loc[30, "line"], out.loc[30, "stake_u"]) == \
        ("follow", "HOM", -3.5, 1.0)
    assert (out.loc[32, "league"], out.loc[32, "market"], out.loc[32, "method"], out.loc[32, "pick"],
            out.loc[32, "line"], out.loc[32, "result"], out.loc[32, "stake_u"]) == \
        ("nba", "total", "fade", "Over", 219.5, "loss", 1.0)
    assert (out.loc[33, "method"], out.loc[33, "pick"], out.loc[33, "result"]) == ("fade", "AWY", "win")


def test_current_spread_ledger_uses_five_majority_votes_and_fades_weekend():
    cg = _cg([
        dict(game_id=40, league="nfl", start_time="2026-12-01T18:00:00Z", side="away",
             votes=5, total_votes=9, side_result="win"),
        dict(game_id=41, league="ncaaf", start_time="2026-12-05T18:00:00Z", side="home",
             votes=5, total_votes=7, side_result="loss"),
        dict(game_id=42, league="nfl", start_time="2026-12-05T18:00:00Z", side="away",
             votes=4, total_votes=4, side_result="win"),
    ])
    picks = pd.DataFrame([
        dict(game_id=40, market="spread", pick_side="away", line=2.5, close_line=3.0),
        dict(game_id=41, market="spread", pick_side="home", line=-4.0, close_line=-4.5),
    ])

    out = my_method_plays(cg, picks).set_index("game_id")
    assert set(out.index) == {40, 41}
    assert (out.loc[40, "method"], out.loc[40, "pick"], out.loc[40, "result"]) == ("follow", "AWY", "win")
    assert (out.loc[41, "method"], out.loc[41, "pick"], out.loc[41, "line"], out.loc[41, "result"],
            out.loc[41, "stake_u"]) == ("fade", "AWY", 4.5, "win", 1.0)


def test_decision_locks_just_before_kickoff_and_survives_late_consensus_drop(tmp_path):
    conn = db.connect(tmp_path / "locks.db")
    first = pd.DataFrame([{
        "game_id": 20, "league": "nfl", "market": "spread", "start_time": "2026-11-30T01:20:00Z",
        "et_date": "2026-11-29", "day_group": "T7-CN", "match": "LV@CLE", "crowd": "LV",
        "votes": 7, "total_votes": 9, "method": "follow", "bet_side": "away", "pick": "LV",
        "line": 6.5, "odds": -105, "stake_u": .5, "status": "pending", "result": None,
    }], columns=DECISION_PLAY_COLS)
    conn.execute("INSERT INTO line_snapshots(game_id,market,side,line,odds,captured_at,source) VALUES (20,'spread','away',6.5,-105,'2026-11-30T00:00:00Z','ESPN')")
    # 80 minutes before kickoff: shown, not locked yet.
    early = lock_decision_method_plays(conn, first, pd.DataFrame(), "2026-11-30T00:00:00Z")
    assert len(early) == 1 and conn.execute("SELECT COUNT(*) FROM decision_method_locks").fetchone()[0] == 0
    conn.execute("INSERT INTO line_snapshots(game_id,market,side,line,odds,captured_at,source) VALUES (20,'spread','away',6.5,-105,'2026-11-30T01:09:00Z','ESPN')")
    locked = lock_decision_method_plays(conn, first, pd.DataFrame(), "2026-11-30T01:11:00Z")
    assert conn.execute("SELECT COUNT(*) FROM decision_method_locks").fetchone()[0] == 1
    assert (locked.iloc[0]["pick"], locked.iloc[0]["line"], locked.iloc[0]["votes"],
            locked.iloc[0]["total_votes"]) == ("LV", 6.5, 7, 9)

    # Two late CLE picks drop LV below 75%, so the dynamic method has no row. The issued play remains.
    still_locked = lock_decision_method_plays(
        conn, pd.DataFrame(columns=DECISION_PLAY_COLS), pd.DataFrame(), "2026-11-30T01:15:00Z")
    assert len(still_locked) == 1 and still_locked.iloc[0]["line"] == 6.5
    assert still_locked.iloc[0]["stake_u"] == .5 and still_locked.iloc[0]["status"] == "pending"

    final = pd.DataFrame([{
        "game_id": 20, "status": "complete", "home_score": 17, "away_score": 14,
    }])
    graded = lock_decision_method_plays(
        conn, pd.DataFrame(columns=DECISION_PLAY_COLS), final, "2026-11-30T04:30:00Z")
    assert (graded.iloc[0]["status"], graded.iloc[0]["result"], graded.iloc[0]["line"]) == \
        ("graded", "win", 6.5)
    conn.close()


def test_method_change_retires_only_future_locks_that_no_longer_qualify(tmp_path):
    conn = db.connect(tmp_path / "retire.db")
    old = pd.DataFrame([{
        "game_id": 30, "league": "nfl", "market": "spread", "start_time": "2026-12-04T20:00:00Z",
        "et_date": "2026-12-04", "day_group": "T2-6", "match": "A@B", "crowd": "B",
        "votes": 2, "total_votes": 3, "method": "follow", "bet_side": "home", "pick": "B",
        "line": -3.0, "odds": -110, "stake_u": 1.0, "status": "pending", "result": None,
    }], columns=DECISION_PLAY_COLS)
    # A lock written days ahead under the former "lock the first time it qualifies" behaviour.
    conn.execute("INSERT INTO decision_method_locks(game_id,market,league,start_time,et_date,day_group,match,crowd,"
                 "votes,total_votes,method,bet_side,pick,line,odds,stake_u,locked_at) VALUES "
                 "(30,'spread','nfl','2026-12-04T20:00:00Z','2026-12-04','T2-6','A@B','B',2,3,'follow','home','B',"
                 "-3,-110,1,'2026-11-30T20:00:00Z')")
    assert conn.execute("SELECT COUNT(*) FROM decision_method_locks").fetchone()[0] == 1

    current = lock_decision_method_plays(
        conn, pd.DataFrame(columns=DECISION_PLAY_COLS), pd.DataFrame(), "2026-12-01T12:00:00Z")
    assert current.empty
    assert conn.execute("SELECT COUNT(*) FROM decision_method_locks").fetchone()[0] == 0
    conn.close()


def test_unpriced_spread_is_not_issued_or_locked(tmp_path):
    conn = db.connect(tmp_path / "unpriced.db")
    candidate = pd.DataFrame([{
        "game_id": 21, "league": "nfl", "market": "spread", "start_time": "2026-11-30T02:00:00Z",
        "et_date": "2026-11-29", "day_group": "T7-CN", "match": "A@B", "crowd": "A",
        "votes": 5, "total_votes": 5, "method": "follow", "bet_side": "away", "pick": "A",
        "line": None, "odds": -110, "stake_u": 1.0, "status": "pending", "result": None,
    }], columns=DECISION_PLAY_COLS)
    out = lock_decision_method_plays(conn, candidate, pd.DataFrame(), "2026-11-30T01:00:00Z")
    assert out.empty
    assert conn.execute("SELECT COUNT(*) FROM decision_method_locks").fetchone()[0] == 0
    conn.close()


def test_real_quote_required_and_source_priority(tmp_path):
    conn = db.connect(tmp_path / "quotes.db")
    candidate = pd.DataFrame([{
        "game_id": 99, "league": "nfl", "market": "spread", "start_time": "2026-12-05T20:00:00Z",
        "et_date": "2026-12-05", "day_group": "T7-CN", "match": "A@B", "crowd": "A",
        "votes": 5, "total_votes": 6, "method": "fade", "bet_side": "home", "pick": "B",
        "line": -2.75, "odds": None, "stake_u": 1.0, "status": "pending", "result": None,
    }], columns=DECISION_PLAY_COLS)
    # An expert-derived median or unlabelled old snapshot isn't a verified sportsbook line.
    conn.execute("INSERT INTO line_snapshots(game_id,market,side,line,odds,captured_at) VALUES (99,'spread','home',-2.75,-110,'2026-12-05T19:50:00Z')")
    assert lock_decision_method_plays(conn, candidate, pd.DataFrame(), "2026-12-05T19:51:00Z").empty
    assert lock_decision_method_plays(conn, candidate, pd.DataFrame(), "2026-12-05T20:01:00Z").empty
    conn.execute("INSERT INTO line_snapshots(game_id,market,side,line,odds,captured_at,source) VALUES (99,'spread','home',-3,-112,'2026-12-05T19:51:00Z','ESPN')")
    conn.execute("INSERT INTO line_snapshots(game_id,market,side,line,odds,captured_at,source) VALUES (99,'spread','home',-3.5,-105,'2026-12-05T19:50:30Z','WagerHub')")
    row = lock_decision_method_plays(conn, candidate, pd.DataFrame(), "2026-12-05T19:52:00Z").iloc[0]
    assert (row.line, row.odds, row.line_source) == (-3.5, -105, "WagerHub")
    assert row.line_captured_at == "2026-12-05T19:50:30Z"
    conn.close()


def test_known_derived_miami_lock_is_not_graded_or_overwritten(tmp_path):
    conn = db.connect(tmp_path / "legacy.db")
    conn.execute("""INSERT INTO decision_method_locks(game_id,market,league,start_time,et_date,day_group,match,crowd,
                 votes,total_votes,method,bet_side,pick,line,odds,stake_u,locked_at)
                 VALUES (309833,'spread','ncaaf','2026-12-05T17:00:00Z','2026-12-05','T7-CN','WF@MIA','WF',
                         5,7,'fade','home','MIA',-2.75,NULL,1,'2026-12-02T17:30:01Z')""")
    final = pd.DataFrame([{"game_id":309833,"status":"complete","home_score":24,"away_score":21}])
    row = lock_decision_method_plays(conn, pd.DataFrame(columns=DECISION_PLAY_COLS), final, "2026-12-05T17:30:00Z").iloc[0]
    assert (row.status, row.result, row.line_source) == ("unverified", None, "derived")
    assert conn.execute("SELECT line FROM decision_method_locks WHERE game_id=309833").fetchone()[0] == -2.75
    conn.close()


def test_miami_owner_correction_grades_minus_three_without_rewriting_original(tmp_path):
    conn = db.connect(tmp_path / "corrected.db")
    conn.execute("""INSERT INTO decision_method_locks(game_id,market,league,start_time,et_date,day_group,match,crowd,
                 votes,total_votes,method,bet_side,pick,line,odds,stake_u,locked_at)
                 VALUES (309833,'spread','ncaaf','2026-12-05T17:00:00Z','2026-12-05','T7-CN','WF@MIA','WF',
                         5,7,'fade','home','MIA',-2.75,NULL,1,'2026-12-02T17:30:01Z')""")
    for score, expected in [(24, "push"), (25, "win"), (23, "loss")]:
        final = pd.DataFrame([{"game_id": 309833, "status": "complete", "home_score": score, "away_score": 21}])
        row = lock_decision_method_plays(conn, pd.DataFrame(columns=DECISION_PLAY_COLS), final, "2026-12-05T21:00:00Z").iloc[0]
        assert (row.line, row.odds, row.line_source, row.status, row.result, row.corrected_result) == (-3, None, "owner_correction", "corrected", None, expected)
    original = conn.execute("SELECT line, odds, locked_at FROM decision_method_locks WHERE game_id=309833").fetchone()
    assert tuple(original) == (-2.75, None, "2026-12-02T17:30:01Z")
    conn.close()


def test_frozen_modern_weekend_decision_stays_in_method_record():
    locked = pd.DataFrame([{
        "game_id": 22, "league": "nfl", "market": "spread", "start_time": "2026-11-30T01:20:00Z",
        "et_date": "2026-11-29", "day_group": "T7-CN", "match": "LV@CLE", "crowd": "LV",
        "votes": 7, "total_votes": 9, "method": "follow", "bet_side": "away", "pick": "LV",
        "line": 6.0, "odds": -105, "stake_u": .5, "status": "pending", "result": None,
    }], columns=DECISION_PLAY_COLS)
    out = merge_locked_weekend_method(pd.DataFrame(columns=PLAY_COLS), locked)
    assert list(out.columns) == PLAY_COLS and len(out) == 1
    assert (out.iloc[0]["pick"], out.iloc[0]["line"], out.iloc[0]["votes"], out.iloc[0]["total_votes"]) == \
        ("LV", 6.0, 7, 9)


def test_summary_live_and_season_lookback():
    sides = pd.DataFrame([
        dict(league="ncaaf", market="spread", day_group="T2-6", picks=5, opp_picks=1, result="win"),
        dict(league="ncaaf", market="spread", day_group="T7-CN", picks=6, opp_picks=0, result="win"),   # fade -> loss
        dict(league="ncaaf", market="spread", day_group="T7-CN", picks=3, opp_picks=1, result="loss"),  # < 5 picks
        dict(league="ncaaf", market="total", day_group="T2-6", picks=6, opp_picks=0, result="win"),     # not spread
    ])
    s = my_method_summary(my_method_plays(CG, PICKS), sides)
    assert list(s.columns) == SUMMARY_COLS and len(s) == 9
    r = s.set_index(["league", "day_group"])
    assert (r.loc[("ncaaf", "T2-6"), "hist_wins"], r.loc[("ncaaf", "T7-CN"), "hist_losses"]) == (1, 1)
    assert (r.loc[("ALL", "ALL"), "wins"], r.loc[("ALL", "ALL"), "losses"], r.loc[("ALL", "ALL"), "pending"]) == (1, 1, 1)
    assert r.loc[("nfl", "T2-6"), "method"] == "follow" and r.loc[("nfl", "T7-CN"), "method"] == "fade"



def test_season_uses_history_then_live_games_not_in_it():
    sides = pd.DataFrame([
        # Thu (week 10): 6 of 7 on the away side -> follow -> away covered
        dict(league="nfl", week=10, game_id=1, et_date="2026-11-12", day_group="T2-6", away="WAS", home="NYG",
             away_score=24, home_score=20, market="spread", side="away", picks=6, opp_picks=1, line=1.5, odds=-110,
             opp_odds=-110, result="win"),
        # Sat: 5 of 5 on home -> fade (bet away at +3) -> home covered, so we lose
        dict(league="ncaaf", week=11, game_id=2, et_date="2026-11-14", day_group="T7-CN", away="WF", home="SMU",
             away_score=7, home_score=49, market="spread", side="home", picks=5, opp_picks=0, line=-3.0, odds=-110,
             opp_odds=-105, result="win"),
        dict(league="ncaaf", week=11, game_id=3, et_date="2026-11-14", day_group="T7-CN", away="A", home="B",
             away_score=1, home_score=2, market="spread", side="home", picks=3, opp_picks=1, line=-3.0, odds=-110,
             opp_odds=-110, result="win"),                                     # < 5 picks -> left out
    ])
    live = my_method_plays(CG, PICKS)        # games 1 (also in history -> skipped), 2, 4 (live only)
    s = season_plays(sides, live, {4: {"week": 11, "away_score": None, "home_score": None}})
    assert list(s.columns) == SEASON_COLS
    by = s.set_index("game_id")
    assert set(by.index) == {1, 2, 4} and by.loc[1, "source"] == "history" and by.loc[4, "source"] == "live"
    assert (by.loc[2, "pick"], by.loc[2, "line"], by.loc[2, "result"], by.loc[2, "score"]) == ("WF", 3.0, "loss", "7-49")
    assert by.loc[4, "week"] == 11 and pd.isna(by.loc[4, "result"])
    summ = season_summary(s).set_index(["league", "week", "day_group"])
    assert (summ.loc[("nfl", "ALL", "ALL"), "wins"], summ.loc[("ncaaf", 11, "T7-CN"), "losses"]) == (1, 1)



def test_sensitivity_by_pick_threshold_and_crowd_type():
    plays = pd.DataFrame([
        dict(league="ncaaf", day_group="T7-CN", votes=5, total_votes=5, result="win", odds=-110),     # unanimous
        dict(league="ncaaf", day_group="T7-CN", votes=8, total_votes=9, result="loss", odds=-110),    # mixed
        dict(league="ncaaf", day_group="T2-6", votes=12, total_votes=12, result="win", odds=-110),
        dict(league="ncaaf", day_group="T2-6", votes=12, total_votes=12, result=None, odds=-110),     # pending
    ])
    s = season_sensitivity(plays).set_index(["league", "min_picks", "crowd_type", "day_group"])
    assert (s.loc[("ncaaf", 5, "ALL", "ALL"), "wins"], s.loc[("ncaaf", 5, "ALL", "ALL"), "losses"]) == (2, 1)
    assert (s.loc[("ncaaf", 5, "unanimous", "ALL"), "wins"], s.loc[("ncaaf", 5, "mixed", "ALL"), "losses"]) == (2, 1)
    assert (s.loc[("ncaaf", 9, "mixed", "T7-CN"), "losses"], s.loc[("ncaaf", 10, "unanimous", "T2-6"), "wins"]) == (1, 1)
    assert s.loc[("nfl", 8, "ALL", "ALL"), "n"] == 0


def test_half_unit_weekend_play_has_half_unit_profit_and_weighted_roi():
    plays = pd.DataFrame([
        dict(league="nfl", week=12, day_group="T7-CN", votes=5, total_votes=6,
             result="win", odds=-110, stake_u=.5),
        dict(league="nfl", week=12, day_group="T7-CN", votes=6, total_votes=6,
             result="loss", odds=-110, stake_u=1.0),
    ])
    row = season_summary(plays).query("league == 'nfl' and week == 12 and day_group == 'T7-CN'").iloc[0]
    assert round(row.units, 4) == round(100 / 110 * .5 - 1, 4)
    assert round(row.roi, 4) == round((100 / 110 * .5 - 1) / 1.5, 4)


def test_follow_three_weekdays_and_fade_five_weekends_by_kickoff_et():
    cg = _cg([
        # Mon 2026-12-28: 3 experts on the majority -> follow (was 5 before option C)
        dict(game_id=40, league="nfl", market="spread", start_time="2026-12-28T18:00:00Z", side="home",
             votes=3, total_votes=5, side_result="win"),
        # Mon, only 2 experts -> not part of the method
        dict(game_id=41, league="nba", market="total", start_time="2026-12-29T00:00:00Z", side="over",
             votes=2, total_votes=3, side_result="win"),
        # Sun 2026-12-27: six on the home side qualify for the fade.
        dict(game_id=42, league="nfl", market="spread", start_time="2026-12-27T18:00:00Z", side="home",
             votes=6, total_votes=7, side_result="loss"),
        # Even 4 of 7 and 4 of 4 fall below the weekend floor.
        dict(game_id=44, league="nfl", market="spread", start_time="2026-12-28T01:20:00Z", side="away",
             votes=4, total_votes=7, side_result="win"),
        dict(game_id=45, league="ncaaf", market="total", start_time="2026-12-26T20:00:00Z", side="under",
             votes=4, total_votes=4, side_result="win"),
        # Monday UTC is still Sunday ET.
        dict(game_id=46, league="nba", market="total", start_time="2026-12-28T01:00:00Z", side="under",
             votes=5, total_votes=9, side_result="win"),
        dict(game_id=47, league="ncaaf", market="ml", start_time="2026-12-26T21:00:00Z", side="away",
             votes=5, total_votes=5, side_result="loss"),
        # Fri 2026-12-25 keeps the five-expert rule of its date
        dict(game_id=43, league="nba", market="spread", start_time="2026-12-25T20:00:00Z", side="away",
             votes=3, total_votes=4, side_result="win"),
    ])
    picks = pd.DataFrame([dict(game_id=40, market="spread", pick_side="home", line=-3.0, close_line=-3.5)])
    out = decision_method_plays(cg, picks).set_index("game_id")
    assert set(out.index) == {40, 42, 46, 47}
    for gid, pick, result in [(42, "AWY", "win"), (46, "Over", "loss"), (47, "HOM", "win")]:
        assert tuple(out.loc[gid, ["method", "pick", "stake_u", "result"]]) == ("fade", pick, 1.0, result)
    assert (out.loc[40, "method"], out.loc[40, "pick"], out.loc[40, "line"], out.loc[40, "result"]) == \
        ("follow", "HOM", -3.5, "win")
    ledger = my_method_plays(cg, picks).set_index("game_id")
    assert set(ledger.index) == {40, 42}
    assert ledger.loc[42, "method"] == "fade"


def test_started_locks_stay_and_early_ones_are_decided_again_before_kickoff(tmp_path):
    conn = db.connect(tmp_path / "window.db")
    row = dict(league="nfl", market="spread", match="A@B", crowd="B", total_votes=8, bet_side="home", pick="B",
               line=-3.0, odds=-110, stake_u=1.0, status="pending", result=None)
    rows = pd.DataFrame([
        row | dict(game_id=50, start_time="2026-12-26T18:00:00Z", et_date="2026-12-26", day_group="T7-CN",
                   votes=6, method="fade", bet_side="away", pick="A"),     # already started -> kept
        row | dict(game_id=51, start_time="2026-12-27T18:00:00Z", et_date="2026-12-27", day_group="T7-CN",
                   votes=6, method="fade", bet_side="away", pick="A"),     # locked a day early -> released
        row | dict(game_id=52, start_time="2026-12-28T18:00:00Z", et_date="2026-12-28", day_group="T2-6",
                   votes=3, method="follow"),                              # locked two days early -> released
    ], columns=DECISION_PLAY_COLS)
    cols = ["game_id", "market", "league", "start_time", "et_date", "day_group", "match", "crowd", "votes",
            "total_votes", "method", "bet_side", "pick", "line", "odds", "stake_u", "locked_at", "line_source",
            "line_captured_at"]
    seeded = rows.assign(locked_at="2026-12-26T00:00:00Z", line_source="ESPN", line_captured_at="2026-12-26T00:00:00Z")
    for r in seeded[cols].itertuples(index=False):
        conn.execute(f"INSERT INTO decision_method_locks({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                     tuple(r))
    out = lock_decision_method_plays(conn, pd.DataFrame(columns=DECISION_PLAY_COLS), pd.DataFrame(),
                                     "2026-12-26T21:00:00Z")
    assert [int(x[0]) for x in conn.execute("SELECT game_id FROM decision_method_locks")] == [50]
    assert sorted(out.game_id) == [50]
    # Game 53 qualifies the day before: shown from the latest picks, but not locked.
    conn.execute("INSERT INTO line_snapshots(game_id,market,side,line,odds,captured_at,source) "
                 "VALUES (53,'spread','away',3,-110,'2026-12-26T20:55:00Z','ESPN')")
    current = decision_method_plays(_cg([dict(
        game_id=53, league="nfl", market="spread", start_time="2026-12-27T18:00:00Z", side="home",
        votes=5, total_votes=8, side_result=None, status=None)]), pd.DataFrame())
    out = lock_decision_method_plays(conn, current, pd.DataFrame(), "2026-12-26T21:00:00Z")
    assert sorted(out.game_id) == [50, 53]
    assert conn.execute("SELECT COUNT(*) FROM decision_method_locks WHERE game_id=53").fetchone()[0] == 0
    shown = lock_decision_method_plays(conn, current, pd.DataFrame(), "2026-12-27T17:48:00Z").set_index("game_id")
    assert shown.loc[53, "line"] == 3 and conn.execute(
        "SELECT COUNT(*) FROM decision_method_locks WHERE game_id=53").fetchone()[0] == 0
    # 9 minutes before kickoff it locks at the fresh quote; a later quote does not move it.
    conn.execute("INSERT INTO line_snapshots(game_id,market,side,line,odds,captured_at,source) "
                 "VALUES (53,'spread','away',3.5,-108,'2026-12-27T17:49:00Z','ESPN')")
    lock_decision_method_plays(conn, current, pd.DataFrame(), "2026-12-27T17:51:00Z")
    conn.execute("INSERT INTO line_snapshots(game_id,market,side,line,odds,captured_at,source) "
                 "VALUES (53,'spread','away',4,-110,'2026-12-27T17:55:00Z','ESPN')")
    out = lock_decision_method_plays(conn, current, pd.DataFrame(), "2026-12-27T17:57:00Z").set_index("game_id")
    assert tuple(out.loc[53, ["method", "pick", "line", "odds"]]) == ("fade", "AWY", 3.5, -108)
    conn.close()


def test_weekend_resumption_never_backfills_already_started_games(tmp_path):
    conn = db.connect(tmp_path / "no_backfill.db")
    cg = _cg([dict(game_id=60, league="nfl", market=market, start_time="2026-12-26T18:00:00Z", side=side,
                   votes=5, total_votes=8, side_result=None, status=None)
              for market, side in [("spread", "home"), ("total", "under"), ("ml", "home")]])
    current = decision_method_plays(cg, pd.DataFrame())
    assert len(current) == 3
    issued = lock_decision_method_plays(conn, current, pd.DataFrame(), "2026-12-26T18:00:00Z")
    assert issued.empty
    assert merge_locked_weekend_method(my_method_plays(cg, pd.DataFrame()), issued).empty
    assert conn.execute("SELECT COUNT(*) FROM decision_method_locks").fetchone()[0] == 0
    conn.close()
