#!/usr/bin/env bash
# Rented Linux server (Ubuntu 24.04 or newer) as the primary collector; the S21 becomes the standby.
#   sudo apt-get install -y git && git clone https://github.com/hnguyen76/actions-tracker.git ~/actions-tracker
#   bash ~/actions-tracker/scripts/server_setup.sh          # install, then list what is still missing
#   bash ~/actions-tracker/scripts/server_setup.sh start    # when nothing is missing: become primary, install cron
#   bash ~/actions-tracker/scripts/server_setup.sh check    # only the checks, changes nothing
#   bash ~/actions-tracker/scripts/server_setup.sh stop     # remove the cron lines and the role (the S21 takes over)
# Keys are typed or copied onto the server by the owner and stay in gitignored files; nothing here prints them.
set -u
STEP="${1:-install}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO" || exit 1
PY="$REPO/.venv/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)"
KEY="$HOME/.ssh/actions_tracker_deploy"
SSH_URL="git@github.com:hnguyen76/actions-tracker.git"
MISSING=0
missing() { MISSING=$((MISSING + 1)); echo "  THIEU: $1"; }
ok() { echo "  OK: $1"; }

install() {
  echo "== 1/4 Goi he thong (Python, Git, Node.js, cron) =="
  sudo apt-get update -y && sudo apt-get install -y python3 python3-venv python3-pip git cron nodejs npm || exit 1
  # The schedule and the commit stamps are written in US/Eastern, like the phone.
  sudo timedatectl set-timezone America/New_York && sudo systemctl restart cron

  echo "== 2/4 Python cua du an =="
  python3 -m venv .venv && "$PY" -m pip install -q --upgrade pip && "$PY" -m pip install -q -e . || exit 1

  echo "== 3/4 Git =="
  git config user.name >/dev/null || git config user.name "actions-tracker server"
  git config user.email >/dev/null || git config user.email "actions-tracker-server@users.noreply.github.com"
  git config pull.rebase true
  if [ ! -f "$KEY" ]; then
    mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
    ssh-keygen -q -t ed25519 -N "" -C "actions-tracker server" -f "$KEY"
  fi
  git remote set-url origin "$SSH_URL"
  git config core.sshCommand "ssh -i $KEY -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"

  echo "== 4/4 File khoa (tu tay ban tao tren server nay) =="
  if [ ! -f .server_env ]; then
    printf '%s\n' "CLOUDFLARE_API_TOKEN=" "CLOUDFLARE_ACCOUNT_ID=" > .server_env
  fi
  chmod 600 .server_env
}

