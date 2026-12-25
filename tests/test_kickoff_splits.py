from actions_tracker import db, daily_schedule
from actions_tracker.draftkings_store import read_draftkings_splits
from actions_tracker.kickoff_splits import refresh_kickoff_splits
from tests.test_daily_schedule import board, event


def test_kickoff_scan_uses_entire_schedule_and_discards_in_play_observations(tmp_path):
    conn = db.connect(tmp_path / "actions.db")
    now = "2026-12-09T02:20:00Z"
    kickoff = "2026-12-09T02:30:00Z"
    earlier = "2026-12-09T02:19:00Z"
    f = event("401", kickoff)
    daily_schedule.collect_daily_schedule(conn, "nba", earlier, get=board([
        f, event("402", "2026-12-09T02:45:00Z"), event("403", now),
        event("404", kickoff, state="post", name="STATUS_CANCELED"),
    ]))
    assert not conn.execute("SELECT 1 FROM picks").fetchone()

    def draftkings(stamp, *, leagues):
        assert stamp == now
        assert leagues == ("nba",)
        common = {"league": "nba", "start_time": kickoff, "source_updated_at": earlier,
                  "away_abbr": "SAS", "home_abbr": "MEM", "market": "spread", "odds": -110}
        return [dict(common, side="away", line=4.5, tickets_pct=43, money_pct=55),
                dict(common, side="home", line=-4.5, tickets_pct=57, money_pct=45)]

    def boards(_conn, _path, _now, *, candidates, clock, count_confirmed):
        assert count_confirmed
        assert [game["espn_event_id"] for game in candidates["nba"]] == ["401"]
        assert clock()
        return 0

    def yahoo(*args, **kwargs):
        boards(*args, **kwargs)
        raise OSError("temporary unavailable")

    def scan(observed):
        return refresh_kickoff_splits(conn, tmp_path, ["nfl", "nba", "ncaaf"], now,
                                      clock=lambda: observed, draftkings_fetch=draftkings,
                                      yahoo_collect=yahoo, boards_collect=boards)

    assert scan("2026-12-09T02:21:00Z") == 1
    assert scan("2026-12-09T02:26:00Z") == 1  # same book quote confirmed five minutes later
    assert scan(kickoff) == 0
    rows = read_draftkings_splits(tmp_path)
    assert len(rows) == 2
    assert {row["game_id"] for row in rows} == {10000000401}
    assert {row["last_captured_at"] for row in rows} == {"2026-12-09T02:26:00Z"}

    outside_window = []

    def unexpected(*args, **kwargs):
        outside_window.append(args)
        return 0

    assert refresh_kickoff_splits(conn, tmp_path, ["nba"], "2026-12-09T02:09:00Z", draftkings_fetch=unexpected,
                                  yahoo_collect=unexpected, boards_collect=unexpected) == 0
    assert not outside_window
    conn.close()


def test_requested_nfl_scan_is_local_once_and_pregame_only(tmp_path, monkeypatch):
    from actions_tracker import kickoff_splits as ks
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr")
    rev = "0348c1c90d03fc1e7aa9966e96ac4bc35f8e9b07"
    monkeypatch.setattr(ks.subprocess, "check_output", lambda *a, **k: rev + " pull: Fast-forward")
    now = "2026-12-25T18:10:00Z"
    assert not ks._requested_nfl_games(ks.datetime.fromisoformat(now))
    monkeypatch.setattr(ks.subprocess, "check_output", lambda *a, **k: rev + " commit: data")
    assert not ks._requested_nfl_games(ks.datetime.fromisoformat("2026-12-25T19:00:00Z"))
    monkeypatch.setattr(ks, "upcoming_public_games", lambda *a: [
        dict(id=291055, start_time="2026-12-25T21:30:00Z"), dict(id=291056, start_time=now),
        dict(id=1234, start_time="2026-12-25T23:30:00Z")])
    seen = []
    for _ in range(2):
        ks.refresh_kickoff_splits(None, tmp_path, ["nfl"], now, draftkings_fetch=lambda *a, **k: [],
                                  yahoo_collect=lambda *a, **k: 0,
                                  boards_collect=lambda *a, **k: seen.extend(k["candidates"]["nfl"]) or 0)
    assert [g["id"] for g in seen] == [291055]
