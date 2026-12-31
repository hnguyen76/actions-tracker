"""Frozen betting rules: public splits parsed and stored before kickoff, matching plays logged, graded after."""

import json
import pathlib

import pandas as pd
import pytest

from actions_tracker import db
from actions_tracker.analysis.rule_report import PLAY_COLS, SUMMARY_COLS, rule_plays, rule_summary
from actions_tracker.parse import ParseError, extract_next_data, parse_public_page
from actions_tracker.rules import RULES, evaluate, sync_rule_plays

F = pathlib.Path(__file__).parent / "fixtures"
NOW = "2026-11-13T12:00:00.000Z"
SAT_DAY = "2026-11-14T17:00:00.000Z"    # Sat 12:00 ET
SAT_NIGHT = "2026-11-15T00:30:00.000Z"  # Sat 19:30 ET


def test_parse_public_page_real():
    html = (F / "ncaaf_public.html").read_text("utf-8")
    raw = extract_next_data(html)["props"]["pageProps"]["scoreboardResponse"]["games"]
    games, splits = parse_public_page(html, "ncaaf")
    assert len(games) == len(raw) and all(g["league"] == "ncaaf" and g["home_name"] for g in games)
    by = {(s["game_id"], s["market"], s["side"]): s for s in splits}
    under = by[(289944, "total", "under")]  # KENT@BGSU: 16% of bets but 50% of money on the under
    assert (under["line"], under["tickets_pct"], under["money_pct"]) == (41.5, 16, 50)
    assert by[(289944, "total", "over")]["tickets_pct"] == 84
    assert all(s["line"] is None for s in splits if s["market"] == "ml")
    assert {s["market"] for s in splits} == {"spread", "total", "ml"}
    assert all(s["num_bets"] is None for s in splits)   # this November page published no bet count yet
    # From December the page gives the number of bets its shares are counted from.
    game = dict(raw[0], num_bets=24733)
    page = '<script id="__NEXT_DATA__" type="application/json">' + json.dumps(
        {"props": {"pageProps": {"scoreboardResponse": {"games": [game, dict(raw[1], num_bets=0)]}}}}) + "</script>"
    counted = {s["game_id"]: s["num_bets"] for s in parse_public_page(page, "ncaaf")[1]}
    assert counted == {raw[0]["id"]: 24733, raw[1]["id"]: None}


def test_parse_public_page_no_data_is_none_and_structure_change_raises():
    html = (F / "ncaaf_public.html").read_text("utf-8")
    _, splits = parse_public_page(html, "ncaaf")
    # a market where both sides show 0% has no public data yet (game 289987, spread)
    empty = [s for s in splits if s["game_id"] == 289987 and s["market"] == "spread"]
    assert len(empty) == 2 and all(s["tickets_pct"] is None and s["money_pct"] is None for s in empty)
    assert all(s["line"] is not None for s in empty)
    with pytest.raises(ParseError):
        parse_public_page('<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{}}}</script>',
                          "ncaaf")


def _conn(tmp_path):
    c = db.connect(tmp_path / "a.db")
    games = [dict(id=1, league="ncaaf", start_time=SAT_DAY, home_abbr="HOM", away_abbr="AWY"),
             dict(id=2, league="ncaaf", start_time=SAT_NIGHT, home_abbr="NHM", away_abbr="NAW"),
             dict(id=3, league="nfl", start_time=SAT_DAY, home_abbr="NFH", away_abbr="NFA")]
    db.upsert_games(c, games, "t")
    return c


def _picks(c, game, market, sides, line=None, league="ncaaf", start=100):
    rows = [dict(id=start + game * 100 + i + (50 if market == "total" else 0), expert_id=i, game_id=game,
                 league=league, market=market, pick_side=s, line=line.get(s) if line else None, odds=-110,
                 created_at="2026-11-12T10:00:00.000Z") for i, s in enumerate(sides)]
    db.upsert_picks(c, rows, "t")


def _split(game, market, side, line, tickets, money, odds=-110):
    return dict(game_id=game, market=market, side=side, line=line, odds=odds, tickets_pct=tickets, money_pct=money)


