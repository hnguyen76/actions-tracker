import json

import pandas as pd

from actions_tracker import db
from actions_tracker.player_rankings import collect_player_rankings, parse_leaders, ranking_signals
from actions_tracker.analysis.signals import signals

NOW = "2026-12-05T17:00:00.000Z"


def _item(name, number, team, value):
    return {"athlete": {"id": number, "displayName": name},
            "team": {"displayName": team[0], "abbreviation": team[1]}, "displayValue": value, "value": float(value)}


DATA = {"requestedSeason": {"displayName": "2026-27"}, "leaders": {"categories": [
    {"name": "pointsPerGame", "displayName": "Points Per Game", "leaders": [
        _item("One", "1", ("New York Knicks", "NY"), "30.5"),
        _item("Two", "2", ("San Antonio Spurs", "SA"), "30.5"),
        _item("Three", "3", ("San Antonio Spurs", "SA"), "25.0")]},
    {"name": "avgTurnovers", "displayName": "Turnovers", "leaders": [
        _item("Not top performance", "4", ("New York Knicks", "NY"), "10")]}]}}


class Response:
    status_code = 200
    def json(self):
        return DATA


def test_parse_ties_season_avoids_unfavorable_categories():
    rows = parse_leaders(DATA, "nba", NOW)
    assert [(r["player"], r["rank"], r["season"]) for r in rows] == [
        ("One", 1, "2026-27"), ("Two", 1, "2026-27"), ("Three", 3, "2026-27")]


def test_rank_uses_unrounded_values_not_matching_display():
    first = _item("One", "1", ("New York Knicks", "NY"), "8.9")
    second = _item("Two", "2", ("San Antonio Spurs", "SA"), "8.9")
    first["value"], second["value"] = 8.904762, 8.9
    data = {"requestedSeason": {"displayName": "2026-27"}, "leaders": {"categories": [
        {"name": "assistsPerGame", "leaders": [first, second]}]}}
    assert [r["rank"] for r in parse_leaders(data, "nba", NOW)] == [1, 2]


def test_collect_throttle_missing_bad_fetch_and_stale_suppress(tmp_path):
    conn = db.connect(tmp_path / "rank.db")
    calls = []
    def get(url, **kwargs):
        calls.append(url)
        return Response()
    assert collect_player_rankings(conn, "nba", NOW, get=get) == 3
    assert collect_player_rankings(conn, "nba", "2026-12-05T17:20:00Z", get=get) == 0
    assert len(calls) == 1
    games = pd.DataFrame([{"id": 1, "league": "nba", "away_name": "New York Knicks", "away_abbr": "NYK",
                           "home_name": "San Antonio Spurs", "home_abbr": "SAS"}])
    items = ranking_signals(conn, games, "2026-12-05T17:40:00Z")[1]
    assert [(x["team"], x["player"], x["rank"]) for x in items] == [
        ("NYK", "One", 1), ("SAS", "Two", 1), ("SAS", "Three", 3)]
    assert ranking_signals(conn, games, "2026-12-05T19:01:00Z") == {}
    assert collect_player_rankings(conn, "nba", "2026-12-05T17:40:00Z", get=lambda *a, **k: None) == 0
    assert len(ranking_signals(conn, games, "2026-12-05T17:40:00Z")[1]) == 3
    # A coincidental code match does not override conflicting full team names.
    different = pd.DataFrame([{"id": 2, "league": "nba", "away_name": "Another NY Team", "away_abbr": "NYK",
                               "home_name": "Other Team", "home_abbr": "OTH"}])
    assert ranking_signals(conn, different, "2026-12-05T17:40:00Z") == {}


def test_rankings_are_informational_signal_without_changing_pick():
    decision = pd.DataFrame([{"game_id": 1, "market": "spread", "bet_side": "home"}])
    game = pd.DataFrame([{"id": 1, "league": "nba", "home_abbr": "SAS", "away_abbr": "NYK"}])
    empty = pd.DataFrame()
    item = {"team": "SAS", "player": "Two", "rank": 1, "category_key": "pointsPerGame",
            "category": "Points Per Game", "value": "30.5", "season": "2026-27", "captured_at": NOW}
    out = signals(decision, game, empty, empty, empty, empty, empty, empty, player_rankings={1: [item]})
    row = out[out.signal_kind == "player_rankings"].iloc[0]
    assert row.tone == "⚪" and row.side == "home"
    assert json.loads(row.signal_args)["items"] == [item]
