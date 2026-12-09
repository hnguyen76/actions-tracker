"""Kalshi and Polymarket game winner markets: each team's price (the market's win chance) and the dollars traded.

Both are public APIs with no key. The phone reads them in its update run; each reading is matched to a tracked
game by date and team names and kept in data/private/prediction_markets.sqlite3, like the other split sources.
The dollars are the whole winner market's traded volume (Kalshi: contracts of $1 on both teams; Polymarket: USDC).
Neither publishes how much of it went on each team, so only the total is shown.
"""

import json
import logging
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from actions_tracker.config import TZ

_LOG = logging.getLogger(__name__)
KALSHI = "https://api.elections.kalshi.com/trade-api/v2/events"
KALSHI_SERIES = {"nfl": "KXNFLGAME", "nba": "KXNBAGAME", "ncaaf": "KXNCAAFGAME"}
POLYMARKET = "https://gamma-api.polymarket.com"
POLYMARKET_SPORTS = {"nfl": "nfl", "nba": "nba", "ncaaf": "cfb"}
SOURCES = {"kalshi": "Kalshi", "polymarket": "Polymarket"}
TIMEOUT = 15
_HEADERS = {"User-Agent": "actions-tracker/1.0"}
_SCHEMA = """CREATE TABLE IF NOT EXISTS observations (
    source TEXT NOT NULL, league TEXT NOT NULL, game_id INTEGER NOT NULL,
    away_abbr TEXT NOT NULL, home_abbr TEXT NOT NULL, start_time TEXT NOT NULL, captured_at TEXT NOT NULL,
    away_pct REAL NOT NULL, home_pct REAL NOT NULL, volume_usd REAL NOT NULL, source_url TEXT NOT NULL,
    PRIMARY KEY (source, league, game_id, captured_at))"""
_MONTHS = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV",
                                       "DEC"), start=1)}


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and number not in (float("inf"), float("-inf")) else None


def _words(name) -> list[str]:
    text = re.sub(r"[^a-z0-9 ]+", " ", str(name or "").lower().replace("&", " and ").replace("'", ""))
    return ["state" if word == "st" else word for word in text.split()]


def _fits(names, code, team_name, team_abbr) -> bool:
    """A market's team is the game's team when the codes agree, or every word of its name starts a word
    of the full team name ("Los Angeles C" fits "Los Angeles Clippers", "Montana St." fits "Montana State")."""
    if code and team_abbr and str(code).lower() == str(team_abbr).lower():
        return True
    full = _words(team_name)
    return any(words and all(any(f.startswith(w) for f in full) for w in words)
               for words in (_words(name) for name in names))


def _shares(away, home):
    """The two prices as one win-chance split of 100 (one decimal), or None."""
    if away is None or home is None or away < 0 or home < 0 or away + home <= 0:
        return None
    first = round(away / (away + home) * 100, 1)
    return first, round(100 - first, 1)


def _kalshi_price(market):
    bid, ask = _number(market.get("yes_bid_dollars")), _number(market.get("yes_ask_dollars"))
    if bid and ask and 0 < bid <= ask < 1:
        return (bid + ask) / 2
    return _number(market.get("last_price_dollars"))


