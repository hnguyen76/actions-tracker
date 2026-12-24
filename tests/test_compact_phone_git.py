"""Exercise real Git packing on a disposable phone checkout, including failed verification."""
import importlib.util
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("compact", Path(__file__).parents[1] / "scripts/compact_phone_git.py")
phone = importlib.util.module_from_spec(spec)
spec.loader.exec_module(phone)


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    phone.git("init", "-q")
    phone.git("config", "user.name", "test")
    phone.git("config", "user.email", "test@example.org")
    Path("data").mkdir()
    Path("scripts").mkdir()
    Path("scripts/auto_update.sh").touch()
    Path(".telegram_bot_token").write_text("private test fixture")
    db = Path("data/actions.db")
    sample = os.urandom(256 * 1024)
    for i in range(6):
        db.write_bytes(sample + bytes([i]))
        phone.git("add", "data/actions.db")
        phone.git("commit", "-qm", "local update")
    db.write_bytes(b"staged")
    phone.git("add", "data/actions.db")
    db.write_bytes(b"not yet staged")
    return Path(".git/objects")


def test_batches_preserve_all_snapshots_and_dirty_files(checkout, monkeypatch):
    before = phone.git("log", "--format=%H")
    assert len(phone.loose_snapshots(checkout)) == 6
    monkeypatch.setattr(phone, "MAX_BATCH", 3)
    # Model a tight disk that recovers after two batches.
    free = iter([484, 485, 485, 4100, 4100])
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=next(free) * phone.MIB))
    phone.main()
    assert len(list(checkout.glob("pack/*.pack"))) == 2
    assert phone.loose_snapshots(checkout) == []
    assert phone.git("log", "--format=%H") == before
    phone.git("fsck", "--full")
    assert Path("data/actions.db").read_bytes() == b"not yet staged"
    assert phone.git("show", ":data/actions.db") == "staged"
    assert Path(".telegram_bot_token").read_text() == "private test fixture"


@pytest.mark.parametrize("reason", ["full", "verify", "locked"])
def test_stops_without_removing_loose_originals(checkout, monkeypatch, reason):
    snapshots = phone.loose_snapshots(checkout)
    real = phone.git

    def git(*args, **kwargs):
        if "verify-pack" in args:
            raise subprocess.CalledProcessError(1, args)
        return real(*args, **kwargs)

    monkeypatch.setattr(phone, "git", git)
    free = phone.RESERVE if reason == "full" else 484 * phone.MIB
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=free))
    lock = Path(".auto_update.lock")
    if reason == "locked":
        lock.mkdir()
    with pytest.raises({"full": RuntimeError, "verify": subprocess.CalledProcessError, "locked": FileExistsError}[reason]):
        phone.main()
    assert lock.exists() == (reason == "locked")
    assert phone.loose_snapshots(checkout) == snapshots


def test_full_mode_can_continue_after_recovery(checkout, monkeypatch):
    free = iter([5000, 5000, 5000, 5001, 5001])
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=next(free) * phone.MIB))
    phone.main()
    assert len(phone.loose_snapshots(checkout)) == 6
    phone.main(pack_all=True)
    assert not phone.loose_snapshots(checkout)
    phone.git("fsck", "--full")


def test_sync_limits_batches_and_packs_metadata(checkout, monkeypatch):
    monkeypatch.setattr(phone.time, "localtime", lambda: SimpleNamespace(tm_hour=19))
    monkeypatch.setattr(phone, "DAY_BATCH", 3)
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=3000 * phone.MIB))
    before = phone.git("log", "--format=%H")
    with pytest.raises(RuntimeError, match="sync"):
        phone.main(scheduled=True)
    lock = Path(".auto_update.lock")
    lock.mkdir()
    (lock / "pid").write_text(str(os.getppid()))
    phone.main(scheduled=True)
    assert lock.is_dir()
    assert len(phone.loose_snapshots(checkout)) == 3
    assert not (checkout / before[:2] / before[2:40]).exists()
    assert phone.git("log", "--format=%H") == before
    assert phone.git("show", ":data/actions.db") == "staged"
    assert Path("data/actions.db").read_bytes() == b"not yet staged"
    phone.git("fsck", "--full")


