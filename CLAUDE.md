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
  shown as sources in the splits chart (ML) and as a ⚪ signal. `ask --espn` reads them too, so a cloud refresh has
  them; the cloud environment allows `api.elections.kalshi.com` and `gamma-api.polymarket.com`.
- Game context signals from ESPN: QB DỰ BỊ (depth chart QB2 when QB1 is Out/Doubtful, or QB1 ≠ season passer),
  PHỤC THÙ (last meeting this season: NBA season series, NFL/NCAAF away team's schedule), ĐỘNG LỰC (NFL only, from
  playoff chances: one side alive 5–95%, the other out or clinched).
- Schedule ("Lịch thi đấu" on the Decision card): today's ET slate plus the next day's (`daily_schedule.schedule_games`).
  Each game card opens with neutral "Tín hiệu" named by team (`signals.game_signals`: line moves, Kalshi/Polymarket,
  QB dự bị, phục thù, NFL động lực, rest gap); the summary row shows ⚡ and their count. The schedule collector
  reads game context, weather and rankings for both days (tomorrow at most every 4 h, `NEXT_DAY_REFRESH_H`).
- Ask page ("?" in the header): https://claude.ai/artifact/3pMbgv9aTTrbptD5dDhwTE — a claude.ai Artifact with a
  digest of the tables packaged inside (`ask.py`, `templates/ask.html`); it asks Claude with the viewer's own Claude
  account (`sample` capability). No API key, no server, and no data in the link (only a plain `#name` survives).
  It knows what was packaged when it was built. To refresh: `python -m actions_tracker ask --db data/actions.db
  --out <scratchpad>/hoi-actions.html --espn [--pick <file>]`, then publish that file with the Artifact tool and
  `url` (omit `capabilities`). `--espn` adds both teams' technique of tonight's games (ESPN game summary: record,
  per-game numbers, last five, leaders, injuries). "Pick tối nay" reads the `tonight` section: expert board, signals,
  line movement, DraftKings / Yahoo / Fliff splits, that technique and the owner's research notes. `--pick` packages
  an answer written in the session (same `PICK | … ` shape as `PICK_TASK` in `ask.html`; `{as_of}` becomes the data
  time): the page shows it at once, with no Claude call. Without one the page asks Claude by itself, once per data
  refresh. A play that comes only from that reading is labelled THEO DÕI (tracked, no money); only the method's own
  decisions carry a stake. The page's "↻ Cập nhật" button fires the owner's scheduled task "Hỏi Actions: cập nhật"
  (`ask.REFRESH_TASK`, no schedule) through his "Claude Code Remote" connector (`mcp` capability); the cloud session
  it starts follows `docs/ask-refresh.md` (rebuild, pick, publish).

## Hard rules
- Never fetch actionnetwork.com from a cloud machine and never work around its bot block (no internal/app
  APIs, proxies, Apify, other clouds). Picks are collected only on the home network. ESPN and Open-Meteo are fine.
- Never commit secrets or the gitignored key files (`.telegram_bot_token`, `.telegram_chat_id`, `.odds_api_key`, …).
- Do not commit `data/actions.db` from a cloud session (the phone owns it; a stale copy would overwrite fresh
  data). Read it for analysis only. Same for `data/history/*.csv` unless asked.
- Rules in `src/actions_tracker/rules.py` are frozen forward tests: do not change their thresholds unless the
  owner explicitly asks to drop/replace one. Never recommend real-money bets on rules still being tested.
- The Decision card's "Cách của bạn" (current rule: the docstring of `analysis/my_method.py`): from 2026-12-01,
  spread, total and moneyline in NFL/NCAAF/NBA when the majority side has at least 5 distinct experts; Mon–Fri ET
  follow that side, Sat–Sun fade it. Older rows keep the rule of their date. A shown pick and its line stay
  locked through grading. The owner MAY change it any time — follow the
  "Sửa Cách của bạn" section of the project skill `.claude/skills/bettingskill/SKILL.md` (back-test first).
- 2H: from 2026-11-29 only the NFL 2H spread strategy is staked (0.5u, owner's choice); 2H totals, NBA, NCAAF and
  soccer 2H stay tracked only.
- Analysis and reports: use the `bettingskill` project skill.

## Design (owner's preference)
- Keep every design simple, with as few words as possible: numbers, colours and icons over sentences
  (e.g. "CIN -4,5  23,5" in green/red instead of "Bạn đặt CIN -4,5 · ĐANG THẮNG · hơn 23,5 điểm").
- Say "banh", not "bóng".

## Checks before finishing
- `pip install -e .[dev]` then `python -m pytest -q` (all must pass) and `node --test tests/frontend/*.test.cjs`.
- Keep changes small and say in Vietnamese what changed on the page.
