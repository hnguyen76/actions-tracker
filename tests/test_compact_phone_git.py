"""Exercise real Git packing on a disposable phone checkout, including failed verification."""
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("compact", Path(__file__).parents[1] / "scripts/compact_phone_git.py")
phone = importlib.util.module_from_spec(spec)
spec.loader.exec_module(phone)


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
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
    assert sum(p["bytes"] for p in phone.read_reports().values()) == (4100 - 484) * phone.MIB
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
    assert not phone.read_reports()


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
    monkeypatch.setattr(phone.time, "localtime", lambda: SimpleNamespace(tm_hour=3, tm_min=7, tm_sec=0))
    monkeypatch.setattr(phone, "games_idle", lambda: True)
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
    script.write_text(script.read_text().replace("free = shutil.disk_usage(objects).free", "free = 400 * MIB"))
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


@pytest.fixture
def night_db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("data").mkdir(exist_ok=True)
    with sqlite3.connect("data/actions.db") as db:
        db.executescript("""
            CREATE TABLE games(id INTEGER, start_time TEXT, status TEXT);
            CREATE TABLE live_scores(game_id INTEGER, state TEXT);
            CREATE TABLE live_game_ids(game_id INTEGER, espn_event_id TEXT);
            CREATE TABLE daily_schedule_events(espn_event_id TEXT, et_date TEXT, payload TEXT);
            CREATE TABLE soccer_games(start_time TEXT, state TEXT);
        """)
        yield db
    db.close()


def test_cross_midnight_slate_needs_the_matching_final(night_db):
    now = datetime(2026, 12, 25, 8, 2, tzinfo=timezone.utc)
    start = "2026-12-25T03:30:00.000Z"
    event = json.dumps(dict(start_time=start, status="live"))
    night_db.execute("INSERT INTO daily_schedule_events VALUES('espn', '2026-12-24', ?)", (event,))
    night_db.execute("INSERT INTO games VALUES(7, ?, NULL)", (start,))
    night_db.execute("INSERT INTO live_game_ids VALUES(7, 'other')")
    night_db.execute("INSERT INTO live_scores VALUES(7, 'post')")
    night_db.commit()
    assert not phone.games_idle(now)
    night_db.execute("UPDATE live_game_ids SET espn_event_id='espn'")
    night_db.execute("UPDATE live_scores SET state='in'")
    night_db.commit()
    assert not phone.games_idle(now)
    night_db.execute("UPDATE live_scores SET state='post'")
    night_db.commit()
    assert phone.games_idle(now)


@pytest.mark.parametrize("minutes,state,ready", [
    (-150, "live", False), (-60, "scheduled", False), (-15, "delayed", False),
    (30, "scheduled", False), (31, "scheduled", True), (-20, "postponed", True),
    (-15, "canceled", True), (-5, "final", True), (-7200, "live", True),
])
@pytest.mark.parametrize("table", ["games", "soccer_games", "daily_schedule_events"])
def test_night_guards_all_slates(night_db, table, minutes, state, ready):
    now = datetime(2026, 12, 25, 8, 2, tzinfo=timezone.utc)
    start = (now + timedelta(minutes=minutes)).isoformat()
    if table == "daily_schedule_events":
        event = json.dumps(dict(start_time=start, status=state))
        night_db.execute("INSERT INTO daily_schedule_events VALUES('id', ?, ?)", (start[:10], event))
    elif table == "games":
        night_db.execute("INSERT INTO games VALUES(7, ?, ?)", (start, state))
    else:
        night_db.execute("INSERT INTO soccer_games VALUES(?, ?)", (start, state))
    night_db.commit()
    assert phone.games_idle(now) is ready


@pytest.mark.parametrize("minute,expected", [(2, 135), (4, 15), (5, 0), (7, 180), (57, 135), (59, 15)])
def test_night_budget_leaves_time_for_news_and_morning(minute, expected):
    assert phone.night_seconds(SimpleNamespace(tm_hour=5, tm_min=minute, tm_sec=0)) == expected


def test_night_drains_multiple_packs_above_target_and_preserves_history(checkout, monkeypatch):
    monkeypatch.setattr(phone, "NIGHT_BATCH", 5)
    monkeypatch.setattr(phone.time, "localtime", lambda: SimpleNamespace(tm_hour=3, tm_min=7, tm_sec=0))
    monkeypatch.setattr(phone, "games_idle", lambda: True)
    # No free-space target for night batches. Simulate space gained after each pack.
    free = iter(range(10000, 10010))
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=next(free) * phone.MIB))
    before = phone.git("log", "--format=%H")
    phone.compact(checkout, scheduled=True)
    assert len(list(checkout.glob("pack/*.pack"))) == 2
    assert not phone.loose_snapshots(checkout)
    assert phone.git("log", "--format=%H") == before
    assert phone.git("show", ":data/actions.db") == "staged"
    assert Path("data/actions.db").read_bytes() == b"not yet staged"
    phone.git("fsck", "--full")


