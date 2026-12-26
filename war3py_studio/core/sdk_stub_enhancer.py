"""MMR Engine SDK 中文三端存根增强生成器（Python .pyi / Lua ---@meta / JASS .j）。

按最长前缀优先规则对 abi_manifest.json 中的导出函数进行子系统中文分组，
输出确定性 UTF-8 (LF) 文档注释与具名参数签名，并支持 --check 严格字节级一致性校验。
"""
from __future__ import annotations

import argparse
import json
import keyword
from pathlib import Path
import re
from typing import Any, Dict, List, Set, Tuple

# 最长前缀优先匹配，防止 mmr_engine_ 吞噬 mmr_engine_d3d9_ / jass_ / py_ / mh_
PREFIX_GROUPS: Tuple[Tuple[str, str], ...] = (
    ("mmr_engine_d3d9_", "D3D9Hub"),
    ("mmr_d3d9_hub_", "D3D9Hub"),
    ("mmr_d3d9_", "D3D9Hub"),
    ("mmr_engine_jass_", "JASS"),
    ("mmr_engine_py_", "PyHost"),
    ("mmr_py_host_", "PyHost"),
    ("mmr_engine_mh_", "MHCompat"),
    ("mmr_mh_", "MHCompat"),
    ("mmr_inline_hook_", "InlineHook"),
    ("mmr_env_", "EnvCompat"),
    ("mmr_va_vault_", "VaVault"),
    ("mmr_va_guard_", "VAGuard"),
    ("mmr_mdx_", "MdxAlgo"),
    ("mmr_vfx_", "VfxSystem"),
    ("mmr_fx_adv_", "AdvancedLighting"),
    ("mmr_sync_diag_", "SyncDiag"),
    ("mmr_sync_", "SyncDiag"),
    ("mmr_spatial_", "Spatial"),
    ("mmr_audio_", "Audio"),
    ("mmr_asset_", "AssetLoader"),
    ("mmr_inst_", "Instancing"),
    ("mmr_skin_", "Instancing"),
    ("anim_hook_", "AnimHook"),
    ("mmr_engine_", "Core"),
    ("mmr_fx_", "ModernFX"),
    ("mmr_w3ui_", "ImGui"),
    ("w3ui_", "ImGui"),
)

GROUP_LABELS_ZH: Dict[str, str] = {
    "Core": "核心引擎与生命周期",
    "D3D9Hub": "D3D9 设备中心、GPU 画像与渲染接管",
    "EnvCompat": "War3 多版本指纹与 KK 对战平台环境探测",
    "VAGuard": "32 位 LAA 虚拟地址水位监控与长局压力瘦身",
    "VaVault": "2GB 非 LAA 页文件冷备份泄洪池",
    "MdxAlgo": "MDX 骨骼蒙皮与批量视锥 LOD 算法",
    "VfxSystem": "四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）",
    "JASS": "JASS 虚拟机桥接",
    "PyHost": "嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥",
    "MHCompat": "1.27a MH 兼容层、KK 共存与二进制 SLK",
    "InlineHook": "x86 链式内联钩子与非 LIFO 兼容诊断",
    "AnimHook": "单位骨骼动画接管钩子",
    "ImGui": "Dear ImGui 现代界面叠加层",
    "ModernFX": "现代地表预警、合批飘字与后处理栈",
    "AdvancedLighting": "高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）",
    "Audio": "独立 5 轨无锁 SPSC 流式音频与 3D 空间音效",
    "AssetLoader": "高速资源流式解码与多厂商 GPU 纹理格式适配",
    "Spatial": "C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕",
    "Instancing": "D3D9Ex SM3.0 硬件实例化与千怪 VAT",
    "SyncDiag": "联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断",
    "Other": "扩展接口",
}

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LINEBREAK_RE = re.compile(r"[\r\n\u2028\u2029]+")

_LUA_RESERVED = {
    "and", "break", "do", "else", "elseif", "end", "false", "for",
    "function", "goto", "if", "in", "local", "nil", "not", "or",
    "repeat", "return", "then", "true", "until", "while",
}

