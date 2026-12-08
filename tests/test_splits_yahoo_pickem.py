from urllib.parse import parse_qs, urlsplit

import pytest

from actions_tracker.splits_yahoo_pickem import BOARD_URL, fetch_splits

GAME = dict(id=291021, week=13, start_time="2026-12-08T01:15:00.000Z",
            away_name="Dallas Cowboys", home_name="Seattle Seahawks", away_abbr="DAL", home_abbr="SEA")
NOW = "2026-12-08T00:04:00Z"
MATCH = "Monday, Dec 7, 8:15 pm EST"


def page(week=13, spread=False, date=MATCH):
    def row(label, address, pct):
        return (f'<dl><dt class="team">{label}</dt><dd class="team">{address}</dd>'
                f'<dt class="percent">{label} Pick Percentage</dt><dd class="percent">{pct}%</dd></dl>')
    favored = row("Favorite", '@ <a>Seattle</a>' + (" (-6.5 pts)" if spread else ""), 62 if spread else 88)
    dog = row("Underdog", '<a>Dallas</a>' + (" (6.5 pts)" if spread else ""), 38 if spread else 12)
    def tab(label, mode):
        active = (mode == "s") if spread else mode == ""
        return f'<li class="{"selected" if active else ""}"><a href="/pickem/pickdistribution?gid=&week={week}&type={mode}">{label}</a></li>'
    tabs = tab("No Spread or Confidence", "") + tab("Spread Only", "s") + tab("Confidence Only", "c")
    return (f'<ul id="ysf-tertiary-week"><li class="selected"><a href="?week={week}&type=">{week}</a></li>'
            f'<li><a href="?week={week+1}&type=">{week+1}</a></li></ul><div id="ysf-dist-nav">{tabs}</div>'
            f'<div id="ysf-pickdistribution"><h3>Pick Distribution - Week {week}</h3>'
            f'<div class="ysf-matchup-dist"><h4>{date}</h4>{favored}{dog}<table><tr><th>Sea</th><th></th><th>Dal</th>'
            '</tr></table></div></div>')


def scan(straight=None, spread=None, games=None, now=NOW):
    def get(url):
        if url == BOARD_URL:
            return page() if straight is None else straight
        assert parse_qs(urlsplit(url).query)["type"] == ["s"]
        return page(spread=True) if spread is None else spread
    return fetch_splits([GAME] if games is None else games, now, get)


def test_separate_full_game_contest_modes_and_lines():
    rows = scan()
    assert [(r["market"], r["side"], r["line"], r["picks_pct"]) for r in rows] == [
        ("ml", "home", None, 88), ("ml", "away", None, 12),
        ("spread", "home", -6.5, 62), ("spread", "away", 6.5, 38)]
    assert all(r["source"] == "yahoo_pickem" and r["tickets_pct"] is r["money_pct"] is r["pick_count"] is None
               for r in rows)
    assert all("week=13" in r["source_url"] for r in rows)


def test_next_tracked_week_follows_public_link_with_its_own_spread_tab():
    calls = []
    def fetch(url):
        calls.append(url)
        query = parse_qs(urlsplit(url).query)
        week = int(query.get("week", [13])[0])
        return page(week=week, spread=query.get("type") == ["s"],
                    date="Monday, Dec 14, 8:15 pm EST" if week == 14 else MATCH)
    game = dict(GAME, start_time="2026-12-15T01:15:00.000Z", week=14)
    rows = fetch_splits([game], NOW, fetch)
    assert len(rows) == 4 and len(calls) <= 4
    assert all("week=14" in r["source_url"] for r in rows)


@pytest.mark.parametrize("transformation", [
    lambda s:s.replace(MATCH, "Monday, Dec 7, 7:15 pm EST"),
    lambda s:s.replace("<th>Sea</th>", "<th>SF</th>"),
    lambda s:s.replace("<a>Seattle</a>", "<a>Detroit</a>"),
    lambda s:s.replace("Pick Distribution - Week 13", "Pick Distribution - Week 12"),
    lambda s:s.replace("Pick Percentage", "Win Probability"),
    lambda s:s.replace("@ <a>Seattle</a>", "<a>Seattle</a>").replace("<a>Dallas</a>", "@ <a>Dallas</a>"),
])
def test_does_not_record_ambiguous_game_or_unverified_metrics(transformation):
    assert scan(transformation(page()), transformation(page(spread=True))) == []


def test_wrong_pool_malformed_percent_price_and_kickoff():
    assert len(scan(spread=page(spread=True).replace("Spread Only", "Spread and Confidence"))) == 2
    assert len(scan(spread=page(spread=True).replace("38%", "37%"))) == 2
    assert len(scan(spread=page(spread=True).replace(" (6.5 pts)", " (7 pts)"))) == 2
    assert scan(games=[GAME,dict(GAME,id=1)]) == []
    assert scan(now=GAME["start_time"]) == []


def test_foreign_or_nonpublic_link_is_never_fetched():
    modified=page().replace('/pickem/pickdistribution?gid=&week=13&type=s','https://example.org/other?gid=&week=13&type=s')
    assert len(scan(straight=modified)) == 2
