"""Current ESPN team standings for both sides of a game, never model projections."""

import pandas as pd

from actions_tracker.matching import normalize
from actions_tracker.playoffs import _ABBR_ALIASES

TEAM_RANKING_COLS = ["game_id", "league", "side", "abbr", "rank", "rank_type", "conference",
                     "record", "captured_at", "rank_published_at", "is_stale"]


def _text(value):
    return "" if value is None or pd.isna(value) else str(value).strip()


def _rank(value):
    try:
        n = float(value)
        return int(n) if n > 0 and n.is_integer() else None
    except (TypeError, ValueError, OverflowError):
        return None


def team_rankings(games: pd.DataFrame, tables: dict, now: str | None = None) -> pd.DataFrame:
    """Match team standings to game identity, not forecast seed or playoff chance.

    NCAA ranks are the latest ESPN poll supplied with the standings snapshot; a
    missing rank is not interpreted as unranked. Legacy caches with no poll
    provenance are identified only as ESPN poll. NFL/NBA seeds are the current
    ESPN conference playoff seeds, not overall league power rankings.
    """
    if games is None or games.empty:
        return pd.DataFrame(columns=TEAM_RANKING_COLS)
    current = pd.to_datetime(now, utc=True, errors="coerce")
    if pd.isna(current) or "start_time" not in games:
        return pd.DataFrame(columns=TEAM_RANKING_COLS)
    starts = pd.to_datetime(games["start_time"], utc=True, errors="coerce")
    # Current standings must not appear as the pregame ranking of past games.
    games = games[starts.notna() & (starts >= current - pd.Timedelta(hours=12))
                  & (starts <= current + pd.Timedelta(days=14))]
    result = []
    for league in ("nfl", "nba", "ncaaf"):
        standings = tables.get(f"{league.upper()}_Standings")
        if standings is None or standings.empty:
            continue
        rows = standings.to_dict("records")
        by_name, by_abbr = {}, {}
        for row in rows:
            name, abbr = normalize(_text(row.get("team"))), _text(row.get("abbr")).upper()
            if name:
                by_name.setdefault(name, []).append(row)
            if abbr:
                by_abbr.setdefault(abbr, []).append(row)
        playoff = tables.get("NCAAF_Playoff") if league == "ncaaf" else None
        polls = {str(row.get("team_id")): row for row in playoff.to_dict("records")} if playoff is not None and not playoff.empty else {}
        for game in games[games["league"] == league].to_dict("records"):
            for side in ("away", "home"):
                name = normalize(_text(game.get(f"{side}_name")))
                abbr = _text(game.get(f"{side}_abbr")).upper()
                code = _ABBR_ALIASES.get((league, abbr), abbr)
                candidates = by_name.get(name, []) if name else []
                if len(candidates) != 1:
                    candidates = by_abbr.get(code, [])
                if len(candidates) != 1:
                    continue
                standing = candidates[0]
                poll = polls.get(str(standing.get("team_id")), {})
                rank = _rank(poll.get("rank")) if league == "ncaaf" else _rank(standing.get("seed"))
                rank_type = (_text(poll.get("rank_source")) or "ESPN poll") if league == "ncaaf" else "conference_seed"
                captured = _text(standing.get("captured_at")) or None
                observed = pd.to_datetime(captured, utc=True, errors="coerce")
                game_season = _rank(game.get("season"))
                observed_season = _rank(standing.get("season"))
                # Action stores NBA start-year; ESPN's NBA standings use end-year.
                expected_season = game_season + 1 if game_season and league == "nba" else game_season
                # ESPN poll publication is weekly; this measures only whether the
                # standings cache was successfully refreshed, not poll age.
                stale = (pd.isna(current) or pd.isna(observed)
                         or not pd.Timedelta(0) <= current - observed <= pd.Timedelta(hours=12)
                         or expected_season is None or observed_season != expected_season)
                result.append({"game_id": int(game["id"]), "league": league, "side": side,
                               "abbr": abbr or _text(standing.get("abbr")), "rank": rank,
                               "rank_type": rank_type, "conference": _text(standing.get("conference")),
                               "record": _text(standing.get("record")),
                               "captured_at": captured,
                               "rank_published_at": _text(poll.get("rank_published_at")) or None,
                               "is_stale": bool(stale)})
    return pd.DataFrame(result, columns=TEAM_RANKING_COLS)
