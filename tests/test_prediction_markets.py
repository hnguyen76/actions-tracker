"""Kalshi and Polymarket winner markets: parsing, matching to tracked games, storing and the split quote."""

import json
from datetime import date, datetime, timezone

from actions_tracker import prediction_markets as pm


class R:
    def __init__(self, data):
        self._data, self.status_code = data, 200

    def json(self):
        return self._data

    def raise_for_status(self):
        return None


def kalshi_event(ticker="KXNFLGAME-26DEC14MINNE", title="Minnesota vs New England",
                 teams=(("Minnesota", "MIN", "0.68", "0.69", "500000"), ("New England", "NE", "0.31", "0.32", "287000"))):
    return {"event_ticker": ticker, "title": title, "markets": [
        {"ticker": f"{ticker}-{code}", "yes_sub_title": name, "yes_bid_dollars": bid, "yes_ask_dollars": ask,
         "last_price_dollars": bid, "volume_fp": volume} for name, code, bid, ask, volume in teams]}


def poly_event(start="2026-12-15T01:15:00Z", away=("Vikings", "min"), home=("Patriots", "ne"),
               prices=("0.66", "0.34"), volume=1250000.5, closed=False):
    return {"gameId": 77, "slug": "nfl-min-ne-2026-12-14", "startTime": start,
            "teams": [{"name": home[0], "abbreviation": home[1], "ordering": "home"},
                      {"name": away[0], "abbreviation": away[1], "ordering": "away"}],
            "markets": [{"sportsMarketType": "spreads"},
                        {"sportsMarketType": "moneyline", "outcomes": json.dumps([away[0], home[0]]),
                         "outcomePrices": json.dumps(list(prices)), "volumeNum": volume, "closed": closed}]}


GAMES = [
    {"id": 11, "league": "nfl", "away_name": "Minnesota Vikings", "away_abbr": "MIN",
     "home_name": "New England Patriots", "home_abbr": "NE", "start_time": "2026-12-15T01:15:00+00:00"},
    {"id": 12, "league": "nfl", "away_name": "Los Angeles Rams", "away_abbr": "LAR",
     "home_name": "Los Angeles Chargers", "home_abbr": "LAC", "start_time": "2026-12-14T21:25:00+00:00"},
]


def test_kalshi_reads_both_teams_mid_price_and_total_volume():
    seen = {}

    def get(url, params=None, **k):
        seen.update(params)
        return R({"events": [kalshi_event(), kalshi_event(ticker="KXNFLGAME-BAD", title="A vs B"),
                             kalshi_event(title="Minnesota vs Somebody")]})
    [reading] = pm.fetch_kalshi("nfl", get)
    assert seen["series_ticker"] == "KXNFLGAME" and seen["status"] == "open"
    assert reading["day"] == date(2026, 12, 14)
    assert reading["codes"] == ["MIN", "NE"]
    assert reading["shares"] == (68.5, 31.5)
    assert reading["volume_usd"] == 787000
    assert pm.fetch_kalshi("mlb", get) == []


def test_polymarket_reads_the_moneyline_away_first_and_skips_settled_prices():
    series = {"nfl": "12185"}
    events = [poly_event(), poly_event(prices=("0.999", "0.001")), poly_event(closed=True)]
    [reading] = pm.fetch_polymarket("nfl", lambda url, params=None, **k: R(events), series)
    assert reading["start"] == datetime(2026, 12, 15, 1, 15, tzinfo=timezone.utc)
    assert reading["codes"] == ["min", "ne"]
    assert reading["shares"] == (66.0, 34.0)
    assert reading["volume_usd"] == 1250000.5
    assert reading["source_url"].endswith("nfl-min-ne-2026-12-14")
    assert pm.fetch_polymarket("nba", lambda *a, **k: R(events), series) == []


