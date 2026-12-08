"""The "Hỏi Actions" page: a claude.ai Artifact where the owner asks Claude about the tracker's data.

The page is self-contained, like the owner's other Ask pages: a compact digest of the analysis tables (the
"knowledge") is packaged inside the page, and the page asks Claude with the viewer's own Claude account (the
Artifact `sample` capability). There is no API key, no server and no link parameter: what the page knows is what was
packaged when it was built, so it is rebuilt and republished to refresh it:

    python -m actions_tracker ask --db data/actions.db --out <file>      # then publish <file> to ASK_URL
    ... --espn          also reads both teams' technique of tonight's games from ESPN's free game summary
    ... --pick <file>   packages a "Pick tối nay" answer (the page shows it at once, without asking Claude)
    ... --tonight       prints tonight's research, for whoever writes that answer

The page's "Cập nhật" button fires the scheduled task REFRESH_TASK in the viewer's own Claude account (the Artifact
`mcp` capability, connector "Claude Code Remote"): a cloud session then follows docs/ask-refresh.md.

The digest is small on purpose (it is sent with every question): totals and summaries in full, the most recent
plays row by row. Tables are {cols, rows} grids to save space.
"""

import json
from importlib import resources
from pathlib import Path

import pandas as pd
import requests

from actions_tracker.analysis import my_method
from actions_tracker.build_site import _records
from actions_tracker.config import TZ
from actions_tracker.game_context import SUMMARY

ASK_URL = "https://claude.ai/artifact/3pMbgv9aTTrbptD5dDhwTE"
DASHBOARD = "https://trapradar.pages.dev/"
MAX_BYTES = 120_000        # the page sends the digest with every question (the platform's cap is 256 KiB)
RECENT = {"method": 120, "second_half": 120, "rules": 80, "soccer_second_half": 60}   # newest rows kept per list
PLACEHOLDER = "/*__KNOWLEDGE__*/null"
REFRESH_TASK = "trig_01R4NyV2xoMrpCHmu6Mta16f"     # the owner's scheduled task "Hỏi Actions: cập nhật" (no schedule)
TASK_PLACEHOLDER = "/*__REFRESH_TASK__*/"
RESEARCH_MODEL = (
    "How the owner reads a game (research, hypotheses only): 1) public splits per source: a side whose money share "
    "is well above its ticket share is getting the bigger bets; DraftKings and Yahoo are real money, Fliff is play "
    "coins and weighs less. 2) Line movement against the side with most tickets is a signal; movement with it is "
    "not. 3) Expert count and units per side, and whether those experts are winning lately. 4) The side a casual "
    "bettor finds safest (famous team, prime-time game, a line that looks too easy) is a trap candidate, never a "
    "proven trap. 5) News, rest days and playoff stakes from the signals. 6) The two teams' technique (teams): one "
    "offense against the other defense, the last five results, injuries to leaders; it confirms or weakens a "
    "reading, it is not a signal alone. Sources that disagree lower confidence. "
    "A pick from this reading alone is tracked only (no money) until a forward sample of 100 plays beats 52.38%.")
_TRIM_ORDER = ("method.plays", "second_half.plays", "rules.plays", "soccer.second_half_plays", "pick_ratio",
               "today.board", "trend_radar", "experts", "nfl_playoff")


def _et(value, fmt="%m-%d %H:%M") -> str | None:
    try:
        return pd.Timestamp(value).tz_convert(TZ).strftime(fmt)
    except (TypeError, ValueError):
        return None


def _short(value):
    if isinstance(value, float):
        return None if value != value else round(value, 3)
    return value


def _grid(rows: list[dict], cols: list[str], limit: int | None = None) -> dict:
    """A table as column names plus rows of values: a third of the size of one object per row. With `limit`, only
    the first rows are kept (the callers sort newest first) and the table says so."""
    kept = rows if limit is None else rows[:limit]
    out = {"cols": cols, "rows": [[_short(r.get(c)) for c in cols] for r in kept]}
    if len(kept) < len(rows):
        out["truncated"] = True
    return out


def _rows(tables: dict, name: str) -> list[dict]:
    df = tables.get(name)
    return _records(df) if df is not None and len(df) else []


