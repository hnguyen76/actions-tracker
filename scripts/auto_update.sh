#!/usr/bin/env bash
# Phone (Termux) / home Linux box: scheduled collection plus an always-on lightweight site sync.
#   auto_update.sh update   every 15 min: `run --budget` (picks, ESPN lines/scores, news, rules)
#   auto_update.sh alert    every 5 min:  Telegram message ~10 min before kickoff, when picks lock (collects first)
#   auto_update.sh live     every 5 min:  ESPN live scores + finals (light)
#   auto_update.sh news     every 15 min overnight: the first pass each ET hour scans the full slate; others refresh news
#   auto_update.sh traffic  hourly: cookieless traffic summary + health/anomaly alert to Telegram
#   auto_update.sh bookscan every 5 min: private read-only WagerHub/WCSports scan
#   auto_update.sh kickoff-splits every 2 min: public splits for the final 10 min before kickoff
#   auto_update.sh sync     every 5 min, 24/7: pull code, rebuild locally and publish only when HEAD changed
# Collection jobs: pull -> run -> commit data/actions.db (only when it changed) -> push -> publish site/ directly
# to Cloudflare Pages. GitHub stores code/data; it no longer serves the dashboard.
# Commits are tagged "(phone <mode>)" or "(server <mode>)" so the PC tasks step aside while either is active.
# The cron lines are installed by scripts/termux_setup.sh (phone) and scripts/server_setup.sh (rented server).
#
# Two collectors (owner 2027-01-01): the file .machine_role (gitignored) holds "primary" or "standby".
#   primary  the rented server. Every few minutes it replaces one empty commit on the side branch `heartbeat`.
#   standby  the S21. While that heartbeat is younger than STANDBY_AFTER_S it only mirrors main (no collection,
#            no publishing); when the heartbeat is older or has never been sent it collects and publishes itself.
#   no file  this machine works alone, as before.
set -u
MODE="${1:-update}"
case "$MODE" in
  update) CMD="run --budget" ;;
  alert)  CMD="alert" ;;
  live)   CMD="live" ;;
  news)   CMD="news" ;;
  traffic) CMD="traffic" ;;
  bookscan) CMD="bookscan" ;;
  kickoff-splits) CMD="kickoff-splits" ;;
  sync)   CMD="" ;;
  *) echo "che do khong hop le: $MODE (update | alert | live | news | traffic | bookscan | kickoff-splits | sync)"; exit 2 ;;
esac
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO" || exit 1
export PYTHONPATH="$REPO/src"
export PYTHONIOENCODING=utf-8
PY="${PYTHON:-python}"
LOG="$HOME/actions-auto.log"
stamp="$(date '+%Y-%m-%d %H:%M')"

ROLE=""
if [ -f "$REPO/.machine_role" ]; then ROLE="$(tr -d '[:space:]' < "$REPO/.machine_role")"; fi
MACHINE=phone
case "${PREFIX:-}" in *com.termux*) ;; *) if [ -n "$ROLE" ]; then MACHINE=server; fi ;; esac
# Keys for a machine without a browser login (CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID). Gitignored.
if [ -f "$REPO/.server_env" ]; then set -a; . "$REPO/.server_env"; set +a; fi
HEARTBEAT_REF=refs/heads/heartbeat
HEARTBEAT_EVERY_S=240
STANDBY_AFTER_S=1200
bounded() { if command -v timeout >/dev/null 2>&1; then timeout "$@"; else shift; "$@"; fi; }

# Sent before the lock, so a long run that holds the lock still reports this machine alive.
send_heartbeat() {
  local mark now last tree commit
  mark="$(git rev-parse --git-path actions-heartbeat-sent 2>/dev/null)" || return 0
  now="$(date +%s)"
  last="$(cat "$mark" 2>/dev/null || true)"
  [[ "$last" =~ ^[0-9]+$ ]] || last=0
  [ $((now - last)) -ge "$HEARTBEAT_EVERY_S" ] || return 0
  tree="$(git hash-object -t tree -w /dev/null 2>/dev/null)" || return 0
  commit="$(git -c user.name=actions-tracker -c user.email=actions-tracker@localhost \
    commit-tree "$tree" -m "heartbeat $MACHINE $stamp" 2>/dev/null)" || return 0
  if bounded 30 git push -q -f origin "$commit:$HEARTBEAT_REF" 2>/dev/null; then echo "$now" > "$mark"; fi
}
if [ "$ROLE" = primary ]; then send_heartbeat; fi

# keep the log small
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 2000000 ]; then
  tail -c 500000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
fi

