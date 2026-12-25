"""The phone's overnight sync republishes code changes without starting a data collection."""

import os
import shutil
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_sync_builds_and_publishes_once_per_head_without_collecting(tmp_path):
    repo = tmp_path / "repo"
    scripts = repo / "scripts"
    fake_bin = tmp_path / "bin"
    scripts.mkdir(parents=True)
    fake_bin.mkdir()
    (repo / ".git").mkdir()
    shutil.copy2(ROOT / "scripts" / "auto_update.sh", scripts / "auto_update.sh")

    git = fake_bin / "git"
    git.write_text("""#!/bin/sh
if [ "$1" = rev-parse ] && [ "$2" = --git-path ]; then echo .git/actions-last-published; exit 0; fi
if [ "$1" = rev-parse ] && [ "$2" = HEAD ]; then echo abc123; exit 0; fi
if [ "$1" = pull ]; then exit 0; fi
exit 0
""", "utf-8")
    git.chmod(0o755)
    calls = tmp_path / "python-calls"
    python = fake_bin / "python"
    python.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> '{calls}'\n", "utf-8")
    python.chmod(0o755)

    env = os.environ.copy()
    env.update({"PATH": f"{fake_bin}:{env['PATH']}", "PY": str(python), "HOME": str(tmp_path / "home")})
    env.pop("PREFIX", None)
    command = ["bash", str(scripts / "auto_update.sh"), "sync"]
    subprocess.run(command, cwd=repo, env=env, check=True)
    subprocess.run(command, cwd=repo, env=env, check=True)

    assert calls.read_text("utf-8").splitlines() == ["-m actions_tracker build", "scripts/publish_site.py"]
    assert (repo / ".git" / "actions-last-published").read_text("utf-8").strip() == "abc123"


def test_live_commit_rebuilds_before_publish_so_old_html_cannot_return(tmp_path):
    script = (ROOT / "scripts" / "auto_update.sh").read_text("utf-8")
    publish_block = script.split("# Republish for new data", 1)[1]
    assert 'if [ "$MODE" != update ]; then' in publish_block
    assert 'publish_site "$rebuild"' in publish_block


def test_termux_setup_installs_always_on_sync_and_overnight_news_crons():
    setup = (ROOT / "scripts" / "termux_setup.sh").read_text("utf-8")
    assert "pkg install -y python git cronie termux-services nodejs-lts" in setup
    assert "python scripts/publish_site.py --setup" in setup
    assert '2-59/5 * * * * $J sync $L' in setup
    assert '5-50/15 0-10,23 * * * $J news $L' in setup
    assert '*/2 * * * * $J kickoff-splits $L' in setup


def test_termux_setup_advertises_manual_read_only_wagerhub_setup_without_cron():
    setup = (ROOT / "scripts" / "termux_setup.sh").read_text("utf-8")
    assert "python -m actions_tracker wagerhub-setup" in setup
    cron = setup.split('J="bash $REPO/scripts/auto_update.sh"', 1)[-1]
    assert "wagerhub-collect" not in cron


def test_existing_termux_install_self_heals_overnight_news_cron():
    script = (ROOT / "scripts" / "auto_update.sh").read_text("utf-8")
    assert 'auto_update.sh news' in script
    assert '5-50/15 $news_job' in script


def test_telegram_alert_schedule_runs_after_9pm_until_midnight():
    setup = (ROOT / "scripts" / "termux_setup.sh").read_text("utf-8")
    script = (ROOT / "scripts" / "auto_update.sh").read_text("utf-8")
    assert '1-59/5 11-23 * * * $J alert $L' in setup
    assert '1-59/5 11-22 * * * $J alert $L' not in setup
    assert '1-59/5 11-23 * * * bash $REPO/scripts/auto_update.sh alert' in script
    assert 'ensure_alert_cron' in script


def test_live_score_schedule_runs_every_five_minutes_until_3am():
    setup = (ROOT / "scripts" / "termux_setup.sh").read_text("utf-8")
    script = (ROOT / "scripts" / "auto_update.sh").read_text("utf-8")
    assert '3-59/5 0-2,9-23 * * * $J live $L' in setup
    assert '3-59/5 9-23 * * * $J live $L' not in setup
    assert '3-59/5 0-2,9-23 * * * bash $REPO/scripts/auto_update.sh live' in script
    assert 'ensure_live_cron' in script
    # Sat-Sun mornings too: European soccer from 06:30 ET, its 2H lines are locked at halftime
    assert '3-59/5 6-8 * * 0,6 $J live $L' in setup
    assert '3-59/5 6-8 * * 0,6 bash $REPO/scripts/auto_update.sh live' in script


