#!/usr/bin/env bash
# One-time setup on an Android phone with Termux (from F-Droid). Run inside Termux:
#   pkg install -y git && git clone https://github.com/hnguyen76/actions-tracker.git ~/actions-tracker
#   bash ~/actions-tracker/scripts/termux_setup.sh
set -e
REPO="$HOME/actions-tracker"
cd "$REPO"

echo "== 1/6 Cai Python, Node.js va cac goi can thiet (vai phut) =="
pkg update -y && pkg upgrade -y
pkg install -y python git cronie termux-services nodejs-lts
if ! python -c "import pandas" 2>/dev/null; then
  pkg install -y python-pandas 2>/dev/null \
    || { pkg install -y tur-repo && pkg install -y python-pandas; } \
    || pip install pandas
fi
python -c "import requests" 2>/dev/null || pip install requests
python -c "import openpyxl" 2>/dev/null || pip install openpyxl
python -c "import pandas, requests, openpyxl; print('Python OK, pandas', pandas.__version__)"

echo "== 2/6 Telegram (bao truoc tran 15 phut, keo len >= 5 picks) =="
# line/scores now come from ESPN for free; The Odds API key is no longer needed
if [ ! -s .telegram_bot_token ]; then
  read -rsp "Dan token cua bot Telegram (tu BotFather, khong hien len man hinh) roi bam Enter: " tok; echo
  printf '%s' "$tok" > .telegram_bot_token
fi
if [ ! -s .telegram_chat_id ]; then
  read -rp "Telegram chat id (so tren may tinh: file .telegram_chat_id): " chat
  printf '%s' "$chat" > .telegram_chat_id
fi
chmod 600 .telegram_bot_token .telegram_chat_id 2>/dev/null || true
echo "Da luu vao .telegram_bot_token / .telegram_chat_id (khong bao gio duoc commit)."

echo "== 3/6 Tai khoan GitHub de day du lieu =="
git config --global credential.helper store
if [ -z "$(git config --global user.name)" ]; then
  read -rp "GitHub username: " gh_user
  git config --global user.name "$gh_user"
  git config --global user.email "${gh_user}@users.noreply.github.com"
fi
git config --global pull.rebase true

echo "== 4/6 Cloudflare Pages (website chinh trapradar.pages.dev) =="
python scripts/publish_site.py --setup

echo "== 5/6 Chay thu lan dau =="
echo "Khi git hoi: Username = GitHub username, Password = token (fine-grained, chi repo actions-tracker, Contents: Read and write)."
bash scripts/auto_update.sh update

echo "== 6/6 Hen gio (gio cua dien thoai), giong lich tren may tinh =="
# sync: every 5 min 24/7 (no data scan); update: every 15 min 11:00-23:00 (+ Sunday from 09:00);
# news: hourly full slate scan plus news every 15 min overnight; alert: every 5 min through 23:59;
# live: every 5 min from 09:03 through 02:58 the following morning, and Sat-Sun from 06:03 (early European soccer)
# kickoff-splits: every 2 min, limited to fixtures starting in the next 10 min
J="bash $REPO/scripts/auto_update.sh"
L=">> $HOME/actions-auto.log 2>&1"
( crontab -l 2>/dev/null | grep -v auto_update.sh || true
  echo "2-59/5 * * * * $J sync $L"
  echo "5-50/15 0-10,23 * * * $J news $L"
  echo "12 * * * * $J traffic $L"
  echo "*/15 11-22 * * * $J update $L"
  echo "0 23 * * * $J update $L"
  echo "*/15 9-10 * * 0 $J update $L"
  echo "1-59/5 11-23 * * * $J alert $L"
  echo "1-59/5 9-10 * * 0 $J alert $L"
  echo "3-59/5 0-2,9-23 * * * $J live $L"
  echo "3-59/5 6-8 * * 0,6 $J live $L"
  echo "4-59/5 * * * * $J bookscan $L"
  echo "*/2 * * * * $J kickoff-splits $L" ) | crontab -
# shellcheck disable=SC1091
source "$PREFIX/etc/profile.d/start-services.sh" 2>/dev/null || true
sv-enable crond || echo "Neu bao loi: dong Termux, mo lai, roi chay: sv-enable crond"
termux-wake-lock || true
# restart the schedule after a phone reboot (needs the Termux:Boot app from F-Droid, opened once)
mkdir -p "$HOME/.termux/boot"
cat > "$HOME/.termux/boot/start-actions.sh" <<'BOOT'
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
. "$PREFIX/etc/profile.d/start-services.sh"
BOOT
chmod +x "$HOME/.termux/boot/start-actions.sh"
crontab -l
echo "Xong. Nho: Cai dat > Pin > Gioi han su dung nen > 'Ung dung khong bao gio ngu' > them Termux."
echo "Xem nhat ky: tail -n 40 ~/actions-auto.log"
echo "WagerHub chi-doc (tuy chon): cd $REPO && PYTHONPATH=src python -m actions_tracker wagerhub-setup"
echo "WCSports chi-doc (tuy chon): cd $REPO && PYTHONPATH=src python -m actions_tracker wcsports-setup"
echo "SBOBET live soccer chi-doc (tuy chon): cd $REPO && PYTHONPATH=src python -m actions_tracker sbobet-setup"
