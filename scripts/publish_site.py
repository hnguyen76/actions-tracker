"""Publish ``site/`` directly to Cloudflare Pages.

The public dashboard is https://trapradar.pages.dev. The phone and PC build
the static site locally, then Wrangler uploads that directory to the existing
``trapradar`` Pages project. GitHub remains the source/data repository, but the
website is no longer served from or pushed to the ``gh-pages`` branch.

One-time setup on each publishing device::

    python scripts/publish_site.py --setup

Normal publish::

    python scripts/publish_site.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DASHBOARD = "https://trapradar.pages.dev"
DEFAULT_PROJECT = "trapradar"
# Wrangler v4 imports the native `workerd` binary even for a static upload.
# Cloudflare does not publish that binary for Android/Termux. Wrangler 2's
# Pages uploader uses the same Cloudflare API without `workerd`, so keep this
# deliberately pinned until the current Wrangler supports Android.
WRANGLER_PACKAGE = "wrangler@2.20.0"


def _npx() -> str | None:
    """Return the platform-specific npx executable when Node.js is installed."""
    return shutil.which("npx") or shutil.which("npx.cmd")


def _command(npx: str, *args: str) -> list[str]:
    package = os.environ.get("CLOUDFLARE_WRANGLER_PACKAGE", WRANGLER_PACKAGE)
    return [npx, "--yes", package, *args]


def _run(command: list[str], *, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=REPO, capture_output=capture, text=True)


def _missing_node() -> int:
    print("Chua co Node.js/npx de publish Cloudflare Pages.")
    print("S21 Termux: pkg install -y nodejs-lts")
    print("Sau do chay: python scripts/publish_site.py --setup")
    return 1


def setup() -> int:
    """Authorize this device and verify access to the existing Pages project."""
    npx = _npx()
    if not npx:
        return _missing_node()
    print("Dang nhap Cloudflare tren thiet bi nay (khong dan token vao repo).")
    # Wrangler v2 opens Cloudflare OAuth in the Android browser. Its callback
    # reaches Termux on localhost because both apps run on the same phone.
    login = _run(_command(npx, "login"))
    if login.returncode:
        print("Chua dang nhap duoc Cloudflare.")
        return login.returncode
    project = os.environ.get("CLOUDFLARE_PAGES_PROJECT", DEFAULT_PROJECT)
    check = _run(_command(npx, "pages", "project", "list"), capture=True)
    output = f"{check.stdout}\n{check.stderr}"
    if check.returncode:
        print(output.strip())
        print("Dang nhap xong nhung chua doc duoc danh sach Cloudflare Pages.")
        return check.returncode
    if project.lower() not in output.lower():
        print(f"Tai khoan Cloudflare nay khong co project '{project}'.")
        print("Hay dang nhap dung tai khoan da tao trapradar.pages.dev.")
        return 1
    print(f"Cloudflare Pages OK: {DASHBOARD}")
    return 0


def publish() -> int:
    site = REPO / "site"
    if not (site / "index.html").exists():
        print("Chua co site/index.html - chay `python -m actions_tracker run` truoc.")
        return 1
    npx = _npx()
    if not npx:
        return _missing_node()
    project = os.environ.get("CLOUDFLARE_PAGES_PROJECT", DEFAULT_PROJECT)
    result = _run(
        _command(
            npx,
            "pages",
            "publish",
            str(site),
            "--project-name",
            project,
            "--branch",
            "main",
            "--commit-dirty=true",
            "--commit-message",
            "site: direct publish",
        ),
        capture=True,
    )
    output = f"{result.stdout}\n{result.stderr}".strip()
    if result.returncode:
        if output:
            print(output)
        lowered = output.lower()
        if "not authenticated" in lowered or "login" in lowered or "authorization" in lowered:
            print("Cloudflare chua dang nhap tren may nay.")
            print("Chay mot lan: python scripts/publish_site.py --setup")
        else:
            print("Chua dua duoc website len Cloudflare Pages.")
        return result.returncode
    print(f"Da dua website truc tiep len Cloudflare Pages: {DASHBOARD}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["--setup"]:
        return setup()
    if args:
        print("Usage: python scripts/publish_site.py [--setup]")
        return 2
    return publish()


if __name__ == "__main__":
    sys.exit(main())
