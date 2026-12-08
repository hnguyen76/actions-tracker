from actions_tracker.splits_fox import BOARD, fetch_splits

GAME = {"id": 818, "league": "nfl", "away_abbr": "DAL", "home_abbr": "SEA", "start_time": "2026-12-08T01:15:00Z"}
NOW = "2026-12-08T00:00:00Z"
PATH = "/nfl/week-13-dallas-cowboys-vs-seattle-seahawks-dec-07-2026-game-boxscore-11310?tab=odds"
URL = "https://www.foxsports.com" + PATH


def _card(link, teams=("DAL", "SEA")):
    headers = "".join(f'<span class="sp-column-headers">{label}</span>' for label in ("SPREAD", "TO WIN", "TOTAL"))
    rows = []
    for team, line, ml, total in zip(teams, ["+6.5", "-6.5"], ["+221", "-268"], ["O 51.5", "U 51.5"]):
        cells = "".join(f'<div class="sp-row-data"><button>{c}</button></div>' for c in (line, ml, total))
        rows.append(f'<div class="sp-rows"><div class="abbr-text">{team}</div>{cells}</div>')
    return f'<a class="odds-component odds-sp" href="{link}">{headers}{"".join(rows)}</a>'


def _bar(title, labels, values):
    def cell(label, value):
        return f'<div class="bar-chart-container-item"><div>{label}</div><div>{value}%</div></div>'
    return (f'<div class="bar-chart-container">{cell(labels[0], values[0])}'
            f'<div class="bar-chart-container-item">{title}<canvas></canvas></div>{cell(labels[1], values[1])}</div>')


def _chart(name, labels, bets, cash):
    # Each metric is intentionally ordered differently, including totals.
    return (f'<div class="breakdown-chart"><div class="chart-container-header"><div class="text">{name}'
            f'</div></div>{_bar("% OF MONEY WAGERED", labels[::-1], cash[::-1])}'
            f'{_bar("% OF BETS PLACED", labels, bets)}</div>')


SPREAD = _chart("SPREAD BREAKDOWN", ("DAL", "SEA"), (64, 36), (53, 47))
ML = _chart("TEAM TO WIN BREAKDOWN", ("SEA", "DAL"), (83, 17), (61, 39))
TOTAL = _chart("TOTAL BREAKDOWN", ("UNDER", "OVER"), (71, 29), (82, 18))


def _page(charts, kickoff=GAME["start_time"], teams=("DAL", "SEA")):
    return f'<div data-event-time="{kickoff}">{_card("#", teams)}{charts}</div>'


def test_official_board_filters_to_matching_event_and_reads_each_explicit_side():
    index = _card(PATH) + _card(PATH) + _card(PATH.replace("11310", "11111"), ("NE", "NYJ"))
    pages = {BOARD: index, URL: _page(SPREAD + ML + TOTAL)}
    rows = fetch_splits([GAME], NOW, pages.__getitem__)
    assert [(r["market"], r["side"], r["tickets_pct"], r["money_pct"], r.get("line"), r.get("odds")) for r in rows] == [
        ("spread", "away", 64, 53, 6.5, None), ("spread", "home", 36, 47, -6.5, None),
        ("ml", "away", 17, 39, None, 221), ("ml", "home", 83, 61, None, -268),
        ("total", "over", 29, 18, 51.5, None), ("total", "under", 71, 82, 51.5, None),
    ]
    assert all(r["source"] == "fox" and r["source_url"] == URL and r["game_id"] == GAME["id"] for r in rows)


def test_only_verified_pregame_teams_and_kickoff_are_eligible():
    def no_network(url):
        raise AssertionError(url)
    assert fetch_splits([GAME], GAME["start_time"], no_network) == []
    assert fetch_splits([GAME], "2026-12-06T00:00:00Z", no_network) == []
    assert fetch_splits([GAME, dict(GAME, id=7)], NOW, no_network) == []
    assert fetch_splits([dict(GAME, league="nba")], NOW, no_network) == []
    for page in (_page(SPREAD, "2026-12-08T02:15:00Z"), _page(TOTAL, teams=("SEA", "DAL"))):
        assert fetch_splits([GAME], NOW, {BOARD: _card(PATH), URL: page}.__getitem__) == []
    for index in (_card("https://another.example" + PATH), _card(PATH) + _card(PATH.replace("11310", "12345"))):
        assert fetch_splits([GAME], NOW, {BOARD: index}.__getitem__) == []


def test_skip_invalid_metric_labels_unbalanced_percentages_or_conflicting_charts():
    for charts in (SPREAD.replace("64%", "65%"), SPREAD.replace("BETS PLACED", "WIN PROBABILITY"),
                   TOTAL.replace("UNDER", "OVER"), SPREAD.replace("DAL", "CAR"),
                   ML.replace("TEAM TO WIN BREAKDOWN", "CHANCE TO WIN"),
                   SPREAD + _chart("SPREAD BREAKDOWN", ("DAL", "SEA"), (70, 30), (53, 47))):
        rows = fetch_splits([GAME], NOW, {BOARD: _card(PATH), URL: _page(charts)}.__getitem__)
        assert not rows


def test_nba_index_only_accepts_its_own_verified_event_pages():
    game = dict(GAME, league="nba", away_abbr="SAS", home_abbr="MEM")
    path = "/nba/spurs-vs-grizzlies-dec-07-2026-game-boxscore-107737?tab=odds"
    teams = ("SA", "MEM")
    index = _card(path, teams) + _card(PATH, teams)
    chart = _chart("SPREAD BREAKDOWN", ("SAS", "MEM"), (64, 36), (53, 47))
    url = "https://www.foxsports.com" + path
    pages = {BOARD.replace("/nfl", "/nba"): index, url: _page(chart + TOTAL, teams=teams)}
    rows = fetch_splits([game, GAME], NOW, pages.__getitem__, league="nba")
    assert [(r["market"], r["side"], r["tickets_pct"]) for r in rows] == [
        ("spread", "away", 64), ("spread", "home", 36), ("total", "over", 29), ("total", "under", 71)]
    assert all(r["source_url"] == url for r in rows)
