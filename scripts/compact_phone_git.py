"""Pack loose historical actions.db blobs in small, verified batches on a nearly full phone.

Long manual recovery runs with cron stopped. --once takes the collector lock for one batch.
Termux sync uses its existing lock for time-limited overnight work. Never check out files,
change refs, expire reflogs or run a full repack.

Each batch pack keeps one whole copy of the database (17 MB compressed on 2026-12-31) while the versions differ by
about 0.03 MB, so 135 commits a day left 200-400 MB a day behind. merge_packs() joins those packs into one that keeps
a single whole copy: six real packs went from 102 to 18 MB with all 36 versions inside.
"""
import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

MIB = 1024 ** 2
RESERVE = 128 * MIB
TARGET = 2 * 1024 * MIB
MAX_BATCH = 32
LOOSE_LIMIT = 512 * MIB
LOW_FREE = 4 * 1024 * MIB
DAY_BATCH = 6
NIGHT_BATCH = 24
NIGHT_SLICE = 180
NIGHT_BUFFER = 45
FINISHED = {"complete", "post", "final", "canceled", "cancelled", "postponed"}
MAX_METADATA = 512
MIN_METADATA = 128
METADATA_BUDGET = 20 * 1024
MERGE_RAW = 3 * 1024 * MIB       # unpacked bytes per merge: about 40 s on a PC core, so it fits a night slot
MERGE_MAX = 12
MERGE_MIN = 4                    # fewer small packs than this are not worth rewriting
MERGE_DEPTH = 50
MERGE_SECONDS = 90               # a night slot with less time than this left starts no merge
STALE_TEMP = 24 * 3600


# The collector lock serializes both compaction and reporting. Keep only two
# local reporting periods and never put storage observations in the public DB.
REPORT_HOUR = 7
REPORT_PATH = Path(".git/actions-storage.json")


def read_reports():
    if not REPORT_PATH.exists():
        return {}
    reports = json.loads(REPORT_PATH.read_text(encoding="utf-8"))
    if not isinstance(reports, dict):
        raise ValueError("Invalid storage report")
    return reports


def save_reports(reports):
    temporary = REPORT_PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(reports), encoding="utf-8")
    temporary.replace(REPORT_PATH)


def record_cleanup(delta=None, *, now=None, failed=False):
    """Record the signed free-space difference of a verified batch, or an idle check."""
    now = now or datetime.now()
    today = now.date()
    end = (today + timedelta(days=int(now.hour >= REPORT_HOUR))).isoformat()
    try:
        reports = read_reports()
        previous = reports.get(end)
        period = dict(previous or {"start": now.isoformat(), "bytes": 0, "night": None})
        if 3 <= now.hour < 6:
            period["night"] = (period["night"] or 0) + (delta or 0)
        period["bytes"] += delta or 0
        if failed:
            period["failed"] = True
        if previous != period:
            reports[end] = period
            tomorrow = (today + timedelta(days=1)).isoformat()
            save_reports({k: v for k, v in reports.items() if k in (today.isoformat(), tomorrow)})
    except (OSError, ValueError, KeyError, TypeError):
        print("Không lưu được số liệu dọn bộ nhớ. Lịch quét vẫn tiếp tục.")


def storage_message(now, period, free, *, preview=False, git_size=None):
    def gb(size):
        return f"{max(0, size) / 1_000_000_000:.2f} GB".replace(".", ",")

    lines = [f"📱 <b>Bộ nhớ S21 · {now:%d/%m/%Y}</b>"]
    if preview:
        lines.append("🧪 Gửi thử · số liệu hiện tại")
    if period:
        start = datetime.fromisoformat(period["start"])
        end = f"{now:%H:%M}" if preview else f"{REPORT_HOUR:02d}:00"
        lines.append(f"🧹 Đã dọn khoảng <b>{gb(period['bytes'])}</b> từ {start:%H:%M %d/%m} "
                     f"đến {end} hôm nay")
        night = period["night"]
        lines.append("🌙 Trong đó, ca 03:00–06:00 dọn được " + gb(night) if night is not None
                     else "🌙 Chưa ghi nhận lượt kiểm tra ca đêm")
        if period.get("failed"):
            lines.append("⚠️ Có lượt dọn bị lỗi. Số liệu chỉ gồm các đợt đã xác minh.")
    else:
        lines.append("🧹 Chưa có số liệu dọn bộ nhớ cho kỳ này.")
    if git_size is not None:      # what is left after the cleanup: this is the number that must stop growing
        lines.append(f"📦 Lịch sử Git đang chiếm {gb(git_size)}")
    lines.append(f"💾 Còn trống <b>{gb(free)}</b> lúc {now:%H:%M}")
    return "\n".join(lines)


