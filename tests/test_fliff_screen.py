import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from actions_tracker import fliff_screen as fliff
from actions_tracker.fliff_store import read_fliff_splits


def screen(market="Point Spread", labels="DAL Cowboys % of Picks SEA Seahawks", picks="58% 42%", coins="64% 36%"):
    return ["18:18", "NFL", "DAL Cowboys vs SEA Seahawks", "Summary", market, labels,
            picks, "% of Coins", coins, "Popular player props", "Player 1"]


def test_keeps_card_labels_and_percentages_together():
    assert fliff.parse_summary(screen())[2] == {"DAL": (58, 64), "SEA": (42, 36)}
    assert fliff.parse_summary(screen("Total Score", "Under % of Picks Over", "37% Ga 63%", "32% Gs 68%")) == (
        ("DAL", "SEA"), "total", {"under": (37, 32), "over": (63, 68)})
    assert fliff.parse_summary(screen("Moneyline", "SEA Seahawks % of Picks DAL Cowboys", "66% 34%", "57% 43%"))[2] == {
        "DAL": (34, 43), "SEA": (66, 57)}


@pytest.mark.parametrize("lines", [screen(picks="58%"), screen(coins="64% 35%"),
                                   screen(labels="DAL Cowboys % of Picks LA Rams"),
                                   screen(market="Player Total"), screen()[:7],
                                   [s.replace("Coins", "Cash") for s in screen()]])
def test_incomplete_ambiguous_or_another_currency_is_rejected(lines):
    with pytest.raises(ValueError):
        fliff.parse_summary(lines)


def test_capture_timestamp_never_defaults_to_import_time(monkeypatch):
    monkeypatch.setenv("FLIFF_SCREEN_TZ", "America/New_York")
    assert fliff._screen_time(Path("Screenshot_20261207_181801_Fliff.jpg"), None).isoformat() == "2026-12-07T18:18:01-05:00"
    assert fliff._screen_time(Path("Fliff_20261207_151801-0800.jpg"), None).isoformat() == "2026-12-07T15:18:01-08:00"
    with pytest.raises(ValueError):
        fliff._screen_time(Path("1-Photo-1.jpg"), None)
    with pytest.raises(ValueError):
        fliff._screen_time(Path("1-Photo-1.jpg"), "2026-12-07T18:18")
    with pytest.raises(ValueError):
        fliff._screen_time(Path("Screenshot_20261101_013001_Fliff.jpg"), None)


def setup_db(data_dir):
    data_dir.mkdir()
    with sqlite3.connect(data_dir / "actions.db") as conn:
        conn.execute("CREATE TABLE games (id INTEGER, league TEXT, start_time TEXT, away_abbr TEXT, home_abbr TEXT)")
        conn.execute("INSERT INTO games VALUES (291021,'nfl','2026-12-08T01:15:00.000Z','DAL','SEA')")


def test_inbox_only_selects_explicit_folder_and_replays_atomically(tmp_path, monkeypatch):
    data = tmp_path / "data"
    setup_db(data)
    inbox = tmp_path / "Fliff"
    inbox.mkdir()
    img = inbox / "Screenshot_20261207_181801_Fliff.jpg"
    unrelated = tmp_path / "Screenshot_20261207_181801_Other.jpg"
    unrelated.touch()
    (inbox / "outside.png").symlink_to(unrelated)
    monkeypatch.setattr(fliff, "_ocr_lines", lambda path: screen())
    monkeypatch.setenv("FLIFF_SCREEN_TZ", "America/New_York")
    # Historical test data must run even on a clock before the example season.
    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 1, 1, tzinfo=tz)
    monkeypatch.setattr(fliff, "datetime", Later)
    for _ in range(2):
        img.touch()
        assert fliff.main(["--inbox", str(inbox), "--data-dir", str(data)]) == 0
    rows = read_fliff_splits(data)
    assert len(rows) == 2
    assert {r["side"]: (r["picks_pct"], r["coins_pct"]) for r in rows} == {"away": (58, 64), "home": (42, 36)}
    assert {r["captured_at"] for r in rows} == {"2026-12-07T23:18:01.000Z"}
    assert len(list((inbox / "imported").iterdir())) == 2
    assert unrelated.exists() and (inbox / "outside.png").is_symlink()


def test_resolve_game_rejects_postgame_and_multiple_candidates(tmp_path):
    data = tmp_path / "data"
    setup_db(data)
    with sqlite3.connect(data / "actions.db") as conn:
        conn.row_factory = sqlite3.Row
        with pytest.raises(ValueError):
            fliff.resolve_game(conn, datetime.fromisoformat("2026-12-08T01:15:00+00:00"), "DAL", "SEA")
        conn.execute("INSERT INTO games VALUES (2,'nfl','2026-12-08T01:15:00.000Z','DAL','SEA')")
        with pytest.raises(ValueError):
            fliff.resolve_game(conn, datetime.fromisoformat("2026-12-07T23:18:00+00:00"), "SEA", "DAL")
