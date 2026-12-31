# Actions Expert Tracker — notes for Claude

The owner writes Vietnamese without diacritics; reply in Vietnamese with diacritics, keep betting terms
in English (spread, total, moneyline, favorite, underdog, fade).

## How the live system runs
- An Android phone at home (Termux, `scripts/auto_update.sh update|alert|live`, data cron 11:00–23:00) pulls
  `main`, collects data, commits `data/actions.db` as "data: update … (phone …)", rebuilds the site and uploads
  `site/` directly to Cloudflare Pages (`scripts/publish_site.py`). GitHub stores source/data only. A separate
  `sync` cron runs every 5 minutes 24/7; it only pulls, rebuilds and publishes when HEAD changed. The laptop
  tasks are a backup.
- So a code change merged into `main` goes live by itself within ~5–15 minutes. Do not publish from here.
- Dashboard: https://trapradar.pages.dev/ — template `src/actions_tracker/templates/index.html`,
  static JS/CSS in `src/actions_tracker/templates/static/`, built by `src/actions_tracker/build_site.py`.
- Soccer tab: `soccer.py` polls ESPN (EPL, La Liga, MLS since #108; older leagues stay as history) in the phone's
  update run: DraftKings 1X2/spread/total, every line move (`soccer_line_history`), market-move signals ranked.
  Soccer bets grade on the 90-minute score. Action Network soccer pages are only saved (`page_samples`) until a
  copy with picks exists; then the pick parser and the method (Mon-Fri follow >= 2, Sat-Sun fade spread >= 5).
  Soccer 2H (tracked only): the `live` run locks each game's first halftime lines (`soccer_second_half`: 1H lines
  captured pregame, "Moneyline - Rest of Game", live total less 1H goals) and grades them on 90' at those prices.

- Kalshi / Polymarket (`prediction_markets.py`, public APIs, no key): the update run stores each tracked game's
  winner-market price (win chance) and total $ traded in `data/private/prediction_markets.sqlite3` (phone only);
  shown as sources in the splits chart (ML) and as a ⚪ signal.
- Splits Σ (chart summary row, 💰/🔥 signals, research averages): one vote per independent feed, not per board.
  Measured 2026-12-31 (14 games, every hour): ScoresAndOdds, FOX and Yahoo republish Action Network's numbers
  (median gap 0–1 point) and WagerTalk republishes DraftKings'; DraftKings vs Action Network differ by 11–25 points.
  Map: `SPLIT_FEEDS` (`analysis/split_results.py`) = `FEEDS` (`crowd-splits.js`). FOX totals stay out (its Over/Under
  labels are swapped). No board publishes its handle, so feeds weigh the same. Action Network's public page gives
  `num_bets` per game: `public_bet_counts` keeps it over time with the shares. NFL/NBA (owner 2026-12-31): the page is read for this count
  only (`cli.BET_COUNT_LEAGUES`); their games, `public_splits` and rule inputs stay as they were.
  Under the Σ flow chart (owner 2026-12-31), `lineMoves` lists each line move with the money and ticket change before
  and after it: ✓ toward the side the move made dearer, ✗ away from it, marked from 3 points (`FLOW_MIN`).
- Expert picks: a spread/moneyline pick is on the team its text names ("IU -13.5", `grading._SQL`), not on Action
  Network's home/away flag: the site swaps the two teams of neutral-site games after picks are posted (9 picks in 3
  games by 2026-12-31). Expert CLV (owner 2026-12-31): pregame picks within 6 points of the close only
  (`experts.CLV_MAX_GAP`; live picks and alternate lines are not a read on the closing line).
- Pinnacle (sharp book): when `.odds_api_key` is on the phone, the `update` run reads Pinnacle spread/total from
  The Odds API once per game about an hour before kickoff (one 2-credit call per league slate, skipped under 20
  credits; table `sharp_lines`). The schedule shows 📌 PINNACLE when it differs from DraftKings by 0.5+ points.
- Game context signals from ESPN: QB DỰ BỊ (depth chart QB2 when QB1 is Out/Doubtful, or QB1 ≠ season passer),
  PHỤC THÙ (last meeting this season: NBA season series, NFL/NCAAF away team's schedule), ĐỘNG LỰC (NFL only, from
  playoff chances: one side alive 5–95%, the other out or clinched).
