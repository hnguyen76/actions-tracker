"""The user's dated pick method, shown on its own above the frozen rules.

Historical rows retain the method that was active on their ET date. From 2026-12-01, the Decision card
covers spread, total and moneyline in NFL/NCAAF/NBA. Follow the majority on weekdays, fade it on weekends.
The five-expert minimum drops to three on weekdays only from 2026-12-26. Count one vote per expert
(latest pick before kickoff).
"""

import sqlite3
from datetime import date

import pandas as pd

from actions_tracker.analysis.stats import SUMMARY_KEYS, summarize
from actions_tracker.config import TZ
from actions_tracker.grading import grade_side

MIN_PICKS = 5
WEEKEND_FOLLOW_FROM = "2026-11-29"
WEEKEND_MIN_SHARE = .75
CURRENT_METHOD_FROM = "2026-12-01"
CURRENT_MIN_VOTES = 5
WEEKDAY_CHANGE_FROM = "2026-12-26"
WEEKDAY_MIN_VOTES = 3
LEAGUES = ("nfl", "ncaaf")
PLAY_COLS = ["game_id", "league", "start_time", "et_date", "day_group", "match", "crowd", "votes", "total_votes",
             "method", "bet_side", "pick", "line", "odds", "stake_u", "status", "result"]
SUMMARY_COLS = (["league", "day_group", "method", "hist_wins", "hist_losses", "hist_pushes", "hist_win_pct", "hist_n"]
                + SUMMARY_KEYS + ["pending"])
_FLIP = {"win": "loss", "loss": "win", "push": "push"}
_OTHER = {"home": "away", "away": "home", "over": "under", "under": "over"}

# These constants preserve the input floor and dated behavior before CURRENT_METHOD_FROM. Do not raise the
# input floor: old rows still need to be reconstructed under the rule that was active on their date.
WEEKDAY_DECISION_VOTES = 2
# Owner, 2026-12-28: lock a pick 10 minutes before kickoff, on the expert count at that time. The pregame Telegram
# run (every 5 minutes, alerts.ALERT_WINDOW_MIN = 10) collects fresh picks and lines first, so it always locks.
# Before the window the shown pick follows the latest picks (latest book line) and may change or disappear.
LOCK_LEAD_MIN = 10
WEEKDAY_DECISION_LEAGUES = ("nfl", "ncaaf", "nba")
WEEKDAY_DECISION_MARKETS = ("spread", "total", "ml")
DECISION_PLAY_COLS = ["game_id", "league", "market", "start_time", "et_date", "day_group", "match", "crowd",
                      "votes", "total_votes", "method", "bet_side", "pick", "line", "odds", "stake_u", "status", "result", "line_source", "line_captured_at", "corrected_result"]
_DECISION_LOCK_COLS = DECISION_PLAY_COLS[:16] + ["line_source", "line_captured_at"]

# Audited 2026-12-05: Miami -2.75 was the median of -3 and -2.5 expert picks,
# with no book quote at the lock time. Keep the original DB row, not a fabricated correction.
_KNOWN_DERIVED_LOCKS = {(309833, "spread")}

# Owner correction requested on Dec 5 after the original -2.75 was found to be a
# calculated median. Keep the original lock intact in SQLite; this changes only
# the displayed/graded research view, and never backdates the corrected price.
_MIAMI_CORRECTION_EFFECTIVE = pd.Timestamp("2026-12-05T17:33:34Z")


def current_min_votes(et_date: str) -> int:
    """Majority-side expert threshold for the ET kickoff date, from 2026-12-01."""
    if et_date >= WEEKDAY_CHANGE_FROM and date.fromisoformat(et_date).weekday() < 5:
        return WEEKDAY_MIN_VOTES
    return CURRENT_MIN_VOTES


def _num(v):
    return None if v is None or pd.isna(v) else float(v)