def test_public_splits_frozen_at_kickoff(tmp_path):
    c = _conn(tmp_path)
    db.upsert_public(c, [_split(1, "total", "over", 50.5, 70, 60)], NOW)
    db.upsert_public(c, [_split(1, "total", "over", 52.5, 80, 60)], "2026-11-14T18:00:00.000Z")  # after kickoff
    assert [tuple(r) for r in c.execute("select line, tickets_pct from public_splits")] == [(50.5, 70.0)]


def test_bet_counts_are_recorded_when_they_change_until_kickoff(tmp_path):
    c = _conn(tmp_path)
    def rows(bets, tickets, money):
        return [dict(_split(1, "total", s, 50.5, t, m), num_bets=bets)
                for s, t, m in (("over", tickets, money), ("under", 100 - tickets, 100 - money))]
    assert db.record_bet_counts(c, rows(1000, 70, 60), NOW) == 1
    assert db.record_bet_counts(c, rows(1000, 70, 60), "2026-11-13T12:15:00.000Z") == 0      # nothing new
    assert db.record_bet_counts(c, rows(1500, 66, 50), "2026-11-13T12:30:00.000Z") == 1
    assert db.record_bet_counts(c, rows(None, 66, 50), "2026-11-13T12:45:00.000Z") == 0      # no count published
    assert db.record_bet_counts(c, rows(9000, 50, 50), "2026-11-14T18:00:00.000Z") == 0      # after kickoff
    stored = [(r[0], json.loads(r[1])) for r in c.execute("select num_bets, splits from public_bet_counts order by captured_at")]
    assert stored == [(1000, {"total": [70, 60]}), (1500, {"total": [66, 50]})]
    # 500 new bets: 66% x 1500 - 70% x 1000 = 290 on the over, 58% of them
    assert round(.66 * 1500 - .70 * 1000) == 290


def test_rules_match_expected_plays(tmp_path):
    c = _conn(tmp_path)
    # game 1 (day): experts 3-1 on the over -> R1 fades to the under; away dog has 3/4 spread picks -> R3 bets home
    _picks(c, 1, "total", ["over", "over", "over", "under"])
    _picks(c, 1, "spread", ["away", "away", "away", "home"], line={"away": 6.5, "home": -6.5})
    # game 2 (night): same expert split -> R1 does not apply; money far above tickets on the under -> R2
    _picks(c, 2, "total", ["over", "over", "over"])
    # game 3 is NFL: no rule applies
    _picks(c, 3, "total", ["over", "over", "over"], league="nfl")
    db.upsert_public(c, [
        _split(1, "total", "over", 50.5, 60, 62), _split(1, "total", "under", 50.5, 40, 38),
        _split(1, "spread", "away", 7.0, 55, 50), _split(1, "spread", "home", -7.0, 45, 50),
        _split(2, "total", "over", 44.5, 84, 60), _split(2, "total", "under", 44.5, 16, 40),
        _split(3, "total", "over", 41.5, 20, 60), _split(3, "total", "under", 41.5, 80, 40),
    ], NOW)
    got = {(p["rule_id"], p["game_id"]): p for p in evaluate(c, NOW)}
    assert set(got) == {("ncaaf_total_day_fade", 1), ("ncaaf_spread_away_dog_fade", 1), ("ncaaf_total_money", 2)}
    assert (got[("ncaaf_total_day_fade", 1)]["bet_side"], got[("ncaaf_total_day_fade", 1)]["line"]) == ("under", 50.5)
    assert (got[("ncaaf_spread_away_dog_fade", 1)]["bet_side"], got[("ncaaf_spread_away_dog_fade", 1)]["line"]) \
        == ("home", -7.0)
    assert got[("ncaaf_total_money", 2)]["bet_side"] == "under"
    assert {r["id"] for r in RULES} == {"ncaaf_total_day_fade", "ncaaf_total_money", "ncaaf_spread_away_dog_fade",
                                        "ncaaf_spread_daygroup", "nfl_spread_heavy_follow", "spread_flip_follow"}


def test_no_play_for_tie_few_experts_or_away_favourite(tmp_path):
    c = _conn(tmp_path)
    _picks(c, 1, "total", ["over", "over", "under", "under"])                      # tie
    _picks(c, 1, "spread", ["away", "away", "away"], line={"away": -3.5})           # away is the favourite
    assert evaluate(c, NOW) == []


