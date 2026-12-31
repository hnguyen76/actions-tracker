"""Signals for the side being bet on the decision card: 🟢 helps, 🔴 hurts, ⚪ for information.

1. line movement (opening vs current DraftKings line via ESPN)      4. rest days / bye / short week
2. NFL key numbers 3 and 7                                         5. key-player injury status
3. form of the experts on the same side (30-day units at pick)     6. same-situation season rate (forecast)
7. public tickets vs money (Action Network public page)             8. same-share plays graded this ET week
9. same-share season history, kept separate from the live record       10. current playoff picture
The cover forecast (6) is listed first, and only when it is for the side being bet.
These are descriptive aids, not tested rules.
"""

import json
import math

import pandas as pd

from actions_tracker.analysis.consensus import bucket_of
from actions_tracker.analysis.split_results import excluded_from_average, feed_average
from actions_tracker.analysis.my_method import (CURRENT_METHOD_FROM, MIN_PICKS, current_min_votes,
                                                WEEKEND_FOLLOW_FROM)
from actions_tracker.config import FORM_UNITS, TZ

SIGNAL_COLS = ["game_id", "market", "side", "order", "tone", "text",
               "signal_kind", "signal_args", "highlight"]
_OTHER = {"home": "away", "away": "home", "over": "under", "under": "over"}
MONEY_GAP = 10  # money share beating ticket share by this many points (same cut as Research "Tiền > vé 10+")
CROWD_HEAVY = 70  # tickets and money both at least this share on one side (owner's ask, 2026-12-13)
_MARKET_NAME = {"spread": "Spread", "total": "Total", "ml": "ML"}


def _signal(tone: str, text: str, signal_kind: str, **signal_args) -> tuple[str, str, str, dict]:
    """A localized signal source plus its unchanged Vietnamese audit label.

    ``text`` stays in the payload for old snapshots and audit exports.  New dashboards render the stable kind
    and structured arguments, so names and numbers remain data while prose follows the selected locale.
    """
    return tone, text, signal_kind, signal_args


def include_live_decisions(decisions: pd.DataFrame, in_play: pd.DataFrame) -> pd.DataFrame:
    """Keep calculating pregame signals after a selected play moves from upcoming to live."""
    base = decisions.copy() if decisions is not None else pd.DataFrame()
    if in_play is None or in_play.empty or not {"game_id", "market", "bet_side"}.issubset(in_play.columns):
        return base
    live = in_play.copy()
    if "source" in live.columns:
        live = live[live["source"] == "Cách của bạn"]
    live = live[["game_id", "market", "bet_side"]].drop_duplicates(["game_id", "market"])
    live["action"] = "live_method"
    return pd.concat([base, live], ignore_index=True, sort=False).drop_duplicates(
        ["game_id", "market"], keep="first"
    )


def _fmt(x) -> str:
    if x is None or pd.isna(x):
        return "–"
    return (f"+{x:g}" if x > 0 else f"{x:g}").replace(".", ",")


def _num(x) -> str:
    return f"{x:g}".replace(".", ",")


def expert_pick_totals(picks: pd.DataFrame, units: pd.DataFrame, as_of: str) -> dict:
    """Summarize recorded pregame tickets; separate from distinct-expert consensus votes."""
    if picks is None or picks.empty:
        return {}
    created = pd.to_datetime(picks["created_at"], utc=True, errors="coerce")
    starts = pd.to_datetime(picks["start_time"], utc=True, errors="coerce")
    cutoff = pd.to_datetime(as_of, utc=True, errors="coerce")
    if pd.isna(cutoff):
        return {}
    p = picks[created.notna() & starts.notna() & (created <= starts) & (created <= cutoff)]
    p = p.drop_duplicates("pick_id").merge(units, on="pick_id", how="left")
    totals = {}
    for (gid, market, side), part in p.groupby(["game_id", "market", "pick_side"]):
        values = pd.to_numeric(part["pick_units"], errors="coerce")
        values = values[values.map(lambda v: pd.notna(v) and math.isfinite(v) and v >= 0)]
        totals[(int(gid), market, side)] = {
            "count": len(part), "units": round(float(values.sum()), 2) if len(values) else None,
            "missing": len(part) - len(values),
        }
    return totals


def _pick_units_signal(gid: int, market: str, game, totals: dict):
    sides = ("over", "under") if market == "total" else ("away", "home")
    a, b = (totals.get((gid, market, side), {"count": 0, "units": 0.0, "missing": 0}) for side in sides)
    if not (a["count"] or b["count"]):
        return None
    labels = ("Over", "Under") if market == "total" else tuple(
        str(getattr(game, f"{s}_abbr", None) or s.upper()) if game is not None else s.upper() for s in sides
    )

    def description(label, data):
        unit = "chưa có unit" if data["units"] is None else f"{_num(data['units'])}u"
        missing = f" (thiếu {data['missing']} unit)" if data["missing"] else ""
        return f"{label} {data['count']} pick · {unit}{missing}"

    text = f"Expert: {description(labels[0], a)} | {description(labels[1], b)}"
    return _signal("⚪", text, "expert_pick_units", a_label=labels[0], b_label=labels[1],
                   a_count=a["count"], b_count=b["count"], a_units=a["units"], b_units=b["units"],
                   a_missing=a["missing"], b_missing=b["missing"])


def _fc_side(f) -> str | None:
    """home / away for the team a forecast row bets ("PIT@CIN", pick "CIN" -> home)."""
    away, _, home = str(f.match).partition("@")
    return "home" if f.pick == home else "away" if f.pick == away else None


def _key_number(line) -> tuple[str, str, str, dict] | None:
    if line is None or pd.isna(line):
        return None
    a = abs(float(line))
    if a in (3.0, 7.0):
        return _signal("⚪", f"Đúng số then chốt {a:g} — dễ hòa (push)",
                       "key_number_exact", number=f"{a:g}")
    if line > 0 and a in (3.5, 7.5):
        return _signal("🟢", f"Nhận {_fmt(line)}: qua được số then chốt {a - 0.5:g}",
                       "key_number_receive_clear", line=_fmt(line), number=f"{a - 0.5:g}")
    if line > 0 and a in (2.5, 6.5):
        return _signal("🔴", f"Nhận {_fmt(line)}: thiếu nửa điểm so với số then chốt {a + 0.5:g}",
                       "key_number_receive_short", line=_fmt(line), number=f"{a + 0.5:g}")
    if line < 0 and a in (2.5, 6.5):
        return _signal("🟢", f"Chấp {_fmt(line)}: dưới số then chốt {a + 0.5:g}",
                       "key_number_lay_safe", line=_fmt(line), number=f"{a + 0.5:g}")
    if line < 0 and a in (3.5, 7.5):
        return _signal("🔴", f"Chấp {_fmt(line)}: phải thắng qua số then chốt {a - 0.5:g}",
                       "key_number_lay_risky", line=_fmt(line), number=f"{a - 0.5:g}")
    return None


