"""scripts/open_browser.py: opens http://localhost:8000, never 0.0.0.0."""

from scripts import open_browser


class _Ok:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_opens_localhost_once_health_answers(monkeypatch):
    opened = []
    monkeypatch.delenv("NO_BROWSER", raising=False)
    monkeypatch.setattr(open_browser.urllib.request, "urlopen", lambda url, timeout: _Ok())
    monkeypatch.setattr(open_browser.webbrowser, "open", opened.append)
    assert open_browser.main(wait_seconds=1) is True
    assert opened == ["http://localhost:8000"]


def test_waits_while_the_server_is_still_starting(monkeypatch):
    calls, opened = [], []

    def not_yet_then_ok(url, timeout):
        calls.append(url)
        if len(calls) < 3:
            raise ConnectionRefusedError
        return _Ok()

    monkeypatch.delenv("NO_BROWSER", raising=False)
    monkeypatch.setattr(open_browser.urllib.request, "urlopen", not_yet_then_ok)
    monkeypatch.setattr(open_browser.time, "sleep", lambda s: None)
    monkeypatch.setattr(open_browser.webbrowser, "open", opened.append)
    assert open_browser.main(wait_seconds=5) is True
    assert len(calls) == 3 and opened == ["http://localhost:8000"]


def test_no_browser_setting_skips_it(monkeypatch):
    opened = []
    monkeypatch.setenv("NO_BROWSER", "1")
    monkeypatch.setattr(open_browser.webbrowser, "open", opened.append)
    assert open_browser.main(wait_seconds=1) is False
    assert opened == []


def test_start_scripts_listen_on_all_interfaces_and_point_to_localhost():
    from pathlib import Path

    root = Path(__file__).parent.parent
    for script in ("start.sh", "start.ps1"):
        text = (root / script).read_text("utf-8")
        assert "--host 0.0.0.0 --port 8000" in text, script  # reachable from containers and VMs
        assert "http://localhost:8000" in text, script  # what the user is told to open
