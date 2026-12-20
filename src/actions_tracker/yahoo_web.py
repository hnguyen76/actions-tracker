"""Read full-game Public Bet % from the ordinary Yahoo Sports website."""

import json
import logging
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

import requests

from actions_tracker.public_split_teams import board_team_code
from actions_tracker.public_boards import upcoming_public_games
from actions_tracker.yahoo_splits import store_yahoo_splits

BOARD_URL = "https://sports.yahoo.com/nfl/odds/"
_BOARDS = {"nfl": BOARD_URL, "nba": "https://sports.yahoo.com/nba/odds/",
           "ncaaf": "https://sports.yahoo.com/college-football/odds/"}
_EVENT_URL = re.compile(r"https://sports\.yahoo\.com/(nfl|nba|ncaaf)/[a-z0-9()-]+-(\d{10,12})/")
_MARKETS = {"SPREAD": "spread", "MONEY_LINE": "ml", "OVER_UNDER": "total"}
_LOG = logging.getLogger(__name__)


class _Page(HTMLParser):
    """Read the JSON data shipped with the page for its own Odds tab."""

    def __init__(self):
        super().__init__()
        self.in_script = False
        self.chunks = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.in_script = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False

    def handle_data(self, text):
        prefix = "self.__next_f.push("
        if not self.in_script or not text.startswith(prefix):
            return
        try:
            data, _ = json.JSONDecoder().raw_decode(text[len(prefix):])
        except ValueError:
            return
        if isinstance(data, list) and len(data) == 2 and data[0] == 1 and isinstance(data[1], str):
            self.chunks.append(data[1])


def _page_games(html):
    page = _Page()
    page.feed(html)
    page.close()
    # A single JSON record may span several inline script tags.
    for line in "".join(page.chunks).splitlines():
        payload = line.partition(":")[2]
        if '"gameId"' not in payload or not payload.startswith(("[", "{")):
            continue
        try:
            stack = [json.loads(payload)]
        except ValueError:
            continue
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                if isinstance(item.get("awayTeam"), dict) and isinstance(item.get("homeTeam"), dict):
                    yield item
                stack.extend(item.values())


def _utc(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Missing time zone")
    return dt.astimezone(timezone.utc)


def _game_info(item, league="nfl"):
    if item.get("status") != "PREGAME" or not isinstance(item.get("alias"), dict):
        return None
    url = item["alias"].get("url")
    match = _EVENT_URL.fullmatch(url) if isinstance(url, str) else None
    if not match or match[1] != league or item.get("gameId") != f"{league}.g.{match[2]}":
        return None
    teams = [board_team_code(item[k].get("abbreviation"), league) for k in ("awayTeam", "homeTeam")]
    if not all(teams) or teams[0] == teams[1] or not isinstance(item.get("startTime"), str):
        return None
    try:
        kickoff = _utc(item["startTime"])
    except ValueError:
        return None
    return (teams[0], teams[1], kickoff), url


def _quote(option, market, team_ids):
    if not isinstance(option, dict) or option.get("status") != "AVAILABLE":
        raise ValueError("Unavailable selection")
    tickets = float(option["wagerPercentage"])
    money = float(option["stakePercentage"])
    odds = option["americanOdds"]
    if not (0 <= tickets <= 100 and 0 <= money <= 100 and type(odds) is int and abs(odds) >= 100):
        raise ValueError("Invalid split or odds")
    line = None
    if market in ("total", "spread"):
        detail, = option["optionDetails"]
        line = float(detail["value"])
        if not math.isfinite(line):
            raise ValueError("Invalid points")
    if market == "total":
        side = detail["key"]
        if side not in ("under", "over") or line <= 0:
            raise ValueError("Invalid total")
    else:
        if market == "spread" and detail["key"] != "points":
            raise ValueError("Invalid spread")
        team, = option["teamIds"]
        side = team_ids[team]
    return dict(market=market, side=side, line=line, odds=odds, tickets_pct=tickets, money_pct=money)


def _market_pair(bet, market, team_ids):
    try:
        first, second = [_quote(o, market, team_ids) for o in bet["options"]]
    except (KeyError, TypeError, ValueError):
        return []
    if first["side"] == second["side"]:
        return []
    if market == "spread" and first["line"] != -second["line"]:
        return []
    if market == "total" and first["line"] != second["line"]:
        return []
    if any(abs(first[k] + second[k] - 100) > 0.1 for k in ("tickets_pct", "money_pct")):
        return []
    return sorted((first, second), key=lambda r: r["side"])


def parse_yahoo_game(html, game_key, source_url, league="nfl"):
    markets = {}
    for game in _page_games(html):
        if _game_info(game, league) != (game_key, source_url) or not isinstance(game.get("bets"), list):
            continue
        ids = {game["awayTeam"].get("teamId"): "away", game["homeTeam"].get("teamId"): "home"}
        if len(ids) != 2 or None in ids:
            continue
        for bet in game["bets"]:
            if not isinstance(bet, dict) or bet.get("provider") != "ACTION_NETWORK":
                continue
            market = _MARKETS.get(bet.get("type"))
            if not market or bet.get("eventState") != "PREGAME" or bet.get("status") != "AVAILABLE":
                continue
            pair = _market_pair(bet, market, ids)
            if pair:
                # Multiple different lines in the same market make this board ambiguous.
                markets[market] = pair if markets.get(market, pair) == pair else []
    return [quote for pair in markets.values() for quote in pair]


def _get(url):
    response = requests.get(url, timeout=8, allow_redirects=False)
    if response.status_code != 200:
        raise requests.HTTPError(f"Yahoo Sports returned HTTP {response.status_code}")
    return response.text


def _clock():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def collect_yahoo_splits(conn, data_dir: Path, now: str, *, get_text=None, clock=None,
                         leagues=("nfl", "nba", "ncaaf"), candidates=None, count_confirmed=False) -> int:
    """Read only the Yahoo event links that match locally scheduled games."""
    current = _utc(now)
    fetch = get_text or _get
    clock = clock or _clock
    targets = []
    for league, board in _BOARDS.items():
        if league not in leagues:
            continue
        tracked = {}
        games = upcoming_public_games(conn, current, league) if candidates is None else candidates.get(league, ())
        for game in games:
            key = (board_team_code(game["away_abbr"], league), board_team_code(game["home_abbr"], league),
                   _utc(game["start_time"]))
            tracked[key] = None if key in tracked else game
        if not tracked:
            continue
        try:
            matches = {_game_info(item, league) for item in _page_games(fetch(board))}
        except (requests.RequestException, ValueError) as exc:
            _LOG.warning("Yahoo Sports %s unavailable (%s)", league, type(exc).__name__)
            continue
        urls = {}
        for match in matches:
            if match and tracked.get(match[0]):
                key, url = match
                urls[key] = url if key not in urls else None
        targets.extend((league, tracked[key], key, url) for key, url in urls.items() if url)

    def scan(target):
        league, game, key, url = target
        try:
            rows = parse_yahoo_game(fetch(url), key, url, league)
            return game, rows, clock(), url
        except (requests.RequestException, ValueError) as exc:
            _LOG.warning("Yahoo Sports skipped %s (%s)", url, type(exc).__name__)
            return game, [], None, url

    changed = 0
    with ThreadPoolExecutor(max_workers=3) as workers:
        for game, rows, observed, url in workers.map(scan, targets):
            if rows and current <= _utc(observed) < _utc(game["start_time"]):
                changed += store_yahoo_splits(data_dir, game, rows, bets_captured_at=observed,
                                              money_captured_at=observed, source_url=url, provider="Action Network",
                                              count_confirmed=count_confirmed)
    return changed
