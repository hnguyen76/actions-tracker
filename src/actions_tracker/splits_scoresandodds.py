"""Actual full-game wager splits on the public ScoresAndOdds consensus board."""

import re
from datetime import datetime

import requests

from actions_tracker.media_picks import _Node, _Tree
from actions_tracker.public_split_teams import board_team_code, college_side_matches

BOARD = "https://www.scoresandodds.com/nfl/consensus-picks"
PROVIDER = "ScoresAndOdds"
_MARKETS = {"moneyline": "ml", "spread": "spread", "total": "total"}
_NFL_ASSET_LOGO = re.compile(r"https://assets\.actionnetwork\.com/\d+_([a-z]+)\d*\.(?:png|webp)", re.I)
_COLLEGE_ASSET_LOGO = re.compile(r"https://assets\.actionnetwork\.com/\d+_([a-z0-9-]{2,8})\.png", re.I)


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


def _card_quotes(card, market, teams, league):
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
            match = re.fullmatch(r"([A-Z0-9-]{2,8})(?:\s*\(([+-]?\d+(?:\.\d+)?|PK)\))?", label, re.I)
            if not match or board_team_code(match[1], league) != teams[i] or (match[2] is None) != (market == "ml"):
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


def fetch_splits(games, now, get_text=None, *, league="nfl"):
    if league not in {"nfl", "nba", "ncaaf"}:
        return []
    url = f"https://www.scoresandodds.com/{league}/consensus-picks"
    logo_url = re.compile(rf"/teamlogos/{league}/\d+/([a-z0-9-]{{2,8}})\.png$", re.I)
    cutoff = _instant(now)
    if cutoff is None:
        return []
    tracked = {}
    by_kickoff = {}
    nicknames = {}
    for game in games:
        start = _instant(game["start_time"])
        if game.get("league", "nfl") == league and start is not None and start > cutoff:
            key = (board_team_code(game["away_abbr"], league), board_team_code(game["home_abbr"], league), start)
            tracked[key] = None if key in tracked else game["id"]
            by_kickoff.setdefault(start, []).append(game)
            if league == "nfl":
                for side, code in zip(("away", "home"), key[:2]):
                    words = (game.get(side + "_name") or "").casefold().split()
                    if words and code:
                        nicknames.setdefault(words[-1], set()).add(code)
    if not tracked:
        return []
    if get_text is None:
        response = requests.get(url, timeout=8, allow_redirects=False)
        if response.status_code != 200:
            raise requests.HTTPError(f"ScoresAndOdds returned HTTP {response.status_code}")
        page = response.text
    else:
        page = get_text(url)
    pairs = {}
    for card in _Tree(page).root.walk(cls="trend-card"):
        classes = card.attrs.get("class", "").split()
        markets = [m[1] for c in classes if (m := re.fullmatch(r"consensus-table-(spread|moneyline|total)--\d+", c))]
        headers = list(card.walk(cls="event-header"))
        if len(markets) != 1 or len(headers) != 1:
            continue
        codes = []
        for img in headers[0].walk("img"):
            src = img.attrs.get("src", "")
            logo = logo_url.search(src)
            # ScoresAndOdds can mix both of its team-logo formats in one college game.
            if logo is None and league == "ncaaf":
                logo = _COLLEGE_ASSET_LOGO.fullmatch(src)
            code = board_team_code(logo[1], league) if logo else None
            # The alternate NFL logos contain a nickname and optional image version, not a team code.
            # Require agreement between the filename, alt label and a unique fixture nickname.
            if league == "nfl" and (asset := _NFL_ASSET_LOGO.fullmatch(src)):
                nickname = asset[1].casefold()
                matches = nicknames.get(nickname, set())
                if img.attrs.get("alt", "").strip().casefold() == nickname and len(matches) == 1:
                    code = next(iter(matches))
            codes.append(code)
        times = [n.attrs.get("data-value") for n in headers[0].walk() if n.attrs.get("data-role") == "localtime"]
        if len(codes) != 2 or not all(codes) or len(times) != 1:
            continue
        teams = tuple(codes)
        gid = tracked.get((*teams, _instant(times[0])))
        if gid is None and league == "ncaaf":
            # Some college logos carry the site's own code (mfl, uth, mis, iowd, baylor2). Fall back to the
            # team names in the logo labels, at the same kickoff, when exactly one fixture fits both sides.
            labels = [img.attrs.get("alt", "") for img in headers[0].walk("img")]
            fits = [g for g in by_kickoff.get(_instant(times[0]), ())
                    if len(labels) == 2 and college_side_matches(labels[0], g, "away")
                    and college_side_matches(labels[1], g, "home")]
            if len(fits) == 1:
                gid = fits[0]["id"]
                teams = (board_team_code(fits[0]["away_abbr"], league), board_team_code(fits[0]["home_abbr"], league))
        if gid is None:
            continue
        market = _MARKETS[markets[0]]
        quotes = _card_quotes(card, market, teams, league)
        if quotes:
            key = gid, market
            # Do not make an arbitrary choice if two different primary lines are published.
            pairs[key] = quotes if pairs.get(key, quotes) == quotes else []
    return [dict(row, game_id=gid, source="scoresandodds", provider=PROVIDER, source_url=url)
            for (gid, _), quotes in pairs.items() for row in quotes]