def _bet_line(picks: pd.DataFrame, game_id, bet_side: str, market: str = "spread"):
    """Closing line of the side we bet when there is one, else the experts' median line for it."""
    if market == "ml":
        return None
    rows = picks[(picks["game_id"] == game_id) & (picks["market"] == market)] if not picks.empty else picks
    if rows.empty:
        return None
    own = rows[rows["pick_side"] == bet_side]
    for col in ("close_line",):
        if col in rows and own[col].notna().any():
            return _num(own[col].dropna().iloc[0])
    if own["line"].notna().any():
        return _num(pd.to_numeric(own["line"], errors="coerce").median())
    other = rows[rows["pick_side"] == _OTHER[bet_side]]
    if "close_line" in rows and other["close_line"].notna().any():
        value = _num(other["close_line"].dropna().iloc[0])
        return -value if market == "spread" else value
    med = _num(pd.to_numeric(other["line"], errors="coerce").median()) if len(other) else None
    return None if med is None else (-med if market == "spread" else med)


def _pick_label(r, side: str) -> str:
    if side == "home":
        return r.home_abbr
    if side == "away":
        return r.away_abbr
    return side.title()


def _new_weekend_rule(local, votes: int, total: int) -> bool:
    """The owner changed the weekend rule on 2026-11-29 ET; never rewrite earlier settled picks."""
    return (local.strftime("%Y-%m-%d") >= WEEKEND_FOLLOW_FROM and votes >= MIN_PICKS and total > 0
            and votes / total >= WEEKEND_MIN_SHARE)


def _stake_u(local, votes: int, total: int) -> float:
    """Current rows use 1u; preserve the Nov 29-30 weekend sizing on historical rows."""
    if local.strftime("%Y-%m-%d") >= CURRENT_METHOD_FROM:
        return 1.0
    if local.day_of_week >= 5 and local.strftime("%Y-%m-%d") >= WEEKEND_FOLLOW_FROM:
        return 1.0 if total and votes / total >= .90 else .5
    return 1.0


def my_method_plays(cg: pd.DataFrame, picks: pd.DataFrame) -> pd.DataFrame:
    if cg.empty:
        return pd.DataFrame(columns=PLAY_COLS)
    sel = cg[(cg["market"] == "spread") & cg["league"].isin(LEAGUES)]
    rows = []
    for r in sel.itertuples():
        local = pd.Timestamp(r.start_time).tz_convert(TZ)
        weekday = local.day_of_week <= 4
        votes, total = int(r.votes), int(r.total_votes)
        et_date = local.strftime("%Y-%m-%d")
        current = et_date >= CURRENT_METHOD_FROM
        modern_weekend = not weekday and WEEKEND_FOLLOW_FROM <= et_date < CURRENT_METHOD_FROM
        if current:
            if votes < current_min_votes(et_date):
                continue
            follow = weekday
        else:
            if weekday and total < MIN_PICKS:
                continue
            if modern_weekend and not _new_weekend_rule(local, votes, total):
                continue
            if not weekday and not modern_weekend and total < MIN_PICKS:
                continue
            follow = weekday or modern_weekend
        bet = r.side if follow else _OTHER[r.side]
        team = lambda s: r.home_abbr if s == "home" else r.away_abbr  # noqa: E731
        res = r.side_result if isinstance(r.side_result, str) else None
        result = res if follow or res is None else _FLIP.get(res, res)
        rows.append({
            "game_id": int(r.game_id), "league": r.league, "start_time": r.start_time,
            "et_date": et_date, "day_group": "T2-6" if weekday else "T7-CN",
            "match": f"{r.away_abbr}@{r.home_abbr}", "crowd": team(r.side), "votes": votes,
            "total_votes": total, "method": "follow" if follow else "fade", "bet_side": bet,
            "pick": team(bet), "line": _bet_line(picks, r.game_id, bet),
            "odds": r.side_odds if follow else r.opp_odds, "stake_u": _stake_u(local, votes, total),
            "status": "graded" if result else "pending", "result": result,
        })
    out = pd.DataFrame(rows, columns=PLAY_COLS)
    return out.sort_values("start_time", ascending=False, kind="stable").reset_index(drop=True).astype(object)


