import json
import sqlite3
from pathlib import Path

import pandas as pd

from actions_tracker import db
from actions_tracker.cli import main, run
from actions_tracker.fetch import FetchError
from actions_tracker.odds_api import OddsApiError

FX = Path(__file__).parent / "fixtures"
NBA_PICKS = (FX / "nba_picks.html").read_text("utf-8")
NBA_ODDS = json.loads((FX / "odds_nba_odds.json").read_text("utf-8"))
NBA_BYGAME = (FX / "nba_bygame.html").read_text("utf-8")
NOW = "2026-11-09T22:00:00.000Z"


def _args(tmp_path, fx=FX, leagues="nfl,ncaaf,nba"):
    return ["run", "--offline", str(fx), "--leagues", leagues, "--db", str(tmp_path / "a.db"),
            "--report", str(tmp_path / "r.xlsx"), "--site", str(tmp_path / "site")]


class FakeFetcher:
    def __init__(self, routes):
        self.routes = routes

    def get_text(self, url):
        for key, value in self.routes.items():
            if key in url:
                if isinstance(value, Exception):
                    raise value
                return value
        raise FetchError(f"no route for {url}")


class FakeOddsApi:
    def __init__(self, odds=None, scores=None, remaining=400):
        self._odds, self._scores, self.remaining, self.calls = odds or {}, scores or {}, remaining, []

    def _get(self, store, league, kind):
        self.calls.append((kind, league))
        value = store.get(league, [])
        if isinstance(value, Exception):
            raise value
        return value

    def odds(self, league):
        return self._get(self._odds, league, "odds")

    def scores(self, league):
        return self._get(self._scores, league, "scores")


def _run(tmp_path, fetcher, leagues, api):
    return run(tmp_path / "a.db", tmp_path / "r.xlsx", tmp_path / "site", leagues, fetcher, NOW, api)


def _seed_past_pick(tmp_path):
    c = db.connect(tmp_path / "a.db")
    db.upsert_games(c, [{"id": 777, "league": "nba", "start_time": "2026-11-09T00:30:00.000Z",
                         "home_name": "Boston Celtics", "away_name": "New York Knicks", "home_abbr": "BOS",
                         "away_abbr": "NYK"}], "t")
    db.upsert_picks(c, [{"id": 1, "expert_id": 9, "game_id": 777, "league": "nba", "market": "ml",
                         "pick_side": "home", "odds": -150, "created_at": "2026-11-08T12:00:00.000Z"}], "t")
    return c


def test_full_run_freezes_second_half_after_private_lines_before_build_and_alert(tmp_path, monkeypatch):
    from actions_tracker import alerts, cli, pregame_archive
    calls, empty = [], pd.DataFrame()
    monkeypatch.setattr(cli, "sync_rule_plays", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_prepare_second_half_decisions",
                        lambda *a, **k: calls.append("prepare") or 0)
    monkeypatch.setattr(cli, "build_tables", lambda *a, **k: calls.append("build") or {
        "Upcoming_Board": empty, "Spread_Flips": empty})
    monkeypatch.setattr(pregame_archive, "refresh_snapshots", lambda *a, **k: None)
    monkeypatch.setattr(cli, "write_report", lambda *a, **k: True)
    monkeypatch.setattr(cli, "build_site", lambda *a, **k: None)
    monkeypatch.setattr(cli, "_alert_big_totals", lambda *a, **k: [])
    monkeypatch.setattr(alerts, "notify_rising", lambda *a, **k: 0)
    monkeypatch.setattr(alerts, "notify_spread_flips", lambda *a, **k: 0)
    monkeypatch.setattr(cli, "_notify_second_half", lambda *a, **k: calls.append("alert"))

    code = cli.run(tmp_path / "a.db", tmp_path / "r.xlsx", tmp_path / "site", [], FakeFetcher({}), NOW,
                   odds_api=None, telegram=("token", "chat"))
    assert code == 5
    assert calls == ["prepare", "build", "alert"]


