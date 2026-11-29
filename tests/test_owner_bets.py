"""Owner tickets keep their entered line and stay out of automated rule statistics."""

import json

import pandas as pd
import pytest

from actions_tracker import db
from actions_tracker.analysis import build_tables
from actions_tracker.analysis.in_play import in_play
from actions_tracker.analysis.owner_bets import OWNER_BET_COLS, OWNER_TICKET_COLS, owner_bets, owner_tickets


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
    assert (row.ticket_type, row.leg_no, row.leg_count, row.ticket_status) == ("straight", 1, 1, "pending")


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


def _grouped_ticket(tmp_path, ticket_type="parlay", results=(None, None)):
    path = tmp_path / "owner_bets.json"
    path.write_text(json.dumps({"tickets": [{
        "ticket_id": "ticket-1", "ticket_type": ticket_type, "ticket_label": "Test ticket",
        "risk_usd": 25, "to_win_usd": 100,
        "legs": [
            {"game_id": 1, "market": "spread", "bet_side": "home", "line": 3.5, "odds": -105},
            {"game_id": 2, "market": "total", "bet_side": "under", "line": 47.5, "odds": -105},
        ],
    }]}), "utf-8")
    conn = db.connect(tmp_path / "grouped.db")
    for game_id, result in enumerate(results, 1):
        if game_id == 1:
            home, away, side = 20, (17 if result == "win" else 24 if result == "loss" else None), ("IND", "NYG")
        else:
            home, away, side = 20, (20 if result == "win" else 28 if result == "loss" else None), ("CIN", "NO")
        status = "complete" if result else None
        conn.execute(
            "INSERT INTO games(id,league,start_time,status,home_abbr,away_abbr,home_score,away_score) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (game_id, "nfl", f"2026-11-29T{17 + game_id}:00:00.000Z", status, side[0], side[1],
             home if result else None, away),
        )
    conn.commit()
    return conn, path


def test_grouped_ticket_keeps_duplicate_leg_metadata_and_builds_ticket_summary(tmp_path):
    conn, path = _grouped_ticket(tmp_path, results=(None, None))
    legs = owner_bets(conn, path)
    assert list(legs.leg_no) == [1, 2]
    assert set(legs.ticket_id) == {"ticket-1"}
    assert set(legs.ticket_type) == {"parlay"}
    assert set(legs.risk_usd) == {25.0} and set(legs.to_win_usd) == {100.0}
    assert set(legs.amount_usd) == {None}
    tickets = owner_tickets(legs)
    assert list(tickets.columns) == OWNER_TICKET_COLS
    ticket = tickets.iloc[0]
    assert (ticket.leg_count, ticket.pending_legs, ticket.status, ticket.result) == (2, 2, "pending", None)


def test_parlay_loses_as_soon_as_one_leg_loses_and_uses_ticket_risk(tmp_path):
    conn, path = _grouped_ticket(tmp_path, results=("loss", None))
    legs = owner_bets(conn, path)
    assert set(legs.ticket_status) == {"graded"}
    assert set(legs.ticket_result) == {"loss"}
    assert set(legs.ticket_net_usd) == {-25.0}


@pytest.mark.parametrize("results,expected", [
    (("win", "win"), ("graded", "win", 100.0)),
    (("loss", "loss"), ("graded", "loss", -25.0)),
    (("win", "loss"), ("review", "review", None)),
])
def test_reverse_only_assigns_profit_when_settlement_is_unambiguous(tmp_path, results, expected):
    conn, path = _grouped_ticket(tmp_path, ticket_type="reverse", results=results)
    row = owner_tickets(owner_bets(conn, path)).iloc[0]
    assert (row.status, row.result, row.net_usd) == expected


def test_reverse_action_amount_is_preserved_separately_from_risk(tmp_path):
    conn, path = _grouped_ticket(tmp_path, ticket_type="reverse")
    payload = json.loads(path.read_text("utf-8"))
    payload["tickets"][0]["amount_usd"] = 25
    path.write_text(json.dumps(payload), "utf-8")
    legs = owner_bets(conn, path)
    ticket = owner_tickets(legs).iloc[0]
    assert set(legs.amount_usd) == {25.0}
    assert (ticket.amount_usd, ticket.risk_usd, ticket.to_win_usd) == (25.0, 25.0, 100.0)