_JASS_RESERVED = {
    "type", "extends", "array", "native", "constant", "function", "takes",
    "returns", "nothing", "local", "set", "call", "if", "then", "else",
    "elseif", "endif", "loop", "exitwhen", "endloop", "return", "true", "false", "null",
    "globals", "endglobals", "endfunction", "and", "or", "not", "debug",
    "handle", "code", "integer", "real", "boolean", "string",
}

_PY_TYPES = {
    "void": "None",
    "int8": "int",
    "int8_t": "int",
    "uint8": "int",
    "uint8_t": "int",
    "int16": "int",
    "int16_t": "int",
    "uint16": "int",
    "uint16_t": "int",
    "int": "int",
    "unsigned": "int",
    "unsigned int": "int",
    "uint32": "int",
    "uint32_t": "int",
    "uint64": "int",
    "uint64_t": "int",
    "size_t": "int",
    "ssize_t": "int",
    "ptrdiff_t": "int",
    "uintptr_t": "int",
    "intptr_t": "int",
    "void*": "int",
    "const void*": "int",
    "int32": "int",
    "int32_t": "int",
    "int64": "int",
    "int64_t": "int",
    "bool": "bool",
    "string": "str",
    "char*": "str",
    "const char*": "str",
    "float": "float",
    "double": "float",
}

_LUA_TYPES = {
    "void": "nil",
    "int8": "integer",
    "int8_t": "integer",
    "uint8": "integer",
    "uint8_t": "integer",
    "int16": "integer",
    "int16_t": "integer",
    "uint16": "integer",
    "uint16_t": "integer",
    "int": "integer",
    "unsigned": "integer",
    "unsigned int": "integer",
    "uint32": "integer",
    "uint32_t": "integer",
    "uint64": "integer",
    "uint64_t": "integer",
    "size_t": "integer",
    "ssize_t": "integer",
    "ptrdiff_t": "integer",
    "uintptr_t": "integer",
    "intptr_t": "integer",
    "void*": "integer",
    "const void*": "integer",
    "int32": "integer",
    "int32_t": "integer",
    "int64": "integer",
    "int64_t": "integer",
    "bool": "boolean",
    "string": "string",
    "char*": "string",
    "const char*": "string",
    "float": "number",
    "double": "number",
}

_JASS_TYPES = {
    "void": "nothing",
    "int8": "integer",
    "int8_t": "integer",
    "uint8": "integer",
    "uint8_t": "integer",
    "int16": "integer",
    "int16_t": "integer",
    "uint16": "integer",
    "uint16_t": "integer",
    "int": "integer",
    "unsigned": "integer",
    "unsigned int": "integer",
    "uint32": "integer",
    "uint32_t": "integer",
    "uint64": "integer",
    "uint64_t": "integer",
    "size_t": "integer",
    "ssize_t": "integer",
    "ptrdiff_t": "integer",
    "uintptr_t": "integer",
    "intptr_t": "integer",
    "void*": "integer",
    "const void*": "integer",
    "int32": "integer",
    "int32_t": "integer",
    "int64": "integer",
    "int64_t": "integer",
    "bool": "boolean",
    "string": "string",
    "char*": "string",
    "const char*": "string",
    "float": "real",
    "double": "real",
}


def classify_group(export_name: str) -> str:
    for prefix, group_name in PREFIX_GROUPS:
        if export_name.startswith(prefix):
            return group_name
    return "Other"


def _sanitize_single_line(text: Any) -> str:
    s = _LINEBREAK_RE.sub(" ", str(text if text is not None else ""))
    s = "".join(ch for ch in s if ord(ch) >= 0x20 and ord(ch) != 0x7F)
    return " ".join(s.split())


def _req_ascii_ident(val: Any, label: str) -> str:
    s = str(val or "")
    if not _IDENT_RE.fullmatch(s):
        raise ValueError(f"invalid ASCII identifier for {label}: {s!r}")
    return s


