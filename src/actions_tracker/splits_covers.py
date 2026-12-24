"""Covers Overall consensus reflects free contest selections across line changes."""

import logging
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from actions_tracker.covers_matchups import fetch_matchups
from actions_tracker.media_picks import _Tree
from actions_tracker.split_http import BoardError, BoardReader, error_label
from actions_tracker.public_split_teams import board_team_code

URLS = {
    "spread": "https://contests.covers.com/consensus/topconsensus/nfl/overall",
    "total": "https://contests.covers.com/consensus/topoverunderconsensus/nfl/overall",
}
_ET = ZoneInfo("America/New_York")
_RE_PERCENT = re.compile(r"(\d{1,3})\s*%\s*(over|under)?", re.I)
_LOG = logging.getLogger(__name__)


def _game_index(games, now, league):
    keys = {}
    current = datetime.fromisoformat(now)
    for game in games:
        kickoff = datetime.fromisoformat(game["start_time"])
        if game.get("league", "nfl") != league or not current < kickoff <= current + timedelta(days=15):
            continue
        # Covers prints the local weekday/month/date and ET kickoff, but omits the year.
        local = kickoff.astimezone(_ET)
        date = local.strftime("%a %b %d %I:%M %p ET").lower()
        key = (board_team_code(game["away_abbr"], league), board_team_code(game["home_abbr"], league), date)
        keys[key] = game["id"] if key not in keys else None
    return keys


def _key(cells, league):
    if cells[0].text().split()[:1] != [league.upper()]:
        return None
    abbrs = []
    for cls in ("covers-CoversConsensus-table--teamBlock", "covers-CoversConsensus-table--teamBlock2"):
        team = list(cells[0].walk(cls=cls))
        if len(team) != 1:
            return None
        abbrs.append(board_team_code(team[0].text(), league))
    date = cells[1].text().replace(".", "").lower()
    match = re.fullmatch(r"([a-z]{3} [a-z]{3}) (\d{1,2}) (\d{1,2}):(\d{2}) (am|pm) et", date)
    if not match:
        return None
    day, h = int(match[2]), int(match[3])
    return (*abbrs, f"{match[1]} {day:02d} {h:02d}:{match[4]} {match[5]} et")


def _market(cells, market):
    percents = _RE_PERCENT.findall(cells[2].text())
    counts = cells[4].text().replace(",", "").split()
    if len(percents) != 2 or len(counts) != 2 or not all(v.isdigit() for v in counts):
        return []
    counts = [int(c) for c in counts]
    weights = [int(v) for v, _ in percents]
    total = sum(counts)
    if not total or sum(weights) != 100 or any(abs(w - 100 * c / total) > 1 for w, c in zip(weights, counts)):
        return []
    lines = cells[3].text().replace("−", "-").split()
    if not all(re.fullmatch(r"[+-]?\d+(?:\.\d+)?", v) for v in lines):
        return []
    lines = [float(v) for v in lines]
    labels = [label.lower() for _, label in percents]
    if market == "total":
        if set(labels) != {"over", "under"} or len(lines) != 1 or lines[0] <= 0:
            return []
        return list(zip(labels, weights, counts, lines * 2))
    if any(labels) or len(lines) != 2 or lines[0] != -lines[1]:
        return []
    return list(zip(("away", "home"), weights, counts, lines))


def parse_page(html, market, game_index, league="nfl"):
    root = _Tree(html).root
    url = URLS[market].replace("/nfl/", f"/{league}/")
    if not any(n.attrs.get("rel") == "canonical" and n.attrs.get("href") == url for n in root.walk("link")):
        return []
    if not any(n.text() == "Overall" and "selected" in n.attrs for n in root.walk("option")):
        return []
    headers = ["Matchup", "Date", "Consensus", "Sides" if market == "spread" else "Total", "Picks", "Indepth"]
    pairs = {}
    for table in root.walk("table"):
        if [h.text() for h in table.walk("th")] != headers:
            continue
        for tr in table.walk("tr"):
            cells = list(tr.walk("td"))
            if len(cells) != len(headers):
                continue
            game_id = game_index.get(_key(cells, league))
            if game_id is None:
                continue
            sides = _market(cells, market)
            if len(sides) == 2:
                pairs[game_id] = sides if pairs.get(game_id, sides) == sides else []
    return [
        dict(game_id=gid, source="covers", provider="King of Covers", source_url=url, market=market,
             side=side, line=line, odds=None, tickets_pct=None, money_pct=None,
             picks_pct=pct, pick_count=count, sample_type="community")
        for gid, sides in pairs.items() for side, pct, count, line in sides
    ]


def fetch_splits(games, now, get_text=None, *, league="nfl"):
    if league not in {"nfl", "nba", "ncaaf"}:
        return []
    read = get_text or BoardReader()
    keys = _game_index(games, now, league)
    rows = []
    if keys:
        for market, template in URLS.items():
            url = template.replace("/nfl/", f"/{league}/")
            try:
                rows.extend(parse_page(read(url), market, keys, league))
            except (OSError, requests.RequestException) as exc:
                _LOG.warning("Covers %s %s (%s)", league, market, error_label(exc))
                if isinstance(exc, BoardError) and exc.maintenance:
                    existing = {(r["game_id"], r["market"]) for r in rows}
                    try:
                        matches = fetch_matchups(games, now, league, read)
                    except (OSError, requests.RequestException) as fallback:
                        _LOG.warning("Covers %s Consensus Picks (%s)", league, error_label(fallback))
                    else:
                        rows.extend(r for r in matches if (r["game_id"], r["market"]) not in existing)
                    break
    return rows
