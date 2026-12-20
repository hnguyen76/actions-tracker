import sqlite3

from actions_tracker import live_analysis


def test_live_analysis_persists_distinct_updates_halftime_and_final():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE closing_lines(game_id, market, side, line)")
    conn.execute("INSERT INTO closing_lines VALUES (1, 'spread', 'home', -3.5)")
    event = {"event_id": "123", "state": "in", "is_halftime": False, "away_score": 14, "home_score": 9}
    games = {1: {"start_time": "2026-12-20T01:20:00Z"}}
    calls = []
    home_yards = "151"

    def get(url, **kwargs):
        calls.append(kwargs["params"]["event"])

        class Response:
            status_code = 200

            def json(self):
                opponents = [{"id": "3", "homeAway": "away", "score": "14"},
                             {"id": "2", "homeAway": "home", "score": "9"}]
                statistics = [
                    {"team": {"id": team}, "statistics": [
                        {"name": "totalYards", "displayValue": yards},
                        {"name": "thirdDownEff", "displayValue": "4-7"},
                        {"name": "sacksYardsLost", "displayValue": "3-21"},
                    ]}
                    for team, yards in [("3", "267"), ("2", home_yards)]
                ]
                return {"header": {"competitions": [{"competitors": opponents}]},
                        "boxscore": {"teams": statistics},
                        "scoringPlays": [{"awayScore": 7, "homeScore": 0},
                                         {"awayScore": 14, "homeScore": 0},
                                         {"awayScore": 14, "homeScore": 9},
                                         {"awayScore": 14, "homeScore": 20}],
                        "drives": {"previous": [{"team": {"id": "3"}, "result": "TD", "yards": 70}]}}

        return Response()

    def capture(time):
        live_analysis.collect(conn, {1: event}, {1}, games, time, get)

    capture("2026-12-20T01:23:00Z")
    capture("2026-12-20T01:28:00Z")
    assert calls == ["123"]
    capture("2026-12-20T01:33:00Z")
    assert calls == ["123", "123"]
    home_yards = "160"
    capture("2026-12-20T01:38:00Z")
    event["is_halftime"] = True
    capture("2026-12-20T01:43:00Z")
    capture("2026-12-20T01:48:00Z")
    assert len(calls) == 4
    event.update(state="post", is_halftime=False, home_score=20)
    capture("2026-12-20T04:23:00Z")
    capture("2026-12-20T04:28:00Z")

    entries = live_analysis.table(conn, "2026-12-20T04:30:00Z").iloc[0]["entries"]
    assert [entry["phase"] for entry in entries] == ["live", "live", "halftime", "final"]
    assert all(entry["spread"] == -3.5 for entry in entries)
    assert entries[0]["stats"]["away"]["td_drives"] == [70]
    assert entries[0]["flow"]["away"] == [14, 0]
    assert entries[0]["stats"]["home"]["sacks"] == 3
    assert entries[1]["stats"]["home"]["yards"] == 160
    assert entries[-1]["stats"] is None
    assert entries[-1]["score"] == [14, 20]
    assert len(calls) == 5
    assert live_analysis.table(conn, "2026-12-23T04:30:00Z").empty


def test_nba_box_score_uses_basketball_stats_and_playing_side():
    event = {"away_score": 87, "home_score": 101}
    opponents = [{"id": "4", "homeAway": "away", "score": "87"},
                 {"id": "6", "homeAway": "home", "score": "101"}]
    statistics = [
        {"team": {"id": team}, "statistics": [
            {"name": "fieldGoalPct", "displayValue": rate},
            {"name": "fieldGoalsMade-fieldGoalsAttempted", "displayValue": shots},
            {"name": "totalRebounds", "displayValue": rebounds},
        ]}
        for team, rate, shots, rebounds in [("6", "51", "40-79", "42"), ("4", "41", "29-71", "33")]
    ]
    body = {"header": {"competitions": [{"competitors": opponents}]}, "boxscore": {"teams": statistics}}
    stats = live_analysis._box_score(body, event, "nba")
    assert stats["home"]["fg"] == [40, 79]
    assert stats["away"]["rebounds"] == 33
    assert "sacks" not in stats["away"]


def test_historical_live_analysis_is_exported_as_a_separate_file(tmp_path):
    import json

    import pandas as pd

    from actions_tracker.build_site import build_site

    saved = [{"at": "2026-12-20T01:50:00Z", "phase": "final", "score": [14, 20]}]
    live = [{"at": "2026-12-23T01:59:00Z", "phase": "live", "score": [0, 0]}]
    tables = {"Live_Analysis": pd.DataFrame([{"game_id": 1, "entries": saved}, {"game_id": 2, "entries": live}])}
    build_site(tables, [], tmp_path, None, "2026-12-23T02:00:00Z")
    data = json.loads((tmp_path / "snapshot-data.json").read_text())
    assert data["tables"]["Live_Analysis"] == [{"game_id": 2, "entries": live}]
    assert json.loads((tmp_path / data["table_files"]["Live_Analysis"]["1"]).read_text()) == saved
