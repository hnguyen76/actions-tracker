import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from actions_tracker.build_site import build_site


def _data(html):
    return json.loads(re.search(r"const DATA = (.*?);\n", html, re.S).group(1))


def test_embeds_json_and_copies_xlsx(tmp_path):
    x = tmp_path / "r.xlsx"
    x.write_bytes(b"x")
    t = {"Upcoming": pd.DataFrame([{"game_id": np.int64(1), "majority_pct": float("nan"), "heavy": np.bool_(True),
                                    "note": "</script>"}])}
    out = build_site(t, [{"league": "nfl", "last_success_at": "t"}], tmp_path / "site", x, "2026-11-09T00:00:00Z")
    html = out.read_text("utf-8")
    d = _data(html)
    row = d["tables"]["Upcoming"][0]
    assert row["majority_pct"] is None and row["game_id"] == 1 and row["heavy"] is True
    assert d["generated_at"] == "2026-11-09T00:00:00Z" and d["league_status"][0]["league"] == "nfl"
    assert "</script>" not in html.split("const DATA = ")[1].split(";\n")[0]
    assert (tmp_path / "site" / "actions_report.xlsx").exists()
    assert 'name="robots" content="noindex, nofollow, noarchive, nosnippet, noimageindex"' in html
    assert 'name="googlebot" content="noindex, nofollow, noarchive, nosnippet, noimageindex"' in html
    assert 'name="referrer" content="no-referrer"' in html and "Content-Security-Policy" in html
    assert "chart.umd.min.js" in html and 'integrity="sha384-' in html
    assert "fonts.googleapis.com" not in html and "fonts.gstatic.com" not in html
    assert 'data-goatcounter="https://hieumercer.goatcounter.com/count"' in html
    assert (tmp_path / "site" / "robots.txt").read_text("utf-8") == "User-agent: *\nDisallow: /\n"
    headers = (tmp_path / "site" / "_headers").read_text("utf-8")
    assert "X-Robots-Tag: noindex, nofollow, noarchive" in headers
    assert "X-Content-Type-Options: nosniff" in headers


def test_empty_tables_render(tmp_path):
    out = build_site({}, [], tmp_path / "s", None, "t")
    html = out.read_text("utf-8")
    assert "Chưa có dữ liệu" in html
    assert _data(html)["tables"] == {}


def test_pregame_archive_is_versioned_lazy_asset_and_research_stays_private(tmp_path):
    secret = "private journal entry"
    archive = [{"game_id": 42, "market": "spread", "snapshot_json": '{"news":["old news"]}'}]
    tables = {"Pregame_Snapshots": pd.DataFrame(archive),
              "Research_Journal": pd.DataFrame([{"hypothesis": secret}])}
    out = build_site(tables, [], tmp_path / "site", None, "t")
    page = out.read_text("utf-8")
    data = _data(page)
    name = data["table_files"]["Pregame_Snapshots"]
    assert re.fullmatch(r"pregame-snapshots-[0-9a-f]{20}\.json", name)
    assert "Pregame_Snapshots" not in data["tables"]
    assert "old news" not in page and secret not in page
    assert json.loads((out.parent / name).read_text("utf-8")) == archive
    assert secret not in (out.parent / name).read_text("utf-8")
    assert secret in (out.parent / "_worker.js").read_text("utf-8")
    assert (out.parent / "snapshot-loader.js").is_file()
    tables["Pregame_Snapshots"].at[0, "snapshot_json"] = '{"news":["new news"]}'
    data2 = _data(build_site(tables, [], out.parent, None, "t2").read_text("utf-8"))
    name2 = data2["table_files"]["Pregame_Snapshots"]
    assert name2 != name and (out.parent / name2).is_file()
    assert not (out.parent / name).exists()