PAST_SCORE = [{"id": "ev777", "commence_time": "2026-11-09T00:40:00Z", "completed": True,
               "home_team": "Boston Celtics", "away_team": "New York Knicks",
               "scores": [{"name": "Boston Celtics", "score": "110"}, {"name": "New York Knicks", "score": "99"}]}]


def test_offline_end_to_end(tmp_path, monkeypatch):
    # a fixed clock before the fixture kickoffs: lines are only stored for games that have not started
    monkeypatch.setattr("actions_tracker.cli.utc_now", lambda: "2026-11-10T12:00:00.000Z")
    args = _args(tmp_path)
    assert main(args) == 0
    assert (tmp_path / "r.xlsx").exists() and (tmp_path / "site" / "index.html").exists()
    c = sqlite3.connect(tmp_path / "a.db")
    n1 = c.execute("select count(*) from picks").fetchone()[0]
    assert n1 > 0
    assert c.execute("select count(*) from closing_lines").fetchone()[0] > 0
    assert main(args) == 0
    assert c.execute("select count(*) from picks").fetchone()[0] == n1
    assert c.execute("select count(*) from league_status where last_success_at is not null").fetchone()[0] == 3


def test_news_command_refreshes_and_rebuilds_without_collecting_picks(tmp_path, monkeypatch):
    from actions_tracker import match_news, media_picks, sports_news
    calls, media_calls = [], []
    monkeypatch.setattr("actions_tracker.cli.utc_now", lambda: NOW)
    monkeypatch.setattr("actions_tracker.cli.run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("picks collected")))
    monkeypatch.setattr(match_news, "refresh_news", lambda conn, board, now, **kw: calls.append((now, kw["force"])) or 0)
    monkeypatch.setattr(media_picks, "refresh_picks", lambda conn, board, now, **kw: media_calls.append((now, kw["force"])) or 0)
    monkeypatch.setattr(sports_news, "refresh_sports_news", lambda conn, now: 0)
    assert main(["news", "--db", str(tmp_path / "a.db"), "--site", str(tmp_path / "site"),
                 "--report", str(tmp_path / "r.xlsx"), "--force"]) == 0
    assert calls == [(NOW, True)]
    assert media_calls == [(NOW, True)]
    html = (tmp_path / "site" / "index.html").read_text("utf-8")
    assert '"Match_News":[]' in html and '"Tin tức"' in html
    assert '"Media_Picks":[]' in html and 'label: "Chuyên gia chọn winner"' in html
    assert 'class: "live-card-pregame"' in html and 'liveDecisionDetail(game)' in html
    assert 'class="filter-icon"' in html and 'id="filter-count"' in html
    assert 'class="theme-toggle-icon"' in html and 'class="theme-sun"' in html and 'class="theme-moon"' in html
    assert 'class="solar-space"' not in html and 'solar-earth-travel' not in html
    assert 'id="news-ticker"' in html and 'importantNewsTicker()' in html and 'news-ticker-scroll' in html
    assert 'id="news-ticker-badge"' in html and 'T("Sports_News")' in html
    assert 'BREAKING NEWS' in html and 'YAHOO SPORTS' not in html and '"Sports_News":[]' in html
    assert 'badge.hidden = !espn.length' in html
    assert 'prefers-reduced-motion: reduce' in html
    assert 'target === "tối" ? "Chuyển sang giao diện tối" : "Chuyển sang giao diện sáng"' in html
    assert 'Donate for me' in html and 'https://venmo.com/u/H13unguyen' in html
    assert 'id="zelle-donate"' in html and 'https://enroll.zellepay.com/qr-codes?data=' in html
    assert '4708945321' in html and 'navigator.clipboard.writeText(number)' in html
    assert 'const DECISION_HOT' in html and '{ detail: decisionDetail, collapsibleDetail: true, lazyDetail: true }' in html


def test_build_command_uses_existing_database_without_network(tmp_path, monkeypatch):
    monkeypatch.setattr("actions_tracker.cli.utc_now", lambda: NOW)
    monkeypatch.setattr("requests.get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network called")))
    c = db.connect(tmp_path / "a.db")
    db.upsert_games(c, [{"id": 88, "league": "nba", "start_time": "2026-11-10T23:00:00.000Z",
                         "home_abbr": "BOS", "away_abbr": "NYK"}], NOW)
    c.close()
    site = tmp_path / "site"
    assert main(["build", "--db", str(tmp_path / "a.db"), "--site", str(site)]) == 0
    html = (site / "index.html").read_text("utf-8")
    assert '"generated_at":"2026-11-09T22:00:00.000Z"' in html


