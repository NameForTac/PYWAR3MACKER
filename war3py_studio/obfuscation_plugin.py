"""发布期作者私有混淆插件加载器（千图千面，仅在发布临时目录执行，绝不修改本地源码且绝不打进地图）。

作者只需在项目根目录放置 ``obfuscate_plugin.py``（或在 ``project.toml`` 的
``[release.obfuscation]`` 段指定 ``plugin = "路径/xxx.py"``），按需实现以下任意可选钩子：

- ``transform_python(rel_path: str, source: str, ctx: dict) -> str``
- ``transform_json(rel_path: str, text: str, ctx: dict) -> str``
- ``transform_jass(jass_text: str, ctx: dict) -> str``
- ``on_post_stage(stage_dir: Path, ctx: dict) -> None``
- ``on_pre_pack_map(temp_map_dir: Path, ctx: dict) -> None``

其中 ``ctx`` 包含：
``project_dir``、``map_name``、``version``、``seed``（每次发布自动随机或按配置固定）、``log``。
"""

from __future__ import annotations

import importlib.util
import secrets
import tomllib
from pathlib import Path
from typing import Any, Callable, Optional

LogCallback = Callable[[str, str], None]


def _default_log(level: str, message: str) -> None:
    print(f"[{level}] {message}")


def _read_obfuscation_config(project_dir: Path) -> dict[str, Any]:
    toml_path = project_dir / "project.toml"
    if not toml_path.is_file():
        return {}
    try:
        data = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        rel = data.get("release", {})
        if isinstance(rel, dict):
            obf = rel.get("obfuscation", {})
            if isinstance(obf, dict):
                return obf
    except Exception:
        pass
    return {}


class ReleaseObfuscationPlugin:
    """封装已加载的作者私有发布混淆插件，提供语法校验与异常安全兜底。"""

    def __init__(
        self,
        plugin_path: Path,
        module: Any,
        ctx: dict[str, Any],
        on_log: LogCallback = _default_log,
    ) -> None:
        self.plugin_path = plugin_path
        self.module = module
        self.ctx = ctx
        self.on_log = on_log
        self.py_transformed = 0
        self.py_fallback = 0
        self.json_transformed = 0
        self.jass_transformed = False

    def transform_python(self, rel_path: str, source: str) -> str:
        fn = getattr(self.module, "transform_python", None)
        if not callable(fn):
            return source
        try:
            out = fn(rel_path, source, self.ctx)
            if not isinstance(out, str):
                self.py_fallback += 1
                self.on_log("WARN", f"混淆插件 transform_python({rel_path}) 返回非字符串，已回退原文")
                return source
            # 编译语法检查：确保插件不会生成无法解析的 Python 代码
            compile(out, f"<obf_plugin:{rel_path}>", "exec")
            if out != source:
                self.py_transformed += 1
            return out
        except Exception as exc:
            self.py_fallback += 1
            self.on_log("WARN", f"混淆插件 transform_python({rel_path}) 失败（已回退原文）: {exc}")
            return source

    def transform_json(self, rel_path: str, text: str) -> str:
        fn = getattr(self.module, "transform_json", None)
        if not callable(fn):
            return text
        try:
            out = fn(rel_path, text, self.ctx)
            if not isinstance(out, str):
                self.on_log("WARN", f"混淆插件 transform_json({rel_path}) 返回非字符串，已回退原文")
                return text
            if out != text:
                self.json_transformed += 1
            return out
        except Exception as exc:
            self.on_log("WARN", f"混淆插件 transform_json({rel_path}) 失败（已回退原文）: {exc}")
            return text

    def transform_jass(self, jass_text: str) -> str:
        fn = getattr(self.module, "transform_jass", None)
        if not callable(fn):
            return jass_text
        try:
            out = fn(jass_text, self.ctx)
            if not isinstance(out, str) or not out.strip():
                self.on_log("WARN", "混淆插件 transform_jass 返回空或非字符串，已回退原文")
                return jass_text
            if out != jass_text:
                self.jass_transformed = True
            return out
        except Exception as exc:
            self.on_log("WARN", f"混淆插件 transform_jass 失败（已回退原文）: {exc}")
            return jass_text

    def on_post_stage(self, stage_dir: Path) -> None:
        fn = getattr(self.module, "on_post_stage", None)
        if not callable(fn):
            return
        try:
            fn(stage_dir, self.ctx)
        except Exception as exc:
            self.on_log("WARN", f"混淆插件 on_post_stage 执行异常（已跳过）: {exc}")

    def on_pre_pack_map(self, temp_map_dir: Path) -> None:
        fn = getattr(self.module, "on_pre_pack_map", None)
        if not callable(fn):
            return
        try:
            fn(temp_map_dir, self.ctx)
        except Exception as exc:
            self.on_log("WARN", f"混淆插件 on_pre_pack_map 执行异常（已跳过）: {exc}")


def load_release_obfuscation_plugin(
    project_dir: Path,
    *,
    map_name: str = "",
    version: str = "",
    on_log: LogCallback = _default_log,
) -> Optional[ReleaseObfuscationPlugin]:
    """按项目配置加载私有混淆插件（要求 project.toml 存在 [release.obfuscation] 且路径严禁逃逸项目根目录）。"""
    cfg = _read_obfuscation_config(project_dir)
    if not cfg or cfg.get("enabled") is False:
        if cfg.get("enabled") is False:
            on_log("INFO", "已在 project.toml [release.obfuscation] 中禁用私有混淆插件")
        return None

    raw_plugin = str(cfg.get("plugin") or cfg.get("custom_plugin") or "obfuscate_plugin.py").strip()
    proj_root = project_dir.resolve()
    raw_path = Path(raw_plugin)
    plugin_path = raw_path.resolve() if raw_path.is_absolute() else (proj_root / raw_path).resolve()
    if not plugin_path.is_relative_to(proj_root):
        on_log("WARN", f"拒绝加载项目目录之外的私有混淆插件（防路径逃逸）: {raw_plugin!r}")
        return None

    if not plugin_path.is_file():
        # 仅当用户在 project.toml 显式指定了不存在的插件路径时才发出警告
        if cfg.get("plugin") or cfg.get("custom_plugin"):
            on_log("WARN", f"未找到 project.toml 指定的私有混淆插件: {plugin_path}")
        return None

    raw_seed = str(cfg.get("seed") or "auto").strip()
    seed = secrets.token_hex(8) if (not raw_seed or raw_seed.lower() == "auto") else raw_seed

    mod_name = f"_war3py_obf_plugin_{secrets.token_hex(6)}"
    try:
        spec = importlib.util.spec_from_file_location(mod_name, str(plugin_path))
        if spec is None or spec.loader is None:
            on_log("WARN", f"无法解析私有混淆插件模块: {plugin_path}")
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as exc:
        on_log("WARN", f"加载私有混淆插件失败（已跳过，不影响发布）: {plugin_path} -> {exc}")
        return None

    hooks = [
        h
        for h in ("transform_python", "transform_json", "transform_jass", "on_post_stage", "on_pre_pack_map")
        if callable(getattr(mod, h, None))
    ]
    ctx: dict[str, Any] = {
        "project_dir": project_dir,
        "map_name": map_name,
        "version": version,
        "seed": seed,
        "log": on_log,
    }
    on_log(
        "OK",
        f"已加载项目私有混淆插件: {plugin_path.name} (seed={seed}, 钩子={', '.join(hooks) or '无'})",
    )
    return ReleaseObfuscationPlugin(plugin_path=plugin_path, module=mod, ctx=ctx, on_log=on_log)