def requested_preview(*, now=None, post=None):
    """One expiring preview on the originating Termux checkout only, under the tracker lock."""
    now = now or datetime.now().astimezone()
    if not datetime(2026, 12, 25, 17, 19, tzinfo=timezone.utc) <= now < datetime(2026, 12, 25, 18, tzinfo=timezone.utc):
        return
    marker = Path(".git/actions-storage-preview-20261225")
    if marker.exists() or "com.termux" not in os.environ.get("PREFIX", ""):
        return
    try:
        # A clone or another collector pulling the same public revision must never send.
        # The last update raced a merge and was rebased. Match the preceding local commit too.
        origins = ("d418626519a988af5ceddf518dc072d7f3e9d270", "6d264d7e7fbd0594d313d9c8cffb4379510a6a5c")
        log = git("reflog", "show", "--max-count=150", "--format=%H %gs", "HEAD")
        if not any(line.startswith(rev + " commit: ") for rev in origins for line in log.splitlines()):
            return
        from actions_tracker import alerts

        token, chat = alerts.load_telegram(Path.cwd())
        if not token or not chat:
            return
        period = read_reports().get((now.date() + timedelta(days=int(now.hour >= REPORT_HOUR))).isoformat())
        text = storage_message(now, period, shutil.disk_usage(".git").free, preview=True)
        # Reserve before dispatch. Don't duplicate a message if the phone loses the response.
        marker.touch(exist_ok=False)
        alerts.send_telegram(token, chat, text, attempts=1, timeout=8,
                             **({"post": post} if post is not None else {}))
        marker.write_text("sent")
        print("Đã gửi thử báo cáo bộ nhớ S21 qua Telegram.")
    except Exception as exc:
        print(f"Chưa xác nhận được báo cáo thử S21 ({type(exc).__name__}).")


def morning_report(*, now=None, post=None):
    """One successful report per phone-local morning. A later sync retries failed delivery."""
    now = now or datetime.now()
    if not REPORT_HOUR <= now.hour < 12:
        return
    day = now.date().isoformat()
    try:
        reports = read_reports()
        period = reports.get(day, {})
        if period.get("sent"):
            return
        # Avoid loading the application and pandas on ordinary maintenance ticks.
        from actions_tracker import alerts

        token, chat = alerts.load_telegram(Path.cwd())
        if not token or not chat:
            print("Báo cáo bộ nhớ S21 thiếu cấu hình Telegram.")
            return
        message = storage_message(now, period, shutil.disk_usage(".git").free, git_size=folder_size(Path(".git/objects")))
        alerts.send_telegram(token, chat, message, attempts=1, timeout=8,
                             **({"post": post} if post is not None else {}))
        reports[day] = dict(period, sent=True)
        save_reports(reports)
        print("Đã gửi báo cáo bộ nhớ S21 qua Telegram.")
    except Exception as exc:
        # Never expose bot URLs, chat IDs or response bodies in phone logs.
        print(f"Chưa hoàn tất báo cáo bộ nhớ S21 ({type(exc).__name__}).")


def git(*args, stdin=None):
    # Bound individual Git calls so a wedged packer cannot hold the scan lock indefinitely.
    return subprocess.run(["git", *args], input=stdin, text=True, stdout=subprocess.PIPE,
                          timeout=300, check=True).stdout.strip()


