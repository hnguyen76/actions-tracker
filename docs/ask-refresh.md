# Cập nhật trang Hỏi Actions

Routine for a Claude cloud session. The Ask page (https://claude.ai/artifact/3pMbgv9aTTrbptD5dDhwTE) only knows what
was packaged when it was built. Its "↻ Cập nhật" button fires the owner's scheduled task "Hỏi Actions: cập nhật"
(`ask.REFRESH_TASK`, no schedule of its own), which starts a new cloud session with this routine. The same steps
work by hand in any session. `<scratch>` below is the session's scratchpad directory.

## Steps

1. **Newest code and data.** A session started by the task has no checkout: `cd /home/user && git clone -q
   https://github.com/hnguyen76/actions-tracker.git && cd actions-tracker` (the repository is public). In an
   existing checkout: `git fetch origin main && git checkout -q --detach origin/main`. Then, if
   `python -c "import actions_tracker"` fails: `pip install -q -e .`
2. **Read the live page first:** Artifact tool, `action: "read"`, the url above. A publish to a page the session has
   not read is refused. Its `<script id="knowledge">` JSON holds the data time (`about.data_as_of_et`) and, when one
   was packaged, the pick now shown (`tonight.packaged_pick`).
3. **Draft and research:**
   `python -m actions_tracker ask --db data/actions.db --out <scratch>/hoi-actions.html --espn --tonight`
   prints the games still to start today (US/Eastern) and their research: `decisions`, `expert_board`, `signals`,
   `line_movement`, `public_splits`, `prediction_markets` (Kalshi / Polymarket win chance and dollars traded), `news`,
   `teams` (ESPN technique).
4. **Pick**, only when a game is still to start today (otherwise go to step 6 with the draft). Write
   `<scratch>/pick.txt` in the shape the page parses (`PICK_TASK` in `src/actions_tracker/templates/ask.html`):

   ```
   PICK | DAL@SEA | Spread | DAL +6 | THEO DÕI | thấp
   ---
   - **Moneyline:** … numbers with their source …
   - **Technique:** … both teams' numbers …
   Rủi ro: the strongest point against the play.
   Dữ liệu đến {as_of}
   ```

   - At most 2 `PICK` lines, or the single line `NO PICK`. Fields: match, Spread / Total / Moneyline, side with
     its current line, `ĐẶT <stake>u` or `THEO DÕI`, confidence `thấp` / `vừa` / `cao`. Then `---`, 3 to 7 "- "
     bullets, the `Rủi ro:` line and the literal last line `Dữ liệu đến {as_of}` (the build fills the time).
   - Read each game the way `ask.RESEARCH_MODEL` says, and check the trap model of the `bettingskill` skill: a trap
     is only ever a candidate before the result.
   - A play that `decisions` lists as `mine` or `bet` comes first with its stake (`ĐẶT`). A play from the research
     reading alone is `THEO DÕI`: tracked, never worded as a real-money recommendation.
   - Thin or contradictory reading: `NO PICK`, with the reasons as bullets.
   - Every number comes from the printed research. No outside knowledge of teams or players.
   - Continuity: keep the play of the published `packaged_pick` and update its numbers, unless the reading itself
     changed (a line or a split moved clearly, a leader was ruled out, the method now lists a play). When the play
     changes, one bullet says what changed.
   - Vietnamese with diacritics, betting terms in English, "banh" not "bóng", few words.
5. **Final build:** the command of step 3 with `--pick <scratch>/pick.txt` instead of `--tonight`.
6. **Publish:** Artifact tool, `action: "publish"`, the url above, `file_path` = the built file, `capabilities`
   omitted (the stored `sample` and `mcp` declaration is kept).
7. End with one short Vietnamese line: the data time and the pick.

## Never

- Commit, push, open a pull request or edit repository files: the routine only reads the repository.
- Fetch actionnetwork.com (ESPN is fine), or change rules, thresholds or the owner's method.
- Publish to another url, or pass `capabilities` (that would drop what the page needs).