# A manual --all run can legitimately hold this lock for hours.
LOCK="$REPO/.auto_update.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  if [ ! -d "$LOCK" ]; then echo "Không thể tạo khóa. Kiểm tra bộ nhớ."; exit 1; fi
  owner="$(cat "$LOCK/pid" 2>/dev/null || true)"
  if [[ "$owner" =~ ^[0-9]+$ ]] && kill -0 "$owner" 2>/dev/null; then exit 0; fi
  if [ -z "$(find "$LOCK" -maxdepth 0 -mmin +20 2>/dev/null)" ]; then exit 0; fi
  rm -f "$LOCK/pid" && rmdir "$LOCK" && mkdir "$LOCK" || exit 1
fi
trap 'rm -f "$LOCK/pid"; rmdir "$LOCK"' EXIT
echo "$$" > "$LOCK/pid" || exit 1

echo "=== [$stamp] $MODE ==="

# Existing S21 installs learn the new overnight job automatically after they have pulled this version once.
# Restrict this self-heal to Termux; a normal Linux cron remains under its owner's control.
# Append one line to the crontab. The whole crontab is read before it is written back: piping `crontab -l` straight
# into `crontab -` can lose the existing lines if the writer truncates the file before the reader has finished.
add_cron_line() {
  current_cron="$(crontab -l 2>/dev/null || true)"
  { if [ -n "$current_cron" ]; then printf '%s\n' "$current_cron"; fi; echo "$1"; } | crontab -
}

ensure_sync_cron() {
  case "${PREFIX:-}" in
    *com.termux*) ;;
    *) return ;;
  esac
  command -v crontab >/dev/null 2>&1 || return
  if crontab -l 2>/dev/null | grep -Fq "auto_update.sh sync"; then
    return
  fi
  add_cron_line "2-59/5 * * * * bash $REPO/scripts/auto_update.sh sync >> $HOME/actions-auto.log 2>&1"
  echo "Da them lich sync site 24/7 moi 5 phut."
}

ensure_news_cron() {
  case "${PREFIX:-}" in
    *com.termux*) ;;
    *) return ;;
  esac
  command -v crontab >/dev/null 2>&1 || return
  # The old :07/:22/:37/:52 entries collided with sync, which uses the same device lock.
  # Migrate only this checkout's original cron command and keep any custom redirect intact.
  local cron news_job old_slot new_slot
  cron="$(crontab -l 2>/dev/null || true)"
  news_job="0-10,23 * * * bash $REPO/scripts/auto_update.sh news"
  old_slot="7-52/15 $news_job"
  new_slot="5-50/15 $news_job"
  if printf '%s\n' "$cron" | grep -Fq "$old_slot"; then
    printf '%s\n' "$cron" | awk -v old="$old_slot" -v new="$new_slot" '
      $0 == old || index($0, old " ") == 1 { print new substr($0, length(old) + 1); next }
      { print }
    ' | crontab -
    return
  fi
  if printf '%s\n' "$cron" | grep -Fq "auto_update.sh news"; then return; fi
  add_cron_line "$new_slot >> $HOME/actions-auto.log 2>&1"
  echo "Da them lich tin ESPN/Yahoo xuyen dem moi 15 phut."
}

ensure_traffic_cron() {
  case "${PREFIX:-}" in
    *com.termux*) ;;
    *) return ;;
  esac
  command -v crontab >/dev/null 2>&1 || return
  if crontab -l 2>/dev/null | grep -Fq "auto_update.sh traffic"; then
    return
  fi
  add_cron_line "12 * * * * bash $REPO/scripts/auto_update.sh traffic >> $HOME/actions-auto.log 2>&1"
  echo "Đã thêm báo cáo traffic Telegram mỗi giờ."
}

ensure_alert_cron() {
  case "${PREFIX:-}" in
    *com.termux*) ;;
    *) return ;;
  esac
  command -v crontab >/dev/null 2>&1 || return
  if crontab -l 2>/dev/null | grep -Fq "1-59/5 11-23 * * * bash $REPO/scripts/auto_update.sh alert"; then
    return
  fi
  current_cron="$(crontab -l 2>/dev/null || true)"
  ( printf '%s\n' "$current_cron" | grep -v "auto_update.sh alert" || true
    echo "1-59/5 11-23 * * * bash $REPO/scripts/auto_update.sh alert >> $HOME/actions-auto.log 2>&1"
    echo "1-59/5 9-10 * * 0 bash $REPO/scripts/auto_update.sh alert >> $HOME/actions-auto.log 2>&1" ) | crontab -
  echo "Da mo rong lich Telegram den 23:59; tam ngung tu 00:00."
}

