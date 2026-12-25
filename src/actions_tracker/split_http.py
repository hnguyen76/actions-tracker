"""HTTP for public betting boards. No credentials or raw responses in logs."""
import json
import logging
import re
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
from threading import Lock
from urllib.parse import urljoin, urlsplit

import requests

_LOG = logging.getLogger(__name__)


class BoardError(requests.HTTPError):
    def __init__(self, code, reason="", *, maintenance=False):
        super().__init__(f"HTTP {code} {reason}".strip())
        self.maintenance = maintenance
        self.code = code


def error_label(exc):
    if isinstance(exc, BoardError):
        return str(exc)
    code = getattr(getattr(exc, "response", None), "status_code", None)
    return f"HTTP {code}" if code else type(exc).__name__


def _delay(value):
    try:
        return max(0, int(value))
    except (ValueError, TypeError):
        try:
            return max(0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError):
            return 0


def _body(response, path):
    if path.startswith("/BuildGraphs/SmallGraph.aspx/") and path.endswith("-spct-u.gif"):
        if "text/html" in response.headers.get("Content-Type", "").lower():
            raise BoardError(200, "expected a chart")
        image = bytearray()
        for chunk in response.iter_content(4096):
            image.extend(chunk)
            if len(image) > 16384:
                raise ValueError("oversized chart")
        return bytes(image)
    # Covers exposes the schedule in the document head and the consensus before player props.
    # Drop the rest of the (multi-MB) public HTML on the phone.
    if path.startswith("/picks/"):
        stop = b"</head>"
    elif path.endswith("/picks"):
        stop = b'id="props"'
    else:
        return response.text
    body = bytearray()
    for chunk in response.iter_content(32768):
        offset = max(0, len(body) - len(stop))
        body.extend(chunk)
        if body.find(stop, offset) >= 0 or len(body) >= 3 * 1024 * 1024:
            break
    return body.decode("utf-8", errors="replace")


class BoardReader:
    """Serialize one provider's leagues and remember service pauses between cron runs."""

    def __init__(self, data_dir=None):
        self.directory = Path(data_dir) / "private" if data_dir is not None else None
        self.lock = Lock()
        self.paused = {}

    def __call__(self, url):
        with self.lock:
            return self._read(url)

    def _read(self, url):
        original = urlsplit(url)
        host = original.hostname
        if host in self.paused:
            raise self.paused[host]
        path = self.directory / f"pause-{host}.json" if self.directory else None
        if path and path.is_file():
            try:
                saved = json.loads(path.read_text())
                if saved["until"] > time.time():
                    raise BoardError(int(saved["code"]), "đang chờ quét lại", maintenance=saved["maintenance"])
                path.unlink(missing_ok=True)
            except BoardError:
                raise
            except (ValueError, TypeError, KeyError, OSError):
                _LOG.warning("Không đọc được thời hạn tạm dừng %s", host)

        for attempt in range(2):
            try:
                with requests.get(url, timeout=(3, 8), allow_redirects=False, stream=True) as response:
                    code = response.status_code
                    maintenance = False
                    if host == "contests.covers.com" and code in (200, 503):
                        body = response.text if code == 503 else response.text[:32768]
                        notice = " ".join(re.sub("<[^>]*>", " ", body).lower().split())
                        maintenance = ("site contests paused" in notice or
                                       "contests on the site are paused for maintenance" in notice)
                    if code == 200 and not maintenance:
                        return _body(response, original.path)
                    if code in (301, 302, 307, 308) and not attempt and response.headers.get("Location"):
                        dest = urlsplit(urljoin(url, response.headers["Location"]))
                        chart_redirect = (original.netloc == "legacy.sportsinsights.com"
                                          and original.path.startswith("/BuildGraphs/SmallGraph.aspx/")
                                          and dest.netloc == "sportsinsights.actionnetwork.com")
                        if (dest.scheme == "https" and (dest.netloc == original.netloc or chart_redirect) and
                                dest.path.rstrip("/") == original.path.rstrip("/") and dest.query == original.query):
                            url = dest.geturl()
                            continue
                    delay = _delay(response.headers.get("Retry-After", "0"))
                    if maintenance or code in (401, 403):
                        delay = max(delay, 3600)
                    elif code == 429:
                        delay = max(delay, 900)
                    elif code in (502, 504) and not delay and not attempt:
                        time.sleep(1)
                        continue
                    err = BoardError(code, "Covers đang bảo trì" if maintenance else "", maintenance=maintenance)
                    if delay or code == 503:
                        self.paused[host] = err
                    if delay and path:
                        try:
                            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                            path.write_text(json.dumps(dict(until=time.time() + delay, code=code,
                                                            maintenance=maintenance)))
                        except OSError:
                            _LOG.warning("Không lưu được thời hạn tạm dừng %s", host)
                    raise err
            except requests.Timeout:
                if attempt:
                    raise
                time.sleep(1)
