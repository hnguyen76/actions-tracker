from copy import deepcopy
from urllib.parse import parse_qs, urlparse

from actions_tracker import daily_schedule, db


NOW = "2026-12-08T19:00:00.000Z"
START = "2026-12-09T02:30:00Z"


def event(event_id="401", start=START, state="pre", name="STATUS_SCHEDULED"):
    return {"id": event_id, "date": start,
            "status": {"type": {"state": state, "name": name, "shortDetail": name}},
            "competitions": [{"venue": {"fullName": "FedExForum"}, "neutralSite": False,
                              "competitors": [{"homeAway": side, "score": "7", "team": {
                                  "displayName": team, "abbreviation": abbr},
                                  "records": [{"type": "total", "summary": "9-5"}]}
                                  for side, team, abbr in (("home", "Memphis Grizzlies", "MEM"),
                                                           ("away", "San Antonio Spurs", "SA"))],
                              "odds": [{"provider": {"name": "Test Book"}, "overUnder": 220}]}]}


def board(events, day="20261208", failures=()):
    def get(url, **kwargs):
        class Response:
            status_code = 503 if any(word in url for word in failures) else 200

            def json(self):
                query = parse_qs(urlparse(url).query)
                return {"events": deepcopy(events if query.get("dates") == [day] else [])}
        return Response()
    return get


def test_zero_pick_fixture_reconciles_without_creating_experts_or_duplicating(tmp_path):
    conn = db.connect(tmp_path / "actions.db")
    daily_schedule.collect_daily_schedule(conn, "nba", NOW, get=board([event()]))
    fixture, = daily_schedule.today_games(conn, NOW)
    assert fixture["game_id"] == fixture["schedule_id"] > 401
    assert (fixture["et_date"], fixture["away_abbr"], fixture["home_score"]) == ("2026-12-08", "SAS", None)
    assert (fixture["venue"]["venue"], fixture["away_record"]) == ("FedExForum", "9-5")
    assert fixture["line_provider"] == "Test Book" and len(fixture["pregame_lines"]) == 2
    assert conn.execute("SELECT count(*) FROM games").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM picks").fetchone()[0] == 0

    db.upsert_games(conn, [{"id": 25, "league": "nba", "start_time": START, "home_abbr": "MEM",
                            "away_abbr": "SAS", "home_name": "Memphis Grizzlies", "away_name": "San Antonio Spurs"}], NOW)
    again, = daily_schedule.today_games(conn, NOW)
    assert again["game_id"] == 25 and again["schedule_id"] == fixture["schedule_id"]
    daily_schedule.collect_daily_schedule(conn, "nba", NOW, get=board([event()]))
    assert tuple(conn.execute("SELECT * FROM live_game_ids").fetchone()) == (25, "401")


def test_live_final_cancellation_and_offline_open_do_not_lose_schedule(tmp_path):
    conn = db.connect(tmp_path / "actions.db")
    data = [event()]
    daily_schedule.collect_daily_schedule(conn, "nba", NOW, get=board(data))
    live = event(state="in", name="STATUS_IN_PROGRESS")
    live["competitions"][0]["odds"][0]["overUnder"] = 208.5
    later = "2026-12-09T03:00:00.000Z"  # still the Dec 8 Eastern slate
    daily_schedule.collect_daily_schedule(conn, "nba", later, get=board([live]))
    g, = daily_schedule.today_games(conn, later)
    assert (g["status"], g["away_score"], g["pregame_lines"][0]["line"], g["line_captured_at"]) == ("live", 7, 220, NOW)

    end = [event(state="post", name="STATUS_FINAL"), event("402", state="post", name="STATUS_POSTPONED"),
           event("403", state="post", name="STATUS_CANCELED")]
    daily_schedule.collect_daily_schedule(conn, "nba", later, get=board(end))
    result = daily_schedule.collect_daily_schedule(conn, "nba", later, get=board([], failures=("scoreboard",)))
    assert result["feeds_ok"] == 0 and result["feeds_failed"] == 2
    games = {g["espn_event_id"]: g for g in daily_schedule.today_games(conn, later)}
    assert {k: v["status"] for k, v in games.items()} == {"401": "final", "402": "postponed", "403": "canceled"}
    assert games["403"]["away_score"] is None and games["402"]["pregame_lines"] == []


