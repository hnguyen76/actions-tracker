"""The freely displayed game cards on VSiN's Circa Sports board."""

import re
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from actions_tracker.matching import normalize
from actions_tracker.media_picks import _Tree


SOURCE_URL = "https://data.vsin.com/nfl/betting-splits/?source=CIRCA&sport=NFL&display=card"
_BOARDS = {
    "nfl": ("NFL", SOURCE_URL),
    "nba": ("NBA", "https://data.vsin.com/nba/betting-splits/?source=CIRCA&sport=NBA&display=card"),
    "ncaaf": ("CFB", "https://data.vsin.com/college-football/betting-splits/?source=CIRCA&sport=CFB&display=card"),
}
_ET = ZoneInfo("America/New_York")
_MARKETS = {"Spread": "spread", "Total": "total", "Money": "ml"}


def _team(name):
    text = normalize(name)
    return "army black knights" if text == "army black nights" else text


def _single(node, cls):
    matches = list(node.walk(cls=cls))
    return matches[0].text() if len(matches) == 1 else ""


def _get(url):
    response = requests.get(url, timeout=8, allow_redirects=False)
    if response.status_code != 200:
        raise requests.HTTPError(f"VSiN returned HTTP {response.status_code}")
    return response.text


def _values(row, market):
    cells = [n.text().replace("−", "-") for n in row.walk(cls="sp-card-val")]
    if len(cells) != 3:
        return None
    percentages = [re.fullmatch(r"(\d{1,3})%\s*[▲▼]?", text) for text in cells[1:]]
    if not all(percentages):
        return None
    money, tickets = (int(m[1]) for m in percentages)
    if max(money, tickets) > 100:
        return None
    points = cells[0]
    if market == "ml":
        if not re.fullmatch(r"[+-]\d+", points) or abs(int(points)) < 100:
            return None
        odds, line = int(points), None
    else:
        if market == "spread" and points.upper() in {"PK", "PICK", "EVEN"}:
            points = "0"
        if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", points):
            return None
        odds, line = None, float(points)
        if market == "total" and line <= 0:
            return None
    return {"tickets_pct": tickets, "money_pct": money, "line": line, "odds": odds}


def _market_rows(section, game, source_url):
    heads = list(section.walk(cls="sp-card-section-head"))
    labels = [s.text() for s in heads[0].walk("span")] if len(heads) == 1 else []
    if len(labels) != 4 or labels[2:] != ["Handle", "Bets"] or labels[1] not in _MARKETS:
        return []
    market = _MARKETS[labels[1]]
    sides = ({"over": "over", "under": "under"} if market == "total" else
             {_team(game[f"{side}_name"]): side for side in ("away", "home")})
    quotes = []
    for row in section.walk(cls="sp-card-row"):
        side = sides.get(_team(_single(row, "sp-card-team")))
        values = _values(row, market)
        if not side or not values:
            return []
        quotes.append({"game_id": game["id"], "source": "circa", "provider": "Circa Sports",
                       "source_url": source_url, "market": market, "side": side, **values})
    if len(quotes) != 2 or quotes[0]["side"] == quotes[1]["side"]:
        return []
    a, b = quotes
    if any(a[k] + b[k] != 100 for k in ("tickets_pct", "money_pct")):
        return []
    if market == "total" and a["line"] != b["line"] or market == "spread" and a["line"] != -b["line"]:
        return []
    return quotes


def fetch_splits(games, now, get_text=None, *, league="nfl"):
    """Read only open cards, matching both named teams and exact Eastern kickoff minute."""
    if league not in _BOARDS:
        return []
    sport, source_url = _BOARDS[league]
    current = datetime.fromisoformat(now)
    candidates = defaultdict(list)
    for game in games:
        start = datetime.fromisoformat(game["start_time"])
        if game.get("league", "nfl") != league or not current < start <= current + timedelta(days=8):
            continue
        local = start.astimezone(_ET)
        date = f"{local:%a, %b} {local.day}"
        time = f"{local.hour % 12 or 12}:{local:%M %p} ET"
        key = (_team(game.get("away_name")), _team(game.get("home_name")), date, time)
        candidates[key].append(game)
    if not candidates:
        return []
    page = _Tree((get_text or _get)(source_url)).root
    if not any(logo.attrs.get("alt") == "Circa" for logo in page.walk("img", "sp-title-logo")):
        return []
    if _single(page, "sp-title-text") != sport:
        return []
    pairs = defaultdict(list)
    for card in page.walk(cls="sp-card"):
        teams = re.split(r"\s+vs\.?\s+", _single(card, "sp-card-matchup"), flags=re.I)
        if len(teams) != 2:
            continue
        key = (_team(teams[0]), _team(teams[1]), _single(card, "sp-card-date"), _single(card, "sp-card-time"))
        matched = candidates.get(key, [])
        if len(matched) != 1:
            continue
        for section in card.walk(cls="sp-card-section"):
            quotes = _market_rows(section, matched[0], source_url)
            if quotes:
                pairs[matched[0]["id"], quotes[0]["market"]].append(quotes)
    return [q for group in pairs.values() if len(group) == 1 for q in group[0]]