def test_lines_for_upcoming_and_scores_for_past(tmp_path):
    c = _seed_past_pick(tmp_path)
    api = FakeOddsApi(odds={"nba": NBA_ODDS}, scores={"nba": PAST_SCORE})
    assert _run(tmp_path, FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS}), ["nba"], api) == 0
    assert tuple(c.execute("select status, home_score, away_score, odds_event_id from games where id=777").fetchone()) \
        == ("complete", 110, 99, "ev777")
    upcoming_with_lines = c.execute("select count(distinct game_id) from closing_lines").fetchone()[0]
    assert upcoming_with_lines > 0
    assert ("odds", "nba") in api.calls and ("scores", "nba") in api.calls


def test_no_calls_when_nothing_needed(tmp_path):
    api = FakeOddsApi()
    empty = '<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"initialExpertsResponse":{"response":{"profiles":[]}}}}}</script>'
    assert _run(tmp_path, FakeFetcher({"mlb/picks": empty}), ["mlb"], api) == 0
    assert api.calls == []


def test_low_credits_skip_odds_but_keep_scores(tmp_path):
    _seed_past_pick(tmp_path)
    api = FakeOddsApi(odds={"nba": NBA_ODDS}, scores={"nba": PAST_SCORE}, remaining=10)
    _run(tmp_path, FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS}), ["nba"], api)
    assert ("odds", "nba") not in api.calls and ("scores", "nba") in api.calls


def test_odds_api_error_keeps_picks(tmp_path):
    api = FakeOddsApi(odds={"nba": OddsApiError("HTTP 401")})
    assert _run(tmp_path, FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS}), ["nba"], api) == 1
    c = sqlite3.connect(tmp_path / "a.db")
    assert c.execute("select count(*) from picks").fetchone()[0] > 0
    assert "401" in c.execute("select last_error from league_status where league='nba'").fetchone()[0]


def test_no_key_exit_5_keeps_picks(tmp_path):
    assert _run(tmp_path, FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS}), ["nba"], None) == 5
    c = sqlite3.connect(tmp_path / "a.db")
    assert c.execute("select count(*) from picks").fetchone()[0] > 0


def test_parse_error_exit_2_and_others_continue(tmp_path):
    f = FakeFetcher({"nba/picks/game": NBA_BYGAME, "nfl/picks": "<html>changed</html>", "nba/picks": NBA_PICKS})
    assert _run(tmp_path, f, ["nfl", "nba"], FakeOddsApi(odds={"nba": NBA_ODDS})) == 2
    c = sqlite3.connect(tmp_path / "a.db")
    assert c.execute("select count(*) from picks where league='nba'").fetchone()[0] > 0
    assert "__NEXT_DATA__" in c.execute("select last_error from league_status where league='nfl'").fetchone()[0]
    assert (tmp_path / "site" / "index.html").exists()


def test_unexpected_error_exit_3(tmp_path):
    f = FakeFetcher({"nba/picks/game": NBA_BYGAME, "nfl/picks": RuntimeError("boom"), "nba/picks": NBA_PICKS})
    assert _run(tmp_path, f, ["nfl", "nba"], FakeOddsApi(odds={"nba": NBA_ODDS})) == 3
    c = sqlite3.connect(tmp_path / "a.db")
    assert "boom" in c.execute("select last_error from league_status where league='nfl'").fetchone()[0]


def test_all_leagues_fail_exit_1(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    assert main(_args(tmp_path, fx=d, leagues="nfl,nba")) == 1


def test_locked_excel_still_builds_site(tmp_path, monkeypatch):
    import actions_tracker.cli as cli_mod
    monkeypatch.setattr(cli_mod, "write_report", lambda tables, path: False)
    assert _run(tmp_path, FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS}), ["nba"], FakeOddsApi(odds={"nba": NBA_ODDS})) == 4
    assert (tmp_path / "site" / "index.html").exists()