def _key_injuries(value) -> list[str]:
    if value is None or (not isinstance(value, (list, tuple)) and pd.isna(value)):
        return []
    try:
        data = json.loads(value) if isinstance(value, str) else value
        return [str(x) for x in data if x]
    except (TypeError, ValueError):
        return []


def _weekly_pick_record(play, method_plays: pd.DataFrame) -> tuple[str, str, str, dict] | None:
    """Record before this play in its ET week and consensus-share bucket.

    The record is descriptive only: it never changes the selected side.
    """
    day_group = getattr(play, "day_group", None)
    if play is None or method_plays is None or method_plays.empty or day_group not in ("T2-6", "T7-CN"):
        return None
    votes = pd.to_numeric(getattr(play, "votes", None), errors="coerce")
    total = pd.to_numeric(getattr(play, "total_votes", None), errors="coerce")
    day = pd.to_datetime(getattr(play, "et_date", None), errors="coerce")
    if pd.isna(votes) or pd.isna(total) or total <= 0 or pd.isna(day):
        return None
    week_start = (day - pd.Timedelta(days=day.dayofweek)).strftime("%Y-%m-%d")
    bucket = bucket_of(100.0 * float(votes) / float(total))
    graded = method_plays[
        (method_plays["day_group"] == day_group)
        & method_plays["result"].isin(["win", "loss", "push"])
        & (method_plays["et_date"].astype(str) >= week_start)
        & (method_plays["et_date"].astype(str) <= str(play.et_date))
        & (method_plays["start_time"].astype(str) < str(play.start_time))
    ].copy()
    method = getattr(play, "method", None)
    if method in ("follow", "fade") and "method" in graded:
        graded = graded[graded["method"] == method]
    if graded.empty:
        return None
    shares = 100.0 * pd.to_numeric(graded["votes"], errors="coerce") / pd.to_numeric(
        graded["total_votes"], errors="coerce")
    graded = graded[[bucket_of(x) == bucket if pd.notna(x) else False for x in shares]]
    if graded.empty:
        return None
    wins = int((graded["result"] == "win").sum())
    losses = int((graded["result"] == "loss").sum())
    pushes = int((graded["result"] == "push").sum())
    tone = "🟢" if wins > losses else "🔴" if losses > wins else "⚪"
    push_text = f" · {pushes} hòa" if pushes else ""
    label = bucket.replace("-", "–")
    period = "Tuần này Mon–Fri" if day_group == "T2-6" else "Cuối tuần này Sat–Sun"
    text = (f"{period} · pick tương đương {label}%: {len(graded)} trận"
            f" · {wins} thắng · {losses} thua{push_text}")
    return _signal(tone, text, "weekly_ratio_record", period=period, bucket=label,
                   games=len(graded), wins=wins, losses=losses, pushes=pushes)


def _history_pick_record(play, history_plays: pd.DataFrame) -> tuple[str, str, str, dict] | None:
    """Season record for this share bucket, never mixed with the live expert count.

    Match the market and majority-side threshold for the kickoff date. Before December 2026,
    weekend rows use the spread-only behavior active on their date.
    """
    day_group = getattr(play, "day_group", None)
    if play is None or history_plays is None or history_plays.empty or day_group not in ("T2-6", "T7-CN"):
        return None
    et_date = str(getattr(play, "et_date", ""))
    current_rule = et_date >= CURRENT_METHOD_FROM
    if day_group == "T7-CN" and not current_rule and getattr(play, "market", None) != "spread":
        return None
    votes = pd.to_numeric(getattr(play, "votes", None), errors="coerce")
    total = pd.to_numeric(getattr(play, "total_votes", None), errors="coerce")
    if pd.isna(votes) or pd.isna(total) or total <= 0:
        return None
    bucket = bucket_of(100.0 * float(votes) / float(total))
    method = getattr(play, "method", None)
    if method not in ("follow", "fade"):
        follow_weekend = WEEKEND_FOLLOW_FROM <= et_date < CURRENT_METHOD_FROM
        method = "follow" if day_group == "T2-6" or follow_weekend else "fade"
    graded = history_plays[
        (history_plays["day_group"] == day_group)
        & history_plays["side_result"].isin(["win", "loss", "push"])
    ].copy()
    if current_rule:
        if "votes" not in graded:
            return None
        minimum = current_min_votes(et_date)
        graded = graded[(pd.to_numeric(graded["votes"], errors="coerce") >= minimum)
                        & (graded["market"] == getattr(play, "market", None))]
    if day_group == "T7-CN":
        if not current_rule:
            graded = graded[graded["market"] == "spread"]
        if method == "follow" and not current_rule:
            if "votes" not in graded:
                return None
            history_votes = pd.to_numeric(graded["votes"], errors="coerce")
            history_total = pd.to_numeric(graded["total_votes"], errors="coerce")
            graded = graded[(history_votes >= MIN_PICKS) & (history_total > 0)
                            & (history_votes / history_total >= .75)]
        elif not current_rule:
            graded = graded[pd.to_numeric(graded["total_votes"], errors="coerce") >= MIN_PICKS]
    if graded.empty:
        return None
    if "bucket" in graded.columns:
        graded = graded[graded["bucket"] == bucket]
    else:
        shares = 100.0 * pd.to_numeric(graded["votes"], errors="coerce") / pd.to_numeric(
            graded["total_votes"], errors="coerce")
        graded = graded[[bucket_of(x) == bucket if pd.notna(x) else False for x in shares]]
    if graded.empty:
        return None
    results = graded["side_result"]
    if day_group == "T7-CN" and method == "fade":
        results = results.map({"win": "loss", "loss": "win", "push": "push"})
    wins = int((results == "win").sum())
    losses = int((results == "loss").sum())
    pushes = int((results == "push").sum())
    tone = "🟢" if wins > losses else "🔴" if losses > wins else "⚪"
    push_text = f" · {pushes} hòa" if pushes else ""
    label = bucket.replace("-", "–")
    period = (f"Mon–Fri · follow, ≥{minimum} expert" if day_group == "T2-6" and current_rule else
              "Mon–Fri · follow" if day_group == "T2-6" else
              "Sat–Sun · follow ≥75%, ≥5 expert" if method == "follow" else
              f"Sat–Sun · fade, ≥{minimum} expert" if current_rule else "Sat–Sun · fade spread")
    text = (f"Lịch sử mùa NFL/NCAAF ({period}, pick_count) · {label}%: {len(graded)} trận"
            f" · {wins} thắng · {losses} thua{push_text}")
    return _signal(tone, text, "season_ratio_record", period=period, bucket=label,
                   games=len(graded), wins=wins, losses=losses, pushes=pushes)


