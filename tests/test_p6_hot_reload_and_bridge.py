import importlib.util
import io
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from war3py_studio.core.bridge_client import StudioBridgeClient, dx11_fields, profiler_fields


_SOURCE = Path(__file__).resolve().parents[1] / "tools/templates/project_base/utils/studio_bridge.py"
_SPEC = importlib.util.spec_from_file_location("_p6_runtime", _SOURCE)
runtime = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(runtime)


@pytest.fixture
def client():
    bridge = StudioBridgeClient()
    bridge.send = Mock(return_value=True)
    try:
        yield bridge
    finally:
        bridge.destroy()


XYZ = [1, 2, 3]
SHELL = dict(id="s", pos=XYZ, scale=XYZ, shape=2, base_tint=[1, 1, 1, 1],
             rim_color=XYZ, fresnel_power=1, ior_strength=.1, pattern_mode=0,
             pulse_origin=XYZ, pulse_phase=0)
ITEM = dict(pos=XYZ, vel=XYZ, accel=XYZ, duration=1, radius=1, stretch=1,
            head_rgb=XYZ, tail_rgb=XYZ, glow=1, shape=0)


def test_commands(client, monkeypatch):
    execute = Mock(return_value={})
    engine = SimpleNamespace(exec_json=execute)
    monkeypatch.setitem(sys.modules, "utils", SimpleNamespace(mmr_render=SimpleNamespace(RenderEngine=engine)))
    replies = []
    monkeypatch.setattr(runtime, "_broadcast", replies.append)
    assert client.send_p6_config({"render_scale": .65}, fsr_enabled=True, refract_shells=False,
                                 gpu_movers=True, camera_impulses=True, clear_p6_override=False)
    assert client.send_camera_impulse(XYZ, 1, 2, 3, -1)
    assert client.send_visual_time_dilation(.05, 1)
    assert client.send_post_pulse(0, 1, XYZ, .5, 1)
    assert client.send_upsert_refract_shells([SHELL])
    assert client.send_clear_refract_shells()
    assert client.send_spawn_gpu_movers([ITEM])
    assert client.send_clear_gpu_movers()
    assert client.send_audio_layer_play(0, "local.wav", False, 1)
    assert client.send_audio_layer_fade(3, 0, 1)
    assert client.send_audio_layer_stop(2, 0)
    for call in client.send.call_args_list:
        msg, = call.args
        assert msg["type"] == "re_exec_json"
        runtime._handle_re_exec_json(msg)
        execute.assert_called_with(msg["cmd"])
    assert len(replies) == 11 and all(r["ok"] for r in replies)
    assert {r["op"] for r in replies} == set(runtime._P6)
    runtime._handle_re_exec_json({"cmd": dict(op="audio_layer_stop", layer_id=True, fade_sec=0)})
    assert not replies[-1]["ok"] and execute.call_count == 11


@pytest.mark.parametrize("bad", [True, float("nan"), float("inf"), -float("inf"), 10**500, None, "1"])
def test_numeric_types(client, bad):
    assert not client.send_p6_config(render_scale=bad)
    assert not client.send_camera_impulse([bad, 0, 0], 1, 2, 3)
    assert not client.send_visual_time_dilation(bad, 1)
    assert not client.send_post_pulse(1, 0, XYZ, bad, 1)
    assert not client.send_upsert_refract_shells([dict(SHELL, pattern_mode=bad)])
    assert not client.send_spawn_gpu_movers([dict(ITEM, duration=bad)])
    assert not client.send_audio_layer_play(bad, "a")
    assert not client.send_audio_layer_fade(0, bad, 0)
    assert not client.send_audio_layer_stop(0, bad)
    client.send.assert_not_called()


def test_bounds(client):
    assert not client.send_p6_config(render_scale=.649)
    assert not client.send_p6_config(fsr_enabled=1)
    assert not client.send_p6_config(unknown=True)
    assert not client.send_camera_impulse([1], 1, 2, 3)
    assert not client.send_visual_time_dilation(.049, 1)
    assert not client.send_post_pulse(1.1, 0, XYZ, 1, 1)
    assert not client.send_upsert_refract_shells([dict(SHELL, shape=3)])
    assert not client.send_spawn_gpu_movers([ITEM] * 4097)
    assert not client.send_spawn_gpu_movers([])
    assert not client.send_audio_layer_play(4, "a")
    assert not client.send_audio_layer_play(0, " ", True)
    assert not client.send_audio_layer_play(0, "a", 1)
    assert not client.send_audio_layer_fade(0, -1, 0)
    assert not client.send_audio_layer_stop(-1, 0)
    assert not client.send_audio_layer_stop(1, -.1)
    client.send.assert_not_called()


