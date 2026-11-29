import json

from actions_tracker import db
from actions_tracker.analysis.second_half import sync_second_half_decisions
from actions_tracker.wagerhub_feed import apply_period_lines, apply_scores, load_events


def _write(root, updated, records):
    path = root / "data/private"
    path.mkdir(parents=True)
    (path / "wagerhub_live.json").write_text(json.dumps({"updated_at": updated, "records": records}), "utf-8")


def test_only_fresh_at_matchups_are_loaded(tmp_path):
    _write(tmp_path, "2026-11-28T00:00:00Z", [
        {"Match": "LA Lakers @ Boston Celtics", "Score": "53-62", "Status": "3rd 8:21"},
        {"Match": "Denver vs Miami", "Score": "7-3"},
    ])
    rows = load_events(tmp_path, "2026-11-28T00:05:00Z")
    assert len(rows) == 1 and rows[0]["away_score"] == 53 and rows[0]["home_score"] == 62
    assert load_events(tmp_path, "2026-11-28T00:09:00Z") == []


def test_exact_wagerhub_score_overrides_espn_and_records_source(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 1, "league": "nba", "start_time": "2026-11-28T00:00:00Z",
                            "away_name": "LA Lakers", "home_name": "Boston Celtics",
                            "away_abbr": "LAL", "home_abbr": "BOS"}], "2026-11-28T00:00:00Z")
    conn.execute("CREATE TABLE live_scores(game_id INTEGER PRIMARY KEY, away_score INTEGER, home_score INTEGER, "
                 "state TEXT, detail TEXT, updated_at TEXT)")
    conn.execute("INSERT INTO live_scores VALUES (1, 50, 60, 'in', 'ESPN', '2026-11-28T00:04:00Z')")
    conn.commit()
    _write(tmp_path, "2026-11-28T00:05:00Z", [
        {"Match": "LA Lakers @ Boston Celtics", "Score": "53-62", "Status": "3rd 8:21"}])
    result = apply_scores(conn, tmp_path, "2026-11-28T00:06:00Z")
    row = conn.execute("SELECT away_score,home_score,source FROM live_scores WHERE game_id=1").fetchone()
    assert result["matched"] == 1
    assert tuple(row) == (53, 62, "WagerHub")


def test_ambiguous_or_reversed_match_never_overwrites(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 1, "league": "nba", "start_time": "2026-11-28T00:00:00Z",
                            "away_name": "LA Lakers", "home_name": "Boston Celtics"}],
                    "2026-11-28T00:00:00Z")
    _write(tmp_path, "2026-11-28T00:05:00Z", [
        {"Match": "Boston Celtics @ LA Lakers", "Score": "62-53", "Status": "3rd"}])
    assert apply_scores(conn, tmp_path, "2026-11-28T00:06:00Z")["matched"] == 0


def test_wagerhub_never_regresses_a_newer_live_score(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 1, "league": "ncaaf", "start_time": "2026-11-28T00:00:00Z",
                            "away_name": "Michigan", "home_name": "Ohio State"}], "2026-11-28T00:00:00Z")
    conn.execute("CREATE TABLE live_scores(game_id INTEGER PRIMARY KEY, away_score INTEGER, home_score INTEGER, "
                 "state TEXT, detail TEXT, updated_at TEXT, source TEXT)")
    conn.execute("INSERT INTO live_scores VALUES (1,7,28,'in','ESPN','2026-11-28T00:05:30Z','ESPN')")
    conn.commit()
    _write(tmp_path, "2026-11-28T00:05:00Z", [{"Match": "Michigan @ Ohio State", "Score": "0-21", "Status": "3rd"}])
    assert apply_scores(conn, tmp_path, "2026-11-28T00:06:00Z")["matched"] == 0
    assert tuple(conn.execute("SELECT away_score,home_score,source FROM live_scores").fetchone()) == (7, 28, "ESPN")


