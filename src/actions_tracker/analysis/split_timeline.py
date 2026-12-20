"""Pre-kickoff public observations and out-of-sample closing-market estimates."""

from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import isfinite

import numpy as np
import pandas as pd

from actions_tracker.analysis.draftkings import latest_market_splits
from actions_tracker.analysis.fliff import latest_fliff_splits
from actions_tracker.config import KICKOFF_SPLIT_MINUTES
from actions_tracker.prediction_markets import SOURCES as PREDICTION_SOURCES, latest_prediction_splits

HORIZONS = (60, 30, 15)
MIN_TRAIN = 12
MIN_VALIDATION = 8
PERCENT_METRICS = {"tickets_pct", "money_pct", "implied_pct"}


def _stamp(value):
    try:
        return datetime.fromisoformat(value).astimezone(timezone.utc) if value else None
    except (ValueError, TypeError):
        return None


def _number(value):
    return isinstance(value, (int, float)) and isfinite(value)


def _american_probability(odds):
    if not _number(odds) or abs(odds) < 100:
        return None
    return 100 * (100 if odds > 0 else -odds) / (100 + abs(odds))


def _observations(archives, now):
    grouped = defaultdict(list)
    for source, rows in archives.items():
        for row in rows:
            start = _stamp(row.get("start_time"))
            first = _stamp(row.get("captured_at") or row.get("source_updated_at"))
            if first is None or start is None or not first < start or first > now:
                continue
            last = _stamp(row.get("last_captured_at")) if not row.get("published_at") else None
            key = (row["league"], row["game_id"], row["market"], source, start)
            grouped[key, first].append(row)
            if last and first < last <= now and last < start:
                grouped[key, last].append(row)
    series = defaultdict(dict)
    for (key, stamp), rows in grouped.items():
        league, gid, market, source, _ = key
        # Use the same side pairing as the current chart, with timestamps bounded to
        # this observation rather than the eventual end of an unchanged run.
        instant = stamp.isoformat()
        normalized = [dict(r, captured_at=instant, source_updated_at=instant, last_captured_at=None,
                           last_source_updated_at=None, last_published_at=None) for r in rows]
        reducer = (latest_fliff_splits if source == "fliff" else
                   latest_prediction_splits if source in PREDICTION_SOURCES else latest_market_splits)
        quote = reducer(normalized).get((gid, market))
        if not quote:
            continue
        order = ("over", "under") if market == "total" else ("away", "home")
        keys = ("label", "line", "tickets_pct", "money_pct", "tickets_derived", "money_derived",
                "picks_pct", "coins_pct", "pick_count", "price_pct")
        quote["sides"] = [{k: s[k] for k in keys if k in s and s[k] is not None} for s in quote["sides"]]
        for role, side in zip(order, quote["sides"]):
            odds = next((r.get("odds") for r in reversed(rows) if r["side"] == role), None)
            if _number(odds) and abs(odds) >= 100:
                side["odds"] = odds
        # Export only public market values and their attribution.
        series[key][stamp] = {k: quote[k] for k in ("sides", "source_label", "source_url", "provider",
                                                    "sample_type", "time_basis", "volume_usd") if k in quote}
    return {key: (sorted(rows), rows) for key, rows in series.items()}


def _latest(series, at, tolerance=None):
    times, rows = series
    i = bisect_right(times, at) - 1
    if i < 0 or (tolerance and at - times[i] > tolerance):
        return None
    return rows[times[i]]


def _value(quote, metric):
    if not quote:
        return None
    side = quote["sides"][0]
    if metric == "implied_pct":
        return _american_probability(side.get("odds"))
    v = side.get(metric)
    if not _number(v) or (metric in PERCENT_METRICS and not 0 <= v <= 100):
        return None
    return v


def _inputs(series, at, target, other):
    latest = _latest(series, at, timedelta(minutes=20))
    earlier = _latest(series, at - timedelta(hours=1), timedelta(minutes=30))
    current, previous = _value(latest, target), _value(earlier, target)
    linked, prior_linked = _value(latest, other), _value(earlier, other)
    if None in (current, previous, linked, prior_linked):
        return None
    return current, [1, current - previous, linked - prior_linked]


