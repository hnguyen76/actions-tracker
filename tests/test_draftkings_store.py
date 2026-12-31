from datetime import datetime, timedelta, timezone

import pytest

from actions_tracker import cli, db
from actions_tracker.draftkings_store import read_draftkings_splits, store_draftkings_splits


NOW = "2026-12-07T23:05:00.000Z"
LATER = "2026-12-07T23:20:00.000Z"
LATEST = "2026-12-08T00:20:00.000Z"
KICKOFF = "2026-12-08T01:15:00.000Z"


def _game(conn, game_id=1, kickoff=KICKOFF, status=None):
    db.upsert_games(conn, [dict(id=game_id, league="nfl", away_abbr="LA", home_abbr="JAC",
                                start_time=kickoff, status=status)], NOW)


def _pair(updated=NOW, kickoff=KICKOFF, price=-108, bet_share=48):
    base = dict(start_time=kickoff, away_abbr="LAR", home_abbr="JAX", market="spread", source_updated_at=updated)
    return [dict(base, side="away", line=6, odds=price, tickets_pct=bet_share, money_pct=43),
            dict(base, side="home", line=-6, odds=-111, tickets_pct=100-bet_share, money_pct=57)]


def test_pregame_history_restarts_retries_and_records_changes(tmp_path):
    conn = db.connect(tmp_path / "games.db")
    _game(conn)
    assert read_draftkings_splits(tmp_path) == []
    assert not (tmp_path / "private").exists()
    assert store_draftkings_splits(conn, tmp_path, _pair(), NOW) == 1
    assert store_draftkings_splits(conn, tmp_path, _pair(LATER), LATER) == 0
    assert store_draftkings_splits(conn, tmp_path, _pair(LATER, price=-117), LATER) == 0
    assert store_draftkings_splits(conn, tmp_path, _pair(LATEST, price=-117), LATEST) == 1
    assert store_draftkings_splits(conn, tmp_path, _pair(NOW, bet_share=59), LATEST) == 0
    conn.close()
    rows = read_draftkings_splits(tmp_path)
    assert [(r["source_updated_at"], r["last_source_updated_at"], r["odds"]) for r in rows if r["side"] == "away"] == [
        (LATEST, LATEST, -117), (NOW, LATER, -108)]
    assert {(r["away_abbr"], r["home_abbr"], r["game_id"]) for r in rows} == {("LA", "JAC", 1)}
    assert all(r["captured_at"] < KICKOFF and r["last_captured_at"] < KICKOFF for r in rows)
    assert rows[0]["tickets_pct"] != rows[0]["money_pct"]


def test_corrupt_private_history_does_not_break_site_build_or_replace_file(tmp_path, caplog):
    path = tmp_path / "private" / "draftkings_splits.sqlite3"
    path.parent.mkdir()
    path.write_bytes(b"not a database")
    assert read_draftkings_splits(tmp_path) == []
    assert "Chưa đọc được lịch sử DraftKings" in caplog.text
    assert path.read_bytes() == b"not a database"


def test_pregame_game_match_is_exact_and_unambiguous(tmp_path):
    conn = db.connect(tmp_path / "games.db")
    _game(conn)
    assert store_draftkings_splits(conn, tmp_path, _pair(kickoff="2026-12-15T01:15:00.000Z"), NOW) == 0
    assert store_draftkings_splits(conn, tmp_path, _pair(updated=LATEST), NOW) == 0
    assert store_draftkings_splits(conn, tmp_path, _pair(), KICKOFF) == 0
    assert store_draftkings_splits(conn, tmp_path, _pair()[:1], NOW) == 0
    _game(conn, game_id=2)
    assert store_draftkings_splits(conn, tmp_path, _pair(), NOW) == 0
    _game(conn, game_id=2, status="complete")
    conn.execute("CREATE TABLE live_scores(game_id INTEGER, state TEXT)")
    conn.execute("INSERT INTO live_scores VALUES(1, 'pre')")
    for state in ("in", "post", "live", "final"):
        conn.execute("UPDATE live_scores SET state=?", (state,))
        assert store_draftkings_splits(conn, tmp_path, _pair(), NOW) == 0
    assert not read_draftkings_splits(tmp_path)
    conn.close()