def test_healthy_day_skips_walk_until_threshold_and_night_drains_backlog(checkout, monkeypatch):
    monkeypatch.setattr(phone.time, "localtime", lambda: SimpleNamespace(tm_hour=12))
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=9000 * phone.MIB))
    assert phone.scheduled_limit(checkout) == 0
    monkeypatch.setattr(phone, "LOOSE_LIMIT", phone.MIB)
    assert phone.scheduled_limit(checkout) == phone.DAY_BATCH
    monkeypatch.setattr(phone.time, "localtime", lambda: SimpleNamespace(tm_hour=3))
    assert phone.scheduled_limit(checkout) == phone.NIGHT_BATCH
    phone.compact(checkout, scheduled=True)
    assert phone.loose_snapshots(checkout) == []
    phone.git("fsck", "--full")


def test_termux_sync_recovers_even_before_git_pull_when_critically_low(checkout, tmp_path):
    import sys

    for name in ("auto_update.sh", "compact_phone_git.py"):
        shutil.copy2(Path(__file__).parents[1] / "scripts" / name, Path("scripts") / name)
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    df = fake_bin / "df"
    df.write_text('#!/bin/sh\necho "/dev/test 1000000 600000 400000 60% /"\n')
    df.chmod(0o755)
    env = dict(os.environ, PREFIX="/data/data/com.termux/files/usr", HOME=str(tmp_path),
               PATH=f"{fake_bin}:{os.environ['PATH']}", PYTHON=sys.executable)
    # Keep the synthetic checkout small but exercise the actual script and lock handoff.
    script = Path("scripts/compact_phone_git.py")
    script.write_text(script.read_text().replace("LOOSE_LIMIT = 512 * MIB", "LOOSE_LIMIT = 0"))
    cmd = ["bash", "scripts/auto_update.sh"]
    for mode in ("update", "sync"):
        result = subprocess.run(cmd + [mode], env=env, text=True, capture_output=True)
        assert result.returncode == 1 and "512 MiB" in result.stdout
        assert not Path(".auto_update.lock").exists()
        assert len(phone.loose_snapshots(checkout)) == (6 if mode == "update" else 0), result.stdout
    phone.git("fsck", "--full")
    assert phone.git("show", ":data/actions.db") == "staged"


def test_read_only_status_preserves_running_sync(checkout, capsys):
    lock = Path(".auto_update.lock")
    lock.mkdir()
    (lock / "pid").write_text("123")
    before = phone.object_counts()
    phone.main(report=True)
    assert "6 bản database rời" in capsys.readouterr().out
    assert phone.object_counts() == before
    assert (lock / "pid").read_text() == "123"


def test_sync_packs_metadata_after_manual_cleanup_only_when_safe(checkout, monkeypatch):
    before = phone.git("log", "--format=%H")
    phone.pack_batch(checkout, [oid for oid, size in phone.loose_snapshots(checkout)])
    metadata = []
    assert not phone.loose_snapshots(checkout, metadata=metadata)
    assert metadata
    monkeypatch.setattr(phone, "MIN_METADATA", len(metadata))
    monkeypatch.setattr(phone, "scheduled_limit", lambda _: 6)
    disk = SimpleNamespace(free=phone.RESERVE)
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: disk)
    phone.compact(checkout, scheduled=True)
    assert len(list(checkout.glob("pack/*.pack"))) == 1
    disk.free += 50 * phone.MIB
    phone.compact(checkout, scheduled=True)
    assert len(list(checkout.glob("pack/*.pack"))) == 2
    assert all(not (checkout / oid[:2] / oid[2:]).exists() for oid in metadata)
    assert phone.git("log", "--format=%H") == before
    assert phone.git("show", ":data/actions.db") == "staged"
    assert Path("data/actions.db").read_bytes() == b"not yet staged"
    phone.git("fsck", "--full")


def test_on_demand_batch_uses_lock_and_ignores_daytime_threshold(checkout, monkeypatch):
    monkeypatch.setattr(phone, "NIGHT_BATCH", 3)
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=9000 * phone.MIB))
    lock = Path(".auto_update.lock")
    lock.mkdir()
    with pytest.raises(FileExistsError, match="Tracker"):
        phone.main(once=True)
    assert len(phone.loose_snapshots(checkout)) == 6
    lock.rmdir()
    phone.main(once=True)
    assert len(phone.loose_snapshots(checkout)) == 3
    assert not lock.exists()
    phone.git("fsck", "--full")
