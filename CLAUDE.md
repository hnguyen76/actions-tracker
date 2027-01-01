# Actions Expert Tracker — notes for Claude

The owner writes Vietnamese without diacritics; reply in Vietnamese with diacritics, keep betting terms
in English (spread, total, moneyline, favorite, underdog, fade).

## How the live system runs
- An Android phone at home (Termux, `scripts/auto_update.sh update|alert|live`, data cron 11:00–23:00) pulls
  `main`, collects data, commits `data/actions.db` as "data: update … (phone …)", rebuilds the site and uploads
  `site/` directly to Cloudflare Pages (`scripts/publish_site.py`). GitHub stores source/data only. A separate
  `sync` cron runs every 5 minutes 24/7; it only pulls, rebuilds and publishes when HEAD changed. The laptop
  tasks are a backup.
- Two collectors (owner 2027-01-01, in place once the owner has installed the server): a rented Linux server is the
  primary (`scripts/server_setup.sh`, commits "(server …)"), the S21 the standby. `.machine_role` (gitignored) holds
  `primary` or `standby`; without it a machine works alone as before. The primary replaces one empty commit on the
  side branch `heartbeat` every 4 minutes; the standby only mirrors `main` while that is younger than 20 minutes
  (`STANDBY_AFTER_S`) and collects and publishes itself when it is older or missing (one Telegram line each way).
  Whichever machine pushed data wins; the other keeps its unpushed copy in `data/private/actions.before-takeover.db`.
  Sportsbook logins (`bookscan`) and Fliff screenshots stay on the phone. Never delete the `heartbeat` branch.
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
- Nightly database cleanup (owner 2026-12-31, `db_cleanup.py`): the first collection run after 3:00 ET drops scan notes
  (`*_refresh` tables) over 2 days old and repeated identical quotes of finished games (first and last of each run stay),
  then VACUUMs. First run 89.5 → 39.0 MB with all 83 site tables identical. GitHub refuses files over 100 MiB;
  `site_check.py` reports the size from 90. Git history on the phone is packed by `scripts/compact_phone_git.py`.
  That cleanup shrinks the database, not the ~135 copies a day Git keeps: each small pack held one whole copy (200–400 MB
  a day, never joined) until `merge_packs` (owner 2027-01-01) joins them at night. Check: `--status` on the phone.
- Web access (owner's OK, 2026-12-10): cloud sessions may read any public site they need, actionnetwork.com,
  trapradar.pages.dev and ESPN included. Picks read in the cloud are for analysis only (work on a copy of the DB;
  the phone stays the collector). Never publish the site from the cloud; block `gc.zgo.at` when opening the
  dashboard so checks are not counted as visits.

## Hard rules
- Scraping (owner 2027-01-01: a personal research and entertainment site): any public page may be read and scraped,
  as often as the work needs, from any machine the owner runs (phone, home computer, rented server, cloud session).
  The repository holds no legal restriction on sources. One working limit stays: when a site actively refuses the
  request (403, captcha, bot wall), say so and use another source or machine; do not defeat the block itself
  (captcha solving, rotating proxy pools, scraping services built to evade blocks, private/app APIs, login walls).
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
  Quarterback (owner 2026-12-31, tested, not used): points scored in the games tonight's QB started, shrunk to the team's
  season average, over two seasons (walk-forward, starter = first passer with 5+ attempts, known after the game). Games
  where either side's QB is not its usual starter: total MAE NFL 10.90 → 10.90 (171 games), NCAAF 13.29 → 13.25 ± 0.06
  (484); added to ESPN's margin NFL 10.76 → 10.80 (79), NCAAF 12.18 → 12.22 (275).
- What the line is made of (owner 2027-01-01; 2,913 games of two seasons, DraftKings close from ESPN). Team ratings fitted
  to the season's earlier closing lines land 2.6 / 4.6 / 2.7 points (NFL / NCAAF / NBA) from the next closing spread and
  2.5 / 3.2 / 3.8 from the next total, nearer than ratings from results (3.2 / 7.8 / 3.7): the book carries its own
  ratings and adds news. A team that beat the spread by 10 has its next line moved 0.6 / 1.0 / 0.1. Home edge in the
  lines: NFL 1.6, NBA 1.9. The close is fair (favorite covers 49.4 / 50.4 / 49.1%; results spread 12–15 points around
  it), moves 1.5–2.6 points from ESPN's open and ends nearer the result. Moneyline margin 4.2% (1,411 games).
- 🧪 Line mình (owner 2027-01-01, `own_line.py`, tracked only, never a bet): the tracker's own spread, total and fair
  moneyline for every scheduled game, from ratings fitted to the season's earlier closing lines, ratings from results
  and ESPN's win % (weights fitted to the close). `season_lines` holds every finished game of the season with its
  DraftKings close (seeded from `data/season_lines_seed.csv`, then ESPN every 3 h in the update run); `own_lines` is
  frozen at kickoff and graded. The game card's line table shows Nhà cái · 🧪 Line mình · Dự kiến per market.
  Back-test on the second half of two seasons (NFL / NCAAF / NBA): 1.7 / 2.6 / 2.3 points from the closing spread,
  margin error 9.2 / 12.5 / 11.4 against the close's 8.9 / 12.1 / 11.1; 3+ points apart its side went 7-14, 55-57,
  104-92. A gap to the book is not a signal.
- Indicator research (owner 2026-12-31: "find the most effective way to bet from the indicators"). 2,913 games of two
  seasons from ESPN (DraftKings open and close), Action Network season history, the phone's picks, splits, weather and
  line path; every indicator graded at the closing line. 507 single-indicator tests: 26 at p<0.05 (25 expected by
  chance), none passes a 10% false-discovery rate. Walk-forward logistic and gradient-boosting models on all indicators
  and one season fitted, the other tested: 49–53% (log loss worse than a coin). Following or fading the line move, the
  ESPN / rating gap, tickets, money, 💰 and 🔥 do not repeat across months or seasons (fade tickets ≥ 80% 60–34 in
  September, 19–17 since; money ahead of tickets on totals 60% to October, 33% in December).
  Experts (4,007 pregame picks): 51.6% at their own line and price (−0.2%); the winning rate does not persist (r 0.02,
  best quarter 61% → 53%), the price they get does (+0.5 points on the close, halves r 0.69; the same picks 53.8% at
  their line, 52.5% at the close). Majority of 3+ experts since mid-November at the close: 290–245 (54.2%), the same on
  weekdays and weekends; whole season with 5+ votes: weekdays 96–71, weekends 286–292. "Cách của bạn" live: follow leg
  113–92, weekend fade leg 49–62. Candidates, tracked nowhere yet and not bets: football totals with a big spread
  (NFL ≥ 7, NCAAF ≥ 21) over 182–120; football total moved in the last 24 h, follow 109–73; wind (small samples).
  Kalshi / Polymarket and Pinnacle were not tested (phone-only data). Proving 55% against 52.4% takes about 1,400 bets.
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
