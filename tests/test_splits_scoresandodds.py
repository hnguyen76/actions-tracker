from actions_tracker.splits_scoresandodds import BOARD, fetch_splits

GAME = dict(id=291021, start_time="2026-12-08T01:15:00Z", away_abbr="DAL", home_abbr="SEA")
NOW = "2026-12-07T23:30:00Z"


def _card(market="spread", labels=("DAL (+6)", "SEA (-6)"), bets=(64, 36), money=(60, 40)):
    def bar(pair):
        cells = "".join(f'<span class="percentage-{col}" style="width:{v}%">{str(v) + "%" if v >= 5 else ""}</span>'
                        for col, v in zip("ab", pair))
        return f'<span class="trend-graph-percentage">{cells}</span>'

    return f"""<div class="trend-card consensus consensus-table-{market}--0">
      <div class="event-header"><img src="/teamlogos/nfl/100/dal.png">
        <span data-role="localtime" data-value="{GAME["start_time"]}"></span><img src="/teamlogos/nfl/100/sea.png"></div>
      <span class="trend-graph-chart">
        <span class="trend-graph-sides"><strong>{labels[0]}</strong><span>% of Bets</span><strong>{labels[1]}</strong></span>
        {bar(bets)}{bar(money)}<span class="trend-graph-sides center">% of Money</span>
      </span><div class="best-odds">+9.5 -105</div></div>"""


def _scan(html, games=None, now=NOW):
    def get(url):
        assert url == BOARD
        return html
    return fetch_splits([GAME] if games is None else games, now, get_text=get)


def test_market_quote_keeps_consensus_line_and_does_not_copy_best_odds():
    html = _card() + _card("moneyline", ("DAL", "SEA"), (4, 96), (20, 80)) + _card("total", ("Over (o51.5)", "Under (u51.5)"))
    rows = _scan(html)
    assert len(rows) == 6
    assert [(r["market"], r["side"], r["line"]) for r in rows] == [
        ("spread", "away", 6), ("spread", "home", -6), ("ml", "away", None), ("ml", "home", None),
        ("total", "over", 51.5), ("total", "under", 51.5),
    ]
    assert (rows[0]["tickets_pct"], rows[0]["money_pct"]) == (64, 60)
    assert rows[2]["tickets_pct"] == 4
    assert all(r["source"] == "scoresandodds" and r["game_id"] == GAME["id"] and r.get("odds") is None for r in rows)


def test_ignore_unmatched_ambiguous_and_started_games():
    html = _card()
    assert _scan(html, now=GAME["start_time"]) == []
    assert _scan(html, [dict(GAME, start_time="2026-12-08T02:15:00Z")]) == []
    assert _scan(html, [dict(GAME, away_abbr="SEA", home_abbr="DAL")]) == []
    assert _scan(html, [GAME, dict(GAME, id=1)]) == []


def test_malformed_data_never_becomes_a_quote():
    html = _card()
    for broken in (
        html.replace("% of Money", "% of picks"),
        html.replace('width:64%', 'width:40%'),
        html.replace('width:36%', 'width:35%').replace('>36%<', '>35%<'),
        _card(labels=("SEA (+6)", "DAL (-6)")),
        _card(labels=("DAL (+6)", "SEA (-6.5)")),
        _card("total", ("Under (o51)", "Over (u51)")),
        _card("total", ("Over (o51)", "Over (o51)")),
        html + _card(labels=("DAL (+5)", "SEA (-5)")),
    ):
        assert _scan(broken) == []
    assert len(_scan(html + html)) == 2


def test_college_labels_and_publisher_logos_have_sport_specific_codes():
    game = dict(GAME, league="ncaaf", away_abbr="NAVY", home_abbr="ARMY")
    page = _card(labels=("NAVY (+1.5)", "ARMY (-1.5)")).replace("/nfl/100/dal","/ncaaf/100/nav").replace(
        "/nfl/100/sea", "/ncaaf/100/arm")
    url = BOARD.replace("/nfl/", "/ncaaf/")
    rows = fetch_splits([game, dict(game, league="nba")], NOW, {url: page}.__getitem__, league="ncaaf")
    assert [(q["side"], q["tickets_pct"], q["money_pct"], q["line"]) for q in rows] == [
        ("away", 64, 60, 1.5), ("home", 36, 40, -1.5)]
    assert fetch_splits([game], NOW, {url: page.replace("/ncaaf/100", "/nba/100")}.__getitem__, league="ncaaf") == []