def test_verified_reschedule_replaces_old_date_and_keeps_identity(tmp_path):
    conn = db.connect(tmp_path / "actions.db")
    db.upsert_games(conn, [{"id": 25, "league": "nba", "start_time": START, "home_name": "Memphis Grizzlies",
                            "away_name": "San Antonio Spurs"}], NOW)
    daily_schedule.collect_daily_schedule(conn, "nba", NOW, get=board([event()]))
    moved = event(start="2026-12-10T03:00:00Z")
    daily_schedule.collect_daily_schedule(conn, "nba", NOW, get=board([moved], day="20261209"))
    assert daily_schedule.today_games(conn, NOW) == []
    new, = daily_schedule.today_games(conn, "2026-12-09T20:00:00Z")
    assert new["game_id"] == 25 and new["start_time"] == "2026-12-10T03:00:00.000Z"


def test_all_ncaa_divisions_cache_independently_and_skip_other_local_dates(tmp_path):
    conn = db.connect(tmp_path / "actions.db")
    calls = []
    def get(url, **kwargs):
        calls.append(url)
        own_id = "4" if "groups=35" in url else "2" if "groups=81" in url else "1"
        return board([event(own_id), event("2"), event("3", start="2026-12-09T05:00:00Z")])(url, **kwargs)
    daily_schedule.collect_daily_schedule(conn, "ncaaf", NOW, get=get)
    assert any("groups=80" in url for url in calls)
    assert any("groups=81" in url for url in calls)
    assert any("groups=35&limit=300" in url for url in calls)
    assert [g["espn_event_id"] for g in daily_schedule.today_games(conn, "2026-12-09T04:59:59Z")] == ["1", "2", "4"]
    assert [g["espn_event_id"] for g in daily_schedule.today_games(conn, "2026-12-09T05:00:00Z")] == ["3"]


def test_legacy_action_only_and_daylight_saving_boundary(tmp_path):
    conn = db.connect(tmp_path / "actions.db")
    for gid, (league, kickoff) in enumerate([("nfl", "2026-11-01T04:00:00Z"), ("nba", "2026-11-02T04:59:59Z"),
                                             ("ncaaf", "2026-11-02T05:00:00Z"), ("nhl", "2026-11-01T12:00:00Z")], 1):
        db.upsert_games(conn, [{"id": gid, "league": league, "start_time": kickoff}], NOW)
    games = daily_schedule.today_games(conn, "2026-11-01T12:00:00Z")
    assert [g["id"] for g in games] == [1, 2]
    assert all(not g["espn_event_id"] and not g["schedule_id"] for g in games)


def test_college_aliases_link_verified_full_pair_even_with_different_school_codes(tmp_path):
    conn = db.connect(tmp_path / "actions.db")
    fixture = event()
    fixture["competitions"][0]["competitors"][0]["team"].update(displayName="San José State Spartans", abbreviation="SJSU")
    fixture["competitions"][0]["competitors"][1]["team"].update(displayName="App State Mountaineers", abbreviation="APP")
    fixture.update(season={"year": 2026}, week={"number": 14})
    db.upsert_games(conn, [{"id": 24, "league": "ncaaf", "start_time": START,
                            "home_name": "San Jose State Spartans", "away_name": "Appalachian State Mountaineers"}], NOW)
    daily_schedule.collect_daily_schedule(conn, "ncaaf", NOW, get=board([fixture]))
    linked, = daily_schedule.today_games(conn, NOW)
    assert linked["game_id"] == 24 and (linked["season"], linked["week"]) == (2026, 14)