def test_existing_termux_cron_is_replaced_with_late_alert_schedule(tmp_path):
    repo, fake_bin = tmp_path / "repo", tmp_path / "bin"
    scripts = repo / "scripts"
    scripts.mkdir(parents=True)
    fake_bin.mkdir()
    (repo / ".git").mkdir()
    shutil.copy2(ROOT / "scripts" / "auto_update.sh", scripts / "auto_update.sh")
    state = tmp_path / "crontab"
    state.write_text(
        f"2-59/5 * * * * bash {scripts / 'auto_update.sh'} sync >> {tmp_path}/actions-auto.log 2>&1\n"
        f"7-52/15 0-10,23 * * * bash {scripts / 'auto_update.sh'} news >> {tmp_path}/actions-auto.log 2>&1\n"
        f"1-59/5 11-22 * * * bash {scripts / 'auto_update.sh'} alert >> {tmp_path}/actions-auto.log 2>&1\n"
        f"1-59/5 9-10 * * 0 bash {scripts / 'auto_update.sh'} alert >> {tmp_path}/actions-auto.log 2>&1\n"
        f"3-59/5 9-23 * * * bash {scripts / 'auto_update.sh'} live >> {tmp_path}/actions-auto.log 2>&1\n",
        "utf-8",
    )
    crontab = fake_bin / "crontab"
    crontab.write_text("""#!/bin/sh
if [ "$1" = "-l" ]; then cat "$CRON_STATE"; exit 0; fi
if [ "$1" = "-" ]; then cat > "$CRON_STATE"; exit 0; fi
exit 2
""", "utf-8")
    crontab.chmod(0o755)
    git = fake_bin / "git"
    git.write_text("""#!/bin/sh
if [ "$1" = rev-parse ] && [ "$2" = --git-path ]; then echo .git/actions-last-published; exit 0; fi
if [ "$1" = rev-parse ] && [ "$2" = HEAD ]; then echo abc123; exit 0; fi
if [ "$1" = pull ]; then exit 0; fi
exit 0
""", "utf-8")
    git.chmod(0o755)
    python = fake_bin / "python"
    python.write_text("#!/bin/sh\nexit 0\n", "utf-8")
    python.chmod(0o755)
    env = os.environ.copy()
    env.update({"PATH": f"{fake_bin}:{env['PATH']}", "PY": str(python), "HOME": str(tmp_path),
                "PREFIX": "/data/data/com.termux/files/usr", "CRON_STATE": str(state)})
    subprocess.run(["bash", str(scripts / "auto_update.sh"), "sync"], cwd=repo, env=env, check=True)
    installed = state.read_text("utf-8")
    assert f"5-50/15 0-10,23 * * * bash {scripts / 'auto_update.sh'} news >> {tmp_path}/actions-auto.log 2>&1" in installed
    assert "7-52/15 0-10,23" not in installed
    assert "1-59/5 11-23 * * *" in installed
    assert "1-59/5 11-22 * * *" not in installed
    assert installed.count("auto_update.sh alert") == 2
    assert "3-59/5 0-2,9-23 * * *" in installed
    assert "3-59/5 9-23 * * *" not in installed
    assert installed.count("auto_update.sh live") == 2
    assert "3-59/5 6-8 * * 0,6" in installed
    # lines added one at a time keep every line already there (the crontab is read before it is written)
    assert all(installed.count(f"auto_update.sh {mode}") == 1
               for mode in ("sync", "news", "traffic", "bookscan", "kickoff-splits"))


def test_overnight_news_fills_slate_on_first_available_slot_per_eastern_hour(tmp_path):
    scripts, fake_bin = tmp_path / "scripts", tmp_path / "bin"
    scripts.mkdir()
    fake_bin.mkdir()
    (tmp_path / ".git").mkdir()
    shutil.copy2(ROOT / "scripts" / "auto_update.sh", scripts)
    commands = {
        "date": """if [ "$1" = '+%Y-%m-%d-%H' ]; then echo "$HOUR"; else /bin/date "$@"; fi""",
        "git": """if [ "$2" = --git-path ]; then echo ".git/$3"; elif [ "$2" = HEAD ]; then echo abc; fi""",
        "python": """echo "$*" >> "$CALLS" """,
    }
    for name, body in commands.items():
        path = fake_bin / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)
    calls = tmp_path / "calls"
    env = dict(os.environ, PATH=f"{fake_bin}:{os.environ['PATH']}", HOME=str(tmp_path), CALLS=str(calls),
               PYTHON="python", PREFIX="")
    for hour in ["06", "06", "07"]:
        subprocess.run(["bash", str(scripts / "auto_update.sh"), "news"], cwd=tmp_path, check=True,
                       env=dict(env, HOUR="2026-12-08-" + hour))
    actions = [s for s in calls.read_text().splitlines() if s.startswith("-m actions_tracker ")]
    assert actions == ["-m actions_tracker run --budget", "-m actions_tracker news", "-m actions_tracker run --budget"]