def _playoff_label(row) -> str:
    if row is None:
        return "–"
    rank = pd.to_numeric(getattr(row, "rank", None), errors="coerce")
    seed = pd.to_numeric(getattr(row, "seed", None), errors="coerce")
    place = f"CFP #{int(rank)}" if pd.notna(rank) else f"seed #{int(seed)}" if pd.notna(seed) else "ngoài field"
    probability = pd.to_numeric(getattr(row, "playoff_prob", None), errors="coerce")
    chance = f" · {probability * 100:.0f}%" if pd.notna(probability) else ""
    return f"{getattr(row, 'abbr', '–')} {getattr(row, 'record', '–')} · {place}{chance}"


def _playoff_parts(row) -> dict:
    rank = pd.to_numeric(getattr(row, "rank", None), errors="coerce")
    seed = pd.to_numeric(getattr(row, "seed", None), errors="coerce")
    place = f"CFP #{int(rank)}" if pd.notna(rank) else f"seed #{int(seed)}" if pd.notna(seed) else "ngoài field"
    probability = pd.to_numeric(getattr(row, "playoff_prob", None), errors="coerce")
    return {"abbr": getattr(row, "abbr", "–"), "record": getattr(row, "record", "–"),
            "place": place, "chance": f" · {probability * 100:.0f}%" if pd.notna(probability) else ""}


def _playoff_signal(game_id: int, market: str, side: str, rows: dict) -> tuple[str, str, str, dict] | None:
    mine, opponent = rows.get((game_id, side)), rows.get((game_id, _OTHER[side]))
    if mine is None or opponent is None:
        return None
    tone = "⚪"
    if market in ("spread", "ml"):
        mine_p = pd.to_numeric(getattr(mine, "playoff_prob", None), errors="coerce")
        opp_p = pd.to_numeric(getattr(opponent, "playoff_prob", None), errors="coerce")
        if pd.notna(mine_p) and pd.notna(opp_p) and abs(mine_p - opp_p) >= .15:
            tone = "🟢" if mine_p > opp_p else "🔴"
        elif getattr(mine, "picture", None) != getattr(opponent, "picture", None):
            strength = {"field": 2, "bubble": 1, "outside": 0}
            difference = strength.get(getattr(mine, "picture", None), 0) - strength.get(
                getattr(opponent, "picture", None), 0)
            tone = "🟢" if difference > 0 else "🔴" if difference < 0 else "⚪"
    mine_parts, opponent_parts = _playoff_parts(mine), _playoff_parts(opponent)
    text = f"PLAYOFF NÓNG · Đội bạn {_playoff_label(mine)} | Đối thủ {_playoff_label(opponent)}"
    return _signal(tone, text, "playoff_hot",
                   mine_abbr=mine_parts["abbr"], mine_record=mine_parts["record"],
                   mine_place=mine_parts["place"], mine_chance=mine_parts["chance"],
                   opponent_abbr=opponent_parts["abbr"], opponent_record=opponent_parts["record"],
                   opponent_place=opponent_parts["place"], opponent_chance=opponent_parts["chance"])


def _chance_state(probability) -> str | None:
    if pd.isna(probability):
        return None
    if probability >= .99:
        return "clinched"
    if probability <= .01:
        return "out"
    return "alive" if .05 <= probability <= .95 else None


def _motivation_signal(game_id: int, side: str, rows: dict, league: str | None):
    """NFL only: one team still fighting for the playoffs while the other is out or already in.
    (A college team out of the CFP still plays for a bowl, so its chance says little about motivation.)"""
    mine, opponent = rows.get((game_id, side)), rows.get((game_id, _OTHER[side]))
    if league != "nfl" or mine is None or opponent is None:
        return None
    chances = [pd.to_numeric(getattr(row, "playoff_prob", None), errors="coerce") for row in (mine, opponent)]
    states = [_chance_state(p) for p in chances]
    shown = {"mine_chance": f"{chances[0] * 100:.0f}%" if pd.notna(chances[0]) else "–",
             "opponent_chance": f"{chances[1] * 100:.0f}%" if pd.notna(chances[1]) else "–"}
    cases = {("alive", "out"): ("🟢", "motivation_mine", "ĐỘNG LỰC · Đội bạn còn đua playoff ({mine_chance}), đối thủ hết cơ hội"),
             ("out", "alive"): ("🔴", "motivation_opponent", "ĐỘNG LỰC · Đội bạn hết cơ hội playoff, đối thủ còn đua ({opponent_chance})"),
             ("clinched", "alive"): ("⚪", "motivation_mine_clinched", "ĐỘNG LỰC · Đội bạn gần chắc suất playoff, đối thủ còn đua ({opponent_chance})"),
             ("alive", "clinched"): ("⚪", "motivation_opponent_clinched", "ĐỘNG LỰC · Đội bạn còn đua playoff ({mine_chance}), đối thủ gần chắc suất")}
    case = cases.get(tuple(states))
    if not case:
        return None
    tone, kind, template = case
    return _signal(tone, template.format(**shown), kind, **shown)


def _revenge_signal(context, side: str):
    """The team that lost this season's last meeting between the two (both scores, that team's first)."""
    try:
        meeting = json.loads(getattr(context, "last_meeting", None) or "null")
        winner, date, score = meeting["winner"], meeting["date"], meeting["score"]
        high, low = (int(n) for n in str(score).split("-"))
        day = pd.Timestamp(date).strftime("%d/%m")
    except (TypeError, ValueError, KeyError, AttributeError):
        return None
    if winner not in _OTHER:
        return None
    args = {"date": day, "score": f"{low}-{high}"}
    if winner == side:
        return _signal("⚪", f"PHỤC THÙ · Đối thủ thua {low}-{high} ngày {day}", "revenge_opponent", **args)
    return _signal("⚪", f"PHỤC THÙ · Đội bạn thua {low}-{high} ngày {day}", "revenge_mine", **args)


def _prediction_signal(source: str, quote: dict):
    """Kalshi / Polymarket: each team's price (win chance) and the dollars traded on the winner market."""
    try:
        (away, home), volume = quote["sides"], float(quote.get("volume_usd") or 0)
        values = [f"{side['label']} {side['price_pct']:g}%" for side in (away, home)]
    except (TypeError, ValueError, KeyError):
        return None
    amount = f"${volume / 1e6:.2f}M" if volume >= 1e6 else f"${volume / 1e3:.0f}K" if volume >= 1e3 else f"${volume:.0f}"
    label = {"kalshi": "Kalshi", "polymarket": "Polymarket"}.get(source, source)
    text = f"{label} · {values[0]} | {values[1]} · {amount} giao dịch"
    return _signal("⚪", text, "prediction_market", source=label, away=values[0], home=values[1], volume=amount)


def _backup_args(backup: str) -> dict:
    """"Spencer Rattler thay Tyler Shough (Out)" -> replacement, starter and " (Out)" for the translated template."""
    replacement, _, rest = backup.partition(" thay ")
    starter, _, status = rest.partition(" (")
    return {"replacement": replacement, "starter": starter, "status": f" ({status}" if status else ""}