def decision_method_plays(cg: pd.DataFrame, picks: pd.DataFrame) -> pd.DataFrame:
    """Selections shown on the Decision card and in live/Telegram views.

    Monday-Friday follow and Saturday-Sunday fade use separate expert thresholds from 2026-12-26 ET.
    Earlier rows keep the dated thresholds and directions that were active before.
    """
    if cg.empty:
        return pd.DataFrame(columns=DECISION_PLAY_COLS)
    rows = []
    for r in cg.itertuples():
        local = pd.Timestamp(r.start_time).tz_convert(TZ)
        weekday = local.day_of_week <= 4
        et_date = local.strftime("%Y-%m-%d")
        votes, total = int(r.votes), int(r.total_votes)
        if et_date >= CURRENT_METHOD_FROM:
            if (r.league not in WEEKDAY_DECISION_LEAGUES or r.market not in WEEKDAY_DECISION_MARKETS
                    or votes < current_min_votes(et_date)):
                continue
            method, bet = ("follow", r.side) if weekday else ("fade", _OTHER[r.side])
        elif weekday:
            if (r.league not in WEEKDAY_DECISION_LEAGUES or r.market not in WEEKDAY_DECISION_MARKETS
                    or votes < WEEKDAY_DECISION_VOTES):
                continue
            method, bet = "follow", r.side
        else:
            modern_weekend = et_date >= WEEKEND_FOLLOW_FROM
            if r.league not in LEAGUES or r.market != "spread":
                continue
            if modern_weekend:
                if not _new_weekend_rule(local, votes, total):
                    continue
                method, bet = "follow", r.side
            else:
                if total < MIN_PICKS:
                    continue
                method, bet = "fade", _OTHER[r.side]
        result = r.side_result if isinstance(r.side_result, str) else None
        if method == "fade" and result is not None:
            result = _FLIP.get(result, result)
        rows.append({
            "game_id": int(r.game_id), "league": r.league, "market": r.market, "start_time": r.start_time,
            "et_date": et_date, "day_group": "T2-6" if weekday else "T7-CN",
            "match": f"{r.away_abbr}@{r.home_abbr}", "crowd": _pick_label(r, r.side),
            "votes": int(r.votes), "total_votes": int(r.total_votes), "method": method,
            "bet_side": bet, "pick": _pick_label(r, bet),
            "line": _bet_line(picks, r.game_id, bet, r.market),
            "odds": r.side_odds if method == "follow" else r.opp_odds,
            "stake_u": _stake_u(local, int(r.votes), int(r.total_votes)),
            "status": "graded" if result else "pending", "result": result,
        })
    out = pd.DataFrame(rows, columns=DECISION_PLAY_COLS)
    return out.sort_values(["start_time", "market"], ascending=[False, True], kind="stable") \
        .reset_index(drop=True).astype(object)