def _record(rows: list[dict], result="result", units="units") -> dict:
    wins = sum(r.get(result) == "win" for r in rows)
    losses = sum(r.get(result) == "loss" for r in rows)
    pushes = sum(r.get(result) == "push" for r in rows)
    total = sum(float(r.get(units) or 0) for r in rows if r.get(result) in ("win", "loss", "push"))
    return {"n": wins + losses + pushes, "wins": wins, "losses": losses, "pushes": pushes,
            "win_pct": round(wins / (wins + losses), 3) if wins + losses else None, "units": round(total, 2)}


def _grouped(rows: list[dict], keys: list[str], result="result", units="units") -> dict:
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault(tuple(r.get(k) for k in keys), []).append(r)
    out = [dict(zip(keys, key)) | _record(part, result, units) for key, part in groups.items()]
    if keys == ["et_date"]:
        out.sort(key=lambda r: str(r["et_date"]), reverse=True)        # newest day first
    return _grid(out, keys + ["n", "wins", "losses", "pushes", "win_pct", "units"])


def knowledge(tables: dict, now: str, teams: list[dict] | None = None, pick: str | None = None) -> dict:
    """The digest packaged in the page. `tables` are the analysis tables (analysis.build_tables); `teams` is
    team_technique() and `pick` a ready "Pick tối nay" answer, both optional."""
    today = _et(now, "%Y-%m-%d")
    with_time = lambda rows: [r | {"time_et": _et(r.get("start_time"))} for r in rows]

    decisions = with_time(_rows(tables, "Decisions"))
    majority = with_time(_rows(tables, "Upcoming"))
    for r in majority:
        r["match"] = f"{r.get('away_abbr')}@{r.get('home_abbr')}"
    board = with_time(_rows(tables, "Upcoming_Board"))
    for r in board:
        r["match"] = f"{r.get('away_abbr')}@{r.get('home_abbr')}"
    live = _rows(tables, "In_Play")

    equity = _rows(tables, "Method_Equity")                       # graded method plays with their units
    method_plays = sorted(_rows(tables, "Decision_Method"), key=lambda r: str(r.get("start_time")), reverse=True)
    overall = (_rows(tables, "Method_Equity_Summary") or [{}])[0]

    half = sorted(_rows(tables, "Second_Half_Plays"), key=lambda r: str(r.get("start_time")), reverse=True)
    half_graded = [r for r in half if r.get("result") in ("win", "loss", "push")]
    rule_plays = sorted(_rows(tables, "Rule_Plays"), key=lambda r: str(r.get("start_time")), reverse=True)

    soccer_board = sorted(_rows(tables, "Soccer_Board"), key=lambda r: r.get("signal_rank") or 999)
    soccer_rows = []
    for r in soccer_board:
        now_lines = r.get("now") or {}
        ml, total = now_lines.get("ml") or {}, now_lines.get("total") or {}
        soccer_rows.append({"time_et": _et(r.get("start_time")), "comp": r.get("comp_name"),
                            "match": f"{r.get('away_abbr')}@{r.get('home_abbr')}", "rank": r.get("signal_rank"),
                            "home": ml.get("home"), "draw": ml.get("draw"), "away": ml.get("away"),
                            "total": total.get("line"), "over": total.get("over"), "under": total.get("under"),
                            "signals": "; ".join(str(s.get("text")) for s in (r.get("signals") or [])[:3])})
    soccer_half = sorted(_rows(tables, "Soccer_2H_Plays"), key=lambda r: str(r.get("start_time")), reverse=True)
    for r in soccer_half:
        r["match"] = f"{r.get('away_abbr')}@{r.get('home_abbr')}"
        r["score_1h"] = f"{r.get('away_1h')}-{r.get('home_1h')}"
        r["score_2h"] = None if r.get("home_2h") is None else f"{r.get('away_2h')}-{r.get('home_2h')}"

    playoff = sorted(_rows(tables, "NFL_Playoff"), key=lambda r: (str(r.get("conference")), r.get("seed") or 99))
    summary_cols = ["n", "wins", "losses", "pushes", "win_pct", "units", "roi"]
    return {
        "about": {
            "site": "Actions Expert Tracker — " + DASHBOARD,
            "data_as_of_et": _et(now, "%Y-%m-%d %H:%M") + " ET", "today_et": today,
            "what_it_tracks": "Picks of Action Network experts (NFL, NCAAF, NBA; one vote per expert), the owner's "
                              "own method built on them (Cách của bạn), second-half (2H) plays, frozen forward-test "
                              "rules, and DraftKings soccer lines (EPL, La Liga, MLS).",
            "owner_method": " ".join(str(my_method.__doc__ or "").split()),
            "second_half": "At halftime: spread = back the team that lost the 1H spread, at the real 2H line; total "
                           "= opposite of the 1H result. Only the active strategy in second_half.strategy is staked; "
                           "every other 2H play (totals, NBA, NCAAF, soccer) is tracked only.",
            "actions": {"mine": "the owner's method pick, with its stake in units", "bet": "a rule that passed its test",
                        "paper": "tracked only, no money", "skip": "no bet", "conflict": "signals disagree, no bet"},
            "notes": ["Rates are fractions (0.55 = 55%). Breakeven at -110 is 0.5238.",
                      "Units: 1u risked per play unless stake_u says otherwise; profit at the play's odds.",
                      "A spread line below zero is the favorite. Dates and times are US/Eastern.",
                      "Lists of plays hold the most recent rows only; the totals cover everything."],
        },
        "today": {
            "decisions": _grid(decisions, ["et_date", "time_et", "league", "match", "market", "action", "pick",
                                           "stake_u", "reason"]),
            "majority_sides": _grid(majority, ["time_et", "league", "match", "market", "side", "votes", "total_votes",
                                               "hist_win_pct", "hist_n"]),
            "board": _grid(board, ["time_et", "league", "match", "market", "a_side", "a_votes", "a_line", "b_side",
                                   "b_votes", "b_line"]),
            "live_or_waiting": _grid(live, ["league", "match", "away_score", "home_score", "state", "detail", "market",
                                            "pick", "line", "now", "source"]),
        },
        "tonight": tonight(tables, now, teams, pick),
        "method": {
            "overall": {k: _short(overall.get(k)) for k in summary_cols + ["max_drawdown", "current_streak"]},
            "by_league_and_day_group": _grid(_rows(tables, "My_Method_Summary"),
                                             ["league", "day_group", "method"] + summary_cols + ["pending"]),
            "by_league_market": _grouped(equity, ["league", "market"], units="play_units"),
            "by_day": _grouped(equity, ["et_date"], units="play_units"),
            "plays": _grid(method_plays, ["et_date", "league", "match", "market", "pick", "line", "odds", "votes",
                                          "total_votes", "method", "stake_u", "result"], RECENT["method"]),
        },
        "second_half": {
            "strategy": _rows(tables, "Second_Half_Strategy"),
            "strategy_record": _grid(_rows(tables, "Second_Half_Strategy_Summary"),
                                     ["scope", "tracked", "pending", "wins", "losses", "pushes", "win_pct", "units", "roi"]),
            "all_tracked_by_league_market": _grouped(half_graded, ["league", "market"]),
            "all_tracked_by_day": _grouped(half_graded, ["et_date"]),
            "plays": _grid(half, ["et_date", "league", "match", "market", "pick", "line", "score_1h", "score_2h",
                                  "result", "units", "recommended", "second_source"], RECENT["second_half"]),
        },
        "rules": {
            "summary": _grid(_rows(tables, "Rule_Summary"),
                             ["rule_id", "name", "how", "league", "market"] + summary_cols + ["pending", "target_n", "decision"]),
            "plays": _grid(rule_plays, ["et_date", "rule_id", "league", "match", "market", "pick", "line", "status",
                                        "result", "units"], RECENT["rules"]),
        },
        "experts": _grid(_rows(tables, "Leaderboard"), ["rank", "expert_name"] + summary_cols),
        "consensus_by_share": _grid(_rows(tables, "Consensus"), ["league", "market", "bucket", "n", "wins", "losses",
                                                                 "win_pct", "roi", "fade_win_pct", "fade_roi"]),
        "trend_radar": _grid([r for r in _rows(tables, "Trend_Radar") if r.get("league") == "ALL"],
                             ["market", "day_group", "method", "current_n", "current_wins", "current_losses",
                              "current_roi", "prior_n", "prior_wins", "prior_losses", "prior_roi", "trend"]),
        "pick_ratio": _grid([r for r in _rows(tables, "Pick_Ratio_Matrix")
                             if r.get("league") == "ALL" and r.get("market") == "ALL" and (r.get("n") or 0) >= 3],
                            ["ratio", "day_group", "method", "n", "wins", "losses", "win_pct", "roi"]),
        "spread_flips": {
            "record": _grid(_rows(tables, "Spread_Flip_Summary"), ["league"] + summary_cols + ["pending"]),
            "open_now": _grid(with_time(_rows(tables, "Spread_Flips")),
                              ["time_et", "league", "away_abbr", "home_abbr", "team", "open_line", "current_line"]),
        },
        "soccer": {
            "upcoming_by_signal_rank": _grid(soccer_rows, ["time_et", "comp", "match", "rank", "home", "draw", "away",
                                                           "total", "over", "under", "signals"]),
            "second_half_record": _grid([r for r in _rows(tables, "Soccer_2H_Summary") if r.get("scope") == "all"],
                                        ["market", "tracked", "pending", "wins", "losses", "pushes", "win_pct", "units"]),
            "second_half_plays": _grid(soccer_half, ["et_date", "comp", "match", "market", "pick", "line", "price",
                                                     "score_1h", "score_2h", "result", "units"],
                                       RECENT["soccer_second_half"]),
            "results_90_by_day": _grid(_rows(tables, "Soccer_Daily"), ["et_date", "games", "home_wins", "draws",
                                                                       "away_wins", "overs", "unders"]),
        },
        "nfl_playoff": _grid(playoff, ["abbr", "conference", "record", "seed", "playoff_prob", "picture"]),
        "owner_tickets": _grid(_rows(tables, "Owner_Tickets"), ["et_date", "ticket_label", "ticket_type", "leg_count",
                                                               "wins", "losses", "pushes", "pending_legs"]),
    }


