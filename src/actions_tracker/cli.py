"""`python -m actions_tracker run` — picks from Action Network, scores and lines from The Odds API (spec §12)."""

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from time import monotonic

import pandas as pd

import requests

from actions_tracker import db
from actions_tracker.analysis import build_tables
from actions_tracker.build_site import build_site
from actions_tracker.config import LEAGUES
from actions_tracker.daily_schedule import collect_daily_schedule, today_games
from actions_tracker.draftkings import fetch_draftkings_splits
from actions_tracker.draftkings_store import store_draftkings_splits
from actions_tracker.yahoo_web import collect_yahoo_splits
from actions_tracker.public_boards import collect_public_boards
from actions_tracker.prediction_markets import collect_prediction_markets
from actions_tracker.export_excel import write_report
from actions_tracker.fetch import FetchError, Fetcher, fetch_bygame, fetch_picks, fetch_public
from actions_tracker.matching import match_events
from actions_tracker.odds_api import OddsApi, OddsApiError, load_key, parse_lines, parse_scores
from actions_tracker.parse import ParseError, parse_bygame_page, parse_picks_page, parse_public_page
from actions_tracker.rules import PUBLIC_LEAGUES, RULE_LEAGUES, sync_rule_plays

MIN_CREDITS_FOR_ODDS = 30
SCORE_DELAY_H = 3     # a game is worth asking a score for 3h after kickoff
SCORE_WINDOW_D = 3    # The Odds API scores go back at most 3 days
# --budget (hourly schedule): The Odds API free plan is 500 credits/month, so lines are fetched only on the
# last run before a kickoff and scores are spaced out. NBA gets one odds/scores call per 12h.
BUDGET_ODDS_LEAD_MIN = 70
BUDGET_ODDS_EVERY_H = {"nba": 12.0}
BUDGET_SCORES_EVERY_H = {"nba": 12.0}
BUDGET_DEFAULT_ODDS_H = 0.75
BUDGET_DEFAULT_SCORES_H = 6.0
# games worth a score/line: any game with an expert pick or a logged rule play
_PICKED = ("(EXISTS (SELECT 1 FROM picks p WHERE p.game_id = games.id)"
           " OR EXISTS (SELECT 1 FROM rule_plays rp WHERE rp.game_id = games.id))")


class OfflineFetcher:
    """Serves `{league}_picks.html` from a folder instead of the network."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def get_text(self, url: str) -> str:
        m = re.search(r"\.com/([a-z]+)/(?:picks|public-betting)", url)
        kind = "public" if "/public-betting" in url else "bygame" if "/picks/game" in url else "picks"
        path = self.folder / f"{m.group(1)}_{kind}.html" if m else None
        if path is None or not path.exists():
            raise FetchError(f"offline fixture missing for {url}")
        return path.read_text("utf-8")


class OfflineOddsApi:
    """Serves `odds_{league}_{scores|odds}.json` from a folder."""

    remaining = None

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def _load(self, league: str, kind: str) -> list[dict]:
        path = self.folder / f"odds_{league}_{kind}.json"
        if not path.exists():
            raise OddsApiError(f"offline fixture missing: {path.name}")
        return json.loads(path.read_text("utf-8"))

    def scores(self, league: str) -> list[dict]:
        return self._load(league, "scores")

    def odds(self, league: str) -> list[dict]:
        return self._load(league, "odds")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _shift(now: str, **delta) -> str:
    return (pd.Timestamp(now) + pd.Timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _store(conn, page, now: str) -> None:
    db.upsert_experts(conn, page.experts, now)
    db.upsert_games(conn, page.games, now)
    db.upsert_picks(conn, page.picks, now)
    db.insert_pick_forms(conn, page.forms, now)


def _board_game_id(conn, page, league: str, now: str) -> int | None:
    """Any game on the league's current board, to open its "By Game" page."""
    for row in (page.picks if page else []):
        return row["game_id"]
    for row in (page.games if page else []):
        return row["id"]
    r = conn.execute("SELECT id FROM games WHERE league = ? AND start_time > ? ORDER BY start_time LIMIT 1",
                     (league, now)).fetchone()
    return r[0] if r else None


def _collect_picks(conn, fetcher, league: str, now: str) -> list[Exception]:
    """Picks page first, then the By-Game page (every expert's picks for every game on the board)."""
    errors: list[Exception] = []
    page = None
    try:
        page = parse_picks_page(fetch_picks(fetcher, league), league)
        _store(conn, page, now)
        print(f"[{league}] picks page: experts={len(page.experts)} picks={len(page.picks)}")
    except Exception as e:  # noqa: BLE001 - one league must never stop the others
        errors.append(e)
    game_id = _board_game_id(conn, page, league, now)
    if game_id is not None:
        try:
            board = parse_bygame_page(fetch_bygame(fetcher, league, game_id), league)
            _store(conn, board, now)
            print(f"[{league}] by game: tran={len(board.games)} experts={len(board.experts)} picks={len(board.picks)}")
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    return errors


class _NoPublic(Exception):
    """This league's rules need no public-betting splits."""


# Owner, 2026-12-31: read these leagues' public page for Action Network's bet count only (how many bets its
# shares are counted from). Their games, splits and rules keep the inputs they had (rules.PUBLIC_LEAGUES).
BET_COUNT_LEAGUES = {"nfl", "nba"}


def _collect_bet_counts(conn, fetcher, league: str, now: str) -> None:
    try:
        games, splits = parse_public_page(fetch_public(fetcher, league), league)
        kickoffs = {g["id"]: g["start_time"] for g in games}   # the page's own; the games table is not touched
        print(f"[{league}] public: so_ve_moi={db.record_bet_counts(conn, splits, now, kickoffs)}")
    except Exception as e:  # noqa: BLE001 - an extra reading; picks and rules do not depend on it
        print(f"[{league}] public: chua doc duoc so ve ({type(e).__name__})")


