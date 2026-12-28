"""The NFL run-in and official CFP schedule from ESPN scoreboard events."""

import re

from actions_tracker import daily_schedule, live

CFP_SCHEDULE = ("https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard"
                "?dates={season}&seasontype=3&week=1&groups=80&limit=300")

_CFP_ROUNDS = {"first round": "first", "quarterfinal": "quarter", "semifinal": "semi",
               "national championship": "title"}
_CFP = re.compile(r"^(?:College Football Playoff|CFP) (First Round|Quarterfinal|Semifinal|National Championship)\b",
                  re.IGNORECASE)
_NFL_ROUNDS = {1: "wildcard", 2: "divisional", 3: "conference"}


def _round_and_headline(league, event, comp):
    kind = live._score_int(event["season"]["type"])
    headlines = [text for note in comp.get("notes") or [] if isinstance(note, dict)
                 and (text := live._text(note.get("headline")))]
    if league == "ncaaf" and kind == 3:
        for headline in headlines:
            if match := _CFP.match(headline):
                stage = _CFP_ROUNDS[match[1].lower()]
                if stage == "first":
                    return stage, ""
                if stage == "title":
                    return stage, headline[match.start(1):]
                return stage, re.sub(r"^ at (?:the )?", "", headline[match.end():], flags=re.I).strip()
    if league == "nfl":
        week = live._score_int(event["week"]["number"])
        headline = headlines[0] if headlines else ""
        if kind == 2 and week in (16, 17, 18):
            return f"week{week}", headline
        if kind == 3:
            # The Super Bowl is week 4 or 5 depending on whether ESPN includes a Pro Bowl.
            label = " ".join([*headlines, str(event.get("name", ""))]).lower()
            if "pro bowl" not in label:
                if "super bowl" in label:
                    return "superbowl", headline
                if week in _NFL_ROUNDS:
                    return _NFL_ROUNDS[week], headline
    return None, None


def _row(league, event, season, now):
    event_id = str(event["id"])
    if not event_id.isdecimal() or len(event_id) > 12 or live._score_int(event["season"]["year"]) != season:
        return None
    comp = event["competitions"][0]
    stage, headline = _round_and_headline(league, event, comp)
    if not stage:
        return None
    status = (event.get("status") or comp.get("status") or {}).get("type") or {}
    state = daily_schedule._status(status)
    venue = comp.get("venue") or {}
    address = venue.get("address") or {}
    row = {
        "league": league, "event_id": event_id, "round": stage,
        "start_time": daily_schedule._iso(event.get("date") or comp["date"]),
        "time_valid": comp.get("timeValid") is True, "headline": headline,
        "venue": live._text(venue.get("fullName")) or "",
        "location": ", ".join(part for key in ("city", "state") if (part := live._text(address.get(key)))),
        "tv": " / ".join(live._broadcast_names(comp)), "state": state,
        "detail": live._text(status.get("shortDetail")) or "", "captured_at": now,
    }
    sides = {c["homeAway"]: c for c in comp["competitors"]}
    if len(comp["competitors"]) != 2 or set(sides) != {"home", "away"}:
        return None
    for side, competitor in sides.items():
        abbr = live._text(competitor["team"].get("abbreviation"))
        if not abbr:
            return None
        team_id = live._team_id(competitor) if abbr != "TBD" else None
        rank = live._score_int((competitor.get("curatedRank") or {}).get("current"))
        row[side + "_id"] = team_id
        row[side + "_abbr"] = abbr
        row[side + "_seed"] = rank if league == "ncaaf" and team_id and rank and rank <= 12 else None
        row[side + "_score"] = live._score_int(competitor.get("score")) if state in ("live", "final") else None
    if row["away_id"] and row["away_id"] == row["home_id"]:
        return None
    return row


def schedule_rows(league: str, payload: dict, season: int, now: str) -> list[dict]:
    """Return one row per event in kickoff order, including unassigned playoff slots."""
    events = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(events, list) or league not in ("ncaaf", "nfl"):
        return []
    rows = {}
    for event in events:
        try:
            row = _row(league, event, season, now)
        except (KeyError, IndexError, ValueError, TypeError, AttributeError, OverflowError):
            # A partial event should not discard verified games from the rest of the slate.
            continue
        if row:
            # Overlapping calendar responses can include an older scheduled copy.
            previous = rows.get(row["event_id"])
            if previous and previous["state"] == "final" and row["state"] != "final":
                continue
            if previous and previous["state"] == "live" and row["state"] == "scheduled":
                continue
            rows[row["event_id"]] = row
    return sorted(rows.values(), key=lambda r: (r["start_time"], r["event_id"]))
