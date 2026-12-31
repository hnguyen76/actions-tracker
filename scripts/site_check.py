"""Hourly check of the live site: is it fresh, are its results right, does every tab open cleanly.

    git fetch origin main && python scripts/site_check.py            # everything
    python scripts/site_check.py --no-browser                        # data only

Read-only: downloads the live snapshot, re-grades every settled play from the final scores in
``origin/main:data/actions.db`` with its own arithmetic (nothing imported from ``actions_tracker``), then runs
``site_check.cjs`` over every tab. Prints one line per problem; exit code 1 when there is any, 2 when the check
itself could not run.
"""

import argparse
import collections
import datetime as dt
import json
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo

SITE = "https://trapradar.pages.dev"
ROOT = pathlib.Path(__file__).resolve().parents[1]
ET = ZoneInfo("America/New_York")
SETTLED = ("win", "loss", "push")
MAX_AGE_MIN = 45            # the phone collects every 15 minutes from 11:00 to 23:00 ET
MAX_DB_MIB = 90             # GitHub refuses a file of 100 MiB: the phone could no longer push its data
problems: list[str] = []


def problem(area: str, *what) -> None:
    problems.append(f"{area}: " + " | ".join(str(x) for x in what))


def fetch(path: str) -> bytes:
    # curl: the host answers 403 to urllib's default client name
    return subprocess.run(["curl", "-sS", "--fail", "--compressed", "-m", "60", "--retry", "3", f"{SITE}/{path}"],
                          check=True, capture_output=True).stdout


def grade(market: str, side: str, line, away: float, home: float) -> str:
    if market == "total":
        d = away + home - line if side == "over" else line - away - home
    else:
        d = (away - home if side == "away" else home - away) + (0 if market == "ml" else line)
    return "win" if d > 0 else "loss" if d < 0 else "push"


def grade_1x2(side: str, away: float, home: float) -> str:
    return "win" if side == ("home" if home > away else "away" if away > home else "draw") else "loss"


def tally(rows, key="result"):
    n = collections.Counter(r.get(key) for r in rows)
    return n["win"], n["loss"], n["push"]


def check_fresh(version: dict, now: dt.datetime) -> None:
    age = (now - dt.datetime.fromisoformat(version["generated_at"].replace("Z", "+00:00"))).total_seconds() / 60
    print(f"site {version['site_version']} · data {age:.0f} min old")
    local = now.astimezone(ET)
    if local.hour * 60 + local.minute >= 11 * 60 + MAX_AGE_MIN and local.hour < 23 and age > MAX_AGE_MIN:
        problem("fresh", f"data is {age:.0f} minutes old (phone or publishing stopped?)")


