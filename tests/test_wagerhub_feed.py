import json

from actions_tracker import alerts, db
from actions_tracker.analysis.second_half import sync_second_half_decisions
from actions_tracker.wagerhub_feed import PERIOD_LOCK_SCHEMA, apply_period_lines, apply_scores, load_events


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
    conn.execute("INSERT INTO second_half_snapshots (game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, second_spread_home, second_total, first_source, second_source) VALUES (1,'ncaaf','401',?,0,21,10.5,-10.5,18.5,"
                 "6.5,-6.5,17.5,'BetMGM','ESPN')", ("2026-11-28T00:06:00Z",))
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
    assert (saved["second_spread_source"], saved["second_total_source"]) == ("WagerHub", "WagerHub")
    assert (saved["second_spread_away"], saved["second_spread_home"], saved["second_total"], saved["second_source"]) == (7.5, -7.5, 18.5, "WagerHub")
    assert [tuple(row) for row in conn.execute("SELECT market,line FROM second_half_line_history ORDER BY market")] == [("spread", 7.5), ("total", 18.5)]

    # A new scrape timestamp with identical prices is a heartbeat, not a line move.
    (private / "wagerhub_period_lines.json").write_text(json.dumps({"updated_at": "2026-11-28T00:06:30Z",
                                                                     "records": rows}), "utf-8")
    conn.execute("UPDATE second_half_snapshots SET captured_at='2026-11-28T00:07:00Z' WHERE game_id=1")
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
    conn.execute("INSERT INTO second_half_snapshots (game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, second_spread_home, second_total, first_source, second_source) VALUES (1,'ncaaf','401',?,0,21,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)",
                 ("2026-11-28T00:06:00Z",))
    private = tmp_path / "data/private"; private.mkdir(parents=True)
    record = {"period": "2H", "market": "spread", "matchup": "OSU @ MICH", "selection": "OSU", "line": "-7.5"}
    (private / "wagerhub_period_lines.json").write_text(json.dumps({"updated_at": "2026-11-28T00:05:00Z", "records": [record]}), "utf-8")
    assert apply_period_lines(conn, tmp_path, "2026-11-28T00:06:00Z")["matched"] == 0
    assert apply_period_lines(conn, tmp_path, "2026-11-28T00:14:00Z")["available"] == 0


def test_wagerhub_fills_a_late_second_market_without_moving_the_locked_line(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 1, "league": "ncaaf", "start_time": "2026-11-28T00:00:00Z",
                            "away_name": "Michigan", "home_name": "Ohio State",
                            "away_abbr": "MICH", "home_abbr": "OSU"}],
                    "2026-11-28T00:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute("INSERT INTO second_half_snapshots (game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, second_spread_home, second_total, first_source, second_source) VALUES (1,'ncaaf','401',?,0,21,10.5,-10.5,18.5,"
                 "7.5,-7.5,NULL,'BetMGM','WagerHub')", ("2026-11-28T00:06:00Z",))
    conn.execute(PERIOD_LOCK_SCHEMA)
    conn.execute("INSERT INTO second_half_source_locks VALUES (1,'spread','WagerHub','2026-11-28T00:05:00Z')")
    conn.commit()
    assert sync_second_half_decisions(conn, "2026-11-28T00:06:00Z") == 1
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


