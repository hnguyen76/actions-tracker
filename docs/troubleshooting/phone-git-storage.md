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
