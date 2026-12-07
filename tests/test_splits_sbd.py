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
