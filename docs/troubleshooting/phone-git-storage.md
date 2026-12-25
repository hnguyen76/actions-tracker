# Termux runs out of space while collecting games

Frequent commits can leave thousands of loose versions of `data/actions.db` in Git.
Pause scheduled jobs with `sv down crond` and let any active update finish. In
`~/actions-tracker`, check `df -h .`, `git count-objects -vH` and
`git --no-optional-locks status -sb`. A large `size` and a small `size-pack`
indicate that packing loose objects may help. A large `size-pack` alone needs
a different diagnosis.

With the phone charging and cron paused, run:

```sh
termux-wake-lock
python scripts/compact_phone_git.py
df -h .
```

The script stops once at least 2 GiB is free. It uses one packing thread and
budgets for uncompressed blobs plus a 128 MiB reserve. It checks each new
pack with `git verify-pack` before `git prune-packed` removes redundant loose
copies of packed objects. It leaves branches, commits, credentials, the index
and the working database in place. If interrupted, check that the process is
no longer running before inspecting any leftover lock. Do not reset the checkout
or remove the Git directory.

When the phone can stay idle longer, repeat with
`python scripts/compact_phone_git.py --all` while cron is paused to process
remaining batches. This can take hours. New commits will accumulate again.
After success, check the available space and working tree. If the only changes
are expected untracked local files, run `bash scripts/auto_update.sh update`,
check for the Cloudflare Pages success message and resume with `sv up crond`.

## One batch on demand

With cron running, use `python scripts/compact_phone_git.py --once` to process
at most 24 database snapshots and 512 small history objects without waiting
for a threshold or pulling code. This uses the collector lock. If busy, let
the current task finish before trying again. Do not remove the lock. The
long-running manual modes above still require stopping cron.

## Automatic maintenance on Termux

Once the phone pulls this version, the existing five-minute `sync` runs the
cleanup under the tracker lock. Leave `crond` running. An exit trap releases
the lock on success or error, so the next scheduled scan can run. No new
cron job or service restart is required. Keep cron stopped only during
long manual recovery.

- From 03:00 to 05:59 phone time, each sync can pack multiple batches of
  up to 24 database versions. There is no free-space target for this work.
  Each run budgets up to three minutes and leaves a 45-second margin before
  the overnight news/full scan and 06:00. A batch already in progress is
  allowed to finish verifying. Later ticks and nights resume from the
  remaining loose objects. One isolated database version waits for a partner.
- Before the overnight work and between batches, check the last 18 hours
  and next 30 minutes of the local schedule, including soccer and ESPN-only
  fixtures. A linked final score closes a stale prior-day ESPN listing.
  Missing or unreadable tables, ongoing games and unresolved starts defer
  the overnight work. This check makes no network requests.
- During the day, sync packs at most six versions when loose Git data reaches
  512 MiB or free space falls below 4 GiB. A sync can include up to 512 small
  commits and trees from the same history. After manual recovery, sync can
  pack these on their own if at least 128 remain and the reserve is available.
- Review the latest night runs with `grep 'Dọn đêm' ~/actions-auto.log | tail`.
  The number of loose objects is the work remaining. The actual space saved
  depends on how similar those database versions are.
- Site publishing comes first. Below 512 MiB free, scheduled writes pause
  and sync attempts one emergency batch even during live games before contacting GitHub. The next job
  checks available space again. If Git has fewer than two loose database
  snapshots or two won't fit safely, free space outside the tracker first.
- To avoid a full Git repack during recovery, scheduled pulls only allow normal
  Git auto-maintenance during overnight sync with at least 8 GiB free and
  less than 512 MiB loose, after the game check passes. Git synchronization no longer hard-resets the
  checkout on failure. A conflicting update may need manual reconciliation.
- Run `python scripts/compact_phone_git.py --status` in the repo to see free
  space, Git storage and the remaining loose database count. This is read-only
  and does not require stopping cron.
- Check `tail -n 40 ~/actions-auto.log`, `df -h .` and `git count-objects -vH`.
  Archiving preserves Git history, so the packed history can still grow.
  These thresholds trigger maintenance and do not cap total storage.

## Morning Telegram summary

The first Termux sync from 07:00 through 11:59 phone time sends a storage
summary using the tracker's existing Telegram bot and chat. No extra cron
entry or setup is needed. A failed send is retried by later morning syncs.
The collector lock and the saved success marker prevent another send after
a confirmed delivery. The script also runs this check on days with no packing.

The summary covers the period ending at 07:00. Tracking begins on the first
sync or verified batch after installation. The 03:00–06:00 amount is included
in the total. Each verified batch contributes the change in free space during
that batch. Other phone activity during the same interval can affect this
estimate. Free space is measured again at delivery. Values use decimal GB,
so they can differ from the binary units in `df -h`.

Only two reporting periods are retained locally in `.git/actions-storage.json`.
No credentials or messages are saved in the file. To check delivery, run
`grep 'bộ nhớ S21' ~/actions-auto.log | tail`.
