import ctypes
import json
from pathlib import Path
import subprocess
from unittest.mock import Mock, call

import pytest

from war3py_studio import mcp_server as m
from war3py_studio.core import bg_war3_runner as bg


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", Mock(side_effect=AssertionError("unexpected launch")))
    monkeypatch.setattr(m.socket, "create_connection", Mock(side_effect=AssertionError("unexpected socket")))
    monkeypatch.setattr(bg, "_win32", Mock(side_effect=AssertionError("unexpected Win32")))


def invoke(name, **kwargs):
    response = m._call(dict(name="studio_" + name, arguments=kwargs))
    return json.loads(response["content"][0]["text"])


def test_pages():
    params = {}
    names = []
    for size, cursor in [(30, "p3"), (10, "p4"), (6, "p5"), (4, "p6"), (4, None)]:
        page = m.dispatch(dict(jsonrpc="2.0", id=1, method="tools/list", params=params))["result"]
        assert len(page["tools"]) == size and page.get("nextCursor") == cursor
        names.extend(t["name"] for t in page["tools"])
        params = {"cursor": cursor}
    assert names == list(m.TOOLS)
    assert names[46:50] == ["studio_grass_brush", "studio_p5_environment",
                          "studio_p5_combat_fx", "studio_bg_live_capture"]


def test_brush(tmp_path, monkeypatch):
    def brush(action, **kwargs):
        return invoke("grass_brush", project_dir=str(tmp_path), action=action, **kwargs)

    patch = dict(x=1, y=2, radius=3, kind=4, ground_blend=.4, jitter=.2, color=[1, .5, 0])
    assert brush("paint", patches=[patch])["count"] == 1
    assert brush("list")["count"] == 0
    for invalid in [dict(kind=5), dict(jitter=-1), dict(ground_blend=2), dict(x=float("nan"))]:
        with pytest.raises(ValueError):
            brush("paint", patches=[dict(patch, **invalid)], dry_run=False)
    assert brush("paint", patches=[patch, dict(patch, x=20)], dry_run=False)["saved"]
    assert brush("erase", patches=[patch], dry_run=False)["count"] == 1
    assert brush("list")["patches"][0]["x"] == 20
    command = Mock(return_value={"ok": True})
    monkeypatch.setattr(m, "_command", command)
    brush("push")
    command.assert_not_called()
    brush("push", dry_run=False)
    assert command.call_args.args[1] == "set_grass_patches"
    brush("clear", dry_run=False, push=True)
    assert command.call_args.args[1] == "clear_grass_patches"
    assert brush("list")["count"] == 0


def test_environment_and_fx(monkeypatch):
    config = dict(ssgi=True, cloud_shadow_speed=-.1, floating_texts=False)
    assert invoke("p5_environment", config=config)["commands"] == [dict(config, op="set_p5_config")]
    for bad in [dict(op="set_p4_config"), dict(items=[{"x": float("inf")}])]:
        with pytest.raises(ValueError):
            invoke("p5_combat_fx", action="spawn_floating_texts", payload=bad)
    exchange = Mock()
    monkeypatch.setattr(m, "_exchange", exchange)
    for action in m.P5_ACTIONS:
        exchange.return_value = dict(op=action, result={"ok": True})
        payload = {} if action.startswith("clear") else {"x": 2}
        result = invoke("p5_combat_fx", action=action, payload=payload, dry_run=False)
        assert result["status"] == "ok"
        assert exchange.call_args.args[1] == dict(type="re_exec_json", cmd=dict(payload, op=action))


@pytest.mark.parametrize("extra", [[], ["float_text"], ["distortion"], ["float_text", "distortion"]])
def test_director_passes(extra, monkeypatch):
    keys = [str(i) for i in range(15)] + ["local_shadow", "combat_hud"] + extra
    monkeypatch.setattr(m, "_profile", lambda args: dict(gpu_pass_ms=dict.fromkeys(keys, 1)))
    profile = invoke("ai_director_stage", climate_preset="custom", dry_run=False, profile_live=True)["profile"]
    assert profile["expected_pass_count"] == len(keys)
    assert profile["missing_p4"] == []


