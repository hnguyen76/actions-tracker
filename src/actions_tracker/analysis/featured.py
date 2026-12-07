"""A primetime placement requested for one game. It has no betting or grading effect."""

import pandas as pd

from actions_tracker.config import TZ


# Dallas at Seattle on Monday Night Football, December 7, 2026.
MONDAY_NIGHT_GAME = 291021


def featured_markets(games: pd.DataFrame, now: str, sources: dict) -> pd.DataFrame:
    game = games[games["game_id"] == MONDAY_NIGHT_GAME] if not games.empty else games
    if game.empty:
        return pd.DataFrame()
    fixture = game.iloc[0]
    start = pd.Timestamp(fixture.start_time)
    observed = pd.Timestamp(now)
    if (start <= observed or start.tz_convert(TZ).date() != observed.tz_convert(TZ).date()
            or fixture.league != "nfl" or (fixture.away_abbr, fixture.home_abbr) != ("DAL", "SEA")):
        return pd.DataFrame()
    rows = []
    for market in ("spread", "total", "ml"):
        key = (MONDAY_NIGHT_GAME, market)
        splits = {source: quotes[key] for source, quotes in sources.items() if key in quotes}
        if market == "ml" and not splits:
            continue
        rows.append({
            "game_id": MONDAY_NIGHT_GAME, "market": market, "league": fixture.league,
            "start_time": fixture.start_time, "away_name": fixture.away_name, "home_name": fixture.home_name,
            "away_abbr": fixture.away_abbr, "home_abbr": fixture.home_abbr,
            "espn_event_id": fixture.espn_event_id,
            "splits": splits,
        })
    return pd.DataFrame(rows)
