"""Actual NFL wager splits on the public ScoresAndOdds consensus board."""

import re
from datetime import datetime

import requests

from actions_tracker.media_ats import _team_code
from actions_tracker.media_picks import _Node, _Tree

BOARD = "https://www.scoresandodds.com/nfl/consensus-picks"
PROVIDER = "ScoresAndOdds"
_MARKETS = {"moneyline": "ml", "spread": "spread", "total": "total"}


def _instant(value):
    try:
        stamp = datetime.fromisoformat(value)
        return stamp if stamp.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def _pct(node):
    # Small slices have no room for a printed number. Their rendered bar still specifies its share.
    width = re.search(r"(?:^|;)\s*width\s*:\s*(\d{1,3})%\s*(?:;|$)", node.attrs.get("style", ""))
    text = node.text()
    if not width or int(width[1]) > 100 or (text and text != width[1] + "%"):
        return None
    return int(width[1])


def _bars(node):
    cells = [c for c in node.children if isinstance(c, _Node)]
    if [c.attrs.get("class") for c in cells] != ["percentage-a", "percentage-b"]:
        return None
    a, b = (_pct(c) for c in cells)
    if a is not None and b is not None and a + b == 100:
        return a, b
    return None


def _card_quotes(card, market, teams):
    charts = list(card.walk(cls="trend-graph-chart"))
    if len(charts) != 1:
        return []
    children = [c for c in charts[0].children if isinstance(c, _Node)]
    if [c.attrs.get("class", "").split()[:1] for c in children] != [
        ["trend-graph-sides"], ["trend-graph-percentage"], ["trend-graph-percentage"], ["trend-graph-sides"]
    ]:
        return []
    first, ticket_bar, money_bar, last = children
    if [s.text() for s in first.children if isinstance(s, _Node) and s.tag == "span"] != ["% of Bets"] or last.text() != "% of Money":
        return []
    bets, money = _bars(ticket_bar), _bars(money_bar)
    labels = [s.text() for s in first.walk("strong")]
    if not bets or not money or len(labels) != 2:
        return []
    quotes = []
    for i, label in enumerate(labels):
        line = None
        if market == "total":
            match = re.fullmatch(r"(Over|Under)\s*\(([ou])(\d+(?:\.\d+)?)\)", label, re.I)
            if not match or match[2].lower() != match[1][0].lower():
                return []
            side, line = match[1].lower(), float(match[3])
        else:
            match = re.fullmatch(r"([A-Z]{2,4})(?:\s*\(([+-]?\d+(?:\.\d+)?|PK)\))?", label, re.I)
            if not match or _team_code(match[1], "nfl") != teams[i] or (match[2] is None) != (market == "ml"):
                return []
            side = ("away", "home")[i]
            if market == "spread":
                line = 0.0 if match[2].upper() == "PK" else float(match[2])
        quotes.append(dict(market=market, side=side, tickets_pct=bets[i], money_pct=money[i], line=line))
    if market == "total" and (quotes[0]["side"] == quotes[1]["side"] or quotes[0]["line"] <= 0 or quotes[0]["line"] != quotes[1]["line"]):
        return []
    if market == "spread" and quotes[0]["line"] != -quotes[1]["line"]:
        return []
    return quotes


def fetch_splits(games, now, get_text=None):
    tracked = {}
    for game in games:
        start = _instant(game["start_time"])
        if start is not None and start > _instant(now):
            key = (_team_code(game["away_abbr"], "nfl"), _team_code(game["home_abbr"], "nfl"), start)
            tracked[key] = None if key in tracked else game["id"]
    if not tracked:
        return []
    if get_text is None:
        response = requests.get(BOARD, timeout=8, allow_redirects=False)
        if response.status_code != 200:
            raise requests.HTTPError(f"ScoresAndOdds returned HTTP {response.status_code}")
        page = response.text
    else:
        page = get_text(BOARD)
    pairs = {}
    for card in _Tree(page).root.walk(cls="trend-card"):
        classes = card.attrs.get("class", "").split()
        markets = [m[1] for c in classes if (m := re.fullmatch(r"consensus-table-(spread|moneyline|total)--\d+", c))]
        headers = list(card.walk(cls="event-header"))
        if len(markets) != 1 or len(headers) != 1:
            continue
        logos = [re.search(r"/teamlogos/nfl/\d+/([a-z]{2,4})\.png$", img.attrs.get("src", ""), re.I)
                 for img in headers[0].walk("img")]
        times = [n.attrs.get("data-value") for n in headers[0].walk() if n.attrs.get("data-role") == "localtime"]
        if len(logos) != 2 or not all(logos) or len(times) != 1:
            continue
        teams = tuple(_team_code(logo[1], "nfl") for logo in logos)
        gid = tracked.get((*teams, _instant(times[0])))
        if gid is None:
            continue
        market = _MARKETS[markets[0]]
        quotes = _card_quotes(card, market, teams)
        if quotes:
            key = gid, market
            # Do not make an arbitrary choice if two different primary lines are published.
            pairs[key] = quotes if pairs.get(key, quotes) == quotes else []
    return [dict(row, game_id=gid, source="scoresandodds", provider=PROVIDER, source_url=BOARD)
            for (gid, _), quotes in pairs.items() for row in quotes]
