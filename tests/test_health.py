import http.client
import runpy
import sys
from pathlib import Path
from unittest.mock import Mock

from autobill import health
from autobill.health import observe


def test_edges_and_minimal_signal(tmp_path, monkeypatch):
    events = []
    client = Mock()
    client.getresponse.return_value.status = 200
    connect = Mock(return_value=client)
    monkeypatch.setattr(http.client, "HTTPSConnection", connect)
    observe(tmp_path, "mail", True)
    monkeypatch.setenv("AUTOBILL_MAIL_HEARTBEAT_URL", "https://example.invalid/check")
    observe(tmp_path, "mail", True, external=False)
    assert not connect.called
    monkeypatch.setenv("AUTOBILL_DEPLOY_HEARTBEAT_URL", "https://example.invalid/check")
    for ok in (False, False, False, True, True):
        observe(tmp_path, "deploy", ok, events.append)
    assert events == ["health deploy down", "health deploy recovered"]
    assert client.request.call_count == 2
    client.request.assert_called_with("POST", "/check", body=b"")
    connect.side_effect = OSError("sensitive")
    observe(tmp_path, "deploy", True, events.append)
    assert events[-1] == "health deploy heartbeat unavailable"


def test_deploy_entrypoint(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("AUTOBILL_DEPLOY_HEARTBEAT_URL", raising=False)
    script = str(Path(health.__file__))
    for result in ("failed", "failed", "failed", "ok", "ok"):
        monkeypatch.setattr(sys, "argv", [script, str(tmp_path), result])
        runpy.run_path(script, run_name="__main__")
    assert capsys.readouterr().out.splitlines() == ["health deploy down", "health deploy recovered"]
