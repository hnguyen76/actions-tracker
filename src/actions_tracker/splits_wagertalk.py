"""NFL totals from WagerTalk's labeled O/U percentages on the public odds board."""

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from actions_tracker.media_ats import _team_code
from actions_tracker.media_picks import _Node, _Tree

BOARD = "https://www.wagertalk.com/odds"
_PACIFIC = ZoneInfo("America/Los_Angeles")
_FULL_GAME = re.compile(r"NFL WEEK \d{1,2} - ([A-Za-z]+), ([A-Za-z]+) (\d{1,2})(?:st|nd|rd|th)", re.I)


def _cells(node, tags):
    return [c for c in node.children if isinstance(c, _Node) and c.tag in tags]


def _tracked(games, now):
    cutoff = datetime.fromisoformat(now)
    tracked = {}
    for game in games:
        start = datetime.fromisoformat(game["start_time"])
        if start <= cutoff:
            continue
        kickoff = start.astimezone(_PACIFIC)
        key = (kickoff.strftime("%A").lower(), kickoff.strftime("%B").lower(), kickoff.strftime("%m/%d"),
               kickoff.strftime("%I:%M%p").lower().lstrip("0")[:-1],
               _team_code(game["away_abbr"], "nfl"), _team_code(game["home_abbr"], "nfl"))
        tracked[key] = None if key in tracked else game["id"]
    return tracked


def _total(cell):
    """Read only tagged total shares. Bare team percentages lack a market label."""
    marked = {}
    for n in _cells(cell, {"div"}):
        m = re.fullmatch(r"([ou])\s*(\d{1,3})%", n.text(), re.I)
        if m:
            side, value = m[1].lower(), int(m[2])
            if value > 100 or side in marked:
                return {}
            marked[side] = value
    if not marked or (len(marked) == 2 and sum(marked.values()) != 100):
        return {}
    return {s: (marked[s], False) if s in marked else (100 - next(iter(marked.values())), True) for s in ("o", "u")}


def _quotes(row, heading, tracked, columns):
    cells = _cells(row, {"td", "th"})
    if len(cells) != len(columns):
        return []
    time, teams, score, tickets, money = [cells[columns.index(key)] for key in ("Time", "Teams", "Score", "Tickets", "Money")]
    if score.text().strip():
        return []
    times = [n.text() for n in _cells(time, {"div"})]
    codes = [_team_code(n.text(), "nfl") for n in _cells(teams, {"div"})]
    if len(times) != 2 or len(codes) != 2 or not re.fullmatch(r"\d{2}/\d{2}", times[0]):
        return []
    if int(times[0].split("/")[1]) != int(heading[3]):
        return []
    key = (heading[1].lower(), heading[2].lower(), times[0], times[1].lower().lstrip("0"), *codes)
    gid = tracked.get(key)
    if gid is None:
        return []
    bets, handle = _total(tickets), _total(money)
    if not bets and not handle:
        return []
    quotes = []
    for key, side in (("o", "over"), ("u", "under")):
        pct, bets_calc = bets.get(key, (None, False))
        cash, money_calc = handle.get(key, (None, False))
        quotes.append(dict(game_id=gid, source="wagertalk", provider="WagerTalk", source_url=BOARD,
                           market="total", side=side, line=None, odds=None, tickets_pct=pct, money_pct=cash,
                           tickets_derived=bets_calc, money_derived=money_calc))
    return quotes


def fetch_splits(games, now, get_text=None):
    tracked = _tracked(games, now)
    if not tracked:
        return []
    if get_text is None:
        response = requests.get(BOARD, timeout=8, allow_redirects=False)
        if response.status_code != 200:
            raise requests.HTTPError(f"WagerTalk returned HTTP {response.status_code}")
        page = response.text
    else:
        page = get_text(BOARD)
    tables = [n for n in _Tree(page).root.walk("table") if n.attrs.get("id") == "schedule"]
    if len(tables) != 1:
        return []
    table = tables[0]
    header = next(table.walk("thead"), None)
    if header is None:
        return []
    columns = [n.text() for n in header.walk("th")]
    if any(columns.count(k) != 1 for k in ("Time", "Teams", "Score", "Tickets", "Money")):
        return []
    heading = None
    games_found = {}
    for row in table.walk("tr"):
        title = next(row.walk(cls="headTD2"), None)
        if title is not None or "head1" in row.attrs.get("class", "").split():
            heading = _FULL_GAME.fullmatch(title.text()) if title is not None else None
        elif heading and "reg" in row.attrs.get("class", "").split():
            pair = _quotes(row, heading, tracked, columns)
            if pair:
                gid = pair[0]["game_id"]
                games_found[gid] = pair if games_found.get(gid, pair) == pair else []
    return [r for pair in games_found.values() for r in pair]
