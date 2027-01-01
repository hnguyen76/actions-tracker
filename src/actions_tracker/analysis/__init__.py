"""Analysis tables built from graded picks."""

import sqlite3
from pathlib import Path

import pandas as pd

from actions_tracker.live_analysis import table as live_analysis_table
from actions_tracker.analysis.consensus import (consensus_games, consensus_summary, past_plays, pregame_picks, upcoming,
                                                upcoming_board)
from actions_tracker.analysis.history import add_season, history_plays, history_summary, history_weekly, load_history
from actions_tracker.analysis.decisions import decisions
from actions_tracker.live import live_games_table, scores_table, second_half_table
from actions_tracker.weather import venue_table, weather_table
from actions_tracker.analysis.in_play import in_play
from actions_tracker.analysis.half_projection import half_projection_table
from actions_tracker.analysis.second_half import (second_half_plays, second_half_strategy,
                                                  second_half_strategy_summary, second_half_summary)
from actions_tracker.analysis.line_movement import line_movement_tables
from actions_tracker.analysis.intelligence import (method_equity, pick_ratio_matrix, spread_flip_results,
                                                   trend_radar)
from actions_tracker.analysis import forecast as fc
from actions_tracker.soccer import board_table as soccer_board
from actions_tracker.soccer import daily_summary as soccer_daily_summary
from actions_tracker.soccer import half_lines_table as soccer_half_lines
from actions_tracker.soccer import results_table as soccer_results
from actions_tracker.soccer import second_half_summary as soccer_second_half_summary
from actions_tracker.soccer import second_half_table as soccer_second_half
from actions_tracker.analysis.my_method import (WEEKDAY_DECISION_VOTES, decision_method_plays,
                                                lock_decision_method_plays, merge_locked_weekend_method,
                                                my_method_plays, my_method_summary, season_plays,
                                                season_sensitivity, season_summary)
from actions_tracker.analysis.draftkings import draftkings_history, latest_market_splits
from actions_tracker.analysis.fliff import fliff_history, latest_fliff_splits
from actions_tracker.prediction_markets import latest_prediction_splits, prediction_history
from actions_tracker.analysis.featured import featured_markets
from actions_tracker.daily_schedule import schedule_games, today_games as scheduled_games
from actions_tracker.analysis.today_games import today_games
from actions_tracker.yahoo_splits import yahoo_history
from actions_tracker.public_split_store import public_split_history, resolve_schedule_splits
from actions_tracker.analysis.research import research_journal
from actions_tracker.analysis.rule_report import rule_plays, rule_summary
from actions_tracker.analysis.owner_bets import owner_bets, owner_tickets
from actions_tracker.analysis.form import expert_form, expert_form_now
from actions_tracker.analysis.experts import expert_clv, expert_habits, expert_summary, leaderboard
from actions_tracker.analysis.trend import weekly_trend
from actions_tracker.grading import load_graded_picks
from actions_tracker.match_news import load_news
from actions_tracker.sports_news import load_sports_news
from actions_tracker.media_picks import load_picks as load_media_picks
from actions_tracker.media_ats import load_ats
from actions_tracker.pregame_archive import load_snapshots
from actions_tracker.playoffs import load_playoff_tables, pregame_playoff_table


def with_pregame_split(past: pd.DataFrame, splits: dict) -> pd.DataFrame:
    """Add the averaged last pregame ticket / money share of the expert-majority side to each past play."""
    past = past.copy()
    found = [splits.get((int(r.game_id), r.market), {}) if pd.notna(r.game_id) else {} for r in past.itertuples()]
    past["split_tickets"] = [f.get(side, (None, None))[0] for f, side in zip(found, past["side"])]
    past["split_money"] = [f.get(side, (None, None))[1] for f, side in zip(found, past["side"])]
    past["split_sources"] = [f.get("sources") for f in found]
    return past


