"""Auditable forward tracking for the user's halftime 2H method.

Raw halftime snapshots remain evidence. A decision is materialized with the strategy, score and exact line
available at that moment. A fresh WagerHub line may replace an ESPN/BetMGM fallback before Telegram commits
the play; an announced decision is immutable so later source or strategy changes cannot rewrite history.
"""

import sqlite3

import pandas as pd

from actions_tracker.config import TZ
from actions_tracker.live import second_half_table

PLAY_COLS = ["game_id", "et_date", "league", "start_time", "match", "market", "pick_side", "pick",
             "line", "first_line", "score_1h", "score_2h", "first_result", "first_result_code",
             "first_result_team", "result", "units",
             "captured_at", "decided_at", "first_source", "second_source", "strategy_id", "action", "stake_u",
             "recommended"]
SUMMARY_COLS = ["scope", "et_date", "league", "market", "tracked", "pending", "wins", "losses",
                "pushes", "graded", "win_pct", "units", "roi"]
STRATEGY_COLS = ["strategy_id", "effective_from", "leagues", "markets", "stake_u", "label"]
STRATEGY_SUMMARY_COLS = ["scope", "strategy_id", "tracked", "pending", "wins", "losses", "pushes",
                         "graded", "win_pct", "units", "roi"]

STRATEGY_EFFECTIVE_AT = "2026-11-29T05:00:00.000Z"  # 00:00 America/New_York
ACTIVE_STRATEGY_ID = "nfl_spread_ats_rebound_v1"
LEGACY_STRATEGY_ID = "legacy_reverse_1h_v1"
ACTIVE_STAKE_U = 0.5
ACTIVE_STRATEGY_LABEL = "NFL spread · đội thua ATS 1H bật lại 2H"
WAGERHUB_FALLBACK_GRACE = pd.Timedelta(minutes=4)

DECISION_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS second_half_decisions("
    "game_id INTEGER NOT NULL, market TEXT NOT NULL CHECK(market IN ('spread','total')), "
    "strategy_id TEXT NOT NULL, action TEXT NOT NULL CHECK(action IN ('bet','track')), stake_u REAL NOT NULL, "
    "decided_at TEXT NOT NULL, pick_side TEXT NOT NULL, pick TEXT NOT NULL, line REAL NOT NULL, "
    "first_line REAL NOT NULL, first_result TEXT NOT NULL, away_score_1h INTEGER NOT NULL, "
    "home_score_1h INTEGER NOT NULL, first_source TEXT, second_source TEXT, "
    "PRIMARY KEY(game_id, market))"
)
DECISION_COLS = ["game_id", "market", "strategy_id", "action", "stake_u", "decided_at", "pick_side",
                 "pick", "line", "first_line", "first_result", "away_score_1h", "home_score_1h",
                 "first_source", "second_source"]


def _result(margin: float) -> str:
    return "win" if margin > 0 else "loss" if margin < 0 else "push"


def _units(result: str, stake_u: float = 1.0) -> float | None:
    """Return at -110; active rows use their fixed stake, track-only rows retain the one-unit research scale."""
    base = 10 / 11 if result == "win" else -1.0 if result == "loss" else 0.0 if result == "push" else None
    return None if base is None else base * stake_u


def _first_result_metadata(decision: dict) -> tuple[str, str | None]:
    """Return locale-neutral display data while preserving the original audit text.

    Old decisions stored human-readable Vietnamese/English text in ``first_result``.  The dashboard now renders
    from this stable code, so a language switch never has to parse or translate an archived sentence.
    """
    if decision.get("market") == "spread":
        return "spread_loss", str(decision.get("pick") or "") or None
    raw = str(decision.get("first_result") or "").strip().lower()
    if raw.endswith("under"):
        return "under", None
    if raw.endswith("over"):
        return "over", None
    if raw.endswith("push"):
        return "push", None
    return "unknown", None


def ensure_decision_schema(conn: sqlite3.Connection) -> None:
    conn.execute(DECISION_SCHEMA)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _utc_iso(value: str) -> str:
    """Canonical UTC milliseconds make the strategy boundary stable across Z/+00:00 inputs."""
    stamp = pd.Timestamp(value)
    stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
    return stamp.strftime("%Y-%m-%dT%H:%M:%S.%f")[:23] + "Z"


def _games(conn: sqlite3.Connection) -> dict[int, dict]:
    return {int(row["id"]): dict(row) for row in conn.execute(
        "SELECT id, league, start_time, away_abbr, home_abbr, away_name, home_name, status, away_score, home_score "
        "FROM games")}


