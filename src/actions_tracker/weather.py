"""Game-time weather for upcoming football games (free sources, no key).

ESPN's scoreboard already says where a game is played and whether the stadium is indoors, plus a short
forecast (temperature, condition). For outdoor games the hourly forecast at kickoff (temperature, chance of
rain, wind, gusts) comes from Open-Meteo, geocoded from the stadium's city/state and cached.
"""

import math
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import pandas as pd
import requests

GEO = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
HTTP_TIMEOUT = 5
SCAN_SECONDS = 40  # allow the last in-flight call to finish within its socket timeout
REFRESH_H = 1.0  # a game's forecast is refreshed at most hourly
WEATHER_COLS = ["game_id", "venue", "city", "state", "indoor", "condition", "temp_f", "precip_pct", "wind_mph",
                "gust_mph", "updated_at"]
STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
          "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
          "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
          "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
          "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
          "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
          "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
          "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
          "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
          "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming"}


def parse_venue(event: dict, comp: dict) -> dict:
    v = comp.get("venue") or {}
    w = event.get("weather") or comp.get("weather") or {}
    addr = v.get("address") or {}
    neutral = comp.get("neutralSite")
    event_title = None
    if (event.get("season") or {}).get("type") == 3:
        event_title = next((note["headline"].strip() for note in comp.get("notes") or []
                            if note.get("type") == "event" and isinstance(note.get("headline"), str)
                            and note["headline"].strip()), None)
    return {**({"event_title": event_title} if event_title else {}), "venue": v.get("fullName"), "city": addr.get("city"), "state": addr.get("state"),
            "neutral_site": neutral if isinstance(neutral, bool) else None,
            "indoor": bool(v.get("indoor")), "condition": w.get("displayValue"),
            "temp_f": w.get("temperature")}


def _venue_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS game_venues(
        game_id INTEGER PRIMARY KEY, venue TEXT, city TEXT, state TEXT,
        neutral_site INTEGER, updated_at TEXT, event_title TEXT)""")
    if not any(row[1] == "event_title" for row in conn.execute("PRAGMA table_info(game_venues)")):
        conn.execute("ALTER TABLE game_venues ADD COLUMN event_title TEXT")


def store_venues(conn: sqlite3.Connection, games: dict, now: str) -> int:
    """Save ESPN's explicit neutral-site flag without guessing from the venue."""
    _venue_schema(conn)
    done = 0
    for gid, v in games.items():
        if not isinstance(v, dict):
            continue
        neutral = v.get("neutral_site")
        neutral = int(neutral) if isinstance(neutral, bool) else None
        if not any(v.get(k) for k in ("venue", "city", "state", "event_title")) and neutral is None:
            continue
        conn.execute("""INSERT INTO game_venues(game_id, venue, city, state, neutral_site, updated_at, event_title)
            VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(game_id) DO UPDATE SET
            venue=COALESCE(excluded.venue, game_venues.venue),
            city=COALESCE(excluded.city, game_venues.city),
            state=COALESCE(excluded.state, game_venues.state),
            neutral_site=CASE
                WHEN excluded.neutral_site IS NOT NULL THEN excluded.neutral_site
                WHEN excluded.venue IS NOT NULL AND game_venues.venue IS NOT NULL
                     AND excluded.venue != game_venues.venue THEN NULL
                ELSE game_venues.neutral_site END,
            updated_at=excluded.updated_at,
            event_title=COALESCE(excluded.event_title, game_venues.event_title)""",
            (gid, v.get("venue"), v.get("city"), v.get("state"), neutral, now, v.get("event_title")))
        done += 1
    conn.commit()
    return done