ensure_live_cron() {
  case "${PREFIX:-}" in
    *com.termux*) ;;
    *) return ;;
  esac
  command -v crontab >/dev/null 2>&1 || return
  # Sat-Sun 06:00-08:59 too: European soccer kicks off from 06:30 ET and its 2H lines are locked at halftime
  if crontab -l 2>/dev/null | grep -Fq "3-59/5 0-2,9-23 * * * bash $REPO/scripts/auto_update.sh live" \
     && crontab -l 2>/dev/null | grep -Fq "3-59/5 6-8 * * 0,6 bash $REPO/scripts/auto_update.sh live"; then
    return
  fi
  current_cron="$(crontab -l 2>/dev/null || true)"
  ( printf '%s\n' "$current_cron" | grep -v "auto_update.sh live" || true
    echo "3-59/5 0-2,9-23 * * * bash $REPO/scripts/auto_update.sh live >> $HOME/actions-auto.log 2>&1"
    echo "3-59/5 6-8 * * 0,6 bash $REPO/scripts/auto_update.sh live >> $HOME/actions-auto.log 2>&1" ) | crontab -
  echo "Lich live score: 09:00-03:00, them 06:00-09:00 Thu 7/CN (soccer)."
}

ensure_bookscan_cron() {
  case "${PREFIX:-}" in *com.termux*) ;; *) return ;; esac
  command -v crontab >/dev/null 2>&1 || return
  if crontab -l 2>/dev/null | grep -Fq "auto_update.sh bookscan"; then return; fi
  add_cron_line "4-59/5 * * * * bash $REPO/scripts/auto_update.sh bookscan >> $HOME/actions-auto.log 2>&1"
  echo "Đã thêm bookscan chỉ-đọc mỗi 5 phút."
}

ensure_kickoff_splits_cron() {
  case "${PREFIX:-}" in *com.termux*) ;; *) return ;; esac
  command -v crontab >/dev/null 2>&1 || return
  if crontab -l 2>/dev/null | grep -Fq "auto_update.sh kickoff-splits"; then return; fi
  add_cron_line "*/2 * * * * bash $REPO/scripts/auto_update.sh kickoff-splits >> $HOME/actions-auto.log 2>&1"
}

# 0 the primary reported within STANDBY_AFTER_S, 1 it is silent or has never reported, 2 GitHub could not be asked.
SILENT_MIN="?"
primary_state() {
  local listed beat now
  listed="$(bounded 30 git ls-remote origin "$HEARTBEAT_REF" 2>/dev/null)" || return 2
  [ -n "$listed" ] || return 1
  bounded 60 git fetch -q origin "+$HEARTBEAT_REF:refs/remotes/origin/heartbeat" 2>/dev/null || return 2
  beat="$(git log -1 --format=%ct refs/remotes/origin/heartbeat 2>/dev/null)"
  [[ "$beat" =~ ^[0-9]+$ ]] || return 2
  now="$(date +%s)"
  SILENT_MIN=$(( (now - beat) / 60 ))
  if [ $((now - beat)) -lt "$STANDBY_AFTER_S" ]; then return 0; fi
  return 1
}

machine_notice() {
  echo "$1"
  "$PY" -m actions_tracker.machine_notice "$1" 2>/dev/null || true
}

# Only the database differs from main (unpushed data commits or an uncommitted write), nothing else.
only_data_differs() {
  [ -z "$(git diff --name-only origin/main...HEAD 2>/dev/null | grep -v '^data/actions\.db$')" ] &&
    [ -z "$(git status --porcelain --untracked-files=no 2>/dev/null | grep -v ' data/actions\.db$')" ]
}

# The other machine's pushed data wins; this machine's own copy is kept aside as one file, never deleted.
take_main() {
  mkdir -p data/private && cp -f data/actions.db data/private/actions.before-takeover.db 2>/dev/null
  git reset -q --hard origin/main || return 1
  echo "Lay du lieu cua may kia tu main. Ban cu cua may nay: data/private/actions.before-takeover.db"
}

# A passive standby mirrors main so that a takeover starts from the primary's newest data and code.
follow_main() {
  if ! bounded 600 git "${git_opts[@]}" fetch -q origin main 2>/dev/null; then
    echo "Khong ket noi duoc GitHub."
    return 1
  fi
  if [ "$(git rev-parse HEAD 2>/dev/null)" = "$(git rev-parse origin/main 2>/dev/null)" ] &&
      git diff --quiet 2>/dev/null; then
    return 0
  fi
  if git "${git_opts[@]}" merge --ff-only -q origin/main 2>/dev/null; then return 0; fi
  if only_data_differs; then take_main; else echo "Git khac main ngoai du lieu. Giu nguyen."; return 1; fi
}