def lock_decision_method_plays(conn: sqlite3.Connection, current: pd.DataFrame, picks: pd.DataFrame,
                               now: str) -> pd.DataFrame:
    """Freeze a recommendation in the last LOCK_LEAD_MIN minutes before kickoff, until it is graded at that line.

    Before the window the recommendation follows the latest expert picks (it can change side or disappear);
    inside it the first qualifying row is frozen with a fresh book quote, so a pick that experts send at the
    last minute cannot move it after the pregame Telegram. ``INSERT OR IGNORE`` keeps later refreshes idempotent.
    """
    now_dt = pd.to_datetime(now, utc=True, errors="coerce")
    if pd.isna(now_dt):
        raise ValueError(f"invalid current time: {now}")

    # Old DBs may predate source tracking. A missing source remains unknown, never guessed.
    if "line_source" not in {r[1] for r in conn.execute("PRAGMA table_info(decision_method_locks)")}:
        conn.execute("ALTER TABLE decision_method_locks ADD COLUMN line_source TEXT")
    if "line_captured_at" not in {r[1] for r in conn.execute("PRAGMA table_info(decision_method_locks)")}:
        conn.execute("ALTER TABLE decision_method_locks ADD COLUMN line_captured_at TEXT")

    snapshot_cols = {r[1] for r in conn.execute("PRAGMA table_info(line_snapshots)")}

    def latest_quote(row):
        """Newest pregame book line for a pick not locked yet (shown, never graded from it)."""
        if "source" not in snapshot_cols:
            return None
        start = pd.to_datetime(row.start_time, utc=True, errors="coerce")
        for line, odds, source, captured in conn.execute(
                "SELECT line, odds, source, captured_at FROM line_snapshots WHERE game_id=? AND market=? AND side=? "
                "AND source IN ('WagerHub','ESPN') AND line IS NOT NULL ORDER BY captured_at DESC",
                (int(row.game_id), row.market, row.bet_side)).fetchall():
            when = pd.to_datetime(captured, utc=True, errors="coerce")
            if (abs(float(line) * 2 - round(float(line) * 2)) < 1e-8 and pd.notna(when) and pd.notna(start)
                    and when < start and when <= now_dt):
                return float(line), odds, source, captured
        return None

    def real_quote(row):
        if "source" not in snapshot_cols:
            return None
        # Quotes must be pregame, observable by now, and recent; don't reconstruct a book price from picks.
        quotes = conn.execute(
            "SELECT line, odds, source, captured_at FROM line_snapshots "
            "WHERE game_id=? AND market=? AND side=? AND source IN ('WagerHub','ESPN') "
            "AND line IS NOT NULL ORDER BY CASE source WHEN 'WagerHub' THEN 0 ELSE 1 END, captured_at DESC",
            (int(row.game_id), row.market, row.bet_side)).fetchall()
        start = pd.to_datetime(row.start_time, utc=True, errors="coerce")
        for line, odds, source, captured in quotes:
            when = pd.to_datetime(captured, utc=True, errors="coerce")
            # The record supports win/loss/push only, not split-settlement Asian quarter lines.
            if (abs(float(line) * 2 - round(float(line) * 2)) < 1e-8 and pd.notna(when)
                    and pd.notna(start) and when < start
                    and pd.Timedelta(0) <= now_dt - when <= pd.Timedelta(minutes=15)):
                return float(line), odds, source, captured
        return None

    # A dated method change may invalidate recommendations for games that have not started yet. Retire only
    # those future locks; anything already started remains immutable historical evidence. Without this small
    # migration, a 2-expert row frozen under the former weekday rule would remain visible after the owner
    # explicitly raised today's floor to five experts.
    stamp = lambda ts: ts.strftime("%Y-%m-%dT%H:%M:%S.%f")[:23] + "Z"  # noqa: E731
    # Locks made earlier than the window (the former "first time it qualifies" rule) are released so the game is
    # decided again on the expert count just before kickoff.
    released = conn.execute("DELETE FROM decision_method_locks WHERE start_time > ?",
                           (stamp(now_dt + pd.Timedelta(minutes=LOCK_LEAD_MIN)),)).rowcount > 0
    retired = False
    today_et = now_dt.tz_convert(TZ).strftime("%Y-%m-%d")
    if today_et >= WEEKDAY_CHANGE_FROM:
        # The lower weekday threshold invalidates no previously issued weekend picks. Keep their frozen
        # options and prices even when the current consensus changes.
        retired = conn.execute(
            "DELETE FROM decision_method_locks WHERE et_date >= ? AND start_time > ? AND "
            "(votes < ? OR league NOT IN ('nfl','ncaaf','nba') OR market NOT IN ('spread','total','ml'))",
            (WEEKDAY_CHANGE_FROM, now_dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:23] + "Z", WEEKDAY_MIN_VOTES),
        ).rowcount > 0
    elif today_et >= CURRENT_METHOD_FROM:
        retired = conn.execute(
            "DELETE FROM decision_method_locks WHERE et_date >= ? AND start_time > ? AND "
            "(votes < ? OR league NOT IN ('nfl','ncaaf','nba') OR market NOT IN ('spread','total','ml') OR "
            "(day_group = 'T2-6' AND method != 'follow') OR (day_group = 'T7-CN' AND method != 'fade'))",
            (CURRENT_METHOD_FROM, now_dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:23] + "Z", CURRENT_MIN_VOTES),
        ).rowcount > 0
    inserted = False
    if current is not None and not current.empty:
        for row in current.itertuples(index=False):
            start = pd.to_datetime(row.start_time, utc=True, errors="coerce")
            if (row.status == "graded" or pd.isna(start) or start <= now_dt
                    or start - now_dt > pd.Timedelta(minutes=LOCK_LEAD_MIN)):
                continue
            quote = real_quote(row) if row.market != "ml" else None
            if row.market != "ml" and quote is None:
                continue
            values = []
            for col in _DECISION_LOCK_COLS:
                if col == "line_source":
                    value = quote[2] if quote else None
                elif col == "line_captured_at":
                    value = quote[3] if quote else None
                elif col == "line" and quote:
                    value = quote[0]
                elif col == "odds" and quote:
                    value = quote[1]
                else:
                    value = getattr(row, col)
                if value is None or (not isinstance(value, str) and pd.isna(value)):
                    value = None
                elif col in {"game_id", "votes", "total_votes", "odds"}:
                    value = int(value)
                elif col in {"line", "stake_u"}:
                    value = float(value)
                else:
                    value = str(value)
                values.append(value)
            conn.execute(
                f"INSERT OR IGNORE INTO decision_method_locks ({', '.join(_DECISION_LOCK_COLS)}, locked_at) "
                f"VALUES ({', '.join('?' for _ in range(len(_DECISION_LOCK_COLS) + 1))})",
                (*values, now),
            )
            inserted = True
    if inserted or retired or released:
        conn.commit()

    locked = pd.read_sql_query(
        f"SELECT {', '.join(_DECISION_LOCK_COLS)} FROM decision_method_locks",
        conn,
    )

    corrected = pd.Series(False, index=locked.index)
    if now_dt >= _MIAMI_CORRECTION_EFFECTIVE:
        corrected = ((locked["game_id"] == 309833) & (locked["market"] == "spread")
                     & (locked["pick"] == "MIA") & (locked["bet_side"] == "home")
                     & (pd.to_numeric(locked["line"], errors="coerce") == -2.75))
        locked.loc[corrected, "line"] = -3.0
        # The owner supplied the correction but did not provide a ticket price.
        locked.loc[corrected, "odds"] = None
        locked.loc[corrected, "line_source"] = "owner_correction"
        locked.loc[corrected, "line_captured_at"] = None

    results = []
    for idx, row in enumerate(locked.itertuples(index=False)):
        game = picks[pd.to_numeric(picks["game_id"], errors="coerce") == int(row.game_id)] \
            if picks is not None and not picks.empty else pd.DataFrame()
        result = None
        if not game.empty and (corrected.iloc[idx] or (int(row.game_id), row.market) not in _KNOWN_DERIVED_LOCKS):
            rep = game.iloc[-1]
            if (rep.get("status") == "complete" and pd.notna(rep.get("home_score"))
                    and pd.notna(rep.get("away_score")) and (row.market == "ml" or pd.notna(row.line))):
                result = grade_side(row.market, row.bet_side, None if row.market == "ml" else float(row.line),
                                    int(rep["home_score"]), int(rep["away_score"]))
        results.append(result)
    locked["corrected_result"] = [result if corrected.iloc[idx] else None for idx, result in enumerate(results)]
    locked["status"] = ["corrected" if corrected.iloc[idx] else "unverified" if (int(row.game_id), row.market) in _KNOWN_DERIVED_LOCKS
                        else "graded" if result else "pending"
                        for idx, (row, result) in enumerate(zip(locked.itertuples(index=False), results))]
    # A post-kickoff correction is useful for research, but is not a clean forward result.
    locked["result"] = [None if corrected.iloc[idx] else result for idx, result in enumerate(results)]
    locked["line_source"] = ["derived" if (int(row.game_id), row.market) in _KNOWN_DERIVED_LOCKS and not corrected.iloc[idx]
                             else row.line_source or "unverified" for idx, row in enumerate(locked.itertuples(index=False))]
    locked = locked[DECISION_PLAY_COLS].astype(object)

    keys = set(zip(locked["game_id"].astype(int), locked["market"].astype(str)))
    dynamic = current if current is not None else pd.DataFrame(columns=DECISION_PLAY_COLS)
    if not dynamic.empty:
        dynamic = dynamic[[
            (int(row.game_id), str(row.market)) not in keys for row in dynamic.itertuples(index=False)
        ]]
        # An unpriced spread/total is not an actionable issued play. Keep old graded rows for legacy stats,
        # but do not let a current recommendation appear until it can be frozen at a real line.
        starts = pd.to_datetime(dynamic["start_time"], utc=True, errors="coerce")
        # A modern unissued play must not reappear after kickoff using a synthetic expert median.
        cutoff = pd.Timestamp("2026-12-05T00:00:00Z")
        unpriced_upcoming = ((starts > now_dt) | (starts >= cutoff)) & (dynamic["market"] != "ml")
        # Weekend issuance was briefly paused on Dec 26. Even moneylines must have a pregame lock
        # to appear on the restored weekend ledger. Never reconstruct a play after kickoff.
        # Until it locks, an upcoming spread/total is shown at the newest real book line (never an expert median).
        upcoming = (starts > now_dt) & (dynamic["market"] != "ml")
        dynamic = dynamic.astype(object).copy()
        for idx in dynamic.index[upcoming]:
            quote = latest_quote(dynamic.loc[idx])
            if quote is None:
                continue
            dynamic.loc[idx, ["line", "odds", "line_source", "line_captured_at"]] = list(quote)
            unpriced_upcoming.loc[idx] = False
        # A weekend play never appears after kickoff without a lock; before kickoff it shows like any other.
        dynamic = dynamic[~unpriced_upcoming & ~(_restored_weekend(dynamic) & ~(starts > now_dt))]
    out = pd.concat([dynamic, locked], ignore_index=True)[DECISION_PLAY_COLS]
    return out.sort_values(["start_time", "market"], ascending=[False, True], kind="stable") \
        .reset_index(drop=True).astype(object)