def test_full_college_saturday_enriches_all_games_once_with_bounded_requests(tmp_path):
    import threading
    import time

    from actions_tracker import game_context

    conn = db.connect(tmp_path / "busy.db")
    schedule = [event(str(n)) for n in range(1, 116)]
    summary = {"header": {"competitions": [{"competitors": [{
        "homeAway": "away", "team": {"id": "1", "abbreviation": "A"}},
        {"homeAway": "home", "team": {"id": "2", "abbreviation": "B"}}]}]}}
    lock = threading.Lock()
    active = peak = 0
    calls = []

    def get(url, **kwargs):
        if url != game_context.SUMMARY["ncaaf"]:
            return board(schedule)(url, **kwargs)
        nonlocal active, peak
        gid = kwargs["params"]["event"]
        with lock:
            active += 1
            peak = max(peak, active)
            calls.append((gid, kwargs["timeout"]))
        time.sleep(0.003)
        with lock:
            active -= 1

        class Response:
            status_code = 503 if gid == "115" else 200

            def json(self):
                return summary
        return Response()

    daily_schedule.collect_daily_schedule(conn, "ncaaf", NOW, get=get)
    assert len(daily_schedule.today_games(conn, NOW)) == 115
    assert conn.execute("SELECT count(*) FROM game_context").fetchone()[0] == 114
    assert len(calls) == len(set(calls)) == 115
    assert 1 < peak <= 4 and all(timeout <= 8 for _, timeout in calls)
    daily_schedule.collect_daily_schedule(conn, "ncaaf", NOW, get=get)
    assert len(calls) == 115
    daily_schedule.collect_daily_schedule(conn, "ncaaf", "2026-12-08T19:16:00Z", get=get)
    assert len(calls) == 116 and calls[-1][0] == "115"


def test_cold_slate_rotates_past_failed_sources_when_network_budget_runs_out(tmp_path, monkeypatch):
    from actions_tracker import game_context

    conn = db.connect(tmp_path / "budget.db")
    games = {n: {"event_id": str(n), "start_time": START} for n in range(21)}
    attempted = []
    monkeypatch.setattr(game_context, "SUMMARY_BUDGET_S", 7)
    monkeypatch.setattr(game_context, "MAX_WORKERS", 1)      # the fake clock counts requests: one at a time
    monkeypatch.setattr(game_context, "monotonic", lambda: len(attempted))

    class Unavailable:
        status_code = 503

    def get(url, **kwargs):
        attempted.append(kwargs["params"]["event"])
        return Unavailable()

    for minute in ("00", "15", "30"):
        game_context.store_context(conn, "ncaaf", games, f"2026-12-08T19:{minute}:00Z", get)
    assert set(attempted) == {str(n) for n in games}
    assert len(attempted) == 21


def test_dashboard_schedule_adds_the_next_days_cached_slate(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "actions.db")
    asked = {}
    monkeypatch.setattr(daily_schedule.game_context, "store_context",
                        lambda conn, league, games, now, get=None: asked.update(games))
    tomorrow = event("402", start="2026-12-10T00:30:00Z")

    def both(url, **kwargs):
        day = parse_qs(urlparse(url).query).get("dates")
        events = [event()] if day == ["20261208"] else [tomorrow] if day == ["20261209"] else []

        class Response:
            status_code = 200

            def json(self):
                return {"events": deepcopy(events)}
        return Response()
    daily_schedule.collect_daily_schedule(conn, "nba", NOW, get=both)
    assert [g["et_date"] for g in daily_schedule.today_games(conn, NOW)] == ["2026-12-08"]
    assert [g["et_date"] for g in daily_schedule.schedule_games(conn, NOW)] == ["2026-12-08", "2026-12-09"]
    # Both days get game context; tomorrow's is read less often.
    assert sorted(g["refresh_h"] for g in asked.values()) == [daily_schedule.game_context.REFRESH_H,
                                                             daily_schedule.NEXT_DAY_REFRESH_H]