TOTAL_ALERT_EXPERTS = 5  # the user wants to hear about every upcoming total with at least this many experts


def _alert_big_totals(board) -> list[str]:
    """Print one line per upcoming total that at least TOTAL_ALERT_EXPERTS experts picked."""
    if board is None or board.empty:
        return []
    big = board[(board["market"] == "total") & (board["total_votes"] >= TOTAL_ALERT_EXPERTS)]
    lines = []
    for r in big.sort_values("start_time").itertuples():
        sides = f"{r.a_side} {r.a_votes} / {r.b_side} {r.b_votes}"
        lines.append(f"[{r.league}] TOTAL >= {TOTAL_ALERT_EXPERTS} expert: {r.away_abbr}@{r.home_abbr} ({sides}) - {r.start_time}")
    for line in lines:
        print(line)
    return lines


def _collect_rules(conn, fetcher, league: str, now: str) -> list[Exception]:
    """Public splits for the leagues that have rules, then log the plays the rules select before kickoff."""
    errors: list[Exception] = []
    try:
        if league not in PUBLIC_LEAGUES:
            if league in BET_COUNT_LEAGUES:
                _collect_bet_counts(conn, fetcher, league, now)
            raise _NoPublic
        games, splits = parse_public_page(fetch_public(fetcher, league), league)
        db.upsert_games(conn, games, now)
        db.upsert_public(conn, splits, now)
        counted = db.record_bet_counts(conn, splits, now)
        print(f"[{league}] public: tran={len(games)} dong={len(splits)} so_ve_moi={counted}")
    except _NoPublic:
        pass
    except Exception as e:  # noqa: BLE001 - rules still run on the last stored splits
        errors.append(e)
    try:
        print(f"[{league}] quy tac: {sync_rule_plays(conn, now)} keo sap da khop")
    except Exception as e:  # noqa: BLE001
        errors.append(e)
    return errors


def _games(conn, sql: str, params: tuple) -> list[dict]:
    return [dict(r) for r in conn.execute(
        f"SELECT id, start_time, home_name, away_name, odds_event_id FROM games WHERE {sql} AND {_PICKED}", params)]


def _match(games: list[dict], events: list[dict]) -> dict[int, dict]:
    by_id = {e["event_id"]: e for e in events}
    out = {g["id"]: by_id[g["odds_event_id"]] for g in games if g.get("odds_event_id") in by_id}
    rest = [g for g in games if g["id"] not in out]
    taken = {e["event_id"] for e in out.values()}
    out.update(match_events(rest, [e for e in events if e["event_id"] not in taken]))
    return out


SHARP_LEAD_MIN = 75      # read Pinnacle when a game kicks off within this many minutes
SHARP_FRESH_MIN = 90     # ... and it has no Pinnacle read from this close to its kickoff yet
SHARP_MIN_CREDITS = 20


def _collect_sharp(conn, api, league: str, now: str) -> None:
    """Pinnacle spread/total for every upcoming game of the league, read once per game about an hour before
    kickoff (one 2-credit call covers the whole slate). A failure here never fails the league's run."""
    games = [dict(r) for r in conn.execute(
        "SELECT id, start_time, home_name, away_name, odds_event_id FROM games WHERE league = ? AND start_time > ?",
        (league, now))]
    soon = _shift(now, minutes=SHARP_LEAD_MIN)
    due = [g for g in games if g["start_time"] <= soon and not conn.execute(
        "SELECT 1 FROM sharp_lines WHERE game_id = ? AND julianday(captured_at) >= julianday(?) - ? / 1440.0",
        (g["id"], g["start_time"], SHARP_FRESH_MIN)).fetchone()]
    if not due:
        return
    if api.remaining is not None and api.remaining < SHARP_MIN_CREDITS:
        print(f"[{league}] Pinnacle: chi con {api.remaining} credit, bo qua")
        return
    try:
        lines = parse_lines(api.sharp(league))
    except Exception as e:  # noqa: BLE001
        print(f"[{league}] Pinnacle: chua lay duoc ({e})")
        return
    events = list({l["event_id"]: l for l in lines}.values())
    matched = _match(games, events)
    by_event: dict[str, list[dict]] = {}
    for l in lines:
        by_event.setdefault(l["event_id"], []).append(l)
    conn.executemany(
        "INSERT OR REPLACE INTO sharp_lines(game_id, book, market, side, line, odds, captured_at) VALUES (?,?,?,?,?,?,?)",
        [(gid, "pinnacle", l["market"], l["side"], l["line"], l["odds"], now)
         for gid, e in matched.items() for l in by_event[e["event_id"]]])
    conn.commit()
    print(f"[{league}] Pinnacle: {len(matched)}/{len(games)} tran sap da")


def _recent(conn, key: str, now: str, hours: float) -> bool:
    """True when `key` (a meta timestamp) was set less than `hours` before `now`."""
    last = db.get_meta(conn, key)
    return last is not None and pd.Timestamp(last) > pd.Timestamp(now) - pd.Timedelta(hours=hours)