@pytest.mark.parametrize("pause", ["time", "game", "unreadable"])
def test_night_yields_and_resumes_next_sync(checkout, monkeypatch, pause):
    monkeypatch.setattr(phone, "NIGHT_BATCH", 3)
    monkeypatch.setattr(phone.time, "localtime", lambda: SimpleNamespace(tm_hour=4, tm_min=7, tm_sec=0))
    free = iter(range(10000, 10015))
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=next(free) * phone.MIB))
    clock = [0]
    monkeypatch.setattr(phone.time, "monotonic", lambda: clock[0])
    real_pack = phone.pack_batch

    def pack(*args):
        real_pack(*args)
        if pause == "time":
            clock[0] += 185
        if pause == "game":
            monkeypatch.setattr(phone, "games_idle", lambda: False)

    monkeypatch.setattr(phone, "pack_batch", pack)
    if pause != "unreadable":
        monkeypatch.setattr(phone, "games_idle", lambda: True)
    phone.compact(checkout, scheduled=True)
    assert len(phone.loose_snapshots(checkout)) == (6 if pause == "unreadable" else 3)
    monkeypatch.setattr(phone, "games_idle", lambda: True)
    phone.compact(checkout, scheduled=True)
    assert not phone.loose_snapshots(checkout)
    phone.git("fsck", "--full")


def test_termux_failed_verification_hands_lock_back_to_scanner(checkout, tmp_path):
    import sys

    for name in ("auto_update.sh", "compact_phone_git.py"):
        shutil.copy2(Path(__file__).parents[1] / "scripts" / name, Path("scripts") / name)
    script = Path("scripts/compact_phone_git.py")
    script.write_text(script.read_text().replace("time.localtime()", "time.struct_time((2026,12,25,3,7,0,4,359,0))")
                      .replace("if games_idle():", "if True:"))
    Path(".git/actions-last-published").write_text(phone.git("rev-parse", "HEAD"))
    Path("src").mkdir()
    Path("src/actions_tracker.py").write_text("import sys\nprint('scan resumed', sys.argv[1])")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for name, body in {
        "git": f'''case " $* " in
          *" pull "*) exit 0 ;;
          *" verify-pack "*) echo "verification failed" >&2; exit 1 ;;
          *) exec "{shutil.which('git')}" "$@" ;;
        esac''',
        "df": 'echo "/dev/test 107000000 105000000 2000000 99% /"',
        "sv": 'touch "$HOME/service-changed"; exit 1',
        "crontab": 'exit 0',
    }.items():
        cmd = fake_bin / name
        cmd.write_text("#!/bin/sh\n" + body + "\n")
        cmd.chmod(0o755)
    env = dict(os.environ, PREFIX="/data/data/com.termux/files/usr", HOME=str(tmp_path),
               PATH=f"{fake_bin}:{os.environ['PATH']}", PYTHON=sys.executable)
    base = ["bash", "scripts/auto_update.sh"]
    result = subprocess.run(base + ["sync"], env=env, capture_output=True, text=True, check=True)
    assert "verification failed" in result.stderr
    assert "Không nén được Git" in result.stdout
    assert not Path(".auto_update.lock").exists()
    assert len(phone.loose_snapshots(checkout)) == 6
    scan = subprocess.run(base + ["kickoff-splits"], env=env, capture_output=True, text=True, check=True)
    assert "scan resumed kickoff-splits" in scan.stdout
    assert not Path("service-changed").exists()
    assert not Path(".auto_update.lock").exists()
    phone.git("fsck", "--full")


