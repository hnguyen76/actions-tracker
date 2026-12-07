"""Read full-game Fliff Coins summaries from screenshots deliberately copied to the S21 inbox."""

import argparse
import csv
import io
import os
import re
import sqlite3
import subprocess
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from actions_tracker.media_ats import _team_code


_MARKETS = {"moneyline": "ml", "point spread": "spread", "total score": "total"}
_INBOX = Path.home() / "storage" / "downloads" / "Fliff"


def _ocr_lines(image_path: Path) -> list[str]:
    # Keep only light letters. Otherwise OCR reads the yellow/red bars as digits.
    from PIL import Image, ImageChops, ImageOps

    with Image.open(image_path) as src:
        if max(src.size) > 8192 or src.width * src.height > 24_000_000:
            raise ValueError("Ảnh quá lớn.")
        image = ImageOps.exif_transpose(src).convert("RGB")
    image = image.crop((0, 0, image.width, int(image.height * 0.7)))
    r, g, b = image.split()
    ink = ImageChops.darker(ImageChops.darker(r, g), b).point(lambda value: 0 if value > 165 else 255)
    width = min(1400, ink.width * 2)
    ink = ink.resize((width, round(ink.height * width / ink.width)))
    buf = io.BytesIO()
    ink.save(buf, format="PNG")
    proc = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "11", "tsv"],
                          input=buf.getvalue(), capture_output=True, timeout=25,
                          env={**os.environ, "OMP_THREAD_LIMIT": "1"}, check=True)
    words = []
    for row in csv.DictReader(io.StringIO(proc.stdout.decode()), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] == "5" and row["text"].strip():
            height = int(row["height"])
            words.append((int(row["top"]) + height / 2, int(row["left"]), height, row["text"].strip()))
    # Tesseract may output the right-hand percentage first; use screen geometry throughout.
    groups = []
    for word in sorted(words):
        if not groups or word[0] - groups[-1][0][0] > max(3, min(groups[-1][0][2], word[2]) * 0.55):
            groups.append([])
        groups[-1].append(word)
    return [" ".join(w[3] for w in sorted(group, key=lambda w: w[1])) for group in groups]


def _pair(line: str) -> tuple[int, int]:
    values = [int(v) for v in re.findall(r"(?<![\d.])(\d{1,3})\s*%", line)]
    if len(values) != 2 or sum(values) != 100:
        raise ValueError("Hai tỷ lệ của cùng hàng chưa rõ hoặc không cộng thành 100%.")
    return values[0], values[1]


def parse_summary(lines: list[str]):
    """Read one visible Summary card. Keep both measures tied to their printed sides."""
    if not any(re.search(r"\bNFL\b", line) for line in lines) or not any("summary" in s.lower() for s in lines):
        raise ValueError("Chưa đọc được tiêu đề NFL / Summary.")
    matchup = re.compile(r"\b([A-Z]{2,4})\s+\w+[\w .'-]*?\s+vs\.?\s+([A-Z]{2,4})\b")
    title = next(filter(None, map(matchup.search, lines)), None)
    if not title:
        raise ValueError("Chưa đọc được hai đội trong tiêu đề.")
    teams = tuple(_team_code(code, "nfl") for code in title.groups())
    market_titles = [(i, _MARKETS[s.lower()]) for i, s in enumerate(lines) if s.lower() in _MARKETS]
    if len(market_titles) != 1:
        raise ValueError("Cần một thẻ Moneyline, Point Spread hoặc Total Score ở giữa màn hình.")
    i, market = market_titles[0]
    card = lines[i + 1:]
    try:
        p = next(i for i, s in enumerate(card) if re.search(r"%\s*of\s*Picks\b", s, re.I))
        c = next(i for i, s in enumerate(card) if re.search(r"%\s*of\s*Coins\b", s, re.I))
        if not p + 1 < c:
            raise ValueError("Nhãn tỷ lệ không đúng thứ tự.")
        left, right = re.split(r"%\s*of\s*Picks\b", card[p], flags=re.I)
        if market == "total":
            sides = (left.strip().lower(), right.strip().lower())
            if set(sides) != {"under", "over"}:
                raise ValueError("Thiếu nhãn Over/Under.")
        else:
            sides = tuple(_team_code(label.split()[0], "nfl") for label in (left, right))
            if set(sides) != set(teams) or len(set(sides)) != 2:
                raise ValueError("Tên đội trên thẻ không khớp tiêu đề.")
        picks = _pair(card[p + 1])
        coins = _pair(card[c + 1])
    except (StopIteration, IndexError) as exc:
        raise ValueError("Chưa đọc được % of Picks hoặc % of Coins.") from exc
    return teams, market, dict(zip(sides, zip(picks, coins)))


