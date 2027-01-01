import json
import os
from pathlib import Path
import socket
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from war3py_studio import mcp_server as m
from war3py_studio.core import release_wizard as w


@pytest.fixture
def project(tmp_path):
    (tmp_path / "src").mkdir()
    source = tmp_path / "dist/maps/sample"
    source.mkdir(parents=True)
    (source / ".w3pack.json").write_text("{}")
    return tmp_path


def call(name, **args):
    result = m.dispatch(dict(jsonrpc="2.0", id=1, method="tools/call",
                             params=dict(name=name, arguments=args)))["result"]
    if result.get("isError"):
        raise ValueError(result["content"][0]["text"])
    return json.loads(result["content"][0]["text"])


def test_discovery(project):
    for index, rel in enumerate(["first.py", "pkg/__init__.py", "pkg/mod.py", "bad-name.py",
                                 "class.py", "__init__.py", "__pycache__/ignore.py"]):
        path = project / "src" / rel
        path.parent.mkdir(exist_ok=True)
        path.touch()
        os.utime(path, (100 + index, 100 + index))
    assert w.discover_reloadable_modules(project) == ["pkg.mod", "pkg", "first"]
    assert w.discover_reloadable_modules(project, since_mtime=100, limit=1) == ["pkg.mod"]
    assert not w.discover_reloadable_modules(project, limit=0)


@pytest.mark.parametrize("mode,bc", [("release", True), ("dev", True), ("release", False)])
def test_pack(project, mode, bc):
    events = []

    def runner(cmd, *, cwd):
        assert cwd == project and cmd[1:3] == ["--mode", mode]
        assert ("--bc-replace-source" in cmd) == (bc and mode == "release")
        Path(cmd[cmd.index("--output") + 1]).write_bytes(b"x" * 1024)
        return {"returncode": 0}

    result = w.run_release_pipeline(project, mode=mode, bc_replace_source=bc, verify_sdk=False,
                                    pack_runner=runner, progress_cb=lambda *e: events.append(e))
    assert result["ok"], result
    assert [e[0] for e in events] == ["audit", "sdk_verify", "pack", "report"]
    assert events[-1][-1] == 1
    assert result["stages"]["pack"]["details"]["size_mib"] == 1 / 1024
    assert (project / "dist/maps/sample.w3x").stat().st_size == 1024


def test_failure(project, monkeypatch):
    old = project / "prior.w3x"
    old.write_text("prior")
    runner = Mock(return_value={"returncode": 1, "stderr": "failed"})
    result = w.run_release_pipeline(project, output_path=old, verify_sdk=False, pack_runner=runner)
    assert not result["ok"] and old.read_text() == "prior"
    runner.assert_called_once()
    monkeypatch.setenv("WAR3PY_RUNTIME_SDK_DIR", str(project / "absent"))
    result = w.run_release_pipeline(project, pack_runner=runner)
    assert not result["ok"] and result["stages"]["pack"]["skipped"]
    runner.assert_called_once()


def test_checks(project, monkeypatch):
    sdk = project / "runtime_sdk"
    sdk.mkdir()
    (sdk / "abi_manifest.json").write_text("{}")
    monkeypatch.delenv("WAR3PY_RUNTIME_SDK_DIR", raising=False)
    verify = Mock(return_value=SimpleNamespace(ok=False, errors=["sha256 mismatch"]))
    monkeypatch.setattr(w, "validate_runtime_sdk_manifest", verify)
    monkeypatch.setattr(w, "audit_project_health", lambda _: dict(score=81, findings=[
        dict(path="src", severity=s, message=s) for s in ("warning", "critical")]))
    result = w.run_release_pipeline(project)
    verify.assert_called_once_with(sdk / "abi_manifest.json", require_binaries=True, verify_hashes=True)
    assert len(result["errors"]) == 2 and len(result["warnings"]) == 1
    assert "sha256 mismatch" in result["markdown_summary"] and result["stages"]["pack"]["skipped"]


def test_optional_signature(project, monkeypatch):
    sdk = project / "runtime_sdk"
    sdk.mkdir()
    (sdk / "abi_manifest.json").write_text("{}")
    monkeypatch.delenv("WAR3PY_RUNTIME_SDK_DIR", raising=False)
    monkeypatch.setenv("WAR3PY_VERIFY_AUTHENTICODE", "1")
    check = SimpleNamespace(ok=True, errors=[], manifest=SimpleNamespace(artifacts=["sample"]))
    monkeypatch.setattr(w, "validate_runtime_sdk_manifest", Mock(return_value=check))
    result = w.run_release_pipeline(project, pack_map=False)
    assert result["ok"] and result["warnings"] == ["Authenticode · missing"]
    monkeypatch.setattr(w, "_signature_status", lambda _: "Valid")
    result = w.run_release_pipeline(project, pack_map=False)
    assert result["ok"] and not result["warnings"]
    assert result["stages"]["sdk_verify"]["details"]["authenticode"] == "Valid"


