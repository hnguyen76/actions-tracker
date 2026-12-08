"""Read pregame tickets and handle from DraftKings Network's public splits board."""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import requests

from actions_tracker.config import TZ
from actions_tracker.media_picks import _Node, _Tree

BOARD_URL = "https://dknetwork.draftkings.com/draftkings-sportsbook-betting-splits/"
_BOARDS = {"nfl": ("88808", "NFL"), "nba": ("42648", "NBA"), "ncaaf": ("87637", "NCAA+Football")}
MARKETS = {"moneyline": "ml", "spread": "spread", "total": "total"}
_COLUMNS = {"selection", "odds", "handle", "bets"}
_NUMBER = r"\d+(?:\.\d+)?"
_ET = ZoneInfo(TZ)


def _utc(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("DraftKings timestamp requires a UTC offset")
    return parsed.astimezone(timezone.utc)


def _iso(value):
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _elements(node):
    return [c for c in node.children if isinstance(c, _Node)]


def _kickoff(schedule, published):
    match = re.fullmatch(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\d{1,2}/\d{1,2}) · (\d{1,2}:\d{2} [AP]M) ET", schedule)
    if not match:
        return None
    # The publisher omits the year, including cards for January shown in December.
    local = published.astimezone(_ET)
    for year in (local.year, local.year + 1):
        try:
            start = datetime.strptime(f"{year} {match[2]} {match[3]}", "%Y %m/%d %I:%M %p").replace(tzinfo=_ET)
        except ValueError:
            continue
        if timedelta(0) < start - local < timedelta(days=9) and start.strftime("%a") == match[1]:
            return start.astimezone(timezone.utc)
    return None


def _side_line(selection, market, team_names):
    if market == "total":
        match = re.fullmatch(rf"(Over|Under) ({_NUMBER})", selection, flags=re.I)
        return (match[1].lower(), float(match[2])) if match else (None, None)
    if market == "ml":
        return team_names.get(selection), None
    match = re.fullmatch(rf"(.+) ([+-]{_NUMBER}|PK|EVEN|0)", selection, flags=re.I)
    if not match:
        return None, None
    return team_names.get(match[1]), (0.0 if match[2].upper() in {"PK", "EVEN"} else float(match[2]))


def _market_pair(section, headers, team_names):
    children = _elements(section)
    if not children:
        return []
    market = MARKETS.get(children[0].text().lower())
    if not market:
        return []
    rows = []
    for row in section.walk(cls="tb-sodd"):
        cells = [cell.text().replace("−", "-") for cell in _elements(row)]
        if len(cells) != len(headers):
            return []
        values = dict(zip(headers, cells))
        side, line = _side_line(values["selection"], market, team_names)
        price = values["odds"].upper()
        pct = [re.fullmatch(rf"({_NUMBER})%", values[col]) for col in ("bets", "handle")]
        if not side or not all(pct) or not re.fullmatch(r"[+-]\d+|EVEN", price):
            return []
        odds = 100 if price == "EVEN" else int(price)
        tickets, money = (float(m[1]) for m in pct)
        if not (0 <= tickets <= 100 and 0 <= money <= 100 and abs(odds) >= 100):
            return []
        rows.append(dict(market=market, side=side, line=line, odds=odds, tickets_pct=tickets, money_pct=money))
    if len(rows) != 2 or rows[0]["side"] == rows[1]["side"]:
        return []
    first, second = rows
    if market == "spread" and first["line"] != -second["line"]:
        return []
    if market == "total" and first["line"] != second["line"]:
        return []
    # Allow rounding to whole percentages; empty pools sometimes show 0% vs 0%.
    if any(abs(first[key] + second[key] - 100) > 1 for key in ("tickets_pct", "money_pct")):
        return []
    return rows


def _game_rows(card, published, now, league):
    heading = next(card.walk(cls="tb-se-title"), None)
    head = next(card.walk(cls="tb-se-head"), None)
    markets = next(card.walk(cls="tb-market-wrap"), None)
    if not (heading and head and markets):
        return []
    names = next(heading.walk("h5"), _Node()).text().split(" @ ")
    if len(names) != 2 or not all(names) or names[0] == names[1]:
        return []
    if league == "ncaaf":
        # DK's college board prints the two schools' names without logos.
        labels = names
    else:
        logos = [re.fullmatch(rf"/static/logos/teams/{league}/([A-Z]{{2,4}})\.png", urlsplit(img.attrs.get("src", "")).path)
                 for img in heading.walk("img")]
        if len(logos) != 2 or not all(logos) or logos[0][1] == logos[1][1]:
            return []
        labels = [logo[1] for logo in logos]
    start = _kickoff(next(heading.walk("span"), _Node()).text(), published)
    headers = [col.text().lower() for col in _elements(head)]
    if start is None or start <= now or len(headers) != 4 or set(headers) != _COLUMNS:
        return []
    game = dict(league=league, away_abbr=labels[0], home_abbr=labels[1], start_time=_iso(start), source_updated_at=_iso(published))
    sides = dict(zip(names, ("away", "home")))
    return [game | row for section in _elements(markets) for row in _market_pair(section, headers, sides)]


def parse_draftkings_page(html, now, league="nfl"):
    root = _Tree(html).root
    if league not in _BOARDS:
        raise ValueError("Unknown DraftKings league")
    if league != "nfl":
        selected = [opt.attrs.get("value") for el in root.walk("select") if el.attrs.get("name") == "tb_eg"
                    for opt in el.walk("option") if "selected" in opt.attrs]
        if selected != [_BOARDS[league][0]]:
            return [], set()
    freshness = next(root.walk(cls="tb-freshness"), None)
    if freshness is None or not freshness.attrs.get("data-generated-at"):
        raise ValueError("DraftKings splits board has no publisher timestamp")
    published = _utc(freshness.attrs["data-generated-at"])
    observed = _utc(now)
    rows = [row for card in root.walk(cls="tb-se") for row in _game_rows(card, published, observed, league)]
    pages = set()
    for pagination in root.walk(cls="tb_pagination"):
        for link in pagination.walk("a"):
            query = parse_qs(urlsplit(link.attrs.get("href", "")).query)
            page = query.get("tb_page", [""])[0]
            if page.isascii() and page.isdigit() and 1 <= int(page) <= 10:
                pages.add(int(page))
    return rows, pages


def _get_page(url):
    response = requests.get(url, timeout=8)
    response.raise_for_status()
    return response.text


def _league_board(now, get_text, league):
    group, label = _BOARDS[league]
    url = f"{BOARD_URL}?tb_eg={group}&itm_content={label}&tb_edate=n7days"
    pending = {1}
    visited = set()
    snapshots = {}
    while pending:
        page = min(pending)
        visited.add(page)
        try:
            rows, links = parse_draftkings_page(get_text(f"{url}&tb_page={page}"), now, league)
        except (requests.RequestException, ValueError) as exc:
            if page == 1:
                raise
            logging.getLogger(__name__).warning("DraftKings %s page %s skipped: %s", league, page, exc)
            links, rows = set(), []
        for row in rows:
            key = tuple(row[k] for k in ("away_abbr", "home_abbr", "start_time", "source_updated_at", "market", "side"))
            snapshots[key] = row
        pending = (pending | links) - visited
    return list(snapshots.values())

def fetch_draftkings_splits(now: str, get_text=None, *, leagues=("nfl",)) -> list[dict]:
    """Read each requested league board independently, even if another board is unavailable."""
    read = get_text or _get_page
    active = [league for league in _BOARDS if league in leagues]
    if not active:
        return []
    if len(active) == 1:
        return _league_board(now, read, active[0])
    rows = []
    with ThreadPoolExecutor(max_workers=len(active)) as pool:
        tasks = [(league, pool.submit(_league_board, now, read, league)) for league in active]
        for league, task in tasks:
            try:
                rows.extend(task.result())
            except (requests.RequestException, ValueError) as exc:
                logging.getLogger(__name__).warning("DraftKings %s unavailable (%s)", league, type(exc).__name__)
    return rows