def test_dashboard_gets_ungraded_count_and_credits(tmp_path):
    _seed_past_pick(tmp_path)
    api = FakeOddsApi(odds={"nba": NBA_ODDS}, scores={"nba": []}, remaining=321)
    _run(tmp_path, FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS}), ["nba"], api)
    html = (tmp_path / "site" / "index.html").read_text("utf-8")
    assert '"ungraded_past_games":1' in html and '"odds_api_remaining":321' in html


def test_a_game_still_in_play_is_not_counted_as_ungraded(tmp_path):
    from actions_tracker import cli, live
    conn = db.connect(tmp_path / "a.db")
    conn.execute(live.SCHEMA)
    conn.execute("INSERT INTO games(id, league, start_time) VALUES (1, 'ncaaf', '2026-11-28T20:00:00.000Z')")
    conn.execute("INSERT INTO rule_plays(rule_id, game_id) VALUES ('r', 1)")      # a tracked game
    now = "2026-11-28T23:30:00.000Z"                                       # 3,5 h after kickoff
    assert cli._ungraded_past_games(conn, "ncaaf", now) == 1
    conn.execute("INSERT INTO live_scores(game_id, away_score, home_score, state) VALUES (1, 24, 24, 'in')")
    assert cli._ungraded_past_games(conn, "ncaaf", now) == 0               # long game, still on: not missing
    conn.execute("UPDATE live_scores SET state = 'post' WHERE game_id = 1")
    assert cli._ungraded_past_games(conn, "ncaaf", now) == 1


def test_games_past_the_score_window_are_not_counted_as_ungraded(tmp_path):
    _seed_past_pick(tmp_path)  # kickoff 2026-11-09T00:30Z
    late = "2026-11-20T00:00:00.000Z"  # every fixture game is now more than 3 days old: no score can come back
    run(tmp_path / "a.db", tmp_path / "r.xlsx", tmp_path / "site", ["nba"],
        FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS}), late, FakeOddsApi())
    assert '"ungraded_past_games":0' in (tmp_path / "site" / "index.html").read_text("utf-8")



def test_bygame_adds_picks(tmp_path):
    only_page = _run(tmp_path / "a", FakeFetcher({"nba/picks/game": FetchError("x"), "nba/picks": NBA_PICKS}), ["nba"], None)
    both = _run(tmp_path / "b", FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS}), ["nba"], None)
    n_page = sqlite3.connect(tmp_path / "a" / "a.db").execute("select count(*) from picks").fetchone()[0]
    n_both = sqlite3.connect(tmp_path / "b" / "a.db").execute("select count(*) from picks").fetchone()[0]
    assert n_both > n_page > 0
    assert only_page == 1 and both == 5  # by-game failure is recorded; no API key -> 5


def test_bygame_uses_game_from_picks_page(tmp_path):
    f = FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS})
    seen = []
    orig = f.get_text
    f.get_text = lambda url: (seen.append(url), orig(url))[1]
    _run(tmp_path, f, ["nba"], None)
    assert any("/nba/picks/game?id=" in u for u in seen)


# --- budget mode (hourly schedule on the phone): lines only on the last run before a kickoff, scores spaced out ---

def _budget(tmp_path, api, now, scores=None):
    f = FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS})
    return run(tmp_path / "a.db", tmp_path / "r.xlsx", tmp_path / "site", ["nba"], f, now, api, budget=True)


def _first_kickoff(tmp_path):
    c = db.connect(tmp_path / "a.db")
    return c.execute("select min(start_time) from games where league='nba' and start_time > ?", (NOW,)).fetchone()[0]