# Frozen before kickoff, keyed to the fixture so a later start never inherits these numbers.
# https://www.philadelphiaeagles.com/news/tanner-mckee-will-start-thursday-vs-texans-eagles-qb-jalen-hurts-joe-milton-cole-payton
# https://www.statmuse.com/nfl/ask/tanner-mckee-record-as-a-starter (starts only, through 2026-11-01)
# ATS: data/history/nfl_sides.csv, PHI weeks 6–8 (+3 vs CAR, +4.5 vs DAL, +5.5 at WAS).
_QB_STARTS = {
    (291053, "PHI"): dict(player="Tanner McKee", starter="Joe Milton III", career="1–4", season=2026,
                          record="0–3", ats="0–3", passing="72/114", yards=638, td=2, interceptions=2, sacks=10),
}


def _backup_signal(gid, team, backup, label, tone="⚪"):
    record = _QB_STARTS.get((gid, team))
    reported = isinstance(backup, str) and bool(backup)
    if record and (not reported or _backup_args(backup)["replacement"] == record["player"]):
        text = ("{team} · {player} đá chính thay {starter} · Thành tích khi đá chính ở mùa chính thức: "
                "sự nghiệp {career} · Mùa {season}: {record}, ATS {ats} · Chuyền {passing}, {yards} yd, "
                "{td} TD, {interceptions} INT · {sacks} lần bị sack")
        return _signal(tone, text.format(team=team, **record), "qb_start_record", team=team, **record)
    if reported:
        return _signal(tone, f"QB DỰ BỊ · {label}: {backup}", "backup_qb", label=label, **_backup_args(backup))
    return None


def _day_group(game, play) -> str | None:
    group = getattr(play, "day_group", None) if play is not None else None
    if group in ("T2-6", "T7-CN"):
        return group
    start = pd.to_datetime(getattr(game, "start_time", None), utc=True, errors="coerce")
    if pd.isna(start):
        return None
    return "T2-6" if start.tz_convert(TZ).dayofweek <= 4 else "T7-CN"


def _form_rate(history: pd.DataFrame | None, league: str, market: str, group: str,
               dim: str, bucket: str) -> tuple[float, int] | None:
    if history is None or history.empty:
        return None
    rows = history[(history["league"] == league) & (history["market"] == market)
                   & (history["day_group"] == group) & (history["dim"] == dim)
                   & (history["bucket"] == bucket)]
    if rows.empty:
        return None
    row = rows.iloc[0]
    rate = pd.to_numeric(row.get("win_pct"), errors="coerce")
    count = pd.to_numeric(row.get("n"), errors="coerce")
    return (float(rate), int(count)) if pd.notna(rate) and pd.notna(count) else None


def _expert_day_signals(experts: pd.DataFrame, game, play, market: str,
                        history: pd.DataFrame | None) -> list[tuple[str, str, str, dict]]:
    """Special form cues requested for weekdays and weekends.

    Mon–Fri: an expert currently losing more than three straight.
    Sat–Sun: an expert whose 30-day league record is at least +3 units.
    """
    group = _day_group(game, play)
    if experts.empty or group is None:
        return []
    league = str(getattr(game, "league", ""))
    found = []
    for e in experts.itertuples():
        name = str(getattr(e, "expert_name", "") or f"Expert {getattr(e, 'expert_id', '')}")
        if group == "T2-6" and getattr(e, "streak_type", None) == "cold" \
                and pd.to_numeric(getattr(e, "streak_value", None), errors="coerce") > 3:
            rate = _form_rate(history, league, market, group, "streak", "cold_long")
            stats = f" · lịch sử {rate[0] * 100:.1f}% (n={rate[1]})" if rate else ""
            tone = "🟢" if rate and rate[0] >= .5238 else "⚪"
            text = f"EXPERT THEO NGÀY · {name} đang thua {int(e.streak_value)} liên tiếp{stats}"
            found.append(_signal(tone, text, "expert_day_cold", name=name, streak=int(e.streak_value),
                                 rate=f"{rate[0] * 100:.1f}%" if rate else None,
                                 sample=rate[1] if rate else None))
        elif group == "T7-CN" and pd.to_numeric(getattr(e, "units_30", None), errors="coerce") >= FORM_UNITS:
            rate = _form_rate(history, league, market, group, "units_30", "hot")
            stats = f" · lịch sử {rate[0] * 100:.1f}% (n={rate[1]})" if rate else ""
            tone = "🟢" if rate and rate[0] >= .5238 else "⚪"
            units = f"{float(e.units_30):+.1f}u"
            text = f"EXPERT THEO NGÀY · {name} cuối tuần đang xanh {units}{stats}"
            found.append(_signal(tone, text, "expert_day_hot", name=name, units=units,
                                 rate=f"{rate[0] * 100:.1f}%" if rate else None,
                                 sample=rate[1] if rate else None))
    return found


def _green_consensus_signal(play, history: pd.DataFrame | None) -> tuple[str, str, str, dict] | None:
    """Highlight a profitable majority bucket only when this play follows that majority."""
    if play is None or history is None or history.empty or getattr(play, "method", None) != "follow":
        return None
    votes = pd.to_numeric(getattr(play, "votes", None), errors="coerce")
    total = pd.to_numeric(getattr(play, "total_votes", None), errors="coerce")
    if pd.isna(votes) or pd.isna(total) or total <= 0:
        return None
    bucket = bucket_of(100.0 * float(votes) / float(total))
    rows = history[(history["league"] == getattr(play, "league", None))
                   & (history["market"] == getattr(play, "market", None))
                   & (history["bucket"] == bucket)]
    if rows.empty:
        return None
    r = rows.iloc[0]
    roi = pd.to_numeric(r.get("roi"), errors="coerce")
    rate = pd.to_numeric(r.get("win_pct"), errors="coerce")
    wins, losses = int(r.get("wins") or 0), int(r.get("losses") or 0)
    if pd.isna(roi) or pd.isna(rate) or roi <= 0 or bool(r.get("low_sample", False)):
        return None
    label = bucket.replace("-", "–")
    text = (f"ĐÁM ĐÔNG ĐANG XANH · {label}% expert cùng phía · {wins}-{losses}"
            f" · Win {rate * 100:.1f}% · ROI {roi * 100:+.1f}%")
    return _signal("🟢", text, "green_consensus", bucket=label, wins=wins, losses=losses,
                   rate=f"{rate * 100:.1f}%", roi=f"{roi * 100:+.1f}%")


