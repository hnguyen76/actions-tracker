"""Direct Cloudflare Pages publishing must never recreate the old gh-pages deploy."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _module():
    spec = importlib.util.spec_from_file_location("publish_site", ROOT / "scripts" / "publish_site.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_publish_uploads_site_directly_to_trapradar(tmp_path, monkeypatch, capsys):
    module = _module()
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("<title>TrapRadar</title>", "utf-8")
    monkeypatch.setattr(module, "REPO", tmp_path)
    monkeypatch.setattr(module, "_npx", lambda: "/bin/npx")
    calls = []

    def run(command, *, capture=False):
        calls.append((command, capture))
        return subprocess.CompletedProcess(command, 0, "Deployment complete", "")

    monkeypatch.setattr(module, "_run", run)
    assert module.main([]) == 0
    assert len(calls) == 1 and calls[0][1] is True
    command = calls[0][0]
    assert command[:5] == ["/bin/npx", "--yes", "wrangler@2.20.0", "pages", "publish"]
    assert str(site) in command
    assert command[command.index("--project-name") + 1] == "trapradar"
    assert command[command.index("--branch") + 1] == "main"
    assert "git" not in command and "gh-pages" not in command
    assert "https://trapradar.pages.dev" in capsys.readouterr().out


def test_publish_auth_error_explains_one_time_setup(tmp_path, monkeypatch, capsys):
    module = _module()
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("ok", "utf-8")
    monkeypatch.setattr(module, "REPO", tmp_path)
    monkeypatch.setattr(module, "_npx", lambda: "/bin/npx")
    monkeypatch.setattr(
        module,
        "_run",
        lambda command, *, capture=False: subprocess.CompletedProcess(
            command, 1, "", "You are not authenticated. Please run wrangler login."
        ),
    )
    assert module.main([]) == 1
    output = capsys.readouterr().out
    assert "publish_site.py --setup" in output


def test_setup_uses_android_compatible_login_and_requires_existing_project(monkeypatch, capsys):
    module = _module()
    monkeypatch.setattr(module, "_npx", lambda: "/bin/npx")
    calls = []

    def run(command, *, capture=False):
        calls.append((command, capture))
        output = "trapradar | main" if "list" in command else ""
        return subprocess.CompletedProcess(command, 0, output, "")

    monkeypatch.setattr(module, "_run", run)
    assert module.main(["--setup"]) == 0
    assert calls[0][0][-1:] == ["login"]
    assert calls[1][0][-3:] == ["pages", "project", "list"]
    assert "Cloudflare Pages OK" in capsys.readouterr().out


def test_missing_node_never_attempts_a_publish(tmp_path, monkeypatch, capsys):
    module = _module()
    site = tmp_path / "site"
    site.mkdir()
    (site / "index.html").write_text("ok", "utf-8")
    monkeypatch.setattr(module, "REPO", tmp_path)
    monkeypatch.setattr(module, "_npx", lambda: None)
    assert module.main([]) == 1
    output = capsys.readouterr().out
    assert "pkg install -y nodejs-lts" in output

