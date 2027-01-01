"""Read-only game cards for the Eastern-time slate, independent of pick eligibility."""

import json
import math
import sqlite3
from collections import defaultdict

import pandas as pd

from actions_tracker.analysis.decisions import _line
from actions_tracker.analysis.signals import game_signals
from actions_tracker.prediction_markets import SOURCES as PREDICTION
from actions_tracker.player_rankings import valid_ranking_value

MARKET_SIDES = {"spread": ("away", "home"), "total": ("over", "under"), "ml": ("away", "home")}


def _time(value):
    try:
        stamp = pd.Timestamp(value)
        return stamp.tz_localize("UTC") if stamp.tz is None else stamp.tz_convert("UTC")
    except (TypeError, ValueError):
        return pd.NaT


def _pregame(value, now, start):
    captured = _time(value)
    return pd.notna(captured) and captured <= now and captured < start


def _observed(quote):
    return quote.get("captured_at") or quote.get("source_updated_at")


def _items(value):
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _json_safe(value):
    """Old cached summaries and external odds may contain JSON-incompatible floats."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    return value


def _game_rows(frame, ids):
    if frame is None or frame.empty:
        return []
    part = frame.loc[frame["game_id"].isin(ids)].astype(object)
    return part.where(part.notna(), None).to_dict("records")


def _issued(row):
    return row.get("action") in ("mine", "bet") and (row.get("stake_u") or 0) > 0


def _decisions(conn, tables, ids, placeholders, now):
    # Current decision rows carry the text and line actually displayed before kickoff.
    decisions = {(r["game_id"], r["market"]): r for r in _game_rows(tables.get("Decisions"), ids) if _issued(r)}
    # After kickoff the method table can include retrospective research rows.
    # Only a real pregame lock or archived pregame decision proves a play was issued.
    locks = {(r[0], r[1]) for r in conn.execute(
        f"SELECT game_id, market FROM decision_method_locks WHERE game_id IN ({placeholders}) "
        "AND julianday(locked_at) < julianday(start_time) AND julianday(locked_at) <= julianday(?)", (*ids, now))}
    for r in _game_rows(tables.get("Decision_Method"), ids):
        key = r["game_id"], r["market"]
        if key not in locks or not r.get("stake_u") or r["stake_u"] <= 0:
            continue
        fields = {name: r.get(name) for name in
                  ("bet_side", "line", "odds", "stake_u", "line_source", "line_captured_at", "votes", "total_votes", "result")}
        existing = decisions.get(key)
        if existing is None:
            decisions[key] = fields | {"action": "mine", "pick": r["pick"] + _line(r["market"], r.get("line"))}
        elif existing["action"] == "mine":
            existing.update(fields)
    for r in _game_rows(tables.get("Pregame_Snapshots"), ids):
        if (r.get("capture_phase") != "pregame" or _time(r["start_time"]) > _time(now)
                or not _pregame(r.get("captured_at"), _time(now), _time(r["start_time"]))):
            continue
        try:
            archived = json.loads(r["snapshot_json"]).get("decisions", [])
        except (ValueError, TypeError, AttributeError):
            continue
        key = r["game_id"], r["market"]
        for decision in archived:
            if _issued(decision) and (decision.get("action") == "bet" or key not in decisions):
                decisions[key] = decision
                break
    return decisions


def _action_splits(rows, game, now, start):
    """Use the two reported sides from a single Action Network consensus observation."""
    by_stamp = defaultdict(dict)
    for row in rows:
        if _pregame(row["captured_at"], now, start):
            by_stamp[(row["market"], row["captured_at"])][row["side"]] = row
    quotes = {}
    for (market, captured), sides in by_stamp.items():
        pair = MARKET_SIDES.get(market, ())
        if not pair or not all(side in sides for side in pair):
            continue
        metrics = []
        for metric in ("tickets_pct", "money_pct"):
            a, b = (sides[side][metric] for side in pair)
            if all(isinstance(v, (int, float)) and 0 <= v <= 100 for v in (a, b)) and abs(a + b - 100) < 0.02:
                metrics.append(metric)
        if not metrics:
            continue
        quotes[market] = {
            "market": market, "split_source": "action_network", "source_label": "Action Network",
            "provider": "Action Network", "sample_type": "book", "captured_at": captured,
            "sides": [{"label": game.get(side + "_abbr") or side.title(), "line": sides[side]["line"],
                       **{m: sides[side][m] for m in metrics}} for side in pair],
        }
    return quotes


def _lines(rows, openings, game, now, start):
    captured = game.get("line_captured_at")
    if _pregame(captured, now, start):
        label = "ESPN"
        if game.get("line_provider") and game["line_provider"] != "ESPN":
            label += " · " + game["line_provider"]
        rows = [*rows, *(r | {"source": label, "captured_at": captured} for r in game.get("pregame_lines") or [])]
    best = {}
    for row in rows:
        market, side = row["market"], row["side"]
        if side not in MARKET_SIDES.get(market, ()) or not _pregame(row.get("captured_at"), now, start):
            continue
        if (row.get("odds") if market == "ml" else row.get("line")) is None:
            continue
        priority = (row["source"] == "WagerHub", _time(row["captured_at"]))
        key = market, side
        if key not in best or priority >= best[key][0]:
            best[key] = (priority, {field: row.get(field) for field in ("side", "line", "odds", "source", "captured_at")})
    for opening in sorted(openings, key=lambda r: _time(r["captured_at"]), reverse=True):
        key = opening["market"], opening["side"]
        if key in best and _pregame(opening["captured_at"], now, start):
            best[key][1].update(open_line=opening["line"], open_odds=opening["odds"], open_source="ESPN",
                                open_captured_at=opening["captured_at"])
    return {market: [best[market, side][1] for side in pair if (market, side) in best]
            for market, pair in MARKET_SIDES.items()}


def _top10_watch(game, splits, rankings):
    """Return the side with more distinct Top 10 players and the public spread side."""
    shares = []
    for source in ("draftkings", "yahoo"):
        sides = splits.get(source, {}).get("sides", [])
        if len(sides) != 2:
            continue
        # latest_market_splits orders spread quotes away, home. Books may round to 101%.
        away, home = (s.get("tickets_pct") for s in sides)
        if (all(isinstance(v, (int, float)) and 0 <= v <= 100 for v in (away, home))
                and abs(away + home - 100) <= 1):
            shares.append((away, home))
    if not shares:
        return None, None
    away_pct, home_pct = (sum(values) / len(shares) for values in zip(*shares))
    if max(away_pct, home_pct) < 60:
        return None, None
    public = "away" if away_pct >= 60 else "home"
    players = {"away": set(), "home": set()}
    for item in rankings:
        side = item.get("side")
        if not side:
            side = next((s for s in players if game.get(s + "_abbr") == item.get("team")), None)
        if side in players and item.get("player"):
            players[side].add(item["player"])
    if len(players["away"]) == len(players["home"]):
        return None, None
    leader = "away" if len(players["away"]) > len(players["home"]) else "home"
    return leader, public


def today_games(conn: sqlite3.Connection, now: str, *, fixtures, tables, sources, pick_totals,
                player_rankings, source_as_of=None, rankings_as_of=None) -> pd.DataFrame:
    """Join the already-collected public signals in bulk. A fixture never implies an issued bet."""
    if not fixtures:
        return pd.DataFrame()
    aliases = {int(alias): int(g["game_id"]) for g in fixtures for alias in (g["game_id"], g.get("schedule_id")) if alias}
    ids = list(aliases)
    placeholders = ",".join("?" for _ in ids)
    # Restrict reads to today's ids. Many lines can accumulate between opening and kickoff.
    def grouped(sql, params=()):
        indexed = defaultdict(list)
        for row in conn.execute(sql, (*ids, *params)):
            indexed[aliases[row["game_id"]]].append(dict(row))
        return indexed

    price_rows = grouped(f"""
        SELECT game_id,market,side,line,odds,source,captured_at FROM (
            SELECT s.*, ROW_NUMBER() OVER (PARTITION BY s.game_id,s.market,s.side,s.source
                ORDER BY julianday(s.captured_at) DESC) AS seq
            FROM line_snapshots s JOIN games g ON g.id=s.game_id
            WHERE s.game_id IN ({placeholders}) AND s.source IN ('ESPN','WagerHub')
              AND julianday(s.captured_at) < julianday(g.start_time)
              AND julianday(s.captured_at) <= julianday(?)
              AND ((s.market='ml' AND s.odds IS NOT NULL) OR (s.market!='ml' AND s.line IS NOT NULL))
        ) WHERE seq=1""", (now,))
    public_rows = grouped(f"SELECT * FROM public_splits WHERE game_id IN ({placeholders})")
    sharp_rows = grouped(f"""
        SELECT s.game_id, s.market, s.side, s.line, s.odds, s.captured_at FROM sharp_lines s JOIN games g ON g.id=s.game_id
        WHERE s.game_id IN ({placeholders}) AND julianday(s.captured_at) < julianday(g.start_time)
          AND julianday(s.captured_at) <= julianday(?)
        ORDER BY julianday(s.captured_at)""", (now,))
    contexts = grouped(f"SELECT * FROM game_context WHERE game_id IN ({placeholders})")
    openings = grouped(f"SELECT * FROM opening_lines WHERE game_id IN ({placeholders})")
    saved_ranks = grouped(f"SELECT * FROM game_player_rankings WHERE game_id IN ({placeholders})")
    forecasts = grouped(f"SELECT * FROM game_weather WHERE game_id IN ({placeholders})")
    decisions = _decisions(conn, tables, ids, placeholders, now)
    playoff = defaultdict(list)
    frame = tables.get("Pregame_Playoff")
    if frame is not None and len(frame):
        for row in frame.to_dict("records"):
            playoff[int(row["game_id"])].append(row)
    scores = {r["game_id"]: r for r in _game_rows(tables.get("Scores"), ids)}
    own = tables.get("Own_Lines")
    own = {str(r["event_id"]): {k: r[k] for k in ("spread_home", "total", "p_home", "ml_home", "ml_away", "basis")}
           for r in own.to_dict("records")} if own is not None and len(own) else {}
    clock = _time(now)
    rank_clock = _time(rankings_as_of or now)
    # A collection cycle can begin before its book requests finish. Each source
    # has its own verified read time, while kickoff is always a strict cutoff.
    cutoffs = {k: _time(v) for k, v in (source_as_of or {}).items() if v}
    output = []
    for game in fixtures:
        gid = int(game["game_id"])
        game_ids = tuple(dict.fromkeys(i for i in (gid, game.get("schedule_id")) if i))
        start = _time(game["start_time"])
        context = max((row for row in contexts[gid] if _pregame(row["updated_at"], clock, start)),
                      key=lambda r: _time(r["updated_at"]), default={})
        technical = _items(context.get("technique_json"))
        context = {k: v for k, v in context.items() if k not in {"game_id", "technique_json"}}
        for key in ("home_key_injuries", "away_key_injuries"):
            if key in context:
                context[key] = _items(context[key])
        weather = max((r for r in forecasts[gid] if _pregame(r["updated_at"], clock, start)),
                      key=lambda r: _time(r["updated_at"]), default=None)
        prices = _lines(price_rows[gid], openings[gid], game, clock, start)
        action = _action_splits(public_rows[gid], game, clock, start)
        latest_ranks = [r for r in player_rankings.get(gid, []) if _pregame(r.get("captured_at"), rank_clock, start)]
        checked_at = max((r["captured_at"] for r in latest_ranks), key=_time, default=None)
        for saved in saved_ranks[gid]:
            stamp = saved["captured_at"]
            if (_pregame(stamp, rank_clock, start) and (checked_at is None or _time(stamp) > _time(checked_at))
                    and (rank_clock >= start or rank_clock - _time(stamp) <= pd.Timedelta(hours=2))):
                checked_at, latest_ranks = stamp, _items(saved["items_json"])
        # A schedule-only record may later acquire an Action abbreviation (e.g. LAR -> LA).
        latest_ranks = [r | {"team": game.get(r["side"] + "_abbr") or r.get("team")}
                        if r.get("side") in ("away", "home") else r for r in latest_ranks
                        if isinstance(r, dict) and isinstance(r.get("rank"), int) and 1 <= r["rank"] <= 10
                        and valid_ranking_value(r.get("value")) and _pregame(r.get("captured_at"), rank_clock, start)]
        markets = []
        for market, sides in MARKET_SIDES.items():
            splits = {}
            for source, board in sources.items():
                candidates = [board[(i, market)] for i in game_ids if (i, market) in board]
                quotes = [q for q in candidates if _pregame(_observed(q), cutoffs.get(source, clock), start)]
                if quotes:
                    splits[source] = max(quotes, key=lambda q: _time(_observed(q)))
            if market in action:
                splits["action_network"] = action[market]
            experts = [{"side": side, **pick_totals.get((gid, market, side), {"count": 0, "units": 0.0, "missing": 0})}
                       for side in sides]
            markets.append({"market": market, "experts": experts, "issued": decisions.get((gid, market)),
                            "lines": prices[market], "splits": splits})
        row = {k: v for k, v in game.items() if k not in ("opening_lines", "pregame_lines", "line_provider", "line_captured_at")}
        row["match"] = f"{game['away_abbr']}@{game['home_abbr']}"
        state = row.get("status") or "scheduled"
        score = scores.get(gid, {})
        if score.get("state") == "final" or (score.get("state") == "live" and state not in ("final", "postponed", "canceled")
                                              and (state != "live" or _time(score.get("updated_at")) > _time(row.get("updated_at")))):
            state = score["state"]
            row.update({k: score.get(k) for k in ("away_score", "home_score", "detail")})
        markets_quotes = {source: board[(i, "ml")] for source, board in sources.items() if source in PREDICTION
                          for i in game_ids if (i, "ml") in board}
        sharp = {}
        for quote in sharp_rows[gid]:  # oldest first: the last read wins
            sharp.setdefault(quote["market"], {})[quote["side"]] = quote
        market_splits = {m["market"]: m["splits"] for m in markets}
        signals = game_signals(game, context, prices, playoff.get(gid) or [p for i in game_ids for p in playoff.get(i, [])],
                               markets_quotes, market_splits, sharp)
        row["top10_watch"], row["top10_public_side"] = _top10_watch(game, market_splits["spread"], latest_ranks)
        row["own_line"] = own.get(str(game.get("espn_event_id")))      # 🧪 tracked only: actions_tracker.own_line
        row.update(state=state, context=context, signals=signals, weather=weather, technique=technical, markets=markets,
                   player_rankings=latest_ranks, player_rankings_checked_at=checked_at)
        output.append(_json_safe(row))
    return pd.DataFrame(output)
