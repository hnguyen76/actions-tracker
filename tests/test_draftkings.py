import pytest

from actions_tracker.draftkings import fetch_draftkings_splits, parse_draftkings_page


NOW = "2026-12-07T23:08:00Z"


def _page(market="Spread", date="Mon 12/7 · 8:15 PM ET", updated="2026-12-07T23:05:05+00:00",
          selections=("NY Jets +6", "SEA Seahawks −6"), second_pct="52%", odds="−108"):
    # DK includes both NY teams as "NY" in text. Long labels map to NFL logo codes.
    def row(selection, money, tickets):
        return (f'<div class="tb-sodd"><div class="tb-slipline">{selection}</div>'
                f'<div><a>{odds}</a></div><div>{money}<div class="tb-progress"></div></div>'
                f'<div>{tickets}<div class="tb-progress"></div></div></div>')
    return (f'<p class="tb-freshness" data-generated-at="{updated}">Updated today</p>'
            '<div class="tb-se"><div class="tb-se-title"><h5><a>'
            '<img src="/static/logos/teams/nfl/NYJ.png">NY Jets @ '
            '<img src="/static/logos/teams/nfl/SEA.png">SEA Seahawks</a></h5>'
            f'<span>{date}</span></div><div class="tb-se-head">'
            '<div>Selection</div><div>Odds</div><div>Handle</div><div>Bets</div></div>'
            f'<div class="tb-market-wrap"><div><div>{market}</div><div class="tb-sm">'
            + row(selections[0], "43%", "48%") + row(selections[1], "57%", second_pct)
            + '</div></div></div></div>')


@pytest.mark.parametrize(("market", "selections", "expected"), [
    ("Spread", ("NY Jets +6", "SEA Seahawks −6"), [("away", 6), ("home", -6)]),
    ("Moneyline", ("SEA Seahawks", "NY Jets"), [("home", None), ("away", None)]),
    ("Total", ("Over 51.5", "Under 51.5"), [("over", 51.5), ("under", 51.5)]),
])
def test_read_explicit_percentage_columns_and_team_sides(market, selections, expected):
    rows, _ = parse_draftkings_page(_page(market=market, selections=selections), NOW)
    assert [(r["side"], r["line"]) for r in rows] == expected
    assert [(r["tickets_pct"], r["money_pct"]) for r in rows] == [(48, 43), (52, 57)]
    assert rows[0]["odds"] == -108
    assert rows[0]["away_abbr"] == "NYJ"
    assert rows[0]["start_time"] == "2026-12-08T01:15:00.000Z"
    assert rows[0]["source_updated_at"] == "2026-12-07T23:05:05.000Z"


def test_excludes_live_or_incomplete_market_and_never_reads_trend_text():
    body = _page() + '<p>Splits movement: Bets 43% Handle 57%</p>'
    assert not parse_draftkings_page(body, "2026-12-08T01:15:00Z")[0]
    for broken in (_page(second_pct="—"), _page(second_pct="7%"),
                   _page(selections=("NY Jets +6", "SEA Seahawks -7")),
                   _page().replace("teams/nfl/", "teams/nba/"), _page(market="1st Half Spread")):
        assert not parse_draftkings_page(broken, NOW)[0]


def test_timestamp_must_be_present_and_rolls_forward_into_next_year():
    body = _page(date="Fri 1/1 · 8:15 PM ET", updated="2026-12-29T23:00:02Z")
    rows, _ = parse_draftkings_page(body, "2026-12-30T18:01:00Z")
    assert rows[0]["start_time"] == "2027-01-02T01:15:00.000Z"
    with pytest.raises(ValueError):
        parse_draftkings_page('<article>missing board</article>', NOW)


def test_follow_numbered_pages_once_keep_known_rows_on_partial_failure():
    pagination = ('<div class="tb_pagination"><a href="?tb_page=2">Next</a>'
                  '<a href="?tb_page=3">3</a></div>')
    requested = []

    def get_text(url):
        requested.append(url)
        return '<html>maintenance</html>' if url.endswith("3") else _page() + pagination

    rows = fetch_draftkings_splits(NOW, get_text)
    assert [url.split("tb_page=")[1] for url in requested] == ["1", "2", "3"]
    assert len(rows) == 2


def test_multi_league_requires_selected_board_and_preserves_college_names():
    from actions_tracker.draftkings import _BOARDS

    def get_text(url):
        if "42648" in url:
            league = "nba"
            body = _page().replace("teams/nfl/", "teams/nba/").replace("NYJ.png", "BOS.png").replace(
                "SEA.png", "ATL.png").replace("NY Jets", "BOS Celtics").replace("SEA Seahawks", "ATL Hawks")
        else:
            league = "ncaaf"
            body = _page().replace('<img src="/static/logos/teams/nfl/NYJ.png">', "").replace(
                '<img src="/static/logos/teams/nfl/SEA.png">', "").replace("NY Jets", "Army").replace("SEA Seahawks", "Navy")
        return f'<select name="tb_eg"><option selected value="{_BOARDS[league][0]}"></option></select>' + body

    rows = fetch_draftkings_splits(NOW, get_text, leagues=("ncaaf", "nba"))
    assert {(r["league"], r["away_abbr"], r["home_abbr"]) for r in rows} == {
        ("ncaaf", "Army", "Navy"), ("nba", "BOS", "ATL")}
    assert not parse_draftkings_page(get_text("college"), NOW, "nba")[0]