sync_main() {
  # A full disk or a dirty database is not permission to discard the phone's work.
  if [ -d .git/rebase-merge ] || [ -d .git/rebase-apply ]; then
    echo "Git đang rebase. Giữ nguyên thay đổi trên máy."
    exit 1
  fi
  if ! git "${git_opts[@]}" pull -q --rebase 2>/dev/null; then
    git rebase --abort 2>/dev/null || true
    if git "${git_opts[@]}" fetch -q 2>/dev/null; then
      git "${git_opts[@]}" merge --ff-only -q origin/main 2>/dev/null || {
        # With two collectors the other one may have pushed data while this one could not.
        if [ -n "$ROLE" ] && only_data_differs && take_main; then
          return
        fi
        echo "Git không thể đồng bộ an toàn. Giữ nguyên dữ liệu trên máy."
        exit 1
      }
    else
      echo "Khong ket noi duoc GitHub - chay voi du lieu tren may."
    fi
  fi
}

# Use sync and regular scans in case one of the overlapping cron jobs missed the lock.
phone_pick_recap() {
  case "${PREFIX:-}" in
    *com.termux*)
      if [ -f site/snapshot-data.json ]; then
        "$PY" -m actions_tracker.daily_picks || echo "Chưa chạy được báo cáo pick."
      fi ;;
  esac
}

phone_maintenance() {
  "$PY" scripts/compact_phone_git.py --auto || echo "Không nén được Git. Kiểm tra dung lượng và nhật ký."
}

git_opts=()
# Leave room for SQLite and Git on Termux. Sync can reclaim space even while other writes are paused.
case "${PREFIX:-}" in
  *com.termux*)
    available="$(df -Pk . | awk 'END {print $4}')"
    if [[ "$available" =~ ^[0-9]+$ ]] && [ "$available" -lt 524288 ]; then
      echo "Còn dưới 512 MiB. Tạm dừng ghi dữ liệu để bảo vệ database."
      if [ "$MODE" = sync ]; then phone_maintenance; fi
      exit 1
    fi
    # Don't let Git start an unbounded full repack while thousands of loose DB versions remain.
    # Let normal Git maintenance run on overnight sync once the backlog is small and space is ample.
    git_opts=(-c gc.auto=0 -c maintenance.auto=false)
    if [ "$MODE" = sync ] && [[ "$stamp" =~ " "0[345]: ]] && [[ "$available" =~ ^[0-9]+$ ]] && [ "$available" -ge 8388608 ]; then
      loose_kib="$(LC_ALL=C git count-objects -v 2>/dev/null | awk '/^size: / {print $2}')"
      if [[ "$loose_kib" =~ ^[0-9]+$ ]] && [ "$loose_kib" -lt 524288 ] &&
          "$PY" scripts/compact_phone_git.py --night-idle; then
        git_opts=(-c pack.threads=1)
      fi
    fi ;;
esac

PUBLISHED_HEAD="$(git rev-parse --git-path actions-last-published 2>/dev/null)"
KICKOFF_PENDING="${PUBLISHED_HEAD:+${PUBLISHED_HEAD%/*}/actions-kickoff-splits-pending}"
published_head_changed() {
  current="$(git rev-parse HEAD 2>/dev/null)"
  previous="$(cat "$PUBLISHED_HEAD" 2>/dev/null || true)"
  [ -n "$current" ] && [ "$current" != "$previous" ]
}

publish_site() {
  rebuild="${1:-0}"
  if [ "$rebuild" = 1 ]; then
    "$PY" -m actions_tracker build || return
  fi
  if "$PY" scripts/publish_site.py; then
    git rev-parse HEAD 2>/dev/null > "$PUBLISHED_HEAD"
    [ -z "$KICKOFF_PENDING" ] || rm -f "$KICKOFF_PENDING"
    if [ "$MODE" = update ] && [ "${collection_code:-1}" -eq 0 ]; then
      printf '%s\n' "$scan_hour" > "$scan_stamp"
    fi
  fi
}

COMMITTED=0
collect_and_commit() {
  if [ "$MODE" = update ] && [ -d "$HOME/storage/downloads/Fliff" ]; then
    "$PY" -m actions_tracker.fliff_screen || echo "Còn ảnh Fliff chưa nhập; tiếp tục cập nhật trận."
  fi
  # shellcheck disable=SC2086
  "$PY" -m actions_tracker $CMD
  collection_code=$?
  echo "$MODE ma thoat: $collection_code"
  if [ "$MODE" = bookscan ]; then return; fi
  git add data/actions.db
  if ! git diff --cached --quiet; then
    git "${git_opts[@]}" commit -q -m "data: update $stamp ($MACHINE $MODE)" && COMMITTED=1
  fi
}