def _trend_radar_signal(play, radar: pd.DataFrame | None) -> tuple[str, str, str, dict] | None:
    """Explain the matching rolling seven-day method trend for a selected play."""
    if play is None or radar is None or radar.empty:
        return None
    rows = radar[(radar["league"] == getattr(play, "league", None))
                 & (radar["market"] == getattr(play, "market", None))
                 & (radar["day_group"] == getattr(play, "day_group", None))]
    method = getattr(play, "method", None)
    if method in ("follow", "fade") and "method" in rows:
        rows = rows[rows["method"] == method]
    if rows.empty:
        return None
    r = rows.iloc[0]
    raw_n = pd.to_numeric(r.get("current_n"), errors="coerce")
    n = int(raw_n) if pd.notna(raw_n) else 0
    if not n:
        return None
    wins = int(r.get("current_wins") or 0)
    losses = int(r.get("current_losses") or 0)
    pushes = int(r.get("current_pushes") or 0)
    roi = pd.to_numeric(r.get("current_roi"), errors="coerce")
    prior_roi = pd.to_numeric(r.get("prior_roi"), errors="coerce")
    delta = pd.to_numeric(r.get("delta_roi"), errors="coerce")
    trend = str(r.get("trend") or "")
    if trend == "up" and pd.notna(roi) and roi > 0:
        tone, verdict, verdict_code = "🟢", "đang tăng và có lời → hỗ trợ pick", "up_profit"
    elif trend == "down" and pd.notna(roi) and roi < 0:
        tone, verdict, verdict_code = "🔴", "đang giảm và đang lỗ → cảnh báo", "down_loss"
    elif trend == "new":
        tone, verdict, verdict_code = "⚪", "tín hiệu mới, chưa có 7 ngày trước để so", "new"
    elif trend == "up":
        tone, verdict, verdict_code = "⚪", "đang hồi phục nhưng ROI vẫn chưa dương", "recovering"
    elif trend == "down":
        tone, verdict, verdict_code = "⚪", "đang chậm lại nhưng ROI hiện tại vẫn còn dương", "slowing"
    else:
        tone, verdict, verdict_code = "⚪", "chưa thay đổi rõ", "flat"
    group = "Mon–Fri" if r.get("day_group") == "T2-6" else "Sat–Sun"
    push_text = f"-{pushes}" if pushes else ""
    before = f" · 7 ngày trước ROI {prior_roi * 100:+.1f}%" if pd.notna(prior_roi) else ""
    change = f" · đổi {delta * 100:+.1f} điểm ROI" if pd.notna(delta) else ""
    freshness = f" · đến {r.get('as_of')}" if r.get("as_of") else ""
    text = (f"TREND RADAR · {group} {wins}-{losses}{push_text} · ROI {roi * 100:+.1f}%"
            f"{before}{change}{freshness} · {verdict}")
    return _signal(tone, text, "trend_radar", group=group,
                   record=f"{wins}-{losses}{push_text}", roi=f"{roi * 100:+.1f}%",
                   prior_roi=f"{prior_roi * 100:+.1f}%" if pd.notna(prior_roi) else None,
                   delta=f"{delta * 100:+.1f}" if pd.notna(delta) else None,
                   as_of=str(r.get("as_of")) if r.get("as_of") else None, verdict=verdict_code)


def _public_board_text(quote):
    metrics = (("picks_pct", "lượt chọn"),) if quote["sample_type"] == "community" else (
        ("tickets_pct", "vé"), ("money_pct", "tiền"))
    sides = []
    for side in quote["sides"]:
        parts = [f"{side[key]:g}% {label}" for key, label in metrics if side.get(key) is not None]
        sides.append(" · ".join([side["label"], *parts]))
    warning = "⚠️ " if excluded_from_average(quote.get("split_source"), quote.get("market")) else ""
    return warning + quote["source_label"] + " · " + " | ".join(sides)


