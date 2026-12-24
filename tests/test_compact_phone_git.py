"""Exercise real Git packing on a disposable phone checkout, including failed verification."""
import importlib.util
import os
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