def venue_table(conn: sqlite3.Connection, now: str) -> pd.DataFrame:
    _venue_schema(conn)
    since = (pd.Timestamp(now) - pd.Timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    rows = conn.execute("SELECT v.* FROM game_venues v JOIN games g ON g.id = v.game_id WHERE g.start_time >= ?",
                        (since,)).fetchall()
    return pd.DataFrame([dict(r) for r in rows],
                        columns=["game_id", "venue", "city", "state", "neutral_site", "updated_at", "event_title"])


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS game_weather(
        game_id INTEGER PRIMARY KEY, venue TEXT, city TEXT, state TEXT, indoor INTEGER, condition TEXT,
        temp_f REAL, precip_pct REAL, wind_mph REAL, gust_mph REAL, updated_at TEXT)""")
    conn.execute("CREATE TABLE IF NOT EXISTS geo_cache(city TEXT, state TEXT, lat REAL, lon REAL, PRIMARY KEY(city, state))")


def _number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def _geocode(city, state, get):
    r = get(GEO, params={"name": city, "count": 10, "country": "US"}, timeout=HTTP_TIMEOUT)
    if r.status_code != 200:
        return None
    hits = (r.json() or {}).get("results") or []
    want = STATES.get(state.upper(), state)
    for hit in hits:
        if not isinstance(hit, dict) or (want and hit.get("admin1") != want):
            continue
        lat, lon = _number(hit.get("latitude")), _number(hit.get("longitude"))
        if lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon
    return None


def _forecast(lat, lon, kickoff: str, get):
    r = get(FORECAST, timeout=HTTP_TIMEOUT, params={
        "latitude": lat, "longitude": lon, "timezone": "UTC", "forecast_days": 7,
        "hourly": "temperature_2m,precipitation_probability,wind_speed_10m,wind_gusts_10m",
        "temperature_unit": "fahrenheit", "wind_speed_unit": "mph"})
    if r.status_code != 200:
        return {}
    h = (r.json() or {}).get("hourly") or {}
    times = h.get("time") or []
    target = pd.Timestamp(kickoff).tz_convert("UTC").floor("h").strftime("%Y-%m-%dT%H:%M")
    if not isinstance(times, list) or target not in times:
        return {}
    i = times.index(target)
    metrics = {"temp_f": "temperature_2m", "precip_pct": "precipitation_probability",
               "wind_mph": "wind_speed_10m", "gust_mph": "wind_gusts_10m"}
    result = {}
    for metric, key in metrics.items():
        values = h.get(key)
        if isinstance(values, list) and i < len(values) and _number(values[i]) is not None:
            result[metric] = values[i]
    return result


def store_weather(conn: sqlite3.Connection, games: dict, now: str, get=requests.get) -> int:
    """Fetch uncached outdoor forecasts concurrently, then save ESPN's venue and best available weather."""
    _schema(conn)
    conn.commit()  # Earlier collection steps can have pending writes; release them before external I/O.
    fresh_after = (pd.Timestamp(now) - pd.Timedelta(hours=REFRESH_H)).isoformat()
    if not games:
        return 0
    placeholders = ",".join("?" for _ in games)
    history = conn.execute(f"""SELECT game_id, julianday(updated_at), julianday(updated_at) > julianday(?)
                               FROM game_weather WHERE game_id IN ({placeholders})""", (fresh_after, *games))
    last = {gid: (updated or 0, bool(fresh)) for gid, updated, fresh in history}
    candidates = [(gid, g) for gid, g in games.items() if not last.get(gid, (0, False))[1] and (g.get("venue") or {}).get("venue")]
    # Cold games first, then the oldest attempt. Kickoff breaks ties within each group.
    due = sorted(candidates, key=lambda item: (last.get(item[0], (0, False))[0], item[1]["start_time"], item[0]))
    if not due:
        return 0
    locations = {(city, state or ""): (lat, lon) for city, state, lat, lon in conn.execute(
        "SELECT city,state,lat,lon FROM geo_cache WHERE lat IS NOT NULL AND lon IS NOT NULL")}
    outdoor = {}
    for _, game in due:
        v = game["venue"]
        if not v.get("indoor") and v.get("city"):
            outdoor.setdefault((v["city"], v.get("state") or ""), {})[game["start_time"]] = None

    deadline = monotonic() + SCAN_SECONDS

    def fetch(place):
        bad_response = (requests.RequestException, ValueError, KeyError, TypeError, AttributeError, OverflowError)
        if monotonic() >= deadline:
            return place, None, {}
        coords = locations.get(place)
        try:
            if coords is None:
                coords = _geocode(*place, get)
        except bad_response:
            pass
        if not coords:
            # This city was attempted. Use ESPN for its fixtures and let the next poll try other cities first.
            return place, None, {(place, kickoff): {} for kickoff in outdoor[place]}
        forecasts = {}
        for kickoff in outdoor[place]:
            if monotonic() >= deadline:
                break
            try:
                forecasts[place, kickoff] = _forecast(*coords, kickoff, get)
            except bad_response:
                forecasts[place, kickoff] = {}
        return place, coords, forecasts

    readings = {}
    new_locations = []
    # Worker threads do network I/O only. SQLite stays on its owner thread.
    with ThreadPoolExecutor(max_workers=4) as workers:
        for place, coords, forecasts in workers.map(fetch, outdoor):
            readings.update(forecasts)
            if coords and place not in locations:
                new_locations.append((*place, *coords))
    rows = []
    for gid, g in due:
        v = g["venue"]
        place = (v.get("city"), v.get("state") or "")
        if not v.get("indoor") and v.get("city") and (place, g["start_time"]) not in readings:
            continue  # Its request never started. Retain the cache and its place in the next scan.
        fc = {} if v.get("indoor") else readings.get((place, g["start_time"]), {})
        rows.append((gid, v["venue"], v.get("city"), v.get("state"), int(bool(v.get("indoor"))), v.get("condition"),
                     fc.get("temp_f", v.get("temp_f")), fc.get("precip_pct"), fc.get("wind_mph"), fc.get("gust_mph"), now))
    with conn:
        conn.executemany("INSERT OR REPLACE INTO geo_cache VALUES (?,?,?,?)", new_locations)
        before = conn.total_changes
        conn.executemany("""INSERT INTO game_weather VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(game_id) DO UPDATE SET venue=excluded.venue, city=excluded.city, state=excluded.state,
            indoor=excluded.indoor, condition=excluded.condition, temp_f=excluded.temp_f,
            precip_pct=excluded.precip_pct, wind_mph=excluded.wind_mph, gust_mph=excluded.gust_mph,
            updated_at=excluded.updated_at WHERE julianday(excluded.updated_at)>julianday(game_weather.updated_at)""", rows)
    return conn.total_changes - before


def weather_table(conn: sqlite3.Connection, now: str) -> pd.DataFrame:
    _schema(conn)
    since = (pd.Timestamp(now) - pd.Timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    rows = conn.execute("SELECT w.* FROM game_weather w JOIN games g ON g.id = w.game_id WHERE g.start_time >= ?",
                        (since,)).fetchall()
    return pd.DataFrame([dict(r) for r in rows], columns=WEATHER_COLS)