def test_wagerhub_locks_spread_and_total_independently_when_they_arrive_apart(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 2, "league": "ncaaf", "away_abbr": "MICH", "home_abbr": "OSU"}],
                    "2026-11-28T00:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute("INSERT INTO second_half_snapshots (game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, second_spread_home, second_total, first_source, second_source) VALUES (2,'ncaaf','402',?,0,21,10.5,-10.5,18.5,"
                 "6.5,-6.5,17.5,'BetMGM','ESPN')", ("2026-11-28T00:06:00Z",))
    private = tmp_path / "data/private"
    private.mkdir(parents=True)
    # A home-only quote still establishes the WagerHub spread market source.
    first = [
        {"period": "2H", "market": "spread", "matchup": "MICH @ OSU", "selection": "OSU", "line": "-7.5"},
    ]
    (private / "wagerhub_period_lines.json").write_text(json.dumps({
        "updated_at": "2026-11-28T00:05:00Z", "records": first}), "utf-8")
    assert apply_period_lines(conn, tmp_path, "2026-11-28T00:06:00Z")["updated"] == 1
    saved = conn.execute(
        "SELECT second_spread_away,second_spread_home,second_total,second_source "
        "FROM second_half_snapshots WHERE game_id=2").fetchone()
    assert tuple(saved) == (None, -7.5, 17.5, "WagerHub + ESPN")
    sources = conn.execute("SELECT second_spread_source,second_total_source FROM second_half_snapshots WHERE game_id=2").fetchone()
    assert tuple(sources) == ("WagerHub", None)

    second = [
        {"period": "2H", "market": "spread", "matchup": "MICH @ OSU", "selection": "MICH", "line": "+8.5"},
        {"period": "2H", "market": "spread", "matchup": "MICH @ OSU", "selection": "OSU", "line": "-8.5"},
        {"period": "2H", "market": "total", "matchup": "MICH @ OSU", "selection": "Over", "line": "18.5"},
    ]
    (private / "wagerhub_period_lines.json").write_text(json.dumps({
        "updated_at": "2026-11-28T00:07:00Z", "records": second}), "utf-8")
    conn.execute("UPDATE second_half_snapshots SET captured_at='2026-11-28T00:08:00Z' WHERE game_id=2")
    assert apply_period_lines(conn, tmp_path, "2026-11-28T00:08:00Z")["updated"] == 1
    saved = conn.execute(
        "SELECT second_spread_away,second_spread_home,second_total,second_source "
        "FROM second_half_snapshots WHERE game_id=2").fetchone()
    assert tuple(saved) == (None, -7.5, 18.5, "WagerHub")
    sources = conn.execute("SELECT second_spread_source,second_total_source FROM second_half_snapshots WHERE game_id=2").fetchone()
    assert tuple(sources) == ("WagerHub", "WagerHub")


def test_legacy_wagerhub_spread_does_not_mislabel_a_later_espn_total_as_locked(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 3, "league": "ncaaf", "start_time": "2026-11-28T00:00:00Z",
                            "away_name": "Michigan", "home_name": "Ohio State",
                            "away_abbr": "MICH", "home_abbr": "OSU"}],
                    "2026-11-28T00:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute(live.LINE_HISTORY_SCHEMA)
    # Before per-market source locks existed, WagerHub supplied spread and created a decision.
    conn.execute("INSERT INTO second_half_snapshots (game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, second_spread_home, second_total, first_source, second_source) VALUES (3,'ncaaf','403',?,0,21,10.5,-10.5,18.5,"
                 "7.5,-7.5,NULL,'BetMGM','WagerHub')", ("2026-11-28T00:05:00Z",))
    conn.execute("INSERT INTO second_half_line_history VALUES (3,'spread',7.5,'2026-11-28T00:05:00Z')")
    conn.commit()
    assert sync_second_half_decisions(conn, "2026-11-28T00:05:00Z") == 1
    assert tuple(conn.execute(
        "SELECT market,line,second_source FROM second_half_decisions WHERE game_id=3").fetchone()) == \
           ("spread", 7.5, "Không rõ nguồn")

    # ESPN then filled the missing total at 00:07. COALESCE preserved the older row-level WagerHub label,
    # but that label alone is not evidence that the total came from WagerHub.
    conn.execute("UPDATE second_half_snapshots SET captured_at='2026-11-28T00:08:00Z',second_total=17.5 "
                 "WHERE game_id=3")
    conn.execute("INSERT INTO second_half_line_history VALUES (3,'total',17.5,'2026-11-28T00:07:00Z')")
    conn.commit()
    assert sync_second_half_decisions(conn, "2026-11-28T00:08:00Z") == 1
    # The old shared WagerHub label is ambiguous for both markets, so neither is attributed without proof.
    assert [(row["market"], row["line"], row["second_source"]) for row in conn.execute(
        "SELECT market,line,second_source FROM second_half_decisions WHERE game_id=3 ORDER BY market")] == [
            ("spread", 7.5, "Không rõ nguồn"), ("total", 17.5, "Không rõ nguồn")]

    private = tmp_path / "data/private"
    private.mkdir(parents=True)
    rows = [
        {"period": "2H", "market": "spread", "matchup": "MICH @ OSU", "selection": "MICH", "line": "+8.5"},
        {"period": "2H", "market": "spread", "matchup": "MICH @ OSU", "selection": "OSU", "line": "-8.5"},
        {"period": "2H", "market": "total", "matchup": "MICH @ OSU", "selection": "Over", "line": "18.5"},
    ]
    (private / "wagerhub_period_lines.json").write_text(json.dumps({
        "updated_at": "2026-11-28T00:07:30Z", "records": rows}), "utf-8")

    assert apply_period_lines(conn, tmp_path, "2026-11-28T00:08:00Z")["updated"] == 1
    saved = conn.execute(
        "SELECT second_spread_away,second_spread_home,second_total,second_source "
        "FROM second_half_snapshots WHERE game_id=3").fetchone()
    locks = [tuple(row) for row in conn.execute(
        "SELECT market,locked_at FROM second_half_source_locks WHERE game_id=3 ORDER BY market")]
    assert tuple(saved) == (8.5, -8.5, 18.5, "WagerHub")
    assert locks == [("spread", "2026-11-28T00:07:30Z"), ("total", "2026-11-28T00:07:30Z")]