def _restored_weekend(rows: pd.DataFrame) -> pd.Series:
    return (rows["day_group"] == "T7-CN") & (rows["et_date"].astype(str) >= WEEKDAY_CHANGE_FROM)


def merge_locked_weekend_method(plays: pd.DataFrame, decisions: pd.DataFrame) -> pd.DataFrame:
    """Keep the weekend spread ledger aligned with the frozen rows used by Decisions/live/alerts.

    Weekday ``Decision_Method`` has a deliberately broader threshold than ``My_Method`` and must not leak
    into that record. The modern weekend criteria are identical, so those frozen rows are the authoritative
    version of the play for both views.
    """
    # An unissued weekend spread must not leak back through My_Method / Season when no lock exists.
    if plays is not None and not plays.empty:
        plays = plays[~_restored_weekend(plays)]
    if decisions is None or decisions.empty:
        return plays
    weekend = decisions[(decisions["market"] == "spread") & decisions["league"].isin(LEAGUES)
                        & (decisions["day_group"] == "T7-CN")
                        & (decisions["et_date"].astype(str) >= WEEKEND_FOLLOW_FROM)]
    if weekend.empty:
        return plays
    frozen = weekend.drop(columns=["market"])[PLAY_COLS].copy()
    dynamic = plays if plays is not None else pd.DataFrame(columns=PLAY_COLS)
    if not dynamic.empty:
        ids = set(pd.to_numeric(frozen["game_id"], errors="coerce").dropna().astype(int))
        dynamic = dynamic[~pd.to_numeric(dynamic["game_id"], errors="coerce").isin(ids)]
    out = frozen.copy() if dynamic.empty else pd.concat([dynamic, frozen], ignore_index=True)[PLAY_COLS]
    return out.sort_values("start_time", ascending=False, kind="stable").reset_index(drop=True).astype(object)


