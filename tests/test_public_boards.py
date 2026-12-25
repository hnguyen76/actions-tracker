from datetime import datetime

import pandas as pd
import pytest

from actions_tracker import db
from actions_tracker.analysis.draftkings import latest_market_splits
from actions_tracker.analysis.signals import signals
from actions_tracker.public_boards import BOARDS, collect_public_boards, upcoming_nfl_games
from actions_tracker.public_split_store import public_split_history, store_public_splits

NOW = "2026-12-07T23:38:00.000Z"
KICK = "2026-12-08T01:15:00.000Z"


def test_sources_share_fixture_but_keep_their_own_percentages_and_fail_independently(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    conn.execute("""INSERT INTO games(id,league,start_time,away_abbr,home_abbr,status)
                    VALUES(29,'nfl',?,'DAL','SEA','scheduled')""", (KICK,))
    assert [r["id"] for r in upcoming_nfl_games(conn, datetime.fromisoformat(NOW))] == [29]

    def fetch(games, now):
        assert games[0]["id"] == 29 and now == NOW
        return [dict(game_id=29, source="covers", provider="King of Covers", source_url="https://contests.covers.com/",
                     side=side, market="spread", picks_pct=pct, pick_count=pct, line=line)
                for side, pct, line in [("away", 43, 5.5), ("home", 57, -5.5)]]

    def unavailable(*args):
        raise OSError("board unavailable")

    boards = {"covers": ("Covers", "community", "board", fetch),
              "circa": ("VSiN", "sportsbook", "board", unavailable)}
    assert collect_public_boards(conn, tmp_path, NOW, boards=boards, clock=lambda: NOW) == 1
    assert collect_public_boards(conn, tmp_path, NOW, boards=boards, clock=lambda: NOW) == 0
    assert collect_public_boards(conn, tmp_path, NOW, boards=boards, clock=lambda: KICK) == 0
    rows = public_split_history(tmp_path, NOW)
    quote = latest_market_splits(rows)
    assert quote[29, "spread"]["sides"][0]["tickets_pct"] is None
    assert quote[29, "spread"]["sides"][0]["pick_count"] == 43
    empty = pd.DataFrame()
    decisions = pd.DataFrame([dict(game_id=29, market="spread", action="mine", stake_u=1, bet_side="away"),
                              dict(game_id=29, market="total", action="skip", stake_u=0, bet_side="over")])
    [r] = signals(decisions, empty, empty, empty, empty, empty, empty, empty,
                  public_boards={"covers": quote}).itertuples()
    assert r.signal_kind == "public_split" and "43% lượt chọn" in r.text and "tiền" not in r.text
    conn.close()


@pytest.mark.parametrize(("slug", "label", "metric"), [
    ("fox", "FOX Sports", "tickets_pct"),
    ("espn_pickem", "ESPN NFL Pick’em", "picks_pct"),
    ("yahoo_pickem", "Yahoo Fantasy Pick’em", "picks_pct"),
])
def test_major_source_registration_and_distinct_samples(tmp_path, slug, label, metric):
    name, family, kind, adapter = BOARDS[slug]
    assert name == label and kind == "board" and adapter.__module__.endswith("splits_" + slug)
    assert family == ("unattributed" if slug == "fox" else "community")
    conn = db.connect(tmp_path / "a.db")
    conn.execute("INSERT INTO games(id,league,start_time,away_abbr,home_abbr,status) VALUES(29,'nfl',?,'DAL','SEA','pre')", (KICK,))
    games = upcoming_nfl_games(conn, datetime.fromisoformat(NOW))
    rows = [dict(source=slug, game_id=29, market="ml", side=side, provider=label,
                 source_url="https://example.org/picks", **{metric: share})
            for side, share in [("away", 38), ("home", 62)]]
    boards = {slug: (name, family, kind, lambda games, now: rows)}
    assert collect_public_boards(conn, tmp_path, NOW, boards=boards, clock=lambda: NOW) == 1
    history = public_split_history(tmp_path, NOW)
    assert all(r["source_url"] == rows[0]["source_url"] and r["captured_at"] == NOW
               and r["published_at"] is None and r["source_label"] == label for r in history)
    sides = latest_market_splits(history)[29, "ml"]["sides"]
    assert [side[metric] for side in sides] == [38, 62]
    assert all(side["money_pct"] is None for side in sides)
    if family == "community":
        assert all(side["tickets_pct"] is None for side in sides)
        unsafe = [dict(r, sample_type=family, tickets_pct=r["picks_pct"]) for r in rows]
        assert store_public_splits(tmp_path, games, unsafe, "2026-12-07T23:39:00Z") == 0
        totals = [dict(r, market="total", side=s, sample_type=family) for r, s in zip(rows, ("over", "under"))]
        assert store_public_splits(tmp_path, games, totals, NOW) == 0
    conn.close()


def test_nba_scans_only_supported_league_sources_without_any_expert_picks(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    conn.execute("INSERT INTO games(id,league,start_time,away_abbr,home_abbr) VALUES(17,'nba',?,'BOS','ATL')", (KICK,))
    conn.execute("INSERT INTO games(id,league,start_time,away_abbr,home_abbr) VALUES(99,'ncaaf',?,'BC','ND')", (KICK,))
    seen = []

    def scan(games, now, *, league):
        seen.append((league, [g["id"] for g in games]))
        return [dict(game_id=17, source="scoresandodds", provider="ScoresAndOdds",
                     source_url="https://www.scoresandodds.com/nba/consensus-picks", market="spread",
                     side=side, tickets_pct=pct, money_pct=money, line=line)
                for side, pct, money, line in [("away", 64, 42, -3.5), ("home", 36, 58, 3.5)]]

    sources = {slug: (*BOARDS[slug][:3], scan) for slug in ("scoresandodds", "espn_pickem")}
    assert collect_public_boards(conn, tmp_path, NOW, boards=sources, clock=lambda: NOW, leagues=["nba"]) == 1
    assert seen == [("nba", [17])]
    assert {(r["game_id"], r["league"], r["side"]) for r in public_split_history(tmp_path, NOW)
            if r["split_source"] == "scoresandodds"} == {(17, "nba", "away"), (17, "nba", "home")}


def test_tomorrow_early_games_remain_pregame_for_the_public_boards(tmp_path):
    conn = db.connect(tmp_path / "slate.db")
    conn.execute("CREATE TABLE daily_schedule_events (espn_event_id TEXT, league TEXT, et_date TEXT, payload TEXT)")
    # 18:38 ET today. Tomorrow's noon kickoff has not happened yet.
    conn.executemany("""INSERT INTO games(id,league,start_time,away_abbr,home_abbr,status)
                        VALUES(?,?,?,'DAL','SEA',?)""", [
        (1, "nfl", "2026-12-08T17:00:00Z", "scheduled"),
        (2, "nfl", "2026-12-07T17:00:00Z", "scheduled"),
        (3, "nfl", "2026-12-08T17:00:00Z", "canceled"),
        (4, "nba", "2026-12-08T17:00:00Z", "scheduled"),
    ])
    assert [r["id"] for r in upcoming_nfl_games(conn, datetime.fromisoformat(NOW))] == [1]
    conn.close()