def test_kickoff_splits_retries_publish_without_recollecting_in_sync(tmp_path):
    scripts, fake_bin = tmp_path / "scripts", tmp_path / "bin"
    scripts.mkdir()
    fake_bin.mkdir()
    (tmp_path / ".git").mkdir()
    (tmp_path / "site").mkdir()
    (tmp_path / ".git" / "actions-last-published").write_text("abc\n")
    manifest = tmp_path / "site" / "data-version.json"
    manifest.write_text('{"data_version":"before"}\n')
    shutil.copy2(ROOT / "scripts" / "auto_update.sh", scripts)
    commands = {
        "git": """if [ "$2" = --git-path ]; then echo ".git/$3"; elif [ "$2" = HEAD ]; then echo abc; fi""",
        "python": """echo "$*" >> "$CALLS"
case "$*" in
  "-m actions_tracker kickoff-splits")
    if [ "$HAS_UPDATE" = 1 ]; then echo '{"data_version":"after"}' > site/data-version.json; fi ;;
  "scripts/publish_site.py") test "$FAIL_UPLOAD" = 0 ;;
esac""",
    }
    for name, body in commands.items():
        command = fake_bin / name
        command.write_text("#!/bin/sh\n" + body + "\n")
        command.chmod(0o755)
    calls = tmp_path / "calls"
    env = dict(os.environ, PATH=f"{fake_bin}:{os.environ['PATH']}", HOME=str(tmp_path), CALLS=str(calls),
               PYTHON="python", PREFIX="")
    cmd = ["bash", str(scripts / "auto_update.sh")]
    subprocess.run(cmd + ["kickoff-splits"], cwd=tmp_path, check=True, env=dict(env, HAS_UPDATE="0", FAIL_UPLOAD="0"))
    assert calls.read_text().splitlines() == ["-m actions_tracker kickoff-splits"]
    subprocess.run(cmd + ["kickoff-splits"], cwd=tmp_path, check=True, env=dict(env, HAS_UPDATE="1", FAIL_UPLOAD="1"))
    pending = tmp_path / ".git" / "actions-kickoff-splits-pending"
    assert pending.is_file()
    subprocess.run(cmd + ["sync"], cwd=tmp_path, check=True, env=dict(env, HAS_UPDATE="0", FAIL_UPLOAD="0"))
    assert not pending.exists()
    assert calls.read_text().splitlines() == ["-m actions_tracker kickoff-splits", "-m actions_tracker kickoff-splits",
                                             "scripts/publish_site.py", "scripts/publish_site.py"]


def test_termux_maintenance_after_upload_and_live_lock_is_not_stolen(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy2(ROOT / "scripts/auto_update.sh", scripts)
    (tmp_path / ".git").mkdir()
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for name, body in {
        "git": 'if [ "$2" = --git-path ]; then echo ".git/$3"; elif [ "$2" = HEAD ]; then echo abc; fi',
        "python": 'echo "$*" >> "$CALLS"',
        "df": 'echo "/dev/test 9000000 1000000 8000000 10% /"',
    }.items():
        tool = fake_bin / name
        tool.write_text("#!/bin/sh\n" + body + "\n")
        tool.chmod(0o755)
    calls = tmp_path / "calls"
    env = dict(os.environ, PATH=f"{fake_bin}:{os.environ['PATH']}", HOME=str(tmp_path), CALLS=str(calls),
               PYTHON="python", PREFIX="/data/data/com.termux/files/usr")
    cmd = ["bash", str(scripts / "auto_update.sh"), "sync"]
    lock = tmp_path / ".auto_update.lock"
    lock.mkdir()
    (lock / "pid").write_text(str(os.getpid()))
    os.utime(lock, (1, 1))
    subprocess.run(cmd, env=env, check=True)
    assert lock.exists() and not calls.exists()
    (lock / "pid").write_text("99999999")
    os.utime(lock, (1, 1))
    subprocess.run(cmd, env=env, check=True)
    assert calls.read_text().splitlines() == ["-m actions_tracker build", "scripts/publish_site.py",
                                             "scripts/compact_phone_git.py --auto"]

    # An unchanged site still gets a chance to deliver the recap under the same lock.
    (tmp_path / "site").mkdir()
    (tmp_path / "site/snapshot-data.json").write_text("{}")
    calls.write_text("")
    subprocess.run(cmd, env=env, check=True)
    assert calls.read_text().splitlines() == ["-m actions_tracker.daily_picks",
                                             "scripts/compact_phone_git.py --auto"]


def test_failed_sync_keeps_local_database_and_unpushed_commit(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "-q")
    git("config", "user.name", "test")
    git("config", "user.email", "test@example.org")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy2(ROOT / "scripts/auto_update.sh", scripts)
    (tmp_path / "data").mkdir()
    db = tmp_path / "data/actions.db"
    db.write_text("base")
    git("add", "data/actions.db")
    git("commit", "-qm", "base")
    git("branch", "upstream")
    db.write_text("phone")
    git("commit", "-qam", "local only")
    original = git("rev-parse", "HEAD")
    git("switch", "-q", "upstream")
    db.write_text("remote")
    git("commit", "-qam", "different data")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    git("switch", "-q", "-")
    db.write_text("new scan")
    result = subprocess.run(["bash", str(scripts / "auto_update.sh"), "sync"], cwd=tmp_path,
                            env=dict(os.environ, HOME=str(tmp_path), PREFIX=""))
    assert result.returncode != 0
    assert db.read_text() == "new scan"
    assert git("rev-parse", "HEAD") == original
