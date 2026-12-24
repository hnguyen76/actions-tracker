import json

import pandas as pd

from actions_tracker import db, game_context, player_rankings, weather
from actions_tracker.analysis.today_games import today_games


START = "2026-12-08T23:30:00Z"
PRE = "2026-12-08T23:00:00Z"
LIVE = "2026-12-09T01:00:00Z"


def fixture(gid, **kwargs):
    return {"game_id": gid, "id": gid, "schedule_id": 10_000_000_000 + gid, "start_time": START,
            "et_date": "2026-12-08", "league": "nba", "away_abbr": "BOS", "home_abbr": "NYK",
            "away_name": "Boston Celtics", "home_name": "New York Knicks", "status": "scheduled", **kwargs}


def connection(tmp_path):
    conn = db.connect(tmp_path / "test.db")
    game_context.schema(conn)
    weather.weather_table(conn, PRE)
    player_rankings.ranking_signals(conn, pd.DataFrame(), PRE)
    return conn


def cards(conn, games, *, now=PRE, **kwargs):
    params = dict(tables={}, sources={}, pick_totals={}, player_rankings={})
    return today_games(conn, now, fixtures=games, **(params | kwargs)).to_dict("records")


def test_complete_games_each_have_three_markets_with_exact_splits_experts_and_rankings(tmp_path):
    conn = connection(tmp_path)
    game = fixture(10)
    quotes = [{"label": "BOS", "picks_pct": 75}, {"label": "NYK", "picks_pct": 25}]
    quote = {"source_label": "Covers", "market": "spread", "captured_at": PRE, "sides": quotes, "sample_type": "community"}
    conn.executemany("INSERT INTO public_splits VALUES (?, 'spread',?,?,NULL,?,?,?)",
                     [(10, "away", 3, 65, 29, PRE), (10, "home", -3, 35, 71, PRE)])
    split_sources = {"covers": {(game["schedule_id"], "spread"): quote},
                     "yahoo": {(10, "total"): {"captured_at": LIVE, "sides": []}}}
    top10 = {10: [{"rank": 2, "category": "Assists", "player": "Example", "value": "10", "captured_at": PRE}]}
    totals = {(10, "spread", "home"): {"count": 4, "units": 3.5, "missing": 1}}
    result, empty = cards(conn, [game, fixture(11)], sources=split_sources, pick_totals=totals, player_rankings=top10)
    assert result["player_rankings"] == top10[10]
    assert result["player_rankings_checked_at"] == PRE
    spread, total, ml = result["markets"]
    assert spread["issued"] is None
    assert spread["experts"] == [{"side": "away", "count": 0, "units": 0.0, "missing": 0},
                                 {"side": "home", "count": 4, "units": 3.5, "missing": 1}]
    assert spread["splits"]["covers"] == quote
    assert spread["splits"]["action_network"]["sides"][0]["money_pct"] == 29
    assert not total["splits"] and not ml["splits"]
    assert [m["market"] for m in empty["markets"]] == ["spread", "total", "ml"]
    assert all(not m["splits"] and not m["issued"] for m in empty["markets"])


def test_top10_watch_counts_players_once_and_uses_pregame_spread_tickets_without_experts(tmp_path):
    conn = connection(tmp_path)
    game = fixture(10)

    def split(away, stamp=PRE):
        return {"captured_at": stamp, "sides": [{"tickets_pct": away, "money_pct": 30},
                                                {"tickets_pct": 100 - away, "money_pct": 70}]}

    sources = {"draftkings": {(10, "spread"): split(55), (10, "total"): split(95)},
               "yahoo": {(game["schedule_id"], "spread"): split(65)},
               "fox": {(10, "spread"): split(20)}}
    leader = {"side": "home", "rank": 10, "player": "A", "value": 12, "captured_at": PRE}
    ranks = [leader, leader | {"rank": 2}, leader | {"rank": 11, "player": "B"}]

    def watch():
        row, = cards(conn, [game], sources=sources, player_rankings={10: ranks})
        assert row["markets"][0]["issued"] is None
        return row["top10_watch"], row["top10_public_side"]

    assert watch() == ("home", "away")
    ranks.append(leader | {"side": "away", "player": "C"})
    assert watch() == (None, None)
    ranks.append(leader | {"side": "away", "player": "D"})
    assert watch() == ("away", "away")
    sources["draftkings"][10, "spread"] = split(54.99)
    assert watch() == (None, None)
    sources["draftkings"][10, "spread"] = split(40)
    assert watch() == (None, None)
    sources["yahoo"][game["schedule_id"], "spread"] = split(90, START)
    assert watch() == ("away", "home")
    ranks.pop()
    ranks.pop()
    assert watch() == ("home", "home")
    sources.pop("draftkings")
    assert watch() == (None, None)