def test_wagerhub_replaces_an_unalerted_espn_decision_and_can_fill_a_second_market(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 9, "league": "nfl", "start_time": "2026-11-29T21:00:00Z",
                            "away_name": "New York Jets", "home_name": "Los Angeles Chargers",
                            "away_abbr": "NYJ", "home_abbr": "LAC"}], "2026-11-29T22:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute("INSERT INTO second_half_snapshots (game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, second_spread_home, second_total, first_source, second_source) VALUES (9,'nfl','409',?,3,10,0.5,-0.5,22.5,"
                 "3.5,-3.5,NULL,'ESPN','ESPN')", ("2026-11-29T22:04:00Z",))
    conn.commit()
    assert sync_second_half_decisions(conn, "2026-11-29T22:04:00Z") == 1
    fallback = dict(conn.execute(
        "SELECT * FROM second_half_decisions WHERE game_id=9 AND market='spread'").fetchone())
    assert (fallback["action"], fallback["stake_u"], fallback["line"], fallback["second_source"]) == \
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
    conn.execute("UPDATE second_half_snapshots SET captured_at='2026-11-29T22:06:00Z' WHERE game_id=9")
    assert apply_period_lines(conn, tmp_path, "2026-11-29T22:06:00Z")["updated"] == 1

    saved = conn.execute(
        "SELECT second_spread_away,second_spread_home,second_total,second_source "
        "FROM second_half_snapshots WHERE game_id=9").fetchone()
    assert tuple(saved) == (4.5, -4.5, 21.5, "WagerHub")
    after_feed = dict(conn.execute(
        "SELECT * FROM second_half_decisions WHERE game_id=9 AND market='spread'").fetchone())
    # The ESPN row was only a fallback and was never sent to the owner.  Once the exact private board
    # appears, the decision that will be displayed/alerted must use that WagerHub line and source.
    assert (after_feed["action"], after_feed["stake_u"], after_feed["line"],
            after_feed["second_source"]) == ("bet", 0.5, 4.5, "WagerHub")
    assert [(r["market"], r["line"]) for r in conn.execute(
        "SELECT market,line FROM second_half_line_history WHERE game_id=9 ORDER BY market")] == \
           [("spread", 4.5), ("total", 21.5)]

    assert sync_second_half_decisions(conn, "2026-11-29T22:06:00Z") == 1
    decisions = {r["market"]: dict(r) for r in conn.execute(
        "SELECT * FROM second_half_decisions WHERE game_id=9 ORDER BY market")}
    assert decisions["spread"] == after_feed
    assert (decisions["total"]["action"], decisions["total"]["stake_u"], decisions["total"]["line"],
            decisions["total"]["second_source"]) == ("track", 0.0, 21.5, "WagerHub")


