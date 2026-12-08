from actions_tracker.splits_wagertalk import BOARD, fetch_splits

NOW = "2026-12-07T23:40:00Z"
GAME = dict(id=291021, away_abbr="DAL", home_abbr="SEA", start_time="2026-12-08T01:15:00Z")


def _board(bets=("o64%", "53%"), money=("41%", "u68%"), score=""):
    def divs(pair):
        return "".join(f"<div>{v}</div>" for v in pair)
    return f"""<table id="schedule"><thead><tr><th>Time</th><th>Gm#</th><th>Teams</th><th>Score</th>
      <th></th><th>Tickets</th><th>Money</th><th>Open</th></tr></thead><tbody>
      <tr class="head1"><td><div class="headTD2">NFL WEEK 13 - Monday, December 7th</div></td></tr>
      <tr class="reg"><th><div>12/07</div><div>5:15p</div></th><th>475 476</th>
      <th><div>DAL</div><div>SEA</div></th><th>{score}</th><th></th>
      <td>{divs(bets)}</td><td>{divs(money)}</td><td><div>51o-19</div><div>-6-26</div></td></tr>
      </tbody></table>"""


def _scan(page, games=None, now=NOW):
    def get(url):
        assert url == BOARD
        return page
    return fetch_splits([GAME] if games is None else games, now, get)


def test_marked_sides_for_each_metric_and_no_inferred_book_line():
    over, under = _scan(_board())
    assert (over["tickets_pct"], over["money_pct"], over["tickets_derived"], over["money_derived"]) == (64, 32, False, True)
    assert (under["tickets_pct"], under["money_pct"], under["tickets_derived"], under["money_derived"]) == (36, 68, True, False)
    assert [r["side"] for r in (over, under)] == ["over", "under"]
    assert all(r["market"] == "total" and r["source"] == "wagertalk" and r["line"] is None and r["odds"] is None for r in (over, under))


def test_report_only_published_metrics_and_suppress_invalid_partial_data():
    rows = _scan(_board(bets=("o64%", "u36%"), money=("58%", "")))
    assert all(r["money_pct"] is None and not r["tickets_derived"] for r in rows)
    assert len(rows) == 2
    assert _scan(_board(bets=("o61%", "u36%"), money=("u101%", ""))) == []
    assert _scan(_board(bets=("50%", "50%"), money=("50%", "50%"))) == []


def test_filter_periods_league_teams_time_and_duplicate_match():
    board = _board()
    for other in ("NBA", "NFL WEEK 13 - 1ST HALF", "NFL WEEK 13 - 1Q", "NFL WEEK 13 - PROPS"):
        assert _scan(board.replace("NFL WEEK 13", other)) == []
    assert _scan(_board(score="0 0 Q1")) == []
    assert _scan(board.replace("5:15p", "5:18p")) == []
    assert _scan(board.replace("December 7th", "December 14th")) == []
    assert _scan(board.replace("Monday", "Sunday")) == []
    assert _scan(board.replace("<div>SEA</div>", "<div>KC</div>")) == []
    assert _scan(board, [GAME, dict(GAME, id=8)]) == []
    assert _scan(board, now=GAME["start_time"]) == []


def test_nba_cup_full_game_alternating_rows_and_no_half_totals():
    game = dict(GAME, league="nba", away_abbr="SAS", home_abbr="MEM")
    page = _board().replace("NFL WEEK 13", "NBA").replace("December 7th", "December 7th - NBA CUP - SEMIFINALS")
    page = page.replace('class="reg"', 'class="alt"').replace(">DAL<", ">SA<").replace(">SEA<", ">MEM<")
    url = {BOARD: page}
    rows = fetch_splits([game], NOW, url.__getitem__, league="nba")
    assert [(r["side"], r["tickets_pct"], r["money_pct"]) for r in rows] == [("over", 64, 32), ("under", 36, 68)]
    assert not fetch_splits([game], NOW, lambda _: page.replace("NBA CUP - SEMIFINALS", "1ST HALF"), league="nba")