def _candidates(snapshot: dict, game: dict) -> list[dict]:
    """Reverse-1H candidates; activation is assigned separately by league, market and decision time."""
    away = game.get("away_abbr") or game.get("away_name") or "AWAY"
    home = game.get("home_abbr") or game.get("home_name") or "HOME"
    away_1h, home_1h = int(snapshot["away_score_1h"]), int(snapshot["home_score_1h"])
    common = {"game_id": int(snapshot["game_id"]), "away_score_1h": away_1h, "home_score_1h": home_1h,
              "first_source": snapshot.get("first_source") or "ESPN"}

    def market_source(market):
        specific = snapshot.get(f"second_{market}_source")
        if specific and pd.notna(specific):
            return specific
        # A historic shared label naming multiple providers cannot identify which priced this market.
        shared = snapshot.get("second_source")
        return shared if shared in ("ESPN", "BetMGM") else "Không rõ nguồn"
    rows = []
    first_away, first_home = snapshot.get("first_spread_away"), snapshot.get("first_spread_home")
    if pd.notna(first_away) and pd.notna(first_home):
        away_margin = away_1h - home_1h + float(first_away)
        if away_margin != 0:
            side = "away" if away_margin < 0 else "home"
            line = snapshot.get(f"second_spread_{side}")
            if pd.notna(line):
                team = away if side == "away" else home
                rows.append(common | {"market": "spread", "second_source": market_source("spread"), "pick_side": side, "pick": team,
                                      "line": float(line),
                                      "first_line": float(first_away if side == "away" else first_home),
                                      "first_result": f"{team} thua ATS"})
    first_total, second_total = snapshot.get("first_total"), snapshot.get("second_total")
    if pd.notna(first_total) and pd.notna(second_total):
        points = away_1h + home_1h
        if points != float(first_total):
            first_result = "under" if points < float(first_total) else "over"
            side = "over" if first_result == "under" else "under"
            rows.append(common | {"market": "total", "second_source": market_source("total"), "pick_side": side, "pick": side.title(),
                                  "line": float(second_total), "first_line": float(first_total),
                                  "first_result": f"1H {first_result.title()}"})
    return rows


def _decision_time(conn: sqlite3.Connection, game_id: int, market: str, fallback: str) -> str:
    """Best timestamp recoverable while migrating rows created before immutable decisions existed."""
    if _table_exists(conn, "second_half_alerts"):
        row = conn.execute("SELECT sent_at FROM second_half_alerts WHERE game_id=? AND market=?",
                           (game_id, market)).fetchone()
        if row and row[0]:
            return _utc_iso(str(row[0]))
    if _table_exists(conn, "second_half_line_history"):
        row = conn.execute("SELECT min(seen_at) FROM second_half_line_history WHERE game_id=? AND market=?",
                           (game_id, market)).fetchone()
        if row and row[0]:
            return _utc_iso(str(row[0]))
    return _utc_iso(str(fallback))


def _strategy(league: str, market: str, decided_at: str) -> tuple[str, str, float]:
    if pd.Timestamp(decided_at) < pd.Timestamp(STRATEGY_EFFECTIVE_AT):
        return LEGACY_STRATEGY_ID, "track", 0.0
    active = str(league).lower() == "nfl" and market == "spread"
    return ACTIVE_STRATEGY_ID, "bet" if active else "track", ACTIVE_STAKE_U if active else 0.0


def _materialize(conn: sqlite3.Connection, now: str, legacy_only: bool,
                 prefer_wagerhub: bool = False) -> int:
    ensure_decision_schema(conn)
    snapshots = second_half_table(conn)
    if snapshots.empty:
        return 0
    games, inserted = _games(conn), 0
    for snapshot in snapshots.to_dict("records"):
        game = games.get(int(snapshot["game_id"]))
        if not game:
            continue
        for candidate in _candidates(snapshot, game):
            if conn.execute("SELECT 1 FROM second_half_decisions WHERE game_id=? AND market=?",
                            (candidate["game_id"], candidate["market"])).fetchone():
                continue
            fallback = _utc_iso(str(snapshot.get("captured_at") or now))
            current = _utc_iso(str(now))
            inferred = _decision_time(conn, candidate["game_id"], candidate["market"], fallback)
            # Current heartbeat means the line became eligible in this poll. Historical rows keep the best
            # timestamp recoverable from their old alert/line evidence.
            decided_at = current if fallback == current else inferred
            if legacy_only and pd.Timestamp(decided_at) >= pd.Timestamp(STRATEGY_EFFECTIVE_AT):
                continue
            strategy_id, action, stake_u = _strategy(game.get("league"), candidate["market"], decided_at)
            # On an S21 that has WagerHub configured, let its private 2H board get one collection cycle before
            # committing a real-money NFL spread to the ESPN fallback. The first ESPN line stays visible as
            # reference data; if WagerHub remains absent after the grace window, ESPN is still eligible.
            source = str(candidate.get("second_source") or "")
            if prefer_wagerhub and action == "bet" and "WagerHub" not in source:
                first_seen = pd.Timestamp(inferred)
                current_seen = pd.Timestamp(current)
                if current_seen - first_seen < WAGERHUB_FALLBACK_GRACE:
                    continue
            values = {**candidate, "strategy_id": strategy_id, "action": action, "stake_u": stake_u,
                      "decided_at": decided_at}
            cur = conn.execute(
                f"INSERT OR IGNORE INTO second_half_decisions({', '.join(DECISION_COLS)}) "
                f"VALUES ({', '.join('?' * len(DECISION_COLS))})",
                tuple(values.get(column) for column in DECISION_COLS))
            inserted += max(0, cur.rowcount)
    if inserted:
        conn.commit()
    return inserted