checks() {
  echo "== Kiem tra =="
  "$PY" -c "import actions_tracker, pandas, requests" 2>/dev/null && ok "Python va thu vien" || missing "chay lai: bash scripts/server_setup.sh"
  major="$(node -v 2>/dev/null | sed -E 's/^v([0-9]+).*/\1/')"
  if [[ "$major" =~ ^[0-9]+$ ]] && [ "$major" -ge 16 ]; then ok "Node.js v$major"; else missing "Node.js 16 tro len (Ubuntu 24.04 co san)"; fi
  [ "$(date +%Z)" = EST ] || [ "$(date +%Z)" = EDT ] && ok "Gio may: US/Eastern" || missing "gio may phai la America/New_York"

  # GitHub: a deploy key with write access. A read-only key is refused here without anything being pushed.
  if git push -q --dry-run origin HEAD:refs/heads/heartbeat 2>/dev/null; then
    ok "GitHub: day du lieu duoc"
  else
    missing "GitHub chua cho day. Vao repo > Settings > Deploy keys > Add deploy key, tick 'Allow write access', dan dong nay:"
    [ -f "$KEY.pub" ] && cat "$KEY.pub"
  fi

  # Cloudflare Pages: an API token with 'Cloudflare Pages: Edit', and the account id, both in .server_env.
  if [ -f .server_env ]; then set -a; . ./.server_env; set +a; fi
  if [ -z "${CLOUDFLARE_API_TOKEN:-}" ] || [ -z "${CLOUDFLARE_ACCOUNT_ID:-}" ]; then
    missing "Cloudflare: mo file .server_env (nano .server_env) va dien CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID"
  elif npx --yes wrangler@2.20.0 pages project list 2>/dev/null | grep -qi trapradar; then
    ok "Cloudflare Pages: thay project trapradar"
  else
    missing "Cloudflare: token khong doc duoc project trapradar (can quyen 'Cloudflare Pages: Edit')"
  fi

  if [ -s .telegram_bot_token ] && [ -s .telegram_chat_id ]; then ok "Telegram"
  else missing "Telegram: chep .telegram_bot_token va .telegram_chat_id tu S21 sang thu muc nay"; fi
  [ -s .odds_api_key ] && ok "The Odds API (Pinnacle)" || echo "  (tuy chon) .odds_api_key: khong co thi khong co line Pinnacle"
  [ -d data/private ] && ok "Lich su split rieng (data/private)" || echo "  (tuy chon) data/private: chep tu S21 de giu lich su split va Kalshi/Polymarket"

  # Every source is asked once, the way the collector asks. A site that refuses this server is reported, not worked around.
  "$PY" - <<'PYEOF'
import sys
import requests
from actions_tracker.fetch import UA
pages = {"Action Network": "https://www.actionnetwork.com/nba/picks", "DraftKings splits": "https://dknetwork.draftkings.com/draftkings-sportsbook-betting-splits/",
         "ESPN": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard", "ScoresAndOdds": "https://www.scoresandodds.com/nba/consensus-picks",
         "Yahoo": "https://sports.yahoo.com/nba/odds/", "Kalshi": "https://api.elections.kalshi.com/trade-api/v2/events?limit=1",
         "Polymarket": "https://gamma-api.polymarket.com/events?limit=1"}
refused = []
for name, url in pages.items():
    try:
        reply = requests.get(url, headers={"User-Agent": UA}, timeout=20)
        code = reply.status_code
        if name == "Action Network" and code == 200 and "__NEXT_DATA__" not in reply.text:
            code = "trang khong co du lieu"
    except requests.RequestException as error:
        code = type(error).__name__
    print(f"  {'OK' if code == 200 else 'BI CHAN'}: {name} ({code})")
    if code != 200:
        refused.append(name)
sys.exit(1 if "Action Network" in refused or "ESPN" in refused else 0)
PYEOF
  [ $? -eq 0 ] || missing "server nay bi Action Network hoac ESPN tu choi: doi nha cung cap/khu vuc khac, hoac giu S21 lam may chinh"
  echo
  if [ "$MISSING" -eq 0 ]; then echo "Du het. Chay: bash scripts/server_setup.sh start"; else echo "Con $MISSING muc. Sua xong chay lai: bash scripts/server_setup.sh check"; fi
}

cron_lines() {
  local J="bash $REPO/scripts/auto_update.sh" L=">> $HOME/actions-auto.log 2>&1"
  echo "PYTHON=$PY"
  echo "2-59/5 * * * * $J sync $L"
  echo "5-50/15 0-10,23 * * * $J news $L"
  echo "*/15 11-22 * * * $J update $L"
  echo "0 23 * * * $J update $L"
  echo "*/15 9-10 * * 0 $J update $L"
  echo "1-59/5 11-23 * * * $J alert $L"
  echo "1-59/5 9-10 * * 0 $J alert $L"
  echo "3-59/5 0-2,9-23 * * * $J live $L"
  echo "3-59/5 6-8 * * 0,6 $J live $L"
  echo "*/2 * * * * $J kickoff-splits $L"
  if [ -s .goatcounter_api_token ]; then echo "12 * * * * $J traffic $L"; fi
}

without_ours() { crontab -l 2>/dev/null | grep -v "auto_update.sh" | grep -v "^PYTHON=$PY\$" || true; }

case "$STEP" in
  install) install; checks ;;
  check) checks ;;
  start)
    checks
    if [ "$MISSING" -ne 0 ]; then exit 1; fi
    echo primary > .machine_role
    kept="$(without_ours)"
    { if [ -n "$kept" ]; then printf '%s\n' "$kept"; fi; cron_lines; } | crontab -
    echo "Server la may chinh. Tren S21 (Termux) chay mot lan:  echo standby > ~/actions-tracker/.machine_role"
    echo "Xem nhat ky: tail -n 40 ~/actions-auto.log" ;;
  stop)
    kept="$(without_ours)"
    printf '%s\n' "$kept" | crontab -
    rm -f .machine_role
    echo "Da tat. Sau 20 phut S21 tu tiep quan." ;;
  *) echo "Dung: server_setup.sh [install | check | start | stop]"; exit 2 ;;
esac
