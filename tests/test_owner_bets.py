"""Owner tickets keep their entered line and stay out of automated rule statistics."""

import json

import pandas as pd
import pytest

from actions_tracker import db
from actions_tracker.analysis import build_tables
from actions_tracker.analysis.in_play import in_play
from actions_tracker.analysis.owner_bets import OWNER_BET_COLS, owner_bets


def _ticket(tmp_path, **updates):
    bet = {"game_id": 290997, "market": "total", "bet_side": "under", "line": 47.5,
           "line_source": "owner_pregame", "basis": "Pregame · Total cả trận"}
    bet.update(updates)
    path = tmp_path / "owner_bets.json"
    path.write_text(json.dumps({"bets": [bet]}), "utf-8")
    return path


def _game(conn, status=None, home_score=None, away_score=None):
    conn.execute(
        "INSERT INTO games(id,league,start_time,status,home_abbr,away_abbr,home_score,away_score) VALUES (?,?,?,?,?,?,?,?)",
        (290997, "nfl", "2026-11-29T18:00:00.000Z", status, "CIN", "NO", home_score, away_score),
    )
    conn.execute(
        "INSERT INTO closing_lines(game_id,market,side,line,odds,captured_at) VALUES (?,?,?,?,?,?)",
        (290997, "total", "under", 49.5, -110, "2026-11-29T17:59:00.000Z"),
    )
    conn.commit()


def test_owner_bet_uses_fixed_ticket_line_not_later_book_line(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    _game(conn)
    rows = owner_bets(conn, _ticket(tmp_path))
    assert list(rows.columns) == OWNER_BET_COLS and len(rows) == 1
    row = rows.iloc[0]
    assert (row.match, row.pick, row.line, row.odds, row.stake_u, row.line_source) == \
           ("NO@CIN", "Under", 47.5, None, None, "owner_pregame")
    assert (row.status, row.result, row.units, row.source) == ("pending", None, None, "Bet của bạn")


def test_build_tables_loads_owner_bets_next_to_history_directory(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    _game(conn)
    data = tmp_path / "data"
    data.mkdir()
    _ticket(data)
    tables = build_tables(conn, "2026-11-29T18:30:00.000Z", data / "history")
    row = tables["Owner_Bets"].iloc[0]
    assert (row.game_id, row.match, row.pick, row.line) == (290997, "NO@CIN", "Under", 47.5)


def test_owner_bet_grades_final_at_ticket_line_without_assuming_units(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    _game(conn, "complete", 28, 20)
    row = owner_bets(conn, _ticket(tmp_path)).iloc[0]
    assert (row.status, row.result, row.units) == ("graded", "loss", None)  # 48 is over the 47.5 ticket


def test_owner_bet_is_in_live_rows(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    _game(conn)
    owner = owner_bets(conn, _ticket(tmp_path))
    scores = pd.DataFrame([dict(game_id=290997, away_score=0, home_score=6, state="live",
                                detail="2:29 - 1st", graded=False)])
    out = in_play(scores, pd.DataFrame(), pd.DataFrame(), owner)
    row = out.iloc[0]
    assert (row.source, row.market, row.pick, row.line, row.now) == ("Bet của bạn", "total", "Under", 47.5, "win")


@pytest.mark.parametrize("updates", [
    {"market": "total", "bet_side": "home"},
    {"market": "spread", "bet_side": "under"},
    {"line": float("nan")},
])
def test_owner_bet_rejects_invalid_ticket_market_side_or_line(tmp_path, updates):
    conn = db.connect(tmp_path / "a.db")
    _game(conn)
    with pytest.raises(ValueError):
        owner_bets(conn, _ticket(tmp_path, **updates))
