"""Game-time weather: ESPN venue + short forecast, Open-Meteo hourly numbers at kickoff for outdoor games."""

import pandas as pd

from actions_tracker import db, weather

NOW = "2026-11-15T12:00:00.000Z"
KICK = "2026-11-15T18:00:00.000Z"


class _R:
    def __init__(self, data, code=200):
        self._d, self.status_code = data, code

    def json(self):
        return self._d


def _get(url, params=None, **k):
    if "geocoding" in url:
        return _R({"results": [{"name": "Cleveland", "admin1": "Tennessee", "latitude": 35.1, "longitude": -84.8},
                               {"name": "Cleveland", "admin1": "Ohio", "latitude": 41.5, "longitude": -81.7}]})
    assert params["latitude"] == 41.5                      # the Ohio Cleveland, matched by state
    return _R({"hourly": {"time": ["2026-11-15T17:00", "2026-11-15T18:00"], "temperature_2m": [45, 46],
                          "precipitation_probability": [3, 4], "wind_speed_10m": [12, 14], "wind_gusts_10m": [20, 24]}})


def test_parse_venue_and_store_outdoor_and_indoor(tmp_path):
    ev = {"weather": {"displayValue": "Cloudy", "temperature": 47}}
    comp = {"venue": {"fullName": "Huntington Bank Field", "address": {"city": "Cleveland", "state": "OH"}, "indoor": False}}
    v = weather.parse_venue(ev, comp)
    assert v == {"venue": "Huntington Bank Field", "city": "Cleveland", "state": "OH", "indoor": False,
                 "neutral_site": None, "condition": "Cloudy", "temp_f": 47}
    c = db.connect(tmp_path / "a.db")
    db.upsert_games(c, [dict(id=1, league="nfl", start_time=KICK, home_abbr="CLE", away_abbr="HOU"),
                        dict(id=2, league="nfl", start_time=KICK, home_abbr="DET", away_abbr="NE")], "t")
    dome = dict(v, venue="Ford Field", city="Detroit", state="MI", indoor=True, temp_f=None, condition=None)
    assert weather.store_weather(c, {1: {"start_time": KICK, "venue": v}, 2: {"start_time": KICK, "venue": dome}},
                                 NOW, get=_get) == 2
    t = weather.weather_table(c, NOW).set_index("game_id")
    assert (t.loc[1, "temp_f"], t.loc[1, "precip_pct"], t.loc[1, "wind_mph"], t.loc[1, "gust_mph"]) == (46, 4, 14, 24)
    assert t.loc[2, "indoor"] == 1 and t.loc[2, "wind_mph"] is None or t.loc[2, "indoor"] == 1
    # refreshed at most hourly
    assert weather.store_weather(c, {1: {"start_time": KICK, "venue": v}}, "2026-11-15T12:30:00.000Z", get=_get) == 0


def test_explicit_neutral_venue_is_saved_without_assuming_missing_flags(tmp_path):
    c = db.connect(tmp_path / "venues.db")
    db.upsert_games(c, [dict(id=1, league="ncaaf", start_time=KICK, home_abbr="MIA", away_abbr="WF"),
                        dict(id=2, league="nfl", start_time=KICK, home_abbr="CLE", away_abbr="HOU")], "t")
    neutral = weather.parse_venue({}, {"neutralSite": True, "venue": {"fullName": "Bank of America Stadium", "address": {"city": "Charlotte", "state": "NC"}}})
    unknown = weather.parse_venue({}, {"venue": {"fullName": "Huntington Bank Field"}})
    assert weather.store_venues(c, {1: neutral, 2: unknown}, NOW) == 2
    table = weather.venue_table(c, NOW).set_index("game_id")
    assert table.loc[1, "venue"] == "Bank of America Stadium"
    assert table.loc[1, "neutral_site"] == 1
    assert pd.isna(table.loc[2, "neutral_site"])
    # A later feed without the neutral flag must not erase the last confirmed value.
    weather.store_venues(c, {1: dict(neutral, neutral_site=None)}, "2026-11-15T12:05:00.000Z")
    assert weather.venue_table(c, NOW).set_index("game_id").loc[1, "neutral_site"] == 1
    # A venue change without a new neutral flag must not carry the old flag to the new stadium.
    weather.store_venues(c, {1: unknown}, "2026-11-15T12:06:00.000Z")
    assert pd.isna(weather.venue_table(c, NOW).set_index("game_id").loc[1, "neutral_site"])
    neutral["neutral_site"] = False
    weather.store_venues(c, {1: neutral}, "2026-11-15T12:10:00.000Z")
    assert weather.venue_table(c, NOW).set_index("game_id").loc[1, "neutral_site"] == 0