def test_nfl_run_collects_splits_before_build_and_ignores_source_outage(tmp_path, monkeypatch):
    def iso(t):
        return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")

    start = datetime.now(timezone.utc)
    fetched, kickoff = iso(start - timedelta(minutes=1)), iso(start + timedelta(days=1))
    path = tmp_path / "games.db"
    conn = db.connect(path)
    _game(conn, kickoff=kickoff)
    conn.close()
    monkeypatch.setattr(cli, "_collect_picks", lambda *_: [])
    monkeypatch.setattr(cli, "_collect_rules", lambda *_: [])
    monkeypatch.setattr(cli, "_prepare_second_half_decisions", lambda *_: 0)
    observed_rows = []
    def build(*_, **options):
        records = read_draftkings_splits(tmp_path)
        if "draftkings_as_of" in options:
            assert records[-1]["captured_at"] <= options["draftkings_as_of"]
        observed_rows.append(records)
        return {}

    monkeypatch.setattr(cli, "build_tables", build)
    monkeypatch.setattr("actions_tracker.pregame_archive.refresh_snapshots", lambda *_: None)
    monkeypatch.setattr(cli, "write_report", lambda *_: True)
    monkeypatch.setattr(cli, "build_site", lambda *_: None)
    args = (path, tmp_path / "r.xlsx", tmp_path / "site", ["nfl"], None, fetched)
    assert cli.run(*args, draftkings_fetch=lambda now: _pair(fetched, kickoff)) == 5
    assert len(observed_rows[-1]) == 2

    def offline(_):
        raise OSError("board unavailable")

    assert cli.run(*args, draftkings_fetch=offline) == 5
    assert observed_rows[-1] == observed_rows[-2]


@pytest.mark.parametrize("offline", [False, True])
def test_normal_command_only_enables_draftkings_when_online(tmp_path, monkeypatch, offline):
    options = {}
    monkeypatch.setattr(cli, "run", lambda *args, **kw: options.update(kw) or 0)
    args = ["run", "--leagues", "nfl", "--db", str(tmp_path / "a.db")]
    if offline:
        args += ["--offline", str(tmp_path)]
    assert cli.main(args) == 0
    providers = {"draftkings_fetch": cli.fetch_draftkings_splits, "yahoo_collect": cli.collect_yahoo_splits,
                 "boards_collect": cli.collect_public_boards}
    for key, provider in providers.items():
        if offline:
            assert options[key] is None
        else:
            assert options[key].func is provider
            assert options[key].keywords["leagues"] == ["nfl"]
    assert options["schedule_collect"] is (None if offline else cli.collect_daily_schedule)


def test_league_games_remap_neutral_sides_and_nba_tipoff(tmp_path):
    from actions_tracker.analysis.draftkings import draftkings_history

    conn = db.connect(tmp_path / "games.db")
    fixtures = [("nba", "SA", "MEM"), ("ncaaf", "NAVY", "ARMY")]
    for game_id, (league, away, home) in enumerate(fixtures, 1):
        db.upsert_games(conn, [dict(id=game_id, league=league, away_abbr=away, home_abbr=home,
                                    start_time=KICKOFF, status="scheduled")], NOW)
    nba = [dict(q, league="nba", away_abbr="SAS", home_abbr="MEM",
                start_time="2026-12-08T01:25:00.000Z") for q in _pair()]
    college = [dict(q, league="ncaaf", away_abbr="Army", home_abbr="Navy") for q in _pair()]
    assert store_draftkings_splits(conn, tmp_path, nba + college, NOW) == 2
    rows = draftkings_history(tmp_path, LATER)
    assert {(r["league"], r["away_abbr"], r["line"], r["tickets_pct"]) for r in rows if r["side"] == "away"} == {
        ("ncaaf", "NAVY", -6, 52), ("nba", "SA", 6, 48)}
    assert not store_draftkings_splits(conn, tmp_path, [dict(q, league="nfl") for q in nba], LATER)
    assert not store_draftkings_splits(conn, tmp_path, [dict(q, away_abbr="Army State") for q in college], LATER)
    assert not store_draftkings_splits(conn, tmp_path, nba, "2026-12-08T01:20:00Z")
    conn.close()


def test_college_kickoff_ten_minutes_after_broadcast_and_place_names(tmp_path):
    # 2026-12-30: ESPN listed MIA@UTAH at 00:30 UTC; DraftKings at 00:40 as "Miami FL" @ "Utah".
    conn = db.connect(tmp_path / "games.db")
    # The daily slate carries ESPN's places and names; the games table has only codes.
    slate = {"ncaaf": [dict(id=7, league="ncaaf", away_abbr="MIA", home_abbr="UTAH", start_time=KICKOFF,
                            away_location="Miami", away_name="Miami Hurricanes", home_location="Utah", home_name="Utah Utes")]}
    late = (datetime.fromisoformat(KICKOFF) + timedelta(minutes=10)).isoformat()
    rows = [dict(q, league="ncaaf", away_abbr="Miami FL", home_abbr="Utah", start_time=late) for q in _pair()]
    far = (datetime.fromisoformat(KICKOFF) + timedelta(minutes=40)).isoformat()
    assert not store_draftkings_splits(conn, tmp_path, [dict(q, start_time=far) for q in rows], NOW, candidates=slate)
    assert not store_draftkings_splits(conn, tmp_path, [dict(q, away_abbr="Miami OH") for q in rows], NOW, candidates=slate)
    assert store_draftkings_splits(conn, tmp_path, rows, NOW, candidates=slate) == 1
    conn.close()
