"""Win %, ROI and confidence intervals shared by every analysis table."""

import math
from collections.abc import Sequence

from actions_tracker.config import DEFAULT_ODDS, MIN_SAMPLE


def american_profit(odds: int | None) -> float:
    """Profit of a 1-unit winning bet at American odds; missing odds count as -110."""
    if odds is None or odds == 0 or (isinstance(odds, float) and math.isnan(odds)):
        odds = DEFAULT_ODDS
    return odds / 100 if odds > 0 else 100 / abs(odds)


def wilson_ci(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = wins / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (centre - half, centre + half)


SUMMARY_KEYS = ["n", "wins", "losses", "pushes", "win_pct", "ci_low", "ci_high", "units", "roi", "low_sample"]


def with_all(df, cols: list[str]):
    """Stack copies of df where each subset of `cols` is replaced by "ALL" (for overall rows)."""
    import itertools

    import pandas as pd

    parts = []
    for mask in itertools.product([False, True], repeat=len(cols)):
        part = df.copy()
        for col, all_ in zip(cols, mask):
            if all_:
                part[col] = "ALL"
        parts.append(part)
    return pd.concat(parts, ignore_index=True) if parts else df


def summarize(results: Sequence[str], odds: Sequence[int | None], stakes: Sequence[float] | None = None) -> dict:
    """Win/loss counts plus profit on the supplied risk per play (1u each when stakes are omitted)."""
    wins = losses = pushes = 0
    units = risked = 0.0
    sizes = stakes if stakes is not None else [1.0] * len(results)
    for result, o, raw_stake in zip(results, odds, sizes):
        try:
            stake = float(raw_stake)
        except (TypeError, ValueError):
            stake = 1.0
        if not math.isfinite(stake) or stake <= 0:
            stake = 1.0
        if result == "win":
            wins += 1
            units += american_profit(o) * stake
            risked += stake
        elif result == "loss":
            losses += 1
            units -= stake
            risked += stake
        elif result == "push":
            pushes += 1
    n = wins + losses
    lo, hi = wilson_ci(wins, n)
    return {
        "n": n,
        "wins": wins,
        "losses": losses,
        "pushes": pushes,
        "win_pct": wins / n if n else math.nan,
        "ci_low": lo,
        "ci_high": hi,
        "units": units,
        "roi": units / risked if risked else math.nan,
        "low_sample": n < MIN_SAMPLE,
    }