def build_tables(conn: sqlite3.Connection, now: str, history_dir: Path | None = None,
                 *, draftkings_as_of: str | None = None, yahoo_as_of: str | None = None,
                 boards_as_of: str | None = None, media_as_of: str | None = None,
                 rankings_as_of: str | None = None) -> dict[str, pd.DataFrame]:
    picks = load_graded_picks(conn)
    eligible = pregame_picks(picks)
    late = len(picks) - len(eligible)
    graded_lines = picks[picks["expert_result"].notna() & picks["market"].isin(["spread", "total"])]
    actual = graded_lines[graded_lines["line_source"] == "odds_api_close"]
    captured = pd.to_datetime(actual["close_captured_at"], utc=True, errors="coerce")
    starts = pd.to_datetime(actual["start_time"], utc=True, errors="coerce")
    ages = (starts - captured).dt.total_seconds().div(3600).dropna()
    quality = pd.DataFrame([{
        "excluded_late_picks": late,
        "graded_line_picks": len(graded_lines),
        "actual_close_picks": len(actual),
        "proxy_line_picks": int((graded_lines["line_source"] == "median_expert_line").sum()),
        "actual_close_pct": len(actual) / len(graded_lines) if len(graded_lines) else None,
        "median_close_age_h": float(ages.median()) if len(ages) else None,
        "max_close_age_h": float(ages.max()) if len(ages) else None,
    }])
    forms = pd.read_sql_query("SELECT * FROM pick_form", conn)
    cg = consensus_games(picks)
    cs = consensus_summary(cg)
    es = expert_summary(picks, now)
    lb = leaderboard(es)
    sides = load_history(history_dir)
    hp = history_plays(sides)
    mm = my_method_plays(cg, picks)
    dm = decision_method_plays(consensus_games(picks, min_experts=WEEKDAY_DECISION_VOTES), picks)
    dm = lock_decision_method_plays(conn, dm, picks, now)
    mm = merge_locked_weekend_method(mm, dm)
    scores = scores_table(conn, now)
    half_plays = second_half_plays(conn)
    soccer_history = soccer_results(conn)
    soccer_2h = soccer_second_half(conn)
    game_info = {int(r["id"]): dict(r) for r in conn.execute("SELECT id, week, away_score, home_score FROM games")}
    sp = season_plays(sides, mm, game_info)
    hs = history_summary(hp)
    rp = rule_plays(conn)
    ob = owner_bets(conn, history_dir.parent / "owner_bets.json" if history_dir is not None else None)
    ot = owner_tickets(ob)
    rs = rule_summary(rp)
    up = add_season(upcoming(cg, cs, now), hs)
    board = upcoming_board(picks, now)
    fixtures = scheduled_games(conn, now)
    line_movement, spread_flips = line_movement_tables(conn, now)
    equity, equity_summary = method_equity(dm)
    flip_results, flip_summary = spread_flip_results(conn)
    tables = {
        "Picks": picks,
        "Consensus": cs,
        "Experts": es,
        "Expert_Habits": expert_habits(picks),
        "Expert_CLV": expert_clv(picks, now),
        "Expert_Form": expert_form(picks, forms),
        "Expert_Form_Now": expert_form_now(forms),
        "Trend_Weekly": weekly_trend(cg, picks),
        "Upcoming": up,
        "Decisions": decisions(rp, rs, up, now, dm),
        "Decision_Method": dm,
        "Data_Quality": quality,
        "Upcoming_Board": board,
        "Line_Movement": line_movement,
        "Spread_Flips": spread_flips,
        "Trend_Radar": trend_radar(dm),
        "Pick_Ratio_Matrix": pick_ratio_matrix(dm),
        "Method_Equity": equity,
        "Method_Equity_Summary": equity_summary,
        "Spread_Flip_Results": flip_results,
        "Spread_Flip_Summary": flip_summary,
        "Match_News": load_news(conn, board, now, fixtures=fixtures),
        "Sports_News": load_sports_news(conn),
        "Media_Picks": load_media_picks(conn, board, now, fixtures=fixtures),
        "Media_ATS": load_ats(conn, board, media_as_of or now, fixtures=fixtures),
        "Past_Plays": past_plays(cg),
        "Pregame_Snapshots": load_snapshots(conn),
        "Leaderboard": lb,
        "Rule_Summary": rs,
        "My_Method": mm,
        "My_Method_Summary": my_method_summary(mm, sides),
        "My_Method_Season": sp,
        "My_Method_Season_Summary": season_summary(sp),
        "My_Method_Sensitivity": season_sensitivity(sp),
        "Forecast": fc.forecast_upcoming(sp, now),
        "Forecast_Backtest": fc.walk_forward(sp),
        "Forecast_Cells": fc.cells(sp),
        "Rule_Plays": rp,
        "Owner_Bets": ob,
        "Owner_Tickets": ot,
        "Scores": scores,
        "Live_Analysis": live_analysis_table(conn),
        "Weather": weather_table(conn, now),
        "Venues": venue_table(conn, now),
        "Live_Games": live_games_table(conn, now, set(ob["game_id"].dropna().astype(int))),
        "Soccer_Board": soccer_board(conn, now),
        "Soccer_Half_Lines": soccer_half_lines(conn, now),
        "Soccer_Results": soccer_history,
        "Soccer_Daily": soccer_daily_summary(soccer_history),
        "Soccer_2H_Plays": soccer_2h,
        "Soccer_2H_Summary": soccer_second_half_summary(soccer_2h),
        "Second_Half": second_half_table(conn),
        "Half_Projection": half_projection_table(conn),
        "Second_Half_Plays": half_plays,
        "Second_Half_Summary": second_half_summary(half_plays),
        "Second_Half_Strategy": second_half_strategy(),
        "Second_Half_Strategy_Summary": second_half_strategy_summary(half_plays),
        "In_Play": in_play(scores, dm, rp, ob),
        "History_Plays": hp,
        "History_Summary": hs,
        "History_Weekly": history_weekly(hp),
    }
    tables.update(load_playoff_tables(conn))
    from actions_tracker.traffic import tables as traffic_tables
    tables.update(traffic_tables(conn))
    from actions_tracker.analysis.signals import expert_pick_totals, expert_sides, include_live_decisions, signals
    from actions_tracker.game_context import context_tables
    ctx, opening = context_tables(conn)
    current = pd.read_sql_query("SELECT game_id, market, side, line FROM closing_lines", conn)
    public = pd.read_sql_query("SELECT game_id, market, side, tickets_pct, money_pct FROM public_splits", conn)
    games = pd.read_sql_query("SELECT id, league, season, start_time, home_abbr, away_abbr, home_name, away_name FROM games", conn)
    if fixtures:
        schedule = pd.DataFrame(fixtures).reindex(columns=games.columns)
        games = pd.concat([games, schedule], ignore_index=True).drop_duplicates("id", keep="first")
    from actions_tracker.analysis.team_rankings import team_rankings
    tables["Team_Rankings"] = team_rankings(games, tables, now)
    tables["Pregame_Playoff"] = pregame_playoff_table(games, tables)
    signal_inputs = include_live_decisions(tables["Decisions"], tables["In_Play"])
    pick_units = pd.read_sql_query("SELECT id AS pick_id, units AS pick_units FROM picks", conn)
    from actions_tracker.player_rankings import ranking_signals
    signal_game_ids = set(pd.to_numeric(signal_inputs["game_id"], errors="coerce").dropna().astype(int)) if not signal_inputs.empty else set()
    signal_game_ids.update(f["id"] for f in fixtures)
    player_ranks = ranking_signals(conn, games[games["id"].isin(signal_game_ids)], rankings_as_of or now)
    dk_history = draftkings_history(history_dir.parent, draftkings_as_of or now) if history_dir is not None else []
    fliff_rows = fliff_history(history_dir.parent, now) if history_dir is not None else []
    yahoo_rows = yahoo_history(history_dir.parent, yahoo_as_of or now) if history_dir is not None else []
    dk_history = resolve_schedule_splits(dk_history, fixtures)
    yahoo_rows = resolve_schedule_splits(yahoo_rows, fixtures)
    fliff_rows = resolve_schedule_splits(fliff_rows, fixtures)
    prediction_rows = resolve_schedule_splits(
        prediction_history(history_dir.parent, now) if history_dir is not None else [], fixtures)
    predictions = {}
    for row in prediction_rows:
        predictions.setdefault(row["split_source"], []).append(row)
    prediction_sources = {source: latest_prediction_splits(rows) for source, rows in predictions.items()}
    split_sources = {"draftkings": latest_market_splits(dk_history), "fliff": latest_fliff_splits(fliff_rows),
                     "yahoo": latest_market_splits(yahoo_rows)}
    board_rows = public_split_history(history_dir.parent, boards_as_of or now, fixtures=fixtures) if history_dir is not None else []
    grouped = {}
    for row in board_rows:
        grouped.setdefault(row["split_source"], []).append(row)
    extra_boards = {source: latest_market_splits(rows) for source, rows in grouped.items()}
    featured = featured_markets(tables["Live_Games"], now, {**split_sources, **extra_boards, **prediction_sources})
    if not featured.empty:
        tables["Featured_Markets"] = featured
    pick_totals = expert_pick_totals(eligible, pick_units, now)
    tables["Signals"] = signals(signal_inputs, games, current, opening, ctx, public,
                                expert_sides(eligible, forms), tables["Forecast"], tables["Decision_Method"],
                                tables["History_Plays"], tables["Pregame_Playoff"], tables["Expert_Form"],
                                tables["Consensus"], tables["Trend_Radar"], pick_totals, player_ranks,
                                **split_sources, public_boards=extra_boards, prediction=prediction_sources)
    from actions_tracker import own_line
    tables.update(own_line.tables(conn))
    tables["Today_Games"] = today_games(conn, now, fixtures=schedule_games(conn, now), tables=tables,
                                       sources={**split_sources, **extra_boards, **prediction_sources},
                                       source_as_of={"draftkings": draftkings_as_of, "yahoo": yahoo_as_of,
                                                     **dict.fromkeys(extra_boards, boards_as_of)},
                                       pick_totals=pick_totals, player_rankings=player_ranks,
                                       rankings_as_of=rankings_as_of)
    if history_dir is not None:
        from actions_tracker.analysis.split_timeline import split_timeline
        timeline_as_of = max((v for v in (now, draftkings_as_of, yahoo_as_of, boards_as_of) if v),
                             key=pd.Timestamp)
        tables["Split_Timeline"] = split_timeline(fixtures, {
            "draftkings": dk_history, "yahoo": yahoo_rows, "fliff": fliff_rows, **grouped, **predictions,
        }, timeline_as_of)
    notes_path = history_dir.parent / "research_notes.json" if history_dir is not None else None
    tables["Research_Journal"] = research_journal(dm, half_plays, ob, notes_path)
    split_history = dk_history + fliff_rows + yahoo_rows + board_rows + prediction_rows
    if split_history:
        from actions_tracker.analysis.split_results import fox_fade_watch, pregame_splits, split_results
        tables["Past_Plays"] = with_pregame_split(tables["Past_Plays"], pregame_splits(split_history, conn))
        split_history = split_history + split_results(split_history, conn)
        split_history.extend(fox_fade_watch(grouped.get("fox", []), conn, boards_as_of or now))
        tables["Research_Journal"] = pd.concat([tables["Research_Journal"], pd.DataFrame(split_history)],
                                               ignore_index=True, sort=False)
    return tables
