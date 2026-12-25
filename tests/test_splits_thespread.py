"""Synthetic public charts only. No network, phone data, or image libraries required."""

import pytest
import requests

from actions_tracker import split_http, splits_thespread
from actions_tracker.analysis.draftkings import latest_market_splits
from actions_tracker.analysis.split_timeline import split_timeline
from actions_tracker.public_boards import BOARDS, collect_public_boards
from actions_tracker.public_split_store import public_split_history
from actions_tracker.thespread_chart import tickets

NOW = "2026-12-25T20:00:00Z"
GAME = dict(id=10, league="nfl", start_time="2026-12-25T21:30:00Z", away_name="Buffalo Bills",
            home_name="Denver Broncos", away_abbr="BUF", home_abbr="DEN")
IMAGE = "https://legacy.sportsinsights.com/BuildGraphs/SmallGraph.aspx/1-12/25/2026-105-spct-u.gif"
PAGE = f"""<div class="datarow">
<div class="time">Time 12/25<br>04:30 PM</div>
<div class="teams">Teams 105 - <span id="tmv">Buffalo Bills</span><br>
106 - <span id="tmh">Denver Broncos</span></div>
<div class="market"><img src="{IMAGE}"></div>
<div class="child-open">Open -1.5 -115 +1.5 -105</div>
<div class="child-current">Current -3 -110<br>+3 -108</div>
<img src="irrelevant-sch-u.gif"></div>"""


