import pytest

from actions_tracker import db, db_cleanup

NIGHT = "2026-12-31T08:10:00.000Z"      # 03:10 ET
OLD, NEXT = "2026-12-28T18:00:00.000Z", "2026-12-31T18:00:00.000Z"


def _line(conn, game, minute, line, odds=-110, side="home", source="ESPN"):
    conn.execute("INSERT INTO line_snapshots(game_id, market, side, line, odds, captured_at, source) VALUES (?,?,?,?,?,?,?)",
                 (game, "spread", side, line, odds, f"2026-12-28T10:{minute:02d}:00.000Z", source))


def _kept(conn, game, side="home"):
    return [(r[0][14:16], r[1], r[2], r[3]) for r in conn.execute(
        "SELECT captured_at, line, odds, source FROM line_snapshots WHERE game_id=? AND side=? ORDER BY captured_at", (game, side))]


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "actions.db")
    for gid, start in ((1, OLD), (2, NEXT)):
        c.execute("INSERT INTO games(id, league, start_time) VALUES (?, 'nfl', ?)", (gid, start))
    c.execute("CREATE TABLE match_news_refresh(url TEXT PRIMARY KEY, attempted_at TEXT, error TEXT)")
    c.executemany("INSERT INTO match_news_refresh VALUES (?,?,'')",
                  [("old", "2026-12-28T08:00:00.000Z"), ("recent", "2026-12-31T07:30:00.000Z")])
    c.commit()
    return c


def test_only_the_middle_of_identical_quotes_goes(conn):
    quotes = [(0, -3.5, -110, "ESPN"), (5, -3.5, -110, "ESPN"), (10, -3.5, -110, "ESPN"), (15, -4, -110, "ESPN"),
              (20, -3.5, -110, "ESPN"), (25, -3.5, -115, "ESPN"), (30, -3.5, -115, "WagerHub"), (35, -3.5, -115, "ESPN"),
              (40, None, -115, "ESPN"), (45, None, -115, "ESPN"), (50, None, -115, "ESPN")]
    for game in (1, 2):
        for minute, line, odds, source in quotes:
            _line(conn, game, minute, line, odds, source=source)
    _line(conn, 1, 5, 3.5, side="away")
    out = db_cleanup.clean(conn, NIGHT)
    assert out == {"scan_notes": 1, "repeated_lines": 2}
    assert [k[0] for k in _kept(conn, 1)] == ["00", "10", "15", "20", "25", "30", "35", "40", "50"]
    assert len(_kept(conn, 1, "away")) == 1
    assert len(_kept(conn, 2)) == len(quotes)            # not played yet: untouched
    assert [r[0] for r in conn.execute("SELECT url FROM match_news_refresh")] == ["recent"]
    assert db_cleanup.clean(conn, NIGHT) == {"scan_notes": 0, "repeated_lines": 0}


def test_runs_once_a_night_and_shrinks_the_file(conn, tmp_path):
    path = tmp_path / "actions.db"
    conn.executemany("INSERT INTO match_news_refresh VALUES (?,?,'')",
                     [(f"{i}" + "x" * 400, "2026-12-20T08:00:00.000Z") for i in range(5000)])
    conn.commit()
    assert db_cleanup.nightly(conn, path, "2026-12-31T18:00:00.000Z") is None      # 13:00 ET
    out = db_cleanup.nightly(conn, path, NIGHT)
    assert out["scan_notes"] == 5001 and out["after_mb"] < out["before_mb"] / 2
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db_cleanup.nightly(conn, path, "2026-12-31T09:10:00.000Z") is None
    assert db_cleanup.nightly(conn, path, "2027-01-01T08:10:00.000Z") is not None


def test_a_full_disk_skips_the_rewrite_but_not_the_cleanup(conn, tmp_path, monkeypatch):
    conn.executemany("INSERT INTO match_news_refresh VALUES (?,?,'')",
                     [(f"{i}" + "x" * 400, "2026-12-20T08:00:00.000Z") for i in range(5000)])
    conn.commit()
    monkeypatch.setattr(db_cleanup.shutil, "disk_usage", lambda p: type("U", (), {"free": 1000})())
    out = db_cleanup.nightly(conn, tmp_path / "actions.db", NIGHT)
    assert out["scan_notes"] == 5001 and out["after_mb"] == out["before_mb"]
