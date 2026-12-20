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
