"""Open the built dashboard in Chromium and fail on any JavaScript error.

A card that throws stops everything its tab draws after it: on 28/11 the prime games card called a helper that only
existed inside another function, so the whole "Kèo sắp tới" board stayed empty whenever a prime game was coming.
Skipped where Node.js with Playwright (and its Chromium) is not installed."""

import json
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from actions_tracker.build_site import build_site

SCRIPT = r"""
const { chromium } = require('playwright');
const http = require('http'), fs = require('fs'), path = require('path');
const root = process.argv[1];
let srv, browser;
(async () => {
  srv = http.createServer((q, s) => {
    const p = path.join(root, decodeURIComponent(q.url.split('?')[0]).replace(/\/$/, '/index.html'));
    if (!fs.existsSync(p)) { s.writeHead(404); return s.end(); }
    s.end(fs.readFileSync(p));
  }).listen(0);
  browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 390, height: 900 }, timezoneId: 'America/New_York' });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());       // offline: no CDN, no ESPN
  await page.goto(`http://127.0.0.1:${srv.address().port}/index.html`);
  await page.waitForTimeout(800);
  const out = await page.evaluate(() => ({
    prime: !document.getElementById('prime-games-card').hidden,
    upcoming: document.getElementById('upcoming-table').textContent,   // drawn, in a closed fold
  }));
  // Chart.js comes from a CDN the test blocks: only errors of the page's own code count
  console.log(JSON.stringify({ ...out, errors: errors.filter((e) => !/Chart is not defined/.test(e)) }));
})().catch((e) => { console.log(JSON.stringify({ launch: String(e) })); }).finally(async () => {
  if (browser) await browser.close();
  if (srv) await new Promise((resolve) => srv.close(resolve));
});
"""


def _node_playwright() -> bool:
    if not shutil.which("node"):
        return False
    return subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _node_playwright(), reason="needs Node.js with Playwright")
def test_upcoming_tab_draws_with_a_prime_game_and_no_script_error(tmp_path):
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
    row = {"game_id": 1, "league": "nba", "market": "spread", "start_time": f"{tomorrow}T01:30:00.000Z",   # 20:30 ET
           "status": None, "home_abbr": "CHI", "away_abbr": "IND", "side": "home", "votes": 3, "total_votes": 4,
           "majority_pct": 75.0, "bucket": "75-90", "side_result": None, "side_odds": -110.0, "opp_odds": -110.0,
           "line_source": "odds_api_close", "hist_win_pct": None, "hist_n": 0, "day_group": "T2-6",
           "season_win_pct": None, "season_n": 0, "season_pushes": 0}
    build_site({"Upcoming": pd.DataFrame([row])}, [], tmp_path / "site", None, f"{tomorrow}T00:00:00.000Z")
    run = subprocess.run(["node", "-e", SCRIPT, str(tmp_path / "site")], capture_output=True, text=True, timeout=120)
    result = json.loads(run.stdout.strip().splitlines()[-1])
    if "launch" in result:
        pytest.skip(f"Chromium not available: {result['launch'][:120]}")
    assert result["errors"] == []
    assert result["prime"] and "IND" in result["upcoming"] and "CHI" in result["upcoming"]


@pytest.mark.skipif(not _node_playwright(), reason="needs Node.js with Playwright")
def test_standings_keep_wide_nfl_tables_inside_the_viewport(tmp_path):
    teams = [
        {"team": name, "conference": conference, "division": conference + " West",
         "seed": 1, "projected_seed": 1, "record": "11-2", "playoff_prob": .98, "picture": "division"}
        for conference, name in (("AFC", "Los Angeles Chargers"),
                                       ("NFC", "San Francisco 49ers"))
    ]
    build_site({"NFL_Playoff": pd.DataFrame(teams)}, [], tmp_path / "site", None,
               datetime.now(timezone.utc).isoformat())
    script = SCRIPT.replace("width: 390", "width: 1024")
    a = script.index("  const out = await page.evaluate")
    b = script.index("  console.log(JSON.stringify", a)
    script = script[:a] + r"""
  await page.locator('[data-tab="playoff"]').first().evaluate(tab => tab.click());
  const out = await page.evaluate(() => {
    const tab = document.getElementById('tab-playoff');
    for (const details of tab.querySelectorAll('details')) details.open = true;
    const nfc = document.getElementById('nfl-playoff-nfc');
    return {
      team: nfc.textContent.includes('San Francisco 49ers'),
      contained: document.documentElement.scrollWidth <= innerWidth
        && nfc.getBoundingClientRect().right <= tab.getBoundingClientRect().right,
    };
  });
""" + script[b:]
    run = subprocess.run(["node", "-e", script, str(tmp_path / "site")], capture_output=True, text=True, timeout=120)
    result = json.loads(run.stdout.strip().splitlines()[-1])
    if "launch" in result:
        pytest.fail(result["launch"])
    assert result["team"] and result["contained"]
    assert result["errors"] == []
