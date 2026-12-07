from datetime import datetime

import pandas as pd

from actions_tracker import db
from actions_tracker.analysis.draftkings import latest_market_splits
from actions_tracker.analysis.signals import signals
from actions_tracker.public_boards import collect_public_boards, upcoming_nfl_games
from actions_tracker.public_split_store import public_split_history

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