def test_sync_updates_until_kickoff_then_freezes(tmp_path):
    c = _conn(tmp_path)
    _picks(c, 1, "total", ["over", "over", "over"])
    sync_rule_plays(c, NOW)
    assert [tuple(r) for r in c.execute("select rule_id, bet_side, first_logged_at from rule_plays")] \
        == [("ncaaf_total_day_fade", "under", NOW)]
    # three more experts take the under before kickoff: consensus is now a 3-3 tie -> the play is withdrawn
    db.upsert_picks(c, [dict(id=900 + i, expert_id=10 + i, game_id=1, league="ncaaf", market="total",
                             pick_side="under", created_at="2026-11-13T13:00:00.000Z") for i in range(3)], "t")
    sync_rule_plays(c, "2026-11-13T14:00:00.000Z")
    assert c.execute("select count(*) from rule_plays").fetchone()[0] == 0
    # a fourth under flips the consensus -> the rule now bets the over; after kickoff nothing changes any more
    db.upsert_picks(c, [dict(id=950, expert_id=20, game_id=1, league="ncaaf", market="total", pick_side="under",
                             created_at="2026-11-13T15:00:00.000Z")], "t")
    sync_rule_plays(c, "2026-11-13T16:00:00.000Z")
    db.upsert_picks(c, [dict(id=960 + i, expert_id=30 + i, game_id=1, league="ncaaf", market="total",
                             pick_side="over", created_at="2026-11-14T18:00:00.000Z") for i in range(5)], "t")
    sync_rule_plays(c, "2026-11-14T18:30:00.000Z")
    assert [tuple(r) for r in c.execute("select bet_side, logged_at from rule_plays")] \
        == [("over", "2026-11-13T16:00:00.000Z")]


def test_report_grades_at_closing_line_and_summarises(tmp_path):
    c = _conn(tmp_path)
    _picks(c, 1, "total", ["over", "over", "over"])
    db.upsert_public(c, [_split(1, "total", "under", 50.5, 40, 38), _split(1, "total", "over", 50.5, 60, 62)], NOW)
    sync_rule_plays(c, NOW)
    assert rule_plays(c).iloc[0].status == "pending"
    # closing line (The Odds API) moved to 48.5; final 27-21 = 48 -> under 48.5 wins, the logged 50.5 is not used
    db.upsert_lines(c, [dict(game_id=1, market="total", side="under", line=48.5, odds=-105)], NOW)
    db.upsert_games(c, [dict(id=1, status="complete", home_score=27, away_score=21)], "t2")
    plays = rule_plays(c)
    assert list(plays.columns) == PLAY_COLS
    p = plays.iloc[0]
    assert (p.status, p.result, p.line, p.line_source, p.pick) == ("graded", "win", 48.5, "odds_api_close", "Under")
    s = rule_summary(plays)
    assert list(s.columns) == SUMMARY_COLS and len(s) == len(RULES)
    r = s.set_index("rule_id").loc["ncaaf_total_day_fade"]
    assert (r.wins, r.losses, r.pending, r.decision) == (1, 0, 0, "collecting")
    assert s.set_index("rule_id").loc["ncaaf_total_money"].n == 0


def test_rule_pass_requires_confidence_interval_above_break_even():
    rid = "ncaaf_total_day_fade"
    plays = pd.DataFrame([{"rule_id": rid, "status": "graded", "result": "win" if i < wins else "loss", "odds": -110}
                          for wins in [55] for i in range(100)])
    assert rule_summary(plays).set_index("rule_id").loc[rid].decision == "watch"
    plays["result"] = ["win" if i < 70 else "loss" for i in range(100)]
    assert rule_summary(plays).set_index("rule_id").loc[rid].decision == "pass"


