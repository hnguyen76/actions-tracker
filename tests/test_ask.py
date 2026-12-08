"""The Hỏi Actions page: the analysis tables are condensed into a digest that is packaged inside one self-contained
page (a claude.ai Artifact asks Claude from it with the viewer's account: no API key, no server, no link data)."""

import json
import re
from pathlib import Path

import pandas as pd
import requests

from actions_tracker import ask
from actions_tracker.build_site import build_site

NOW = "2026-12-07T23:30:00.000Z"          # Monday 18:30 ET


def _tables():
    method = pd.DataFrame([
        {"game_id": 1, "league": "nfl", "market": "spread", "start_time": "2026-12-06T18:00:00.000Z", "et_date": "2026-12-06",
         "day_group": "T7-CN", "match": "BUF@NE", "votes": 5, "total_votes": 6, "method": "fade", "pick": "NE", "line": 8.5,
         "odds": -110.0, "stake_u": 1.0, "status": "graded", "result": "win"},
        {"game_id": 2, "league": "nba", "market": "total", "start_time": "2026-12-05T00:00:00.000Z", "et_date": "2026-12-04",
         "day_group": "T2-6", "match": "LAL@OKC", "votes": 5, "total_votes": 5, "method": "follow", "pick": "Over", "line": 221.5,
         "odds": -110.0, "stake_u": 1.0, "status": "graded", "result": "loss"}])
    equity = pd.DataFrame([
        {"sequence": 1, "et_date": "2026-12-04", "league": "nba", "market": "total", "result": "loss", "play_units": -1.0},
        {"sequence": 2, "et_date": "2026-12-06", "league": "nfl", "market": "spread", "result": "win", "play_units": 0.909}])
    return {
        "Decisions": pd.DataFrame([{"et_date": "2026-12-07", "start_time": "2026-12-08T01:15:00.000Z", "league": "nfl",
                                    "match": "PHI@LAC", "market": "spread", "action": "mine", "pick": "LAC +2,5",
                                    "stake_u": 1.0, "reason": "Cách của bạn: theo đám đông LAC 6/7"}]),
        "Decision_Method": method, "Method_Equity": equity,
        "Method_Equity_Summary": pd.DataFrame([{"n": 2, "wins": 1, "losses": 1, "pushes": 0, "win_pct": 0.5,
                                                "units": -0.091, "roi": -0.045, "max_drawdown": -1.0, "current_streak": 1}]),
        "Second_Half_Plays": pd.DataFrame([{"game_id": 1, "et_date": "2026-12-06", "league": "nfl", "start_time": "2026-12-06T18:00:00.000Z",
                                            "match": "BUF @ NE", "market": "spread", "pick": "BUF", "line": -2.5, "score_1h": "7-13",
                                            "score_2h": "17-10", "result": "win", "units": 0.4545, "recommended": True,
                                            "second_source": "ESPN"}]),
        "Second_Half_Strategy_Summary": pd.DataFrame([{"scope": "forward", "tracked": 1, "pending": 0, "wins": 1, "losses": 0,
                                                       "pushes": 0, "win_pct": 1.0, "units": 0.4545, "roi": 0.909}]),
        "Leaderboard": pd.DataFrame([{"rank": 1, "expert_name": "A <b>Sharp</b>", "n": 35, "wins": 26, "losses": 9, "pushes": 0,
                                      "win_pct": 0.743, "units": 15.2, "roi": 0.435}]),
        "Empty": pd.DataFrame(),
    }


def test_the_digest_holds_today_the_method_record_and_grids():
    k = ask.knowledge(_tables(), NOW)
    assert k["about"]["data_as_of_et"] == "2026-12-07 18:30 ET" and k["about"]["today_et"] == "2026-12-07"
    assert "Monday-Friday" in k["about"]["owner_method"]                   # the method text comes from the code
    today = k["today"]["decisions"]
    assert today["cols"][:4] == ["et_date", "time_et", "league", "match"]
    assert today["rows"][0][:7] == ["2026-12-07", "12-07 20:15", "nfl", "PHI@LAC", "spread", "mine", "LAC +2,5"]
    assert k["method"]["overall"]["wins"] == 1 and k["method"]["overall"]["units"] == -0.091
    by_day = k["method"]["by_day"]                                          # newest day first, units from the plays
    assert by_day["rows"] == [["2026-12-06", 1, 1, 0, 0, 1.0, 0.91], ["2026-12-04", 1, 0, 1, 0, 0.0, -1.0]]
    assert k["method"]["plays"]["rows"][0][:5] == ["2026-12-06", "nfl", "BUF@NE", "spread", "NE"]
    assert k["second_half"]["strategy_record"]["rows"] == [["forward", 1, 0, 1, 0, 0, 1.0, 0.455, 0.909]]
    assert k["rules"]["summary"]["rows"] == [] and k["soccer"]["second_half_plays"]["rows"] == []   # missing tables: empty