- Schedule ("Lịch thi đấu" on the Decision card): today's ET slate plus the next day's (`daily_schedule.schedule_games`).
  Each game card opens with neutral "Tín hiệu" named by team (`signals.game_signals`: line moves, Kalshi/Polymarket,
  QB dự bị, phục thù, NFL động lực, rest gap, 💰 money ≥ tickets +10 pts, 🔥 tickets and money ≥ 70% on spread/total;
  averaged real-money splits, no Fliff coins or pick'em polls; the same two flags show on pick cards as bên bạn/bên kia);
  the summary row shows ⚡ and their count, plus 💰/🔥. The schedule collector
  reads game context, weather and rankings for both days (tomorrow at most every 4 h, `NEXT_DAY_REFRESH_H`).
- Web access (owner's OK, 2026-12-10): cloud sessions may read any public site they need, actionnetwork.com,
  trapradar.pages.dev and ESPN included. Picks read in the cloud are for analysis only (work on a copy of the DB;
  the phone stays the collector). Never publish the site from the cloud; block `gc.zgo.at` when opening the
  dashboard so checks are not counted as visits.

## Hard rules
- If a site refuses automated requests (403, captcha, bot wall), stop and say so: do not get around it with
  proxies, other clouds, scraping services or private/app APIs.
- Never commit secrets or the gitignored key files (`.telegram_bot_token`, `.telegram_chat_id`, `.odds_api_key`, …).
- Do not commit `data/actions.db` from a cloud session (the phone owns it; a stale copy would overwrite fresh
  data). Read it for analysis only. Same for `data/history/*.csv` unless asked.
- Rules in `src/actions_tracker/rules.py` are frozen forward tests: do not change their thresholds unless the
  owner explicitly asks to drop/replace one. Never recommend real-money bets on rules still being tested.
- The Decision card's "Cách của bạn" (current rule: the docstring of `analysis/my_method.py`): from 2026-12-26
  for spread, total and moneyline in NFL/NCAAF/NBA, follow the majority with at least 3 distinct experts
  on Mon–Fri ET and fade the majority with at least 5 distinct experts on Sat–Sun ET.
  2026-12-01 to 12-25: 5 experts, Mon–Fri follow, Sat–Sun fade. Older rows keep the rule of their date. From 2026-12-28 (owner) a pick
  locks 10 minutes before kickoff (`LOCK_LEAD_MIN`, same run as the pregame Telegram, `ALERT_WINDOW_MIN` = 10) on
  the expert count then; before that it follows the latest picks at the newest book line and may change or
  disappear. A locked pick and its line stay locked through grading. The owner MAY change it any time — follow the
  "Sửa Cách của bạn" section of the project skill `.claude/skills/bettingskill/SKILL.md` (back-test first).
- 2H: from 2026-11-29 only the NFL 2H spread strategy is staked (0.5u, owner's choice); 2H totals, NBA, NCAAF and
  soccer 2H stay tracked only.
- 🧪 2H forecast (`analysis/half_projection.py`, owner 2026-12-29, tracked only, never a bet): NFL/NCAAF 2H points =
  pregame closing line less the 1H line, adjusted for 1H plays (the phone stores them with the halftime snapshot).
  Back-test: 1H yards added nothing and no version beat the book's 2H line; leans 1.5+ off the line are graded.
- Pregame "So sánh hai đội · ESPN" projection (owner 2026-12-31, `PREGAME_MODEL` in `index.html`): the spread is ESPN's
  matchup-predictor win % turned into points (scale × log-odds: NFL 6.5, NCAAF 7.7, NBA 5.8); the total stays
  (PF + opponent PA) of both teams ÷ 2; without ESPN's number the old scoring-average margin. Research 2026-12-31
  (whole 2026 season from ESPN, 1,213 games, DraftKings open and close for every game, walk-forward): margin MAE
  closing line 8.9 / 11.8 / 10.9 (NFL / NCAAF / NBA), ESPN win % 9.2 / 12.3 / 11.2, opponent-adjusted ridge ratings
  (recency, capped blowouts, box-score points, settings learned online) 9.4 / 13.0 / 11.1, scoring averages
  9.4 / 13.4 / 11.2; totals: line 10.2 / 12.2 / 13.9, ratings 10.9 / 12.6 / 14.2, scoring averages 11.0 / 12.7 / 14.4.
  No formula or blend beat the closing line, and gaps of 2+/4+ points to the close went 47–58% ATS (no edge).
  ESPN's "open" is often a stale look-ahead line (NFL median move 3 points), so results against it prove nothing.
- Analysis and reports: use the `bettingskill` project skill.

## Design (owner's preference)
- Keep every design simple, with as few words as possible: numbers, colours and icons over sentences
  (e.g. "CIN -4,5  23,5" in green/red instead of "Bạn đặt CIN -4,5 · ĐANG THẮNG · hơn 23,5 điểm").
- Say "banh", not "bóng".

## Hourly site check (owner 2026-12-31: every day, 9:00–21:00 ET, find errors and fix them)
- `git fetch origin main && python scripts/site_check.py` (~1 min, read-only): freshness, an independent re-grade of
  every settled play and its summaries, and all tabs in a browser. Exit 0 clean, 1 problems listed, 2 could not run.
- Confirm a finding is a real fault (not the check, not a site caught mid-publish) before changing anything.

## Checks before finishing
- `pip install -e .[dev]` then `python -m pytest -q` (all must pass) and `node --test tests/frontend/*.test.cjs`.
- Keep changes small and say in Vietnamese what changed on the page.
