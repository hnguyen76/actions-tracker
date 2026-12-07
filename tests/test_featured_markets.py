import pandas as pd

from actions_tracker.analysis.featured import featured_markets


def test_mnf_only_features_the_selected_game_and_latest_pregame_market_data():
    games = pd.DataFrame([
        dict(game_id=291021, league="nfl", away_abbr="DAL", home_abbr="SEA", away_name="Dallas",
             home_name="Seattle", espn_event_id="401873108", start_time="2026-12-08T01:15:00Z"),
        dict(game_id=291020, league="nfl", away_abbr="HOU", home_abbr="PIT", away_name="Houston",
             home_name="Pittsburgh", espn_event_id="1234", start_time="2026-12-08T01:15:00Z"),
    ])
    sources = {"yahoo": {(291021, "spread"): {"sides": [{"label": "DAL"}]},
                         (291020, "total"): {"sides": [{"label": "Over"}]}},
               "fliff": {(291021, "total"): {"sides": [{"label": "Under"}]}}}
    result = featured_markets(games, "2026-12-07T23:20:00Z", sources).to_dict("records")
    assert [(r["game_id"], r["market"], list(r["splits"])) for r in result] == [
        (291021, "spread", ["yahoo"]), (291021, "total", ["fliff"])]
    assert "stake_u" not in result[0]
    sources["fliff"][(291021, "ml")] = {"sides": [{"label": "DAL"}, {"label": "SEA"}]}
    extra = featured_markets(games, "2026-12-07T23:20:00Z", sources).iloc[-1]
    assert (extra.market, extra.away_abbr, extra.home_abbr, list(extra.splits)) == ("ml", "DAL", "SEA", ["fliff"])
    assert featured_markets(games, "2026-12-07T01:15:00Z", sources).empty  # December 6 in Seattle/ET.
    assert featured_markets(games, "2026-12-08T01:15:00Z", sources).empty
    assert featured_markets(games.iloc[1:], "2026-12-07T23:20:00Z", sources).empty