def _hist(sides: pd.DataFrame, league: str, day_group: str) -> tuple[int, int, int]:
    if sides.empty:
        return 0, 0, 0
    s = sides[(sides["market"] == "spread") & (sides["picks"] > sides["opp_picks"])
              & (sides["picks"] + sides["opp_picks"] >= MIN_PICKS) & sides["result"].notna()]
    if league != "ALL":
        s = s[s["league"] == league]
    else:
        s = s[s["league"].isin(LEAGUES)]
    w = l = p = 0
    for dg, res in zip(s["day_group"], s["result"]):
        if day_group != "ALL" and dg != day_group:
            continue
        res = res if dg == "T2-6" else _FLIP.get(res, res)
        w, l, p = w + (res == "win"), l + (res == "loss"), p + (res == "push")
    return w, l, p


def my_method_summary(plays: pd.DataFrame, sides: pd.DataFrame) -> pd.DataFrame:
    """League x day group (each with an ALL row): season look-back and the live record."""
    rows = []
    for league in (*LEAGUES, "ALL"):
        for dg in ("T2-6", "T7-CN", "ALL"):
            mine = plays if plays.empty else plays[((plays["league"] == league) | (league == "ALL"))
                                                   & ((plays["day_group"] == dg) | (dg == "ALL"))]
            graded = mine[mine["status"] == "graded"] if len(mine) else mine
            s = summarize(list(graded["result"]) if len(graded) else [], list(graded["odds"]) if len(graded) else [],
                          list(graded["stake_u"]) if len(graded) and "stake_u" in graded else None)
            hw, hl, hp = _hist(sides, league, dg)
            rows.append({"league": league, "day_group": dg,
                         "method": {"T2-6": "follow", "T7-CN": "fade"}.get(dg, "both"),
                         "hist_wins": hw, "hist_losses": hl, "hist_pushes": hp,
                         "hist_win_pct": hw / (hw + hl) if hw + hl else None, "hist_n": hw + hl, **s,
                         "pending": int((mine["status"] == "pending").sum()) if len(mine) else 0})
    return pd.DataFrame(rows, columns=SUMMARY_COLS)