def _safe_ascii_param(name: str, idx: int, reserved: Set[str], used: Set[str]) -> str:
    raw = name or f"arg{idx}"
    cleaned = "".join(
        ch if (ch.isascii() and (ch.isalnum() or ch == "_")) else "_"
        for ch in raw
    )
    if not cleaned or cleaned[0].isdigit() or cleaned in reserved:
        cleaned = f"p_{cleaned or idx}"
    cand = cleaned
    suffix = 2
    while cand in used or cand in reserved:
        cand = f"{cleaned}_{suffix}"
        suffix += 1
    used.add(cand)
    return cand


def _py_type(raw: str) -> str:
    return _PY_TYPES.get(raw.strip(), "Any")


def _lua_type(raw: str) -> str:
    return _LUA_TYPES.get(raw.strip(), "any")


def _jass_return(entry: Dict[str, Any]) -> str:
    explicit = entry.get("jass_return")
    if explicit:
        return _req_ascii_ident(explicit, "jass_return")
    return _JASS_TYPES.get(str(entry.get("return_type", "void")).strip(), "nothing")


def _jass_param_type(param: Dict[str, Any]) -> str:
    explicit = param.get("jass_type")
    if explicit:
        return _req_ascii_ident(explicit, "jass_type")
    return _JASS_TYPES.get(str(param.get("type", "uint32")).strip(), "integer")


def _escape_py_doc(text: str) -> str:
    single = _sanitize_single_line(text)
    return single.replace("\\", "\\\\").replace('"', '\\"')