def loose_snapshots(objects, *, metadata=None):
    history = git("rev-list", "--objects", "--all", "--reflog", "--", "data/actions.db")
    ids = []
    # The same path-limited walk includes the commits and trees that reference the database.
    small = 0
    for line in history.splitlines():
        oid, _, path = line.partition(" ")
        snapshot = path == "data/actions.db"
        if not snapshot and (metadata is None or small >= MAX_METADATA or path not in ("", "data")):
            continue
        if (objects / oid[:2] / oid[2:]).is_file():
            ids.append(oid)
            if not snapshot:
                small += 1
    if not ids:
        return []
    sizes = git("cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)",
                stdin="".join(oid + "\n" for oid in ids))
    snapshots = []
    for oid, kind, size in map(str.split, sizes.splitlines()):
        if kind == "blob":
            snapshots.append((oid, int(size)))
        elif metadata is not None and kind in ("tree", "commit") and int(size) <= 16384:
            metadata.append(oid)
    return snapshots


def pack_batch(objects, batch, depth=8):
    # Git writes the index last. Check every object before asking Git to drop packed duplicates.
    prefix = objects / "pack" / "pack"
    checksum = git("pack-objects", "--threads=1", "--window=2", f"--depth={depth}", "--delta-base-offset",
                   str(prefix), stdin="".join(oid + "\n" for oid in batch))
    index = f"{prefix}-{checksum}.idx"
    verified = git("-c", "pack.threads=1", "verify-pack", "-v", index)
    members = {fields[0] for fields in map(str.split, verified.splitlines())
               if len(fields) >= 5 and fields[1] in ("blob", "tree", "commit", "tag")}
    if members != set(batch):
        raise RuntimeError("Không xác minh được đủ đối tượng Git. Giữ nguyên các bản rời.")
    git("prune-packed")
    return Path(index)


def small_packs(objects):
    """The smallest packs that fit one merge, as (index path, object ids), or [] when there are too few."""
    packs = []
    for index in sorted((objects / "pack").glob("pack-*.idx")):
        if any(index.with_suffix(kind).exists() for kind in (".keep", ".promisor")) or \
                not index.with_suffix(".pack").exists():
            continue
        with index.open("rb") as stream:
            listed = subprocess.run(["git", "show-index"], stdin=stream, stdout=subprocess.PIPE, text=True,
                                    timeout=60, check=True).stdout
        ids = [line.split()[1] for line in listed.splitlines()]
        sizes = git("cat-file", "--batch-check=%(objectsize)", stdin="".join(oid + "\n" for oid in ids))
        packs.append((sum(map(int, sizes.split())), index, ids))
    chosen, raw = [], 0
    for size, index, ids in sorted(packs, key=lambda pack: pack[0]):
        raw += size
        if raw > MERGE_RAW or len(chosen) == MERGE_MAX:
            break
        chosen.append((index, ids))
    return chosen if len(chosen) >= MERGE_MIN else []


def merge_packs(objects):
    """Join the small packs into one verified pack, then drop the originals. Returns how many were joined."""
    chosen = small_packs(objects)
    if not chosen:
        return 0
    before = shutil.disk_usage(objects).free
    total = sum(index.with_suffix(".pack").stat().st_size for index, _ in chosen)
    if before < RESERVE + total:
        print("Chưa đủ chỗ để gộp gói Git.", flush=True)
        return 0
    merged = pack_batch(objects, sorted({oid for _, ids in chosen for oid in ids}), depth=MERGE_DEPTH)
    # Every object is verified in the new pack. A multi-pack index would still name the old ones.
    (objects / "pack" / "multi-pack-index").unlink(missing_ok=True)
    for index, _ in chosen:
        if index.name != merged.name:
            for kind in (".idx", ".rev", ".bitmap", ".pack"):     # index first, as Git does
                index.with_suffix(kind).unlink(missing_ok=True)
    after = shutil.disk_usage(objects).free
    record_cleanup(after - before)
    print(f"Đã gộp {len(chosen)} gói Git: {total // MIB} → "
          f"{merged.with_suffix('.pack').stat().st_size // MIB} MiB. Còn trống {after // MIB} MiB.", flush=True)
    return len(chosen)