# --- the whole season: history (By-Game cards, weeks 1..) + live games not in the history files -------------
SEASON_COLS = ["league", "week", "game_id", "start_time", "et_date", "day_group", "match", "score", "crowd", "votes",
               "total_votes", "method", "pick", "line", "odds", "stake_u", "result", "source"]
SEASON_SUMMARY_COLS = ["league", "week", "day_group"] + SUMMARY_KEYS


def season_plays(sides: pd.DataFrame, live: pd.DataFrame, games: dict) -> pd.DataFrame:
    """games: {game_id: {"week": .., "away_score": .., "home_score": ..}} from the database, for live rows."""
    rows = []
    seen = set()
    if not sides.empty:
        s = sides[(sides["market"] == "spread") & sides["league"].isin(LEAGUES) & (sides["picks"] > sides["opp_picks"])
                  & (sides["picks"] + sides["opp_picks"] >= MIN_PICKS)]
        for r in s.itertuples():
            weekday = r.day_group == "T2-6"
            crowd = r.home if r.side == "home" else r.away
            pick = crowd if weekday else (r.away if r.side == "home" else r.home)
            line = _num(r.line)
            res = r.result if isinstance(r.result, str) else None
            seen.add(int(r.game_id))
            rows.append({
                "league": r.league, "week": int(r.week), "game_id": int(r.game_id), "start_time": None,
                "et_date": r.et_date, "day_group": r.day_group, "match": f"{r.away}@{r.home}",
                "score": f"{int(r.away_score)}-{int(r.home_score)}" if pd.notna(r.away_score) else None,
                "crowd": crowd, "votes": int(r.picks), "total_votes": int(r.picks + r.opp_picks),
                "method": "follow" if weekday else "fade", "pick": pick,
                "line": line if weekday or line is None else -line,
                "odds": r.odds if weekday else r.opp_odds, "stake_u": 1.0,
                "result": res if weekday or res is None else _FLIP.get(res, res), "source": "history"})
    if not live.empty:
        for r in live.itertuples():
            if int(r.game_id) in seen:
                continue
            g = games.get(int(r.game_id), {})
            score = f"{int(g['away_score'])}-{int(g['home_score'])}"                 if g.get("away_score") is not None and g.get("home_score") is not None else None
            rows.append({
                "league": r.league, "week": g.get("week"), "game_id": int(r.game_id),
                "start_time": r.start_time, "et_date": r.et_date, "day_group": r.day_group, "match": r.match,
                "score": score, "crowd": r.crowd, "votes": int(r.votes), "total_votes": int(r.total_votes),
                "method": r.method, "pick": r.pick, "line": r.line, "odds": r.odds,
                "stake_u": float(getattr(r, "stake_u", 1.0) or 1.0),
                "result": r.result if isinstance(r.result, str) else None, "source": "live"})
    out = pd.DataFrame(rows, columns=SEASON_COLS)
    return out.sort_values(["league", "et_date", "game_id"], ascending=[True, False, True], kind="stable") \
        .reset_index(drop=True).astype(object)