def fetch_kalshi(league: str, get=requests.get) -> list[dict]:
    """Open winner markets: one event per game, titled "Away vs Home", one market per team."""
    series = KALSHI_SERIES.get(league)
    if not series:
        return []
    r = get(KALSHI, params={"series_ticker": series, "status": "open", "with_nested_markets": "true", "limit": 200},
            headers=_HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for event in r.json().get("events") or []:
        found = re.search(r"-(\d{2})([A-Z]{3})(\d{2})", event.get("event_ticker") or "")
        title = [part.strip() for part in str(event.get("title") or "").split(" vs ")]
        markets = event.get("markets") or []
        if not found or len(title) != 2 or len(markets) != 2 or found.group(2) not in _MONTHS:
            continue
        try:
            day = datetime(2000 + int(found.group(1)), _MONTHS[found.group(2)], int(found.group(3))).date()
        except ValueError:
            continue
        by_name = {str(m.get("yes_sub_title") or "").strip(): m for m in markets}
        if set(by_name) != set(title):
            continue
        teams = [by_name[name] for name in title]
        shares = _shares(*(_kalshi_price(m) for m in teams))
        volume = sum(_number(m.get("volume_fp")) or 0 for m in teams)
        if not shares:
            continue
        out.append({"source": "kalshi", "league": league, "day": day, "start": None,
                    "names": [[name] for name in title],
                    "codes": [str(m.get("ticker") or "").rsplit("-", 1)[-1] for m in teams],
                    "shares": shares, "volume_usd": round(volume, 2),
                    "source_url": f"https://kalshi.com/markets/{series.lower()}"})
    return out


def _polymarket_series(get) -> dict:
    r = get(f"{POLYMARKET}/sports", headers=_HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return {item.get("sport"): str(item.get("series")) for item in r.json() if isinstance(item, dict)}


def fetch_polymarket(league: str, get=requests.get, series: dict | None = None) -> list[dict]:
    """Game events of the league's series, newest first; the moneyline market holds both teams' prices."""
    sport = POLYMARKET_SPORTS.get(league)
    series_id = (series if series is not None else _polymarket_series(get)).get(sport)
    if not series_id:
        return []
    r = get(f"{POLYMARKET}/events", params={"series_id": series_id, "closed": "false", "limit": 100,
                                            "order": "startTime", "ascending": "false"},
            headers=_HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    out = []
    for event in r.json():
        teams = sorted(event.get("teams") or [], key=lambda t: t.get("ordering") != "away")
        moneyline = [m for m in event.get("markets") or [] if m.get("sportsMarketType") == "moneyline"]
        if not event.get("gameId") or len(teams) != 2 or len(moneyline) != 1 or not event.get("startTime"):
            continue
        market = moneyline[0]
        try:
            outcomes, prices = json.loads(market.get("outcomes") or "[]"), json.loads(market.get("outcomePrices") or "[]")
            start = datetime.fromisoformat(event["startTime"].replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        if len(outcomes) != 2 or len(prices) != 2:
            continue
        # The market lists its outcomes away first, like the title; a team's own name confirms each one.
        names = [[outcomes[i], teams[i].get("name"), teams[i].get("alias")] for i in range(2)]
        shares = _shares(*(_number(p) for p in prices))
        if not shares or market.get("closed") or max(shares) >= 99.5:
            continue
        out.append({"source": "polymarket", "league": league, "day": None, "start": start, "names": names,
                    "codes": [t.get("abbreviation") for t in teams], "shares": shares,
                    "volume_usd": round(_number(market.get("volumeNum")) or 0, 2),
                    "source_url": f"https://polymarket.com/event/{event.get('slug')}"})
    return out


def match(reading: dict, games: list[dict]):
    """(game, flipped) for the one tracked game this market is about, else None."""
    found = []
    for game in games:
        try:
            start = datetime.fromisoformat(game["start_time"].replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError):
            continue
        if reading["day"] is not None and start.astimezone(ZoneInfo(TZ)).date() != reading["day"]:
            continue
        if reading["start"] is not None and abs(start - reading["start"]) > timedelta(hours=3):
            continue
        sides = [(game.get("away_name"), game.get("away_abbr")), (game.get("home_name"), game.get("home_abbr"))]
        for flipped in (False, True):
            order = sides[::-1] if flipped else sides
            if all(_fits(reading["names"][i], reading["codes"][i], *order[i]) for i in range(2)):
                found.append((game, flipped))
                break
    return found[0] if len(found) == 1 else None


def _path(data_dir: Path) -> Path:
    return Path(data_dir) / "private" / "prediction_markets.sqlite3"


def store_readings(data_dir: Path, games: list[dict], readings: list[dict], captured_at: str) -> int:
    """Keep one row per matched game and capture time, before kickoff, when the price or volume moved."""
    rows = []
    for reading in readings:
        hit = match(reading, games)
        if not hit:
            continue
        game, flipped = hit
        if game["start_time"] <= captured_at:
            continue
        away, home = reading["shares"][::-1] if flipped else reading["shares"]
        rows.append((reading["source"], reading["league"], int(game["id"]), game["away_abbr"], game["home_abbr"],
                     game["start_time"], captured_at, away, home, reading["volume_usd"], reading["source_url"]))
    if not rows:
        return 0
    path = _path(data_dir)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    added = 0
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(_SCHEMA)
        for row in rows:
            last = db.execute("""SELECT away_pct, home_pct, volume_usd FROM observations
                                 WHERE source=? AND league=? AND game_id=? ORDER BY captured_at DESC LIMIT 1""",
                              row[:3]).fetchone()
            if last and tuple(last) == row[7:10]:
                continue
            db.execute("INSERT OR IGNORE INTO observations VALUES (?,?,?,?,?,?,?,?,?,?,?)", row)
            added += 1
    return added


def collect_prediction_markets(conn, data_dir, now, *, get=requests.get, leagues=("nfl", "nba", "ncaaf"), clock=None):
    """Read both markets for every tracked league with upcoming games. One failing source never stops the other."""
    from actions_tracker.public_boards import upcoming_public_games
    clock = clock or (lambda: datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"))
    current = datetime.fromisoformat(now.replace("Z", "+00:00"))
    added, series = 0, None
    for league in dict.fromkeys(leagues):
        games = upcoming_public_games(conn, current, league)
        if not games:
            continue
        for source in SOURCES:
            try:
                if source == "kalshi":
                    readings = fetch_kalshi(league, get)
                else:
                    series = series if series is not None else _polymarket_series(get)
                    readings = fetch_polymarket(league, get, series)
                added += store_readings(data_dir, games, readings, clock())
            except Exception as exc:  # an unavailable market must not interrupt the regular update
                _LOG.warning("%s %s chưa cập nhật được (%s).", SOURCES[source], league, type(exc).__name__)
    return added


def prediction_history(data_dir: Path, as_of: str) -> list[dict]:
    """Stored readings up to as_of, one row per side, shaped like the other split histories."""
    path = _path(data_dir)
    if not path.is_file():
        return []
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            db.row_factory = sqlite3.Row
            readings = [dict(r) for r in db.execute("SELECT * FROM observations WHERE captured_at<=? ORDER BY captured_at",
                                                    (as_of,))]
    except (sqlite3.Error, OSError) as exc:
        _LOG.warning("Chưa đọc được Kalshi/Polymarket (%s).", type(exc).__name__)
        return []
    rows = []
    for r in readings:
        if r["captured_at"] >= r["start_time"]:
            continue
        et_date = datetime.fromisoformat(r["start_time"].replace("Z", "+00:00")).astimezone(ZoneInfo(TZ)).date()
        for side in ("away", "home"):
            entry = f"{r['source']}-{r['league']}-{r['game_id']}-ml-{side}-{r['captured_at']}"
            rows.append({"kind": "prediction", "split_source": r["source"], "league": r["league"],
                         "game_id": r["game_id"], "away_abbr": r["away_abbr"], "home_abbr": r["home_abbr"],
                         "match": f"{r['away_abbr']}@{r['home_abbr']}", "start_time": r["start_time"],
                         "et_date": et_date.isoformat(), "market": "ml", "side": side,
                         "price_pct": r[f"{side}_pct"], "volume_usd": r["volume_usd"],
                         "captured_at": r["captured_at"], "source_updated_at": r["captured_at"],
                         "time_basis": "observed_utc", "source_url": r["source_url"],
                         "provider": SOURCES.get(r["source"], r["source"]), "entry_id": entry})
    return rows


def latest_prediction_splits(rows: list[dict]) -> dict:
    """{(game_id, "ml"): quote} from the newest complete reading of one source."""
    latest = {}
    for row in rows:
        key = row["game_id"], row["market"]
        if key not in latest or row["captured_at"] > latest[key]["captured_at"]:
            latest[key] = {"market": row["market"], "captured_at": row["captured_at"],
                           "source_updated_at": row["captured_at"], "time_basis": row["time_basis"],
                           "volume_usd": row["volume_usd"], "source_url": row["source_url"],
                           "provider": row["provider"], "sample_type": "exchange", "sides": {}}
        if row["captured_at"] == latest[key]["captured_at"]:
            latest[key]["sides"][row["side"]] = {"label": row.get(f"{row['side']}_abbr") or row["side"].title(),
                                                 "price_pct": row["price_pct"]}
    return {key: {**quote, "sides": [quote["sides"]["away"], quote["sides"]["home"]]}
            for key, quote in latest.items() if set(quote["sides"]) == {"away", "home"}}
