"""Postseason fixtures use ESPN team orientation, playoff seeds and game status."""

import pytest

from actions_tracker.postseason import schedule_rows

NOW = "2026-12-28T07:18:00Z"


def event(number, week=1, kind=3, headline="", year=2026):
    return {
        "id": number, "season": {"year": year, "type": kind}, "week": {"number": week},
        "date": "2026-12-31T00:30Z", "status": {"type": {"state": "pre", "shortDetail": "12/30 - 7:30 PM EST"}},
        "competitions": [{
            "timeValid": True, "venue": {"fullName": "State Farm Stadium", "address": {"city": "Glendale", "state": "AZ"}},
            "broadcasts": [{"names": ["TNT"]}, {"names": ["TNT"]}],
            "notes": [{"headline": headline}] if headline else [],
            "competitors": [
                {"homeAway": "home", "team": {"id": "254", "abbreviation": "UTAH"},
                 "curatedRank": {"current": 2}, "score": "0"},
                {"homeAway": "away", "team": {"id": "2390", "abbreviation": "MIA"},
                 "curatedRank": {"current": 7}, "score": "0"},
            ],
        }],
    }


def test_cfp_rounds_skip_other_bowls_and_prior_seasons():
    first = event(1, headline="College Football Playoff First Round Game")
    first["date"] = "2026-12-20T00:30Z"
    first["status"]["type"] = {"state": "post", "completed": True, "shortDetail": "Final/2OT"}
    home, away = first["competitions"][0]["competitors"]
    home["score"], away["score"] = "35", "33"
    quarter = event(2, headline="College Football Playoff Quarterfinal at the Vrbo Fiesta Bowl")
    semi = event(3, headline="College Football Playoff Semifinal at the Capital One Orange Bowl")
    semi["date"] = "2027-01-15T00:30Z"
    title = event(4, headline="College Football Playoff National Championship Presented by AT&T")
    title["date"] = "2027-01-26T00:30Z"
    games = [title, semi, quarter, first, event(5, headline="Holiday Bowl"),
             event(6, year=2025, headline="College Football Playoff First Round Game")]
    rows = schedule_rows("ncaaf", {"events": games}, 2026, NOW)
    assert [r["round"] for r in rows] == ["first", "quarter", "semi", "title"]
    assert rows[0]["state"] == "final" and rows[0]["detail"] == "Final/2OT"
    assert (rows[0]["away_score"], rows[0]["home_score"]) == (33, 35)
    assert rows[1] == {
        "league": "ncaaf", "event_id": "2", "round": "quarter", "start_time": "2026-12-31T00:30:00.000Z",
        "time_valid": True, "headline": "Vrbo Fiesta Bowl", "venue": "State Farm Stadium",
        "location": "Glendale, AZ", "tv": "TNT", "state": "scheduled", "detail": "12/30 - 7:30 PM EST",
        "away_id": "2390", "home_id": "254", "away_abbr": "MIA", "home_abbr": "UTAH",
        "away_seed": 7, "home_seed": 2, "away_score": None, "home_score": None, "captured_at": NOW,
    }
    assert rows[2]["headline"] == "Capital One Orange Bowl"


@pytest.mark.parametrize("week", [4, 5])
def test_nfl_run_in_and_postseason_do_not_include_pro_bowl_or_earlier_weeks(week):
    flex = event(18, 18, kind=2, headline="Flex Game: 1/9 or 1/10")
    flex["competitions"][0]["timeValid"] = False
    games = [event(15, 15, 2), event(16, 16, 2), event(17, 17, 2), flex,
             event(19, 1), event(20, 2), event(21, 3, headline="AFC Championship"),
             event(22, 4, headline="Pro Bowl Games"), event(23, week, headline="Super Bowl LXI")]
    rows = schedule_rows("nfl", {"events": games}, 2026, NOW)
    assert [r["round"] for r in rows] == ["week16", "week17", "week18", "wildcard", "divisional",
                                          "conference", "superbowl"]
    assert rows[2]["time_valid"] is False and rows[2]["headline"] == "Flex Game: 1/9 or 1/10"
    assert all(r["home_seed"] is r["away_seed"] is None for r in rows)


def test_cfp_placeholders_have_no_team_or_seed_and_unranked_is_not_a_seed():
    game = event(12, headline="College Football Playoff Semifinal at the Allstate Sugar Bowl")
    home, away = game["competitions"][0]["competitors"]
    away.update(team={"id": "-2", "abbreviation": "TBD"}, curatedRank={"current": 99})
    home["curatedRank"] = {"current": 13}
    row, = schedule_rows("ncaaf", {"events": [game]}, 2026, NOW)
    assert row["away_abbr"] == "TBD"
    assert row["away_id"] is row["away_seed"] is row["home_seed"] is None


def test_malformed_events_do_not_hide_valid_games_or_duplicate_scores():
    game = event(9, 16, 2)
    game["status"]["type"] = {"state": "in", "shortDetail": "12:00 - 1st"}
    game["competitions"][0]["competitors"][0]["score"] = "7"
    bad = event(10, 16, 2)
    bad["competitions"][0]["competitors"].pop()
    games = [None, {}, bad, game, event(9, 16, 2), event(11, 16, 2) | {"date": "invalid"}]
    row, = schedule_rows("nfl", {"events": games}, 2026, NOW)
    assert (row["state"], row["away_score"], row["home_score"]) == ("live", 0, 7)
    assert schedule_rows("nfl", {"events": None}, 2026, NOW) == []
