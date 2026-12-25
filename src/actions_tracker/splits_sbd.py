"""Full-game NFL ticket and handle snapshots in Sports Betting Dime's public articles."""

import logging
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests

from actions_tracker.media_picks import _Tree

BOARD_URL = "https://www.sportsbettingdime.com/nfl/public-betting-trends/"
_ARTICLE = re.compile(r"https://www\.sportsbettingdime\.com/news/nfl/[a-z0-9-]+/")
_PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)%")
_LIST_SIDE = re.compile(rf"([^()]+) \({_PCT.pattern} of the money, {_PCT.pattern} of the tickets\)")
_PRICE = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*\(([+-]\d+)\)")
_MARKETS = {"spread": "spread", "total": "total", "moneyline": "ml"}
_ET = ZoneInfo("America/New_York")
_LOG = logging.getLogger(__name__)


def _mentions_teams(title, game):
    words = set(re.findall(r"[a-z0-9]+", title.lower()))
    return all(game[side + "_name"].split()[-1].lower() in words for side in ("away", "home"))


def _fixture_date(title, game):
    when = datetime.fromisoformat(game["start_time"]).astimezone(_ET)
    tokens = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    if re.search(r"\bchristmas day\b", tokens):
        return (when.month, when.day) == (12, 25)
    return any(re.search(rf"\b{month} {when.day}\b", tokens)
               for month in (when.strftime("%b").lower(), when.strftime("%B").lower()))


def _market_rows(table, game):
    rows = list(table.walk("tr"))
    if not rows or [c.text().lower().replace(" ", "") for c in rows[0].walk("th")] != [
        "market", "side", "odds", "bet%", "money%"
    ]:
        return {}
    teams = {game[key + "_name"].casefold(): key for key in ("away", "home")}
    groups = defaultdict(list)
    for tr in rows[1:]:
        cells = [c.text().replace("−", "-") for c in tr.walk("td")]
        if len(cells) != 5:
            continue
        raw_market, selection, price, bets, money = cells
        market = _MARKETS.get(raw_market.lower())
        if not market:
            continue
        side = selection.lower() if market == "total" else teams.get(selection.casefold())
        pct = [_PCT.fullmatch(p) for p in (bets, money)]
        if not side or not all(pct):
            continue
        line = None
        if market == "ml":
            if not re.fullmatch(r"[+-]\d+", price):
                continue
            odds = int(price)
        else:
            parsed = _PRICE.fullmatch(price)
            if not parsed:
                continue
            line, odds = float(parsed[1]), int(parsed[2])
        tickets_pct, money_pct = (float(x[1]) for x in pct)
        if abs(odds) < 100 or max(tickets_pct, money_pct) > 100:
            continue
        groups[market].append(dict(market=market, side=side, line=line, odds=odds,
                                   tickets_pct=tickets_pct, money_pct=money_pct))
    complete = {}
    for market, pair in groups.items():
        wanted = {"under", "over"} if market == "total" else {"home", "away"}
        if len(pair) != 2 or {r["side"] for r in pair} != wanted:
            continue
        first, second = pair
        if market == "spread" and first["line"] != -second["line"]:
            continue
        if market == "total" and (first["line"] <= 0 or first["line"] != second["line"]):
            continue
        if all(abs(sum(r[k] for r in pair) - 100) <= 0.011 for k in ("tickets_pct", "money_pct")):
            complete[market] = pair
    return complete


def _list_rows(block, game):
    """Only paired, explicitly labeled full-game percentages, never inferred lines or odds."""
    names = defaultdict(set)
    for side in ("away", "home"):
        name = game[side + "_name"].casefold()
        for label in (name, name.rpartition(" ")[0], name.split()[-1]):
            names[label].add(side)
    groups = {}
    for item in block.walk("li"):
        heading, _, detail = item.text().casefold().partition(":")
        market = _MARKETS.get(heading)
        if not market or market in groups:
            return {}
        pair = {}
        for part in detail.split("|"):
            m = _LIST_SIDE.fullmatch(part.strip())
            if not m:
                return {}
            label, money, tickets = m[1], float(m[2]), float(m[3])
            if market == "total":
                side = label if label in ("over", "under") else None
            else:
                side = next(iter(names[label])) if len(names[label]) == 1 else None
            if not side or side in pair or max(money, tickets) > 100:
                return {}
            pair[side] = dict(market=market, side=side, tickets_pct=tickets, money_pct=money,
                              odds=None, line=None)
        if len(pair) != 2 or any(abs(sum(r[k] for r in pair.values()) - 100) > 0.011
                                 for k in ("tickets_pct", "money_pct")):
            return {}
        groups[market] = list(pair.values())
    return groups


def _article_rows(html, url, games, now):
    root = _Tree(html).root
    meta = {n.attrs.get("property"): n.attrs.get("content") for n in root.walk("meta")}
    titles = [n.text() for n in root.walk("h1")]
    if (meta.get("og:url") != url or len(titles) != 1
            or re.search(r"half|quarter|player prop", titles[0], flags=re.I)):
        return []
    stamp = meta.get("article:modified_time") or meta.get("article:published_time")
    try:
        published = datetime.fromisoformat(stamp)
        if published.utcoffset() is None:
            return []
    except (ValueError, TypeError):
        return []
    if published > now or now - published > timedelta(days=7):
        return []
    matching = [g for g in games if _mentions_teams(titles[0], g) and _fixture_date(titles[0], g)]
    if len(matching) != 1:
        return []
    game = matching[0]
    tables = [groups for table in root.walk("table") if (groups := _market_rows(table, game))]
    if re.search(r"\bbetting[ -]splits\b", titles[0], re.I):
        tables.extend(groups for block in root.walk("ul", "wp-block-list")
                      if (groups := _list_rows(block, game)))
    if len(tables) != 1:
        return []
    updated = published.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return [dict(row, game_id=game["id"], source="sbd", provider="Sports Betting Dime",
                 source_url=url, source_updated_at=updated) for rows in tables[0].values() for row in rows]


def _get(url):
    r = requests.get(url, timeout=(3, 6), allow_redirects=False)
    if r.status_code != 200:
        raise requests.HTTPError(f"Sports Betting Dime HTTP {r.status_code}")
    return r.text


def fetch_splits(games, now, get_text=None):
    """Check the weekly board for linked pregame split reports; unchanged reports keep their article timestamp."""
    observed = datetime.fromisoformat(now)
    games = [g for g in games if g.get("away_name") and g.get("home_name")
             and observed < datetime.fromisoformat(g["start_time"]) <= observed + timedelta(days=7)]
    if not games:
        return []
    get = get_text or _get
    board = _Tree(get(BOARD_URL)).root
    urls = []
    for link in board.walk("a"):
        url = urljoin(BOARD_URL, link.attrs.get("href") or "")
        if (_ARTICLE.fullmatch(url) and ("public-betting" in url or "betting-splits" in url) and url not in urls
                and any(_mentions_teams(url, game) for game in games)):
            urls.append(url)
    latest = {}
    for url in urls[:6]:
        try:
            rows = _article_rows(get(url), url, games, observed)
        except requests.RequestException as exc:
            _LOG.warning("Could not read Sports Betting Dime article (%s)", type(exc).__name__)
            continue
        for row in rows:
            key = row["game_id"], row["market"], row["side"]
            if key not in latest or latest[key]["source_updated_at"] < row["source_updated_at"]:
                latest[key] = row
    return list(latest.values())
