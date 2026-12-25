"""End-of-day Telegram recap, serialized by the existing Termux collector lock."""

import html
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from actions_tracker.config import TZ

START = time(23, 55)
STATE = Path(".git/actions-pick-recap.json")
SNAPSHOT = Path("site/snapshot-data.json")
ICONS = {"win": "✅", "loss": "❌", "push": "➖", "pending": "⏳"}


def issued_plays(tables, day, conn):
    """Use the site's grades, excluding retrospective picks, duplicates and paper 2H plays."""
    locks = set(conn.execute(
        "SELECT game_id, market FROM decision_method_locks WHERE et_date=? "
        "AND julianday(locked_at) < julianday(start_time)", (day,)
    ))
    plays = {}
    missing = locks.copy()
    for phase, table in (("Pregame", "Decision_Method"), ("2H", "Second_Half_Plays")):
        for row in tables[table]:
            if row["et_date"] != day:
                continue
            key = (int(row["game_id"]), row["market"])
            if phase == "Pregame":
                missing.discard(key)
                if key not in locks or row["status"] in ("unverified", "corrected"):
                    continue
            elif row["action"] != "bet":
                continue
            result = row["result"] if row["result"] in ICONS else "pending"
            plays[phase, key] = dict(row, phase=phase, result=result)
    if missing:
        raise ValueError("Snapshot thiếu pick đã khóa")
    return sorted(plays.values(), key=lambda r: (r["start_time"], r["match"], r["phase"], r["market"]))


def record(rows):
    counts = Counter(r["result"] for r in rows)
    w, l, p, waiting = (counts[k] for k in ("win", "loss", "push", "pending"))
    return f"{w} thắng · {l} thua · {p} hòa" + (f" · {waiting} chờ" if waiting else "")


def pick_line(row):
    market, line = row["market"], row["line"]
    label = row["pick"]
    if market == "ml":
        label += " ML"
    elif line is not None:
        label += f" {line:+g}" if market == "spread" else f" {line:g}"
    return f'{ICONS[row["result"]]} {html.escape(row["match"])} · {html.escape(label)}'


def message(day, plays):
    from actions_tracker.alerts import DASHBOARD, TG_LIMIT

    pending = any(r["result"] == "pending" for r in plays)
    title = "TẠM TÍNH" if pending else "CHỐT NGÀY"
    lines = [f"📊 <b>PICK {title} · {day:%d/%m/%Y} ET</b>"]
    if not plays:
        return "\n".join([*lines, "Hôm nay không có pick chính thức.", DASHBOARD])
    lines.append(f"<b>{len(plays)} pick · {record(plays)}</b>")
    decided = [r for r in plays if r["result"] in ("win", "loss")]
    if decided:
        wins = sum(r["result"] == "win" for r in decided)
        lines.append(f"Tỷ lệ thắng {wins / len(decided):.1%} ({wins}/{len(decided)})")
    for league in sorted({r["league"] for r in plays}):
        lines.append(f'{league.upper()} · {record(r for r in plays if r["league"] == league)}')
    if pending:
        lines.append("⏳ Sẽ cập nhật khi có đủ kết quả.")
    # Keep all totals in one message even when the slate exceeds Telegram's limit.
    groups = []
    for phase, label in (("Pregame", "Cách của bạn"), ("2H", "2H")):
        group = [r for r in plays if r["phase"] == phase]
        if group:
            groups.append((f"<b>{label} · {record(group)}</b>", group))
    remaining = TG_LIMIT - len("\n".join(lines)) - len(DASHBOARD) - sum(len(h) + 2 for h, _ in groups)
    for heading, group in groups:
        lines.extend(["", heading])
        for index, row in enumerate(group):
            detail = pick_line(row)
            if remaining < len(detail) + 100:
                lines.append(f"Còn {len(group) - index} pick trên site.")
                break
            lines.append(detail)
            remaining -= len(detail) + 1
    return "\n".join([*lines, DASHBOARD])


def report(now=None, *, post=None):
    """One recap plus at most one settlement update. Retry on subsequent scheduled passes."""
    now = (now or datetime.now(ZoneInfo(TZ))).astimezone(ZoneInfo(TZ))
    day = now.date() - timedelta(days=int(now.time() < START))
    key = day.isoformat()
    previous = json.loads(STATE.read_text()) if STATE.exists() else {}
    # A new installation should not send yesterday's recap in the afternoon.
    if time(12) <= now.time() < START and previous.get("day") != key:
        return
    if previous.get("day") == key and previous["final"]:
        return
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    generated = datetime.fromisoformat(snapshot["generated_at"])
    if not timedelta(0) <= now - generated <= timedelta(minutes=45):
        return
    with closing(sqlite3.connect("file:data/actions.db?mode=ro", uri=True)) as conn:
        plays = issued_plays(snapshot["tables"], key, conn)
    final = all(r["result"] != "pending" for r in plays)
    if previous.get("day") == key and (not final or len(plays) < previous["count"]):
        return

    from actions_tracker import alerts

    token, chat = alerts.load_telegram(Path.cwd())
    if not token or not chat:
        print("Thiếu cấu hình Telegram cho báo cáo pick.")
        return
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"day": key, "final": final, "count": len(plays)}))
    alerts.send_telegram(token, chat, message(day, plays), attempts=1, timeout=8,
                         **({"post": post} if post else {}))
    tmp.replace(STATE)
    print(f"Đã gửi báo cáo pick ngày {key} ET ({len(plays)} pick).")


if __name__ == "__main__":
    try:
        report()
    except Exception as exc:
        # Telegram exceptions can contain credentials. Never interrupt the live collector.
        print(f"Chưa gửi được báo cáo pick ({type(exc).__name__}).")