ensure_sync_cron
ensure_news_cron
ensure_traffic_cron
ensure_alert_cron
ensure_live_cron
ensure_bookscan_cron
ensure_kickoff_splits_cron

PASSIVE=0
if [ "$ROLE" = standby ]; then
  ACTIVE_MARK="$(git rev-parse --git-path actions-standby-active 2>/dev/null)"
  primary_state
  case $? in
    0) PASSIVE=1
       if [ -n "$ACTIVE_MARK" ] && [ -f "$ACTIVE_MARK" ]; then
         rm -f "$ACTIVE_MARK"
         machine_notice "✅ Server chạy lại. S21 về dự phòng."
       fi ;;
    1) if [ -n "$ACTIVE_MARK" ] && [ ! -f "$ACTIVE_MARK" ]; then
         touch "$ACTIVE_MARK"
         machine_notice "⚠️ Server im lặng $SILENT_MIN phút. S21 tiếp quản."
       fi ;;
    *) # Unknown: keep doing what this machine was doing.
       if [ -z "$ACTIVE_MARK" ] || [ ! -f "$ACTIVE_MARK" ]; then PASSIVE=1; fi ;;
  esac
fi
if [ "$PASSIVE" = 1 ]; then
  case "$MODE" in
    sync) follow_main
          case "${PREFIX:-}" in *com.termux*) phone_maintenance ;; esac
          echo "=== du phong: server dang chay ==="; exit 0 ;;
    bookscan) "$PY" -m actions_tracker bookscan; exit 0 ;;   # private and read-only: stays on the home network
    *) exit 0 ;;
  esac
fi

if [ "$MODE" = kickoff-splits ]; then
  before="$(cat site/data-version.json 2>/dev/null || true)"
  "$PY" -m actions_tracker kickoff-splits || exit $?
  after="$(cat site/data-version.json 2>/dev/null || true)"
  if [ "$after" != "$before" ] && [ -n "$after" ] && [ -n "$KICKOFF_PENDING" ]; then
    touch "$KICKOFF_PENDING"
  fi
  if [ -f "$KICKOFF_PENDING" ]; then publish_site 0; fi
  exit 0
fi
sync_main

# The overnight job never collects or commits data. It only republishes when a new main HEAD has arrived.
if [ "$MODE" = sync ]; then
  if published_head_changed; then
    publish_site 1
  elif [ -f "$KICKOFF_PENDING" ]; then
    publish_site 0
  else
    echo "Site da o ban moi nhat."
  fi
  phone_pick_recap
  # Keep crond alive. The EXIT trap hands this lock back even if an overnight batch fails.
  case "${PREFIX:-}" in *com.termux*) phone_maintenance ;; esac
  echo "=== xong $MODE ==="
  exit 0
fi

# Reuse the installed news schedule. The first available overnight slot collects picks, splits and ESPN
# leaders for the new ET date, even when a different job held the lock at the top of the hour.
scan_hour="$(TZ=America/New_York date '+%Y-%m-%d-%H')"
scan_stamp="$(git rev-parse --git-path actions-last-slate-hour)"
case "$MODE/${scan_hour##*-}" in
  news/0[0-9]|news/10)
    if [ "$(cat "$scan_stamp" 2>/dev/null || true)" != "$scan_hour" ]; then
      MODE=update
      CMD="run --budget"
      echo "Quet lich, expert, bet split va ESPN top 10 cho khung gio $scan_hour ET."
    fi ;;
esac

collect_and_commit
if [ "$COMMITTED" = 1 ] && ! git push -q 2>/dev/null; then
  sync_main
  git push -q 2>/dev/null || echo "Chua push duoc du lieu - lan sau se thu lai."
fi

# Republish for new data, for the regular update clock, or when alert/live pulled a code change first.
if [ "$COMMITTED" = 1 ] || [ "$MODE" = update ] || published_head_changed; then
  rebuild=0
  # Only `update` always rebuilds as part of its command. A live/news/alert run may commit a schema/cache
  # migration without rebuilding (for example when no game is live), so publishing its old site/ would
    # put stale HTML back on Cloudflare Pages after new code was pulled.
  if [ "$MODE" != update ]; then
    rebuild=1
  fi
  publish_site "$rebuild"
fi
case "$MODE" in live|update|news) phone_pick_recap ;; esac
echo "=== xong $MODE ==="
