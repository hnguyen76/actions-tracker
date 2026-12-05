import pandas as pd

from actions_tracker.analysis.team_rankings import team_rankings
from actions_tracker.playoffs import ncaaf_projection


def test_team_rankings_use_current_poll_and_conference_seeds_not_projection():
    now = "2026-12-05T16:00:00Z"
    games = pd.DataFrame([
        {"id": 1, "league": "ncaaf", "away_abbr": "WF", "away_name": "Wake Forest Demon Deacons", "home_abbr": "MIA", "home_name": "Miami (FL) Hurricanes"},
        {"id": 2, "league": "nba", "away_abbr": "BOS", "away_name": "Boston Celtics", "home_abbr": "NYK", "home_name": "New York Knicks"},
        {"id": 3, "league": "nfl", "away_abbr": "JAC", "away_name": "Jacksonville Jaguars", "home_abbr": "BUF", "home_name": "Buffalo Bills"},
    ])
    games["start_time"] = "2026-12-05T17:00:00Z"
    games["season"] = 2026
    def row(tid, name, abbr, conf, seed):
        return {"team_id": tid, "team": name, "abbr": abbr, "conference": conf, "seed": seed,
                "record": "9-2", "captured_at": now, "season": 2027 if conf in {"East", "West"} else 2026}
    tables = {
        "NCAAF_Standings": pd.DataFrame([row("1", "Wake Forest Demon Deacons", "WAKE", "ACC", 1), row("2", "Miami Hurricanes", "MIA", "ACC", 2)]),
        "NCAAF_Playoff": pd.DataFrame([{"team_id": "1", "rank": 7, "rank_source": "CFP", "rank_published_at": "2026-12-02T03:12Z", "projected_seed": 1},
                                       {"team_id": "2", "rank": 6, "rank_source": "CFP", "rank_published_at": "2026-12-02T03:12Z", "projected_seed": 9}]),
        "NBA_Standings": pd.DataFrame([row("3", "Boston Celtics", "BOS", "East", 4), row("4", "New York Knicks", "NY", "East", 2)]),
        "NFL_Standings": pd.DataFrame([row("5", "Jacksonville Jaguars", "JAX", "AFC", 5), row("6", "Buffalo Bills", "BUF", "AFC", 1)]),
    }
    out = team_rankings(games, tables, now)
    assert len(out) == 6
    ncaa = out[out.game_id == 1].set_index("side")
    assert (ncaa.loc["away", "rank"], ncaa.loc["home", "rank"]) == (7, 6)
    assert ncaa.loc["away", "rank_type"] == "CFP"
    assert ncaa.loc["away", "rank_published_at"] == "2026-12-02T03:12Z"
    nba = out[out.game_id == 2].set_index("side")
    assert (nba.loc["away", "rank"], nba.loc["home", "rank"]) == (4, 2)
    nfl = out[out.game_id == 3].set_index("side")
    assert (nfl.loc["away", "rank"], nfl.loc["home", "rank"]) == (5, 1)
    assert nfl.loc["home", "rank_type"] == "conference_seed"
    assert not nfl.loc["home", "is_stale"]


def test_missing_poll_type_and_unranked_are_not_fabricated():
    game = pd.DataFrame([{"id": 1, "league": "ncaaf", "away_abbr": "AAA", "home_abbr": "BBB",
                          "start_time": "2026-12-05T17:00:00Z"}])
    standings = pd.DataFrame([{"team_id": "1", "abbr": "AAA", "team": "Alpha", "seed": 1},
                              {"team_id": "2", "abbr": "BBB", "team": "Beta", "seed": 2}])
    polls = pd.DataFrame([{"team_id": "1", "rank": 12, "projected_seed": 4}])
    out = team_rankings(game, {"NCAAF_Standings": standings, "NCAAF_Playoff": polls}, "2026-12-05T16:00:00Z").set_index("side")
    assert out.loc["away", "rank_type"] == "ESPN poll"
    assert out.loc["away", "rank"] == 12
    assert pd.isna(out.loc["home", "rank"])
    assert out.loc["home", "is_stale"]


def test_old_games_never_get_current_rankings_and_old_cache_is_marked_stale():
    games = pd.DataFrame([{"id": 1, "league": "nfl", "away_abbr": "BUF", "home_abbr": "BUF",
                           "start_time": "2026-11-01T17:00:00Z"},
                          {"id": 2, "league": "nfl", "away_abbr": "BUF", "home_abbr": "BUF",
                           "start_time": "2026-12-05T17:00:00Z"}])
    rows = pd.DataFrame([{"team_id": "1", "abbr": "BUF", "seed": 1, "captured_at": "2026-12-04T16:00:00Z"}])
    out = team_rankings(games, {"NFL_Standings": rows}, "2026-12-05T16:00:00Z")
    assert set(out.game_id) == {2}
    assert out.is_stale.all()


def test_mismatched_or_unknown_season_is_stale_even_if_fetched_now():
    games = pd.DataFrame([{"id": 1, "league": "nba", "season": 2026, "away_abbr": "BOS", "home_abbr": "MIA",
                           "start_time": "2026-12-05T17:00:00Z"}])
    rows = pd.DataFrame([{"team_id": "1", "abbr": "BOS", "seed": 1, "season": 2026, "captured_at": "2026-12-05T16:00:00Z"},
                         {"team_id": "2", "abbr": "MIA", "seed": 2, "season": None, "captured_at": "2026-12-05T16:00:00Z"}])
    out = team_rankings(games, {"NBA_Standings": rows}, "2026-12-05T16:00:00Z")
    assert out.is_stale.all()


def test_ncaaf_projection_retains_poll_provenance():
    rows = [{"team_id": "1", "conference": "ACC", "record": "10-1", "conf_record": "7-1", "point_diff": 100,
             "wins": 10, "losses": 1, "ties": 0}]
    ranking = {"id": "1", "type": "ap", "lastUpdated": "2026-11-29T22:14Z",
               "ranks": [{"team": {"id": "1"}, "current": 5}]}
    out = ncaaf_projection(rows, ranking)
    assert out[0]["rank"] == 5 and out[0]["rank_source"] == "AP"
    assert out[0]["rank_published_at"] == "2026-11-29T22:14Z"


def test_build_tables_passes_game_season_to_rankings(tmp_path):
    from actions_tracker import db
    from actions_tracker.analysis import build_tables
    from actions_tracker.playoffs import _save

    conn = db.connect(tmp_path / "rankings.db")
    now = "2026-12-05T16:00:00Z"
    conn.execute("INSERT INTO games(id, league, season, start_time, away_abbr, home_abbr) VALUES (?, ?, ?, ?, ?, ?)",
                 (10, "nba", 2026, "2026-12-05T17:00:00Z", "BOS", "MIA"))
    rows = [{"league": "nba", "team_id": str(i), "abbr": abbr, "team": abbr, "seed": i,
             "conference": "East", "season": 2027, "captured_at": now}
            for i, abbr in enumerate(("BOS", "MIA"), 1)]
    _save(conn, "nba", rows, rows, now)
    ranked = build_tables(conn, now)["Team_Rankings"]
    assert len(ranked) == 2 and not ranked.is_stale.any()
