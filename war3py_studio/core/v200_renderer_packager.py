"""Stage and validate the v2.0 64-bit renderer SDK.

The packager deliberately treats the renderer tree as an untrusted input.  All
source paths are confined to ``renderer_root`` before they are read, and the
manifest records only the deterministic, POSIX-style paths written below
``x64_renderer``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path, PureWindowsPath
from typing import Any


SDK_VERSION = "2.0.0"
MANIFEST_NAME = "x64_sdk_manifest.json"
MAX_STAGED_FILE_BYTES = 128 * 1024 * 1024
REQUIRED_SHADERS: tuple[str, ...] = (
    "clustered_deferred.hlsl",
    "compute_skinning.hlsl",
    "compute_vfx.hlsl",
    "csm_shadow.hlsl",
    "doodad_gbuffer.hlsl",
    "froxel_fog.hlsl",
    "gtao_sscs.hlsl",
    "post_agx_taa.hlsl",
    "terrain_gbuffer.hlsl",
    "unit_gbuffer.hlsl",
    "water_decal.hlsl",
)

# A descriptive alias is useful to callers that prefer the contract wording.
REQUIRED_HLSL_FILES = REQUIRED_SHADERS
EXPECTED_RENDERER_COUNT = 1
EXPECTED_ENGINE_COUNT = 1
EXPECTED_SHADER_COUNT = len(REQUIRED_SHADERS)
EXPECTED_PBR_TEXTURE_COUNT = 57
EXPECTED_GLB_COUNT = 10
EXPECTED_SDK_ARTIFACT_COUNT = (
    EXPECTED_RENDERER_COUNT
    + EXPECTED_ENGINE_COUNT
    + EXPECTED_SHADER_COUNT
    + EXPECTED_PBR_TEXTURE_COUNT
    + EXPECTED_GLB_COUNT
)

# SDKs staged by the previous renderer packager release used one additional
# GLB and PBR texture.  They remain valid inputs while the current contract is
# 10 GLBs and 57 PBR textures.
LEGACY_PBR_TEXTURE_COUNT = 58
LEGACY_GLB_COUNT = 11
LEGACY_SDK_ARTIFACT_COUNT = 82
FULL_SDK_ARTIFACT_COUNTS = frozenset((EXPECTED_SDK_ARTIFACT_COUNT, LEGACY_SDK_ARTIFACT_COUNT))
FULL_PBR_TEXTURE_COUNTS = frozenset((EXPECTED_PBR_TEXTURE_COUNT, LEGACY_PBR_TEXTURE_COUNT))
FULL_GLB_COUNTS = frozenset((EXPECTED_GLB_COUNT, LEGACY_GLB_COUNT))
_TERRAIN_PATH_FIELDS = frozenset(("albedo", "normal", "orm", "height_wetness"))
_SHARED_ENGINE_LOCATION_SDK_BIN = "sdk_bin"


def _has_parent_component(value: str) -> bool:
    return any(part == ".." for part in value.replace("\\", "/").split("/"))


def _reject_parent_components(path: Path, label: str) -> None:
    if _has_parent_component(os.fspath(path)):
        raise ValueError(f"{label} must not contain a '..' path component")


def _normalise_relative(value: str, label: str) -> str:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError(f"{label} must be a non-empty path without NUL bytes")
    raw = value.replace("\\", "/")
    if _has_parent_component(raw):
        raise ValueError(f"{label} must not contain a '..' path component")
    windows_path = PureWindowsPath(raw)
    if raw.startswith("/") or windows_path.is_absolute() or windows_path.drive:
        raise ValueError(f"{label} must be relative")
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if not parts:
        raise ValueError(f"{label} must not be empty")
    return "/".join(parts)


def _confined_path(root: Path, relative: str, label: str) -> Path:
    """Resolve a relative path and reject traversal or symlink escapes."""

    normalised = _normalise_relative(relative, label)
    try:
        root_resolved = root.resolve()
        candidate = (root_resolved / Path(*normalised.split("/"))).resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"{label} cannot be resolved safely") from exc
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(f"{label} escapes its configured root") from exc
    return candidate


def _source_root(renderer_root: Path | str) -> Path:
    root_input = Path(renderer_root).expanduser()
    _reject_parent_components(root_input, "renderer_root")
    root = root_input.resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"renderer_root is not a directory: {root_input}")
    return root


def _destination_root(sdk_dest_root: Path | str) -> Path:
    root_input = Path(sdk_dest_root).expanduser()
    _reject_parent_components(root_input, "sdk_dest_root")
    root = root_input.resolve()
    if root.exists() and not root.is_dir():
        raise NotADirectoryError(f"sdk_dest_root is not a directory: {root_input}")
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_source_dir(root: Path, relative: str) -> Path:
    directory = _confined_path(root, relative, "source directory")
    if not directory.is_dir():
        raise FileNotFoundError(f"required source directory is missing: {relative}")
    return directory


def _safe_source_file(root: Path, relative: str) -> Path:
    source = _confined_path(root, relative, "source file")
    if not source.is_file():
        raise FileNotFoundError(f"required source file is missing: {relative}")
    size = source.stat().st_size
    if size <= 0:
        raise ValueError(f"source file is empty or truncated: {relative}")
    if size > MAX_STAGED_FILE_BYTES:
        raise ValueError(f"source file exceeds the safe staging limit: {relative}")
    return source


def _safe_optional_source_file(source: Path, label: str, allowed_roots: tuple[Path, ...] = ()) -> Path:
    """Validate a fixed, optional runtime binary outside the renderer root."""

    try:
        resolved = source.expanduser().resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"{label} cannot be resolved safely") from exc
    if allowed_roots:
        try:
            if not any(resolved.is_relative_to(root.expanduser().resolve()) for root in allowed_roots):
                raise ValueError(f"{label} escapes its configured source roots")
        except (OSError, RuntimeError) as exc:
            raise ValueError(f"{label} cannot be resolved safely") from exc
    if not resolved.is_file():
        raise FileNotFoundError(f"optional runtime file is missing: {label}")
    size = resolved.stat().st_size
    if size <= 0:
        raise ValueError(f"optional runtime file is empty or truncated: {label}")
    if size > MAX_STAGED_FILE_BYTES:
        raise ValueError(f"optional runtime file exceeds the safe staging limit: {label}")
    return resolved


def _sha256_and_size(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    return digest.hexdigest(), size


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"JSON contains non-finite number {value}")


def _load_json_document(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream, parse_constant=_reject_json_constant)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError) as exc:
        raise ValueError(f"invalid JSON document {path.name}: {exc}") from exc


def _walk_strings(value: Any) -> list[str]:
    found: list[str] = []
    pending: list[Any] = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, str):
            found.append(current)
        elif isinstance(current, dict):
            for key, item in current.items():
                pending.append(key)
                pending.append(item)
        elif isinstance(current, list):
            pending.extend(current)
    return found


def _validate_asset_override(path: Path) -> None:
    document = _load_json_document(path)
    if not isinstance(document, dict):
        raise ValueError("asset_override.json root must be an object")
    version = document.get("version", document.get("schema_version"))
    if version != 2:
        raise ValueError("asset_override.json must declare version 2")
    for value in _walk_strings(document):
        if "\x00" in value or _has_parent_component(value):
            raise ValueError("asset_override.json contains an unsafe path")


def _validate_pbr_manifest(path: Path) -> None:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise ValueError(f"pbr_pack_manifest.json cannot be read: {exc}") from exc
    if size <= 0 or size > MAX_STAGED_FILE_BYTES:
        raise ValueError("pbr_pack_manifest.json is outside the safe size range")
    document = _load_json_document(path)
    if not isinstance(document, dict):
        raise ValueError("pbr_pack_manifest.json root must be an object")


def _find_sibling_sdk_engine(destination_root: Path) -> tuple[Path, str, int] | None:
    """Return canonical ``<sdk_root>/bin/mmr_engine.dll`` metadata when present."""

    bin_dir = destination_root / "bin"
    candidate = bin_dir / "mmr_engine.dll"
    if bin_dir.is_symlink() or candidate.is_symlink():
        return None
    try:
        resolved = _confined_path(destination_root, "bin/mmr_engine.dll", "sibling SDK engine")
    except ValueError:
        return None
    if not resolved.is_file():
        return None
    try:
        size = resolved.stat().st_size
        if size <= 0 or size > MAX_STAGED_FILE_BYTES:
            return None
        digest, actual_size = _sha256_and_size(resolved)
    except OSError:
        return None
    if actual_size <= 0 or actual_size > MAX_STAGED_FILE_BYTES:
        return None
    return resolved, digest, actual_size


def _rewrite_override_terrain_paths(value: Any, rewrites: dict[str, str]) -> Any:
    if isinstance(value, dict):
        rewritten: dict[str, Any] = {}
        for key, item in value.items():
            if key in _TERRAIN_PATH_FIELDS and isinstance(item, str):
                normalized = item.replace("\\", "/")
                rewritten[key] = rewrites.get(normalized, item)
            else:
                rewritten[key] = _rewrite_override_terrain_paths(item, rewrites)
        return rewritten
    if isinstance(value, list):
        return [_rewrite_override_terrain_paths(item, rewrites) for item in value]
    return value


def _build_copy_plan(
    renderer_root: Path,
    include_pbr_pack: bool,
    include_glb_pack: bool,
    *,
    destination_root: Path | None = None,
    deduplicate_sdk: bool = True,
) -> tuple[list[tuple[Path, str]], dict[str, Any] | None, dict[str, str]]:
    plan: dict[str, Path] = {}
    shared_engine: dict[str, Any] | None = None
    override_path_rewrites: dict[str, str] = {}

    def add(source: Path, relative: str) -> None:
        normalised = _normalise_relative(relative, "staged file")
        if normalised in plan:
            if plan[normalised] == source:
                return
            raise ValueError(f"duplicate staged path: {normalised}")
        plan[normalised] = source

    executable = renderer_root / "out" / "mmr_renderer_64.exe"
    if executable.exists() or executable.is_symlink():
        add(_safe_source_file(renderer_root, "out/mmr_renderer_64.exe"), "mmr_renderer_64.exe")

    engine_source: Path | None = None
    engine_candidates = (
        renderer_root / "out" / "mmr_engine.dll",
        renderer_root / "mmr_engine.dll",
        renderer_root.parent / "engine_runtime" / "build-x86" / "mmr_engine.dll",
        renderer_root.parent / "engine_runtime" / "build-x64" / "mmr_engine.dll",
    )
    for candidate in engine_candidates:
        if candidate.exists() or candidate.is_symlink():
            try:
                engine_source = _safe_optional_source_file(
                    candidate,
                    "mmr_engine.dll",
                    (renderer_root, renderer_root.parent / "engine_runtime"),
                )
            except FileNotFoundError:
                continue
            break

    sibling_engine = (
        _find_sibling_sdk_engine(destination_root)
        if deduplicate_sdk and destination_root is not None
        else None
    )
    if engine_source is not None:
        if sibling_engine is not None:
            source_digest, source_size = _sha256_and_size(engine_source)
            if source_digest == sibling_engine[1] and source_size == sibling_engine[2]:
                shared_engine = {
                    "location": _SHARED_ENGINE_LOCATION_SDK_BIN,
                    "sha256": sibling_engine[1],
                    "size_bytes": sibling_engine[2],
                }
            else:
                add(engine_source, "mmr_engine.dll")
        else:
            add(engine_source, "mmr_engine.dll")
    elif sibling_engine is not None:
        shared_engine = {
            "location": _SHARED_ENGINE_LOCATION_SDK_BIN,
            "sha256": sibling_engine[1],
            "size_bytes": sibling_engine[2],
        }

    shader_dir = _safe_source_dir(renderer_root, "shaders")
    for shader_name in REQUIRED_SHADERS:
        add(_safe_source_file(renderer_root, f"shaders/{shader_name}"), f"shaders/{shader_name}")

    pbr_png_by_hash: dict[str, list[str]] = {}
    need_pbr_hash_index = False
    if include_pbr_pack and include_glb_pack and deduplicate_sdk:
        terrain_probe = renderer_root / "assets" / "glb_pack" / "w27_pbr_terrain"
        need_pbr_hash_index = terrain_probe.is_dir() and not terrain_probe.is_symlink()

    if include_pbr_pack:
        pbr_dir = _safe_source_dir(renderer_root, "assets/pbr_pack")
        pbr_manifest = _safe_source_file(renderer_root, "assets/pbr_pack/pbr_pack_manifest.json")
        _validate_pbr_manifest(pbr_manifest)
        add(pbr_manifest, "assets/pbr_pack/pbr_pack_manifest.json")
        pbr_count = 0
        for candidate in sorted(pbr_dir.iterdir(), key=lambda item: item.name):
            if candidate.suffix.lower() == ".png":
                relative = f"assets/pbr_pack/{candidate.name}"
                source_file = _safe_source_file(renderer_root, relative)
                add(source_file, relative)
                if need_pbr_hash_index:
                    digest, _ = _sha256_and_size(source_file)
                    pbr_png_by_hash.setdefault(digest, []).append(candidate.name)
                pbr_count += 1
        if pbr_count == 0:
            raise FileNotFoundError("assets/pbr_pack contains no PNG assets")

    if include_glb_pack:
        glb_dir = _safe_source_dir(renderer_root, "assets/glb_pack")
        override = _safe_source_file(renderer_root, "assets/glb_pack/asset_override.json")
        _validate_asset_override(override)
        add(override, "assets/glb_pack/asset_override.json")
        glb_count = 0
        for candidate in sorted(glb_dir.iterdir(), key=lambda item: item.name):
            if candidate.suffix.lower() == ".glb":
                relative = f"assets/glb_pack/{candidate.name}"
                add(_safe_source_file(renderer_root, relative), relative)
                glb_count += 1
        terrain_sub = glb_dir / "w27_pbr_terrain"
        if terrain_sub.is_dir() and not terrain_sub.is_symlink():
            for candidate in sorted(terrain_sub.iterdir(), key=lambda item: item.name):
                if candidate.is_file() and candidate.suffix.lower() == ".png":
                    relative = f"assets/glb_pack/w27_pbr_terrain/{candidate.name}"
                    source_file = _safe_source_file(renderer_root, relative)
                    if pbr_png_by_hash:
                        digest, _ = _sha256_and_size(source_file)
                        matches = pbr_png_by_hash.get(digest)
                        if matches:
                            canonical = candidate.name if candidate.name in matches else matches[0]
                            override_path_rewrites[f"w27_pbr_terrain/{candidate.name}"] = (
                                f"pbr_pack/{canonical}"
                            )
                            continue
                    add(source_file, relative)
        if glb_count == 0:
            raise FileNotFoundError("assets/glb_pack contains no GLB assets")

    return (
        [(plan[relative], relative) for relative in sorted(plan)],
        shared_engine,
        override_path_rewrites,
    )


def _clean_sdk_directory(sdk_x64_dir: Path) -> None:
    if sdk_x64_dir.exists() or sdk_x64_dir.is_symlink():
        if sdk_x64_dir.is_symlink() or not sdk_x64_dir.is_dir():
            raise ValueError(f"SDK destination is not a normal directory: {sdk_x64_dir}")
    sdk_x64_dir.mkdir(parents=True, exist_ok=True)
    for target in sdk_x64_dir.iterdir():
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        elif target.exists() or target.is_symlink():
            target.unlink()


def _atomic_write_manifest(path: Path, document: dict[str, Any]) -> None:
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = Path(stream.name)
            json.dump(document, stream, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except Exception:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def stage_x64_renderer_sdk(
    renderer_root: Path,
    sdk_dest_root: Path,
    include_pbr_pack: bool = True,
    include_glb_pack: bool = True,
    *,
    deduplicate_sdk: bool = True,
) -> dict[str, Any]:
    """Copy the v2.0 renderer inputs and write an integrity manifest.

    The optional executable is included only when ``out/mmr_renderer_64.exe``
    exists.  Shader and enabled asset-pack inputs are required and must be
    non-empty regular files after symlink resolution.  When
    ``deduplicate_sdk`` is enabled (the default), identical copies of
    ``../bin/mmr_engine.dll`` and ``assets/glb_pack/w27_pbr_terrain/*.png``
    that already exist in ``assets/pbr_pack/`` are omitted instead of stored
    multiple times.
    """

    source_root = _source_root(renderer_root)
    destination_root = _destination_root(sdk_dest_root)
    plan, shared_engine, override_path_rewrites = _build_copy_plan(
        source_root,
        include_pbr_pack,
        include_glb_pack,
        destination_root=destination_root,
        deduplicate_sdk=deduplicate_sdk,
    )
    final_sdk_dir = destination_root / "x64_renderer"
    if final_sdk_dir.is_symlink() or (final_sdk_dir.exists() and not final_sdk_dir.is_dir()):
        raise ValueError(f"SDK destination is not a normal directory: {final_sdk_dir}")
    transaction_root = Path(tempfile.mkdtemp(prefix=".x64_renderer_stage.", dir=destination_root))
    sdk_x64_dir = transaction_root / "x64_renderer"
    sdk_x64_dir.mkdir()

    entries: list[dict[str, Any]] = []
    try:
        for source, relative in plan:
            destination = _confined_path(sdk_x64_dir, relative, "SDK destination file")
            destination.parent.mkdir(parents=True, exist_ok=True)
            if relative == "assets/glb_pack/asset_override.json" and override_path_rewrites:
                rewritten_doc = _rewrite_override_terrain_paths(
                    _load_json_document(source),
                    override_path_rewrites,
                )
                with destination.open("w", encoding="utf-8", newline="\n") as stream:
                    json.dump(rewritten_doc, stream, ensure_ascii=False, indent=2, allow_nan=False)
                    stream.write("\n")
                _validate_asset_override(destination)
            else:
                shutil.copyfile(source, destination)
            digest, size = _sha256_and_size(destination)
            if size <= 0 or size > MAX_STAGED_FILE_BYTES:
                raise ValueError(f"copied file is outside the safe size range: {relative}")
            entries.append({"path": relative, "sha256": digest, "size_bytes": size})

        total_bytes = sum(int(entry["size_bytes"]) for entry in entries)
        renderer_count = sum(entry["path"] == "mmr_renderer_64.exe" for entry in entries)
        engine_count = sum(entry["path"] == "mmr_engine.dll" for entry in entries) + (
            1 if shared_engine is not None else 0
        )
        shader_count = sum(entry["path"].startswith("shaders/") for entry in entries)
        pbr_texture_count = sum(
            entry["path"].startswith("assets/pbr_pack/") and entry["path"].lower().endswith(".png")
            for entry in entries
        )
        glb_asset_count = sum(
            entry["path"].startswith("assets/glb_pack/") and entry["path"].lower().endswith(".glb")
            for entry in entries
        )
        artifact_count = renderer_count + engine_count + shader_count + pbr_texture_count + glb_asset_count
        components_doc: dict[str, Any] = {
            "renderer": renderer_count == EXPECTED_RENDERER_COUNT,
            "engine": engine_count == EXPECTED_ENGINE_COUNT,
            "shaders": shader_count,
            "pbr_pack": bool(include_pbr_pack),
            "glb_pack": bool(include_glb_pack),
            "pbr_texture_count": pbr_texture_count,
            "glb_asset_count": glb_asset_count,
            "artifact_count": artifact_count,
        }
        manifest_document: dict[str, Any] = {
            "version": SDK_VERSION,
            "file_count": len(entries),
            "total_bytes": total_bytes,
            "artifact_count": artifact_count,
            "components": components_doc,
            "files": entries,
        }
        if shared_engine is not None:
            components_doc["engine_shared_with_sdk_bin"] = True
            manifest_document["shared_engine"] = dict(shared_engine)
        manifest_path = sdk_x64_dir / MANIFEST_NAME
        _atomic_write_manifest(manifest_path, manifest_document)
        backup_dir = transaction_root / "previous_x64_renderer"
        if final_sdk_dir.exists():
            shutil.move(str(final_sdk_dir), str(backup_dir))
        try:
            shutil.move(str(sdk_x64_dir), str(final_sdk_dir))
        except Exception:
            if final_sdk_dir.exists():
                shutil.rmtree(final_sdk_dir, ignore_errors=True)
            if backup_dir.exists():
                shutil.move(str(backup_dir), str(final_sdk_dir))
            raise
        manifest_path = final_sdk_dir / MANIFEST_NAME
    except Exception:
        raise
    finally:
        shutil.rmtree(transaction_root, ignore_errors=True)
    return {
        "ok": True,
        "version": SDK_VERSION,
        "sdk_root": str(final_sdk_dir),
        "sdk_x64_dir": str(final_sdk_dir),
        "manifest": str(manifest_path),
        "manifest_path": str(manifest_path),
        "file_count": len(entries),
        "total_bytes": total_bytes,
        "shader_count": shader_count,
        "engine_count": engine_count,
        "shared_engine": shared_engine is not None,
        "deduplicated_terrain_textures": len(override_path_rewrites),
        "renderer_count": renderer_count,
        "pbr_file_count": pbr_texture_count,
        "glb_file_count": glb_asset_count,
        "pbr_texture_count": pbr_texture_count,
        "glb_asset_count": glb_asset_count,
        "artifact_count": artifact_count,
        "files": [entry["path"] for entry in entries],
    }


def _verify_entries(document: Any) -> tuple[list[tuple[str, str, int | None]], set[str]]:
    if not isinstance(document, dict):
        raise ValueError("SDK manifest root must be an object")
    raw_files = document.get("files")
    if isinstance(raw_files, list):
        candidates = raw_files
    elif isinstance(raw_files, dict):
        candidates = [{"path": path, **(value if isinstance(value, dict) else {"sha256": value})} for path, value in raw_files.items()]
    else:
        raise ValueError("SDK manifest files must be an array or object")

    entries: list[tuple[str, str, int | None]] = []
    seen: set[str] = set()
    for raw_entry in candidates:
        if not isinstance(raw_entry, dict):
            raise ValueError("SDK manifest file entry must be an object")
        raw_path = raw_entry.get("path")
        relative = _normalise_relative(raw_path, "manifest file path")
        if relative in seen:
            raise ValueError(f"duplicate manifest file path: {relative}")
        seen.add(relative)
        digest = raw_entry.get("sha256", raw_entry.get("hash"))
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(character not in "0123456789abcdefABCDEF" for character in digest)
        ):
            raise ValueError(f"invalid SHA256 for manifest file: {relative}")
        declared_size = raw_entry.get("size_bytes", raw_entry.get("size"))
        if declared_size is not None and (isinstance(declared_size, bool) or not isinstance(declared_size, int) or declared_size < 0):
            raise ValueError(f"invalid size for manifest file: {relative}")
        entries.append((relative, digest.lower(), declared_size))
    return entries, seen


def _add_unique(values: set[str], value: str) -> None:
    values.add(value)


def _verify_failure_report(
    missing: list[str] | None = None,
    corrupted: list[str] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "ok": False,
        "missing": sorted(missing or []),
        "corrupted": sorted(corrupted or []),
        "shader_count": 0,
        "engine_count": 0,
        "renderer_count": 0,
        "pbr_file_count": 0,
        "glb_file_count": 0,
        "pbr_texture_count": 0,
        "glb_asset_count": 0,
        "artifact_count": 0,
        "total_bytes": 0,
        "warnings": sorted(warnings or []),
    }


def verify_x64_renderer_sdk(
    sdk_x64_dir: Path,
    *,
    require_full_sdk: bool | None = None,
) -> dict[str, Any]:
    """Verify hashes and v2.0 assets, with optional validation of a complete SDK.

    ``require_full_sdk=None`` enables the complete-SDK contract automatically
    for manifests produced by this packager when they identify a complete SDK.
    A caller can pass ``True`` to require it for legacy manifests as well,
    while ``False`` retains the permissive verification used by optional-pack
    stages.
    """

    missing: set[str] = set()
    corrupted: set[str] = set()
    root_input = Path(sdk_x64_dir).expanduser()
    try:
        _reject_parent_components(root_input, "sdk_x64_dir")
    except ValueError:
        return _verify_failure_report(corrupted=[str(root_input)])
    root = root_input.resolve()
    shader_count = 0
    valid_shader_count = 0
    engine_count = 0
    renderer_count = 0
    present_pbr_count = 0
    present_glb_count = 0
    total_bytes = 0
    valid_paths: set[str] = set()
    try:
        manifest_path = _confined_path(root, MANIFEST_NAME, "SDK manifest path")
    except ValueError:
        return _verify_failure_report(corrupted=[MANIFEST_NAME])
    if not manifest_path.is_file():
        _add_unique(missing, MANIFEST_NAME)
        return _verify_failure_report(missing=sorted(missing))

    document: Any = None
    try:
        document = _load_json_document(manifest_path)
        if not isinstance(document, dict) or document.get("version") != SDK_VERSION:
            raise ValueError("manifest version is not 2.0.0")
        entries, manifest_paths = _verify_entries(document)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return _verify_failure_report(corrupted=[MANIFEST_NAME])

    components = document.get("components", {}) if isinstance(document, dict) else {}
    glb_pack_required = components.get("glb_pack", True) if isinstance(components, dict) else True
    pbr_pack_required = components.get("pbr_pack", True) if isinstance(components, dict) else True
    if not isinstance(glb_pack_required, bool):
        _add_unique(corrupted, MANIFEST_NAME)
        glb_pack_required = True
    if not isinstance(pbr_pack_required, bool):
        _add_unique(corrupted, MANIFEST_NAME)
        pbr_pack_required = True

    declared_total = 0
    for relative, expected_digest, declared_size in entries:
        if declared_size is not None:
            declared_total += declared_size
        try:
            target = _confined_path(root, relative, "manifest file path")
        except ValueError:
            _add_unique(corrupted, relative)
            continue
        if not target.is_file():
            _add_unique(missing, relative)
            continue
        is_pbr_asset = relative.startswith("assets/pbr_pack/") and relative.lower().endswith(".png")
        is_glb_asset = relative.startswith("assets/glb_pack/") and relative.lower().endswith(".glb")
        if is_pbr_asset:
            present_pbr_count += 1
        if is_glb_asset:
            present_glb_count += 1
        try:
            declared_actual_size = target.stat().st_size
            if declared_actual_size <= 0 or declared_actual_size > MAX_STAGED_FILE_BYTES:
                _add_unique(corrupted, relative)
                continue
            actual_digest, actual_size = _sha256_and_size(target)
        except (OSError, ValueError):
            _add_unique(corrupted, relative)
            continue
        entry_valid = not (
            actual_size <= 0
            or actual_size > MAX_STAGED_FILE_BYTES
            or actual_digest != expected_digest
            or (declared_size is not None and actual_size != declared_size)
        )
        if not entry_valid:
            _add_unique(corrupted, relative)
        else:
            valid_paths.add(relative)
        if entry_valid and relative == "mmr_engine.dll":
            engine_count = 1
        if entry_valid and relative == "mmr_renderer_64.exe":
            renderer_count = 1
        total_bytes += actual_size
        if declared_size is None:
            declared_total += actual_size

    if entries:
        declared_file_count = document.get("file_count")
        declared_total_bytes = document.get("total_bytes")
        if (
            isinstance(declared_file_count, bool)
            or not isinstance(declared_file_count, int)
            or isinstance(declared_total_bytes, bool)
            or not isinstance(declared_total_bytes, int)
            or declared_file_count != len(entries)
            or declared_total_bytes != declared_total
        ):
            _add_unique(corrupted, MANIFEST_NAME)
    elif manifest_path.is_file() and MANIFEST_NAME not in corrupted:
        _add_unique(corrupted, MANIFEST_NAME)

    for shader_name in REQUIRED_SHADERS:
        relative = f"shaders/{shader_name}"
        try:
            target = _confined_path(root, relative, "required shader path")
        except ValueError:
            _add_unique(corrupted, relative)
            continue
        if not target.is_file():
            _add_unique(missing, relative)
            continue
        try:
            size = target.stat().st_size
        except OSError:
            _add_unique(corrupted, relative)
            continue
        if size <= 0 or size > MAX_STAGED_FILE_BYTES:
            _add_unique(corrupted, relative)
        else:
            shader_count += 1
            if relative in valid_paths:
                valid_shader_count += 1
        if relative not in manifest_paths:
            _add_unique(corrupted, relative)

    if glb_pack_required:
        override_relative = "assets/glb_pack/asset_override.json"
        try:
            override = _confined_path(root, override_relative, "asset override path")
        except ValueError:
            override = None
            _add_unique(corrupted, override_relative)
        if override is not None:
            if not override.is_file():
                _add_unique(missing, override_relative)
            else:
                try:
                    if override.stat().st_size <= 0 or override.stat().st_size > MAX_STAGED_FILE_BYTES:
                        raise ValueError("asset override is outside the safe size range")
                    _validate_asset_override(override)
                except (OSError, ValueError):
                    _add_unique(corrupted, override_relative)
            if override_relative not in manifest_paths:
                _add_unique(corrupted, override_relative)

    if pbr_pack_required:
        pbr_manifest_relative = "assets/pbr_pack/pbr_pack_manifest.json"
        if pbr_manifest_relative not in manifest_paths:
            _add_unique(corrupted, pbr_manifest_relative)
        else:
            try:
                pbr_manifest = _confined_path(root, pbr_manifest_relative, "PBR manifest path")
                if not pbr_manifest.is_file():
                    _add_unique(missing, pbr_manifest_relative)
                else:
                    _validate_pbr_manifest(pbr_manifest)
            except (OSError, ValueError):
                _add_unique(corrupted, pbr_manifest_relative)

    if glb_pack_required and not any(
        path.startswith("assets/glb_pack/") and path.lower().endswith(".glb")
        for path in manifest_paths
    ):
        _add_unique(corrupted, "assets/glb_pack")
    if pbr_pack_required and not any(
        path.startswith("assets/pbr_pack/") and path.lower().endswith(".png")
        for path in manifest_paths
    ):
        _add_unique(corrupted, "assets/pbr_pack")

    shared_engine_valid = False
    raw_shared_engine = document.get("shared_engine") if isinstance(document, dict) else None
    if raw_shared_engine is not None:
        if (
            not isinstance(raw_shared_engine, dict)
            or raw_shared_engine.get("location") != _SHARED_ENGINE_LOCATION_SDK_BIN
            or "mmr_engine.dll" in manifest_paths
        ):
            _add_unique(corrupted, MANIFEST_NAME)
        else:
            expected_shared_digest = raw_shared_engine.get("sha256")
            expected_shared_size = raw_shared_engine.get("size_bytes")
            if (
                not isinstance(expected_shared_digest, str)
                or len(expected_shared_digest) != 64
                or any(ch not in "0123456789abcdefABCDEF" for ch in expected_shared_digest)
                or isinstance(expected_shared_size, bool)
                or not isinstance(expected_shared_size, int)
                or expected_shared_size <= 0
                or expected_shared_size > MAX_STAGED_FILE_BYTES
            ):
                _add_unique(corrupted, MANIFEST_NAME)
            else:
                shared_engine_valid = True
                sibling_bin_dir = root.parent / "bin"
                sibling_engine = sibling_bin_dir / "mmr_engine.dll"
                if sibling_bin_dir.is_symlink() or sibling_engine.is_symlink():
                    _add_unique(corrupted, "mmr_engine.dll")
                elif not sibling_engine.is_file():
                    _add_unique(missing, "mmr_engine.dll")
                else:
                    try:
                        resolved_sibling = _confined_path(
                            root.parent, "bin/mmr_engine.dll", "shared SDK engine"
                        )
                        actual_digest, actual_size = _sha256_and_size(resolved_sibling)
                    except (OSError, ValueError):
                        _add_unique(corrupted, "mmr_engine.dll")
                    else:
                        if (
                            actual_size != expected_shared_size
                            or actual_digest != expected_shared_digest.lower()
                        ):
                            _add_unique(corrupted, "mmr_engine.dll")
                        else:
                            engine_count = 1

    pbr_texture_count = sum(
        path.startswith("assets/pbr_pack/") and path.lower().endswith(".png")
        for path in valid_paths
    )
    glb_asset_count = sum(
        path.startswith("assets/glb_pack/") and path.lower().endswith(".glb")
        for path in valid_paths
    )
    manifest_artifact_count = (
        sum(path == "mmr_renderer_64.exe" for path in manifest_paths)
        + sum(path == "mmr_engine.dll" for path in manifest_paths)
        + (1 if shared_engine_valid else 0)
        + sum(path.startswith("shaders/") for path in manifest_paths)
        + sum(path.startswith("assets/pbr_pack/") and path.lower().endswith(".png") for path in manifest_paths)
        + sum(path.startswith("assets/glb_pack/") and path.lower().endswith(".glb") for path in manifest_paths)
    )
    if require_full_sdk is None:
        require_full_sdk = bool(
            isinstance(document, dict)
            and (
                document.get("artifact_count") in FULL_SDK_ARTIFACT_COUNTS
                or manifest_artifact_count in FULL_SDK_ARTIFACT_COUNTS
            )
        )
    elif not isinstance(require_full_sdk, bool):
        raise TypeError("require_full_sdk must be a boolean or None")

    if require_full_sdk:
        for relative, count, expected in (
            ("mmr_renderer_64.exe", renderer_count, EXPECTED_RENDERER_COUNT),
            ("mmr_engine.dll", engine_count, EXPECTED_ENGINE_COUNT),
        ):
            if count != expected:
                if relative == "mmr_engine.dll" and shared_engine_valid:
                    if relative not in missing and relative not in corrupted:
                        _add_unique(missing, relative)
                elif relative not in manifest_paths:
                    _add_unique(missing, relative)
                else:
                    try:
                        target = _confined_path(root, relative, "required runtime path")
                    except ValueError:
                        target = None
                    if target is None or not target.is_file():
                        _add_unique(missing, relative)
                    else:
                        _add_unique(corrupted, relative)
        for relative, present_count, valid_count, pack_required, expected_count, allowed_counts in (
            (
                "assets/pbr_pack",
                present_pbr_count,
                pbr_texture_count,
                pbr_pack_required,
                EXPECTED_PBR_TEXTURE_COUNT,
                FULL_PBR_TEXTURE_COUNTS,
            ),
            (
                "assets/glb_pack",
                present_glb_count,
                glb_asset_count,
                glb_pack_required,
                EXPECTED_GLB_COUNT,
                FULL_GLB_COUNTS,
            ),
        ):
            try:
                pack_dir = _confined_path(root, relative, "required asset directory")
            except ValueError:
                pack_dir = None
            if (
                not pack_required
                or pack_dir is None
                or not pack_dir.is_dir()
                or present_count < expected_count
            ):
                _add_unique(missing, relative)
            elif valid_count < expected_count:
                # Existing files with a bad hash are reported by their
                # manifest paths above.  Do not turn that corruption into a
                # misleading aggregate "missing directory" error.
                pass
            elif present_count not in allowed_counts and present_count > expected_count:
                _add_unique(corrupted, relative)
        artifact_count = (
            renderer_count
            + engine_count
            + valid_shader_count
            + pbr_texture_count
            + glb_asset_count
        )
    else:
        artifact_count = (
            renderer_count
            + engine_count
            + valid_shader_count
            + pbr_texture_count
            + glb_asset_count
        )

    return {
        "ok": not missing and not corrupted,
        "missing": sorted(missing),
        "corrupted": sorted(corrupted),
        "shader_count": shader_count,
        "engine_count": engine_count,
        "renderer_count": renderer_count,
        "pbr_file_count": pbr_texture_count,
        "glb_file_count": glb_asset_count,
        "pbr_texture_count": pbr_texture_count,
        "glb_asset_count": glb_asset_count,
        "artifact_count": artifact_count,
        "total_bytes": total_bytes,
        "warnings": [],
    }


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage or verify the v2.0 x64 renderer SDK")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--stage", nargs=2, metavar=("RENDERER_ROOT", "SDK_DEST_ROOT"))
    actions.add_argument("--verify", metavar="SDK_X64_DIR")
    parser.add_argument("--no-pbr-pack", action="store_true", help="omit assets/pbr_pack")
    parser.add_argument("--no-glb-pack", action="store_true", help="omit assets/glb_pack")
    parser.add_argument(
        "--no-deduplicate",
        action="store_true",
        help="keep duplicate mmr_engine.dll and w27_pbr_terrain copies instead of deduplicating",
    )
    parser.add_argument("--require-full-sdk", action="store_true", help="require the complete 82-artifact SDK")
    args = parser.parse_args(argv)
    try:
        if args.stage is not None:
            result = stage_x64_renderer_sdk(
                Path(args.stage[0]),
                Path(args.stage[1]),
                include_pbr_pack=not args.no_pbr_pack,
                include_glb_pack=not args.no_glb_pack,
                deduplicate_sdk=not args.no_deduplicate,
            )
            exit_code = 0
        else:
            result = verify_x64_renderer_sdk(
                Path(args.verify),
                require_full_sdk=True if args.require_full_sdk else None,
            )
            exit_code = 0 if result["ok"] else 1
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, sort_keys=True))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(_main())
