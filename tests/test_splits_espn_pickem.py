from datetime import datetime

import pytest

from actions_tracker.splits_espn_pickem import fetch_splits

NOW = "2026-12-08T00:05:42Z"
GAME = {"id": 291021, "league": "nfl", "away_abbr": "DAL", "home_abbr": "SEA",
        "season": 2026, "week": 13, "start_time": "2026-12-08T01:15:00Z"}
KICKOFF = int(datetime.fromisoformat(GAME["start_time"]).timestamp() * 1000)


def payload():
    def outcome(team, position, counts):
        return {"subType": position, "abbrev": team, "choiceCounters": [
            {"scoringFormatId": fmt, "count": count, "percentage": count / total}
            for fmt, count, total in zip((7, 3, 1, 2), counts, (8640, 102550, 596634, 52216))]}
    return {"key": "nfl-pickem-2026", "gameType": "PICKEM", "requestedScoringPeriodId": 13,
            "propositions": [{"type": "COMPETITION", "status": "OPEN", "date": KICKOFF, "lockDate": KICKOFF,
                              "spread": -6.5, "possibleOutcomes": [
                                  outcome("SEA", "HOME", (4748, 58341, 508324, 45733)),
                                  outcome("DAL", "AWAY", (3892, 44209, 88310, 6483))]}]}


def collect(doc, games=(GAME,), now=NOW):
    return fetch_splits(games, now, lambda _: doc)


def test_only_standard_pools_map_to_moneyline_and_signed_contest_spread():
    urls = []
    def read(url):
        urls.append(url)
        return payload()
    rows = fetch_splits([GAME], NOW, read)
    assert urls == ["https://gambit-api.fantasy.espn.com/apis/v1/challenges/nfl-pickem-2026?scoringPeriodId=13"]
    assert [(r["market"], r["side"], r["picks_pct"], r["pick_count"], r["line"]) for r in rows] == [
        ("ml", "away", 14.80, 88310, None), ("ml", "home", 85.20, 508324, None),
        ("spread", "away", 43.11, 44209, 6.5), ("spread", "home", 56.89, 58341, -6.5)]
    assert all(r["tickets_pct"] is None and r["money_pct"] is None and r["odds"] is None
               and r["game_id"] == GAME["id"] and r["source"] == "espn_pickem" for r in rows)


@pytest.mark.parametrize("change", [{"status": "COMPLETE"}, {"lockDate": KICKOFF - 7200000}, {"date": KICKOFF + 1000},
                                    {"dateTBD": True}, {"bye": True}])
def test_requires_open_unlocked_matching_timed_contest(change):
    data = payload()
    data["propositions"][0].update(change)
    assert not collect(data)


def test_rejects_wrong_team_period_or_ambiguous_match():
    assert not collect(payload(), games=[dict(GAME, home_abbr="LAR")])
    assert not collect(payload(), games=[dict(GAME, week=14)])
    assert not collect(payload(), games=[dict(GAME, status="live")])
    assert not collect(payload(), games=[GAME, dict(GAME, id=291022)])
    assert not collect(payload(), now=GAME["start_time"])
    assert not collect(dict(payload(), key="college-football-pickem-2026"))


def test_incomplete_counter_or_line_only_drops_affected_market():
    data = payload()
    outcomes = data["propositions"][0]["possibleOutcomes"]
    outcomes[0]["choiceCounters"][1]["count"] = 500
    assert [r["market"] for r in collect(data)] == ["ml", "ml"]
    outcomes[0]["choiceCounters"].pop(2)
    assert not collect(data)
    data = payload()
    data["propositions"][0]["spread"] = None
    assert [r["market"] for r in collect(data)] == ["ml", "ml"]


def test_zero_share_valid_and_complements_survive_two_decimal_rounding():
    data = payload()
    for outcome, count in zip(data["propositions"][0]["possibleOutcomes"], (127, 1)):
        for counter in outcome["choiceCounters"]:
            if counter["scoringFormatId"] == 1:
                counter.update(count=count, percentage=count / 128)
            elif counter["scoringFormatId"] == 3:
                votes = int(count > 1)
                counter.update(count=votes, percentage=float(votes))
    rows = collect(data)
    assert sum(r["picks_pct"] for r in rows if r["market"] == "ml") == 100
    assert [r["picks_pct"] for r in rows if r["market"] == "spread"] == [0, 100]