def _collect_odds(conn, api, league: str, now: str, budget: bool = False) -> list[Exception]:
    errors: list[Exception] = []
    upcoming = _games(conn, "league = ? AND start_time > ?", (league, now))
    past = _games(conn, "league = ? AND start_time <= ? AND start_time >= ? "
                        "AND (status IS NULL OR status != 'complete')",
                  (league, _shift(now, hours=-SCORE_DELAY_H), _shift(now, days=-SCORE_WINDOW_D)))
    if budget and upcoming:
        soon = _shift(now, minutes=BUDGET_ODDS_LEAD_MIN)
        if not any(g["start_time"] <= soon for g in upcoming):
            upcoming = []  # no picked game kicks off before the next hourly run
        elif _recent(conn, f"odds_at_{league}", now, BUDGET_ODDS_EVERY_H.get(league, BUDGET_DEFAULT_ODDS_H)):
            print(f"[{league}] odds: vua lay gan day, bo qua")
            upcoming = []
    if budget and past and _recent(conn, f"scores_at_{league}", now,
                                   BUDGET_SCORES_EVERY_H.get(league, BUDGET_DEFAULT_SCORES_H)):
        print(f"[{league}] ti so: vua hoi gan day, bo qua")
        past = []
    if upcoming:
        if api.remaining is not None and api.remaining < MIN_CREDITS_FOR_ODDS:
            print(f"[{league}] bo qua odds: chi con {api.remaining} credit")
        else:
            try:
                lines = parse_lines(api.odds(league))
                events = list({l["event_id"]: l for l in lines}.values())
                matched = _match(upcoming, events)
                by_event: dict[str, list[dict]] = {}
                for l in lines:
                    by_event.setdefault(l["event_id"], []).append(l)
                db.upsert_games(conn, [{"id": gid, "odds_event_id": e["event_id"]} for gid, e in matched.items()], now)
                db.upsert_lines(conn, [{**l, "game_id": gid} for gid, e in matched.items()
                                       for l in by_event[e["event_id"]]], now, source="Odds API")
                db.set_meta(conn, f"odds_at_{league}", now)
                print(f"[{league}] odds: {len(matched)}/{len(upcoming)} tran sap da co line")
            except Exception as e:  # noqa: BLE001
                errors.append(e)
    if past:
        try:
            scores = parse_scores(api.scores(league))
            matched = _match(past, scores)
            db.upsert_games(conn, [{
                "id": gid, "odds_event_id": e["event_id"],
                "status": "complete" if e["completed"] else None,
                "home_score": e["home_score"], "away_score": e["away_score"],
            } for gid, e in matched.items()], now)
            db.set_meta(conn, f"scores_at_{league}", now)
            done = sum(1 for e in matched.values() if e["completed"])
            print(f"[{league}] ti so: {done}/{len(past)} tran da qua co ket qua")
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    return errors


def _ungraded_past_games(conn, league: str, now: str) -> int:
    """Played games still waiting for a score that a later run can fetch. Games older than The Odds API's
    score window can never be graded, so they are not counted (they would keep the chip red forever); nor are
    games ESPN still shows in play (a long NCAAF game runs past SCORE_DELAY_H: it is late, not missing)."""
    live = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='live_scores'").fetchone()
    playing = (" AND NOT EXISTS (SELECT 1 FROM live_scores ls WHERE ls.game_id = games.id AND ls.state = 'in')"
               if live else "")
    return conn.execute(
        f"SELECT count(*) FROM games WHERE league = ? AND start_time <= ? AND start_time >= ? "
        f"AND (status IS NULL OR status != 'complete') AND {_PICKED}{playing}",
        (league, _shift(now, hours=-SCORE_DELAY_H), _shift(now, days=-SCORE_WINDOW_D))).fetchone()[0]


def _prepare_second_half_decisions(conn, db_path: Path, now: str) -> int:
    """Apply the private exact 2H board first, then freeze any newly eligible decisions."""
    changed = 0
    root = Path(db_path).parent.parent
    try:
        from actions_tracker.wagerhub_feed import apply_period_lines
        result = apply_period_lines(conn, root, now)
        if result["available"]:
            print(f"[WagerHub] 2H: match {result['matched']}/{result['available']}, luu {result['updated']} game")
        changed += result["updated"]
    except Exception as e:  # noqa: BLE001 - private source must never stop ESPN/BetMGM fallback
        print(f"[WagerHub] 2H: loi {type(e).__name__}; giu line fallback.")
    try:
        from actions_tracker.analysis.second_half import sync_second_half_decisions
        frozen = sync_second_half_decisions(
            conn, now, prefer_wagerhub=(root / ".wagerhub_credentials.json").is_file())
        if frozen:
            print(f"[2H] khoa {frozen} decision.")
        changed += frozen
    except Exception as e:  # noqa: BLE001 - keep scores/site available if one decision is malformed
        print(f"[2H] loi khoa decision: {type(e).__name__}.")
    return changed


def _refresh_game_news(conn, now, fetcher, force=False):
    from actions_tracker.analysis.consensus import upcoming_board
    from actions_tracker.grading import load_graded_picks
    from actions_tracker.match_news import refresh_news
    from actions_tracker.media_ats import refresh_ats
    from actions_tracker.media_picks import refresh_picks
    from actions_tracker.sports_news import refresh_sports_news

    board = upcoming_board(load_graded_picks(conn), now)
    fixtures = today_games(conn, now)
    try:
        refresh_sports_news(conn, now)
    except Exception as exc:
        print(f"Sports news chưa cập nhật được ({type(exc).__name__}).")
    started = monotonic()
    for label, refresh in (("Tin đội", refresh_news), ("Expert winner", refresh_picks), ("Expert spread", refresh_ats)):
        try:
            count = refresh(conn, board, now, fetcher=fetcher, force=force, fixtures=fixtures)
            print(f"[{label}] {count} cập nhật.")
        except Exception as exc:
            print(f"[{label}] Chưa cập nhật được ({type(exc).__name__}).")
    # ATS sources record the time their responses arrive. Include observations from this run.
    return _shift(now, seconds=int(monotonic() - started) + 1)