def _screen_time(path: Path, at: str | None) -> datetime:
    if at:
        moment = datetime.fromisoformat(at)
        if moment.tzinfo is None:
            raise ValueError("--at cần múi giờ, ví dụ 2026-12-07T18:18:00-05:00.")
        return moment
    name = re.fullmatch(r"(?:Screenshot|Fliff)_(\d{8}_\d{6})([+-]\d{4})?(?:[_ -].*)?", path.stem, re.I)
    if not name:
        raise ValueError("Giữ tên Screenshot_YYYYMMDD_HHMMSS_... của Samsung hoặc dùng --at.")
    local = datetime.strptime(name[1] + (name[2] or ""), "%Y%m%d_%H%M%S" + ("%z" if name[2] else ""))
    if local.tzinfo:
        return local
    zone = os.environ.get("FLIFF_SCREEN_TZ")
    if not zone:
        try:
            zone = subprocess.check_output(["getprop", "persist.sys.timezone"], text=True, timeout=3).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    if not zone:
        raise ValueError("Thiếu múi giờ chụp. Dùng --at hoặc đặt FLIFF_SCREEN_TZ.")
    tz = ZoneInfo(zone)
    if local.replace(tzinfo=tz, fold=0).utcoffset() != local.replace(tzinfo=tz, fold=1).utcoffset():
        raise ValueError("Giờ chuyển mùa không rõ. Dùng --at kèm độ lệch UTC.")
    return local.replace(tzinfo=tz)


def resolve_game(conn, captured_at: datetime, first_code: str, second_code: str):
    utc = captured_at.astimezone(timezone.utc)
    games = conn.execute("""SELECT id, start_time, away_abbr, home_abbr FROM games
                            WHERE league='nfl' AND julianday(start_time)>julianday(?)
                              AND julianday(start_time)<=julianday(?)""",
                         (utc.isoformat(), (utc + timedelta(days=8)).isoformat()))
    wanted = {first_code, second_code}
    matches = [g for g in games if {_team_code(g[s], "nfl") for s in ("away_abbr", "home_abbr")} == wanted]
    if len(matches) != 1:
        raise ValueError("Chưa ghép được duy nhất một trận NFL sắp đấu với hai đội trên ảnh.")
    return matches[0]


def import_image(path: Path, data_dir: Path, at: str | None = None) -> bool:
    from actions_tracker.fliff_store import store_fliff_observation

    captured = _screen_time(path, at)
    if captured > datetime.now(timezone.utc):
        raise ValueError("Giờ chụp nằm trong tương lai.")
    lines = _ocr_lines(path)
    clock = next((m for s in lines[:4] if (m := re.search(r"\b(\d{1,2}):(\d{2})\b", s))), None)
    if clock and (int(clock[2]) != captured.minute or
                  int(clock[1]) not in {captured.hour, captured.hour % 12 or 12}):
        raise ValueError("Giờ trong ảnh khác giờ chụp.")
    teams, market, observed = parse_summary(lines)
    uri = (data_dir / "actions.db").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        game = resolve_game(conn, captured, *teams)
    if market != "total":
        observed = {side: observed[_team_code(game[side + "_abbr"], "nfl")] for side in ("away", "home")}
    return store_fliff_observation(data_dir, game_id=game["id"], away_abbr=game["away_abbr"],
                                  home_abbr=game["home_abbr"], start_time=game["start_time"], market=market,
                                  captured_at=captured.isoformat(), sides=observed)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", type=Path, nargs="*")
    parser.add_argument("--inbox", type=Path, default=_INBOX)
    parser.add_argument("--at", help="ISO 8601 capture time with offset for explicitly selected photos")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    if args.at and not args.images:
        parser.error("--at chỉ dùng cho những ảnh chỉ đích danh.")
    images = args.images
    if not images and args.inbox.is_dir():
        images = sorted(p for p in args.inbox.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                        and p.is_file() and not p.is_symlink())
    failures = 0
    for path in images:
        try:
            inserted = import_image(path, args.data_dir, args.at)
            if not args.images:
                archive = args.inbox / "imported"
                archive.mkdir(exist_ok=True)
                # A replay can use the same filename; preserve both original screenshots.
                target = archive / path.name
                if target.exists():
                    target = archive / f"{path.stem}-{uuid4().hex}{path.suffix}"
                path.rename(target)
            print(f"Fliff {path.name}: {'đã lưu' if inserted else 'đã có'}.")
        except (OSError, ImportError, ValueError, KeyError, subprocess.SubprocessError, sqlite3.Error) as exc:
            print(f"Fliff {path.name}: {exc}")
            failures += 1
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
