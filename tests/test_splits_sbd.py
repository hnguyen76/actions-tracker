from actions_tracker.splits_sbd import BOARD_URL, fetch_splits

ARTICLE = "https://www.sportsbettingdime.com/news/nfl/public-betting-splits-cowboys-vs-seahawks-dec-7/"
TITLE = "Public Betting Splits for Cowboys vs Seahawks (Dec 7)"
GAME = dict(id=291021, away_name="Dallas Cowboys", home_name="Seattle Seahawks", start_time="2026-12-08T01:15:00Z")
NOW = "2026-12-07T23:10:00Z"
STAMP = "2026-12-07T18:30:01+00:00"


def article(rows, *, title=TITLE, updated=STAMP, url=ARTICLE):
    body = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in cells) + "</tr>" for cells in rows)
    return (f'<meta property="og:url" content="{url}"><meta property="article:modified_time" content="{updated}">'
            f"<h1>{title}</h1><table><tr><th>Market</th><th>Side</th><th>Odds</th>"
            f"<th>Bet%</th><th>Money%</th></tr>{body}</table>")


SPREAD = [("Spread", "Seattle Seahawks", "-6.5 (-105)", "35%", "36%"),
          ("Spread", "Dallas Cowboys", "+6.5 (-114)", "65%", "64%")]
TOTAL = [("Total", "Over", "51.5 (-111)", "76%", "76%"), ("Total", "Under", "51.5 (-108)", "24%", "24%")]
ML = [("Moneyline", "Dallas Cowboys", "+220", "15%", "29%"),
      ("Moneyline", "Seattle Seahawks", "-270", "85%", "71%")]


def collect(article_html, games=None, now=NOW):
    pages = {BOARD_URL: f'<a href="{ARTICLE}">Read</a><a href="{ARTICLE}">Read again</a>', ARTICLE: article_html}
    return fetch_splits([GAME] if games is None else games, now, get_text=pages.__getitem__)


def test_collects_sides_and_quotes_with_article_update_not_scan_time():
    rows = collect(article(SPREAD + TOTAL + ML))
    assert len(rows) == 6
    away = next(row for row in rows if row["side"] == "away" and row["market"] == "spread")
    assert (away["line"], away["odds"], away["tickets_pct"], away["money_pct"]) == (6.5, -114, 65, 64)
    assert (away["source_url"], away["source_updated_at"]) == (ARTICLE, "2026-12-07T18:30:01.000Z")
    assert rows[-1]["line"] is None and rows[-1]["odds"] == -270


def test_skips_ambiguous_replayed_stale_or_postgame_articles():
    for changed in ({"title": TITLE.replace("Dec 7", "Dec 9")}, {"title": TITLE + " First Half"},
                    {"title": TITLE.replace("Cowboys", "Bears")}, {"updated": "2026-12-07T18:30:00"},
                    {"updated": "2026-12-07T23:45:00Z"}, {"updated": "2025-12-07T23:00Z"},
                    {"url": ARTICLE + "other/"}):
        assert collect(article(SPREAD, **changed)) == []
    assert collect(article(SPREAD), games=[GAME, dict(GAME, id=7)]) == []
    assert collect(article(SPREAD), now=GAME["start_time"]) == []


def test_percent_labels_pairs_and_sides_must_be_unambiguous():
    assert collect(article(SPREAD).replace("Bet%", "Win probability")) == []
    assert collect(article(SPREAD + SPREAD)) == []
    assert collect(article(SPREAD + TOTAL).replace("35%", "65%"))[0]["market"] == "total"
    assert collect(article(SPREAD).replace("Seattle Seahawks", "Philadelphia Eagles")) == []
    assert collect(article(TOTAL).replace("51.5 (-108)", "52.5 (-108)")) == []
    assert collect(article(SPREAD).replace("+6.5", "+7.5")) == []
    assert collect(article(SPREAD).replace("65%", "195%")) == []
    assert collect(article(SPREAD) + article(SPREAD)) == []


def test_nfl_list_splits_distinguish_money_from_tickets_and_use_et_date():
    game = dict(id=101, away_name="Green Bay Packers", home_name="Chicago Bears",
                start_time="2026-12-25T18:00:00Z")
    url = "https://www.sportsbettingdime.com/news/nfl/packers-bears-picks-betting-splits-christmas-day/"
    title = "Packers vs Bears Picks, Predictions & Betting Splits for Christmas Day"
    listing = """<ul class="wp-block-list">
        <li><strong>Spread:</strong> Chicago (56.2% of the money, 57.01% of the tickets) |
            Green Bay (43.8% of the money, 42.99% of the tickets)</li>
        <li>Moneyline: Bears (84.61% of the money, 85.14% of the tickets) |
            Packers (15.39% of the money, 14.86% of the tickets)</li>
        <li>Total: Over (66.74% of the money, 72.77% of the tickets) |
            Under (33.26% of the money, 27.23% of the tickets)</li></ul>"""
    html = article([], title=title, updated="2026-12-25T01:30:18Z", url=url) + listing

    def read(body, fixture=game):
        pages = {BOARD_URL: f'<a href="{url}">Read</a>', url: body}
        return fetch_splits([fixture], "2026-12-25T17:30:00Z", pages.__getitem__)

    rows = read(html)
    assert [(r["market"], r["side"], r["tickets_pct"], r["money_pct"]) for r in rows] == [
        ("spread", "home", 57.01, 56.2), ("spread", "away", 42.99, 43.8),
        ("ml", "home", 85.14, 84.61), ("ml", "away", 14.86, 15.39),
        ("total", "over", 72.77, 66.74), ("total", "under", 27.23, 33.26)]
    assert all(r["line"] is None and r["odds"] is None for r in rows)
    assert not read(html, dict(game, start_time="2026-12-26T06:05:00Z"))
    assert not read(html.replace("57.01%", "42%"))
    assert not read(html.replace("of the tickets", "of the picks"))
    assert not read(html.replace("Green Bay", "Chicago"))
    assert not read(html + listing)
    assert not read(html.replace("Christmas Day", "Christmas Day First Half"))