def test_budget_odds_only_near_kickoff_and_once(tmp_path):
    _run(tmp_path, FakeFetcher({"nba/picks/game": NBA_BYGAME, "nba/picks": NBA_PICKS}), ["nba"], None)
    kick = pd.Timestamp(_first_kickoff(tmp_path))
    fmt = "%Y-%m-%dT%H:%M:%S.000Z"
    far = FakeOddsApi(odds={"nba": NBA_ODDS})
    _budget(tmp_path, far, (kick - pd.Timedelta(hours=3)).strftime(fmt))
    assert ("odds", "nba") not in far.calls
    near = FakeOddsApi(odds={"nba": NBA_ODDS})
    _budget(tmp_path, near, (kick - pd.Timedelta(minutes=40)).strftime(fmt))
    assert ("odds", "nba") in near.calls
    again = FakeOddsApi(odds={"nba": NBA_ODDS})
    _budget(tmp_path, again, (kick - pd.Timedelta(minutes=20)).strftime(fmt))
    assert ("odds", "nba") not in again.calls  # NBA: one odds call per 12h


def test_budget_scores_spaced_out(tmp_path):
    _seed_past_pick(tmp_path)
    first = FakeOddsApi(scores={"nba": [{**PAST_SCORE[0], "completed": False, "scores": None}]})
    _budget(tmp_path, first, NOW)
    assert ("scores", "nba") in first.calls
    soon = FakeOddsApi(scores={"nba": PAST_SCORE})
    _budget(tmp_path, soon, "2026-11-09T23:00:00.000Z")
    assert ("scores", "nba") not in soon.calls
    later = FakeOddsApi(scores={"nba": PAST_SCORE})
    _budget(tmp_path, later, "2026-11-10T11:00:00.000Z")
    assert ("scores", "nba") in later.calls


def test_rule_league_stores_public_splits_and_logs_rule_plays(tmp_path):
    f = FakeFetcher({"ncaaf/picks/game": (FX / "ncaaf_bygame.html").read_text("utf-8"),
                     "ncaaf/picks": (FX / "ncaaf_picks.html").read_text("utf-8"),
                     "ncaaf/public-betting": (FX / "ncaaf_public.html").read_text("utf-8")})
    assert _run(tmp_path, f, ["ncaaf"], FakeOddsApi()) == 0
    c = sqlite3.connect(tmp_path / "a.db")
    assert c.execute("select count(*) from public_splits").fetchone()[0] > 100
    rules = dict(c.execute("select rule_id, count(*) from rule_plays group by 1").fetchall())
    assert rules.get("ncaaf_total_money", 0) > 0
    html = (tmp_path / "site" / "index.html").read_text("utf-8")
    assert '"Rule_Summary":[' in html and '"Rule_Plays":[' in html


def test_public_page_failure_keeps_picks_and_flags_league(tmp_path):
    f = FakeFetcher({"ncaaf/picks/game": (FX / "ncaaf_bygame.html").read_text("utf-8"),
                     "ncaaf/picks": (FX / "ncaaf_picks.html").read_text("utf-8"),
                     "ncaaf/public-betting": FetchError("blocked")})
    assert _run(tmp_path, f, ["ncaaf"], FakeOddsApi()) == 1
    c = sqlite3.connect(tmp_path / "a.db")
    assert c.execute("select count(*) from picks").fetchone()[0] > 0


def test_nfl_and_nba_public_page_is_read_for_bet_counts_only(tmp_path):
    from actions_tracker import cli, db

    page = (FX / "nfl_public_counts.html").read_text("utf-8")
    c = db.connect(tmp_path / "a.db")
    games_before = c.execute("select count(*) from games").fetchone()[0]
    errors = cli._collect_rules(c, FakeFetcher({"nfl/public-betting": page}), "nfl", "2026-12-31T16:00:00.000Z")
    assert errors == []
    rows = c.execute("select game_id, num_bets, splits from public_bet_counts order by num_bets desc").fetchall()
    assert len(rows) == 2 and rows[0][1] == 32256 and json.loads(rows[0][2])["spread"] == [35, 27]
    # only the count is kept: no games, no splits for the rules
    assert c.execute("select count(*) from games").fetchone()[0] == games_before
    assert c.execute("select count(*) from public_splits").fetchone()[0] == 0
    # the same reading again adds nothing; a blocked page is not an error for the league
    assert cli._collect_rules(c, FakeFetcher({"nfl/public-betting": page}), "nfl", "2026-12-31T16:15:00.000Z") == []
    assert cli._collect_rules(c, FakeFetcher({"nfl/public-betting": FetchError("blocked")}), "nfl", "2026-12-31T16:30:00.000Z") == []
    assert c.execute("select count(*) from public_bet_counts").fetchone()[0] == 2
    # a game that has started is frozen
    assert cli._collect_rules(c, FakeFetcher({"nfl/public-betting": page.replace("32256", "40000")}), "nfl",
                              "2027-01-01T02:00:00.000Z") == []
    assert c.execute("select max(num_bets) from public_bet_counts").fetchone()[0] == 32256


