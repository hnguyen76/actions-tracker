# Dashboard freezes while opening

On December 6, 2026, Windows Chrome reported “Page Unresponsive” and iPhone Safari stalled while opening the dashboard. Rolling back the startup optimizations did not fix the underlying issue. The old code could still trigger it while rendering Today's Results with that day's archived data.

A long ESPN player-ranking summary was passed to the frontend translator in English. An unrelated ranking template contained adjacent placeholders. The regular expression tried many ways to split the summary before discovering it could not match. This synchronous work blocked the browser's main thread, so Live Score could appear partially drawn even when the score feed was healthy. [PR #192](https://github.com/hnguyen76/actions-tracker/pull/192) rejects impossible matches using required literal text and minimum placeholder lengths. It also combines adjacent captures while preserving the previous translation output.

## Diagnose and verify

1. Record the deployed version, selected tab and locale. Reproduce with the same dashboard data, including completed games and their archived pregame signals. Try a fresh session and a repeat visit on desktop Chrome and iPhone Safari when available.
2. Check whether the browser can still respond to a click or change tabs. If the page is unresponsive despite successful HTTP requests, record a browser performance trace and look for long JavaScript tasks during initial rendering. For this incident, tracing the last string passed to the translator isolated the problem to a ranking summary in Today's Results.
3. Reduce the failure to one call to `text()` in [i18n.js](../../src/actions_tracker/templates/static/i18n.js). Use a sanitized fixture that preserves the length and separators of the original string. Run it in a separate process with a timeout so a regression fails the test instead of hanging the suite. Keep private data out of fixtures and logs.
4. Run `node --test tests/frontend/i18n.test.cjs` and the full checks listed in [AGENTS.md](../../AGENTS.md). With representative game data, verify Upcoming and 2H in Vietnamese and English, open a completed game's details, and check that Live Score continues updating. A DOM simulation can reproduce JavaScript stalls. Use real browsers to verify rendering and responsiveness when available.
5. After S21 publishes, verify that the deployed HTML references the expected versioned script. Repeat the browser check on the public site. Record any device or flow that could not be tested.

## Prevent a repeat

Keep translation tests for long source text, repeated separators, near matches with missing suffixes, and valid templates. Avoid adding adjacent unbounded regex captures. When changing matching logic, preserve interpolation, capitalization and Unicode behavior across supported locales. Run a page-opening check with representative live and archived data before merging a startup optimization. Measure how soon the page responds to input and renders scores alongside transfer time and page size.

## Keep tab switches and live updates light

December 2026 profiles (phone-like CPU) found tab switches of 2–4 s and a page that re-downloaded itself every 3 minutes. Keep these rules when changing the page:

- Never write `<html lang>` or `<html class>` when the value is unchanged; any write restyles the whole page (i18n `applyLang`, the holiday logo timer).
- Translate only what a render drew (`render()` translates the open tab; the i18n observer covers the rest). Vietnamese is the source language: an untouched Vietnamese page skips DOM translation passes.
- Reuse formatters (`Intl.NumberFormat`, `Intl.DateTimeFormat`) instead of `toLocaleString` per value.
- Build a row's detail when it is opened (`lazyDetail` tables, function entries in a phone card's `more`).
- Live updates redraw only what changed: the live summary is skipped when unchanged, and the 2H tab redraws its live games but not its report.
- Charts are rebuilt only when what they show changes (`chartShows` / `chartIsCurrent`).
- Live score cards are compact until opened; a compact card fetches no court, field or halftime summary (`fetchGames` `graphics` option).
- Large, rarely needed data stays out of the page (`Pregame_Snapshots` file, trimmed `Picks`); the open page checks `data-version.json` instead of downloading the page again.