def drop_stale_temp(objects):
    """Half-written files of Git processes that Android killed. The lock is ours and a day has passed."""
    freed = 0
    for path in [*objects.glob("pack/tmp_*"), *objects.glob("??/tmp_obj_*")]:
        stat = path.stat()
        if path.is_file() and time.time() - stat.st_mtime > STALE_TEMP:
            path.unlink()
            freed += stat.st_size
    if freed:
        record_cleanup(freed)
        print(f"Đã xóa file tạm Git dở dang: {freed // MIB} MiB.", flush=True)


def object_counts():
    counts = subprocess.run(["git", "count-objects", "-v"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            check=True, timeout=60, text=True, env=dict(os.environ, LC_ALL="C")).stdout
    return dict(line.split(": ", 1) for line in counts.splitlines() if ": " in line)


def folder_size(folder):
    total = 0
    for root, _, names in os.walk(folder):       # links are not followed
        for name in names:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
    return total


def status(objects):
    stats = object_counts()
    free = shutil.disk_usage(objects).free
    print(f"Còn trống {free // MIB} MiB.")
    print(f"Git có {stats['count']} đối tượng rời ({int(stats['size']) // 1024} MiB), "
          f"{stats['packs']} gói đã nén ({int(stats['size-pack']) // 1024} MiB).")
    print(f"Có {len(loose_snapshots(objects))} bản database rời.")
    print(f"Có {len(small_packs(objects))} gói nhỏ có thể gộp ở lượt tới.")
    temp = sum(path.stat().st_size for path in [*objects.glob("pack/tmp_*"), *objects.glob("??/tmp_obj_*")])
    print(f"File tạm Git dở dang: {temp // MIB} MiB.")
    home = Path.home()
    places = {"Git": Path(".git"), "data/private": Path("data/private"), "data": Path("data"), "site": Path("site"),
              "npm (~/.npm)": home / ".npm", "~/.cache": home / ".cache"}
    for name, size in sorted(((n, folder_size(p)) for n, p in places.items()), key=lambda item: -item[1]):
        print(f"  {size // MIB:6d} MiB  {name}")
    if free < 512 * MIB:
        print("Dưới 512 MiB. Các lượt ghi đang bị giới hạn. Kiểm tra nhật ký sync.")
    elif free < LOW_FREE or int(stats["size"]) * 1024 >= LOOSE_LIMIT:
        print("Đã đến ngưỡng dọn Git ban ngày. Kiểm tra nhật ký sync.")


def night_seconds(local):
    # Yield before the next overnight news/full scan (:05, :20, :35, :50) or morning.
    minute = local.tm_min
    until_scan = ((5 - minute) % 15) * 60 - local.tm_sec
    until_morning = ((6 - local.tm_hour) * 60 - minute) * 60 - local.tm_sec
    return max(0, min(NIGHT_SLICE, min(until_scan, until_morning) - NIGHT_BUFFER))


def games_idle(now=None):
    """Use the local slate and final scores without changing the DB or calling a provider."""
    now = now or datetime.now(timezone.utc)
    # Include last evening across midnight and leave room for pregame jobs.
    low, high = now - timedelta(hours=18), now + timedelta(minutes=30)
    bounds = (low.isoformat(), high.isoformat())
    window = "julianday(start_time) BETWEEN julianday(?) AND julianday(?)"
    with closing(sqlite3.connect("file:data/actions.db?mode=ro", uri=True, timeout=1)) as db:
        # An ESPN slate from yesterday can still say live after a later score poll
        # recorded the final. Match by event ID, never by names or the date alone.
        fixtures = {}
        for event_id, payload in db.execute(
                "SELECT espn_event_id, payload FROM daily_schedule_events WHERE et_date BETWEEN ? AND ?",
                ((low.date() - timedelta(days=1)).isoformat(), high.date().isoformat())):
            event = json.loads(payload)
            if low <= datetime.fromisoformat(event["start_time"]) <= high:
                fixtures[event_id] = event["status"]
        for event_id, status, score in db.execute(
                """SELECT i.espn_event_id, g.status, s.state FROM games g
                   LEFT JOIN live_game_ids i ON i.game_id=g.id
                   LEFT JOIN live_scores s ON s.game_id=g.id WHERE """ + window, bounds):
            if score in ("in", "live") or (status in ("in", "live") and score not in FINISHED):
                return False
            if score in FINISHED or status in FINISHED:
                fixtures.pop(event_id, None)
            elif fixtures.get(event_id) not in FINISHED:
                return False
        if any(state not in FINISHED for state in fixtures.values()):
            return False
        return all(state in FINISHED for state, in db.execute(
            "SELECT state FROM soccer_games WHERE " + window, bounds))


def night_ready():
    try:
        if games_idle():
            return True
        print("Dọn đêm tạm hoãn. Có trận chưa kết thúc hoặc sắp bắt đầu.", flush=True)
    except (sqlite3.Error, ValueError, TypeError, KeyError, OSError) as exc:
        print(f"Dọn đêm tạm hoãn. Chưa xác minh được lịch trận ({type(exc).__name__}).", flush=True)
    return False


def scheduled_limit(objects):
    # Local time matches the phone cron schedule. Keep emergency recovery available 24/7.
    free = shutil.disk_usage(objects).free
    if free < LOW_FREE:
        print(f"Bộ nhớ thấp: còn {free // MIB} MiB.", flush=True)
    if free < 512 * MIB:
        return DAY_BATCH
    if 3 <= time.localtime().tm_hour < 6:
        return NIGHT_BATCH
    if free >= LOW_FREE:
        # Skip the history walk on a healthy phone. Git reports loose size in KiB.
        if int(object_counts()["size"]) * 1024 < LOOSE_LIMIT:
            return 0
    return DAY_BATCH


def compact(objects, pack_all=False, *, scheduled=False, once=False):
    bounded = scheduled or once
    limit = scheduled_limit(objects) if scheduled else NIGHT_BATCH if once else MAX_BATCH
    if not limit:
        return
    overnight = scheduled and limit == NIGHT_BATCH
    if overnight:
        deadline = time.monotonic() + night_seconds(time.localtime())
        if time.monotonic() >= deadline or not night_ready():
            return
    if bounded:
        drop_stale_temp(objects)
    metadata = []
    snapshots = loose_snapshots(objects, metadata=metadata if bounded else None)
    print(f"Có {len(snapshots)} bản database rời trong Git.", flush=True)
    # Manual recovery packs only database blobs. Drain the leftover commits and trees
    # in later sync ticks even when no new pair of database versions has accumulated.
    metadata_budget = len(metadata) * METADATA_BUDGET
    if bounded and len(snapshots) < 2 and len(metadata) >= MIN_METADATA:
        before = shutil.disk_usage(objects).free
        if before >= RESERVE + metadata_budget:
            pack_batch(objects, metadata)
            record_cleanup(shutil.disk_usage(objects).free - before)
            print(f"Đã nén và kiểm tra {len(metadata)} commit và tree trong Git.", flush=True)
    packed = 0
    last_seconds = 0
    while len(snapshots) >= 2:
        if overnight:
            if time.monotonic() + last_seconds >= deadline or (packed and not night_ready()):
                break
            started = time.monotonic()
        free = shutil.disk_usage(objects).free
        if not bounded and not pack_all and free >= TARGET:
            break
        budget = free - RESERVE - metadata_budget
        batch = []
        for oid, size in snapshots[:limit]:
            # Use uncompressed sizes, plus headroom for the pack header, index and zlib overhead.
            budget -= size + size // 100 + 4096
            if budget < 0:
                break
            batch.append(oid)
        if len(batch) < 2:
            raise RuntimeError("Không đủ chỗ cho hai bản. Hãy giải phóng thêm dung lượng ngoài Git.")
        # Avoid stranding one loose snapshot when two pairs would fit instead.
        if overnight and len(batch) >= 3 and len(snapshots) == len(batch) + 1:
            batch.pop()
        print(f"Đang nén {len(batch)} bản…", flush=True)
        pack_batch(objects, batch + metadata)
        if overnight:
            last_seconds = time.monotonic() - started
        packed += len(batch)
        metadata = []
        metadata_budget = 0
        del snapshots[:len(batch)]
        after = shutil.disk_usage(objects).free
        record_cleanup(after - free)
        print(f"Đã nén và kiểm tra {len(batch)} bản. Còn trống {after // MIB} MiB.", flush=True)
        if bounded and not overnight:
            break
        if after <= free:
            print("Dung lượng trống không tăng. Dừng nén.")
            break
    # Joining packs needs the time of a few scans: a night slot, a nearly full phone between games, or --once.
    merge_seconds = MERGE_SECONDS
    while bounded and (time.monotonic() + merge_seconds < deadline if overnight
                       else once or shutil.disk_usage(objects).free < LOW_FREE) and night_ready():
        started = time.monotonic()
        if not merge_packs(objects) or not overnight:
            break
        merge_seconds = max(MERGE_SECONDS, time.monotonic() - started)
    free = shutil.disk_usage(objects).free
    if overnight:
        print(f"Dọn đêm đã nén {packed} bản, còn {len(snapshots)} bản rời. Trả khóa cho lịch quét.")
    print(f"Còn trống {free // MIB} MiB.")
    if free < TARGET and not bounded:
        raise RuntimeError("Chưa đạt 2 GiB trống. Giữ crond tạm dừng và kiểm tra kết quả.")


def main(pack_all=False, *, scheduled=False, report=False, once=False):
    os.chdir(git("rev-parse", "--show-toplevel"))
    if not Path("scripts/auto_update.sh").is_file() or not Path("data/actions.db").is_file():
        raise RuntimeError("Không tìm thấy thư mục actions-tracker trên điện thoại.")
    if git("rev-parse", "--git-common-dir") != ".git":
        raise RuntimeError("Chỉ chạy trong bản Git chính trên điện thoại.")
    if report:
        return status(Path(".git/objects"))
    lock = Path(".auto_update.lock")
    owner = lock / "pid"
    if scheduled:
        if not owner.is_file() or owner.read_text().strip() != str(os.getppid()):
            raise RuntimeError("Thiếu khóa của tiến trình sync.")
        record_cleanup()
        try:
            return compact(Path(".git/objects"), scheduled=True)
        except (OSError, subprocess.SubprocessError, RuntimeError):
            record_cleanup(failed=True)
            raise
        finally:
            requested_preview()
            morning_report()
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise FileExistsError("Tracker đang có khóa. Chờ lượt hiện tại kết thúc rồi thử lại.") from exc
    try:
        owner.write_text(str(os.getpid()))
        objects = Path(".git/objects")
        if once:
            print(f"Trước khi dọn còn trống {shutil.disk_usage(objects).free // MIB} MiB.", flush=True)
        compact(objects, pack_all, once=once)
    finally:
        owner.unlink(missing_ok=True)
        lock.rmdir()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--once", action="store_true", help="pack one batch now under the phone lock")
    modes.add_argument("--status", action="store_true", help="read-only storage and Git snapshot counts")
    modes.add_argument("--night-idle", action="store_true", help="check before enabling native Git maintenance")
    modes.add_argument("--auto", action="store_true", help="scheduled maintenance inside auto_update.sh sync")
    modes.add_argument("--all", action="store_true", help="continue after 2 GiB free, with cron still stopped")
    try:
        args = parser.parse_args()
        if args.night_idle:
            sys.exit(0 if night_ready() else 1)
        main(args.all, scheduled=args.auto, report=args.status, once=args.once)
    except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
        sys.exit(f"Dừng dọn Git: {exc}")