def test_full_slate_batches_unique_outdoor_sites_and_retries_failed_locations(tmp_path):
    import sqlite3
    from collections import Counter
    from threading import Barrier, Lock

    path = tmp_path / "weather.db"
    c = db.connect(path)
    calls = Counter()
    lock = Lock()
    first_requests = Barrier(4, timeout=3)
    # Eight cities, each hosting several fixtures at the same kickoff.
    games = {i: {"start_time": KICK, "venue": {"venue": f"Field {i}", "city": str(i % 8),
                                                "state": "OH", "temp_f": 55}} for i in range(115)}
    def get(url, params, timeout):
        assert 0 < timeout <= 8
        if url == weather.GEO:
            city = params["name"]
            with lock:
                calls["geo", city] += 1
                initial = sum(calls.values()) <= 4
            if initial:
                first_requests.wait()
            if city == "7" and calls["geo", city] == 1:
                return _R({}, code=503)
            return _R({"results": [{"latitude": 40 + int(city), "longitude": -82, "admin1": "Ohio"}]})
        lat = params["latitude"]
        with lock:
            calls["forecast", lat] += 1
        if lat == 42:
            with sqlite3.connect(path, timeout=1) as other:
                other.execute("BEGIN IMMEDIATE")  # The collector released its prior SQLite write lock.
            return _R({"hourly": {"time": ["2026-11-15T18:00"], "wind_speed_10m": [{"bad": "value"}]}})
        return _R({"hourly": {"time": ["2026-11-15T18:00"], "wind_speed_10m": [14]}})

    assert weather.store_weather(c, games, NOW, get=get) == 115
    assert [calls["geo", str(i)] for i in range(8)] == [1] * 8
    assert sum(n for (kind, _), n in calls.items() if kind == "forecast") == 7
    assert tuple(c.execute("SELECT temp_f,wind_mph FROM game_weather WHERE game_id=2").fetchone()) == (55, None)
    assert weather.store_weather(c, games, NOW, get=get) == 0
    assert weather.store_weather(c, games, "2026-11-15T13:00:00.000Z", get=get) == 115
    assert calls["geo", "7"] == 2
    assert calls["geo", "1"] == 1
    assert c.execute("SELECT wind_mph FROM game_weather WHERE game_id=7").fetchone()[0] == 14


def test_slow_weather_stops_at_deadline_and_rotates_to_unattempted_games(tmp_path, monkeypatch):
    from collections import Counter
    from threading import Lock

    import requests

    c = db.connect(tmp_path / "weather.db")
    elapsed = 0
    starts = []
    guard = Lock()
    monkeypatch.setattr(weather, "monotonic", lambda: elapsed)
    pool = weather.ThreadPoolExecutor
    monkeypatch.setattr(weather, "ThreadPoolExecutor", lambda **kwargs: pool(max_workers=1))

    def timeout(url, params, timeout):
        nonlocal elapsed
        with guard:
            starts.append(int(params["name"]))
            elapsed += 13  # A simulated slow failure. No wall-clock waiting in this test.
        raise requests.Timeout()

    # Put the latest kickoffs first in input; the scheduler should cover the earliest first.
    games = {i: {"start_time": (pd.Timestamp(KICK) + pd.Timedelta(minutes=i)).isoformat(),
                 "venue": {"venue": "Field", "city": str(i), "temp_f": 52, "condition": "Cloudy"}}
             for i in reversed(range(60))}
    for hour in range(30):
        before = len(starts)
        now = (pd.Timestamp(NOW) + pd.Timedelta(hours=hour)).isoformat()
        scanned = weather.store_weather(c, games, now, get=timeout)
        assert scanned == len(starts) - before == 4  # No fifth request starts after the 40s deadline.
        stored = c.execute("SELECT game_id,temp_f,condition FROM game_weather").fetchall()
        assert {r[0] for r in stored} == set(starts)
        assert all(tuple(r)[1:] == (52, "Cloudy") for r in stored)
        if len(stored) == len(games):
            break
        assert max(Counter(starts).values()) == 1  # Even though old attempts have aged out each hour.
    assert len(stored) == len(games)
    assert set(starts[:4]) == set(range(4))


def test_postseason_headline_survives_a_venue_update_and_legacy_schema(tmp_path):
    c = db.connect(tmp_path / "bowl.db")
    c.execute("""CREATE TABLE game_venues(game_id INTEGER PRIMARY KEY, venue TEXT,
        city TEXT, state TEXT, neutral_site INTEGER, updated_at TEXT)""")
    db.upsert_games(c, [dict(id=1, league="ncaaf", start_time=KICK, home_abbr="BYU", away_abbr="IU")], NOW)
    comp = {"venue": {"fullName": "LaVell Edwards Stadium", "address": {"city": "Provo", "state": "UT"}},
            "notes": [{"type": "event", "headline": "College Football Playoff First Round Game"}]}
    regular = weather.parse_venue({"season": {"type": 2}}, comp)
    assert "event_title" not in regular
    playoff = weather.parse_venue({"season": {"type": 3}}, comp)
    weather.store_venues(c, {1: playoff}, NOW)
    weather.store_venues(c, {1: regular}, NOW)
    row = weather.venue_table(c, NOW).iloc[0]
    assert (row.event_title, row.venue, row.city, row.state) == (
        "College Football Playoff First Round Game", "LaVell Edwards Stadium", "Provo", "UT")
