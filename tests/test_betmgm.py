from actions_tracker import betmgm


def option(name, odds=-110):
    return {"status": "Visible", "name": {"value": name}, "price": {"americanOdds": odds}}


def market(name, *options):
    return {"status": "Visible", "name": {"value": name}, "options": list(options)}


def test_parse_half_markets_selects_balanced_main_line_not_alternates():
    fixture = {"name": {"value": "Kent State @ Eastern Michigan"}, "optionMarkets": [
        market("1st half spread", option("Kent State +1.5", 155), option("Eastern Michigan -1.5", -210)),
        market("1st half spread", option("Kent State +3.5", -108), option("Eastern Michigan -3.5", -112)),
        market("1st half totals", option("Over 24.5", -105), option("Under 24.5", -125)),
        market("1st half totals", option("Over 23.5", -145), option("Under 23.5", 110)),
    ]}
    assert betmgm.parse_half_markets(fixture, "1st") == {"away": 3.5, "home": -3.5, "total": 24.5}


def test_parse_exact_second_half_and_ignore_full_game_live_markets():
    fixture = {"name": {"value": "Miami (OH) @ Western Michigan"}, "optionMarkets": [
        market("Spread", option("Miami (OH) -2.5"), option("Western Michigan +2.5")),
        market("Totals", option("Over 49.5"), option("Under 49.5")),
        market("2nd Half - Spread", option("Western Michigan +3.5", -108), option("Miami (OH) -3.5", -112)),
        market("2nd Half Totals", option("Over 25.5", -110), option("Under 25.5", -110)),
    ]}
    assert betmgm.parse_half_markets(fixture, "2nd") == {"away": -3.5, "home": 3.5, "total": 25.5}


def test_match_school_only_names_to_full_team_names_without_swapping_games():
    games = [
        {"id": 1, "start_time": "2026-11-25T00:00:00Z", "away_name": "Kent State Golden Flashes",
         "home_name": "Eastern Michigan Eagles"},
        {"id": 2, "start_time": "2026-11-25T00:05:00Z", "away_name": "Miami (OH) RedHawks",
         "home_name": "Western Michigan Broncos"},
    ]
    fixtures = [
        {"event_id": "6:49894", "commence_time": "2026-11-25T00:05:00Z", "away_name": "Miami (OH)",
         "home_name": "Western Michigan"},
        {"event_id": "6:49895", "commence_time": "2026-11-25T00:02:00Z", "away_name": "Kent State",
         "home_name": "Eastern Michigan"},
    ]
    matched = betmgm.match_fixtures(games, fixtures)
    assert matched[1]["event_id"] == "6:49895"
    assert matched[2]["event_id"] == "6:49894"


def test_feed_failure_is_empty_and_never_raises():
    def broken(*args, **kwargs):
        raise TimeoutError

    assert betmgm.fixture_index(broken, "ncaaf") == []
    assert betmgm.half_lines(broken, "ncaaf", [], "2nd") == {}


def test_fixture_index_selects_exact_nfl_and_nba_competitions():
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {"fixtures": []}

    def get(url, **kwargs):
        calls.append(kwargs["params"])
        return Response()

    assert betmgm.fixture_index(get, "nfl") == []
    assert betmgm.fixture_index(get, "nba") == []
    assert [(call["sportIds"], call["competitionIds"]) for call in calls] == [("11", "35"), ("7", "6004")]


def test_second_half_never_uses_odd_even_market_as_a_total():
    fixture = {"name": {"value": "Toledo @ Buffalo"}, "optionMarkets": [
        market("2nd Half Total Points Odd/Even", option("Odd"), option("Even")),
        market("Total", option("Over 48.5"), option("Under 48.5")),
    ]}
    assert betmgm.parse_half_markets(fixture, "2nd") == {"away": None, "home": None, "total": None}


def test_single_visible_betmgm_side_does_not_invent_opponent():
    fixture = {"name": {"value": "Michigan @ Ohio State"}, "optionMarkets": [{
        "name": {"value": "2nd Half Spread"}, "status": "Visible", "options": [
            {"name": {"value": "Ohio State -3.5"}, "status": "Visible"}]}]}
    assert betmgm.parse_half_markets(fixture, "2nd") == {"away": None, "home": -3.5, "total": None}


def test_in_play_games_shape_is_read_like_option_markets():
    # BetMGM in-play boards can list "games" with "results" instead of "optionMarkets" with "options".
    def result(name, odds=-110):
        return {"visibility": "Visible", "name": {"value": name}, "americanOdds": odds}
    fixture = {"name": {"value": "Oklahoma State @ Clemson"}, "games": [
        {"visibility": "Visible", "name": {"value": "Spread"}, "results": [result("Oklahoma State +5.5"), result("Clemson -5.5")]},
        {"visibility": "Visible", "name": {"value": "2nd Half Spread"},
         "results": [result("Oklahoma State -3.5", -112), result("Clemson +3.5", -108)]},
        {"visibility": "Visible", "name": {"value": "2nd Half Totals"}, "results": [result("Over 24.5"), result("Under 24.5")]},
        {"visibility": "Hidden", "name": {"value": "2nd Half Totals"}, "results": [result("Over 30.5"), result("Under 30.5")]},
    ]}
    assert betmgm.parse_half_markets(fixture, "2nd") == {"away": -3.5, "home": 3.5, "total": 24.5}
    assert "2nd Half Spread" in betmgm.market_names(fixture) and "2nd Half Totals" in betmgm.market_names(fixture)


def test_half_lines_notes_what_the_board_had_for_every_game():
    class Response:
        status_code = 200

        def __init__(self, body):
            self.body = body

        def json(self):
            return self.body

    def get(url, **kwargs):
        if url.endswith("/fixtures"):
            return Response({"fixtures": [{"id": "6:1", "startDate": "2026-12-29T22:30:00Z",
                                           "name": {"value": "Oklahoma State @ Clemson"}}]})
        return Response({"fixture": {"name": {"value": "Oklahoma State @ Clemson"},
                                     "optionMarkets": [market("Spread", option("Oklahoma State +5.5"))]}})

    games = [{"id": 7, "start_time": "2026-12-29T22:30:00Z", "away_name": "Oklahoma State Cowboys",
              "home_name": "Clemson Tigers"},
             {"id": 8, "start_time": "2026-12-29T22:30:00Z", "away_name": "Houston Cougars", "home_name": "Oregon Ducks"}]
    notes = {}
    lines = betmgm.half_lines(get, "ncaaf", games, "2nd", notes=notes)
    assert lines == {7: {"away": None, "home": None, "total": None}}
    assert notes[7] == {"fixtures": 1, "event_id": "6:1", "board": True, "markets": ["Spread"]}
    assert notes[8] == {"fixtures": 1, "event_id": None, "board": False, "markets": []}