def _tonight_games(tables: dict, now: str) -> dict[int, dict]:
    """The games still to start today (US/Eastern), by game id."""
    today, clock = _et(now, "%Y-%m-%d"), pd.Timestamp(now)
    games: dict[int, dict] = {}
    for name in ("Upcoming_Board", "Decisions", "Featured_Markets", "Live_Games"):
        for r in _rows(tables, name):
            try:
                start, gid = pd.Timestamp(r.get("start_time")), int(r.get("game_id"))
            except (TypeError, ValueError):
                continue
            if start <= clock or _et(start, "%Y-%m-%d") != today:
                continue
            match = r.get("match") or (f"{r.get('away_abbr')}@{r.get('home_abbr')}" if r.get("away_abbr") else None)
            game = games.setdefault(gid, {"game_id": gid, "league": r.get("league"), "time_et": _et(start, "%H:%M"),
                                          "start": str(r.get("start_time")), "match": None})
            game["match"] = game["match"] or match
            game["league"] = game["league"] or r.get("league")
            if r.get("espn_event_id"):
                game["espn_event_id"] = str(r["espn_event_id"])
    return games


def _text(value, size: int = 90) -> str | None:
    return " ".join(str(value).split())[:size] if value not in (None, "") else None


def _number(value):
    try:
        return round(float(str(value).replace(",", "")), 1)
    except (TypeError, ValueError):
        return _text(value, 20)


