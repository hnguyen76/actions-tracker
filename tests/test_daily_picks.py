import json
import sqlite3
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from actions_tracker import alerts, daily_picks as recap


DAY = "2026-12-25"
NOW = datetime.fromisoformat("2026-12-26T04:55:00+00:00")


def pick(**fields):
    return dict(dict(game_id=1, league="nfl", market="spread", et_date=DAY,
                     start_time="2026-12-26T01:00:00Z", match="A@B", pick="A", line=3.5,
                     result="win", status="graded"), **fields)


@pytest.fixture
def phone(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for directory in (".git", "data", "site"):
        (tmp_path / directory).mkdir()
    db = sqlite3.connect("data/actions.db")
    db.execute("CREATE TABLE decision_method_locks(game_id, market, et_date, locked_at, start_time)")
    db.executemany("INSERT INTO decision_method_locks VALUES (?,?,?,?,?)",
                   [(1, market, DAY, "2026-12-25T23:00:00Z", "2026-12-26T01:00:00Z")
                    for market in ("spread", "total", "ml")])
    db.commit()
    db.close()
    monkeypatch.setattr(alerts, "load_telegram", lambda root: ("fake", "test"))
    tables = {"Decision_Method": [pick(), pick(market="total", line=41, pick="Over", result="push"),
                                  pick(market="ml", pick="B", result=None, status="pending")],
              "Second_Half_Plays": [pick(action="bet", line=-3.5, result="loss"),
                                    pick(action="paper", market="total", result="win")]}
    sent = []

    def run(now=NOW, status=200, age=5):
        recap.SNAPSHOT.write_text(json.dumps({"tables": tables,
                                              "generated_at": (now - timedelta(minutes=age)).isoformat()}))

        def fake_post(url, data, timeout):
            sent.append(data["text"])
            return SimpleNamespace(status_code=status, text="error")
        recap.report(now, post=fake_post)

    return tables, sent, run


def test_recap_uses_kickoff_day_in_et_and_follows_up_once(phone):
    tables, sent, run = phone
    tables["Decision_Method"] += [pick(), pick(game_id=2), pick(et_date="2026-12-26")]
    run(NOW - timedelta(minutes=1))
    assert not sent
    run()
    run()
    run(NOW + timedelta(minutes=10))
    assert len(sent) == 1
    first = sent[0]
    assert "TẠM TÍNH · 25/12/2026 ET" in first
    assert "4 pick · 1 thắng · 1 thua · 1 hòa · 1 chờ" in first
    assert "50.0% (1/2)" in first and "NFL · 1 thắng" in first
    assert "Cách của bạn · 1 thắng · 0 thua · 1 hòa" in first
    assert "2H · 0 thắng · 1 thua" in first
    assert "✅ A@B · A +3.5" in first and "⏳ A@B · B ML" in first
    tables["Decision_Method"][2].update(status="graded", result="win")
    run(NOW + timedelta(hours=2))
    run(NOW + timedelta(hours=3))
    assert len(sent) == 2 and "CHỐT NGÀY" in sent[-1] and "66.7% (2/3)" in sent[-1]
    assert "chờ" not in sent[-1]


def test_stale_or_missing_data_and_failed_delivery_do_not_claim_success(phone):
    tables, sent, run = phone
    run(age=60)
    tables["Decision_Method"].pop()
    with pytest.raises(ValueError):
        run()
    assert not sent
    tables["Decision_Method"].append(pick(market="ml", result="loss"))
    with pytest.raises(alerts.TelegramError):
        run(status=503)
    assert not recap.STATE.exists()
    run()
    run()
    assert len(sent) == 2 and sent[0] == sent[1]
    assert json.loads(recap.STATE.read_text())["final"] is True


def test_empty_day_and_next_day_in_summer(phone):
    tables, sent, run = phone
    tables["Decision_Method"].clear()
    tables["Second_Half_Plays"].clear()
    summer = datetime.fromisoformat("2027-07-02T03:57:00+00:00")
    run(summer)
    run(summer + timedelta(hours=2))
    run(summer + timedelta(days=1))
    assert len(sent) == 2 and "01/07/2027" in sent[0] and "02/07/2027" in sent[1]
    assert "không có pick" in sent[0] and "Tỷ lệ" not in sent[0]


def test_paper_and_unverified_or_corrected_rows_not_in_record(phone):
    tables, sent, run = phone
    for r, status in zip(tables["Decision_Method"], ["unverified", "corrected", "unverified"]):
        r["status"] = status
    run()
    assert "1 pick · 0 thắng · 1 thua" in sent[0]


def test_busy_day_fits_telegram_and_keeps_group_totals():
    rows = [pick(phase="Pregame", match="A&B") for _ in range(300)] + [pick(phase="2H", league="nba")]
    text = recap.message(date.fromisoformat(DAY), rows)
    assert "301 pick" in text and "2H · 1 thắng" in text and "NBA · 1 thắng" in text
    assert "A&amp;B" in text and "trên site" in text
    assert len(text.encode("utf-16-le")) // 2 <= 4096


def test_one_preview_on_original_phone_only_without_changing_schedule(phone, monkeypatch):
    tables, sent, run = phone
    now = datetime.fromisoformat("2026-12-25T17:48:00+00:00")
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr")
    rev = "14ea3d924ea353e57bbb1149409e5aa3099dd9c6"
    monkeypatch.setattr(recap.subprocess, "check_output", lambda *a, **k: rev + " pull: Fast-forward")
    tables["Decision_Method"] = []
    tables["Second_Half_Plays"][0]["et_date"] = "2026-12-24"
    run(now)
    recap.STATE.write_text('{"day":"2026-12-23","final":true}')
    before = recap.STATE.read_bytes()

    def post(url, data, timeout):
        sent.append(data["text"])
        return SimpleNamespace(status_code=200)

    recap.requested_preview(now, post=post)
    monkeypatch.setattr(recap.subprocess, "check_output", lambda *a, **k: rev + " commit: data: update")
    recap.requested_preview(now + timedelta(hours=1), post=post)
    assert not sent
    recap.requested_preview(now, post=post)
    recap.requested_preview(now, post=post)
    assert len(sent) == 1 and "Gửi thử" in sent[0] and "24/12/2026 ET" in sent[0]
    assert "0 thắng · 1 thua" in sent[0] and recap.STATE.read_bytes() == before