def test_page_and_dry_run(project):
    page = m.dispatch(dict(jsonrpc="2.0", id=1, method="tools/list", params={"cursor": "p6"}))["result"]
    assert "nextCursor" not in page
    assert [t["name"] for t in page["tools"]] == [
        "studio_hot_reload_modules", "studio_release_wizard", "scene_p6_primitives", "audio_layer_control"]
    result = call("studio_release_wizard", project_dir=str(project), pack_map=False, verify_sdk=False)
    assert result["ok"] and result["stages"]["pack"]["skipped"]
    with pytest.raises(ValueError):
        call("studio_release_wizard", project_dir=str(project), output_path="../out.w3x")


def test_reload():
    packets = []
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        server.settimeout(4)

        def respond():
            with server.accept()[0] as conn, conn.makefile("rb") as reader:
                packets.append(json.loads(reader.readline()))
                ack = dict(type="hot_reload_ack", reloaded=["pkg.mod"], skipped=[], errors=[], elapsed_ms=3)
                conn.sendall((json.dumps(ack) + "\n").encode())

        thread = threading.Thread(target=respond, daemon=True)
        thread.start()
        result = call("studio_hot_reload_modules", modules=["pkg.mod"], port=server.getsockname()[1])
        thread.join(5)
    assert packets == [dict(type="hot_reload_modules", modules=["pkg.mod"], call_hook=True)]
    assert result["elapsed_ms"] == 3 and result["reloaded"] == ["pkg.mod"]


def test_commands(monkeypatch):
    def exchange(args, packet, expected):
        assert packet["type"] == "re_exec_json" and expected == "re_exec_json_ack"
        return dict(op=packet["cmd"]["op"], result=packet["cmd"])

    monkeypatch.setattr(m, "_exchange", exchange)
    for action in m.P6_OPS:
        assert call("scene_p6_primitives", action=action, params={"n": 1}) == dict(op=action, n=1)
    for action in ("play", "fade", "stop"):
        args = dict(layer_id=3, gain=0.5, fade_sec=1, path="sample.wav", loop=False)
        assert call("audio_layer_control", action=action, **args) == dict(args, op="audio_layer_" + action)
    for name, args in [
        ("audio_layer_control", dict(action="play", layer_id=0)),
        ("audio_layer_control", dict(action="stop", layer_id=4)),
        ("scene_p6_primitives", dict(action="post_pulse", params={"op": "other"})),
        ("studio_hot_reload_modules", dict(modules=["../bad"])),
        ("studio_hot_reload_modules", dict(modules=["pkg"], host="192.0.2.1")),
    ]:
        with pytest.raises(ValueError):
            call(name, **args)


def test_workbench(project):
    from PySide6.QtCore import QThreadPool
    from PySide6.QtWidgets import QApplication
    from war3py_studio.qt_ui import workbench_page as ui

    app = QApplication.instance() or QApplication([])
    cfg = w.StudioConfig()
    page = ui.QtWorkbenchPage(lambda: cfg, lambda: None)
    assert "热重载" in page.btn_hot_reload.text() and "发布向导" in page.btn_release_wizard.text()
    assert page.reload_shortcut.key().toString() == "Ctrl+Shift+R"
    cfg.project_dir = str(project)
    page.btn_release_wizard.click()
    dlg = page.findChild(ui.ReleaseWizardDialog)
    dlg.sdk.setChecked(False)
    dlg.pack.setChecked(False)
    dlg.start.click()
    assert QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
    assert dlg.bar.value() == 100 and "发布检查" in dlg.report.toPlainText()
    dlg.close()
    page.close()
    client = Mock(spec=["send"])
    ui._send_reload(client, ["pkg"], False, 15679)
    client.send.assert_called_once_with(dict(type="hot_reload_modules", modules=["pkg"], call_hook=False))
    client = Mock(spec=["send_hot_reload_modules"])
    ui._send_reload(client, ["pkg"], True, 15679)
    client.send_hot_reload_modules.assert_called_once_with(["pkg"], call_hook=True)