def test_research_journal_is_worker_gated_and_not_embedded_in_public_page(tmp_path):
    secret = "private hypothesis that must not be public"
    tables = {"Research_Journal": pd.DataFrame([{
        "entry_id": "note-1", "et_date": "2026-11-30", "title": "Private note", "hypothesis": secret,
    }])}
    out = build_site(tables, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    worker = (out.parent / "_worker.js").read_text("utf-8")

    assert "Research_Journal" not in _data(html)["tables"]
    assert secret not in html and "2014" not in html
    assert secret in worker and 'const PIN="2014"' in worker
    assert 'url.pathname==="/api/research"' in worker and "env.ASSETS.fetch(request)" in worker
    assert '"cache-control":"no-store, private"' in worker and "15*60*1000" in worker


@pytest.mark.parametrize("source,shares", [
    ("draftkings", {"tickets_pct": 0, "money_pct": 93}),
    ("fliff", {"picks_pct": 34, "coins_pct": 43}),
    ("yahoo", {"tickets_pct": 41, "money_pct": 53}),
    ("public_split", {"split_source": "covers", "sample_type": "community", "picks_pct": 46}),
])
def test_split_history_round_trips_only_through_unlocked_worker(tmp_path, source, shares):
    if shutil.which("node") is None:
        pytest.skip("Node.js is required to exercise the Pages Worker")
    rows = [
        {"kind": "note", "title": "tình huống riêng"},
        {"kind": source, "match": "DAL@SEA", "side": "home", **shares},
    ]
    out = build_site({"Research_Journal": pd.DataFrame(rows)}, [], tmp_path / "site", None, "now")
    for path in out.parent.iterdir():
        if path.name != "_worker.js":
            assert b"DAL@SEA" not in path.read_bytes()
    worker = tmp_path / "worker.mjs"
    shutil.copy(out.parent / "_worker.js", worker)
    script = """
      const {default: worker} = await import('./worker.mjs');
      async function call(method, pin) {
        const options = method === 'POST' ? {method, body: JSON.stringify({pin})} : {method};
        const response = await worker.fetch(new Request('https://site.test/api/research', options), {});
        return {status: response.status, body: await response.json(), cache: response.headers.get('cache-control')};
      }
      console.log(JSON.stringify([await call('GET'), await call('POST', 'wrong'), await call('POST', '2014')]));
    """
    result = subprocess.run(["node", "--input-type=module", "-e", script], check=True, cwd=tmp_path,
                            capture_output=True, text=True, timeout=10)
    missing, denied, unlocked = json.loads(result.stdout)
    assert missing["status"] == 404 and denied["status"] == 401
    assert "rows" not in missing["body"] and "rows" not in denied["body"]
    assert unlocked["status"] == 200 and "no-store" in unlocked["cache"]
    assert unlocked["body"]["rows"][0]["title"] == rows[0]["title"]
    assert unlocked["body"]["rows"][1] == rows[1]


def test_research_tab_has_locked_mobile_navigation_and_private_fetch(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")

    assert 'data-tab="research"' in html and 'id="tab-research"' in html
    assert '"research", "traffic"]' in html and 'id="research-form"' in html
    assert 'type="password" inputmode="numeric" pattern="[0-9]{4}" maxlength="4"' in html
    assert 'fetch("/api/research", { method: "POST", cache: "no-store"' in html
    assert "researchState.rows = null" in html and 'id="research-relock"' in html
    assert "Research_Journal" not in html
    assert ".research-lock" in css and ".research-journal" in css


def test_footer_credits_dellwood_digital(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'Developed by <a href="https://dellwooddigital.com/index.html#services"' in html
    assert 'target="_blank" rel="noopener noreferrer"><img src="dellwood-digital-logo.svg"' in html
    assert '>Dellwood Digital</a>' in html


def test_live_score_assets_are_published_with_dashboard(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    for asset in ("live-scores.js", "second-half.js", "scoreboard.js", "scoreboard.css", "dashboard.css"):
        assert asset in html
        assert (out.parent / asset).is_file()
    assert 'before && s.state === "live" ? withBroadcastFallback({ ...before, ...s }, before) : s' in html


def test_language_selector_supports_six_persisted_locales(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert html.index('src="i18n.js?v=') < html.index('src="scoreboard.js?v=')
    assert (out.parent / "i18n.js").is_file()
    assert 'id="language-select"' in html
    for locale in ("vi", "en", "zh", "es", "hi", "ko"):
        assert f'<option value="{locale}">' in html
    assert 'I18N.bindSelector("language-select")' in html
    assert "I18N.translateDOM(document)" in html and "I18N.observe(document.body)" in html
    assert 'toLocaleString(localeTag()' in html
    assert ".language-picker" in css and "justify-content: center" in css
    assert ".language-picker select { position: absolute; inset: 0" in css and "opacity: 0" in css


def test_chart_only_text_is_localized_before_drawing(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    # Canvas text cannot be fixed by the DOM observer after Chart.js draws it; SVG accessibility labels
    # likewise need to be correct as soon as the graphic is created.
    assert '"aria-label": tr("Win% theo phong độ lúc pick")' in html
    assert 'title: (items) => tr("Tuần từ {date}"' in html
    assert '"aria-label": tr(opts.ariaLabel || "Kèo đã qua theo mức đồng thuận")' in html
    assert 'tr("Dưới 75%: {record}"' in html and 'tr("Từ 75%: {record}"' in html


def test_locale_change_rerenders_locally_without_reset_or_fetch(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    assert 'window.addEventListener("actions:localechange", refreshLocaleUI)' in html
    assert 'render({ refreshLive: false })' in html
    assert 'options.refreshLive !== false && Date.now() - soccerLive.at' in html
    assert 'options.refreshLive !== false && !browserLive.busy' in html
    assert 'const left = Number(window.scrollX) || 0, top = Number(window.scrollY) || 0' in html
    assert 'window.scrollTo({ left, top, behavior: "instant" })' in html
    assert 'const emptyText = () => tr(EMPTY_TEXT)' in html
    assert 'const resultLabel = (res) => tr(RESULT_LABEL[res]' in html
    assert 'const series = SERIES.map((item) => ({ ...item, name: tr(item.name) }))' in html
    assert 'tr("Quét sau {time}", { time })' in html
    locale_block = html[html.index("function refreshLocaleUI()") : html.index('window.addEventListener("actions:localechange"')]
    assert "refreshData(" not in locale_block and "refreshLiveScores(" not in locale_block and "refreshSoccerLive(" not in locale_block
    assert "filters(" not in locale_block and "tabs(" not in locale_block
    assert locale_block.count("I18N.translateDOM(document)") == 0
    assert 'params.delete("t"); params.set("v", pendingReload)' in html


def test_auto_redraws_keep_the_reading_place(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    assert '<script src="reading-place.js?v=' in html and (tmp_path / "site" / "reading-place.js").exists()
    # New data, live scores and soccer polls redraw inside the keeper, so the text being read stays put.
    assert "keepReadingPlace(() => { header(); render(); })" in html
    assert "function updateLiveCard() { keepReadingPlace(drawLiveCard); }" in html
    assert "keepReadingPlace(renderSoccerLive)" in html
    # A new design reloads the page only near the top, or once the reader leaves or scrolls back up.
    assert "if (window.scrollY < 120) reloadToPending();" in html
    assert "if (pendingReload && window.scrollY < 40) reloadToPending();" in html
    assert "reloadToPending(); }" in html
    # Schedule cards carry a key so a card can be found again after games are added above it.
    assert '"data-key": "fixture-" + (game.schedule_id' in html


def test_language_picker_keeps_globe_visible_above_native_select(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (tmp_path / "site" / "dashboard.css").read_text("utf-8")
    select_at = html.index('<select id="language-select"')
    icon_at = html.index('<svg class="language-picker-icon"')
    assert select_at < icon_at
    assert ".language-picker > .language-picker-icon" in css
    assert "z-index: 2" in css and "pointer-events: none" in css
    assert ".language-picker select { position: absolute" in css and "z-index: 1" in css
    assert ".sr-only { position: absolute !important" in css and "clip: rect(0, 0, 0, 0)" in css
    assert "#theme-toggle::before" not in css
    assert ".theme-toggle { color: #ffd166" in css


def test_christmas_logo_has_lightweight_distinctive_motion(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert 'class="christmas-lights"' in html
    assert html.count('class="christmas-bulb ') == 6
    assert 'class="brand-ball-bob"' in html
    assert 'class="christmas-tag-bg"' in html
    assert "@keyframes logo-ball-bob" in css and "@keyframes logo-light-twinkle" in css
    assert ".season-christmas .brand-ball-bob, .season-christmas .christmas-hat-bob," in css


def test_second_half_tab_sits_after_upcoming_and_uses_active_strategy(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    script = (out.parent / "second-half.js").read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert html.index('data-tab="upcoming"') < html.index('data-tab="second-half"') < html.index('data-tab="rules"')
    assert html.index('data-group="today"') < html.index('data-group="2h"') < html.index('data-group="results"')
    assert 'data-go="inplay"' not in html
    assert 'id="second-half-list"' in html and "2H WagerHub ưu tiên" in html
    assert 'id="second-half-strategy-summary"' in html and 'T("Second_Half_Strategy")' in html
    assert 'T("Second_Half_Strategy_Summary")' in html and 'r.scope === "backtest"' in html
    assert "NFL spread · đội thua ATS 1H bật lại 2H" in html and "ĐẶT 0,5u" in html
    assert "đội thua ATS 1H" in html and "chọn lại chính đội đó bằng line 2H" in html
    assert "NBA, NCAAF và Total chỉ theo dõi" in html
    assert "Spread chọn phía ngược với đội thua ATS" not in html
    for label in ("CHỜ HALFTIME", "PUSH — KHÔNG KÈO", "BỎ QUA — THIẾU LINE", "THEO DÕI — KHÔNG ĐẶT", "ĐỀ XUẤT 2H"):
        assert label in html
    assert 'id="second-half-day-summary"' in html and 'id="second-half-all-summary"' in html
    assert 'id="second-half-chart"' in html and 'Win% cộng dồn' in html
    assert 'T("Second_Half_Plays")' in html
    assert 'T("Second_Half")' in html and 'game.live_odds' in html
    assert 'A.firstHalfScore(game, snapshot)' in html and '1H ${num(half[0])}' in html
    assert 'const resolved = A ? A.withLockedLines(game, snapshot) : game' in html
    assert 'const decision = A ? A.decide(resolved) : null' in html
    assert 'A.winChance(play,' in html and 'T("Second_Half_Plays").filter' in html
    assert 'rows.filter(({ game }) => A.isHalftime(game)' in html
    assert 'const pending = liveRows(game);' in html and 'if (pending.length) picks.push(...pending)' in html
    assert 'const pendingOwnerGames = new Set(T("Owner_Bets").filter((r) => r.status === "pending")' in html
    assert 'const waitingForScore = (!score || score.state === "scheduled") && pendingOwnerGames.has(Number(g.game_id))' in html
    assert 'state: "waiting", detail: tr("Đang cập nhật")' in html
    assert 'waitingForScore ? tr("Đang cập nhật")' in html
    assert 'const waitingScores = rows.length - live' in html and 'tr("{count} chờ điểm"' in html
    report = html.split("function secondHalfReport", 1)[1].split("const seasonChartState", 1)[0]
    assert 'league: state.league, market: state.market' in report
    assert 'const A = window.ActionsSecondHalf, today = etDate(Date.now())' in report
    assert 'filtered.filter((r) => r.et_date === today)' in report
    assert 'for (const play of filtered)' in report
    assert 'for (const play of recommended)' not in report
    assert 'String(r.action || "").toLowerCase() === "bet"' in report
    assert 'dates.at(-1)' not in report
    assert 'nfl_spread_ats_rebound_v1' in script and 'action || ""' in script and 'play.recommended' in script
    assert '.second-half-strategy' in css and '.second-half-pick.recommend' in css
    assert 'const allTracked = currentTab() === "second-half"' in html


def test_today_date_is_iso_on_ios_safari(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York"' in html
    assert 'return `${parts.year}-${parts.month}-${parts.day}`' in html
    assert 'toLocaleDateString("en-CA", { timeZone: "America/New_York" })' not in html
    assert 'const gradedMethod = methodRows.filter((r) => r.et_date === today' in html
    assert 'const rows = rawFilter(methodRows).filter((r) => r.et_date === today' not in html


def test_playoff_tab_has_espn_standings_and_transparent_models(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert 'data-tab="playoff"' in html and '"nba", "playoff"' in html
    assert 'T("NFL_Playoff")' in html and 'T("NCAAF_Playoff")' in html
    assert 'T("NCAAF_Standings")' in html and 'id="playoff-ncaaf-conf"' in html
    assert '5.000 lần mô phỏng' in html and 'không phải ESPN' in html
    assert '.playoff-chance' in css and '.playoff-in' in css and '.playoff-bubble' in css
    assert 'T("Pregame_Playoff")' in html and 'playoffContextCell' in html
    assert 'detailBlock("Playoff"' in html and 'Playoff trước trận' in html


def test_upcoming_has_espn_line_history_and_plus_to_minus_table(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'id="spread-flip-card"' in html and 'id="spread-flip-table"' in html
    assert 'T("Line_Movement")' in html and 'T("Spread_Flips")' in html
    assert 'T("Trend_Radar")' in html and 'T("Pick_Ratio_Matrix")' in html
    assert 'T("Method_Equity")' in html and 'T("Spread_Flip_Results")' in html
    assert 'id="trend-radar"' in html and 'id="ratio-matrix"' in html
    assert 'id="equity-chart"' in html and 'id="spread-flip-results"' in html
    assert 'Lịch sử line ESPN' in html and 'lineMovementDetail' in html
    assert 'line|${r.game_id}|${r.market}' in html


def test_thanksgiving_logo_play_is_infrequent_decorative_and_motion_safe(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert 'class="logo-play"' in html and 'class="brand-static"' in html
    assert ".season-thanksgiving .logo-play" in css and "24s ease-in-out infinite" in css
    assert 'class="logo-fall"' in html and css.count("animation: logo-leaf-") == 5
    assert 'class="logo-snow"' in html and css.count("animation: logo-snow-") == 6
    assert "logo-wind" not in html and "logo-wind" not in css
    assert "@keyframes logo-air-gust" in css and "animation: logo-air-gust" in css
    assert "@media (prefers-reduced-motion: reduce)" in css
    assert ".season-thanksgiving .logo-play, .season-thanksgiving .logo-fall, .season-thanksgiving .logo-snow { display: none; }" in css


def test_today_selected_pick_ratios_are_white_and_other_heat_levels_remain(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert 'new Set(["2/3", "3/4", "4/5", "6/7"])' in html
    assert 'todayWhitePickRatio(r) ? "heat-white"' in html
    assert 'if (todayWhitePickRatio(r)) return "heat-white"' in html
    assert 'n > 14 ? "heat-purple" : n > 10 ? "heat-green" : n >= HOT_PICKS ? "heat-yellow"' in html
    for name in ("heat-white", "heat-yellow", "heat-green", "heat-purple"):
        assert name in css
    assert "@keyframes decision-heat-cell" in css and "@keyframes decision-heat-card" in css


def test_weekday_three_pick_trend_is_highlighted_and_labeled(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert 'new Set(["3/3", "3/4"])' in html
    assert 'weekdayThreePickTrend(r) ? "heat-three"' in html
    assert 'text: "🔥 3 PICKS"' in html
    assert 'Trend weekday 3/3–3/4 · theo majority expert' in html
    assert '.heat-three { --decision-heat: #38bdf8; }' in css
    assert '.three-pick-trend' in css


def test_spread_flip_rule_has_a_visible_decision_badge(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert 'includes("spread_flip_follow")' in html
    assert 'text: "⇄ +→−"' in html
    assert 'return "spread-flip-rule-row"' in html
    assert ".line-flip-rule" in css and ".crow.spread-flip-rule-row" in css


def test_mobile_game_cards_start_collapsed_and_are_keyboard_accessible(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'Object.assign(rowAttrs, { role: "button", tabindex: "0", "aria-expanded": "false" })' in html
    assert 'row.setAttribute("aria-expanded", String(row.classList.contains("open")))' in html
    assert 'if (e.key !== "Enter" && e.key !== " ") return' in html
    assert 'open: true' not in html


def test_mobile_nav_uses_one_active_background(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert '.bottombar button[aria-current="page"] svg { background: transparent;' in css
    assert '.bottombar button[aria-current="page"] { color: var(--accent); background:' in css
    assert '-webkit-tap-highlight-color: transparent' in css
    assert 'svg { background: var(--accent-wash)' not in css


def test_decision_days_are_icon_only_but_accessible(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    assert 'class="decide-title-icon"' in html and 'class: "day-calendar"' in html
    assert '"aria-label": label, title: label' in html
    assert 'svgEl("text", { x: "20", y: "29" }, day)' in html
    assert 'isWeekend = weekday === 0 || weekday === 6' in html
    assert 'class: `day-chip${isWeekend ? " weekend" : ""}`' in html
    assert '.day-chip.weekend' in html and 'color: var(--warning)' in html
    assert 'class: "day-chip", "aria-pressed": String(d === state.day), text: dayLabel(d)' not in html
    assert 'document.getElementById("decide-title").textContent' not in html


def test_past_tab_promotes_weekend_analysis_only_on_et_weekends(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'id="past-weekday-card"' in html and 'id="past-weekend-card"' in html
    assert 'weekday: "short", timeZone: "America/New_York"' in html
    assert 'panel.prepend(isEtWeekend() ? weekendCard : weekdayCard)' in html


def test_global_live_summary_shows_every_live_game_and_each_bet_status(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'id="live-summary" aria-label="Tóm tắt các kèo đang live"' in html
    assert 'const live = rows.filter((r) => r.state === "live")' in html
    assert 'class: `live-summary-game ${tone}`' in html
    assert 'class: `live-summary-bet ${p.now || "push"}`' in html
    assert 'renderLiveSummary(allRows)' in html
    assert 'renderLiveSummary(liveInPlayRows())' in html
    assert 'return "Lost"' in html
    assert 'total > line' in html
    assert 't + 30 * 60000' in html
    assert '["live", "final"].includes(score.state)' in html
    assert 'if (preserveViewport && Math.abs(heightDelta) > 0.5)' in html


def test_site_version_changes_with_the_template_or_a_static_file():
    from actions_tracker.build_site import site_version
    base = site_version("<html>A</html>", [("a.js", b"1"), ("b.css", b"2")])
    assert base == site_version("<html>A</html>", [("a.js", b"1"), ("b.css", b"2")])
    assert len(base) == 10
    assert site_version("<html>B</html>", [("a.js", b"1"), ("b.css", b"2")]) != base   # a design change in the page itself
    assert site_version("<html>A</html>", [("a.js", b"1"), ("b.css", b"3")]) != base   # a change in a static file


def test_rebuild_removes_static_files_that_were_deleted_from_the_code(tmp_path):
    # the phone keeps one site/ folder and publishes everything in it: a removed asset (ask.js) must not linger
    site = tmp_path / "site"
    site.mkdir()
    for name in ("ask.js", "anthropic-sdk.js", "anthropic-sdk.LICENSE.txt", "old.css"):
        (site / name).write_text("stale", "utf-8")
    (site / "actions_report.xlsx").write_bytes(b"xlsx from an earlier full run")
    (site / "CNAME").write_text("example.org", "utf-8")
    build_site({}, [], site, None, "t")
    names = {p.name for p in site.iterdir()}
    assert not names & {"ask.js", "anthropic-sdk.js", "anthropic-sdk.LICENSE.txt", "old.css"}
    assert {"index.html", "scoreboard.js", "second-half.js", "dashboard.css", "actions_report.xlsx", "CNAME"} <= names


def test_every_colour_the_charts_read_is_defined(tmp_path):
    # css("--bad") was undefined, so Chart.js drew the 2H "Thua" bars black
    import re
    from importlib import resources
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    styles = html + resources.files("actions_tracker").joinpath("templates/static/dashboard.css").read_text("utf-8")
    used = set(re.findall(r'css\("(--[\w-]+)"\)', html))
    defined = set(re.findall(r"(--[\w-]+)\s*:", styles))
    assert used and not used - defined, sorted(used - defined)


def test_pages_follow_their_sections_and_soccer_ships_its_helpers(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    # Kết quả (past ... season-chart), then Phân tích (... playoff, traffic), then Đá banh
    assert (html.index('data-tab="past"') < html.index('data-tab="season-chart"') < html.index('data-tab="playoff"')
            < html.index('data-tab="traffic"') < html.index('data-tab="soccer"'))
    assert 'id="tab-soccer"' in html and 'T("Soccer_Board")' in html and "soccer.js?v=" in html
    assert 'id="soccer-daily"' in html and 'T("Soccer_Results")' in html and 'T("Soccer_Daily")' in html
    assert (tmp_path / "site" / "soccer.js").exists()


def test_expert_comment_urls_are_safe_clickable_links(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert "function linkifiedText(value)" in html
    assert '["https:", "http:"].includes(url.protocol)' in html
    assert 'target: "_blank", rel: "noopener noreferrer"' in html
    assert "linkifiedText(x.expert_note)" in html


def test_holiday_logo_switches_on_eastern_dates_and_respects_reduced_motion(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert 'timeZone: "America/New_York"' in html
    assert 'fields.day === thanksgiving + 1' in html and 'return "season-black-friday"' in html
    assert 'return "season-christmas"' in html and "setInterval(applyHoliday, 5000)" in html
    assert 'class="black-friday-mark"' in html and 'class="christmas-lap"' not in html
    assert "christmas-screen-lap" not in css


def test_city_analytics_never_publishes_raw_ip_and_tracks_distinct_periods(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'fetch("https://ipwho.is/"' in html
    assert "geo.ip" not in html and "geo-city-" in html
    assert "unique-visitor-${day}" in html and "active-hour-${key}" in html
    assert "Analytics không cookie · chỉ lưu city gần đúng · không lưu IP" in html
    assert 'id="traffic-daily"' in html and 'id="traffic-weekly"' in html and 'id="traffic-monthly"' in html


def test_expert_form_leads_with_plain_language_summary(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert "Phong độ expert có giúp pick kế tiếp thắng không?" in html
    assert 'id="form-summary"' in html
    assert "Mốc cần vượt là 52,4% để hòa vốn" in html
    assert "Tín hiệu lịch sử rõ" in html and "Có lợi, nhưng chưa chắc" in html
    assert "Xem biểu đồ và số liệu chi tiết" in html


def test_consensus_leads_with_plain_language_actions(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert re.search(r'data-tab="consensus"[^>]*data-i18n="Đám đông"[^>]*>Đám đông<', html)
    assert "Đám đông có đáng theo không?" in html
    assert 'id="consensus-verdict"' in html and 'id="consensus-guide"' in html
    assert "THEO BÊN ĐÔNG" in html and "ĐÁNH NGƯỢC" in html and "TRÁNH" in html
    assert "Xem số liệu chi tiết" in html


def test_refresh_restores_the_active_tab_and_live_mode(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'localStorage.setItem("actions-active-tab", tab)' in html
    assert 'localStorage.getItem("actions-active-tab")' in html
    assert 'localStorage.setItem("actions-nav-mode", mode)' in html
    assert 'mode === "inplay" ? "upcoming" : tab' in html
    assert "mobileNav(); restoreNavigation();" in html


def test_past_tab_leads_with_plain_language_method_results(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert "Kèo đã qua — nhìn nhanh" in html
    assert "Mon–Fri · theo bên đông" in html and "Sat–Sun · đánh ngược bên đông" in html
    assert 'id="past-overview"' in html and 'id="past-buckets"' in html
    assert "Kết quả cách này" in html and "Xem tất cả và biểu đồ" in html
    assert 'r.day_group === "T7-CN"' in html and 'loss: "win"' in html
    assert '${r.match} · ${num(r.votes)}/${num(r.total_votes)}' in html
    assert 'id="past-cluster-wk"' in html and 'id="past-cluster-we"' in html
    assert "function ratioCluster(target, rows)" in html and 'ratioCluster(`past-cluster-${suffix}`, methodRows)' in html
    assert "(b.loss - a.loss)" in html


def test_news_ticker_loops_by_exact_group_width_without_a_blank_gap(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert "const runTicker = (group, seconds)" in html
    assert 'track.style.setProperty("--ticker-shift", `${width}px`)' in html
    assert "Math.ceil(windowWidth / width) + 2" in html


def test_upcoming_has_prime_time_analysis_from_kickoff_window(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'id="prime-games-card"' in html and "function primeGamesCard()" in html
    assert "function primeSlot(r)" in html and 'timeZone: "America/New_York"' in html
    assert "Lịch sử prime cùng tỷ lệ" in html and "Cùng giải · market · tỷ lệ picks" in html


def test_live_scores_include_every_tracked_pick_source(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'const input = T("In_Play"), ownerSelections = new Set(input.filter(isOwnerBet).map(selectionKey))' in html
    assert 'const mergeOwner = (old, row)' in html and 'owner_tickets: metas.filter' in html
    assert 'if (!isOwnerBet(r) && ownerSelections.has(selectionKey(r))) return' in html
    assert 'if (plays.get(baseKey(r))?.source === "Cách của bạn") plays.delete(baseKey(r))' in html
    assert 'for (const table of ["In_Play", "Upcoming", "Owner_Bets"])' in html
    assert "groupLiveRows(rows).map((group)" in html and "plays: group.plays.map" in html


def test_owner_bet_is_labeled_and_kept_in_daily_results_without_fake_units(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'const methodRows = T("Decision_Method");' in html and 'const tickets = ownerTicketGroups(today);' in html
    assert 'const owner = isOwnerBet(r) ? `Bet của bạn · ${ownerTicketNames(r).join(" + ")} · `' in html
    assert 'detail.prepend(detailBlock("Bet của bạn"' in html
    assert 'Bet của bạn · Line pregame cố định' in html
    assert 'owner ? ownerBetSnapshotDetail(p) : methodSnapshotDetail(p)' in html


def test_owner_tickets_show_every_leg_and_refresh_with_live_scores(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'id="owner-tickets-card"' in html and 'id="owner-tickets-list"' in html
    assert 'function ownerTicketGroups(day = null)' in html and 'T("Owner_Tickets")' in html
    assert 'function ownerTicketCard(ticket, expanded = false)' in html
    assert 'ticket.rows.slice().sort' in html and 'ownerBetLineLabel(row)' in html
    assert 'const ownerTicketPendingCount = (ticket)' in html
    assert 'tr("{result} · còn {count} kèo chờ"' in html
    assert 'details.open = expanded || (!ownerTicketClosed.has(ticketId)' in html
    assert 'if (ownerTicketPendingCount(ticket) > 0) ownerTicketClosed.add(ticketId)' in html
    assert 'ownerTicketPendingCount(ticket) > 0 || ownerTicketResult(ticket) === null' in html
    update = html[html.index("function updateLiveCard()") : html.index("async function refreshLiveScores()")]
    assert "ownerTicketsCard();" in update
    assert 'Risk {risk} · To win {win}' in html and 'result === "mixed" || result === "review"' in html


def test_issued_pick_shows_frozen_and_current_expert_counts(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'const issued = new Map(T("Decision_Method")' in html
    assert 'const issuedExperts = (r)' in html and 'const issuedRatio = (r)' in html
    assert 'tr("{issued} lúc phát · {current} hiện tại"' in html


def test_rules_tab_leads_with_plain_language_status_cards(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert "Quy tắc — nhìn nhanh" in html
    assert 'id="rules-overview"' in html and 'id="rules-cards"' in html
    assert "Đang xanh" in html and "Đang đỏ" in html and "Kèo đang chờ" in html
    assert 'id="mine-overview"' in html and 'id="mine-recent"' in html
    assert "Xem bảng kỹ thuật" in html and "Xem toàn bộ kết quả" in html


def test_every_tab_has_a_plain_language_guide(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    expected = {"upcoming", "second-half", "rules", "past", "playoff", "traffic", "soccer", "season-chart",
                "consensus", "experts", "trend", "history", "nba", "season", "forecast"}
    for tab in expected:
        assert f'{tab}: [' in html or f'"{tab}": [' in html
    assert "function addTabGuides()" in html and "addTabGuides(); tabs();" in html
    assert "Cách đọc" in html and "Dữ liệu cả mùa" in html and "Chuyên gia" in html


def test_playoff_tab_has_live_nfl_and_cfp_prediction_trees(tmp_path):
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    assert 'id="nfl-prediction-tree"' in html and 'id="ncaaf-prediction-tree"' in html
    assert "NFL · Cây playoff dự đoán" in html and "NCAAF · Cây CFP dự đoán" in html
    assert "Seed #1 vs seed thấp nhất còn lại" in html
    assert "#1 vs đội thắng 8/9" in html and "Hai đội thắng bán kết" in html
    assert 'Number(r.projected_seed)' in html and "projection_reason" in html


def test_the_page_gets_only_the_pick_fields_it_reads(tmp_path):
    import json
    picks = pd.DataFrame([
        {"pick_id": 1, "league": "nfl", "market": "spread", "expert_id": 7, "game_id": 9, "expert_note": "Like the D",
         "created_at": "2026-12-06T12:00:00Z", "start_time": "2026-12-06T18:00:00Z", "expert_name": "A", "play_text": "KC -3",
         "close_captured_at": "x", "opp_close_odds": -110},
        {"pick_id": 2, "league": "nba", "market": "total", "expert_id": 8, "game_id": 10, "expert_note": "  ",
         "created_at": "2026-12-06T12:00:00Z", "start_time": "2026-12-06T23:00:00Z", "expert_name": "B", "play_text": "Over"},
    ])
    html = build_site({"Picks": picks}, [], tmp_path / "site", None, "t").read_text("utf-8")
    start = html.index("const DATA = ") + len("const DATA = ")
    rows = json.loads(html[start:html.index("\n", start)].rstrip(";"))["tables"]["Picks"]
    assert rows[0] == {"league": "nfl", "market": "spread", "expert_id": 7, "game_id": 9, "expert_note": "Like the D",
                       "created_at": "2026-12-06T12:00:00Z", "start_time": "2026-12-06T18:00:00Z", "expert_name": "A",
                       "play_text": "KC -3"}
    assert rows[1] == {"league": "nba", "market": "total", "expert_id": 8}     # no comment: counted only


def test_every_chart_is_skipped_when_chartjs_did_not_load():
    """Chart.js comes from a CDN; if it fails to load, a tab must still render (without its chart)."""
    html = (Path(__file__).resolve().parents[1] / "src/actions_tracker/templates/index.html").read_text(encoding="utf-8")
    starts = [i for i in range(len(html)) if html.startswith("new Chart(", i)]
    assert starts
    for i in starts:
        line_start = html.rfind("\n", 0, i)
        assert "typeof Chart" in html[max(0, i - 1500):i], html[line_start:i + 40]


def test_decision_pick_details_open_on_tap_not_by_default(tmp_path):
    # On a wide screen (PC, car browser) every pick's details used to be open, pushing live scores far down.
    html = build_site({}, [], tmp_path / "site", None, "t").read_text("utf-8")
    call = html[html.index('renderTable("decide-table-" + market'):]
    assert "collapsibleDetail: true, lazyDetail: true" in call[:300]


def test_new_year_logo_runs_29_december_to_7_january_eastern(tmp_path):
    out = build_site({}, [], tmp_path / "site", None, "t")
    html = out.read_text("utf-8")
    css = (out.parent / "dashboard.css").read_text("utf-8")
    assert 'return "season-newyear"' in html
    assert html.index('return "season-newyear"') < html.index('return "season-christmas"')
    assert "CHÚC MỪNG NĂM MỚI 2027" in html and 'class="newyear-fireworks"' in html
    assert ".season-newyear .newyear-tag" in css and "@keyframes logo-newyear-burst" in css
    assert ".season-newyear .newyear-burst { animation: none; opacity: 1; }" in css     # reduced motion
