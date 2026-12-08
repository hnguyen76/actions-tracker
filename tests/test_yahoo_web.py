import json
import sqlite3

import pytest

from actions_tracker import yahoo_web as yahoo


URL = "https://sports.yahoo.com/nfl/dallas-cowboys-seattle-seahawks-20261207026/"
KICKOFF = "2026-12-08T01:15:00.000Z"
NOW = "2026-12-07T23:18:00.000Z"
KEY = ("DAL", "SEA", yahoo._utc(KICKOFF))


def board(*items):
    payload = "99:" + json.dumps({"props": {"gameDetails": list(items)}}) + "\n"
    half = len(payload) // 2
    return "".join(f"<script>self.__next_f.push({json.dumps([1, part])})</script>"
                   for part in (payload[:half], payload[half:]))


def game():
    def team(code, team_id):
        return {"abbreviation": code, "teamId": team_id}

    def option(team_id, kind, points, price, bets, money):
        return {"status": "AVAILABLE", "teamIds": [team_id] if team_id else [],
                "optionDetails": [{"key": kind, "value": points}] if kind else [],
                "americanOdds": price, "wagerPercentage": bets, "stakePercentage": money}

    def bet(kind, *quotes):
        return {"provider": "ACTION_NETWORK", "eventState": "PREGAME", "status": "AVAILABLE",
                "type": kind, "options": list(quotes)}

    return {
        "gameId": "nfl.g.20261207026", "status": "PREGAME", "alias": {"url": URL},
        "awayTeam": team("DAL", "nfl.t.6"), "homeTeam": team("SEA", "nfl.t.26"),
        "startTime": "2026-12-07T17:15:00-08:00",
        "bets": [bet("SPREAD", option("nfl.t.26", "points", "-6", -110, "35.8", "40.59"),
                     option("nfl.t.6", "points", "6", -108, "64.2", "59.41")),
                 bet("MONEY_LINE", option("nfl.t.26", None, None, -274, "81.74", "58.88"),
                     option("nfl.t.6", None, None, 212, "18.26", "41.12")),
                 bet("OVER_UNDER", option(None, "over", "51.5", -104, "69.86", "81.0"),
                     option(None, "under", "51.5", -114, "30.14", "19.0"))],
    }


def test_verifiable_market_pairs_only():
    item = game()
    rows = yahoo.parse_yahoo_game(board(item, item), KEY, URL)
    assert len(rows) == 6
    assert rows[0] == {"market": "spread", "side": "away", "line": 6.0, "odds": -108,
                       "tickets_pct": 64.2, "money_pct": 59.41}
    assert len(yahoo.parse_yahoo_game(board(item), ("SEA", "DAL", KEY[2]), URL)) == 0
    item["bets"][0]["eventState"] = "LIVE"
    item["bets"][1]["provider"] = "UNVERIFIED"
    item["bets"][2]["options"][1]["optionDetails"][0]["value"] = "50.5"
    assert not yahoo.parse_yahoo_game(board(item), KEY, URL)


@pytest.mark.parametrize("mutation", ["coefficients", "missing", "inactive", "bad_spread", "ambiguous"])
def test_corrupt_or_conflicting_market_omitted(mutation):
    item = game()
    spread = item["bets"][0]
    if mutation == "coefficients":
        spread["options"][0]["wagerPercentage"] = "100"
    elif mutation == "missing":
        del spread["options"][0]["stakePercentage"]
    elif mutation == "inactive":
        spread["options"][1]["status"] = "CLOSED"
    elif mutation == "bad_spread":
        spread["options"][1]["optionDetails"][0]["value"] = "-6"
    else:
        other = game()["bets"][0]
        other["options"][1]["americanOdds"] = 100
        item["bets"].append(other)
    assert {r["market"] for r in yahoo.parse_yahoo_game(board(item), KEY, URL)} == {"ml", "total"}


def test_collection_filters_game_urls_and_respects_postfetch_kickoff(tmp_path):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE games(id, away_abbr, home_abbr, start_time, status, league)")
    conn.execute("INSERT INTO games VALUES(291021,'DAL','SEA',?,'scheduled','nfl')", (KICKOFF,))
    other = game()
    other["alias"]["url"] = "https://example.org/nfl/foo-20261207026/"
    matched = game()
    index = board(other, matched, matched)
    calls = []

    def get_text(url):
        calls.append(url)
        return {URL: board(matched), yahoo.BOARD_URL: index}[url]

    def collect(clock):
        return yahoo.collect_yahoo_splits(conn, tmp_path, NOW, get_text=get_text, clock=lambda: clock)

    assert collect(KICKOFF) == 0
    assert collect(NOW) == 3
    assert calls == [yahoo.BOARD_URL, URL] * 2
    assert collect("2026-12-07T23:20:00Z") == 0
    assert (tmp_path / "private" / "yahoo_splits.sqlite3").exists()
    conn.execute("CREATE TABLE live_scores(game_id,state)")
    conn.execute("INSERT INTO live_scores VALUES(291021,'in')")
    calls.clear()
    assert collect(NOW) == 0
    assert calls == []


@pytest.mark.parametrize(("league", "event", "away", "home"), [
    ("nba", "2026120829", "SA", "MEM"), ("ncaaf", "202612120097", "NAVY", "ARMY")])
def test_nba_and_college_game_identification_and_archive(tmp_path, league, event, away, home):
    from actions_tracker.yahoo_splits import yahoo_history

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute("CREATE TABLE games(id, away_abbr, home_abbr, start_time, status, league)")
    connection.execute("INSERT INTO games VALUES(99,?,?,?,'scheduled',?)", (away, home, KICKOFF, league))
    item = game()
    url = f"https://sports.yahoo.com/{league}/visiting-team-home-team-{event}/"
    item.update(gameId=f"{league}.g.{event}", alias={"url": url})
    item["awayTeam"]["abbreviation"], item["homeTeam"]["abbreviation"] = away, home
    docs = {url: board(item), yahoo._BOARDS[league]: board(item)}
    assert not yahoo.parse_yahoo_game(board(item), KEY, url, "nfl")
    assert yahoo.collect_yahoo_splits(connection, tmp_path, NOW, get_text=docs.__getitem__, clock=lambda: NOW) == 3
    rows = yahoo_history(tmp_path, NOW)
    assert len(rows) == 6
    assert {(r["league"], r["game_id"], r["source_url"]) for r in rows} == {(league, 99, url)}
    connection.close()