def generate_chinese_stubs(manifest: Dict[str, Any]) -> Dict[str, str]:
    group_order = [g for _, g in PREFIX_GROUPS]
    group_rank: Dict[str, int] = {}
    for g in group_order:
        if g not in group_rank:
            group_rank[g] = len(group_rank)

    raw_exports = manifest.get("exports", [])
    if not isinstance(raw_exports, list):
        raise ValueError("manifest 'exports' must be a list")

    exports: List[Dict[str, Any]] = sorted(
        raw_exports,
        key=lambda e: (group_rank.get(classify_group(str(e["name"])), 999), str(e["name"])),
    )

    sdk_ver = _sanitize_single_line(manifest.get("sdk_version", "0.2.0"))
    abi_ver = int(manifest.get("abi_version", 1))
    caps = [_sanitize_single_line(c) for c in (manifest.get("capabilities") or []) if _sanitize_single_line(c)]
    caps_str = ", ".join(caps)

    py_lines = [
        '"""MMR Engine SDK Python 类型存根（自动生成，含中文子系统分组注释）。"""',
        "from typing import Any",
        "",
        f"SDK_VERSION: str  # 当前版本: {sdk_ver}",
        f"ABI_VERSION: int  # 当前 ABI: {abi_ver}",
        f"CAPABILITIES: tuple[str, ...]  # 能力集: {caps_str}",
        "",
    ]
    lua_lines = [
        "---@meta",
        f"-- MMR Engine SDK v{sdk_ver} (ABI v{abi_ver}) LuaLS 中文类型提示包",
        "---@class mmr_engine",
        "---@field SDK_VERSION string",
        "---@field ABI_VERSION integer",
        "---@field CAPABILITIES string[]",
        "local mmr_engine = {}",
        "",
    ]
    jass_lines = [
        f"// MMR Engine SDK v{sdk_ver} (ABI v{abi_ver}) JASS 原生函数声明（中文分组版）",
        f"// CAPABILITIES: {caps_str}",
        "",
    ]

    py_reserved = set(keyword.kwlist) | set(getattr(keyword, "softkwlist", []))
    all_reserved = py_reserved | _LUA_RESERVED | _JASS_RESERVED
    current_group: str | None = None

    for entry in exports:
        name = _req_ascii_ident(entry.get("name"), "export.name")
        if name in all_reserved:
            raise ValueError(f"export.name cannot be a reserved keyword: {name!r}")
        grp = classify_group(name)
        grp_zh = GROUP_LABELS_ZH.get(grp, grp)
        cc = _sanitize_single_line(entry.get("calling_convention", "cdecl"))
        raw_doc = _sanitize_single_line(entry.get("doc") or "MMR Engine 导出接口。")
        doc_zh = f"[{grp} | {grp_zh}] {raw_doc}（调用约定：{cc}）"

        if grp != current_group:
            py_lines.append(f"# ==================== {grp}：{grp_zh} ====================")
            lua_lines.append(f"--- ==================== {grp}：{grp_zh} ====================")
            jass_lines.append(f"// ==================== {grp}：{grp_zh} ====================")
            current_group = grp

        params = list(entry.get("parameters", []))
        used_py: Set[str] = set()
        used_lua: Set[str] = set()
        used_jass: Set[str] = set()

        py_parts: List[str] = []
        lua_param_names: List[str] = []
        lua_param_docs: List[str] = []
        jass_parts: List[str] = []

        for i, p in enumerate(params):
            raw_pname = str(p.get("name", ""))
            raw_ptype = str(p.get("type", "Any"))

            py_name = _safe_ascii_param(raw_pname, i, py_reserved, used_py)
            py_parts.append(f"{py_name}: {_py_type(raw_ptype)}")

            lua_name = _safe_ascii_param(raw_pname, i, _LUA_RESERVED, used_lua)
            lua_param_names.append(lua_name)
            lua_param_docs.append(f"---@param {lua_name} {_lua_type(raw_ptype)}")

            jass_name = _safe_ascii_param(raw_pname, i, _JASS_RESERVED, used_jass)
            jass_parts.append(f"{_jass_param_type(p)} {jass_name}")

        py_ret = _py_type(str(entry.get("return_type", "Any")))
        py_lines.append(f"def {name}({', '.join(py_parts)}) -> {py_ret}:")
        py_lines.append(f'    """{_escape_py_doc(doc_zh)}"""')
        py_lines.append("    ...")
        py_lines.append("")

        lua_lines.append(f"--- {doc_zh}")
        lua_lines.extend(lua_param_docs)
        lua_lines.append(f"---@return {_lua_type(str(entry.get('return_type', 'any')))}")
        lua_lines.append(f"function mmr_engine.{name}({', '.join(lua_param_names)}) end")
        lua_lines.append("")

        jass_lines.append(f"// {doc_zh}")
        jass_lines.append(f"native {name} takes {', '.join(jass_parts) or 'nothing'} returns {_jass_return(entry)}")

    lua_lines.append("return mmr_engine")
    return {
        "mmr_engine.pyi": "\n".join(py_lines) + "\n",
        "mmr_engine.lua": "\n".join(lua_lines) + "\n",
        "mmr_engine.j": "\n".join(jass_lines) + "\n",
    }


def write_chinese_stubs(
    manifest_path: str | Path,
    out_dir: str | Path,
    check_only: bool = False,
) -> Dict[str, str]:
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    out = Path(out_dir)
    rendered = generate_chinese_stubs(manifest)
    if check_only:
        for fname, expected in rendered.items():
            target = out / fname
            if not target.exists():
                raise ValueError(f"missing stub file: {target}")
            # Strictly byte-level UTF-8 (LF, no BOM) comparison so CRLF/BOM drift fails cleanly.
            if target.read_bytes() != expected.encode("utf-8"):
                raise ValueError(f"stub mismatch (non-deterministic, CRLF/BOM drift, or stale): {target}")
        return rendered

    out.mkdir(parents=True, exist_ok=True)
    for fname, content in rendered.items():
        (out / fname).write_bytes(content.encode("utf-8"))
    return rendered


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 MMR Engine SDK 中文三端存根 (.pyi / .lua / .j)")
    parser.add_argument("--manifest", required=True, help="abi_manifest.json 路径")
    parser.add_argument("--out-dir", required=True, help="输出目录")
    parser.add_argument("--check", action="store_true", help="仅做严格字节级一致性校验")
    ns = parser.parse_args(argv)
    write_chinese_stubs(ns.manifest, ns.out_dir, check_only=bool(ns.check))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