def test_alert_big_totals_lists_only_totals_with_five_experts(capsys):
    import pandas as pd
    from actions_tracker.cli import _alert_big_totals
    board = pd.DataFrame([
        dict(game_id=1, league="ncaaf", market="total", start_time="2026-11-15T00:00:00.000Z", away_abbr="A",
             home_abbr="B", a_side="over", a_votes=4, b_side="under", b_votes=1, total_votes=5),
        dict(game_id=2, league="ncaaf", market="total", start_time="2026-11-15T00:00:00.000Z", away_abbr="C",
             home_abbr="D", a_side="over", a_votes=4, b_side="under", b_votes=0, total_votes=4),
        dict(game_id=3, league="nfl", market="spread", start_time="2026-11-15T00:00:00.000Z", away_abbr="E",
             home_abbr="F", a_side="away", a_votes=9, b_side="home", b_votes=0, total_votes=9),
    ])
    lines = _alert_big_totals(board)
    assert len(lines) == 1 and "A@B (over 4 / under 1)" in lines[0]
    assert "TOTAL >= 5" in capsys.readouterr().out



def test_pinnacle_is_read_once_per_game_about_an_hour_before_kickoff(tmp_path):
    from actions_tracker.cli import _collect_sharp

    class SharpApi:
        def __init__(self, remaining=100, fail=False):
            self.remaining, self.fail, self.calls = remaining, fail, 0

        def sharp(self, league):
            self.calls += 1
            if self.fail:
                raise OddsApiError("HTTP 401")
            return [{"id": "ev1", "commence_time": "2026-11-09T23:00:00Z", "home_team": "Boston Celtics",
                     "away_team": "New York Knicks", "bookmakers": [{"key": "pinnacle", "markets": [
                         {"key": "spreads", "outcomes": [{"name": "Boston Celtics", "point": -4.5, "price": -105},
                                                          {"name": "New York Knicks", "point": 4.5, "price": -105}]},
                         {"key": "totals", "outcomes": [{"name": "Over", "point": 221.5, "price": -110},
                                                         {"name": "Under", "point": 221.5, "price": -110}]}]}]}]

    c = db.connect(tmp_path / "a.db")
    db.upsert_games(c, [{"id": 5, "league": "nba", "start_time": "2026-11-09T23:00:00.000Z",
                         "home_name": "Boston Celtics", "away_name": "New York Knicks"}], "t")
    api = SharpApi()
    _collect_sharp(c, api, "nba", "2026-11-09T21:00:00.000Z")       # two hours out: not yet
    assert api.calls == 0
    _collect_sharp(c, api, "nba", NOW)                              # 60 minutes out
    assert sorted(tuple(r) for r in c.execute("select market, side, line, odds from sharp_lines where game_id=5")) == [
        ("spread", "away", 4.5, -105), ("spread", "home", -4.5, -105),
        ("total", "over", 221.5, -110), ("total", "under", 221.5, -110)]
    _collect_sharp(c, api, "nba", "2026-11-09T22:15:00.000Z")       # already read for this kickoff
    assert api.calls == 1
    c.execute("delete from sharp_lines")
    low = SharpApi(remaining=5)
    _collect_sharp(c, low, "nba", NOW)
    assert low.calls == 0
    _collect_sharp(c, SharpApi(fail=True), "nba", NOW)               # a refused key never stops the run
    assert c.execute("select count(*) from sharp_lines").fetchone()[0] == 0