def test_wagerhub_updates_the_board_but_never_rewrites_an_already_alerted_bet(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 9, "league": "nfl", "start_time": "2026-11-29T21:00:00Z",
                            "away_name": "New York Jets", "home_name": "Los Angeles Chargers",
                            "away_abbr": "NYJ", "home_abbr": "LAC"}], "2026-11-29T22:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute("INSERT INTO second_half_snapshots (game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, second_spread_home, second_total, first_source, second_source) VALUES (9,'nfl','409',?,3,10,0.5,-0.5,22.5,"
                 "3.5,-3.5,NULL,'ESPN','ESPN')", ("2026-11-29T22:04:00Z",))
    conn.commit()
    assert sync_second_half_decisions(conn, "2026-11-29T22:04:00Z") == 1
    announced = dict(conn.execute(
        "SELECT * FROM second_half_decisions WHERE game_id=9 AND market='spread'").fetchone())
    conn.execute("CREATE TABLE second_half_alerts(game_id INTEGER, market TEXT, sent_at TEXT, "
                 "PRIMARY KEY(game_id, market))")
    conn.execute("INSERT INTO second_half_alerts VALUES (9,'spread','2026-11-29T22:04:00Z')")
    conn.commit()

    private = tmp_path / "data/private"
    private.mkdir(parents=True)
    rows = [
        {"period": "2H", "market": "spread", "matchup": "NYJ @ LAC", "selection": "NYJ", "line": "+4.5"},
        {"period": "2H", "market": "spread", "matchup": "NYJ @ LAC", "selection": "LAC", "line": "-4.5"},
    ]
    (private / "wagerhub_period_lines.json").write_text(json.dumps({
        "updated_at": "2026-11-29T22:05:00Z", "records": rows}), "utf-8")
    conn.execute("UPDATE second_half_snapshots SET captured_at='2026-11-29T22:06:00Z' WHERE game_id=9")
    assert apply_period_lines(conn, tmp_path, "2026-11-29T22:06:00Z")["updated"] == 1

    # The current board must become WagerHub so the live card cannot keep advertising the ESPN fallback.
    saved = conn.execute(
        "SELECT second_spread_away,second_spread_home,second_source FROM second_half_snapshots WHERE game_id=9"
    ).fetchone()
    assert tuple(saved) == (4.5, -4.5, "WagerHub")
    # But an alert may already have caused a real bet.  Preserve that exact announced line in the forward
    # record; the new WagerHub number remains available as board/history evidence and a line-move alert.
    after = dict(conn.execute(
        "SELECT * FROM second_half_decisions WHERE game_id=9 AND market='spread'").fetchone())
    assert after == announced
    assert [(r["market"], r["line"]) for r in conn.execute(
        "SELECT market,line FROM second_half_line_history WHERE game_id=9 ORDER BY market")] == [("spread", 4.5)]

    sent = []

    class Response:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {}

    def post(_url, **kwargs):
        sent.append(kwargs["data"]["text"])
        return Response()

    assert alerts.notify_line_changes(conn, "2026-11-29T22:06:00Z", ("tok", "chat"), post=post) == 1
    assert "Nguồn hiện tại: <b>WagerHub</b>" in sent[0]


def test_stale_wagerhub_2h_board_cannot_create_a_decision_after_game_reaches_third_quarter(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 12, "league": "nfl", "start_time": "2026-11-29T21:00:00Z",
                            "away_name": "New York Jets", "home_name": "Los Angeles Chargers",
                            "away_abbr": "NYJ", "home_abbr": "LAC"}], "2026-11-29T22:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute("INSERT INTO second_half_snapshots (game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, second_spread_home, second_total, first_source, second_source) VALUES (12,'nfl','412',?,3,10,0.5,-0.5,NULL,"
                 "NULL,NULL,NULL,'ESPN',NULL)", ("2026-11-29T22:04:00Z",))
    conn.execute("CREATE TABLE live_scores(game_id INTEGER PRIMARY KEY, away_score INTEGER, home_score INTEGER, "
                 "state TEXT, detail TEXT, updated_at TEXT, source TEXT)")
    conn.execute("INSERT INTO live_scores VALUES (12,3,17,'in','12:31 - 3rd',?,'ESPN')",
                 ("2026-11-29T22:08:00Z",))
    conn.commit()

    private = tmp_path / "data/private"
    private.mkdir(parents=True)
    rows = [
        {"period": "2H", "phase": "halftime", "market": "spread", "matchup": "NYJ @ LAC",
         "selection": "NYJ", "line": "+4.5"},
        {"period": "2H", "phase": "halftime", "market": "spread", "matchup": "NYJ @ LAC",
         "selection": "LAC", "line": "-4.5"},
    ]
    (private / "wagerhub_period_lines.json").write_text(json.dumps({
        "updated_at": "2026-11-29T22:07:30Z", "records": rows}), "utf-8")

    assert apply_period_lines(conn, tmp_path, "2026-11-29T22:08:00Z") == {
        "available": 2, "matched": 0, "updated": 0}
    assert sync_second_half_decisions(conn, "2026-11-29T22:08:00Z") == 0
    saved = conn.execute(
        "SELECT captured_at,second_spread_away,second_source FROM second_half_snapshots WHERE game_id=12"
    ).fetchone()
    assert tuple(saved) == ("2026-11-29T22:04:00Z", None, None)
    assert alerts.due_second_half(conn, "2026-11-29T22:08:00Z") == []


