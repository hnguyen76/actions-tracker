import json

import pytest

from actions_tracker import db, own_line

NOW = "2027-01-02T15:00:00.000Z"


def _season(conn, games):
    own_line.schema(conn)
    conn.executemany("INSERT INTO season_lines VALUES (?,?,?,?,?,?,?,?,?,?,?)", games)
    conn.commit()


def _round_robin(strength, days=12, league="nfl"):
    """Every pair meets on its own day; the closing line and the score follow the team strengths exactly."""
    teams, rows, n = sorted(strength), [], 0
    for home in teams:
        for away in teams:
            if home == away:
                continue
            n += 1
            margin = strength[home] - strength[away] + 2
            rows.append((f"e{n}", league, 2026, f"2026-11-{1 + n % days:02d}T18:00:00.000Z", home, away, 0,
                         24 + round(margin / 2), 24 - round(margin / 2), -float(margin), 48.0))
    return rows


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "actions.db")


def test_ratings_recover_the_books_numbers_and_wait_for_three_lines(conn):
    strength = {"A": 8, "B": 4, "C": 0, "D": -4, "E": -8}
    _season(conn, _round_robin(strength))
    games = own_line.load_games(conn, "nfl")
    model = own_line.Ratings("nfl", games, own_line._day("2026-12-01T18:00:00.000Z"))
    parts = model.parts("A", "E", neutral=False)
    # eight lines per team: the ridge pulls the ratings a little toward zero
    assert parts["market"] == pytest.approx(16 + 2, abs=3) and parts["market_total"] == pytest.approx(48, abs=0.5)
    neutral = model.parts("A", "E", neutral=True)["market"]
    assert parts["market"] - neutral == pytest.approx(2, abs=0.5)
    assert model.parts("B", "D", neutral=True)["market"] == pytest.approx(neutral / 2, abs=0.5)
    assert model.parts("A", "NEW", neutral=False) is None
    early = own_line.Ratings("nfl", games, own_line._day("2026-11-02T18:00:00.000Z"))
    assert early.parts("A", "E", neutral=False) is None          # a slate never feeds its own ratings


def test_fair_line_and_prices():
    parts = {"market": 10.0, "results": 8.0, "market_total": 47.0, "result_total": 45.0, "home": 1.0}
    plain, espn = own_line.fair("nfl", parts), own_line.fair("nfl", parts, espn_home=0.80)
    assert plain["basis"] == "ratings" and espn["basis"] == "espn"
    assert -13 < plain["spread_home"] < -8 and -13 < espn["spread_home"] < -7 and 44 < plain["total"] < 48
    assert 0.75 < plain["p_home"] < 0.9
    assert own_line.fair("nfl", None) is None
    assert own_line.fair("nfl", {**parts, "market_total": None})["total"] is None
    assert [own_line.american(p) for p in (0.8, 0.5, 0.2, 0, 1)] == [-400, -100, 400, None, None]
    assert [own_line._number(x) for x in ("-6.5", "o44.5", "PK", "", None, 3)] == [-6.5, 44.5, 0.0, None, None, 3.0]


def test_seed_loads_once(conn, tmp_path):
    seed = tmp_path / own_line.SEED
    seed.write_text("event_id,league,season,start_time,home_id,away_id,neutral,home_score,away_score,close_home,close_total\n"
                    "1,nfl,2026,2026-11-01T18:00:00.000Z,10,20,0,24,17,-3.5,44.5\n"
                    "2,nfl,2026,2026-11-01T21:00:00.000Z,30,40,1,10,13,,\n", encoding="utf-8")
    assert own_line.load_seed(conn, seed) == 2 and own_line.load_seed(conn, seed) == 0
    assert [tuple(r) for r in conn.execute("SELECT close_home, close_total, neutral FROM season_lines ORDER BY event_id")] == [
        (-3.5, 44.5, 0), (None, None, 1)]
    assert own_line.load_seed(db.connect(tmp_path / "other.db"), tmp_path / "missing.csv") == 0


class _Reply:
    status_code = 200

    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


def _event(event_id, done=True, season_type=2):
    return {"id": event_id, "date": "2026-12-30T18:00Z", "season": {"year": 2026, "type": season_type},
            "status": {"type": {"completed": done}},
            "competitions": [{"neutralSite": True, "competitors": [
                {"homeAway": "home", "team": {"id": "10"}, "score": "27"},
                {"homeAway": "away", "team": {"id": "20"}, "score": "20"}]}]}


