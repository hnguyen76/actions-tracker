"""TheSpread's public Sports Insights spread-ticket charts for today's and tomorrow's games."""

import logging
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from actions_tracker.config import TZ
from actions_tracker.matching import normalize
from actions_tracker.media_picks import _Tree
from actions_tracker.split_http import BoardReader, error_label
from actions_tracker.thespread_chart import tickets

_LOG = logging.getLogger(__name__)
_BOARDS = {"nfl": ("nfl-football", 1), "nba": ("nba-basketball", 2), "ncaaf": ("ncaa-college-football", 11)}
_GRAPH = "https://legacy.sportsinsights.com/BuildGraphs/SmallGraph.aspx/"
_ET = ZoneInfo(TZ)


def _current(row):
    cells = [cell.text() for cell in row.walk(cls="child-current")]
    line = r"([+-]\d{1,2}(?:\.5)?|0|PK|PICK)"
    pattern = rf"CURRENT {line} [+-]?\d{{3}} {line} [+-]?\d{{3}}"
    match = re.fullmatch(pattern, cells[0].upper().replace("−", "-")) if len(cells) == 1 else None
    if match:
        a, b = (0.0 if value in ("PK", "PICK") else float(value) for value in match.groups())
        if a == -b:
            return a, b
    return None, None


def _charts(html, candidates, sport, league):
    matches = []
    for row in _Tree(html).root.walk(cls="datarow"):
        times = [cell.text() for cell in row.walk(cls="time")]
        teams = list(row.walk(cls="teams"))
        images = [img.attrs.get("src") for cell in row.walk(cls="market") for img in cell.walk("img")]
        if len(times) != 1 or len(teams) != 1 or len(images) != 1:
            continue
        names = [(e.attrs.get("id"), e.text()) for e in teams[0].walk("span")]
        if [key for key, _ in names] != ["tmv", "tmh"]:
            continue
        rotation = re.fullmatch(rf"Teams (\d{{1,6}}) - {re.escape(names[0][1])} (\d{{1,6}}) - {re.escape(names[1][1])}",
                                teams[0].text())
        if not rotation or int(rotation[2]) != int(rotation[1]) + 1:
            continue
        labels = [normalize(name.removesuffix(" (N)")) for _, name in names]
        if not all(labels) or labels[0] == labels[1]:
            continue
        fixtures = []
        for game, local in candidates.get(times[0], []):
            image = f"{_GRAPH}{sport}-{local.month}/{local.day}/{local.year}-{rotation[1]}-spct-u.gif"
            if images[0] != image:
                continue
            sides = ("away", "home")
            keys = ("name", "location") if league == "ncaaf" else ("name",)
            teams_on_file = [{normalize(game.get(f"{side}_{key}")) for key in keys} for side in sides]
            if labels[0] in teams_on_file[0] and labels[1] in teams_on_file[1]:
                fixtures.append((game["id"], image, sides))
            if league == "ncaaf" and names[1][1].endswith(" (N)") and (
                    labels[1] in teams_on_file[0] and labels[0] in teams_on_file[1]):
                fixtures.append((game["id"], image, sides[::-1]))
        if len(fixtures) == 1:
            matches.append((*fixtures[0], _current(row)))
    ids = Counter(item[0] for item in matches)
    urls = Counter(item[1] for item in matches)
    return [m for m in matches if ids[m[0]] == urls[m[1]] == 1]


def fetch_splits(games, now, get_text=None, *, league="nfl"):
    if league not in _BOARDS:
        return []
    current = datetime.fromisoformat(now).astimezone(_ET)
    candidates = defaultdict(list)
    for game in games:
        local = datetime.fromisoformat(game["start_time"]).astimezone(_ET)
        if (game.get("league", "nfl") == league and current < local
                and local.date() <= current.date() + timedelta(days=1)):
            candidates[f"Time {local.month}/{local.day} {local:%I:%M %p}"].append((game, local))
    if not candidates:
        return []
    slug, sport = _BOARDS[league]
    url = f"https://www.thespread.com/{slug}-public-betting-chart/"
    read = get_text or BoardReader()
    rows = []
    for gid, image, sides, lines in _charts(read(url), candidates, sport, league):
        try:
            shares = tickets(read(image))
        except ValueError:
            _LOG.warning("TheSpread %s %s: biểu đồ không hợp lệ.", league, gid)
            continue
        except requests.RequestException as exc:
            _LOG.warning("TheSpread %s %s: %s", league, gid, error_label(exc))
            if getattr(exc, "code", None) == 404:
                continue
            break
        for side, share, line in zip(sides, shares, lines):
            rows.append(dict(source="thespread", provider="Sports Insights", source_url=url, game_id=gid,
                             side=side, market="spread", line=line, tickets_pct=share, money_pct=None))
    return rows