def parse_technique(data: dict, match: str) -> list[dict]:
    """Both teams of one ESPN game summary, the away team first: record, ESPN's win %, season numbers per game,
    the last five results (oldest first), statistical leaders and the injury report."""
    comp = ((data.get("header") or {}).get("competitions") or [{}])[0]
    teams: dict[str, dict] = {}
    for c in comp.get("competitors") or []:
        team, side = c.get("team") or {}, c.get("homeAway")
        records = {r.get("type"): r.get("summary") for r in c.get("record") or []}
        teams[str(team.get("id"))] = {
            "match": match, "team": _text(team.get("abbreviation"), 6), "side": side,
            "record": _text(records.get("total"), 12),
            "record_here": _text(records.get("home" if side == "home" else "road"), 12),   # home or road record
            "espn_win_pct": None, "per_game": {}, "last_five": [], "leaders": [], "injuries": []}
    of = lambda block: teams.get(str((block.get("team") or {}).get("id")))
    predictor = data.get("predictor") or {}
    for key in ("homeTeam", "awayTeam"):
        row = teams.get(str((predictor.get(key) or {}).get("id")))
        if row:
            row["espn_win_pct"] = _number(predictor[key].get("gameProjection"))
    for block in (data.get("boxscore") or {}).get("teams") or []:
        if row := of(block):
            row["per_game"] = {_text(s.get("name"), 40): _number(s.get("displayValue"))
                               for s in (block.get("statistics") or [])[:14] if s.get("name")}
    for block in data.get("lastFiveGames") or []:
        if row := of(block):
            for ev in (block.get("events") or [])[-5:]:
                opponent = (ev.get("opponent") or {}).get("abbreviation")
                row["last_five"].append(_text(f"{str(ev.get('gameDate') or '')[5:10]} {ev.get('atVs')} {opponent} "
                                              f"{ev.get('gameResult')} {ev.get('score')}", 40))
    for block in data.get("leaders") or []:
        if row := of(block):
            for cat in (block.get("leaders") or [])[:6]:
                top = (cat.get("leaders") or [{}])[0]
                name = (top.get("athlete") or {}).get("displayName")
                if name:
                    row["leaders"].append(_text(f"{cat.get('name')}: {name} {top.get('displayValue') or ''}"))
    for block in data.get("injuries") or []:
        if row := of(block):
            for injury in (block.get("injuries") or [])[:10]:
                athlete = injury.get("athlete") or {}
                where = (injury.get("details") or {}).get("type")
                row["injuries"].append(_text(f"{athlete.get('displayName')} "
                                             f"{(athlete.get('position') or {}).get('abbreviation') or ''} "
                                             f"{injury.get('status')}" + (f" ({where})" if where else "")))
    return sorted((t for t in teams.values() if t["team"]), key=lambda t: t["side"] != "away")