def run(db_path: Path, report_path: Path, site_dir: Path, leagues: list[str], fetcher, now: str,
        odds_api=None, budget: bool = False, telegram: tuple | None = None, news_fetcher=None,
        live_get=None, samples: bool = False, soccer: bool = False, draftkings_fetch=None, yahoo_collect=None,
        boards_collect=None, schedule_collect=None, markets_collect=None, sharp_api=None) -> int:
    """Exit codes: 0 ok, 1 every league failed, 2 page structure changed, 3 unexpected error,
    4 Excel file open, 5 no The Odds API key."""
    conn = db.connect(db_path)
    failed, parse_failed, unexpected = 0, False, False
    for league in leagues:
        errors = _collect_picks(conn, fetcher, league, now)
        if league in RULE_LEAGUES:
            errors += _collect_rules(conn, fetcher, league, now)
        if odds_api is not None:
            errors += _collect_odds(conn, odds_api, league, now, budget)
        if sharp_api is not None:
            _collect_sharp(conn, sharp_api, league, now)
        if live_get is not None:  # ESPN (free): lines before kickoff, live and final scores
            from actions_tracker import live
            try:
                c = live.collect_espn(conn, league, now, get=live_get)
                if c["priced_of"] or c["scored_of"]:
                    print(f"[{league}] ESPN: line {c['lines']}/{c['priced_of']} tran sap da, "
                          f"live {c['live']}, ket qua moi {c['final']}")
            except live.LiveError as e:
                errors.append(FetchError(f"ESPN {e}"))
        if schedule_collect is not None:
            try:
                summary = schedule_collect(conn, league, now, get=live_get)
                print(f"[{league}] Lịch ESPN: {summary['events']} trận, {summary['feeds_failed']} bảng chưa cập nhật.")
            except Exception as exc:
                print(f"[{league}] Chưa cập nhật được lịch ESPN ({type(exc).__name__}); dùng bản đã lưu.")
        if errors:
            failed += 1
            parse_failed |= any(isinstance(e, ParseError) for e in errors)
            unexpected |= any(not isinstance(e, (FetchError, ParseError, OddsApiError)) for e in errors)
            message = " | ".join(f"{type(e).__name__}: {e}" for e in errors)
            db.mark_league(conn, league, False, now, message)
            print(f"[{league}] LOI: {message}")
        else:
            db.mark_league(conn, league, True, now)
    if schedule_collect is not None:   # 🧪 own line: finished games with their closing line, then the games to come
        from actions_tracker import own_line
        try:
            c = own_line.update(conn, now, seed=db_path.parent / own_line.SEED, get=live_get)
            print(f"[line minh] {c['lines']} tran sap da, {c['finals']} tran xong moi"
                  + (f", nap {c['seeded']} tran cua mua" if c["seeded"] else ""))
        except Exception as e:  # noqa: BLE001 - never fails the run
            print(f"[line minh] loi {type(e).__name__}")
    if samples:  # Action Network soccer pages, kept (not parsed yet) so a soccer parser can be built on them
        from actions_tracker import page_samples
        try:
            n = page_samples.capture(conn, fetcher, now)
            if n:
                print(f"[soccer] luu {n} trang mau Action Network")
        except Exception as e:  # noqa: BLE001 - never fails the run
            print(f"[soccer] trang mau: loi {type(e).__name__}")
    if soccer and live_get is not None:  # ESPN soccer: next week's games and every DraftKings line move
        from actions_tracker import soccer as soccer_mod
        try:
            c = soccer_mod.collect(conn, now, get=live_get)
            week = " (ca tuan)" if c["far"] else ""
            errors = f", loi {c['errors']}" if c["errors"] else ""
            archive = f", {c.get('market_results', 0)} record da cham"
            backfill = f" (+{c['backfilled_results']} cu)" if c.get("backfilled_results") else ""
            second = f", luu 2H: {c['second_half']}" if c.get("second_half") else ""
            print(f"[soccer] ESPN: {c['games']} tran{week}{archive}{backfill}{second}{errors}")
        except Exception as e:  # noqa: BLE001 - never fails the run
            print(f"[soccer] ESPN: loi {type(e).__name__}")
    if odds_api is None and live_get is None:
        print("CANH BAO: khong co nguon ti so/line (ESPN tat, chua co ODDS_API_KEY) - chi luu picks.")
    elif odds_api is not None and odds_api.remaining is not None:
        db.set_meta(conn, "odds_api_remaining", str(odds_api.remaining))
    if sharp_api is not None and sharp_api is not odds_api and sharp_api.remaining is not None:
        db.set_meta(conn, "odds_api_remaining", str(sharp_api.remaining))
        print(f"The Odds API con {odds_api.remaining} credit.")

    # ESPN lines are collected after the per-league rule pass. Re-evaluate once so a newly observed
    # open-plus/current-minus spread appears in Decisions and Rule_Plays in this same update.
    try:
        sync_rule_plays(conn, now)
    except Exception as e:  # noqa: BLE001 - keep the rest of the dashboard available
        unexpected = True
        print(f"[rules] LOI sau line ESPN: {type(e).__name__}: {e}")

    if live_get is not None and ({"nfl", "ncaaf", "nba"} & set(leagues)):
        from actions_tracker.playoffs import PlayoffError, refresh_playoff_picture
        try:
            count = refresh_playoff_picture(conn, now, get=live_get)
            if count:
                print(f"ESPN standings/playoff: {count} doi da cap nhat.")
        except (PlayoffError, requests.RequestException, ValueError, KeyError) as e:
            print(f"ESPN standings/playoff chua cap nhat duoc: {e}; dung cache hien co.")

    research_options = {}
    if live_get is requests.get:
        research_options["rankings_as_of"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    tracked_leagues = [league for league in leagues if league in ("nba", "ncaaf", "nfl")]
    if tracked_leagues and draftkings_fetch is not None:
        try:
            splits = draftkings_fetch(utc_now())
            observed = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            added = store_draftkings_splits(conn, Path(db_path).parent, splits, observed)
            research_options["draftkings_as_of"] = observed
            print(f"[DraftKings] Đã lưu {added} thay đổi kèo vào Research.")
        except Exception as exc:  # Optional research source; retain history and publish even during outages.
            print(f"[DraftKings] Chưa cập nhật được tỷ lệ ({type(exc).__name__}).")

    if tracked_leagues and yahoo_collect is not None:
        try:
            added = yahoo_collect(conn, Path(db_path).parent, utc_now())
            research_options["yahoo_as_of"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
            print(f"[Yahoo Sports] Đã lưu {added} thay đổi kèo vào Research.")
        except Exception as exc:
            print(f"[Yahoo Sports] Chưa cập nhật được tỷ lệ ({type(exc).__name__}).")

    if tracked_leagues and boards_collect is not None:
        try:
            added = boards_collect(conn, Path(db_path).parent, utc_now())
            research_options["boards_as_of"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
            print(f"[Public splits] Đã lưu {added} thay đổi từ các bảng tỷ lệ công chúng.")
        except Exception as exc:
            print(f"[Public splits] Chưa cập nhật được các bảng tỷ lệ công chúng ({type(exc).__name__}).")

    if tracked_leagues and markets_collect is not None:
        try:
            added = markets_collect(conn, Path(db_path).parent, utc_now())
            print(f"[Kalshi/Polymarket] Đã lưu {added} thay đổi giá và tiền giao dịch.")
        except Exception as exc:
            print(f"[Kalshi/Polymarket] Chưa cập nhật được ({type(exc).__name__}).")

    _prepare_second_half_decisions(conn, db_path, now)
    if news_fetcher is not None:
        research_options["media_as_of"] = _refresh_game_news(conn, now, news_fetcher)
    tables = build_tables(conn, now, Path(db_path).parent / "history", **research_options)
    from actions_tracker.pregame_archive import refresh_snapshots
    refresh_snapshots(conn, tables, now)
    excel_ok = write_report(tables, report_path)
    if not excel_ok:
        print(f"CANH BAO: {report_path} dang mo trong Excel - dong file roi bam lai de cap nhat Excel.")
    status = [dict(r) | {"ungraded_past_games": _ungraded_past_games(conn, r["league"], now)}
              for r in conn.execute("SELECT * FROM league_status ORDER BY league")]
    remaining = db.get_meta(conn, "odds_api_remaining")
    meta = {"odds_api_remaining": int(remaining) if remaining is not None else None}
    build_site(tables, status, site_dir, report_path, now, meta)
    _alert_big_totals(tables.get("Upcoming_Board"))
    if telegram:
        from actions_tracker import alerts
        try:
            n = alerts.notify_rising(conn, tables.get("Upcoming_Board"), now, telegram)
            if n:
                print(f"Da bao Telegram: {n} keo vua len >= {alerts.RISE_PICKS} picks.")
        except alerts.TelegramError as e:
            print(f"LOI Telegram: {e}")
        try:
            n = alerts.notify_spread_flips(conn, tables.get("Spread_Flips"), now, telegram)
            if n:
                print(f"Da bao Telegram: {n} spread doi tu + sang -.")
        except alerts.TelegramError as e:
            print(f"LOI Telegram spread + sang -: {e}")
        _notify_second_half(conn, now, telegram)
    from actions_tracker import db_cleanup
    try:
        cleaned = db_cleanup.nightly(conn, db_path, now)
        if cleaned:
            print(f"[dọn đêm] Database {cleaned['before_mb']:.1f} → {cleaned['after_mb']:.1f} MB: bỏ "
                  f"{cleaned['scan_notes']} ghi chú quét cũ, {cleaned['repeated_lines']} dòng line lặp.")
    except (sqlite3.Error, OSError) as e:  # cleanup never fails a collection run
        print(f"[dọn đêm] Chưa dọn được database ({type(e).__name__}).")
    total = conn.execute("SELECT count(*) FROM picks").fetchone()[0]
    print(f"Tong picks trong DB: {total}. Excel: {report_path}. Dashboard: {site_dir / 'index.html'}")
    conn.close()
    if parse_failed:
        return 2
    if unexpected:
        return 3
    if leagues and failed == len(leagues):
        return 1
    if odds_api is None and live_get is None:
        return 5
    if not excel_ok:
        return 4
    return 0


def alert(db_path: Path, report_path: Path, site_dir: Path, leagues: list[str], fetcher, now_fn, odds_api,
          telegram: tuple[str | None, str | None], post=None, news_fetcher=None, live_get=None) -> int:
    """Announce games that start soon on Telegram. Exit codes: 0 sent or nothing due, 6 Telegram not set up
    or sending failed (games stay un-announced and are retried on the next run while they have not started)."""
    from actions_tracker import alerts
    conn = db.connect(db_path)
    due = alerts.due_games(conn, now_fn())
    conn.close()
    if not due:
        print("Khong co tran nao sap da can bao.")
        return 0
    token, chat = telegram
    if not token or not chat:
        print("CANH BAO: chua cau hinh Telegram (.telegram_bot_token / .telegram_chat_id) - "
              "chay `python -m actions_tracker telegram-setup`.")
        return 6
    run(db_path, report_path, site_dir, leagues, fetcher, now_fn(), odds_api, budget=True,
        telegram=telegram, live_get=live_get,
        **({"news_fetcher": news_fetcher} if news_fetcher is not None else {}))
    conn = db.connect(db_path)
    now = now_fn()
    due = alerts.due_games(conn, now)
    if not due:
        conn.close()
        return 0
    tables = build_tables(conn, now, Path(db_path).parent / "history")
    try:
        for text in alerts.build_messages(due, tables, now):
            alerts.send_telegram(token, chat, text, **({"post": post} if post else {}))
    except alerts.TelegramError as e:
        print(f"LOI Telegram: {e}")
        alerts.record_delivery_error(conn, now, e)
        conn.close()
        return 6
    alerts.mark_sent(conn, [g["id"] for g in due], now)
    alerts.clear_delivery_error(conn)
    conn.close()
    print(f"Da gui Telegram: {len(due)} tran.")
    return 0


def _notify_second_half(conn, now: str, telegram, post=None) -> None:
    """Telegram for 2H plays decided at the halftime this run just saw, then for moves of a 2H line already
    announced (with its history); never fails the run."""
    if not telegram:
        return
    from actions_tracker import alerts
    kw = {"post": post} if post else {}
    try:
        n = alerts.notify_second_half(conn, now, telegram, **kw)
        if n:
            print(f"Da bao Telegram: {n} keo 2H.")
        moved = alerts.notify_line_changes(conn, now, telegram, **kw)
        if moved:
            print(f"Da bao Telegram: line 2H doi o {moved} keo.")
    except alerts.TelegramError as e:
        print(f"LOI Telegram 2H: {e}")


def live_scores(db_path: Path, site_dir: Path, leagues: list[str], now: str, get=None,
                telegram: tuple | None = None, post=None, playoff_get=None, soccer_get=None) -> int:
    """Light run for games in progress: ESPN scores only (no Action Network, no lines), then rebuild the site.
    Does nothing (and makes no request) when no picked game is being played."""
    from actions_tracker import live
    from actions_tracker.analysis.owner_bets import owner_bets
    conn = db.connect(db_path)
    try:
        tracked = owner_bets(conn, Path(db_path).parent / "owner_bets.json")
        owner_ids = set(tracked["game_id"].dropna().astype(int))
    except (OSError, ValueError):
        owner_ids = set()
    changed, playoff_changed = 0, 0
    for league in leagues:
        try:
            c = live.collect_espn(conn, league, now, get=get or requests.get, lines=False, extra_game_ids=owner_ids)
        except live.LiveError as e:
            print(f"[{league}] diem live: loi {e}")
            continue
        if c["scored_of"]:
            half = f", luu 1H: {c['halftime_saved']}" if c["halftime_saved"] else ""
            print(f"[{league}] diem live: {c['live']} tran dang da, {c['final']} tran vua xong{half}")
        changed += c["live"] + c["final"]
    # The owner's fresh private WagerHub feed is authoritative only for an exact away@home match.
    # It runs after ESPN so verified book scores win; ESPN remains the fallback for all other games.
    try:
        from actions_tracker.wagerhub_feed import apply_scores
        wh = apply_scores(conn, Path(db_path).parent.parent, now)
        if wh["available"]:
            print(f"[WagerHub] diem: match {wh['matched']}/{wh['available']}, live {wh['live']}, final {wh['final']}")
        changed += wh["matched"]
    except Exception as e:  # noqa: BLE001 - private source must never stop ESPN fallback
        print(f"[WagerHub] diem: loi {type(e).__name__}; giu ESPN.")
    # Freeze a decision only after the direct 2H board has had a chance to replace the fallback line.
    # This is also what makes a newly eligible decision rebuild the page even when the score did not change.
    changed += _prepare_second_half_decisions(conn, db_path, now)
    if soccer_get is not None:  # ESPN soccer: scores, finals and the 2H lines locked at halftime
        from actions_tracker import soccer as soccer_mod
        try:
            s = soccer_mod.live_poll(conn, now, soccer_get)
            if s["polled"]:
                print(f"[soccer] diem live: {s['live']} tran dang da, {s['final']} tran vua xong, luu 2H: {s['halftime']}")
            changed += s["changed"]
        except Exception as e:  # noqa: BLE001 - never fails the live run
            print(f"[soccer] diem live: loi {type(e).__name__}")
    if playoff_get is not None and ({"nfl", "ncaaf", "nba"} & set(leagues)):
        from actions_tracker.playoffs import PlayoffError, refresh_playoff_picture
        try:
            playoff_changed = refresh_playoff_picture(conn, now, get=playoff_get)
            if playoff_changed:
                print(f"ESPN standings/playoff: {playoff_changed} doi da cap nhat.")
        except (PlayoffError, requests.RequestException, ValueError, KeyError) as e:
            print(f"ESPN standings/playoff chua cap nhat duoc: {e}; dung cache hien co.")
    _notify_second_half(conn, now, telegram, post)
    if changed or playoff_changed:
        tables = build_tables(conn, now, Path(db_path).parent / "history")
        from actions_tracker.pregame_archive import refresh_snapshots
        refresh_snapshots(conn, tables, now)
        status = [dict(r) | {"ungraded_past_games": _ungraded_past_games(conn, r["league"], now)}
                  for r in conn.execute("SELECT * FROM league_status ORDER BY league")]
        remaining = db.get_meta(conn, "odds_api_remaining")
        build_site(tables, status, site_dir, None, now,
                   {"odds_api_remaining": int(remaining) if remaining is not None else None})
    else:
        print("Khong co tran nao dang da.")
    conn.close()
    return 0


def refresh_kickoff_site(db_path: Path, site_dir: Path, leagues: list[str]) -> int:
    from actions_tracker.kickoff_splits import refresh_kickoff_splits
    conn = db.connect(db_path)
    try:
        refreshed = refresh_kickoff_splits(conn, db_path.parent, leagues, utc_now())
    finally:
        conn.close()
    if refreshed:
        print(f"[Bet split] Đã cập nhật hoặc xác nhận {refreshed} bảng tỷ lệ trước giờ đấu.")
        published_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        return rebuild_site(db_path, site_dir, published_at)
    return 0


def rebuild_site(db_path: Path, site_dir: Path, now: str) -> int:
    """Rebuild the static site from the existing database without making any network request."""
    conn = db.connect(db_path)
    try:
        tables = build_tables(conn, now, Path(db_path).parent / "history")
        status = [dict(r) | {"ungraded_past_games": _ungraded_past_games(conn, r["league"], now)}
                  for r in conn.execute("SELECT * FROM league_status ORDER BY league")]
        remaining = db.get_meta(conn, "odds_api_remaining")
        report = Path("reports/actions_report.xlsx")
        build_site(tables, status, site_dir, report if report.exists() else None, now,
                   {"odds_api_remaining": int(remaining) if remaining is not None else None})
    finally:
        conn.close()
    print(f"Da build site tu data hien co: {site_dir / 'index.html'}")
    return 0


def telegram_setup(root: Path, get=None, post=None) -> int:
    from actions_tracker import alerts
    token, _ = alerts.load_telegram(root)
    if not token:
        print(f"Chua co token: tao bot voi @BotFather tren Telegram, dan token vao file {alerts.TOKEN_FILE} "
              "trong thu muc repo, roi chay lai lenh nay.")
        return 6
    try:
        chat = alerts.find_chat_id(token, **({"get": get} if get else {}))
        if not chat:
            print("Chua thay tin nhan nao gui toi bot: mo bot tren Telegram, bam Start (hoac gui 1 tin), roi chay lai.")
            return 6
        (Path(root) / alerts.CHAT_FILE).write_text(chat, "utf-8")
        alerts.send_telegram(token, chat, "✅ Actions Expert Tracker đã kết nối. Bạn sẽ nhận danh sách kèo "
                             "khoảng 15 phút trước mỗi giờ banh lăn.", **({"post": post} if post else {}))
    except alerts.TelegramError as e:
        print(f"LOI Telegram: {e}")
        return 6
    print("Da ket noi Telegram va gui tin nhan thu.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="actions_tracker")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="collect picks, scores and lines, grade, analyse and export")
    r.add_argument("--leagues", default=",".join(k for k, on in LEAGUES.items() if on))
    r.add_argument("--db", default="data/actions.db")
    r.add_argument("--report", default="reports/actions_report.xlsx")
    r.add_argument("--site", default="site")
    r.add_argument("--odds-api", action="store_true",
                   help="also use The Odds API (paid credits); by default lines and scores come from ESPN (free)")
    r.add_argument("--budget", action="store_true",
                   help="hourly schedule: fetch lines only before kickoffs and scores sparingly (saves credits)")
    r.add_argument("--offline", help="folder with {league}_picks.html and odds_{league}_{scores|odds}.json")
    a = sub.add_parser("alert", help="send a Telegram message ~10 minutes before kickoff, when picks lock (run every 5 minutes)")
    a.add_argument("--leagues", default=",".join(k for k, on in LEAGUES.items() if on))
    a.add_argument("--db", default="data/actions.db")
    a.add_argument("--report", default="reports/actions_report.xlsx")
    a.add_argument("--site", default="site")
    sub.add_parser("telegram-setup", help="find the chat id after you pressed Start in the bot, send a test message")
    sub.add_parser("traffic-setup", help="securely save the GoatCounter API token on this device")
    tr = sub.add_parser("traffic", help="save hourly traffic stats and send the Telegram summary")
    tr.add_argument("--db", default="data/actions.db")
    sub.add_parser("wagerhub-setup", help="securely configure the read-only WagerHub history collector")
    sub.add_parser("wagerhub-collect", help="read settled WagerHub history into a local, gitignored report")
    sub.add_parser("wcsports-setup", help="securely configure the read-only WCSports collector")
    sub.add_parser("wcsports-collect", help="read WCSports live tables into a local gitignored report")
    sub.add_parser("sbobet-setup", help="securely configure a read-only authenticated SBOBET session")
    sub.add_parser("sbobet-collect", help="read SBOBET live soccer tables into a local gitignored report")
    sub.add_parser("bookscan", help="run configured read-only sportsbook collectors")
    lv = sub.add_parser("live", help="update live scores of games in progress (ESPN only) and rebuild the dashboard")
    lv.add_argument("--leagues", default=",".join(k for k, on in LEAGUES.items() if on))
    lv.add_argument("--db", default="data/actions.db")
    lv.add_argument("--site", default="site")
    ks = sub.add_parser("kickoff-splits", help="refresh public splits within ten minutes of a scheduled kickoff")
    ks.add_argument("--leagues", default=",".join(k for k, on in LEAGUES.items() if on))
    ks.add_argument("--db", default="data/actions.db")
    ks.add_argument("--site", default="site")
    b = sub.add_parser("build", help="rebuild the dashboard from the current database without network access")
    b.add_argument("--db", default="data/actions.db")
    b.add_argument("--site", default="site")
    n = sub.add_parser("news", help="refresh news and expert winners for upcoming/live games, then rebuild")
    n.add_argument("--db", default="data/actions.db")
    n.add_argument("--site", default="site")
    n.add_argument("--report", default="reports/actions_report.xlsx")
    n.add_argument("--force", action="store_true", help="refresh even if the hourly news cache is still fresh")
    args = ap.parse_args(argv)
    if args.cmd == "telegram-setup":
        return telegram_setup(Path.cwd())
    if args.cmd == "traffic-setup":
        from actions_tracker.traffic import setup
        return setup(Path.cwd())
    if args.cmd == "traffic":
        from actions_tracker import alerts
        from actions_tracker.traffic import TrafficError, collect
        conn = db.connect(Path(args.db))
        try:
            try:
                result = collect(conn, Path.cwd(), utc_now())
                print(f"Traffic hôm nay: {result['visitors']}; giờ này: {result['current_hour']}.")
                return 0
            except (TrafficError, requests.RequestException, alerts.TelegramError) as e:
                print(f"LOI traffic: {e}")
                return 6
        finally:
            conn.close()
    if args.cmd == "wagerhub-setup":
        from actions_tracker.wagerhub import setup
        return setup(Path.cwd())
    if args.cmd == "wagerhub-collect":
        from actions_tracker.wagerhub import collect
        return collect(Path.cwd())
    if args.cmd == "wcsports-setup":
        from actions_tracker.wcsports import setup
        return setup(Path.cwd())
    if args.cmd == "wcsports-collect":
        from actions_tracker.wcsports import collect
        return collect(Path.cwd())
    if args.cmd == "sbobet-setup":
        from actions_tracker.sbobet import setup
        return setup(Path.cwd())
    if args.cmd == "sbobet-collect":
        from actions_tracker.sbobet import collect
        return collect(Path.cwd())
    if args.cmd == "bookscan":
        codes = []
        if (Path.cwd() / ".wagerhub_credentials.json").is_file():
            from actions_tracker.wagerhub import collect as wagerhub_collect
            codes.append(wagerhub_collect(Path.cwd()))
        if (Path.cwd() / ".wcsports_credentials.json").is_file():
            from actions_tracker.wcsports import collect as wcsports_collect
            codes.append(wcsports_collect(Path.cwd()))
        if (Path.cwd() / ".sbobet_session.json").is_file():
            from actions_tracker.sbobet import collect as sbobet_collect
            codes.append(sbobet_collect(Path.cwd()))
        if not codes:
            print("Chưa setup sportsbook; bỏ qua bookscan.")
        return max(codes, default=0)
    if args.cmd == "build":
        return rebuild_site(Path(args.db), Path(args.site), utc_now())
    if args.cmd == "kickoff-splits":
        leagues = [league.strip() for league in args.leagues.split(",") if league.strip()]
        return refresh_kickoff_site(Path(args.db), Path(args.site), leagues)
    if args.cmd == "live":
        from actions_tracker.alerts import load_telegram
        return live_scores(Path(args.db), Path(args.site), [x.strip() for x in args.leagues.split(",") if x.strip()],
                           utc_now(), telegram=load_telegram(Path.cwd()), playoff_get=requests.get,
                           soccer_get=requests.get)
    if args.cmd == "news":
        conn = db.connect(Path(args.db))
        try:
            now = utc_now()
            media_as_of = _refresh_game_news(conn, now, Fetcher(delay=(0.3, 0.8)), force=args.force)
            tables = build_tables(conn, now, Path(args.db).parent / "history", media_as_of=media_as_of)
            from actions_tracker.pregame_archive import refresh_snapshots
            refresh_snapshots(conn, tables, now)
            status = [dict(row) for row in conn.execute("SELECT * FROM league_status ORDER BY league")]
            remaining = db.get_meta(conn, "odds_api_remaining")
            build_site(tables, status, Path(args.site), Path(args.report), now,
                       {"odds_api_remaining": int(remaining) if remaining is not None else None})
            return 0
        finally:
            conn.close()
    leagues = [x.strip() for x in args.leagues.split(",") if x.strip()]
    if getattr(args, "offline", None):
        fetcher, api = OfflineFetcher(Path(args.offline)), OfflineOddsApi(Path(args.offline))
    else:
        # The Odds API costs credits: only used when asked (--odds-api); ESPN (free) supplies lines and scores
        key = load_key(Path.cwd()) if getattr(args, "odds_api", False) else None
        fetcher, api = Fetcher(), (OddsApi(key) if key else None)
    # Pinnacle (sharp book): the scheduled update reads it about an hour before kickoff when a key is saved.
    sharp_key = None if getattr(args, "offline", None) or not getattr(args, "budget", False) else load_key(Path.cwd())
    sharp_api = api or (OddsApi(sharp_key) if sharp_key else None)
    if args.cmd == "alert":
        from actions_tracker.alerts import load_telegram
        return alert(Path(args.db), Path(args.report), Path(args.site), leagues, fetcher, utc_now, api,
                     load_telegram(Path.cwd()), news_fetcher=Fetcher(delay=(0.3, 0.8)),
                     live_get=None if getattr(args, "offline", None) else requests.get)
    from actions_tracker.alerts import load_telegram
    tg = None if getattr(args, "offline", None) else load_telegram(Path.cwd())
    return run(Path(args.db), Path(args.report), Path(args.site), leagues, fetcher, utc_now(), api, args.budget,
               telegram=tg, news_fetcher=None if getattr(args, "offline", None) else Fetcher(delay=(0.3, 0.8)),
               live_get=None if getattr(args, "offline", None) else requests.get,
               samples=not getattr(args, "offline", None), soccer=not getattr(args, "offline", None),
               draftkings_fetch=None if getattr(args, "offline", None) else partial(fetch_draftkings_splits, leagues=leagues),
               yahoo_collect=None if getattr(args, "offline", None) else partial(collect_yahoo_splits, leagues=leagues),
               boards_collect=None if getattr(args, "offline", None) else partial(collect_public_boards, leagues=leagues),
               markets_collect=None if getattr(args, "offline", None) else partial(collect_prediction_markets,
                                                                                  leagues=leagues),
               schedule_collect=None if getattr(args, "offline", None) else collect_daily_schedule,
               sharp_api=sharp_api)


if __name__ == "__main__":
    sys.exit(main())