def test_morning_report_uses_phone_time_verified_changes_and_current_free(checkout, monkeypatch):
    Path(".telegram_chat_id").write_text("fake-chat")
    morning = datetime(2026, 12, 26, 7)
    phone.record_cleanup(1_000_000_000, now=morning - timedelta(hours=19))
    phone.record_cleanup(2_500_000_000, now=morning - timedelta(hours=4))
    phone.record_cleanup(-100_000_000, now=morning - timedelta(hours=3))
    phone.record_cleanup(200_000_000, now=morning - timedelta(hours=1))
    phone.record_cleanup(4_000_000_000, now=morning)
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=5_430_000_000))
    sent = []

    def post(url, data, timeout):
        assert data["chat_id"] == "fake-chat" and timeout == 8
        sent.append(data["text"])
        return SimpleNamespace(status_code=200)

    phone.morning_report(now=morning - timedelta(seconds=1), post=post)
    assert not sent
    phone.morning_report(now=morning + timedelta(minutes=2), post=post)
    phone.morning_report(now=morning + timedelta(minutes=7), post=post)
    assert len(sent) == 1
    assert all(x in sent[0] for x in ("26/12/2026", "3,60 GB", "2,40 GB", "5,43 GB", "07:02"))
    assert "fake-chat" not in phone.REPORT_PATH.read_text()
    assert "private test fixture" not in phone.REPORT_PATH.read_text()
    phone.record_cleanup(now=morning + timedelta(days=1))
    phone.morning_report(now=morning + timedelta(days=1), post=post)
    assert len(sent) == 2 and "4,00 GB" in sent[1] and "3,60 GB" not in sent[1]
    assert len(phone.read_reports()) == 2


def test_report_retries_only_on_later_sync_without_logging_credentials(checkout, monkeypatch, capsys):
    from actions_tracker import alerts

    morning = datetime(2026, 12, 26, 7, 7)
    attempts = []

    def post(url, **kwargs):
        attempts.append(kwargs["data"]["text"])
        if len(attempts) == 1:
            raise alerts.requests.Timeout(url)
        return SimpleNamespace(status_code=200)

    phone.morning_report(now=morning, post=post)
    assert not attempts
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "fake-chat")
    phone.morning_report(now=morning, post=post)
    assert len(attempts) == 1 and not phone.read_reports()
    assert "private test fixture" not in capsys.readouterr().out
    phone.morning_report(now=morning + timedelta(minutes=5), post=post)
    assert len(attempts) == 2 and "Chưa có số liệu" in attempts[1]
    phone.morning_report(now=morning.replace(hour=12) + timedelta(days=1), post=post)
    assert len(attempts) == 2


def test_auto_sends_with_no_work_and_only_after_owner_check(checkout, monkeypatch):
    from actions_tracker import alerts

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 26, 7, 2)

    monkeypatch.setattr(phone, "datetime", Clock)
    monkeypatch.setattr(phone, "scheduled_limit", lambda _: 0)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "fake-chat")
    sent = []
    monkeypatch.setattr(alerts, "send_telegram", lambda token, chat, text, **kw: sent.append(text))
    phone.record_cleanup(now=datetime(2026, 12, 26, 3, 2))
    with pytest.raises(RuntimeError, match="sync"):
        phone.main(scheduled=True)
    assert not sent
    lock = Path(".auto_update.lock")
    lock.mkdir()
    (lock / "pid").write_text(str(os.getppid()))
    phone.main(scheduled=True)
    phone.main(scheduled=True)
    assert len(sent) == 1
    assert "0,00 GB" in sent[0] and "Còn trống" in sent[0]
    assert "Lịch sử Git đang chiếm" in sent[0]
    assert lock.is_dir()


def test_morning_after_partial_night_reports_only_successful_batches(checkout, monkeypatch):
    now = datetime(2026, 12, 26, 4, 2)
    phone.record_cleanup(1_250_000_000, now=now)
    phone.record_cleanup(now=now, failed=True)
    message = phone.storage_message(now.replace(hour=7), phone.read_reports()["2026-12-26"], 8_000_000_000)
    assert "1,25 GB" in message and "bị lỗi" in message and "8,00 GB" in message


@pytest.mark.parametrize("revision", [
    "d418626519a988af5ceddf518dc072d7f3e9d270", "6d264d7e7fbd0594d313d9c8cffb4379510a6a5c",
])
def test_requested_storage_preview_only_on_originating_phone(checkout, monkeypatch, revision):
    now = datetime(2026, 12, 25, 12, 27, tzinfo=timezone(timedelta(hours=-5)))
    phone.record_cleanup(440_000_000, now=now - timedelta(minutes=4))
    before = phone.read_reports()
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "fixture")
    sent = []

    def post(url, **kw):
        sent.append(kw["data"]["text"])
        return SimpleNamespace(status_code=200)

    monkeypatch.setattr(phone, "git", lambda *args: revision + " pull: Fast-forward")
    phone.requested_preview(now=now, post=post)
    monkeypatch.setattr(phone, "git", lambda *args: revision + " commit: data: update")
    phone.requested_preview(now=now + timedelta(hours=1), post=post)
    assert not sent
    phone.requested_preview(now=now, post=post)
    phone.requested_preview(now=now, post=post)
    assert len(sent) == 1 and "0,44 GB" in sent[0] and "12:27" in sent[0] and "Gửi thử" in sent[0]
    assert before == phone.read_reports()


