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

After pulling the update and restarting cron, the existing five-minute `sync`
job handles maintenance. No extra cron entry is needed. It uses the same lock
as the collector and checks the owner PID before recovering an old lock.
Keep cron stopped while running the manual recovery above.

- Between 03:00 and 05:59 phone time, sync packs at most 24 loose database
  snapshots per run. At other times, it packs at most six when loose Git data
  reaches 512 MiB or free space falls below 4 GiB. Each batch can also include
  up to 512 small commits and trees from the same history. After manual
  recovery, sync can pack these on their own if at least 128 remain and
  the free-space reserve can be maintained.
- Site publishing comes first. Below 512 MiB free, scheduled writes pause
  and sync attempts a recovery batch before contacting GitHub. The next job
  checks available space again. If Git has fewer than two loose database
  snapshots or two won't fit safely, free space outside the tracker first.
- To avoid a full Git repack during recovery, scheduled pulls only allow normal
  Git auto-maintenance during overnight sync with at least 8 GiB free and
  less than 512 MiB loose. Git synchronization no longer hard-resets the
  checkout on failure. A conflicting update may need manual reconciliation.
- Run `python scripts/compact_phone_git.py --status` in the repo to see free
  space, Git storage and the remaining loose database count. This is read-only
  and does not require stopping cron.
- Check `tail -n 40 ~/actions-auto.log`, `df -h .` and `git count-objects -vH`.
  Archiving preserves Git history, so the packed history can still grow.
  These thresholds trigger maintenance and do not cap total storage.
