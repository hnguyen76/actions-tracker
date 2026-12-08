import json
from copy import deepcopy

import pytest

from actions_tracker.analysis.draftkings import latest_market_splits
from actions_tracker.public_split_store import public_split_history, store_public_splits

GAME = dict(id=291021, away_abbr="DAL", home_abbr="SEA", start_time="2026-12-08T01:15:00Z")
FIRST = "2026-12-07T23:35:00Z"
SECOND = "2026-12-07T23:40:00Z"
THIRD = "2026-12-07T23:45:00Z"


def spread(**attrs):
    base = dict(game_id=291021, market="spread", source="sbd", source_type="article", sample_type="aggregate",
                provider="SportsBettingDime pooled books", source_label="SportsBettingDime",
                source_url="https://example.com/article", source_updated_at="2026-12-07T10:30:00-05:00")
    base.update(attrs)
    return [dict(base, side="away", line=6.5, tickets_pct=65, money_pct=64),
            dict(base, side="home", line=-6.5, tickets_pct=35, money_pct=36)]


def test_atomic_per_source_dedup_and_as_of_partial_history(tmp_path):
    article = spread()
    board = spread(source="circa", provider="Circa Sports", source_type="board", sample_type="sportsbook",
                   source_url="https://example.com/preview", source_updated_at=None)
    for r in board:
        r["money_pct"] = None
        r["line"] = None
    assert store_public_splits(tmp_path, [GAME], article + board, FIRST) == 2
    assert store_public_splits(tmp_path, [GAME], list(reversed(article + board)), FIRST) == 0
    assert store_public_splits(tmp_path, [GAME], article + board, SECOND) == 0
    assert not public_split_history(tmp_path, "2026-12-07T23:34:59Z")
    early = public_split_history(tmp_path, FIRST)
    assert len(early) == 4 and all(r["last_captured_at"] == r["captured_at"] for r in early)
    later = public_split_history(tmp_path, SECOND)
    assert len(later) == 4 and len({r["entry_id"] for r in later}) == 4
    assert all(r["kind"] == "public_split" and r["match"] == "DAL@SEA" and r["et_date"] == "2026-12-07" for r in later)
    for r in later:
        assert r["last_captured_at"] == "2026-12-07T23:40:00.000Z"
        if r["split_source"] == "sbd":
            assert r["published_at"] == r["last_source_updated_at"] == "2026-12-07T15:30:00.000Z"
        else:
            assert r["published_at"] is None and r["last_source_updated_at"] == r["last_captured_at"]
    by_game = latest_market_splits([r for r in later if r["split_source"] == "circa"])
    assert by_game[(291021, "spread")]["sides"][0] == dict(label="DAL", line=None, tickets_pct=65, money_pct=None)


def test_replayed_older_articles_and_cutoff(tmp_path):
    first = spread()
    assert store_public_splits(tmp_path, [GAME], first, FIRST) == 1
    updated = deepcopy(first)
    for r in updated:
        r["source_updated_at"] = "2026-12-07T23:37:00Z"
    updated[0]["money_pct"], updated[1]["money_pct"] = 69, 31
    assert store_public_splits(tmp_path, [GAME], updated, FIRST) == 0  # published in the future
    assert store_public_splits(tmp_path, [GAME], updated, SECOND) == 1
    assert store_public_splits(tmp_path, [GAME], first, THIRD) == 0
    assert store_public_splits(tmp_path, [GAME], updated, GAME["start_time"]) == 0
    rows = public_split_history(tmp_path, THIRD)
    assert len(rows) == 4
    assert latest_market_splits(rows)[(291021, "spread")]["sides"][0]["money_pct"] == 69


@pytest.mark.parametrize("invalid", [
    lambda q: q[:1],
    lambda q: [dict(q[0], source="other"), q[1]],
    lambda q: [dict(q[0], source_url="https://example.com/other"), q[1]],
    lambda q: [dict(q[0], line=None), q[1]],
    lambda q: [dict(r, line=6.5) for r in q],
    lambda q: [dict(q[0], tickets_pct=None), q[1]],
    lambda q: [dict(q[0], tickets_pct=float("nan")), q[1]],
    lambda q: [dict(r, tickets_pct=None, money_pct=None) for r in q],
    lambda q: [dict(r, source_updated_at=None) for r in q],
    lambda q: [dict(r, game_id=77) for r in q],
])
def test_bad_groups_are_not_saved(tmp_path, invalid):
    assert store_public_splits(tmp_path, [GAME], invalid(spread()), FIRST) == 0
    assert not (tmp_path / "private").exists()


def test_community_pick_counts_not_real_tickets(tmp_path):
    rows = spread(source="covers", sample_type="community", source_type="board", source_updated_at=None)
    for r, pct, count in zip(rows, [67, 33], [100, 50]):
        r.update(tickets_pct=None, money_pct=None, picks_pct=pct, pick_count=count)
    assert store_public_splits(tmp_path, [GAME], [dict(r, tickets_pct=r["picks_pct"]) for r in rows], FIRST) == 0
    assert store_public_splits(tmp_path, [GAME], rows, FIRST) == 1
    result = public_split_history(tmp_path, FIRST)
    assert [(r["picks_pct"], r["pick_count"]) for r in result] == [(67, 100), (33, 50)]
    assert all(r["tickets_pct"] is r["money_pct"] is None and r["sample_type"] == "community" for r in result)


def test_recorded_public_board_as_of_and_phone_precedence(tmp_path):
    board = spread(source="circa", provider="Circa Sports", source_label="VSiN", source_type="board",
                   sample_type="sportsbook", source_updated_at=None)
    seed = dict(split_source="circa", game_id=GAME["id"], market="spread", captured_at=FIRST,
                away_abbr="DAL", home_abbr="SEA", start_time=GAME["start_time"], source_label="VSiN",
                provider="Circa Sports", source_url=board[0]["source_url"], source_type="board", sample_type="sportsbook",
                quotes=[dict(side="away", line=6.5, tickets_pct=48, money_pct=55),
                        dict(side="home", line=-6.5, tickets_pct=52, money_pct=45)])
    path = tmp_path / "public_boards_recorded.json"
    path.write_text(json.dumps([dict(seed, captured_at=GAME["start_time"]), {}, seed]), encoding="utf-8")
    assert public_split_history(tmp_path, "2026-12-07T23:34:59Z") == []
    rows = public_split_history(tmp_path, FIRST)
    assert [(r["side"], r["money_pct"], r["published_at"], r["time_basis"]) for r in rows] == [
        ("away", 55, None, "observed_utc"), ("home", 45, None, "observed_utc")]
    assert not (tmp_path / "private").exists()
    assert store_public_splits(tmp_path, [GAME], board, FIRST) == 1
    board[0]["money_pct"], board[1]["money_pct"] = 54, 46
    assert store_public_splits(tmp_path, [GAME], board, SECOND) == 1
    records = public_split_history(tmp_path, GAME["start_time"])
    assert [r["money_pct"] for r in records] == [64, 36, 54, 46]
    latest = latest_market_splits(records)[(GAME["id"], "spread")]
    assert [side["money_pct"] for side in latest["sides"]] == [54, 46]
    path.write_text("{", encoding="utf-8")
    assert public_split_history(tmp_path, THIRD) == records