def test_bg_plan(tmp_path, monkeypatch):
    args = dict(project_dir=str(tmp_path))
    plan = invoke("bg_live_capture", **args)
    assert plan["dry_run"] and plan["no_activate"] and plan["wShowWindow"] == 4
    assert not (tmp_path / plan["path"]).exists()
    with pytest.raises(ValueError):
        invoke("bg_live_capture", **args, path="../bad.png")
    monkeypatch.setenv("WAR3PY_WAR3_EXE", str(tmp_path / "War3.exe"))
    from unittest.mock import MagicMock
    runner = MagicMock()
    monkeypatch.setattr(bg, "BackgroundWar3Runner", runner)
    instance = runner.return_value.__enter__.return_value
    instance.capture.return_value = b"mock"
    invoke("bg_live_capture", **args, dry_run=False, action="health")
    instance.capture.assert_not_called()
    invoke("bg_live_capture", **args, dry_run=False)
    assert (tmp_path / plan["path"]).read_bytes() == b"mock"


@pytest.mark.parametrize("failure", ["", "print", "startup"])
def test_owned_window(monkeypatch, failure):
    u, g = Mock(), Mock()
    monkeypatch.setattr(bg, "_win32", lambda: (u, g))
    monkeypatch.setattr(subprocess, "STARTUPINFO", Mock(), raising=False)
    monkeypatch.setattr(subprocess, "STARTF_USESHOWWINDOW", 1, raising=False)
    proc = Mock(pid=42)
    proc.poll.return_value = None
    launch = Mock(return_value=proc)
    monkeypatch.setattr(subprocess, "Popen", launch)
    fg = [10]
    style = {}

    def enumerate_windows(callback, _):
        if not style:
            fg[0] = 20
        return callback(10, 0) and callback(20, 0)

    def pid(hwnd, out):
        out._obj.value = 42 if hwnd == 20 else 99
        return 1

    def rect(hwnd, out):
        out._obj.right = out._obj.bottom = 1
        return True

    u.callback = lambda fn: fn
    u.EnumWindows.side_effect = enumerate_windows
    u.GetWindowThreadProcessId.side_effect = pid
    u.GetForegroundWindow.side_effect = lambda: fg[0]
    u.SetForegroundWindow.side_effect = lambda hwnd: fg.__setitem__(0, hwnd) or True
    u.GetWindowLongW.side_effect = lambda hwnd, key: style.get(hwnd, 0)
    u.SetWindowLongW.side_effect = lambda hwnd, key, value: style.update({hwnd: value})
    u.GetClientRect.side_effect = rect
    u.PrintWindow.return_value = failure != "print"
    g.CreateCompatibleDC.return_value = 30
    buffer = ctypes.create_string_buffer(4)

    def dib(dc, info, usage, bits, section, offset):
        bits._obj.value = ctypes.addressof(buffer)
        return 40

    g.CreateDIBSection.side_effect = dib
    g.SelectObject.return_value = 50
    runner = bg.BackgroundWar3Runner(Path.cwd() / "War3.exe", timeout_sec=2)
    if failure == "startup":
        u.SetForegroundWindow.side_effect = lambda hwnd: False
        with pytest.raises(RuntimeError, match="restore"):
            runner.__enter__()
    else:
        if failure:
            proc.wait.side_effect = [subprocess.TimeoutExpired("child", 3), 0]
        with runner:
            assert runner.is_war3_in_background()
            if failure:
                with pytest.raises(RuntimeError, match="PrintWindow"):
                    runner.capture()
            else:
                assert runner.capture().startswith(b"\x89PNG")
        assert style == {20: 0x08000000}
        u.SetForegroundWindow.assert_called_once_with(10)
        u.SetWindowPos.assert_called_with(20, 1, 0, 0, 0, 0, 19)
        u.PostMessageW.assert_called_once_with(20, 28, 1, 0)
        u.PrintWindow.assert_called_once_with(20, 30, 3)
        assert g.method_calls[-3:] == [call.SelectObject(30, 50), call.DeleteObject(40), call.DeleteDC(30)]
    subprocess.STARTUPINFO.assert_called_once_with(dwFlags=1, wShowWindow=4)
    launch.assert_called_once()
    proc.terminate.assert_called_once()
    assert proc.kill.call_count == int(failure == "print")
    proc._handle.Close.assert_called_once()
    assert not runner.thread.is_alive()