def test_collect_adds_finished_games_with_their_close(conn):
    _season(conn, [("old", "nfl", 2026, "2026-12-29T18:00:00.000Z", "10", "30", 0, 20, 10, -3.0, 40.0)])
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        if "summary" in url:
            return _Reply({"pickcenter": [{"provider": {"name": "DraftKings"}, "pointSpread": {"home": {"close": {"line": "-4.5"}}},
                                           "total": {"over": {"close": {"line": "o45.5"}}}}]})
        return _Reply({"events": [_event("new"), _event("live", done=False), _event("pre", season_type=1), _event("old")]})

    assert own_line.collect(conn, "2026-12-31T15:00:00.000Z", get=get) == 1
    assert tuple(conn.execute("SELECT season, home_id, away_id, neutral, home_score, close_home, close_total FROM season_lines "
                              "WHERE event_id='new'").fetchone()) == (2026, "10", "20", 1, 27, -4.5, 45.5)
    assert sum("summary" in url for url in calls) == 1
    before = len(calls)
    assert own_line.collect(conn, "2026-12-31T16:00:00.000Z", get=get) == 0 and len(calls) == before   # every 3 hours


def _schedule(conn, event_id, start, status="scheduled", with_ids=True):
    conn.execute("""CREATE TABLE IF NOT EXISTS daily_schedule_events (
                    espn_event_id TEXT PRIMARY KEY, league TEXT, et_date TEXT, payload TEXT NOT NULL)""")
    payload = {"season": 2026, "week": None, "espn_event_id": event_id, "schedule_id": 10_000_000_000 + int(event_id),
               "league": "nfl", "start_time": start, "et_date": "2027-01-02", "status": status, "detail": "", "updated_at": NOW,
               "venue": {"neutral_site": False}, "home_name": "A", "home_abbr": "A", "away_name": "E", "away_abbr": "E",
               "home_score": None, "away_score": None, "pregame_lines": [], "opening_lines": []}
    if with_ids:
        payload.update(home_id="A", away_id="E")
    conn.execute("INSERT OR REPLACE INTO daily_schedule_events VALUES (?,?,?,?)", (event_id, "nfl", "2027-01-02", json.dumps(payload)))
    conn.commit()


def test_sync_freezes_at_kickoff_and_grades_against_the_close(conn):
    _season(conn, _round_robin({"A": 8, "B": 4, "C": 0, "D": -4, "E": -8}))
    _schedule(conn, "901", "2027-01-02T18:00:00.000Z")
    _schedule(conn, "902", "2027-01-02T18:00:00.000Z", with_ids=False)        # an older payload without team ids
    _schedule(conn, "903", "2027-01-02T14:00:00.000Z")                        # already started
    assert own_line.sync(conn, NOW) == 1
    first = [tuple(r) for r in conn.execute("SELECT spread_home, total, p_home, basis FROM own_lines")]
    assert len(first) == 1 and first[0][0] < -8 and first[0][2] > 0.75 and first[0][3] == "ratings"
    # after kickoff the line no longer moves, whatever the season table says then
    conn.execute("UPDATE season_lines SET close_home = close_home + 20")
    assert own_line.sync(conn, "2027-01-02T19:00:00.000Z") == 0
    assert [tuple(r) for r in conn.execute("SELECT spread_home, total, p_home, basis FROM own_lines")] == first
    # the final: the book closed at -7, the own line was further out, the home team won by 3
    conn.execute("INSERT INTO season_lines VALUES ('901','nfl',2026,'2027-01-02T18:00:00.000Z','A','E',0,23,20,-7.0,44.0)")
    tables = own_line.tables(conn)
    row = tables["Own_Lines"].iloc[0]
    assert row["lean_spread"] == "home" and row["result_spread"] == "loss" and row["ml_home"] < -300
    assert row["lean_total"] == "over" and row["result_total"] == "loss"
    summary = tables["Own_Line_Summary"].set_index("league").loc["nfl"]
    assert summary["games"] == 1 and summary["spread_losses"] == 1 and summary["close_spread_error"] == 4.0
    assert summary["spread_error"] == pytest.approx(abs(3 + first[0][0]), abs=0.01)


def test_tables_without_the_tables_are_empty(conn):
    tables = own_line.tables(conn)
    assert list(tables["Own_Lines"].columns) == own_line.LINE_COLS and tables["Own_Lines"].empty
    assert tables["Own_Line_Summary"].empty
