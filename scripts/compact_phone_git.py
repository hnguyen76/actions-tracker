"""Pack loose historical actions.db blobs in small, verified batches on a nearly full phone.

Run manually from the phone checkout with cron stopped. Never check out files, change refs,
expire reflogs or run a full repack. Stop after recovering enough space for normal updates.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

MIB = 1024 ** 2
RESERVE = 128 * MIB
TARGET = 2 * 1024 * MIB
MAX_BATCH = 32


def git(*args, stdin=None):
    return subprocess.run(["git", *args], input=stdin, text=True, stdout=subprocess.PIPE,
                          check=True).stdout.strip()


def loose_snapshots(objects):
    history = git("rev-list", "--objects", "--all", "--reflog", "--", "data/actions.db")
    ids = []
    for line in history.splitlines():
        oid, _, path = line.partition(" ")
        if path == "data/actions.db" and (objects / oid[:2] / oid[2:]).is_file():
            ids.append(oid)
    if not ids:
        return []
    sizes = git("cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)",
                stdin="".join(oid + "\n" for oid in ids))
    return [(oid, int(size)) for oid, kind, size in map(str.split, sizes.splitlines()) if kind == "blob"]


def pack_batch(objects, batch):
    # Git writes the index last. Check every object before asking Git to drop packed duplicates.
    prefix = objects / "pack" / "pack"
    checksum = git("pack-objects", "--threads=1", "--window=2", "--depth=8", "--delta-base-offset",
                   str(prefix), stdin="".join(oid + "\n" for oid in batch))
    index = f"{prefix}-{checksum}.idx"
    verified = git("-c", "pack.threads=1", "verify-pack", "-v", index)
    members = {row.split()[0] for row in verified.splitlines() if " blob " in row}
    if members != set(batch):
        raise RuntimeError("Không xác minh được đủ bản database. Giữ nguyên các bản rời.")
    git("prune-packed")


def compact(objects, pack_all=False):
    snapshots = loose_snapshots(objects)
    print(f"Có {len(snapshots)} bản database rời trong Git.", flush=True)
    while len(snapshots) >= 2:
        free = shutil.disk_usage(objects).free
        if not pack_all and free >= TARGET:
            break
        budget = free - RESERVE
        batch = []
        for oid, size in snapshots[:MAX_BATCH]:
            # Use uncompressed sizes, plus headroom for the pack header, index and zlib overhead.
            budget -= size + size // 100 + 4096
            if budget < 0:
                break
            batch.append(oid)
        if len(batch) < 2:
            raise RuntimeError("Không đủ chỗ cho hai bản. Hãy giải phóng thêm dung lượng ngoài Git.")
        print(f"Đang nén {len(batch)} bản…", flush=True)
        pack_batch(objects, batch)
        del snapshots[:len(batch)]
        after = shutil.disk_usage(objects).free
        print(f"Đã nén và kiểm tra {len(batch)} bản. Còn trống {after // MIB} MiB.", flush=True)
        if after <= free:
            print("Dung lượng trống không tăng. Dừng nén.")
            break
    free = shutil.disk_usage(objects).free
    print(f"Còn trống {free // MIB} MiB.")
    if free < TARGET:
        raise RuntimeError("Chưa đạt 2 GiB trống. Giữ crond tạm dừng và kiểm tra kết quả.")


def main(pack_all=False):
    os.chdir(git("rev-parse", "--show-toplevel"))
    if not Path("scripts/auto_update.sh").is_file() or not Path("data/actions.db").is_file():
        raise RuntimeError("Không tìm thấy thư mục actions-tracker trên điện thoại.")
    if git("rev-parse", "--git-common-dir") != ".git":
        raise RuntimeError("Chỉ chạy trong bản Git chính trên điện thoại.")
    lock = Path(".auto_update.lock")
    lock.mkdir()
    try:
        compact(Path(".git/objects"), pack_all)
    finally:
        lock.rmdir()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="continue after 2 GiB free, with cron still stopped")
    try:
        main(parser.parse_args().all)
    except (OSError, subprocess.CalledProcessError, RuntimeError) as exc:
        sys.exit(f"Dừng dọn Git: {exc}")