def test_daygroup_rule_follows_on_weekdays_and_fades_on_weekends(tmp_path):
    c = _conn(tmp_path)
    fri = dict(id=4, league="ncaaf", start_time="2026-11-14T00:30:00.000Z", home_abbr="FHM", away_abbr="FAW")  # Fri 19:30 ET
    db.upsert_games(c, [fri], "t")
    # Saturday game 1: 4 of 5 experts on the home favourite -> fade to the away side at the public line
    _picks(c, 1, "spread", ["home", "home", "home", "home", "away"], line={"home": -3.5, "away": 3.5})
    # Friday game 4: 4 of 5 on the away side -> follow (no public line: the experts' median is used)
    _picks(c, 4, "spread", ["away", "away", "away", "away", "home"], line={"away": -2.5, "home": 2.5})
    # Saturday game 2: only 4 experts -> rule 4 does not apply
    _picks(c, 2, "spread", ["home", "home", "home", "away"], line={"home": -1.5, "away": 1.5})
    db.upsert_public(c, [_split(1, "spread", "away", 4.0, 40, 40), _split(1, "spread", "home", -4.0, 60, 60)], NOW)
    got = {p["game_id"]: p for p in evaluate(c, NOW) if p["rule_id"] == "ncaaf_spread_daygroup"}
    assert set(got) == {1, 4}
    assert (got[1]["bet_side"], got[1]["line"]) == ("away", 4.0)
    assert (got[4]["bet_side"], got[4]["line"]) == ("away", -2.5)
    assert "Sat–Sun" in got[1]["basis"] and "Mon–Fri" in got[4]["basis"]


def test_nfl_heavy_rule_needs_ten_experts_on_one_side(tmp_path):
    c = _conn(tmp_path)
    _picks(c, 3, "spread", ["away"] * 10 + ["home"] * 2, line={"away": 3.5, "home": -3.5}, league="nfl")
    got = [p for p in evaluate(c, NOW) if p["rule_id"] == "nfl_spread_heavy_follow"]
    assert [(p["game_id"], p["bet_side"], p["line"]) for p in got] == [(3, "away", 3.5)]
    assert "NFA 10/12" in got[0]["basis"]


def test_nfl_heavy_rule_skips_nine(tmp_path):
    c = _conn(tmp_path)
    _picks(c, 3, "spread", ["home"] * 9, line={"home": -3.5}, league="nfl")
    assert [p for p in evaluate(c, NOW) if p["rule_id"] == "nfl_spread_heavy_follow"] == []


def test_spread_flip_rule_needs_open_plus_and_latest_line_minus(tmp_path):
    c = _conn(tmp_path)
    _picks(c, 3, "spread", ["away", "home"], line={"away": 2.5, "home": -2.5}, league="nfl")
    db.upsert_lines(c, [_split(3, "spread", "away", 2.5, None, None, -105),
                        _split(3, "spread", "home", -2.5, None, None, -115)], "2026-11-13T09:00:00.000Z")
    db.upsert_lines(c, [_split(3, "spread", "away", -1.5, None, None, -108),
                        _split(3, "spread", "home", 1.5, None, None, -112)], "2026-11-13T10:00:00.000Z")
    got = [p for p in evaluate(c, NOW) if p["rule_id"] == "spread_flip_follow"]
    assert [(p["game_id"], p["bet_side"], p["line"], p["odds"]) for p in got] == [(3, "away", -1.5, -108)]
    assert "mở +2.5" in got[0]["basis"] and "close phải giữ dấu âm" in got[0]["basis"]
    sync_rule_plays(c, NOW)
    play = rule_plays(c).query("rule_id == 'spread_flip_follow'").iloc[0]
    assert (play.pick, play.entry_line, play.status) == ("NFA", -1.5, "pending")
    rule = rule_summary(rule_plays(c)).set_index("rule_id").loc["spread_flip_follow"]
    assert (rule.hist_record, rule.hist_n, rule.decision) == ("2-5", 7, "collecting")

    # A crossing alert may already have fired, but it is not a close-minus rule play after reverting to plus.
    db.upsert_lines(c, [_split(3, "spread", "away", 1.0, None, None, -110),
                        _split(3, "spread", "home", -1.0, None, None, -110)], "2026-11-13T11:00:00.000Z")
    assert [p for p in evaluate(c, NOW) if p["rule_id"] == "spread_flip_follow"] == []
    sync_rule_plays(c, NOW)
    assert rule_plays(c).query("rule_id == 'spread_flip_follow'").empty
