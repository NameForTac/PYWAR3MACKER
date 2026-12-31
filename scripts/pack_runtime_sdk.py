#!/usr/bin/env python3
"""Unified 32-bit mmr_engine (U1~U5 DX11 + MMRFX/MMRS) Runtime SDK packager & publisher.

Responsibilities:
1. Syncs the newest 32-bit engine binaries from the local engine build directory
   (default: D:\\魔兽内置\\wenhao-reconstruction\\DLL制作打包区\\engine_runtime\\build-x86)
   or validates an existing runtime_sdk directory.
2. Enforces strict security & architecture gates:
   - PE32 x86 (0x014C) verification for all native .dll / .exe / boot payloads
   - Zero forbidden artifacts (.pdb/.lib/.c/.cpp/.h/.obj/.pfx/.snk/x64_renderer)
3. Rewrites abi_manifest.json with complete SHA-256 & size metadata for all 6 core
   U1~U5 runtime artifacts:
   - bin/mmr_engine.dll
   - bin/mmr_boot.tga
   - bin/callback
   - bin/mmr_shader_cook.exe
   - sdk/python/mmr_render.py
   - sdk/lua/mmr_render.lua
4. Syncs public contracts (abi_manifest.json, sdk/, stubs/, stubs_zh/, docs) into the
   Studio Git repo (never copying closed-source binaries into Git).
5. Optionally builds a distributable runtime_sdk_v<ver>.zip + sdk_packages.json index
   compatible with War3Py Studio's atomic online & offline SDK updater.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

STUDIO_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = STUDIO_ROOT.parent
DEFAULT_SDK_DIR = STUDIO_ROOT / "tools" / "runtime_sdk"
DEFAULT_STUDIO_CONTRACT_DIR = STUDIO_ROOT / "tools" / "runtime_sdk"
DEFAULT_ENGINE_BUILD_DIR = (
    REPO_ROOT / "wenhao-reconstruction" / "DLL制作打包区" / "engine_runtime" / "build-x86"
)
DEFAULT_ENGINE_SCRIPTS_DIR = REPO_ROOT / "scripts"

FORBIDDEN_SUFFIXES = {
    ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inl",
    ".rs", ".pdb", ".lib", ".pfx", ".map", ".obj", ".key", ".pem", ".snk",
}

CORE_ARTIFACTS: tuple[str, ...] = (
    "bin/mmr_engine.dll",
    "bin/mmr_boot.tga",
    "bin/callback",
    "bin/mmr_shader_cook.exe",
    "sdk/python/mmr_render.py",
    "sdk/lua/mmr_render.lua",
)

PE32_REQUIRED: tuple[str, ...] = (
    "bin/mmr_engine.dll",
    "bin/mmr_boot.tga",
    "bin/mmr_shader_cook.exe",
)

PUBLIC_DOCS: tuple[str, ...] = ("README.md", "BINARY_RUNTIME_NOTICE.md")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def verify_pe32_x86(path: Path) -> None:
    data = path.read_bytes()
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ValueError(f"Not a valid PE binary: {path}")
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_off + 24 > len(data) or data[pe_off : pe_off + 4] != b"PE\x00\x00":
        raise ValueError(f"Corrupt PE header: {path}")
    machine = struct.unpack_from("<H", data, pe_off + 4)[0]
    if machine != 0x014C:
        raise ValueError(f"Expected 32-bit x86 (0x014C) PE, got 0x{machine:04X}: {path}")


def check_hygiene(root: Path) -> None:
    for item in root.rglob("*"):
        if item.is_dir():
            if item.name.lower() in {"x64_renderer", "__pycache__"}:
                raise ValueError(f"Disallowed directory in runtime_sdk: {item}")
            continue
        if item.suffix.lower() in FORBIDDEN_SUFFIXES:
            raise ValueError(f"Forbidden file in runtime_sdk: {item}")


def sync_from_engine_build(engine_build_dir: Path, sdk_dir: Path) -> List[str]:
    """Copy freshly built 32-bit engine binaries from the local engine repo into sdk_dir/bin."""
    updated: List[str] = []
    bin_dir = sdk_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    # Always derive BOTH bin/mmr_engine.dll and bin/mmr_boot.tga from the freshly
    # built mmr_engine.dll so they remain strictly byte-identical (prevents w3pack
    # release hygiene blocking a duplicate mmr_engine.dll inside .w3x).
    mapping = (
        ("mmr_engine.dll", "mmr_engine.dll"),
        ("mmr_engine.dll", "mmr_boot.tga"),
        ("mmr_shader_cook.exe", "mmr_shader_cook.exe"),
    )
    for src_name, dst_name in mapping:
        src = engine_build_dir / src_name
        if not src.is_file():
            continue
        verify_pe32_x86(src)
        dst = bin_dir / dst_name
        if not dst.is_file() or sha256_file(src) != sha256_file(dst):
            shutil.copy2(src, dst)
            updated.append(f"bin/{dst_name}")
    return updated


def rebuild_manifest(
    sdk_dir: Path,
    *,
    sdk_version: Optional[str] = None,
    abi_version: Optional[int] = None,
    min_studio_abi: int = 1,
    u3d_abi_version: int = 2,
) -> Dict[str, Any]:
    """Rebuild abi_manifest.json with full SHA-256 coverage of all U1~U5 artifacts."""
    manifest_path = sdk_dir / "abi_manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {
            "schema_version": 1,
            "sdk_version": sdk_version or "0.8.0",
            "abi_version": abi_version or 1,
            "min_studio_abi": min_studio_abi,
            "capabilities": ["abi_v1", "linear_hdr", "u3d_render_engine_u1", "u3d_render_engine_u5"],
            "exports": [],
        }

    if sdk_version:
        manifest["sdk_version"] = sdk_version
    if abi_version is not None:
        manifest["abi_version"] = int(abi_version)
    manifest["min_studio_abi"] = int(min_studio_abi)
    manifest["engine_arch"] = "x86"
    manifest["u3d_abi_version"] = int(u3d_abi_version)
    manifest["generated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Enforce byte-identity between bin/mmr_engine.dll and bin/mmr_boot.tga before hashing
    eng_dll = sdk_dir / "bin" / "mmr_engine.dll"
    boot_tga = sdk_dir / "bin" / "mmr_boot.tga"
    if eng_dll.is_file():
        verify_pe32_x86(eng_dll)
        if not boot_tga.is_file() or sha256_file(eng_dll) != sha256_file(boot_tga):
            shutil.copy2(eng_dll, boot_tga)

    # Preserve signer/timestamped metadata from previous artifact entries when hash matches
    prev_meta: Dict[str, Dict[str, Any]] = {}
    for art in manifest.get("artifacts", []):
        if isinstance(art, dict) and art.get("path"):
            prev_meta[str(art["path"]).replace("\\", "/")] = art

    artifacts: List[Dict[str, Any]] = []
    for rel in CORE_ARTIFACTS:
        fp = sdk_dir / Path(*rel.split("/"))
        if not fp.is_file():
            raise FileNotFoundError(f"Required runtime_sdk artifact missing: {fp}")
        if rel in PE32_REQUIRED:
            verify_pe32_x86(fp)
        digest = sha256_file(fp)
        size = fp.stat().st_size
        old = prev_meta.get(rel, {})
        same_hash = str(old.get("sha256", "")).lower() == digest
        artifacts.append(
            {
                "path": rel,
                "sha256": digest,
                "size_bytes": size,
                "signer": str(old.get("signer", "")) if same_hash else "",
                "timestamped": bool(old.get("timestamped", False)) if same_hash else False,
            }
        )
    manifest["artifacts"] = artifacts
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def regenerate_stubs(sdk_dir: Path, engine_scripts_dir: Optional[Path] = None) -> None:
    manifest_path = sdk_dir / "abi_manifest.json"
    gen_en = (engine_scripts_dir / "generate_sdk_stubs.py") if engine_scripts_dir else None
    if gen_en and gen_en.is_file():
        res = subprocess.run(
            [sys.executable, str(gen_en), "--manifest", str(manifest_path), "--out-dir", str(sdk_dir / "stubs")],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"generate_sdk_stubs.py failed: {res.stderr or res.stdout}")
    enhancer = STUDIO_ROOT / "war3py_studio" / "core" / "sdk_stub_enhancer.py"
    if enhancer.is_file():
        env = os.environ.copy()
        env["PYTHONPATH"] = str(STUDIO_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        res = subprocess.run(
            [sys.executable, "-m", "war3py_studio.core.sdk_stub_enhancer", "--manifest", str(manifest_path), "--out-dir", str(sdk_dir / "stubs_zh")],
            capture_output=True,
            text=True,
            env=env,
        )
        if res.returncode != 0:
            raise RuntimeError(f"sdk_stub_enhancer.py failed: {res.stderr or res.stdout}")


def sync_public_contracts(sdk_dir: Path, studio_contract_dir: Path) -> None:
    """Mirror only open-core public contracts (no closed-source binaries) into Studio Git repo."""
    if sdk_dir.resolve() == studio_contract_dir.resolve():
        # Same unified directory (D:\魔兽内置\studio\tools\runtime_sdk): bin/* is already gitignored,
        # only ensure .gitkeep exists and retired x64_renderer is absent.
        bin_dir = studio_contract_dir / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        (bin_dir / ".gitkeep").touch(exist_ok=True)
        x64_dir = studio_contract_dir / "x64_renderer"
        if x64_dir.exists():
            shutil.rmtree(x64_dir)
        return
    studio_contract_dir.mkdir(parents=True, exist_ok=True)
    bin_dir = studio_contract_dir / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    (bin_dir / ".gitkeep").touch(exist_ok=True)
    # Ensure no closed-source binaries remain in Git contract dir
    for item in bin_dir.iterdir():
        if item.name != ".gitkeep":
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
    x64_dir = studio_contract_dir / "x64_renderer"
    if x64_dir.exists():
        shutil.rmtree(x64_dir)

    for rel in ("abi_manifest.json", *PUBLIC_DOCS):
        src = sdk_dir / rel
        if src.is_file():
            shutil.copy2(src, studio_contract_dir / rel)
    for sub in ("sdk", "stubs", "stubs_zh"):
        src_sub = sdk_dir / sub
        dst_sub = studio_contract_dir / sub
        if not src_sub.is_dir():
            continue
        if dst_sub.exists():
            shutil.rmtree(dst_sub)
        shutil.copytree(
            src_sub,
            dst_sub,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )


def build_sdk_zip_and_index(
    sdk_dir: Path,
    out_dir: Path,
    manifest: Dict[str, Any],
    *,
    changelog: str = "",
    base_url: str = "",
) -> tuple[Path, Path]:
    """Package runtime_sdk into a deterministic ZIP and generate sdk_packages.json."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sdk_ver = str(manifest["sdk_version"])
    zip_name = f"runtime_sdk_v{sdk_ver}.zip"
    zip_path = out_dir / zip_name

    # Collect strictly allowed files
    files_to_pack: List[tuple[Path, str]] = []
    files_to_pack.append((sdk_dir / "abi_manifest.json", "abi_manifest.json"))
    for doc in PUBLIC_DOCS:
        p = sdk_dir / doc
        if p.is_file():
            files_to_pack.append((p, doc))
    for art in manifest["artifacts"]:
        rel = str(art["path"]).replace("\\", "/")
        p = sdk_dir / Path(*rel.split("/"))
        files_to_pack.append((p, rel))
    for stub_root in ("stubs", "stubs_zh"):
        sdir = sdk_dir / stub_root
        if sdir.is_dir():
            for fp in sorted(sdir.rglob("*")):
                if fp.is_file() and fp.suffix.lower() in {".pyi", ".lua", ".j"}:
                    files_to_pack.append((fp, fp.relative_to(sdk_dir).as_posix()))

    with tempfile.TemporaryDirectory(prefix="mmr_sdk_zip_") as td:
        tmp_zip = Path(td) / zip_name
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            seen: set[str] = set()
            for src_path, arcname in sorted(files_to_pack, key=lambda x: x[1]):
                if arcname in seen:
                    continue
                seen.add(arcname)
                zf.write(src_path, arcname=arcname)
        shutil.copy2(tmp_zip, zip_path)

    archive_sha = sha256_file(zip_path)
    archive_url = f"{base_url.rstrip('/')}/{zip_name}" if base_url else zip_name
    index_path = out_dir / "sdk_packages.json"
    entry = {
        "sdk_version": sdk_ver,
        "abi_version": int(manifest["abi_version"]),
        "min_studio_abi": int(manifest.get("min_studio_abi", 1)),
        "u3d_abi_version": int(manifest.get("u3d_abi_version", 2)),
        "engine_arch": "x86",
        "archive_url": archive_url,
        "archive_sha256": archive_sha,
        "archive_size_bytes": zip_path.stat().st_size,
        "generated_at_utc": manifest["generated_at_utc"],
        "changelog": changelog or f"32-bit mmr_engine U1~U5 Runtime SDK v{sdk_ver}",
    }
    index_doc = {"schema_version": 1, "sdk_packages": [entry]}
    index_path.write_text(json.dumps(index_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return zip_path, index_path


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Sync, validate, and package 32-bit mmr_engine Runtime SDK.")
    parser.add_argument("--sdk-dir", type=Path, default=DEFAULT_SDK_DIR, help="Canonical runtime_sdk directory.")
    parser.add_argument(
        "--engine-build-dir",
        type=Path,
        default=DEFAULT_ENGINE_BUILD_DIR,
        help="Local engine build-x86 directory containing mmr_engine.dll & mmr_shader_cook.exe.",
    )
    parser.add_argument("--no-sync-engine", action="store_true", help="Skip pulling binaries from --engine-build-dir.")
    parser.add_argument("--sdk-version", default=None, help="Override sdk_version in abi_manifest.json.")
    parser.add_argument("--abi-version", type=int, default=None, help="Override abi_version in abi_manifest.json.")
    parser.add_argument("--regen-stubs", action="store_true", help="Regenerate stubs/ and stubs_zh/ from manifest.")
    parser.add_argument(
        "--studio-contract-dir",
        type=Path,
        default=DEFAULT_STUDIO_CONTRACT_DIR,
        help="Studio Git open-core contract directory.",
    )
    parser.add_argument("--out-dist", type=Path, default=None, help="Output directory for runtime_sdk ZIP + sdk_packages.json.")
    parser.add_argument("--base-url", default="", help="Optional HTTP(S) base URL prefix for archive_url in sdk_packages.json.")
    parser.add_argument("--changelog", default="", help="Release note for sdk_packages.json.")
    args = parser.parse_args(argv)

    sdk_dir = args.sdk_dir.resolve()
    if not args.no_sync_engine and args.engine_build_dir.is_dir():
        synced = sync_from_engine_build(args.engine_build_dir, sdk_dir)
        if synced:
            print(f"[SYNC] Pulled from {args.engine_build_dir}: {', '.join(synced)}")
        else:
            print(f"[SYNC] Binaries already up to date with {args.engine_build_dir}")

    # Clean stray pycache before hygiene gate
    for pyc in sdk_dir.rglob("__pycache__"):
        if pyc.is_dir():
            shutil.rmtree(pyc, ignore_errors=True)

    check_hygiene(sdk_dir)
    manifest = rebuild_manifest(
        sdk_dir,
        sdk_version=args.sdk_version,
        abi_version=args.abi_version,
    )
    if args.regen_stubs:
        regenerate_stubs(sdk_dir, DEFAULT_ENGINE_SCRIPTS_DIR if DEFAULT_ENGINE_SCRIPTS_DIR.is_dir() else None)
    sync_public_contracts(sdk_dir, args.studio_contract_dir.resolve())
    print(
        f"[OK] Manifest verified: sdk_version={manifest['sdk_version']}, "
        f"abi={manifest['abi_version']}, artifacts={len(manifest['artifacts'])}"
    )

    if args.out_dist is not None:
        zip_path, idx_path = build_sdk_zip_and_index(
            sdk_dir,
            args.out_dist.resolve(),
            manifest,
            changelog=args.changelog,
            base_url=args.base_url,
        )
        print(f"[PKG] ZIP: {zip_path} ({zip_path.stat().st_size / (1024 * 1024):.2f} MB)")
        print(f"[PKG] Index: {idx_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