def _packs(checkout, count=6):
    """One pack per database version, as many small day batches leave behind."""
    for oid, _ in phone.loose_snapshots(checkout)[:count]:
        phone.pack_batch(checkout, [oid])
    return sorted(path.name for path in checkout.glob("pack/*.pack"))


def test_merge_joins_small_packs_into_one_copy_and_keeps_every_version(checkout):
    before = phone.git("log", "--format=%H")
    packs = _packs(checkout)
    versions = [phone.git("rev-parse", f"{rev}:data/actions.db") for rev in before.split()]
    (checkout / "pack" / "multi-pack-index").write_bytes(b"stale")
    size = sum(path.stat().st_size for path in checkout.glob("pack/*.pack"))
    assert len(packs) == 6 and phone.merge_packs(checkout) == 6
    merged = list(checkout.glob("pack/*.pack"))
    assert len(merged) == 1 and merged[0].stat().st_size < size / 5
    assert len(list(checkout.glob("pack/*.idx"))) == 1 and not (checkout / "pack" / "multi-pack-index").exists()
    assert phone.git("log", "--format=%H") == before
    for oid in versions:
        assert phone.git("cat-file", "-t", oid) == "blob"
    phone.git("fsck", "--full")
    assert phone.merge_packs(checkout) == 0                      # one pack left: nothing to rewrite


@pytest.mark.parametrize("reason", ["verify", "full", "few", "kept", "raw"])
def test_merge_keeps_the_original_packs_when_it_cannot_finish(checkout, monkeypatch, reason):
    packs = _packs(checkout, 3 if reason == "few" else 6)
    real = phone.git
    if reason == "verify":
        monkeypatch.setattr(phone, "git", lambda *args, **kw: "" if "verify-pack" in args else real(*args, **kw))
        with pytest.raises(RuntimeError, match="xác minh"):
            phone.merge_packs(checkout)
    else:
        if reason == "full":
            monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=phone.RESERVE))
        if reason == "kept":
            for name in packs[:3]:
                (checkout / "pack" / name).with_suffix(".keep").touch()
        if reason == "raw":
            monkeypatch.setattr(phone, "MERGE_RAW", 700 * 1024)  # two versions at most
        assert phone.merge_packs(checkout) == 0
    assert set(packs) <= {path.name for path in checkout.glob("pack/*.pack")}
    real("fsck", "--full")


def test_night_slot_merges_after_the_loose_versions_and_a_healthy_day_does_not(checkout, monkeypatch):
    _packs(checkout, 4)
    monkeypatch.setattr(phone, "games_idle", lambda: True)
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=9000 * phone.MIB))
    monkeypatch.setattr(phone.time, "localtime", lambda: SimpleNamespace(tm_hour=12, tm_min=7, tm_sec=0))
    phone.compact(checkout, scheduled=True)
    assert len(list(checkout.glob("pack/*.pack"))) == 4
    monkeypatch.setattr(phone.time, "localtime", lambda: SimpleNamespace(tm_hour=3, tm_min=7, tm_sec=0))
    phone.compact(checkout, scheduled=True)
    assert not phone.loose_snapshots(checkout) and len(list(checkout.glob("pack/*.pack"))) == 1
    phone.git("fsck", "--full")


def test_low_space_day_merges_once_but_never_during_a_game(checkout, monkeypatch):
    _packs(checkout, 5)
    monkeypatch.setattr(phone.shutil, "disk_usage", lambda _: SimpleNamespace(free=3000 * phone.MIB))
    monkeypatch.setattr(phone.time, "localtime", lambda: SimpleNamespace(tm_hour=15, tm_min=7, tm_sec=0))
    monkeypatch.setattr(phone, "games_idle", lambda: False)
    phone.compact(checkout, scheduled=True)
    assert len(list(checkout.glob("pack/*.pack"))) == 5
    monkeypatch.setattr(phone, "games_idle", lambda: True)
    phone.compact(checkout, scheduled=True)
    assert len(list(checkout.glob("pack/*.pack"))) == 1


def test_only_day_old_git_temp_files_are_dropped(checkout):
    old, fresh = checkout / "pack" / "tmp_pack_old", checkout / "pack" / "tmp_pack_new"
    for path in (old, fresh):
        path.write_bytes(b"x" * 2048)
    os.utime(old, (1, 1))
    phone.drop_stale_temp(checkout)
    assert not old.exists() and fresh.exists()