def test_match_needs_one_game_and_allows_a_flipped_market():
    kalshi = {"day": date(2026, 12, 14), "start": None, "names": [["Minnesota"], ["New England"]],
              "codes": ["MIN", "NE"]}
    assert pm.match(kalshi, GAMES) == (GAMES[0], False)
    flipped = {**kalshi, "names": [["New England"], ["Minnesota"]], "codes": ["NE", "MIN"]}
    assert pm.match(flipped, GAMES) == (GAMES[0], True)
    assert pm.match({**kalshi, "day": date(2026, 12, 15)}, GAMES) is None
    # "Los Angeles R" must not fit the Chargers: the code or a full-name prefix decides.
    rams = {"day": date(2026, 12, 14), "start": None, "names": [["Los Angeles R"], ["Los Angeles C"]],
            "codes": ["", ""]}
    assert pm.match(rams, GAMES) == (GAMES[1], False)
    late = {"day": None, "start": datetime(2026, 12, 15, 5, 30, tzinfo=timezone.utc),
            "names": [["Vikings"], ["Patriots"]], "codes": [None, None]}
    assert pm.match(late, GAMES) is None
    assert pm._fits(["Montana St."], None, "Montana State Bobcats", "MTST")


def test_store_keeps_pregame_changes_only_and_history_builds_the_ml_quote(tmp_path):
    reading = {"source": "kalshi", "league": "nfl", "day": date(2026, 12, 14), "start": None,
               "names": [["New England"], ["Minnesota"]], "codes": ["NE", "MIN"], "shares": (31.5, 68.5),
               "volume_usd": 787000, "source_url": "https://kalshi.com/markets/kxnflgame"}
    assert pm.store_readings(tmp_path, GAMES, [reading], "2026-12-14T20:00:00Z") == 1
    assert pm.store_readings(tmp_path, GAMES, [reading], "2026-12-14T21:00:00Z") == 0      # unchanged
    moved = {**reading, "shares": (30.0, 70.0), "volume_usd": 900000}
    assert pm.store_readings(tmp_path, GAMES, [moved], "2026-12-14T22:00:00Z") == 1
    assert pm.store_readings(tmp_path, GAMES, [{**moved, "volume_usd": 1}], "2026-12-15T02:00:00Z") == 0  # kicked off
    rows = pm.prediction_history(tmp_path, "2026-12-14T21:30:00Z")
    assert [(r["side"], r["price_pct"]) for r in rows] == [("away", 68.5), ("home", 31.5)]
    quotes = pm.latest_prediction_splits(pm.prediction_history(tmp_path, "2026-12-15T00:00:00Z"))
    quote = quotes[(11, "ml")]
    assert quote["sides"] == [{"label": "MIN", "price_pct": 70.0}, {"label": "NE", "price_pct": 30.0}]
    assert (quote["volume_usd"], quote["provider"], quote["sample_type"]) == (900000, "Kalshi", "exchange")
    assert pm.prediction_history(tmp_path / "none", "2026-12-15T00:00:00Z") == []


def test_one_failing_market_does_not_stop_the_other(tmp_path, monkeypatch):
    from actions_tracker import public_boards
    monkeypatch.setattr(public_boards, "upcoming_public_games", lambda conn, current, league: GAMES)

    def get(url, params=None, **k):
        if "kalshi" in url:
            raise OSError("down")
        if url.endswith("/sports"):
            return R([{"sport": "nfl", "series": "12185"}])
        return R([poly_event()])
    added = pm.collect_prediction_markets(None, tmp_path, "2026-12-14T12:00:00Z", get=get, leagues=("nfl",),
                                          clock=lambda: "2026-12-14T12:00:01Z")
    assert added == 1
    [row] = pm.latest_prediction_splits(pm.prediction_history(tmp_path, "2026-12-14T13:00:00Z")).values()
    assert row["provider"] == "Polymarket" and row["sides"][0] == {"label": "MIN", "price_pct": 66.0}