def season_summary(plays: pd.DataFrame) -> pd.DataFrame:
    """Per league: ALL weeks and every week, each split T2-6 / T7-CN / ALL."""
    rows = []
    for league in LEAGUES:
        mine = plays[plays["league"] == league] if len(plays) else plays
        weeks = sorted({int(w) for w in mine["week"] if w is not None and not pd.isna(w)}) if len(mine) else []
        for week in ["ALL", *weeks]:
            wk = mine if week == "ALL" else mine[mine["week"] == week]
            for dg in ("T2-6", "T7-CN", "ALL"):
                g = wk if dg == "ALL" else wk[wk["day_group"] == dg]
                g = g[g["result"].notna()] if len(g) else g
                rows.append({"league": league, "week": week, "day_group": dg,
                             **summarize(list(g["result"]) if len(g) else [], list(g["odds"]) if len(g) else [],
                                         list(g["stake_u"]) if len(g) and "stake_u" in g else None)})
    return pd.DataFrame(rows, columns=SEASON_SUMMARY_COLS)


SENSITIVITY_THRESHOLDS = (5, 8, 9, 10)
SENSITIVITY_COLS = ["league", "min_picks", "crowd_type", "day_group"] + SUMMARY_KEYS


def season_sensitivity(plays: pd.DataFrame) -> pd.DataFrame:
    """The same method with a higher pick threshold (>= 5 / 8 / 9 / 10 picks on the market), also split by
    crowd type: unanimous (every pick on one side, 5/5) vs mixed (someone took the other side, 8/9)."""
    rows = []
    for league in LEAGUES:
        mine = plays[(plays["league"] == league) & plays["result"].notna()] if len(plays) else plays
        for k in SENSITIVITY_THRESHOLDS:
            sel = mine[pd.to_numeric(mine["total_votes"]) >= k] if len(mine) else mine
            unan = (pd.to_numeric(sel["votes"]) == pd.to_numeric(sel["total_votes"])) if len(sel) else None
            for crowd in ("ALL", "unanimous", "mixed"):
                c = sel if crowd == "ALL" or not len(sel) else (sel[unan] if crowd == "unanimous" else sel[~unan])
                for dg in ("T2-6", "T7-CN", "ALL"):
                    g = c if dg == "ALL" else (c[c["day_group"] == dg] if len(c) else c)
                    rows.append({"league": league, "min_picks": k, "crowd_type": crowd, "day_group": dg,
                                 **summarize(list(g["result"]) if len(g) else [], list(g["odds"]) if len(g) else [],
                                             list(g["stake_u"]) if len(g) and "stake_u" in g else None)})
    return pd.DataFrame(rows, columns=SENSITIVITY_COLS)
