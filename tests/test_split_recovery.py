"""Public board recovery without hitting the network or the device archive."""
import json

import pytest
import requests

from actions_tracker import split_http, splits_covers, splits_vsin
from actions_tracker.analysis.draftkings import latest_market_splits
from actions_tracker.covers_matchups import fetch_matchups
from actions_tracker.public_boards import BOARDS, collect_public_boards
from actions_tracker.public_split_store import public_split_history

GAME = dict(id=13, away_name="Houston Texans", home_name="Philadelphia Eagles", league="nfl",
            start_time="2026-12-25T01:15:00Z", away_abbr="HOU", home_abbr="PHI")
NOW = "2026-12-24T23:38:00.000Z"
BASE = "https://www.covers.com/sport/football/nfl/matchup/380133"
EVENT = dict(identifier=380133, awayTeam={"name": GAME["away_name"]}, homeTeam={"name": GAME["home_name"]},
             startDate=GAME["start_time"], eventStatus="https://schema.org/EventScheduled",
             **{"@id": BASE + "#event", "@type": "SportsEvent"})
NOTICE = "<h1>Site contests <b>paused</b></h1>"


def response(code, text="", **headers):
    r = requests.Response()
    r.status_code = code
    r.headers.update(headers)
    r._content, r._content_consumed, r.encoding = text.encode(), True, "utf-8"
    return r


def event(data):
    return '<script type="application/ld&#x2B;json">' + json.dumps(data) + '</script>'


def card(name, left="HOU", right="PHI"):
    return f"""<section class="covers-CoversTeamPage-GamePick">
        <div class="covers-CoversPicks-marketName">{name}</div>
        <span class="th-label">{left}</span><span class="th-label">{right}</span>
        <div class="consensus-pick-progressBar">
          <div class="pick-team-away"><progress value="64" max="100">64%</progress></div>
          <div class="pick-team-home"><progress value="36" max="100">36%</progress></div>
        </div></section>"""


DETAIL = (event(dict(EVENT, startDate="12/25/2026 01:15:00 &#x2B;00:00")).replace("</script>", "}</script>") +
          '<section id="consensus_picks">' + card("Spread") + card("Total", "Over", "Under") +
          card("Moneyline") + '</section><section id="props">' + card("Spread") + '</section>')


def test_contests_maintenance_uses_picks_only_and_isolates_circa_error(tmp_path, monkeypatch, caplog):
    calls = []

    def get(url, **kw):
        calls.append(url)
        assert not kw["allow_redirects"]
        if url == splits_vsin.SOURCE_URL:
            return response(403, "private details")
        if url == splits_covers.URLS["spread"]:
            return response(503, NOTICE)
        if url == "https://www.covers.com/picks/nfl":
            return response(200, event(EVENT) + "</head>")
        assert url == BASE + "/picks"
        return response(200, DETAIL)

    monkeypatch.setattr(requests, "get", get)
    for n in (3, 0):
        assert collect_public_boards(None, tmp_path, NOW, boards={k: BOARDS[k] for k in ("covers", "circa")},
                                     clock=lambda: NOW, candidates={"nfl": [GAME]}) == n
    assert calls.count(splits_covers.URLS["spread"]) == calls.count(splits_vsin.SOURCE_URL) == 1
    assert calls.count(BASE + "/picks") == 2
    assert "HTTP 403" in caplog.text and "HTTP 503" in caplog.text and "private details" not in caplog.text
    splits = latest_market_splits(public_split_history(tmp_path, NOW))
    assert set(splits) == {(13, m) for m in ("ml", "total", "spread")}
    for quote in splits.values():
        assert [s["picks_pct"] for s in quote["sides"]] == [64, 36]
        assert all(s.get(k) is None for s in quote["sides"]
                   for k in ("tickets_pct", "money_pct", "line", "odds", "pick_count"))


@pytest.mark.parametrize("old,new", [
    ("01:15", "01:16"), ("Houston Texans", "Dallas Cowboys"), ("380133", "380134"),
    ("EventScheduled", "EventCancelled"), ('value="36"', 'value="37"'), ("64%", "65%"),
    ('max="100"', 'max="101"'), ("consensus_picks", "other"),
])
def test_wrong_matchup_or_invalid_percentages_are_never_published(old, new):
    def get(url):
        return DETAIL.replace(old, new) if url.endswith("/picks") else event(EVENT)
    assert not fetch_matchups([GAME], NOW, "nfl", get)


def test_bad_side_labels_and_inconsistent_rounding_only_discard_affected_market():
    detail = DETAIL.replace(">HOU<", ">PHI<")
    rows = fetch_matchups([GAME], NOW, "nfl", lambda url: detail if url.endswith("/picks") else event(EVENT))
    assert [r["side"] for r in rows] == ["over", "under"]
    bad = DETAIL.replace("36", "37")
    assert not fetch_matchups([GAME], NOW, "nfl", lambda url: bad if url.endswith("/picks") else event(EVENT))


def test_429_obeys_retry_after_across_runs(tmp_path, monkeypatch):
    clock = [1000]
    monkeypatch.setattr(split_http.time, "time", lambda: clock[0])
    responses = iter([response(429, **{"Retry-After": "3600"}), response(200, "back")])
    monkeypatch.setattr(requests, "get", lambda *a, **kw: next(responses))
    for clock[0] in (1000, 4500):
        with pytest.raises(split_http.BoardError, match="HTTP 429"):
            split_http.BoardReader(tmp_path)(splits_vsin.SOURCE_URL)
    clock[0] = 4601
    assert split_http.BoardReader(tmp_path)(splits_vsin.SOURCE_URL) == "back"


@pytest.mark.parametrize("code", [502, 504])
def test_retry_once_for_gateway_errors(monkeypatch, code):
    monkeypatch.setattr(split_http.time, "sleep", lambda _: None)
    responses = iter([response(code), response(200, "board")])
    monkeypatch.setattr(requests, "get", lambda *a, **kw: next(responses))
    assert split_http.BoardReader()(splits_vsin.SOURCE_URL) == "board"


@pytest.mark.parametrize("code", [403, 429, 503])
def test_no_matchup_fallback_on_refusal_or_unknown_outage(monkeypatch, code):
    calls = []

    def get(url, **kw):
        calls.append(url)
        return response(code, "access unavailable")

    monkeypatch.setattr(requests, "get", get)
    assert not splits_covers.fetch_splits([GAME], NOW)
    assert calls == [splits_covers.URLS["spread"]]