def test_midgame_keeps_pregame_book_quotes_and_recorded_issuance(tmp_path):
    conn = connection(tmp_path)
    events = [fixture(10, status="live"), fixture(11, status="final")]
    conn.execute("INSERT INTO games(id,league,start_time) VALUES (10,'nba',?)", (START,))
    conn.executemany("INSERT INTO line_snapshots(game_id,market,side,line,odds,source,captured_at) "
                     "VALUES(10,'spread','away',?,-110,?,?)",
                     [(3.5, "WagerHub", PRE), (4, "ESPN", "2026-12-08T23:10:00Z"),
                      (15, "WagerHub", START)])
    conn.execute("INSERT INTO game_context(game_id,away_qb,updated_at) VALUES(10,'Late update',?)", (LIVE,))
    conn.execute("INSERT INTO game_context(game_id,away_rest_days,updated_at,away_key_injuries,technique_json) "
                 "VALUES(?,7,?,?,?)", (events[0]["schedule_id"], PRE, '["Injury"]', '[{"team":"BOS"}]'))
    # With no real pregame lock, a retrospectively calculated method pick must not become an issued play.
    method = pd.DataFrame([{"game_id": 11, "market": "ml", "bet_side": "away", "pick": "BOS", "stake_u": 1}])
    archived = {"game_id": 10, "market": "spread", "action": "bet", "bet_side": "away", "pick": "BOS +3", "stake_u": 1}
    snapshots = pd.DataFrame([{"game_id": 10, "market": "spread", "start_time": START, "captured_at": PRE,
                               "capture_phase": "pregame", "snapshot_json": json.dumps({"decisions": [archived]})},
                              {"game_id": 11, "market": "ml", "start_time": START, "captured_at": LIVE,
                               "capture_phase": "late_archive", "snapshot_json": json.dumps({"decisions": [archived]})}])
    result, final = cards(conn, events, now=LIVE, tables={"Decision_Method": method, "Pregame_Snapshots": snapshots})
    assert result["technique"] == [{"team": "BOS"}]
    assert result["context"]["away_qb"] is None and result["context"]["away_key_injuries"] == ["Injury"]
    assert result["markets"][0]["lines"] == [{"side": "away", "line": 3.5, "odds": -110, "source": "WagerHub", "captured_at": PRE}]
    assert result["markets"][0]["issued"] == archived
    assert final["state"] == "final"
    assert final["markets"][2]["issued"] is None


def test_top_ten_snapshot_survives_refresh_and_fixture_reconciliation(tmp_path):
    conn = connection(tmp_path)
    game = fixture(10)
    conn.execute("INSERT INTO player_rankings_refresh VALUES ('nba',?)", (PRE,))
    conn.execute("INSERT INTO player_rankings VALUES ('nba','BOS','Boston Celtics','Player','1','pointsPerGame',"
                 "'Points',3,'29.2','2026-27',?)", (PRE,))
    player_rankings.capture_game_rankings(conn, [game], PRE)
    conn.execute("DELETE FROM player_rankings")
    conn.execute("UPDATE player_rankings_refresh SET captured_at=?", (LIVE,))
    player_rankings.capture_game_rankings(conn, [game], LIVE)
    result, = cards(conn, [fixture(24, schedule_id=game["schedule_id"], away_abbr="BOSX", status="live")], now=LIVE)
    assert result["player_rankings_checked_at"] == PRE
    assert result["player_rankings"][0]["player"] == "Player"
    assert result["player_rankings"][0]["rank"] == 3
    assert result["player_rankings"][0]["team"] == "BOSX"


def test_actual_schedule_only_price_and_no_mixed_observations(tmp_path):
    conn = connection(tmp_path)
    game = fixture(9, pregame_lines=[{"market": "ml", "side": "away", "line": None, "odds": 122}],
                   line_provider="DraftKings", line_captured_at=PRE)
    conn.executemany("INSERT INTO public_splits VALUES (?, 'ml', ?,NULL,NULL,?,?,?)",
                     [(9, "away", 60, 40, PRE), (9, "home", 40, 60, LIVE)])
    row, = cards(conn, [game], now=LIVE)
    ml = row["markets"][2]
    assert ml["lines"] == [{"side": "away", "line": None, "odds": 122, "source": "ESPN · DraftKings", "captured_at": PRE}]
    assert not ml["splits"] and not ml["issued"]


