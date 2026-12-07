import pytest

from actions_tracker.splits_vsin import SOURCE_URL, fetch_splits


GAME = dict(id=291021, away_name="Dallas Cowboys", home_name="Seattle Seahawks", start_time="2026-12-08T01:15:00Z")
BEFORE = "2026-12-07T23:00:00Z"


def section(title, selections):
    rows = ""
    for name, price, handle, tickets in selections:
        rows += f"""<div class="sp-card-row"><span class="sp-card-team">{name}</span>
                    <span class="sp-card-val sp-card-line">{price}</span>
                    <span class="sp-card-val">{handle}%</span>
                    <span class="sp-card-val">{tickets}% <span class="sp-arrow-up">▲</span></span></div>"""
    return f"""<div class="sp-card-section"><div class="sp-card-section-head">
               <span></span><span>{title}</span><span>Handle</span><span>Bets</span></div>{rows}</div>"""


SPREAD = section("Spread", [("Dallas Cowboys", "+6", 57, 44), ("Seattle Seahawks", "-6", 43, 56)])
TOTAL = section("Total", [("Under", "51", 12, 31), ("Over", "51", 88, 69)])
ML = section("Money", [("Dallas Cowboys", "+225", 88, 72), ("Seattle Seahawks", "-265", 12, 28)])


def page(sections):
    return '<img class="sp-title-logo" alt="Circa"><span class="sp-title-text">NFL</span>' + f"""
        <div class="sp-card"><span class="sp-card-date">Mon, Dec 7</span>
        <span class="sp-card-time">8:15 PM ET</span><div class="sp-card-matchup"><img>
        Dallas Cowboys vs <img> Seattle Seahawks</div>{sections}</div>
        <div class="sp-preview-more">15 more games. Full board for VSiN Pro.</div>"""


def test_free_circa_cards_have_explicit_sides_market_book_date_and_units():
    other = dict(GAME, id=5, home_name="Arizona Cardinals")
    captured = []
    def get(url):
        captured.append(url)
        return page(SPREAD + TOTAL + ML)
    rows = fetch_splits([GAME, other], BEFORE, get)
    assert captured == [SOURCE_URL]
    assert {q["game_id"] for q in rows} == {291021}
    assert {(q["source"], q["provider"], q["source_url"]) for q in rows} == {("circa", "Circa Sports", SOURCE_URL)}
    assert [(q["market"], q["side"], q["tickets_pct"], q["money_pct"], q["line"], q["odds"]) for q in rows] == [
        ("spread", "away", 44, 57, 6, None), ("spread", "home", 56, 43, -6, None),
        ("total", "under", 31, 12, 51, None), ("total", "over", 69, 88, 51, None),
        ("ml", "away", 72, 88, None, 225), ("ml", "home", 28, 12, None, -265)]


@pytest.mark.parametrize("original,new", [
    ('alt="Circa"', 'alt="DraftKings"'), ('>NFL<', '>NBA<'), ("Mon, Dec 7", "Mon, Nov 2"),
    ("8:15 PM ET", "5:15 PM ET"), ("Dallas Cowboys vs", "Dallas Cowboys at"),
    ("<span>Handle</span><span>Bets</span>", "<span>Bets</span><span>Handle</span>"),
    ("88%", "12%"), ("-265", "closed"),
])
def test_ignore_unmatched_or_incomplete_quotes(original, new):
    assert not fetch_splits([GAME], BEFORE, lambda _: page(ML).replace(original, new))


def test_no_scanning_started_games_and_no_combining_different_market_pairs():
    def unexpected(_):
        pytest.fail("no request should be made after kickoff")
    assert fetch_splits([GAME], GAME["start_time"], unexpected) == []
    html = page(SPREAD + SPREAD.replace("+6", "+6.5").replace("-6", "-6.5") + TOTAL.replace("Under", "Over") + ML)
    assert [r["market"] for r in fetch_splits([GAME], BEFORE, lambda _: html)] == ["ml", "ml"]
