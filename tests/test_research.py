import json

import pandas as pd

from actions_tracker.analysis.research import COLS, research_journal


def test_research_journal_combines_private_sources_without_ticket_amounts(tmp_path):
    decisions = pd.DataFrame([{
        "game_id": 1, "et_date": "2026-12-01", "start_time": "2026-12-01T18:00:00Z",
        "league": "nfl", "match": "A@B", "market": "spread", "method": "follow", "pick": "B",
        "line": -3.5, "odds": -110, "votes": 5, "total_votes": 8, "status": "graded", "result": "win",
        "stake_u": 1.0,
    }])
    second_half = pd.DataFrame([{
        "game_id": 2, "et_date": "2026-11-30", "start_time": "2026-12-01T01:00:00Z",
        "league": "nba", "match": "C @ D", "market": "total", "action": "track", "pick": "Over",
        "line": 109.5, "result": "loss", "units": -1.0, "score_1h": "50-48", "score_2h": "51-55",
        "second_source": "WagerHub",
    }])
    owner = pd.DataFrame([{
        "ticket_id": "ticket-1", "leg_no": 1, "et_date": "2026-12-01",
        "start_time": "2026-12-01T20:00:00Z", "game_id": 3, "league": "ncaaf", "match": "E@F",
        "market": "ml", "ticket_type": "straight", "pick": "F", "line": None, "odds": 125,
        "status": "pending", "result": None, "units": None, "ticket_label": "Straight",
        "basis": "Owner pregame", "risk_usd": 1000,
    }])
    notes = tmp_path / "research_notes.json"
    notes.write_text(json.dumps({"notes": [{
        "id": "note-1", "et_date": "2026-11-30", "game_id": 4, "league": "nfl", "match": "G@H",
        "decision": "skip", "status": "hypothesis", "title": "No clear trap",
        "observation": "Straight result", "hypothesis": "Watch the weekend", "follow_up": "Do not relabel",
    }]}), "utf-8")

    out = research_journal(decisions, second_half, owner, notes)

    assert list(out.columns) == COLS and set(out["kind"]) == {"pregame", "2h", "owner", "note"}
    assert "risk_usd" not in out.columns
    pregame = out[out["kind"] == "pregame"].iloc[0]
    assert round(pregame.units, 4) == round(100 / 110, 4)
    assert out[out["kind"] == "owner"].iloc[0].result == "pending"
    note = out[out["kind"] == "note"].iloc[0]
    assert (note.method, note.status, note.follow_up) == ("skip", "hypothesis", "Do not relabel")


def test_research_journal_empty_schema():
    out = research_journal(pd.DataFrame(), pd.DataFrame(), pd.DataFrame())
    assert out.empty and list(out.columns) == COLS