def team_technique(tables: dict, now: str, get=requests.get) -> list[dict]:
    """The two teams of every game still to start today, read from ESPN's free game summary (one request per game).
    A game ESPN does not answer for is left out: the page is built all the same."""
    out = []
    for game in sorted(_tonight_games(tables, now).values(), key=lambda g: g["start"]):
        url, event = SUMMARY.get(str(game.get("league"))), game.get("espn_event_id")
        if not url or not event:
            continue
        try:
            r = get(url, params={"event": event}, timeout=30, headers={"User-Agent": "actions-tracker/1.0"})
            if r.status_code == 200:
                out.extend(parse_technique(r.json(), game["match"]))
        except (requests.RequestException, ValueError, TypeError, AttributeError):
            continue
    return out


def tonight(tables: dict, now: str, teams: list[dict] | None = None, pick: str | None = None) -> dict:
    """What the research has for the games still to start today (US/Eastern): the expert board, the method's
    decisions, signals, line movement, public splits (every reading the journal kept), news, both teams' technique
    and, when one was made with the data, the packaged "Pick tối nay" answer."""
    games = _tonight_games(tables, now)
    ids = set(games)
    name_of = lambda gid: (games.get(int(gid)) or {}).get("match") if gid is not None else None
    mine = lambda rows: [r | {"match": r.get("match") or name_of(r.get("game_id"))} for r in rows
                         if r.get("game_id") is not None and int(r["game_id"]) in ids]

    board = mine(_rows(tables, "Upcoming_Board"))
    signals = [r for r in mine(_rows(tables, "Signals")) if not str(r.get("text") or "").startswith("ESPN · Top 10")]
    latest_move: dict[tuple, dict] = {}
    for r in mine(_rows(tables, "Line_Movement")):                     # the last reading of each line
        key = (r["game_id"], r.get("market"), r.get("side"))
        if key not in latest_move or str(r.get("captured_at")) > str(latest_move[key].get("captured_at")):
            latest_move[key] = r
    splits = []
    for r in mine(_rows(tables, "Research_Journal")):
        if r.get("kind") not in ("draftkings", "yahoo", "fliff"):
            continue
        seen = r.get("last_source_updated_at") or r.get("source_updated_at") or r.get("captured_at")
        splits.append(r | {"source": r["kind"], "seen_et": _et(seen, "%H:%M"),
                           "tickets_pct": r.get("tickets_pct") if r.get("tickets_pct") is not None else r.get("picks_pct"),
                           "money_pct": r.get("money_pct") if r.get("money_pct") is not None else r.get("coins_pct")})
    splits.sort(key=lambda r: (str(r.get("match")), str(r.get("market")), str(r.get("source")), str(r.get("seen_et"))))
    news = mine(_rows(tables, "Match_News"))
    notes = [r for r in _rows(tables, "Research_Journal") if r.get("kind") == "note"][:10]
    matches = {g["match"] for g in games.values()}
    out = {
        "games": _grid(sorted(games.values(), key=lambda g: g["start"]), ["time_et", "league", "match"]),
        "decisions": _grid(mine(_rows(tables, "Decisions")), ["match", "market", "action", "pick", "stake_u", "reason"]),
        "expert_board": _grid(board, ["match", "market", "a_side", "a_votes", "a_line", "b_side", "b_votes", "b_line"]),
        "signals": _grid(signals, ["match", "market", "side", "tone", "text"]),
        "line_movement": _grid(list(latest_move.values()), ["match", "market", "team", "side", "open_line", "current_line",
                                                           "delta_from_open"]),
        "public_splits": _grid(splits, ["match", "source", "market", "side", "line", "odds", "tickets_pct", "money_pct",
                                        "seen_et"]),
        "news": _grid(news[:12], ["match", "team_abbr", "sentiment", "summary"]),
        "teams": [t for t in teams or [] if t.get("match") in matches],
        "research_model": RESEARCH_MODEL,
        "research_notes": _grid(notes, ["et_date", "match", "title", "method", "observation", "hypothesis", "follow_up"]),
    }
    if pick and pick.strip() and games:                                 # "{as_of}" in it becomes the data time
        out["packaged_pick"] = pick.strip().replace("{as_of}", _et(now, "%Y-%m-%d %H:%M") + " ET")
    return out