def test_fresh_wagerhub_2h_lines_replace_fallback_and_keep_history(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 1, "league": "ncaaf", "away_name": "Michigan Wolverines",
                            "home_name": "Ohio State Buckeyes", "away_abbr": "MICH", "home_abbr": "OSU"}],
                    "2026-11-28T00:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute("INSERT INTO second_half_snapshots VALUES (1,'ncaaf','401',?,0,21,10.5,-10.5,18.5,"
                 "6.5,-6.5,17.5,'BetMGM','ESPN')", ("2026-11-28T00:04:00Z",))
    private = tmp_path / "data/private"; private.mkdir(parents=True)
    rows = [
        {"period": "2H", "phase": "halftime", "market": "spread", "matchup": "MICH @ OSU",
         "selection": "MICH", "line": "+7.5", "odds": "-110"},
        {"period": "2H", "phase": "halftime", "market": "spread", "matchup": "MICH @ OSU",
         "selection": "OSU", "line": "-7.5", "odds": "-110"},
        {"period": "2H", "phase": "halftime", "market": "total", "matchup": "MICH @ OSU",
         "selection": "Over", "line": "18.5", "odds": "-105"},
    ]
    (private / "wagerhub_period_lines.json").write_text(json.dumps({"updated_at": "2026-11-28T00:05:00Z",
                                                                     "records": rows}), "utf-8")
    result = apply_period_lines(conn, tmp_path, "2026-11-28T00:06:00Z")
    saved = dict(conn.execute("SELECT * FROM second_half_snapshots WHERE game_id=1").fetchone())
    assert result == {"available": 3, "matched": 1, "updated": 1}
    assert (saved["second_spread_away"], saved["second_spread_home"], saved["second_total"], saved["second_source"]) == (7.5, -7.5, 18.5, "WagerHub")
    assert [tuple(row) for row in conn.execute("SELECT market,line FROM second_half_line_history ORDER BY market")] == [("spread", 7.5), ("total", 18.5)]

    # A new scrape timestamp with identical prices is a heartbeat, not a line move.
    (private / "wagerhub_period_lines.json").write_text(json.dumps({"updated_at": "2026-11-28T00:06:30Z",
                                                                     "records": rows}), "utf-8")
    assert apply_period_lines(conn, tmp_path, "2026-11-28T00:07:00Z")["updated"] == 0
    assert [tuple(row) for row in conn.execute(
        "SELECT market,line FROM second_half_line_history ORDER BY market,seen_at")] == \
           [("spread", 7.5), ("total", 18.5)]


def test_stale_or_reversed_wagerhub_2h_board_is_ignored(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 1, "league": "ncaaf", "away_abbr": "MICH", "home_abbr": "OSU"}],
                    "2026-11-28T00:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute("INSERT INTO second_half_snapshots VALUES (1,'ncaaf','401',?,0,21,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)",
                 ("2026-11-28T00:04:00Z",))
    private = tmp_path / "data/private"; private.mkdir(parents=True)
    record = {"period": "2H", "market": "spread", "matchup": "OSU @ MICH", "selection": "OSU", "line": "-7.5"}
    (private / "wagerhub_period_lines.json").write_text(json.dumps({"updated_at": "2026-11-28T00:05:00Z", "records": [record]}), "utf-8")
    assert apply_period_lines(conn, tmp_path, "2026-11-28T00:06:00Z")["matched"] == 0
    assert apply_period_lines(conn, tmp_path, "2026-11-28T00:14:00Z")["available"] == 0