def signals(decisions: pd.DataFrame, games: pd.DataFrame, current: pd.DataFrame, opening: pd.DataFrame,
            context: pd.DataFrame, public: pd.DataFrame, expert_sides: pd.DataFrame,
            forecast: pd.DataFrame, method_plays: pd.DataFrame | None = None,
            history_plays: pd.DataFrame | None = None, playoff: pd.DataFrame | None = None,
            expert_form_history: pd.DataFrame | None = None,
            consensus_history: pd.DataFrame | None = None,
            trend_radar_history: pd.DataFrame | None = None,
            pick_totals: dict | None = None, player_rankings: dict | None = None,
            draftkings: dict | None = None, fliff: dict | None = None, yahoo: dict | None = None,
            public_boards: dict | None = None, prediction: dict | None = None) -> pd.DataFrame:
    if decisions is None or decisions.empty:
        return pd.DataFrame(columns=SIGNAL_COLS)
    g_by = {int(r.id): r for r in games.itertuples()} if len(games) else {}
    cur = {(int(r.game_id), r.market, r.side): r.line for r in current.itertuples()} if len(current) else {}
    opn = {(int(r.game_id), r.market, r.side): r.line for r in opening.itertuples()} if len(opening) else {}
    ctx = {int(r.game_id): r for r in context.itertuples()} if len(context) else {}
    pub = {(int(r.game_id), r.market, r.side): r for r in public.itertuples()} if len(public) else {}
    fc = {int(r.game_id): r for r in forecast.itertuples()} if forecast is not None and len(forecast) else {}
    method = {(int(r.game_id), r.market): r for r in method_plays.itertuples()} \
        if method_plays is not None and len(method_plays) else {}
    playoff_rows = {(int(r.game_id), r.side): r for r in playoff.itertuples()} \
        if playoff is not None and len(playoff) else {}
    rows = []
    for d in decisions.drop_duplicates(["game_id", "market"]).itertuples():
        gid, market, side = int(d.game_id), d.market, getattr(d, "bet_side", None)
        if market not in ("spread", "total", "ml") or side not in _OTHER:
            continue
        game = g_by.get(gid)
        out = []
        unit_signal = _pick_units_signal(gid, market, game, pick_totals or {})
        if unit_signal:
            out.append(unit_signal)
        player_items = (player_rankings or {}).get(gid, [])
        if player_items:
            out.append(_signal("⚪", "ESPN · Top 10 cầu thủ theo chỉ số mùa giải", "player_rankings", items=player_items))
        play = method.get((gid, market))
        action = getattr(d, "action", None)
        stake = getattr(play, "stake_u", 0) if action == "live_method" else getattr(d, "stake_u", 0)
        issued = action in {"mine", "bet", "live_method"} and pd.notna(stake) and stake > 0
        if issued:
            for source, kind, quotes in (("DraftKings", "draftkings_public", draftkings),
                                         ("Yahoo Sports", "yahoo_public", yahoo)):
                quote = (quotes or {}).get((gid, market))
                if quote:
                    details = " | ".join(f"{s['label']} · vé {s['tickets_pct']:g}% · tiền {s['money_pct']:g}%"
                                         for s in quote["sides"])
                    out.append(_signal("⚪", f"{source} · {details}", kind, **quote))
            for source_quotes in (public_boards or {}).values():
                quote = source_quotes.get((gid, market))
                if quote:
                    out.append(_signal("⚪", _public_board_text(quote), "public_split", **quote))
        if issued and market in ("spread", "ml"):
            for source, quotes in (prediction or {}).items():
                quote = quotes.get((gid, "ml"))
                market_signal = _prediction_signal(source, quote) if quote else None
                if market_signal:
                    out.append(market_signal)
        coins = (fliff or {}).get((gid, market))
        if issued and coins:
            details = " | ".join(f"{s['label']} · lượt chọn {s['picks_pct']}% · Fliff Coins {s['coins_pct']}%"
                                 for s in coins["sides"])
            out.append(_signal("⚪", f"Fliff · {details}", "fliff_public", **coins))
        consensus_signal = _green_consensus_signal(play, consensus_history)
        if consensus_signal:
            out.append(consensus_signal)
        radar_signal = _trend_radar_signal(play, trend_radar_history)
        if radar_signal:
            out.append(radar_signal)
        # 6. same situation over the season (user's method plays only): the cover forecast, shown first
        f = fc.get(gid)
        if market == "spread" and f is not None and _fc_side(f) == side:
            line = "" if f.line is None or pd.isna(f.line) else " " + _fmt(f.line)
            text = (f"Dự báo cover {f.pick}{line}: {f.p_win * 100:.0f}% ({int(f.basis_n)} kèo tương tự)"
                    " — chưa kiểm chứng")
            out.append(_signal("⚪", text, "cover_forecast", pick=str(f.pick), line=line,
                               chance=f"{f.p_win * 100:.0f}%", count=int(f.basis_n)))
        weekly = _weekly_pick_record(play, method_plays)
        if weekly:
            out.append(weekly)
        history = _history_pick_record(play, history_plays)
        if history:
            out.append(history)
        playoff_signal = _playoff_signal(gid, market, side, playoff_rows)
        if playoff_signal:
            out.append(playoff_signal)
        if market in ("spread", "ml"):
            motivation = _motivation_signal(gid, side, playoff_rows, getattr(game, "league", None))
            if motivation:
                out.append(motivation)
        # 1. line movement
        o, c = opn.get((gid, market, side)), cur.get((gid, market, side))
        if o is not None and c is not None and not pd.isna(o) and not pd.isna(c) and abs(c - o) >= 0.5:
            toward = (c < o) if market == "spread" else (c > o if side == "over" else c < o)
            opened = _fmt(o) if market == "spread" else _num(o)
            current_line = _fmt(c) if market == "spread" else _num(c)
            text = (f"Line {'chạy về phía bạn' if toward else 'chạy ngược bạn'}: mở {opened}"
                    f" → nay {current_line}")
            out.append(_signal("🟢" if toward else "🔴", text,
                               "line_move_toward" if toward else "line_move_away",
                               opened=opened, current=current_line))
        # 2. key numbers (NFL spread)
        if market == "spread" and game is not None and game.league == "nfl":
            k = _key_number(c)
            if k:
                out.append(k)
        # 4-5. rest and key players (team sides only)
        x = ctx.get(gid)
        if market in ("spread", "ml") and x is not None:
            mine, theirs = getattr(x, f"{side}_rest_days"), getattr(x, f"{_OTHER[side]}_rest_days")
            if mine is not None and theirs is not None and not pd.isna(mine) and not pd.isna(theirs):
                if mine >= 12 and theirs < 12:
                    text = f"Đội bạn sau tuần nghỉ ({mine:.0f} ngày, đối thủ {theirs:.0f})"
                    out.append(_signal("🟢", text, "rest_own_bye", own=f"{mine:.0f}", opponent=f"{theirs:.0f}"))
                elif theirs >= 12 and mine < 12:
                    text = f"Đối thủ sau tuần nghỉ ({theirs:.0f} ngày, đội bạn {mine:.0f})"
                    out.append(_signal("🔴", text, "rest_opponent_bye", own=f"{mine:.0f}", opponent=f"{theirs:.0f}"))
                elif mine - theirs >= 3:
                    text = f"Đội bạn nghỉ nhiều hơn: {mine:.0f} so với {theirs:.0f} ngày"
                    out.append(_signal("🟢", text, "rest_more", own=f"{mine:.0f}", opponent=f"{theirs:.0f}"))
                elif theirs - mine >= 3:
                    text = f"Đội bạn nghỉ ít hơn: {mine:.0f} so với {theirs:.0f} ngày"
                    out.append(_signal("🔴", text, "rest_less", own=f"{mine:.0f}", opponent=f"{theirs:.0f}"))
            revenge = _revenge_signal(x, side)
            if revenge:
                out.append(revenge)
            for who, tone_out in ((side, "🔴"), (_OTHER[side], "🟢")):
                qb = getattr(x, f"{who}_qb")
                backup = getattr(x, f"{who}_qb_backup", None)
                label = "đội bạn" if who == side else "đối thủ"
                item = _backup_signal(gid, getattr(game, f"{who}_abbr", None), backup, label, tone_out)
                if item:
                    out.append(item)
                    qb = None                                   # the backup line already names the injured starter
                if qb and not pd.isna(qb):
                    sure = any(s in qb for s in ("(Out)", "(Doubtful)"))
                    label = "QB chính đội bạn" if who == side else "QB chính đối thủ"
                    text = f"CẦU THỦ CHỦ CHỐT · {label}: {qb}"
                    out.append(_signal(tone_out if sure else "⚪", text, "key_player",
                                       label=label, detail=str(qb)))
                for injury in _key_injuries(getattr(x, f"{who}_key_injuries", None)):
                    sure = any(s in injury for s in (", Out)", ", Doubtful)"))
                    label = "đội bạn" if who == side else "đối thủ"
                    text = f"CẦU THỦ CHỦ CHỐT · {label}: {injury}"
                    out.append(_signal(tone_out if sure else "⚪", text, "key_player",
                                       label=label, detail=str(injury)))
        elif market == "total" and x is not None:
            for who in ("away", "home"):
                team = getattr(game, f"{who}_abbr", who.upper()) if game is not None else who.upper()
                qb = getattr(x, f"{who}_qb")
                backup = getattr(x, f"{who}_qb_backup", None)
                item = _backup_signal(gid, team, backup, str(team))
                if item:
                    out.append(item)
                    qb = None
                if qb and not pd.isna(qb):
                    text = f"CẦU THỦ CHỦ CHỐT · {team}: QB chính {qb}"
                    out.append(_signal("⚪", text, "key_player_team_qb", team=str(team), qb=str(qb)))
                for injury in _key_injuries(getattr(x, f"{who}_key_injuries", None)):
                    text = f"CẦU THỦ CHỦ CHỐT · {team}: {injury}"
                    out.append(_signal("⚪", text, "key_player", label=str(team), detail=str(injury)))
        # 3. experts on the same side
        es = expert_sides[(expert_sides["game_id"] == gid) & (expert_sides["market"] == market)] if len(expert_sides) else expert_sides
        if len(es):
            mine_e = es[es["side"] == side]
            out.extend(_expert_day_signals(mine_e, game, play, market,
                                           expert_form_history))
            hot = int((mine_e["units_30"] >= 3).sum())
            cold = int((mine_e["units_30"] <= -3).sum())
            if len(mine_e):
                text = f"Expert cùng bên bạn: {len(mine_e)} người · {hot} đang lời, {cold} đang lỗ (30 ngày)"
                out.append(_signal("⚪", text, "expert_same_side_form", count=len(mine_e), hot=hot, cold=cold))
        # 7. public tickets vs money
        p = pub.get((gid, market, side))
        if p is not None and not pd.isna(p.tickets_pct) and not pd.isna(p.money_pct):
            gap = p.money_pct - p.tickets_pct
            tone = "🟢" if gap >= 10 else "🔴" if gap <= -10 else "⚪"
            what = "tiền lớn nghiêng về bạn" if gap >= 10 else "tiền lớn ở bên kia" if gap <= -10 else "public"
            label = what[0].upper() + what[1:]
            text = f"{label}: vé {p.tickets_pct:g}% · tiền {p.money_pct:g}%"
            out.append(_signal(tone, text, "public_money", label=label,
                               tickets=f"{p.tickets_pct:g}%", money=f"{p.money_pct:g}%"))
        # 8. money over tickets across the sportsbook splits
        books = {"draftkings": (draftkings or {}).get((gid, market)), "yahoo": (yahoo or {}).get((gid, market)),
                 **{source: quotes.get((gid, market)) for source, quotes in (public_boards or {}).items()}}
        found = money_gap(market, books)
        heavy = crowd_heavy(market, books)
        if heavy:
            mine = heavy["side"] == side
            out.append(_crowd_heavy_signal("crowd_heavy_mine" if mine else "crowd_heavy_opponent",
                                           "Bên bạn " if mine else "Bên kia ", heavy))
        if found:
            mine = found["side"] == side
            out.append(_money_gap_signal("🟢" if mine else "🔴", "money_gap_mine" if mine else "money_gap_opponent",
                                         "Bên bạn " if mine else "Bên kia ", found))
        highlighted = {"key_player", "key_player_team_qb", "playoff_hot", "expert_day_cold",
                       "expert_day_hot", "green_consensus", "trend_radar", "backup_qb", "qb_start_record", "revenge_mine",
                       "revenge_opponent", "motivation_mine", "motivation_opponent", "motivation_mine_clinched",
                       "motivation_opponent_clinched", "money_gap_mine", "money_gap_opponent",
                       "crowd_heavy_mine", "crowd_heavy_opponent"}
        rows += [{"game_id": gid, "market": market, "side": side, "order": i, "tone": t, "text": s,
                  "signal_kind": kind,
                  "signal_args": json.dumps(args, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                  "highlight": kind in highlighted}
                 for i, (t, s, kind, args) in enumerate(out)]
    return pd.DataFrame(rows, columns=SIGNAL_COLS)


def expert_sides(picks: pd.DataFrame, forms: pd.DataFrame) -> pd.DataFrame:
    """Latest pre-game pick per expert x game x market with the expert's 30-day units when the pick was made."""
    cols = ["game_id", "market", "side", "expert_id", "expert_name", "units_30", "streak_type", "streak_value"]
    if picks.empty:
        return pd.DataFrame(columns=cols)
    p = picks.copy()
    if "start_time" in p and "created_at" in p:
        p = p[p["created_at"].astype(str) < p["start_time"].astype(str)]
    p = p.sort_values("created_at", kind="stable").drop_duplicates(["game_id", "market", "expert_id"], keep="last")
    form_by = forms.set_index("pick_id") if len(forms) else pd.DataFrame()
    key = "pick_id" if "pick_id" in p.columns else "id"
    p["units_30"] = [form_by.at[i, "units_30"] if i in form_by.index else None for i in p[key]]
    p["streak_type"] = [form_by.at[i, "streak_type"] if i in form_by.index else None for i in p[key]]
    p["streak_value"] = [form_by.at[i, "streak_value"] if i in form_by.index else None for i in p[key]]
    p["units_30"] = pd.to_numeric(p["units_30"], errors="coerce")
    if "expert_name" not in p:
        p["expert_name"] = ""
    return p.rename(columns={"pick_side": "side"})[cols]


def _money_split(market: str, quotes: dict | None) -> tuple[tuple, list, int] | None:
    """Average the latest real-money splits (sources with both a ticket and a money share; not Fliff coins,
    pick'em polls or prediction prices), one vote per independent feed: (side pair, [(tickets, money)] per side,
    labels, feed count)."""
    pair = ("over", "under") if market == "total" else ("away", "home")
    readings, first = {}, None
    for source, quote in (quotes or {}).items():
        if (not quote or excluded_from_average(source, market) or source == "fliff"
                or quote.get("sample_type") == "community"):
            continue
        sides = quote.get("sides") or []
        try:
            values = [(float(s["tickets_pct"]), float(s["money_pct"])) for s in sides]
        except (KeyError, TypeError, ValueError):
            continue
        if len(values) == 2 and not any(math.isnan(v) for pair_ in values for v in pair_):
            readings[source] = [v for pair_ in values for v in pair_]
            first = first or sides
    if not readings:
        return None
    numbers, feeds = feed_average(readings)
    average = [tuple(numbers[2 * i:2 * i + 2]) for i in (0, 1)]
    labels = [first[i].get("label") or pair[i].title() for i in (0, 1)]
    return pair, average, labels, feeds


def _half_up(value: float) -> int:
    """Whole percent as the chart in the browser rounds it (40.5 -> 41; Python's round gives 40)."""
    return math.floor(value + .5)


def _shown(average, i: int, k: int) -> int:
    """Side ``i``'s tickets (k=0) or money (k=1) share as the splits chart shows it: the first side rounds half up
    and the second is what is left of 100, so a 38.5/61.5 split reads 39/61 in the signal and in the chart."""
    if i == 1 and abs(average[0][k] + average[1][k] - 100) < .01:
        return 100 - _half_up(average[0][k])
    return _half_up(average[i][k])


def money_gap(market: str, quotes: dict | None) -> dict | None:
    """The side whose averaged money share beats its ticket share by ``MONEY_GAP`` points or more, else None."""
    split = _money_split(market, quotes)
    if not split:
        return None
    pair, average, labels, count = split
    i = max((0, 1), key=lambda k: average[k][1] - average[k][0])
    gap = average[i][1] - average[i][0]
    if gap < MONEY_GAP:
        return None
    # The gap shown is the difference of the two shares as shown ("vé 41% · tiền 58% (+17)", never +18).
    tickets, money = _shown(average, i, 0), _shown(average, i, 1)
    return {"side": pair[i], "label": labels[i], "tickets": tickets, "money": money, "gap": money - tickets,
            "sources": count}


def crowd_heavy(market: str, quotes: dict | None) -> dict | None:
    """The side holding at least ``CROWD_HEAVY``% of both tickets and money (averaged real-money splits).
    Spread and total only: a moneyline favourite carries 80-95% of both almost every game."""
    split = _money_split(market, quotes) if market in ("spread", "total") else None
    if not split:
        return None
    pair, average, labels, count = split
    for i in (0, 1):
        if average[i][0] >= CROWD_HEAVY and average[i][1] >= CROWD_HEAVY:
            return {"side": pair[i], "label": labels[i], "tickets": _shown(average, i, 0),
                    "money": _shown(average, i, 1), "sources": count}
    return None


def _crowd_heavy_signal(kind: str, prefix: str, found: dict, **extra):
    text = (f"🔥 ĐÔNG ÁP ĐẢO · {prefix}{found['label']}: vé {found['tickets']}% · tiền {found['money']}% "
            f"· {found['sources']} nguồn")
    return _signal("⚪", text, kind, team=found["label"], tickets=f"{found['tickets']}%",
                   money=f"{found['money']}%", sources=found["sources"], **extra)


def _money_gap_signal(tone: str, kind: str, prefix: str, found: dict, **extra):
    text = (f"💰 TIỀN > VÉ · {prefix}{found['label']}: vé {found['tickets']}% · tiền {found['money']}% "
            f"(+{found['gap']}) · {found['sources']} nguồn")
    return _signal(tone, text, kind, team=found["label"], tickets=f"{found['tickets']}%",
                   money=f"{found['money']}%", gap=f"+{found['gap']}", sources=found["sources"], **extra)


def sharp_gap(market: str, sharp: dict | None, prices: dict) -> dict | None:
    """Pinnacle's line against DraftKings' (ESPN) for the away side / Over, when they differ by 0.5+ points.
    ``best`` is the side DraftKings prices better than the sharp book."""
    side = "away" if market == "spread" else "over"
    pin = ((sharp or {}).get(market) or {}).get(side) or {}
    dk = next((row for row in prices.get(market) or [] if row.get("side") == side), None) or {}
    a, b = pin.get("line"), dk.get("line")
    if a is None or b is None or pd.isna(a) or pd.isna(b) or abs(a - b) < .5:
        return None
    if market == "spread":
        best = ("away", b) if b > a else ("home", -b)
    else:
        best = ("under", b) if b > a else ("over", b)
    return {"pin": float(a), "dk": float(b), "best_side": best[0], "best_line": float(best[1]),
            "odds": pin.get("odds")}


def game_signals(game: dict, context: dict, prices: dict, playoff: list[dict], prediction: dict,
                 splits: dict | None = None, sharp: dict | None = None) -> list[dict]:
    """Neutral signals for one scheduled game, named by team, for the schedule card (no bet side needed):
    line moves, Kalshi / Polymarket, money over tickets, backup QB, last meeting, NFL playoff stakes and a
    rest gap. ``splits`` maps a market to its latest pregame reading per split source."""
    abbr = {side: str(game.get(f"{side}_abbr") or side.upper()) for side in ("away", "home")}
    out = []
    for market in ("spread", "total"):
        line = next((row for row in prices.get(market) or [] if row.get("side") in ("away", "over")), None)
        opened, now = (line or {}).get("open_line"), (line or {}).get("line")
        if opened is None or now is None or pd.isna(opened) or pd.isna(now) or abs(now - opened) < .5:
            continue
        team = abbr["away"] if market == "spread" else ""
        show = _fmt if market == "spread" else _num
        text = f"{market.title()}: {team + ' ' if team else ''}{show(opened)} → {show(now)}"
        out.append(_signal("⚪", text, "game_line_move", market=market.title(), team=team,
                           opened=show(opened), now=show(now)))
    for market in ("spread", "total"):
        gap = sharp_gap(market, sharp, prices)
        if not gap:
            continue
        show = _fmt if market == "spread" else _num
        team = abbr["away"] + " " if market == "spread" else ""
        best = (abbr[gap["best_side"]] if market == "spread" else gap["best_side"].title()) + " " + show(gap["best_line"])
        text = f"📌 PINNACLE · {market.title()} {team}{show(gap['pin'])} · DK {show(gap['dk'])} · DK tốt hơn: {best}"
        out.append(_signal("⚪", text, "game_sharp_line", market=market.title(), team=team,
                           pin=show(gap["pin"]), dk=show(gap["dk"]), best=best))
    for source, quote in sorted((prediction or {}).items()):
        item = _prediction_signal(source, quote)
        if item:
            out.append(item)
    for market, name in _MARKET_NAME.items():
        found = money_gap(market, (splits or {}).get(market))
        if found:
            out.append(_money_gap_signal("⚪", "game_money_gap", f"{name} ", found, market=name))
        heavy = crowd_heavy(market, (splits or {}).get(market))
        if heavy:
            out.append(_crowd_heavy_signal("game_crowd_heavy", f"{name} ", heavy, market=name))
    for side in ("away", "home"):
        backup = context.get(f"{side}_qb_backup")
        item = _backup_signal(game.get("game_id"), abbr[side], backup, abbr[side])
        if item:
            out.append(item)
    try:
        meeting = json.loads(context.get("last_meeting") or "null") if isinstance(context.get("last_meeting"), str) \
            else context.get("last_meeting")
        high, low = (int(n) for n in str(meeting["score"]).split("-"))
        loser = abbr[_OTHER[meeting["winner"]]]
        day = pd.Timestamp(meeting["date"]).strftime("%d/%m")
        out.append(_signal("⚪", f"PHỤC THÙ · {loser} thua {low}-{high} ngày {day}", "game_revenge",
                           team=loser, score=f"{low}-{high}", date=day))
    except (TypeError, ValueError, KeyError, AttributeError):
        pass
    if game.get("league") == "nfl":
        chance = {r.get("side"): pd.to_numeric(r.get("playoff_prob"), errors="coerce") for r in playoff or []}
        states = {side: _chance_state(chance.get(side)) for side in ("away", "home")}
        for side in ("away", "home"):
            other = _OTHER[side]
            if states[side] == "alive" and states[other] in ("out", "clinched"):
                kind = "game_motivation_" + states[other]
                rest = "hết cơ hội" if states[other] == "out" else "gần chắc suất"
                pct = f"{chance[side] * 100:.0f}%"
                out.append(_signal("⚪", f"ĐỘNG LỰC · {abbr[side]} còn đua playoff ({pct}), {abbr[other]} {rest}",
                                   kind, team=abbr[side], chance=pct, other=abbr[other]))
    rest = {side: pd.to_numeric(context.get(f"{side}_rest_days"), errors="coerce") for side in ("away", "home")}
    if all(pd.notna(v) for v in rest.values()) and abs(rest["away"] - rest["home"]) >= 3:
        days = {side: f"{rest[side]:.0f}" for side in rest}
        out.append(_signal("⚪", f"Nghỉ: {abbr['away']} {days['away']} · {abbr['home']} {days['home']} ngày",
                           "game_rest", away=abbr["away"], away_days=days["away"], home=abbr["home"],
                           home_days=days["home"]))
    keep = {"qb_start_record", "backup_qb", "game_revenge", "game_motivation_out", "game_motivation_clinched", "game_money_gap",
            "game_crowd_heavy", "game_sharp_line"}
    return [{"tone": tone, "text": text, "signal_kind": kind, "highlight": kind in keep,
             "signal_args": json.dumps(args, ensure_ascii=False, sort_keys=True, separators=(",", ":"))}
            for tone, text, kind, args in out]
