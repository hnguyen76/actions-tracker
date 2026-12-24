"""Public Consensus Picks on Covers' per-game pages during Contests maintenance."""

import html
import json
import logging
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta

import requests

from actions_tracker.matching import normalize
from actions_tracker.media_picks import _Tree
from actions_tracker.public_split_teams import board_team_code
from actions_tracker.split_http import error_label

_LOG = logging.getLogger(__name__)
_ORIGIN = "https://www.covers.com"
_SPORT = {"nfl": "football", "ncaaf": "football", "nba": "basketball"}
_MARKETS = {"Spread": "spread", "Moneyline": "ml", "Total": "total"}


def _events(page, league):
    # JSON-LD is public event metadata. Never follow a URL supplied by the page.
    prefix = f"{_ORIGIN}/sport/{_SPORT[league]}/{league}/matchup/"
    for script in re.finditer(r'<script\b[^>]*type="application/ld(?:\+|&#x2B;)json"[^>]*>(.*?)</script>', page,
                              flags=re.I | re.S):
        try:
            # The public matchup template currently appends a single extra closing brace.
            block = html.unescape(script[1]).strip()
            data, end = json.JSONDecoder().raw_decode(block)
            if block[end:].strip() not in ("", "}"):
                continue
            if (not isinstance(data, dict) or data.get("@type") != "SportsEvent" or
                    data.get("eventStatus", "").split("/")[-1] != "EventScheduled"):
                continue
            number = str(data["identifier"])
            base = prefix + number
            if not number.isdigit() or data["@id"] != base + "#event":
                continue
            stamp = data["startDate"]
            try:
                start = datetime.fromisoformat(stamp)
            except ValueError:
                start = datetime.strptime(stamp, "%m/%d/%Y %H:%M:%S %z")
            teams = tuple(normalize(data[side + "Team"]["name"]) for side in ("away", "home"))
            if all(teams) and start.utcoffset() is not None:
                yield (*teams, start), base + "/picks"
        except (KeyError, ValueError, TypeError, AttributeError):
            continue


def _market(card, game, league):
    names = [n.text() for n in card.walk(cls="covers-CoversPicks-marketName")]
    market = _MARKETS.get(names[0]) if len(names) == 1 else None
    bars = list(card.walk(cls="consensus-pick-progressBar"))
    if not market or len(bars) != 1:
        return None
    labels = [n.text() for n in card.walk(cls="th-label")]
    if market == "total":
        if labels != ["Over", "Under"]:
            return None
    elif [board_team_code(s, league) for s in labels] != [
            board_team_code(game[side + "_abbr"], league) for side in ("away", "home")]:
        return None
    values = []
    for side in ("away", "home"):
        nodes = list(bars[0].walk(cls="pick-team-" + side))
        if len(nodes) != 1:
            return None
        readings = list(nodes[0].walk("progress"))
        if len(readings) != 1:
            return None
        p = readings[0]
        value = p.attrs.get("value", "")
        if p.attrs.get("max") != "100" or not re.fullmatch(r"\d{1,3}", value) or p.text() != value + "%":
            return None
        values.append(int(value))
    if sum(values) == 100:
        return market, values


def _parse(page, game, league, event, url):
    if list(_events(page, league)) != [(event, url)]:
        return []
    start = page.find('id="consensus_picks"')
    if start < 0:
        return []
    fragment = page[start:].split('id="props"', 1)[0]
    root = _Tree("<section " + fragment).root
    markets = {}
    for card in root.walk("section", "covers-CoversTeamPage-GamePick"):
        pair = _market(card, game, league)
        if pair:
            market, values = pair
            markets[market] = values if market not in markets else None
    rows = []
    for market, values in markets.items():
        if not values:
            continue
        sides = ("over", "under") if market == "total" else ("away", "home")
        # The nearby best odds can be from different books and lines. They do not price these picks.
        for side, value in zip(sides, values):
            rows.append(dict(game_id=game["id"], source="covers", provider="Covers Consensus Picks",
                             source_url=url, market=market, side=side, picks_pct=value, pick_count=None,
                             sample_type="community", tickets_pct=None, money_pct=None, odds=None, line=None))
    return rows


def fetch_matchups(games, now, league, get_text):
    current = datetime.fromisoformat(now)
    by_event = defaultdict(list)
    for game in games:
        start = datetime.fromisoformat(game["start_time"])
        if game.get("league", "nfl") != league or not current < start <= current + timedelta(hours=36):
            continue
        teams = tuple(normalize(game.get(side + "_name")) for side in ("away", "home"))
        if all(teams):
            by_event[(*teams, start)].append(game)
    if not by_event:
        return []
    # A slow slate must leave time for the phone's other jobs and kickoff polls.
    deadline = time.monotonic() + 20
    board = get_text(f"{_ORIGIN}/picks/{league}")
    links = defaultdict(set)
    for event, url in _events(board, league):
        if event in by_event:
            links[event].add(url)
    rows = []
    for event in sorted(links, key=lambda k: k[2]):
        if time.monotonic() >= deadline:
            _LOG.warning("Covers %s tạm dừng sau 20 giây, ưu tiên các trận sắp bắt đầu.", league)
            break
        if len(by_event[event]) != 1 or len(links[event]) != 1:
            continue
        url, = links[event]
        game, = by_event[event]
        try:
            rows.extend(_parse(get_text(url), game, league, event, url))
        except (OSError, requests.RequestException) as exc:
            _LOG.warning("Covers %s trận %s (%s)", league, game["id"], error_label(exc))
    return rows