def test_wagerhub_fills_a_late_second_market_without_moving_the_locked_line(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 1, "league": "ncaaf", "away_abbr": "MICH", "home_abbr": "OSU"}],
                    "2026-11-28T00:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute("INSERT INTO second_half_snapshots VALUES (1,'ncaaf','401',?,0,21,10.5,-10.5,18.5,"
                 "7.5,-7.5,NULL,'BetMGM','WagerHub')", ("2026-11-28T00:04:00Z",))
    private = tmp_path / "data/private"; private.mkdir(parents=True)
    rows = [
        {"period": "2H", "market": "spread", "matchup": "MICH @ OSU", "selection": "MICH", "line": "+6.5"},
        {"period": "2H", "market": "spread", "matchup": "MICH @ OSU", "selection": "OSU", "line": "-6.5"},
        {"period": "2H", "market": "total", "matchup": "MICH @ OSU", "selection": "Over", "line": "18.5"},
    ]
    (private / "wagerhub_period_lines.json").write_text(json.dumps({"updated_at": "2026-11-28T00:05:00Z", "records": rows}), "utf-8")
    assert apply_period_lines(conn, tmp_path, "2026-11-28T00:06:00Z")["updated"] == 1
    saved = conn.execute("SELECT second_spread_away,second_spread_home,second_total FROM second_half_snapshots").fetchone()
    assert tuple(saved) == (7.5, -7.5, 18.5)


def test_wagerhub_never_replaces_a_decided_market_but_can_fill_an_undecided_one(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 9, "league": "nfl", "start_time": "2026-11-29T21:00:00Z",
                            "away_name": "New York Jets", "home_name": "Los Angeles Chargers",
                            "away_abbr": "NYJ", "home_abbr": "LAC"}], "2026-11-29T22:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute("INSERT INTO second_half_snapshots VALUES (9,'nfl','409',?,3,10,0.5,-0.5,22.5,"
                 "3.5,-3.5,NULL,'ESPN','ESPN')", ("2026-11-29T22:04:00Z",))
    conn.commit()
    assert sync_second_half_decisions(conn, "2026-11-29T22:04:00Z") == 1
    frozen = dict(conn.execute(
        "SELECT * FROM second_half_decisions WHERE game_id=9 AND market='spread'").fetchone())
    assert (frozen["action"], frozen["stake_u"], frozen["line"], frozen["second_source"]) == \
           ("bet", 0.5, 3.5, "ESPN")

    private = tmp_path / "data/private"
    private.mkdir(parents=True)
    rows = [
        {"period": "2H", "market": "spread", "matchup": "NYJ @ LAC", "selection": "NYJ", "line": "+4.5"},
        {"period": "2H", "market": "spread", "matchup": "NYJ @ LAC", "selection": "LAC", "line": "-4.5"},
        {"period": "2H", "market": "total", "matchup": "NYJ @ LAC", "selection": "Over", "line": "21.5"},
    ]
    (private / "wagerhub_period_lines.json").write_text(json.dumps({
        "updated_at": "2026-11-29T22:05:00Z", "records": rows}), "utf-8")
    assert apply_period_lines(conn, tmp_path, "2026-11-29T22:06:00Z")["updated"] == 1

    saved = conn.execute(
        "SELECT second_spread_away,second_spread_home,second_total,second_source "
        "FROM second_half_snapshots WHERE game_id=9").fetchone()
    assert tuple(saved) == (3.5, -3.5, 21.5, "WagerHub + ESPN")
    after_feed = dict(conn.execute(
        "SELECT * FROM second_half_decisions WHERE game_id=9 AND market='spread'").fetchone())
    assert after_feed == frozen
    assert [(r["market"], r["line"]) for r in conn.execute(
        "SELECT market,line FROM second_half_line_history WHERE game_id=9 ORDER BY market")] == \
           [("spread", 4.5), ("total", 21.5)]

    assert sync_second_half_decisions(conn, "2026-11-29T22:06:00Z") == 1
    decisions = {r["market"]: dict(r) for r in conn.execute(
        "SELECT * FROM second_half_decisions WHERE game_id=9 ORDER BY market")}
    assert decisions["spread"] == frozen
    assert (decisions["total"]["action"], decisions["total"]["stake_u"], decisions["total"]["line"],
            decisions["total"]["second_source"]) == ("track", 0.0, 21.5, "WagerHub + ESPN")