def chart(top="52", bottom="48", red=52):
    # Two labels in a 92x70 single-frame GIF. Literal LZW codes with clear codes
    # and a variable width (8 to 10 bits) spanning multiple data sub-blocks.
    glyphs = {"2": "4261594600", "4": "1814127f10", "5": "2c47453900", "8": "3649493600"}
    pixels = bytearray(92 * 70)
    pixels[2000:4000] = bytes([2]) * (20 * red) + bytes([3]) * (20 * (100 - red))
    for label, start in [(top, 250), (bottom, 5530)]:
        for x, mask in enumerate(bytes.fromhex("".join(glyphs[d] for d in label) + "000205722e5120")):
            for y in range(7):
                pixels[start + y * 92 + x] = (mask >> y) & 1
    stream = bytearray()
    buf = bits = 0
    width = 8
    for i, pixel in enumerate(pixels):
        if i % 500 == 0:
            buf |= 128 << bits
            bits += width
            width = 8
        buf |= pixel << bits
        bits += width
        if i % 500 + 130 == 1 << width:
            width += 1
        while bits >= 8:
            stream.append(buf & 255)
            buf >>= 8
            bits -= 8
    stream.extend((buf | (129 << bits)).to_bytes((bits + width + 7) // 8, "little"))
    header = bytes.fromhex("4749463839615c004600e60000 eeeeee 000000 ff0000 0000ff") + bytes(124 * 3)
    frame = bytes.fromhex("21f90401000000002c000000005c0046000007")
    chunks = [stream[i:i + 255] for i in range(0, len(stream), 255)]
    return header + frame + b"".join(bytes([len(c)]) + c for c in chunks) + b"\x00;"


def test_percentages_require_both_labels_and_consistent_colors():
    data = chart()
    assert tickets(data) == (52, 48)
    assert tickets(chart("48", "52", 48)) == (48, 52)
    for invalid in (chart("52", "42"), chart(red=40), data[:-3], data * 2, b"not a chart",
                    data[:6] + b"xx" + data[8:], data[:417] + b"bad" + data[420:]):
        with pytest.raises(ValueError):
            tickets(invalid)


@pytest.mark.parametrize("league,sport", [("nfl", 1), ("nba", 2), ("ncaaf", 11)])
def test_phone_collection_with_redirect_and_history(tmp_path, monkeypatch, league, sport):
    image = IMAGE.replace("/1-", f"/{sport}-")
    destination = image.replace("legacy.sportsinsights.com", "sportsinsights.actionnetwork.com")
    page = PAGE.replace(IMAGE, image)
    game = dict(GAME, league=league)
    expected = [52, 48]
    if league == "ncaaf":
        game.update(away_location="Illinois", home_location="North Carolina",
                    away_name="Illinois Fighting Illini", home_name="North Carolina Tar Heels")
        page = page.replace("Buffalo Bills", "North Carolina").replace("Denver Broncos", "Illinois (N)")
        expected.reverse()
    calls = []

    def get(url, **kwargs):
        assert kwargs["allow_redirects"] is False
        calls.append(url)
        response = requests.Response()
        response.status_code = 200
        response._content_consumed = True
        response._content = b""
        if url.startswith("https://www.thespread.com/"):
            response._content = page.encode()
        elif url == image:
            response.status_code = 301
            response.headers["Location"] = destination
        else:
            assert url == destination
            response._content = chart()
        return response

    monkeypatch.setattr(split_http.requests, "get", get)
    options = dict(boards={"thespread": BOARDS["thespread"]}, candidates={league: [game]})
    assert collect_public_boards(None, tmp_path, NOW, clock=lambda: NOW, **options) == 1
    assert calls[1:] == [image, destination]
    assert collect_public_boards(None, tmp_path, NOW, clock=lambda: GAME["start_time"], **options) == 0
    history = public_split_history(tmp_path, NOW)
    quote = latest_market_splits(history)[10, "spread"]
    assert quote["source_label"] == "TheSpread" and quote["provider"] == "Sports Insights"
    assert [s["tickets_pct"] for s in quote["sides"]] == expected
    assert [s["line"] for s in quote["sides"]] == ([3, -3] if league == "ncaaf" else [-3, 3])
    assert all(s["money_pct"] is None for s in quote["sides"])
    timeline = split_timeline([dict(game, game_id=10)], {"thespread": history}, NOW)
    points = timeline.iloc[0]["markets"]["spread"]["history"]["thespread"]
    sides = points[0][1]["sides"]
    assert [s["tickets_pct"] for s in sides] == expected
    assert all("money_pct" not in s for s in sides)


def test_unpadded_january_date_and_no_fallback_to_opening_line():
    page = PAGE.replace("12/25", "1/3").replace("2026", "2027").replace("Current", "Off")
    image = IMAGE.replace("12/25/2026", "1/3/2027")
    game = dict(GAME, start_time="2027-01-03T21:30:00Z")

    def read(url):
        if url.startswith("https://www.thespread.com/"):
            return page
        assert url == image
        return chart()

    rows = splits_thespread.fetch_splits([game], "2027-01-03T21:22:00Z", read)
    assert [r["line"] for r in rows] == [None, None]
    assert [r["tickets_pct"] for r in rows] == [52, 48]


@pytest.mark.parametrize("page", [PAGE * 2, PAGE.replace("04:30", "04:31"), PAGE.replace("Bills", "Bears"),
                                  PAGE.replace("2026", "2025"), PAGE.replace("105-spct", "106-spct"),
                                  PAGE.replace("spct", "sch"), PAGE.replace("tmv", "tmh"),
                                  PAGE.replace("legacy.sportsinsights.com", "example.com")])
def test_unverified_rows_never_fetch_images(page):
    def read(url):
        assert url.startswith("https://www.thespread.com/")
        return page

    assert not splits_thespread.fetch_splits([GAME], NOW, read)
    assert not splits_thespread.fetch_splits([GAME], GAME["start_time"], lambda url: pytest.fail(url))


def test_forbidden_chart_does_not_follow_arbitrary_redirects_or_retry(tmp_path, monkeypatch):
    calls = []

    def get(url, **kwargs):
        calls.append(url)
        response = requests.Response()
        response._content_consumed = True
        response.status_code = 301 if len(calls) == 1 else 403
        response.headers["Location"] = IMAGE.replace("legacy.sportsinsights.com", "example.com")
        return response

    monkeypatch.setattr(split_http.requests, "get", get)
    for code in (301, 403, 403):
        with pytest.raises(split_http.BoardError, match=str(code)):
            split_http.BoardReader(tmp_path)(IMAGE)
    assert calls == [IMAGE, IMAGE]
