"""Yahoo Fantasy NFL contest picks. These percentages describe entries in two different pools."""

import re
from collections import defaultdict
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urljoin, urlsplit
from zoneinfo import ZoneInfo

import requests

from actions_tracker.media_ats import _team_code
from actions_tracker.media_picks import _Tree

BOARD_URL = "https://football.fantasysports.yahoo.com/pickem/pickdistribution"
_ET = ZoneInfo("America/New_York")
_MODES = {"No Spread or Confidence": ("", "ml"), "Spread Only": ("s", "spread")}


def _link(href):
    url = urljoin(BOARD_URL, (href or "").strip())
    parts = urlsplit(url)
    if parts._replace(query="", fragment="").geturl() != BOARD_URL or parts.fragment:
        return None
    values = parse_qs(parts.query, keep_blank_values=True)
    if set(values) - {"week", "type", "gid"} or values.get("gid", [""]) != [""]:
        return None
    week, mode = values.get("week", []), values.get("type", [])
    if len(week) != 1 or not re.fullmatch(r"[0-9]{1,2}", week[0]) or mode not in ([""], ["s"]):
        return None
    number = int(week[0])
    return (number, mode[0], url) if 1 <= number <= 22 else None


def _identified(root, ident):
    return next((n for n in root.walk() if n.attrs.get("id") == ident), None)


def _single(parent, tag, cls=None):
    nodes = list(parent.walk(tag, cls))
    return nodes[0].text() if len(nodes) == 1 else ""


def _parse_page(root, games, requested_week, requested_type):
    content, tabs = _identified(root, "ysf-pickdistribution"), _identified(root, "ysf-dist-nav")
    if not content or not tabs:
        return [], None
    heading = re.fullmatch(r"Pick Distribution - Week (\d+)", _single(content, "h3"), re.I)
    if not heading:
        return [], None
    week = int(heading[1])
    if requested_week is not None and requested_week != week:
        return [], None
    selected = []
    spread_url = None
    for li in tabs.walk("li"):
        for a in li.walk("a"):
            mode = _MODES.get(a.text())
            target = _link(a.attrs.get("href"))
            if not mode or not target or target[:2] != (week, mode[0]):
                continue
            if mode[1] == "spread":
                spread_url = target[2]
            if "selected" in li.attrs.get("class", "").split():
                selected.append((mode, target[2]))
    if len(selected) != 1 or selected[0][0][0] != requested_type:
        return [], None
    (_, market), source_url = selected[0]
    groups = defaultdict(list)
    for card in content.walk("div", "ysf-matchup-dist"):
        team_codes = [n.text() for n in card.walk("th")]
        if len(team_codes) != 3 or team_codes[1]:
            continue
        codes = [_team_code(team_codes[i], "nfl") for i in (0, 2)]
        kickoff = _single(card, "h4")
        matched = [g for g in games if g["clock"] == kickoff
                   and g.get("week") in (None, week) and set(g["sides"]) == set(codes)]
        if len(matched) != 1:
            continue
        game = matched[0]
        entries = list(card.walk("dl"))
        if len(entries) != 2:
            continue
        picks = []
        for n, code in zip(entries, codes):
            side = game["sides"][code]
            team = _single(n, "dd", "team")
            label = _single(n, "a")
            city = re.sub(r"\s*\([^()]+\)$", "", label).lower().strip()
            if not city or not game[side + "_name"].lower().startswith(city + " "):
                break
            if ("@" in team and side != "home") or _single(n, "dt", "percent") not in {
                    "Favorite Pick Percentage", "Underdog Pick Percentage"}:
                break
            pct = re.fullmatch(r"(\d{1,3})%", _single(n, "dd", "percent"))
            points = re.search(r"\(([+\-−]?\d+(?:\.\d+)?) pts?\)$", team)
            if not pct or (points is not None) != (market == "spread"):
                break
            line = float(points[1].replace("−", "-")) if points else None
            picks.append(dict(game_id=game["id"], source="yahoo_pickem", provider="Yahoo Fantasy Pick’em",
                              source_url=source_url, market=market, side=side, line=line, picks_pct=int(pct[1]),
                              odds=None, tickets_pct=None, money_pct=None, pick_count=None))
        if (len(picks) == 2 and sum(r["picks_pct"] for r in picks) == 100
                and (market == "ml" or picks[0]["line"] == -picks[1]["line"])):
            groups[game["id"]].append(picks)
    return [q for pairs in groups.values() if len(pairs) == 1 for q in pairs[0]], spread_url


def _get(url):
    response = requests.get(url, timeout=(3, 6), allow_redirects=False)
    if response.status_code != 200:
        raise requests.HTTPError(f"Yahoo Fantasy returned HTTP {response.status_code}")
    return response.text


def fetch_splits(games, now, get_text=None):
    current = datetime.fromisoformat(now)
    tracked = []
    for game in games:
        start = datetime.fromisoformat(game["start_time"]).astimezone(_ET)
        if not current < start <= current + timedelta(days=8):
            continue
        sides = {_team_code(game[side + "_abbr"], "nfl"): side for side in ("away", "home")}
        if len(sides) != 2:
            continue
        meridiem = start.strftime("%p").lower()
        label = f"{start:%A, %b} {start.day}, {start.hour % 12 or 12}:{start:%M} {meridiem} {start:%Z}"
        tracked.append(dict(game, sides=sides, clock=label))
    if not tracked:
        return []
    get = get_text or _get
    current_page = _Tree(get(BOARD_URL)).root
    wanted_weeks = {g.get("week") for g in tracked}
    extra = []
    week_nav = _identified(current_page, "ysf-tertiary-week")
    if week_nav:
        for li in week_nav.walk("li"):
            if "selected" in li.attrs.get("class", "").split():
                continue
            for a in li.walk("a"):
                target = _link(a.attrs.get("href"))
                if target and target[0] in wanted_weeks and target[1] == "":
                    extra.append(target)
    out = []
    def add_week(root, week):
        straight, spread_url = _parse_page(root, tracked, week, "")
        out.extend(straight)
        if spread_url:
            try:
                spread = _Tree(get(spread_url)).root
                out.extend(_parse_page(spread, tracked, _link(spread_url)[0], "s")[0])
            except requests.RequestException:
                pass  # Still return the verified straight-up pool.
    add_week(current_page, None)
    for week, _, url in list(dict.fromkeys(extra))[:1]:
        try:
            add_week(_Tree(get(url)).root, week)
        except requests.RequestException:
            continue
    return out