def test_long_lists_keep_their_newest_rows_and_say_so(monkeypatch):
    tables = _tables()
    one = tables["Decision_Method"].iloc[0].to_dict()
    tables["Decision_Method"] = pd.DataFrame([one | {"game_id": i, "start_time": f"2026-11-{i % 28 + 1:02d}T18:00:00.000Z"}
                                              for i in range(300)])
    plays = ask.knowledge(tables, NOW)["method"]["plays"]
    assert len(plays["rows"]) == ask.RECENT["method"] and plays["truncated"] is True
    big = ask.knowledge(tables, NOW)
    small = ask.fit(big, max_bytes=6000)                                    # an explicit cap trims the longest lists
    assert len(small["method"]["plays"]["rows"]) < ask.RECENT["method"]
    assert small["method"]["overall"]["wins"] == 1                          # totals are never cut


def test_the_page_packages_the_digest_safely_and_asks_claude_in_the_page(tmp_path):
    made = ask.build(_tables(), NOW, tmp_path / "ask" / "hoi-actions.html")
    page = (tmp_path / "ask" / "hoi-actions.html").read_text("utf-8")
    assert made["as_of"] == "2026-12-07 18:30 ET" and made["bytes"] < ask.MAX_BYTES
    assert page.lstrip().startswith("<title>Hỏi Actions</title>")           # an Artifact page: no doctype / html / body
    assert "<!doctype" not in page.lower() and "<body" not in page.lower()
    packed = re.search(r'<script id="knowledge" type="application/json">(.*?)</script>', page, re.S).group(1)
    assert "<" not in packed                                                # no tag can close the block early
    assert json.loads(packed)["experts"]["rows"][0][1] == "A <b>Sharp</b>"  # and the data reads back unchanged
    assert 'window.claude.use("sample")' in page and "cache: false" in page
    assert not re.search(r"sk-ant-|api[_-]?key|x-api-key", page, re.I)      # the viewer's Claude account answers
    assert "fetch(" not in page and "location.hash" not in page             # nothing comes from a link or a server