@pytest.mark.parametrize("modules", [[], "x", [None], ["x"] * 65, ["x" * 257], ["a/b"],
                                     ["a..b"], ["a.class"], ["1a"], [""], ["a.py!"]])
def test_invalid_request(client, monkeypatch, modules):
    assert not client.send_hot_reload_modules(modules)
    assert not client.send_hot_reload_modules(["x"], call_hook=1)
    monkeypatch.setattr(runtime, "_broadcast", client._dispatch_msg)
    runtime._handle_hot_reload_modules({"modules": modules})
    assert not client.get_last_hot_reload_result()["ok"]
    client.send.assert_not_called()


def test_reload_batch(client, monkeypatch):
    names = ["sample.syntax_error", "sample.partial", "sample.callback", "sample.valid"]
    mods = [ModuleType(n) for n in names]
    for mod in mods:
        monkeypatch.setitem(sys.modules, mod.__name__, mod)
    monkeypatch.setitem(sys.modules, "sample.invalid", object())
    mods[0].__file__ = "sample.py"
    monkeypatch.setattr(runtime.os.path, "isfile", lambda path: True)
    monkeypatch.setattr(runtime.tokenize, "open", lambda path: io.StringIO("def ("))
    old = mods[1].value = object()

    def broken_hook():
        sys.modules.pop(names[2])
        raise RuntimeError("callback")

    mods[2].on_hot_reload = broken_hook
    mods[3].on_hot_reload = Mock()

    def reload_one(mod):
        if mod is mods[1]:
            mod.value = None
            mod.extra = True
            sys.modules.pop(names[1])
            raise SystemExit("partial")
        return mod

    reload_mock = Mock(side_effect=reload_one)
    monkeypatch.setattr(runtime.importlib, "reload", reload_mock)
    monkeypatch.setattr(runtime, "emit_profiler_sample", lambda: None)
    replies = []
    monkeypatch.setattr(runtime, "_broadcast", replies.append)
    requested = names + ["sample.missing", "sample.invalid"]
    assert client.send_hot_reload_modules(requested)
    request, = client.send.call_args.args
    assert request == dict(type="hot_reload_modules", modules=requested, call_hook=True)
    runtime._cmd_queue.put_nowait(request)
    runtime.poll()
    ack, = replies
    assert not ack["ok"] and ack["elapsed_ms"] >= 0
    assert ack["reloaded"] == names[2:]
    assert [e["stage"] for e in ack["errors"]] == ["syntax", "reload", "hook"]
    assert ack["skipped"] == [dict(module=n, reason="not_loaded") for n in requested[-2:]]
    assert reload_mock.call_count == 3
    assert sys.modules[names[2]] is mods[2]
    assert sys.modules[names[1]] is mods[1] and mods[1].value is old and not hasattr(mods[1], "extra")
    mods[3].on_hot_reload.assert_called_once_with()
    assert client.get_last_hot_reload_result() is None
    client._dispatch_msg(ack)
    ack["errors"].clear()
    copy = client.get_last_hot_reload_result()
    assert len(copy["errors"]) == 3
    copy["errors"].clear()
    for bad in (dict(ack, ok=True, elapsed_ms=True), dict(ack, ok=True, skipped=[{}]), ack):
        client._dispatch_msg(bad)
    assert len(client.get_last_hot_reload_result()["errors"]) == 3
    runtime._handle_hot_reload_modules(dict(modules=names[-1:], call_hook=False))
    assert replies[-1]["ok"]
    mods[3].on_hot_reload.assert_called_once_with()


@pytest.mark.parametrize("key", ["gpu_pass_us", "pass_timings_us"])
def test_telemetry(client, key):
    passes = {f"p{i}": i for i in range(18)}
    passes.update(refract_shell=1, gpu_movers=2, frame_total=3)
    fields = dict(render_scale=.5, fsr_active=True, render_w=100, render_h=50,
                  refract_shell_count=0, gpu_mover_active=2, visual_time_scale=.5,
                  audio_layer_gains=[0, .5, 1, 2])
    client._dispatch_msg(dict(type="re_stats", stats={"dx11": {key: passes, **fields}}))
    result = client.fetch_v060_telemetry()
    assert result[key] == result["pass_timings_us"] == passes
    assert all(result[k] == v for k, v in fields.items())
    assert all(type(v) is float for v in result["audio_layer_gains"])
    for parse in (dx11_fields, profiler_fields):
        assert parse(dict(render_scale=2.1, fsr_active=1, render_w=True, render_h=-1,
                          gpu_mover_active=1., visual_time_scale=float("inf"),
                          audio_layer_gains=[True, 1, 2, 0])) == {}
        assert parse(dict(audio_layer_gains=[0] * 3)) == {}
        assert parse(dict(audio_layer_gains=[0, 1, 2, 3])) == {}
