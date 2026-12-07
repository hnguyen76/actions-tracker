from datetime import datetime, timedelta

import pytest

from actions_tracker.splits_covers import URLS, fetch_splits

NOW = "2026-12-07T23:00:00+00:00"
GAME = {"id": 291021, "away_abbr": "DAL", "home_abbr": "SEA", "start_time": "2026-12-08T01:15:00+00:00"}


def page(market):
    heading = "Sides" if market == "spread" else "Total"
    consensus, lines, counts = ("43%<br>57%", "+5.5<br>-5.5", "515<br>677") if market == "spread" else (
        "66 % Over<br>34 % Under", "51.5", "585<br>307")
    return f'''<link rel="canonical" href="{URLS[market]}">
        <select><option selected="selected">Overall</option></select>
        <table><tr><th>Matchup</th><th>Date</th><th>Consensus</th><th>{heading}</th><th>Picks</th><th>Indepth</th></tr>
        <tr><td>NFL <span class="covers-CoversConsensus-table--teamBlock"><a>Dal</a></span>
        <span class="covers-CoversConsensus-table--teamBlock2"><a>Sea</a></span></td>
        <td>Mon. Dec. 07<br>8:15 pm ET</td><td>{consensus}</td><td>{lines}</td><td>{counts}</td><td>Details</td>
        </tr></table>'''


def fetch(games=None, now=NOW, replace=None):
    def read(url):
        market = next(key for key, value in URLS.items() if value == url)
        text = page(market)
        return text.replace(*replace) if replace else text
    return fetch_splits([GAME] if games is None else games, now, read)


def test_parses_community_counts_and_current_lines_for_matched_market():
    rows = fetch()
    assert [(r["market"], r["side"], r["picks_pct"], r["pick_count"], r["line"]) for r in rows] == [
        ("spread", "away", 43, 515, 5.5), ("spread", "home", 57, 677, -5.5),
        ("total", "over", 66, 585, 51.5), ("total", "under", 34, 307, 51.5)]
    assert all(r["game_id"] == GAME["id"] and r["sample_type"] == "community" and
               r["tickets_pct"] is None and r["money_pct"] is None and r["odds"] is None for r in rows)


@pytest.mark.parametrize("replace", [
    ("Overall</option>", "Top 10%</option>"), ("NFL <span", "NCAAF <span"),
    ("8:15 pm ET", "8:15 am ET"), ("Dec. 07", "Dec. 08"),
    ("<a>Sea</a>", "<a>Min</a>"), ('rel="canonical"', 'rel="alternate"'),
])
def test_rejects_other_samples_kickoffs_or_teams(replace):
    assert not fetch(replace=replace)


def test_ignores_past_ambiguous_games_and_bad_percentages():
    assert not fetch(now=GAME["start_time"])
    assert not fetch(games=[GAME, dict(GAME, id=123)])
    assert [r["market"] for r in fetch(replace=("585<br>307", "22<br>150"))] == ["spread", "spread"]
    assert [r["market"] for r in fetch(replace=("34 % Under", "34 % Over"))] == ["spread", "spread"]


def test_et_date_at_new_year_with_only_one_source_online():
    kickoff = "2027-01-03T01:15:00+00:00"
    def read(url):
        if url == URLS["spread"]:
            raise OSError("unavailable")
        return page("total").replace("Mon. Dec. 07", "Sat. Jan. 02")
    rows = fetch_splits([dict(GAME, start_time=kickoff)], (datetime.fromisoformat(kickoff)-timedelta(days=4)).isoformat(), read)
    assert len(rows) == 2 and rows[0]["market"] == "total"
