"""项目默认美术资源同步脚本。

用法：
    python scripts/sync_assets.py <地图名>

功能：
    - 将项目 `assets/` 下的全部模型/贴图/图标/音效按相对路径同步至 `dist/maps/<地图名>/resource/`
    - 自动重写 `dist/maps/<地图名>/table/imp.ini`（保留内置 Python 引导文件 + assets 全部资源）
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import List


BUILTIN_IMPORTS = [
    "callback",
    "mmr_boot.tga",
    "war3map.py",
    "war3map.lua",
]


def _detect_map_name(project_root: Path) -> str:
    maps_dir = project_root / "dist" / "maps"
    if maps_dir.is_dir():
        for d in sorted(maps_dir.iterdir()):
            if d.is_dir() and (d / ".w3x").is_file():
                return d.name
    return "pyprawn"


def main() -> int:
    project_root = Path(__file__).resolve().parent.parent
    map_name = sys.argv[1] if len(sys.argv) > 1 else _detect_map_name(project_root)

    assets_dir = project_root / "assets"
    lni_dir = project_root / "dist" / "maps" / map_name
    res_dir = lni_dir / "resource"
    imp_ini = lni_dir / "table" / "imp.ini"

    if not lni_dir.is_dir():
        print(f"[WARN] 未找到 Lni 地图目录: {lni_dir}（请先执行地图转 Lni）")
        return 0

    res_dir.mkdir(parents=True, exist_ok=True)
    imp_ini.parent.mkdir(parents=True, exist_ok=True)

    synced: List[str] = []
    if assets_dir.is_dir():
        for fp in sorted(assets_dir.rglob("*")):
            if not fp.is_file():
                continue
            if fp.name.lower() in {"readme.txt", ".gitkeep", "thumbs.db", "desktop.ini"}:
                continue
            rel = fp.relative_to(assets_dir)
            dst = res_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(fp, dst)
            # imp.ini 使用反斜杠或正斜杠均可，魔兽习惯反斜杠（TOML/Lua 双反斜杠转义）
            synced.append(str(rel).replace("/", "\\"))

    # 合并内置必备导入项 + 美术资源项（零 tiara / 零 _pakcrate；兼容 map/ 与 resource/ 中的 mmr_boot.tga）
    all_imports: List[str] = []
    for item in BUILTIN_IMPORTS:
        if (lni_dir / "map" / item).is_file() or (lni_dir / "resource" / item).is_file():
            all_imports.append(item)
    for extra_pkg in ("scripts.mpak", "resources.mpak"):
        if (lni_dir / "map" / extra_pkg).is_file() and extra_pkg not in all_imports:
            all_imports.append(extra_pkg)
    for rel_path in synced:
        if rel_path not in all_imports:
            all_imports.append(rel_path)

    lines = ["import = {"]
    for item in all_imports:
        escaped = item.replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'"{escaped}",')
    lines.append("}")
    imp_ini.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"[OK] 美术资源同步完成: {len(synced)} 个资源文件 -> {res_dir}")
    print(f"[OK] 已更新导入表: {imp_ini} (共 {len(all_imports)} 项)")
    try:
        if __package__:
            from .export_static_terrain import export_static_terrain
        else:
            from export_static_terrain import export_static_terrain
        export_static_terrain(project_root, map_name=map_name)
    except (ImportError, OSError, ValueError) as exc:
        print(f"[WARN] 静态地形高度导出失败: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