def _estimate(samples, as_of, current, features, metric):
    eligible = sorted((sample for sample in samples if sample[0] < as_of), key=lambda sample: sample[0])
    if len(eligible) < MIN_TRAIN + MIN_VALIDATION:
        return None
    split = max(MIN_TRAIN, int(len(eligible) * .6))
    validation = eligible[split:]
    # A training label must already exist when the first validation prediction is made.
    train = [r for r in eligible[:split] if r[0] < min(v[1] for v in validation)]
    if len(train) < MIN_TRAIN or len(validation) < MIN_VALIDATION:
        return None
    matrix = np.asarray([r[2] for r in train])
    target = np.asarray([r[3] for r in train])
    coefficients = np.linalg.lstsq(matrix, target, rcond=None)[0]
    errors = np.asarray([r[3] - np.dot(r[2], coefficients) for r in validation])
    mae = float(np.abs(errors).mean())
    baseline = float(np.mean([abs(r[3]) for r in validation]))
    if mae >= baseline:
        return None
    middle = current + float(np.dot(features, coefficients))
    low, high = np.quantile(errors, [.1, .9]) + middle
    bounds = [min(low, middle), middle, max(high, middle)]
    if metric in PERCENT_METRICS:
        bounds = np.clip(bounds, 0, 100)
    return {"low": round(float(bounds[0]), 2), "value": round(float(bounds[1]), 2),
            "high": round(float(bounds[2]), 2), "current": round(current, 2),
            "n": len(validation), "mae": round(mae, 3), "baseline_mae": round(baseline, 3)}


def split_timeline(fixtures, archives, as_of):
    """Draw hourly readings for today's fixtures and estimate the final pregame reading."""
    if not fixtures or not (now := _stamp(as_of)):
        return pd.DataFrame()
    games = {(g["league"], alias): g for g in fixtures for alias in (g.get("schedule_id"), g["game_id"]) if alias}
    series = _observations(archives, now)
    samples = defaultdict(dict)
    current_keys = []
    for (league, gid, market, source, start), readings in series.items():
        if (league, gid) in games:
            current_keys.append(((league, gid, market, source, start), readings))
        if start >= now or source == "sbd":
            continue
        close = _latest(readings, start - timedelta(microseconds=1), timedelta(minutes=15))
        if not close:
            continue
        line = "implied_pct" if market == "ml" else "line"
        for target, other in ((line, "money_pct"), ("tickets_pct", line), ("money_pct", line)):
            final = _value(close, target)
            if final is None:
                continue
            for horizon in HORIZONS:
                mark = start - timedelta(minutes=horizon)
                baseline = _inputs(readings, mark, target, other)
                if baseline:
                    value, features = baseline
                    key = league, market, source, horizon, target
                    samples[key][gid] = start, mark, features, final - value

    output = defaultdict(dict)
    for (league, gid, market, source, start), readings in current_keys:
        fixture = games[league, gid]
        if _stamp(fixture["start_time"]) != start:
            continue
        canonical = fixture["game_id"]
        board = output[canonical].setdefault(market, {"history": {}, "forecasts": {}})
        latest_at = min(now, start - timedelta(microseconds=1))
        first_hour = max(readings[0][0], latest_at - timedelta(hours=24))
        hour = first_hour.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        points = []
        while hour <= latest_at:
            i = bisect_right(readings[0], hour) - 1
            if i >= 0:
                stamp = readings[0][i]
                quote = readings[1][stamp]
                points.append([hour.isoformat(), dict(quote, captured_at=stamp.isoformat())])
            hour += timedelta(hours=1)
        # Keep the first observation available even before a whole hour has elapsed.
        first = readings[0][0]
        if first == first_hour:
            points.insert(0, [first.isoformat(), dict(readings[1][first], captured_at=first.isoformat())])
        # Keep the real observation times after T−10 instead of waiting for another hourly tick.
        last_start = start - timedelta(minutes=KICKOFF_SPLIT_MINUTES)
        final_times = [stamp for stamp in readings[0] if last_start <= stamp <= latest_at]
        if final_times:
            points = [point for point in points if _stamp(point[0]) < last_start]
            points.extend([stamp.isoformat(), dict(readings[1][stamp], captured_at=stamp.isoformat())] for stamp in final_times)
        if points:
            board["history"][source] = points
        line = "implied_pct" if market == "ml" else "line"
        for horizon in HORIZONS:
            mark = start - timedelta(minutes=horizon)
            if mark > now:
                continue
            for target, other in ((line, "money_pct"), ("tickets_pct", line), ("money_pct", line)):
                baseline = _inputs(readings, mark, target, other)
                if not baseline:
                    continue
                value, features = baseline
                prior = samples[league, market, source, horizon, target]
                model = _estimate(prior.values(), mark, value, features, target)
                if model:
                    board["forecasts"].setdefault(horizon, {}).setdefault(source, {})[target] = model
    return pd.DataFrame([{"game_id": gid, "markets": markets} for gid, markets in output.items()])