def check_data(t: dict, conn: sqlite3.Connection) -> None:
    games = {r["id"]: r for r in conn.execute("SELECT id, away_score, home_score FROM games WHERE status = 'complete' "
                                              "AND home_score IS NOT NULL AND away_score IS NOT NULL")}
    close = {(r["game_id"], r["market"], r["side"]): r["line"] for r in conn.execute("SELECT * FROM closing_lines")}

    def compare(area, r, market, side, line, away, home, site):
        counts[area] += 1
        mine = grade(market, side, line, away, home)
        if mine != site:
            problem(area, r.get("et_date"), r.get("match"), market, side, line, f"{away}-{home}", f"site {site}", f"check {mine}")

    counts = collections.Counter()
    for area, market in (("Decision_Method", None), ("My_Method", "spread"), ("Rule_Plays", None)):
        for r in t[area]:
            site, g, m = r.get("corrected_result") or r["result"], games.get(r["game_id"]), market or r["market"]
            if site in SETTLED and g and (m == "ml" or r["line"] is not None):
                compare(area, r, m, r["bet_side"], r["line"], g["away_score"], g["home_score"], site)
    live = [r for r in t["Past_Plays"] if r["source"] == "live"]
    for r in live:
        g, line = games.get(r["game_id"]), close.get((r["game_id"], r["market"], r["side"]))
        if r["side_result"] in SETTLED and g and (r["market"] == "ml" or (line is not None and r["line_source"] != "median_expert_line")):
            compare("Past_Plays", r, r["market"], r["side"], line, g["away_score"], g["home_score"], r["side_result"])
    for r in t["Second_Half_Plays"]:
        if r["result"] in SETTLED and r["score_2h"]:
            away, home = (int(x) for x in r["score_2h"].split("-"))
            compare("Second_Half_Plays", r, r["market"], r["pick_side"], r["line"], away, home, r["result"])
    for r in t["Soccer_Results"]:
        for m in ("ml", "spread", "total"):
            b = r.get(m)
            if b and b.get("result") in SETTLED:
                if m != "ml":
                    compare("Soccer_Results", r, m, b["side"], b["line"], r["away_90"], r["home_90"], b["result"])
                elif grade_1x2(b["side"], r["away_90"], r["home_90"]) != b["result"]:
                    problem("Soccer_Results", r["et_date"], r["away_abbr"], r["home_abbr"], b)

    # The summaries must add up to the plays they summarise.
    for s in t["Rule_Summary"]:
        got = tally(r for r in t["Rule_Plays"] if r["rule_id"] == s["rule_id"])
        if got != (s["wins"], s["losses"], s["pushes"]):
            problem("Rule_Summary", s["rule_id"], (s["wins"], s["losses"], s["pushes"]), got)
    for s in t["My_Method_Summary"]:
        # by day group: a few early weekend rows were "follow" and count in the weekend row all the same
        got = tally(r for r in t["My_Method"] if s["league"] in ("ALL", r["league"]) and s["day_group"] in ("ALL", r["day_group"]))
        if got != (s["wins"], s["losses"], s["pushes"]):
            problem("My_Method_Summary", s["league"], s["day_group"], s["method"], (s["wins"], s["losses"], s["pushes"]), got)
    for s in t["Consensus"]:
        got = tally((r for r in live if s["league"] in ("ALL", r["league"]) and s["market"] in ("ALL", r["market"])
                     and s["bucket"] in ("ALL", r["bucket"])), "side_result")
        if got != (s["wins"], s["losses"], s["pushes"]):
            problem("Consensus", s["league"], s["market"], s["bucket"], (s["wins"], s["losses"], s["pushes"]), got)
    for s in t["Method_Equity_Summary"][:1]:
        got, units = tally(t["Method_Equity"]), sum(r["play_units"] for r in t["Method_Equity"])
        if got != (s["wins"], s["losses"], s["pushes"]) or abs(units - s["units"]) > 1e-6:
            problem("Method_Equity_Summary", (s["wins"], s["losses"], s["pushes"], s["units"]), got, units)
    print("re-graded " + " · ".join(f"{k} {n}" for k, n in counts.items()))
    if not counts:
        problem("data", "nothing was re-graded")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    # the browser part is the slow one: it runs while the data is checked
    browser = None if args.no_browser else subprocess.Popen(["node", str(ROOT / "scripts/site_check.cjs"), SITE],
                                                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    failed = False
    try:
        check_fresh(json.loads(fetch("data-version.json")), dt.datetime.now(dt.timezone.utc))
        tables = json.loads(fetch("snapshot-data.json"))["tables"]
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "actions.db"
            with path.open("wb") as f:
                subprocess.run(["git", "show", "origin/main:data/actions.db"], cwd=ROOT, check=True, stdout=f)
            size = path.stat().st_size / 2**20
            print(f"database {size:.0f} MiB")
            if size > MAX_DB_MIB:
                problem("size", f"data/actions.db is {size:.0f} MiB, GitHub refuses 100 (is db_cleanup.nightly running?)")
            conn = sqlite3.connect(path)
            conn.row_factory = sqlite3.Row
            check_data(tables, conn)
            conn.close()
    except (subprocess.CalledProcessError, ValueError, KeyError, sqlite3.Error) as e:
        detail = (getattr(e, "stderr", None) or b"").decode(errors="replace").strip()
        print(f"CHECK FAILED TO RUN: data: {e!r} {detail}")
        failed = True
    if browser:
        out, err = browser.communicate()
        lines = out.splitlines()
        problems.extend(x[8:] for x in lines if x.startswith("PROBLEM "))
        print("\n".join(x for x in lines if not x.startswith("PROBLEM ")))
        if browser.returncode:
            print(f"CHECK FAILED TO RUN: browser: {err.strip()[-600:]}")
            failed = True
    print(f"\n{len(problems)} problem(s)")
    for x in problems[:60]:
        print(" -", x[:400])
    return 2 if failed else 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