def test_college_card_can_mix_two_team_logo_formats():
    game = dict(GAME, league="ncaaf", away_abbr="IU", home_abbr="BYU")
    page = (_card(labels=("IND (-1.5)", "BYU (+1.5)"))
            .replace("/teamlogos/nfl/100/dal.png", "/teamlogos/ncaaf/100/iu.png")
            .replace("/teamlogos/nfl/100/sea.png", "https://assets.actionnetwork.com/403115_byu.png"))
    rows = fetch_splits([game], NOW, lambda _: page, league="ncaaf")
    assert [(r["side"], r["line"]) for r in rows] == [("away", -1.5), ("home", 1.5)]
    assert fetch_splits([game], NOW, lambda _: page.replace("assets.actionnetwork.com", "example.org"),
                        league="ncaaf") == []
    assert fetch_splits([dict(game, home_abbr="UTAH")], NOW, lambda _: page, league="ncaaf") == []


def test_nfl_versioned_nickname_assets_on_either_side_including_total():
    for away, home, asset, alt, side in (
        ("GB", "CHI", "598430_bears1.png", "Bears", "home"),
        ("LA", "SEA", "619259_rams4.webp", "Rams", "away"),
    ):
        game = dict(GAME, away_abbr=away, home_abbr=home,
                    away_name="Green Bay Packers" if away == "GB" else "Los Angeles Rams",
                    home_name="Chicago Bears" if home == "CHI" else "Seattle Seahawks")
        html = (_card(labels=(away + " (+3.5)", home + " (-3.5)")) + _card("moneyline", (away, home))
                + _card("total", ("Over (o47.5)", "Under (u47.5)")))
        logo = f'https://assets.actionnetwork.com/{asset}" alt="{alt}'
        html = html.replace("/teamlogos/nfl/100/dal.png", logo if side == "away" else "/teamlogos/nfl/100/gb.png")
        html = html.replace("/teamlogos/nfl/100/sea.png", logo if side == "home" else "/teamlogos/nfl/100/sea.png")
        rows = _scan(html, [game])
        assert [r["side"] for r in rows] == ["away", "home", "away", "home", "over", "under"]
        assert _scan(html.replace("assets.actionnetwork.com", "example.org"), [game]) == []
        assert _scan(html.replace(f'alt="{alt}"', 'alt="Jets"'), [game]) == []
        assert _scan(html, [dict(game, **{side + "_name": "New York Jets"})]) == []
        assert _scan(html, [game, dict(game, **{side + "_abbr": "OTHER"})]) == []
        assert _scan(html, [game], now=game["start_time"]) == []


def test_college_site_logo_codes_fall_back_to_team_names_at_the_same_kickoff():
    # 2026-12-30: ScoresAndOdds drew Miami (FL) and Utah with its own logos (mfl, uth); MIA@UTAH was missed.
    game = dict(GAME, league="ncaaf", away_abbr="MIA", home_abbr="UTAH",
                away_location="Miami", away_name="Miami Hurricanes", home_location="Utah", home_name="Utah Utes")
    page = (_card(labels=("MIA (+1.5)", "UTAH (-1.5)"))
            .replace('<img src="/teamlogos/nfl/100/dal.png">', '<img src="/teamlogos/ncaaf/100/mfl.png" alt="Miami (FL)">')
            .replace('<img src="/teamlogos/nfl/100/sea.png">', '<img src="/teamlogos/ncaaf/100/uth.png" alt="Utah">'))
    rows = fetch_splits([game], NOW, lambda _: page, league="ncaaf")
    assert [(r["game_id"], r["side"], r["line"], r["tickets_pct"]) for r in rows] == [
        (291021, "away", 1.5, 64), (291021, "home", -1.5, 36)]
    # Names must fit both sides at that kickoff, and Miami (OH) is not Miami.
    for other in (dict(game, start_time="2026-12-08T01:45:00Z"), dict(game, away_location="Miami (OH)",
                                                                       away_name="Miami (OH) RedHawks")):
        assert fetch_splits([other], NOW, lambda _: page, league="ncaaf") == []
    # Two fixtures that both fit is no match.
    assert fetch_splits([game, dict(game, id=2)], NOW, lambda _: page, league="ncaaf") == []