def test_the_dashboard_has_a_question_mark_that_opens_the_ask_page(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    link = re.search(r'<a class="btn icon-control ask-link"[^>]*>', html).group(0)
    assert f'href="{ask.ASK_URL}"' in link and 'target="_blank"' in link and 'rel="noopener noreferrer"' in link
    assert 'aria-label="Hỏi dữ liệu"' in link
    assert not (tmp_path / "site" / "ask.html").exists()                    # the Ask page is published as an Artifact


def test_tonight_packs_the_research_for_games_still_to_start_today():
    tables = _tables()
    tables["Upcoming_Board"] = pd.DataFrame([
        {"game_id": 9, "league": "nfl", "market": "spread", "start_time": "2026-12-08T01:15:00.000Z", "away_abbr": "DAL",
         "home_abbr": "SEA", "a_side": "away", "a_votes": 3, "a_line": 6.0, "b_side": "home", "b_votes": 1, "b_line": -6.0},
        {"game_id": 8, "league": "nba", "market": "spread", "start_time": "2026-12-07T23:00:00.000Z", "away_abbr": "MIA",
         "home_abbr": "IND", "a_side": "away", "a_votes": 1, "a_line": 4.5, "b_side": "home", "b_votes": 0, "b_line": None},
        {"game_id": 7, "league": "nfl", "market": "spread", "start_time": "2026-12-11T01:15:00.000Z", "away_abbr": "LAR",
         "home_abbr": "SF", "a_side": "away", "a_votes": 2, "a_line": 3.0, "b_side": "home", "b_votes": 2, "b_line": -3.0}])
    tables["Signals"] = pd.DataFrame([
        {"game_id": 9, "market": "spread", "side": "away", "tone": "🔴", "text": "Line chạy ngược bạn: mở +4,5 → nay +6"},
        {"game_id": 9, "market": "spread", "side": "away", "tone": "⚪", "text": "ESPN · Top 10 cầu thủ theo chỉ số mùa giải"}])
    tables["Research_Journal"] = pd.DataFrame([
        {"kind": "draftkings", "game_id": 9, "market": "spread", "side": "home", "line": -6.0, "odds": -111.0,
         "tickets_pct": 52.0, "money_pct": 57.0, "source_updated_at": "2026-12-07T23:05:05.000Z"},
        {"kind": "fliff", "game_id": 9, "market": "spread", "side": "home", "picks_pct": 42.0, "coins_pct": 36.0,
         "captured_at": "2026-12-07T23:18:00.000Z"},
        {"kind": "note", "et_date": "2026-11-30", "match": "CAR@TB", "title": "Bỏ qua", "method": "skip",
         "observation": "o", "hypothesis": "h", "follow_up": "f"}])
    t = ask.knowledge(tables, NOW)["tonight"]
    assert t["games"]["rows"] == [["20:15", "nfl", "DAL@SEA"]]              # started and later-day games are left out
    assert t["expert_board"]["rows"] == [["DAL@SEA", "spread", "away", 3, 6.0, "home", 1, -6.0]]
    assert t["signals"]["rows"] == [["DAL@SEA", "spread", "away", "🔴", "Line chạy ngược bạn: mở +4,5 → nay +6"]]
    assert t["public_splits"]["rows"] == [
        ["DAL@SEA", "draftkings", "spread", "home", -6.0, -111.0, 52.0, 57.0, "18:05"],
        ["DAL@SEA", "fliff", "spread", "home", None, None, 42.0, 36.0, "18:18"]]   # Fliff picks/coins read as shares
    assert t["research_notes"]["rows"][0][:3] == ["2026-11-30", "CAR@TB", "Bỏ qua"]
    assert "tracked only" in t["research_model"]


def test_the_page_runs_pick_toi_nay_by_itself_and_marks_research_plays_as_tracked(tmp_path):
    ask.build(_tables(), NOW, tmp_path / "p.html")
    page = (tmp_path / "p.html").read_text("utf-8")
    assert 'id="tonight"' in page and "Pick tối nay" in page and "else runPick(false);" in page
    assert 'status "THEO DÕI"' in page and "not a real-money recommendation" in page
    assert "saved.stamp === about.data_as_of_et" in page                    # one run for each data refresh


PICK = "PICK | DAL@SEA | Spread | DAL +6 | THEO DÕI | thấp\n---\n- DraftKings: SEA 52% vé, 57% tiền\nRủi ro: x"
ESPN = {
    "header": {"competitions": [{"competitors": [
        {"homeAway": "home", "team": {"id": "26", "abbreviation": "SEA"},
         "record": [{"type": "total", "summary": "6-5"}, {"type": "home", "summary": "4-2"}]},
        {"homeAway": "away", "team": {"id": "6", "abbreviation": "DAL"},
         "record": [{"type": "total", "summary": "5-7"}, {"type": "road", "summary": "3-2"}]}]}]},
    "predictor": {"homeTeam": {"id": "26", "gameProjection": "59.3"}, "awayTeam": {"id": "6", "gameProjection": "40.4"}},
    "boxscore": {"teams": [
        {"team": {"id": "6"}, "statistics": [{"name": "totalPointsPerGame", "displayValue": "31.3"},
                                              {"name": "yardsPerGameAllowed", "displayValue": "403.0"}]},
        {"team": {"id": "26"}, "statistics": [{"name": "totalPointsPerGame", "displayValue": "21.8"},
                                               {"name": "streak", "displayValue": "W2"}]}]},
    "lastFiveGames": [{"team": {"id": "6"}, "events": [
        {"gameDate": "2026-11-22T18:00Z", "atVs": "vs", "opponent": {"abbreviation": "TEN"}, "gameResult": "W", "score": "51-30"},
        {"gameDate": "2026-11-26T21:30Z", "atVs": "vs", "opponent": {"abbreviation": "PHI"}, "gameResult": "L", "score": "39-38"}]}],
    "leaders": [{"team": {"id": "6"}, "leaders": [
        {"name": "passingYards", "leaders": [{"displayValue": "3,340 YDS, 27 TD", "athlete": {"displayName": "Dak Prescott"}}]},
        {"name": "sacks", "leaders": []}]}],
    "injuries": [{"team": {"id": "6"}, "injuries": [
        {"status": "Out", "athlete": {"displayName": "Jake <b>Ferguson</b>", "position": {"abbreviation": "TE"}},
         "details": {"type": "Knee"}}]}],
}


class _Reply:
    status_code = 200

    def json(self):
        return ESPN


def _tonight_tables():
    tables = _tables()
    tables["Live_Games"] = pd.DataFrame([
        {"game_id": 9, "league": "nfl", "start_time": "2026-12-08T01:15:00.000Z", "away_abbr": "DAL", "home_abbr": "SEA",
         "espn_event_id": "401873108"},
        {"game_id": 8, "league": "nba", "start_time": "2026-12-07T23:00:00.000Z", "away_abbr": "MIA", "home_abbr": "IND",
         "espn_event_id": "401937103"}])                                    # already started: not asked for
    return tables


def test_both_teams_technique_comes_from_espn_for_the_games_still_to_start():
    tables, asked = _tonight_tables(), []

    def get(url, params=None, **_):
        asked.append((url, params))
        return _Reply()

    teams = ask.team_technique(tables, NOW, get)
    assert asked == [(ask.SUMMARY["nfl"], {"event": "401873108"})]         # one request for each game to come
    assert teams == [
        {"match": "DAL@SEA", "team": "DAL", "side": "away", "record": "5-7", "record_here": "3-2", "espn_win_pct": 40.4,
         "per_game": {"totalPointsPerGame": 31.3, "yardsPerGameAllowed": 403.0},
         "last_five": ["11-22 vs TEN W 51-30", "11-26 vs PHI L 39-38"],
         "leaders": ["passingYards: Dak Prescott 3,340 YDS, 27 TD"], "injuries": ["Jake <b>Ferguson</b> TE Out (Knee)"]},
        {"match": "DAL@SEA", "team": "SEA", "side": "home", "record": "6-5", "record_here": "4-2", "espn_win_pct": 59.3,
         "per_game": {"totalPointsPerGame": 21.8, "streak": "W2"}, "last_five": [], "leaders": [], "injuries": []}]
    assert ask.knowledge(tables, NOW, teams)["tonight"]["teams"] == teams

    def down(*_, **__):
        raise requests.ConnectionError("ESPN is down")

    assert ask.team_technique(tables, NOW, down) == []                      # the page is built all the same
    assert ask.knowledge(tables, NOW)["tonight"]["teams"] == []


def test_a_packaged_pick_shows_at_once_and_a_live_run_does_not_read_it(tmp_path):
    made = ask.build(_tonight_tables(), NOW, tmp_path / "p.html", get=lambda *_, **__: _Reply(),
                     pick=PICK + "\nDữ liệu đến {as_of}\n")
    assert made["teams"] == 2 and made["pick"] is True
    page = (tmp_path / "p.html").read_text("utf-8")
    raw = re.search(r'<script id="knowledge" type="application/json">(.*?)</script>', page, re.S).group(1)
    assert "<" not in raw and "Jake <b>Ferguson</b> TE Out (Knee)" in json.loads(raw)["tonight"]["teams"][0]["injuries"]
    assert json.loads(raw)["tonight"]["packaged_pick"] == PICK + "\nDữ liệu đến 2026-12-07 18:30 ET"
    assert page.index("runPick(false);                 //") < page.index('window.claude.use("sample")')   # before Claude
    assert "if (!kept && !sample) return;" in page and "packaged_pick: undefined" in page and "${PICK_DATA}" in page
    assert "tonight.teams" in page and 'starting "Technique:"' in page
    plain = ask.build(_tables(), NOW, tmp_path / "q.html", pick=PICK)       # no game tonight: nothing to package
    assert plain["pick"] is False and plain["teams"] == 0


def test_the_update_button_fires_the_owners_refresh_task_and_the_routine_is_documented(tmp_path):
    made = ask.build(_tonight_tables(), NOW, tmp_path / "p.html", get=lambda *_, **__: _Reply(), pick=PICK)
    page = (tmp_path / "p.html").read_text("utf-8")
    assert 'id="refresh"' in page and "Cập nhật" in page
    assert f'REFRESH_TASK = "{ask.REFRESH_TASK}"' in page and ask.TASK_PLACEHOLDER not in page
    assert 'window.claude.use("mcp")' in page and '"Claude Code Remote"' in page
    assert 'mcp.callTool(REMOTE, "fire_trigger", { trigger_id: REFRESH_TASK }' in page   # one fixed task, no free text
    assert re.fullmatch(r"trig_[A-Za-z0-9]+", ask.REFRESH_TASK)
    text = made["tonight"]                                                  # what `ask --tonight` prints
    assert text.splitlines()[0] == "data 2026-12-07 18:30 ET | games still to start today: 20:15 DAL@SEA"
    assert "## teams (ESPN)" in text and '"team": "DAL"' in text and "## packaged_pick" in text
    routine = (Path(__file__).parents[1] / "docs" / "ask-refresh.md").read_text("utf-8")
    assert ask.ASK_URL in routine and "--espn --tonight" in routine and "--pick" in routine
    assert "THEO DÕI" in routine and "{as_of}" in routine and "`capabilities`\n   omitted" in routine