def test_book_scan_finishing_after_run_start_uses_its_own_cutoff(tmp_path):
    conn = connection(tmp_path)
    after_start = "2026-12-08T23:00:04Z"
    quote = {"market": "ml", "captured_at": after_start,
             "sides": [{"label": "BOS", "money_pct": 60}, {"label": "NYK", "money_pct": 40}]}
    sources = {"draftkings": {(9, "ml"): quote}, "unknown": {(9, "ml"): quote},
               "covers": {(9, "ml"): quote | {"captured_at": START}}}
    row, = cards(conn, [fixture(9)], sources=sources, source_as_of={"draftkings": after_start, "covers": LIVE})
    assert row["markets"][2]["splits"] == {"draftkings": quote}


def test_nonfinite_espn_stats_and_old_nested_values_do_not_break_site_json(tmp_path):
    conn = connection(tmp_path)
    comp = {"competitors": [{"homeAway": "away", "team": {"abbreviation": "BOS", "id": "1"}}]}
    out = game_context.parse_technique({
        "header": {"competitions": [comp]}, "predictor": {"awayTeam": {"id": "1", "gameProjection": "NaN"}},
        "boxscore": {"teams": [{"team": {"id": "1"}, "statistics": [
            {"name": "points", "displayValue": "Infinity"}, {"name": "assists", "displayValue": "32.5"}]}]},
    }, "BOS@NYK")
    assert out[0]["espn_win_pct"] is None and out[0]["per_game"] == {"points": None, "assists": 32.5}
    conn.execute("INSERT INTO game_context(game_id,updated_at,technique_json) VALUES(9,?,?)",
                 (PRE, '[{"espn_win_pct":NaN,"per_game":{"points":1e999}}]'))
    conn.execute("INSERT INTO game_player_rankings VALUES(9,?,?)", (PRE, json.dumps([
        {"team": "BOS", "rank": float("inf"), "value": 20, "captured_at": PRE},
        {"team": "BOS", "rank": 2, "value": float("-inf"), "captured_at": PRE}])))
    row, = cards(conn, [fixture(9)])
    assert row["technique"][0] == {"espn_win_pct": None, "per_game": {"points": None}}
    assert row["player_rankings"] == []
    json.dumps(row, allow_nan=False)


def test_rank_first_read_uses_receipt_time_stays_frozen_and_replays_as_of(tmp_path, monkeypatch):
    from datetime import datetime
    conn = connection(tmp_path)
    game = fixture(9)
    captured = "2026-12-08T23:05:00.000Z"
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(captured).astimezone(tz)

    class Response:
        status_code = 200
        def json(self):
            base = {"athlete": {"id": 1, "displayName": "Player"}, "team": {"displayName": "Boston Celtics", "abbreviation": "BOS"}}
            return {"requestedSeason": {"displayName": "2026"}, "leaders": {"categories": [
                {"name": "pointsPerGame", "leaders": [base | {"displayValue": 0, "value": 0},
                    base | {"displayValue": "Infinity", "value": 15}]}]}}

    monkeypatch.setattr(player_rankings, "datetime", Clock)
    monkeypatch.setattr(player_rankings.requests, "get", lambda *a, **kw: Response())
    assert player_rankings.collect_player_rankings(conn, "nba", PRE, get=player_rankings.requests.get) == 1
    player_rankings.capture_game_rankings(conn, [game], captured)
    player_rankings.capture_game_rankings(conn, [game], "2026-12-08T23:25:00Z")
    checked = conn.execute("SELECT captured_at FROM game_player_rankings").fetchone()[0]
    assert checked == captured
    assert cards(conn, [game])[0]["player_rankings"] == []
    ranks = cards(conn, [game], rankings_as_of=captured)[0]["player_rankings"]
    assert len(ranks) == 1 and ranks[0]["captured_at"] == captured and ranks[0]["value"] == "0"
    stale_game = fixture(9, start_time="2026-12-09T04:30:00Z")
    assert cards(conn, [stale_game], now="2026-12-09T02:00:00Z")[0]["player_rankings_checked_at"] is None
    assert not cards(conn, [fixture(9, start_time=captured)], rankings_as_of=captured)[0]["player_rankings"]
