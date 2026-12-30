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


def test_football_chronology_keeps_major_scoring_and_empty_drives_in_order():
    competition = {"competitors": [{"id": "3", "homeAway": "away"}, {"id": "2", "homeAway": "home"}]}

    def scoring(period, clock, score, name, detail, side):
        return {"period": {"number": period}, "clock": {"displayValue": clock},
                "awayScore": score[0], "homeScore": score[1],
                "type": {"text": name}, "text": detail, "team": {"id": side}}

    data = {"header": {"competitions": [competition]}, "scoringPlays": [
        scoring(1, "11:20", [7, 0], "Rushing Touchdown", "Kyle Monangai 18 Yd Rush (Kick)", "3"),
        scoring(1, "2:10", [7, 6], "Passing Touchdown", "DJ Moore 22 Yd pass from Josh Allen (Kick)", "2"),
        scoring(2, "10:43", [7, 9], "Field Goal Good", "Tyler Bass 37 Yd Field Goal", "2"),
    ], "drives": {"previous": [
        {"team": {"id": "3"}, "yards": 56, "result": "MISSED FG",
         "end": {"period": {"number": 2}, "clock": {"displayValue": "0:29"}}},
    ]}}
    events = live_analysis._football_events(data, [7, 9])
    assert [event["kind"] for event in events] == ["rush_td", "pass_td", "fg", "miss"]
    assert (events[1]["player"], events[1]["passer"], events[1]["yards"]) == ("DJ Moore", "Josh Allen", 22)
    assert events[-1]["yards"] == 56
    assert live_analysis._football_events(data, [7, 12]) == []


def test_nba_chronology_rejects_stale_period_scores():
    body = {"header": {"competitions": [{"competitors": [
        {"homeAway": "home", "linescores": [{"displayValue": "26"}, {"displayValue": "25"}]},
        {"homeAway": "away", "linescores": [{"displayValue": "28"}, {"displayValue": "21"}]},
    ]}]}}
    assert live_analysis._basketball_periods(body, [49, 51]) == [[28, 26], [21, 25]]
    assert live_analysis._basketball_periods(body, [49, 52]) == []


def test_nba_scoring_runs_do_not_cross_quarters_or_use_an_incomplete_score():
    events = [
        {"scoringPlay": True, "period": {"number": quarter}, "awayScore": away, "homeScore": home}
        for quarter, away, home in [(1, 0, 3), (1, 0, 6), (1, 0, 8), (1, 2, 8),
                                    (1, 4, 8), (2, 7, 8), (2, 10, 8), (2, 12, 8)]
    ]
    assert live_analysis._basketball_runs({"plays": events}, [12, 8]) == {
        "1": {"side": "home", "points": 8}, "2": {"side": "away", "points": 8},
    }
    assert live_analysis._basketball_runs({"plays": events}, [14, 8]) == {}


def test_box_score_keeps_the_extra_team_stats_the_dashboard_shows():
    event = {"away_score": 7, "home_score": 10}
    opponents = [{"id": "97", "homeAway": "away", "score": "7"}, {"id": "2", "homeAway": "home", "score": "10"}]
    football = [{"name": "totalYards", "displayValue": "188"}, {"name": "firstDowns", "displayValue": "8"},
                {"name": "completionAttempts", "displayValue": "10/10"}, {"name": "netPassingYards", "displayValue": "125"},
                {"name": "yardsPerRushAttempt", "displayValue": "6.3"}, {"name": "totalPenaltiesYards", "displayValue": "2-20"},
                {"name": "possessionTime", "displayValue": "10:32"}, {"name": "redZoneAttempts", "displayValue": "bad"}]
    body = {"header": {"competitions": [{"competitors": opponents}]},
            "boxscore": {"teams": [{"team": {"id": team}, "statistics": football} for team in ("97", "2")]}}
    away = live_analysis._box_score(body, event)["away"]
    assert away["first_downs"] == 8 and away["completions"] == [10, 10] and away["pass"] == 125
    assert away["yards_per_rush"] == 6.3 and away["penalties"] == [2, 20] and away["possession"] == "10:32"
    assert "red_zone" not in away
    nba = [{"name": "freeThrowsMade-freeThrowsAttempted", "displayValue": "12-15"}, {"name": "steals", "displayValue": "7"},
           {"name": "largestLead", "displayValue": "14"}, {"name": "totalRebounds", "displayValue": "30"}]
    body["boxscore"]["teams"] = [{"team": {"id": team}, "statistics": nba} for team in ("97", "2")]
    home = live_analysis._box_score(body, event, "nba")["home"]
    assert home["ft"] == [12, 15] and home["steals"] == 7 and home["largest_lead"] == 14
