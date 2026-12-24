"""Pack loose historical actions.db blobs in small, verified batches on a nearly full phone.

Long manual recovery runs with cron stopped. --once uses the collector lock for one batch. Termux sync can also run one bounded batch
under its own lock. Never check out files, change refs, expire reflogs or run a full repack.
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

MIB = 1024 ** 2
RESERVE = 128 * MIB
TARGET = 2 * 1024 * MIB
MAX_BATCH = 32
LOOSE_LIMIT = 512 * MIB
LOW_FREE = 4 * 1024 * MIB
DAY_BATCH = 6
NIGHT_BATCH = 24
MAX_METADATA = 512
MIN_METADATA = 128
METADATA_BUDGET = 20 * 1024


def git(*args, stdin=None):
    return subprocess.run(["git", *args], input=stdin, text=True, stdout=subprocess.PIPE,
                          check=True).stdout.strip()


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


def pack_batch(objects, batch):
    # Git writes the index last. Check every object before asking Git to drop packed duplicates.
    prefix = objects / "pack" / "pack"
    checksum = git("pack-objects", "--threads=1", "--window=2", "--depth=8", "--delta-base-offset",
                   str(prefix), stdin="".join(oid + "\n" for oid in batch))
    index = f"{prefix}-{checksum}.idx"
    verified = git("-c", "pack.threads=1", "verify-pack", "-v", index)
    members = {fields[0] for fields in map(str.split, verified.splitlines())
               if len(fields) >= 5 and fields[1] in ("blob", "tree", "commit")}
    if members != set(batch):
        raise RuntimeError("Không xác minh được đủ đối tượng Git. Giữ nguyên các bản rời.")
    git("prune-packed")


def object_counts():
    counts = subprocess.run(["git", "count-objects", "-v"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            check=True, text=True, env=dict(os.environ, LC_ALL="C")).stdout
    return dict(line.split(": ", 1) for line in counts.splitlines() if ": " in line)


def status(objects):
    stats = object_counts()
    free = shutil.disk_usage(objects).free
    print(f"Còn trống {free // MIB} MiB.")
    print(f"Git có {stats['count']} đối tượng rời ({int(stats['size']) // 1024} MiB), "
          f"{stats['packs']} gói đã nén ({int(stats['size-pack']) // 1024} MiB).")
    print(f"Có {len(loose_snapshots(objects))} bản database rời.")
    if free < 512 * MIB:
        print("Dưới 512 MiB. Các lượt ghi đang bị giới hạn. Kiểm tra nhật ký sync.")
    elif free < LOW_FREE or int(stats["size"]) * 1024 >= LOOSE_LIMIT:
        print("Đã đến ngưỡng dọn Git ban ngày. Kiểm tra nhật ký sync.")


def scheduled_limit(objects):
    # Local time matches the phone cron schedule. Use only one small batch between live polls.
    free = shutil.disk_usage(objects).free
    if free < LOW_FREE:
        print(f"Bộ nhớ thấp: còn {free // MIB} MiB.", flush=True)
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
    metadata = []
    snapshots = loose_snapshots(objects, metadata=metadata if bounded else None)
    print(f"Có {len(snapshots)} bản database rời trong Git.", flush=True)
    # Manual recovery packs only database blobs. Drain the leftover commits and trees
    # in later sync ticks even when no new pair of database versions has accumulated.
    metadata_budget = len(metadata) * METADATA_BUDGET
    if bounded and len(snapshots) < 2 and len(metadata) >= MIN_METADATA:
        if shutil.disk_usage(objects).free >= RESERVE + metadata_budget:
            pack_batch(objects, metadata)
            print(f"Đã nén và kiểm tra {len(metadata)} commit và tree trong Git.", flush=True)
    while len(snapshots) >= 2:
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
        print(f"Đang nén {len(batch)} bản…", flush=True)
        pack_batch(objects, batch + metadata)
        del snapshots[:len(batch)]
        after = shutil.disk_usage(objects).free
        print(f"Đã nén và kiểm tra {len(batch)} bản. Còn trống {after // MIB} MiB.", flush=True)
        if bounded:
            break
        if after <= free:
            print("Dung lượng trống không tăng. Dừng nén.")
            break
    free = shutil.disk_usage(objects).free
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
        return compact(Path(".git/objects"), scheduled=True)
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
    modes.add_argument("--auto", action="store_true", help="one maintenance batch inside auto_update.sh sync")
    modes.add_argument("--all", action="store_true", help="continue after 2 GiB free, with cron still stopped")
    try:
        args = parser.parse_args()
        main(args.all, scheduled=args.auto, report=args.status, once=args.once)
    except (OSError, subprocess.CalledProcessError, RuntimeError) as exc:
        sys.exit(f"Dừng dọn Git: {exc}")