def tonight_text(data: dict) -> str:
    """Tonight's research as plain lines, for whoever writes the packaged pick (docs/ask-refresh.md)."""
    t = data["tonight"]
    lines = [f"data {data['about']['data_as_of_et']} | games still to start today: "
             + (", ".join(f"{r[0]} {r[2]}" for r in t["games"]["rows"]) or "none")]
    for name in ("decisions", "expert_board", "signals", "line_movement", "public_splits", "news"):
        if t[name]["rows"]:
            lines.append(f"## {name}: " + " | ".join(t[name]["cols"]))
            lines += [" | ".join("" if v is None else str(v) for v in row) for row in t[name]["rows"]]
    if t["teams"]:
        lines.append("## teams (ESPN)")
        lines += [json.dumps(team, ensure_ascii=False) for team in t["teams"]]
    if t.get("packaged_pick"):
        lines += ["## packaged_pick", t["packaged_pick"]]
    return "\n".join(lines)


def _size(data: dict) -> int:
    return len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def fit(data: dict, max_bytes: int = MAX_BYTES) -> dict:
    """Keep the digest under max_bytes: the row lists lose their oldest rows (they are newest first), the longest
    list first; totals and summaries are never cut."""
    def grid(path: str):
        node = data
        for key in path.split("."):
            node = node.get(key) if isinstance(node, dict) else None
        return node if isinstance(node, dict) and isinstance(node.get("rows"), list) else None

    while _size(data) > max_bytes:
        grids = [g for g in map(grid, _TRIM_ORDER) if g and len(g["rows"]) > 10]
        if not grids:
            break
        longest = max(grids, key=lambda g: len(g["rows"]))
        longest["rows"] = longest["rows"][: max(10, len(longest["rows"]) * 3 // 4)]
        longest["truncated"] = True
    return data


def render(data: dict) -> str:
    """The page to publish: the template with the digest packaged in its <script type="application/json">."""
    template = resources.files("actions_tracker").joinpath("templates/ask.html").read_text("utf-8")
    if template.count(PLACEHOLDER) != 1 or template.count(TASK_PLACEHOLDER) != 1:
        raise RuntimeError("templates/ask.html must contain the knowledge and task placeholders exactly once")
    template = template.replace(TASK_PLACEHOLDER, REFRESH_TASK)
    # inside a <script> the JSON stays JSON; every "<" is written as < so no tag can end the block
    packed = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    return template.replace(PLACEHOLDER, packed)


def build(tables: dict, now: str, out: Path, get=None, pick: str | None = None) -> dict:
    """Write the page. With `get` (requests.get) the teams' technique is read from ESPN; `pick` is a ready
    "Pick tối nay" answer to package."""
    data = fit(knowledge(tables, now, team_technique(tables, now, get) if get else None, pick))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(data), encoding="utf-8")
    return {"bytes": _size(data), "as_of": data["about"]["data_as_of_et"], "path": str(out),
            "teams": len(data["tonight"]["teams"]), "pick": "packaged_pick" in data["tonight"],
            "tonight": tonight_text(data)}