def backfill_legacy_decisions(conn: sqlite3.Connection) -> int:
    """Idempotently preserve pre-cutoff candidates without creating a new post-cutoff recommendation."""
    return _materialize(conn, STRATEGY_EFFECTIVE_AT, legacy_only=True)


def sync_second_half_decisions(conn: sqlite3.Connection, now: str, prefer_wagerhub: bool = False) -> int:
    """Materialize missing candidates once; this function never updates an existing decision.

    Old candidates are backfilled as legacy track-only rows. For a fresh halftime poll, providers have already
    run before this function, so the stored line is the exact line eligible for the recommendation. When the
    private feed is configured, a real-money ESPN fallback waits one short poll cycle for WagerHub.
    """
    return _materialize(conn, now, legacy_only=False, prefer_wagerhub=prefer_wagerhub)


def second_half_plays(conn: sqlite3.Connection) -> pd.DataFrame:
    """One row per immutable 2H decision; only its outcome is derived from the eventual final score."""
    ensure_decision_schema(conn)
    backfill_legacy_decisions(conn)
    decisions = [dict(row) for row in conn.execute(
        f"SELECT {', '.join(DECISION_COLS)} FROM second_half_decisions ORDER BY decided_at DESC, game_id DESC")]
    if not decisions:
        return pd.DataFrame(columns=PLAY_COLS)
    games, rows = _games(conn), []
    for decision in decisions:
        game = games.get(int(decision["game_id"]))
        if not game:
            continue
        away = game.get("away_abbr") or game.get("away_name") or "AWAY"
        home = game.get("home_abbr") or game.get("home_name") or "HOME"
        start = pd.Timestamp(game["start_time"])
        start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
        et_date = start.tz_convert(TZ).strftime("%Y-%m-%d")
        away_1h, home_1h = int(decision["away_score_1h"]), int(decision["home_score_1h"])
        final = game.get("status") == "complete" and game.get("away_score") is not None \
            and game.get("home_score") is not None
        away_2h = int(game["away_score"]) - away_1h if final else None
        home_2h = int(game["home_score"]) - home_1h if final else None
        valid_final = final and away_2h >= 0 and home_2h >= 0
        if decision["market"] == "spread":
            own, other = (away_2h, home_2h) if decision["pick_side"] == "away" else (home_2h, away_2h)
            margin = own + float(decision["line"]) - other if valid_final else None
        else:
            points = away_2h + home_2h if valid_final else None
            margin = (points - float(decision["line"])) * (1 if decision["pick_side"] == "over" else -1) \
                if valid_final else None
        result = _result(margin) if margin is not None else "pending"
        result_stake = float(decision["stake_u"]) if decision["action"] == "bet" else 1.0
        first_result_code, first_result_team = _first_result_metadata(decision)
        rows.append({"game_id": int(decision["game_id"]), "et_date": et_date,
                     "league": str(game.get("league") or ""), "start_time": game["start_time"],
                     "match": f"{away} @ {home}", "market": decision["market"],
                     "pick_side": decision["pick_side"], "pick": decision["pick"],
                     "line": float(decision["line"]), "first_line": float(decision["first_line"]),
                     "score_1h": f"{away_1h}-{home_1h}",
                     "score_2h": f"{away_2h}-{home_2h}" if valid_final else None,
                     "first_result": decision["first_result"],
                     "first_result_code": first_result_code, "first_result_team": first_result_team,
                     "result": result,
                     "units": _units(result, result_stake),
                     "captured_at": decision["decided_at"], "decided_at": decision["decided_at"],
                     "first_source": decision.get("first_source") or "ESPN",
                     "second_source": decision.get("second_source") or "Không rõ nguồn",
                     "strategy_id": decision["strategy_id"], "action": decision["action"],
                     "stake_u": float(decision["stake_u"]), "recommended": decision["action"] == "bet"})
    return pd.DataFrame(rows, columns=PLAY_COLS).sort_values(
        ["start_time", "game_id", "market"], ascending=[False, False, True], kind="stable").reset_index(drop=True)


