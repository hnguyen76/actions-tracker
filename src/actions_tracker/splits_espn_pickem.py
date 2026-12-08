"""Community straight-up and ATS selections in the public ESPN NFL Pick'em contest."""

import logging
import math
from collections import defaultdict
from datetime import datetime

import requests

from actions_tracker.media_ats import _team_code

_API = "https://gambit-api.fantasy.espn.com/apis/v1/challenges/"
_LOG = logging.getLogger(__name__)


def _get_json(url):
    response = requests.get(url, timeout=8, allow_redirects=False)
    if response.status_code != 200:
        raise requests.HTTPError(f"ESPN Pick'em HTTP {response.status_code}")
    return response.json()


def _counter_pair(outcomes, format_id):
    counters = []
    for outcome in outcomes:
        selected = [c for c in outcome.get("choiceCounters") or []
                    if isinstance(c, dict) and c.get("scoringFormatId") == format_id]
        if len(selected) != 1:
            return None
        count, fraction = selected[0].get("count"), selected[0].get("percentage")
        if (type(count) is not int or count < 0 or type(fraction) not in (int, float)
                or not 0 <= fraction <= 1):
            return None
        counters.append((count, fraction))
    total = sum(count for count, _ in counters)
    if not total or any(not math.isclose(count / total, fraction, abs_tol=1e-5)
                        for count, fraction in counters):
        return None
    # Round the first share only: half-cent ties must still add up to exactly 100.00.
    away_pct = round(100 * counters[0][0] / total, 2)
    return [(counters[0][0], away_pct), (counters[1][0], round(100 - away_pct, 2))]


def _parse(payload, challenge, week, tracked, current_ms):
    if (payload.get("key") != challenge or payload.get("gameType") != "PICKEM"
            or (week and payload.get("requestedScoringPeriodId") != week)):
        return []
    pairs = {}
    for prop in payload.get("propositions") or []:
        if (not isinstance(prop, dict) or prop.get("type") != "COMPETITION" or prop.get("status") != "OPEN"
                or prop.get("deleted") or prop.get("dateTBD") or prop.get("bye")
                or type(prop.get("lockDate")) is not int or prop["lockDate"] <= current_ms):
            continue
        outcomes = prop.get("possibleOutcomes") or []
        if len(outcomes) != 2 or not all(isinstance(o, dict) for o in outcomes):
            continue
        sides = {outcome.get("subType"): outcome for outcome in outcomes}
        if set(sides) != {"AWAY", "HOME"}:
            continue
        away, home = sides["AWAY"], sides["HOME"]
        key = (prop.get("date"), _team_code(away.get("abbrev"), "nfl"), _team_code(home.get("abbrev"), "nfl"))
        game_id = tracked.get(key)
        if game_id is None:
            continue
        # Format 1 is standard straight-up and 3 is standard ATS; each has a separate pool.
        for market, format_id in (("ml", 1), ("spread", 3)):
            counts = _counter_pair((away, home), format_id)
            if not counts:
                continue
            lines = (None, None)
            if market == "spread":
                home_line = prop.get("spread")
                if type(home_line) not in (int, float) or not math.isfinite(home_line):
                    continue
                lines = (-home_line, home_line)
            rows = [dict(game_id=game_id, source="espn_pickem", provider="ESPN NFL Pick’em",
                         source_url=f"https://fantasy.espn.com/games/{challenge}/make-picks",
                         market=market, side=side, line=line, odds=None, tickets_pct=None, money_pct=None,
                         picks_pct=pct, pick_count=count)
                    for side, line, (count, pct) in zip(("away", "home"), lines, counts)]
            group = (game_id, market)
            pairs[group] = rows if pairs.get(group, rows) == rows else []
    return [row for rows in pairs.values() for row in rows]


def fetch_splits(games, now, get_json=None):
    """Fetch each eligible regular-season pool once; match both teams and exact scheduled kickoff."""
    now = datetime.fromisoformat(now)
    periods = defaultdict(dict)
    for game in games:
        kickoff = datetime.fromisoformat(game["start_time"])
        if kickoff <= now or game.get("league", "nfl") != "nfl" or game.get("status") not in (None, "pre", "scheduled"):
            continue
        season = game.get("season") or (kickoff.year - (kickoff.month < 7))
        week = game.get("week")
        if week is not None and (type(week) is not int or not 1 <= week <= 18):
            continue
        tracked = periods[(season, week)]
        key = (round(kickoff.timestamp() * 1000), _team_code(game["away_abbr"], "nfl"),
               _team_code(game["home_abbr"], "nfl"))
        tracked[key] = game["id"] if key not in tracked else None
    rows = []
    for (season, week), games_by_key in periods.items():
        challenge = f"nfl-pickem-{season}"
        url = _API + challenge + (f"?scoringPeriodId={week}" if week else "")
        try:
            payload = (get_json or _get_json)(url)
        except (OSError, requests.RequestException, ValueError) as exc:
            _LOG.warning("ESPN Pick'em week %s unavailable (%s)", week, type(exc).__name__)
            continue
        if isinstance(payload, dict):
            rows.extend(_parse(payload, challenge, week, games_by_key, now.timestamp() * 1000))
    return rows