def test_first_exact_wagerhub_line_stays_locked_even_when_telegram_is_disabled(tmp_path):
    conn = db.connect(tmp_path / "data/actions.db")
    db.upsert_games(conn, [{"id": 13, "league": "nfl", "start_time": "2026-11-29T21:00:00Z",
                            "away_name": "New York Jets", "home_name": "Los Angeles Chargers",
                            "away_abbr": "NYJ", "home_abbr": "LAC"}], "2026-11-29T22:00:00Z")
    from actions_tracker import live
    live._ensure_half_schemas(conn)
    conn.execute("INSERT INTO second_half_snapshots (game_id, league, espn_event_id, captured_at, away_score_1h, home_score_1h, first_spread_away, first_spread_home, first_total, second_spread_away, second_spread_home, second_total, first_source, second_source) VALUES (13,'nfl','413',?,3,10,0.5,-0.5,NULL,"
                 "3.5,-3.5,NULL,'ESPN','ESPN')", ("2026-11-29T22:06:00Z",))
    conn.commit()
    assert sync_second_half_decisions(conn, "2026-11-29T22:06:00Z") == 1

    private = tmp_path / "data/private"
    private.mkdir(parents=True)
    first = [
        {"period": "2H", "phase": "halftime", "market": "spread", "matchup": "NYJ @ LAC",
         "selection": "NYJ", "line": "+4.5"},
        {"period": "2H", "phase": "halftime", "market": "spread", "matchup": "NYJ @ LAC",
         "selection": "LAC", "line": "-4.5"},
    ]
    (private / "wagerhub_period_lines.json").write_text(json.dumps({
        "updated_at": "2026-11-29T22:05:30Z", "records": first}), "utf-8")
    assert apply_period_lines(conn, tmp_path, "2026-11-29T22:06:00Z")["updated"] == 1

    # A later quote is still useful line-history evidence, but the first exact WagerHub quote was already
    # actionable on the board. It is the source lock even when Telegram credentials were absent or delivery
    # failed; Telegram delivery only freezes a fallback that was announced before WagerHub arrived.
    conn.execute("UPDATE second_half_snapshots SET captured_at='2026-11-29T22:08:00Z' WHERE game_id=13")
    moved = [
        {"period": "2H", "phase": "halftime", "market": "spread", "matchup": "NYJ @ LAC",
         "selection": "NYJ", "line": "+5.5"},
        {"period": "2H", "phase": "halftime", "market": "spread", "matchup": "NYJ @ LAC",
         "selection": "LAC", "line": "-5.5"},
    ]
    (private / "wagerhub_period_lines.json").write_text(json.dumps({
        "updated_at": "2026-11-29T22:07:30Z", "records": moved}), "utf-8")
    assert apply_period_lines(conn, tmp_path, "2026-11-29T22:08:00Z")["updated"] == 0

    board = conn.execute(
        "SELECT second_spread_away,second_spread_home,second_source FROM second_half_snapshots WHERE game_id=13"
    ).fetchone()
    decision = conn.execute(
        "SELECT line,second_source FROM second_half_decisions WHERE game_id=13 AND market='spread'"
    ).fetchone()
    history = [tuple(row) for row in conn.execute(
        "SELECT line,seen_at FROM second_half_line_history WHERE game_id=13 ORDER BY seen_at")]
    assert tuple(board) == (4.5, -4.5, "WagerHub")
    assert tuple(decision) == (4.5, "WagerHub")
    assert history == [(4.5, "2026-11-29T22:05:30Z"), (5.5, "2026-11-29T22:07:30Z")]