def _summary_row(scope: str, et_date: str, league: str, market: str, part: pd.DataFrame) -> dict:
    wins = int((part["result"] == "win").sum())
    losses = int((part["result"] == "loss").sum())
    pushes = int((part["result"] == "push").sum())
    pending = int((part["result"] == "pending").sum())
    decisions = wins + losses
    units = float(part["units"].fillna(0).sum())
    decided = part[part["result"].isin(["win", "loss"])]
    risked = float(sum(float(r.stake_u) if r.action == "bet" else 1.0 for r in decided.itertuples()))
    return {"scope": scope, "et_date": et_date, "league": league, "market": market,
            "tracked": int(len(part)), "pending": pending, "wins": wins, "losses": losses, "pushes": pushes,
            "graded": wins + losses + pushes, "win_pct": wins / decisions if decisions else None,
            "units": units, "roi": units / risked if risked else None}


def second_half_summary(plays: pd.DataFrame) -> pd.DataFrame:
    """Daily and cumulative research records, including league/market splits and pending decisions."""
    if plays.empty:
        return pd.DataFrame(columns=SUMMARY_COLS)
    rows = []
    periods = [("all", "ALL", plays)]
    periods += [("day", str(day), part) for day, part in plays.groupby("et_date", sort=True)]
    for scope, et_date, period in periods:
        groups = [("ALL", "ALL", period)]
        groups += [(str(league), "ALL", part) for league, part in period.groupby("league", sort=True)]
        groups += [("ALL", str(market), part) for market, part in period.groupby("market", sort=True)]
        groups += [(str(league), str(market), part)
                   for (league, market), part in period.groupby(["league", "market"], sort=True)]
        rows.extend(_summary_row(scope, et_date, league, market, part)
                    for league, market, part in groups)
    return pd.DataFrame(rows, columns=SUMMARY_COLS)


def second_half_strategy() -> pd.DataFrame:
    """Machine-readable active strategy contract consumed by the dashboard."""
    return pd.DataFrame([{"strategy_id": ACTIVE_STRATEGY_ID, "effective_from": STRATEGY_EFFECTIVE_AT,
                          "leagues": "nfl", "markets": "spread", "stake_u": ACTIVE_STAKE_U,
                          "label": ACTIVE_STRATEGY_LABEL}], columns=STRATEGY_COLS)


def _strategy_summary_row(scope: str, part: pd.DataFrame, stake_u: float) -> dict:
    results = part[part["result"].isin(["win", "loss", "push"])]
    wins = int((results["result"] == "win").sum())
    losses = int((results["result"] == "loss").sum())
    pushes = int((results["result"] == "push").sum())
    pending = int((part["result"] == "pending").sum())
    decisions = wins + losses
    # The backtest simulates the same fixed stake as the active strategy; forward rows already carry it.
    units = float(sum(_units(str(result), stake_u) or 0.0 for result in results["result"]))
    risked = decisions * stake_u
    return {"scope": scope, "strategy_id": ACTIVE_STRATEGY_ID, "tracked": int(len(part)),
            "pending": pending, "wins": wins, "losses": losses, "pushes": pushes,
            "graded": int(len(results)), "win_pct": wins / decisions if decisions else None,
            "units": units, "roi": units / risked if risked else None}


def second_half_strategy_summary(plays: pd.DataFrame) -> pd.DataFrame:
    """Comparable legacy backtest and immutable post-activation forward record for the active rule."""
    if plays.empty:
        plays = pd.DataFrame(columns=PLAY_COLS)
    legacy = plays[(plays["strategy_id"] == LEGACY_STRATEGY_ID)
                   & (plays["league"].str.lower() == "nfl") & (plays["market"] == "spread")]
    forward = plays[(plays["strategy_id"] == ACTIVE_STRATEGY_ID) & plays["recommended"].astype(bool)]
    rows = [_strategy_summary_row("backtest", legacy, ACTIVE_STAKE_U),
            _strategy_summary_row("forward", forward, ACTIVE_STAKE_U)]
    return pd.DataFrame(rows, columns=STRATEGY_SUMMARY_COLS)
