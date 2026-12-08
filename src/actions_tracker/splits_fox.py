"""Read full-game betting breakdowns published on FOX Sports game pages."""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.parse import urljoin

import requests

from actions_tracker.media_picks import _Tree
from actions_tracker.public_split_teams import board_team_code

BOARD = "https://www.foxsports.com/betting/nfl"
_SECTIONS = {"nfl": "nfl", "nba": "nba", "ncaaf": "college-football"}
_MARKETS = {"SPREAD BREAKDOWN": "spread", "TOTAL BREAKDOWN": "total", "TEAM TO WIN BREAKDOWN": "ml"}
_METRICS = {"% OF BETS PLACED": "tickets_pct", "% OF MONEY WAGERED": "money_pct"}


def _time(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else None
    except (ValueError, TypeError):
        return None


def _read(url):
    result = requests.get(url, timeout=6, allow_redirects=False)
    if result.status_code != 200:
        raise requests.HTTPError(f"FOX Sports returned HTTP {result.status_code}")
    return result.text


def _teams(card, league):
    return tuple(board_team_code(n.text(), league) for n in card.walk(cls="abbr-text"))


def _prices(card):
    """Only use identified full-game columns on the same FOX event page."""
    if [n.text().upper() for n in card.walk(cls="sp-column-headers")] != ["SPREAD", "TO WIN", "TOTAL"]:
        return {}
    prices = {}
    totals = {}
    for side, row in zip(("away", "home"), card.walk(cls="sp-rows")):
        cells = [c.text() for c in row.walk(cls="sp-row-data")]
        if len(cells) != 3:
            return {}
        spread, ml, total = cells
        if re.fullmatch(r"[+-]\d+(?:\.\d+)?|PK|EVEN", spread.upper()):
            prices["spread", side] = {"line": float(spread) if spread[0] in "+-" else 0.0}
        if re.fullmatch(r"[+-]\d{3,6}", ml) and abs(int(ml)) >= 100:
            prices["ml", side] = {"odds": int(ml)}
        parsed = re.fullmatch(r"([OU])\s*(\d+(?:\.\d+)?)", total.upper())
        if parsed:
            totals[parsed[1]] = float(parsed[2])
    if set(totals) == {"O", "U"} and totals["O"] == totals["U"] > 0:
        for side in ("over", "under"):
            prices["total", side] = {"line": totals["O"]}
    if sum(prices.get(("spread", side), {}).get("line", float("nan")) for side in ("away", "home")) != 0:
        for side in ("away", "home"):
            prices.pop(("spread", side), None)
    return prices


def _metric_values(bar, sides, league):
    """Read the explicit left/right labels and center metric, ignoring win probabilities."""
    cells = list(bar.walk(cls="bar-chart-container-item"))
    if len(cells) != 3:
        return None
    metric = _METRICS.get(cells[1].text().upper())
    values = {}
    for cell in (cells[0], cells[2]):
        match = re.fullmatch(r"([A-Z0-9-]{2,8})\s+(\d{1,3})%", cell.text().upper())
        if not match:
            return None
        label = match[1] if match[1] in {"OVER", "UNDER"} else board_team_code(match[1], league)
        if label not in sides:
            return None
        values[sides[label]] = int(match[2])
    if metric and len(values) == 2 and sum(values.values()) == 100:
        return metric, values
    return None


def _game_rows(page, url, game, teams, kickoff):
    league = game.get("league", "nfl")
    root = _Tree(page).root
    events = [n for n in root.walk("div") if _time(n.attrs.get("data-event-time")) == kickoff]
    if len(events) != 1:
        return []
    cards = list(events[0].walk(cls="odds-sp"))
    if len(cards) != 1 or _teams(cards[0], league) != teams:
        return []
    prices = _prices(cards[0])
    pairs = {}
    for chart in events[0].walk(cls="breakdown-chart"):
        heads = list(chart.walk(cls="chart-container-header"))
        headings = [n.text().upper() for h in heads for n in h.walk(cls="text")]
        if len(headings) != 1 or headings[0] not in _MARKETS:
            continue
        market = _MARKETS[headings[0]]
        sides = {"OVER": "over", "UNDER": "under"} if market == "total" else dict(zip(teams, ("away", "home")))
        metrics = [_metric_values(bar, sides, league) for bar in chart.walk(cls="bar-chart-container")]
        if len(metrics) != 2 or not all(metrics) or len(dict(metrics)) != 2:
            continue
        quotes = [dict(game_id=game["id"], source="fox", provider="FOX Sports", source_url=url,
                       market=market, side=side, **{metric: values[side] for metric, values in metrics},
                       **prices.get((market, side), {})) for side in sides.values()]
        pairs[market] = quotes if pairs.get(market, quotes) == quotes else []
    return [row for pair in pairs.values() for row in pair]


def fetch_splits(games, now, get_text=None, *, league="nfl"):
    """Fetch the public index once, then at most one event page per unique matchup within 24h."""
    now = _time(now)
    if now is None or league not in _SECTIONS:
        return []
    section = _SECTIONS[league]
    board = f"https://www.foxsports.com/betting/{section}"
    game_link = re.compile(rf"/{section}/[a-z0-9-]+-game-boxscore-\d+\?tab=odds")
    upcoming = {}
    for game in games:
        kickoff = _time(game.get("start_time"))
        if game.get("league", "nfl") != league or not kickoff or not now < kickoff <= now + timedelta(days=1):
            continue
        teams = tuple(board_team_code(game.get(key), league) for key in ("away_abbr", "home_abbr"))
        if all(teams) and teams[0] != teams[1]:
            upcoming[teams] = (game, kickoff) if teams not in upcoming else None
    if not any(upcoming.values()):
        return []
    read = get_text or _read
    links = {}
    for card in _Tree(read(board)).root.walk("a", "odds-sp"):
        href = card.attrs.get("href", "")
        teams = _teams(card, league)
        if game_link.fullmatch(href) and upcoming.get(teams):
            links.setdefault(teams, set()).add(urljoin(board, href))
    jobs = [(upcoming[teams][1], teams, next(iter(urls))) for teams, urls in links.items() if len(urls) == 1]

    def scan(job):
        kickoff, teams, url = job
        try:
            return _game_rows(read(url), url, upcoming[teams][0], teams, kickoff)
        except requests.RequestException as exc:
            logging.getLogger(__name__).warning("FOX %s %s: %s", league, teams, type(exc).__name__)
            return []

    with ThreadPoolExecutor(max_workers=3) as pool:
        return [row for result in pool.map(scan, sorted(jobs)) for row in result]
