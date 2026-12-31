"""Pure-Python runtime SDK manifest loading and validation."""
from __future__ import annotations

import hashlib
import json
import re
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


# ABI v1's published surface remains 352 exports.  This constant is metadata for
# callers that perform the existing count check and does not alter validation
# defaults for older or reduced test manifests.
ABI_V1_EXPORT_COUNT = 352
V060_SDK_VERSION = "0.6.0"
V060_FX_PARAM_KEYS: tuple[str, ...] = (
    "csm_shadow_strength",
    "pbr_strength",
    "aa_mode",
    "aa_strength",
    "shadow_quality",
    "grass_density",
    "volumetric_light",
    "water_reflection",
    "agx_tonemap",
)
V060_TELEMETRY_KEYS: tuple[str, ...] = (
    "csm_active",
    "csm_casters",
    "pbr_stage1_ready",
    "aa_mode",
    "grass_instances",
)

CORE_ARTIFACTS = (
    "bin/mmr_engine.dll", "bin/mmr_boot.tga", "bin/callback",
    "bin/mmr_shader_cook.exe", "sdk/python/mmr_render.py", "sdk/lua/mmr_render.lua",
)

_WINDOWS_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)


@dataclass(frozen=True)
class SdkArtifactEntry:
    path: str
    sha256: str = ""
    size_bytes: int = 0
    signer: str = ""
    timestamped: bool = False


@dataclass(frozen=True)
class SdkExportEntry:
    name: str
    return_type: str = ""
    parameters: tuple[dict[str, Any], ...] = ()
    doc: str = ""


@dataclass(frozen=True)
class RuntimeSdkManifest:
    manifest_path: Path
    schema_version: int
    sdk_version: str
    abi_version: int
    min_studio_abi: int
    generated_at_utc: str
    capabilities: tuple[str, ...] = ()
    artifacts: tuple[SdkArtifactEntry, ...] = ()
    exports: tuple[SdkExportEntry, ...] = ()
    architecture: str = ""
    package_kind: str = ""
    engine_arch: str = "x86"
    u3d_abi_version: int = 0

    @property
    def engine_dll_sha256(self) -> str:
        return next((a.sha256.strip().lower() for a in self.artifacts
                     if a.path.replace("\\", "/").casefold() == "bin/mmr_engine.dll"), "")


@dataclass
class ManifestValidationReport:
    ok: bool
    errors: list[str] = field(default_factory=list)
    manifest: RuntimeSdkManifest | None = None


def _manifest_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"SDK manifest {field_name} must be an integer")
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
        return int(value.strip())
    raise ValueError(f"SDK manifest {field_name} must be an integer")


def _manifest_schema_version(value: Any) -> int:
    if isinstance(value, str) and re.fullmatch(r"[0-9]+\.0+", value.strip()):
        return int(value.split(".", 1)[0])
    return _manifest_int(value, "schema_version")


def load_runtime_sdk_manifest(manifest_path: Path | str) -> RuntimeSdkManifest:
    path = Path(manifest_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("SDK manifest root must be an object")
    raw_artifacts = data.get("artifacts", [])
    raw_exports = data.get("exports", [])
    raw_caps = data.get("capabilities", [])
    if not isinstance(raw_artifacts, list) or not isinstance(raw_exports, list) or not isinstance(raw_caps, list):
        raise ValueError("SDK manifest artifacts/exports/capabilities must be arrays")
    artifacts_list: list[SdkArtifactEntry] = []
    for x in raw_artifacts:
        if not isinstance(x, dict):
            raise ValueError("SDK manifest artifact entry must be an object")
        artifacts_list.append(
            SdkArtifactEntry(
                path=str(x.get("path", "")),
                sha256=str(x.get("sha256", "")),
                size_bytes=_manifest_int(x.get("size_bytes", 0), "artifact size_bytes"),
                signer=str(x.get("signer", "")),
                timestamped=bool(x.get("timestamped", False)),
            )
        )
    exports_list: list[SdkExportEntry] = []
    for x in raw_exports:
        if not isinstance(x, dict):
            raise ValueError("SDK manifest export entry must be an object")
        raw_params = x.get("parameters", x.get("args", []))
        if not isinstance(raw_params, list) or any(not isinstance(p, dict) for p in raw_params):
            raise ValueError("SDK manifest export parameters must be objects")
        exports_list.append(
            SdkExportEntry(
                name=str(x.get("name", "")),
                return_type=str(x.get("return_type", x.get("returns", ""))),
                parameters=tuple(dict(p) for p in raw_params),
                doc=str(x.get("doc", x.get("description", ""))),
            )
        )
    return RuntimeSdkManifest(
        path,
        _manifest_schema_version(data.get("schema_version", 0)),
        str(data.get("sdk_version", "")),
        _manifest_int(data.get("abi_version", 0), "abi_version"),
        _manifest_int(data.get("min_studio_abi", 0), "min_studio_abi"),
        str(data.get("generated_at_utc", "")),
        tuple(str(x) for x in raw_caps),
        tuple(artifacts_list),
        tuple(exports_list),
        str(data.get("architecture", data.get("arch", data.get("renderer_arch", data.get("bitness", ""))))),
        str(data.get("package_kind", data.get("package_type", data.get("renderer", "")))),
        str(data.get("engine_arch", "x86")),
        _manifest_int(data.get("u3d_abi_version", 0), "u3d_abi_version"),
    )


def validate_runtime_sdk_manifest(manifest_path: Path | str, *, expected_abi: int = 1, require_binaries: bool = False, verify_hashes: bool = True) -> ManifestValidationReport:
    try:
        manifest = load_runtime_sdk_manifest(manifest_path)
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        return ManifestValidationReport(False, [f"cannot load manifest: {exc}"])
    errors: list[str] = []
    if manifest.schema_version != 1:
        errors.append("schema_version must be 1")
    if manifest.engine_arch.strip().lower() != "x86":
        errors.append("engine_arch must be x86")
    if manifest.abi_version < expected_abi: errors.append("abi_version is below expected ABI")
    if manifest.min_studio_abi > expected_abi: errors.append("min_studio_abi is above expected ABI")
    if require_binaries and not manifest.artifacts:
        errors.append("manifest declares zero artifacts")
    root = Path(manifest.manifest_path).parent.resolve()
    forbidden = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inl", ".rs", ".pdb", ".lib", ".pfx", ".map", ".obj", ".key", ".pem", ".snk"}
    seen_paths: set[str] = set()
    for artifact in manifest.artifacts:
        if not artifact.path.strip():
            errors.append("artifact path is empty")
            continue
        raw_norm = artifact.path.replace("\\", "/")
        if ":" in raw_norm or raw_norm.startswith("/"):
            errors.append(f"artifact path escapes runtime_sdk: {artifact.path}")
            continue
        rel = Path(raw_norm)
        if rel.is_absolute() or rel.drive or rel.root:
            errors.append(f"artifact path escapes runtime_sdk: {artifact.path}")
            continue
        if any(part in ("", ".", "..") for part in raw_norm.split("/")):
            errors.append(f"unsafe artifact path segment: {artifact.path}")
            continue
        try:
            target = (root / rel).resolve()
        except (OSError, ValueError, RuntimeError):
            errors.append(f"invalid artifact path: {artifact.path}")
            continue
        if target != root and root not in target.parents: errors.append(f"artifact path escapes runtime_sdk: {artifact.path}"); continue
        normalized_path = rel.as_posix().casefold()
        if normalized_path in seen_paths:
            errors.append(f"duplicate artifact path: {artifact.path}")
        seen_paths.add(normalized_path)
        if any(part.endswith(".") or part.endswith(" ") for part in rel.parts):
            errors.append(f"unsafe Windows artifact segment: {artifact.path}")
        for part in rel.parts:
            device_name = part.rstrip(". ").split(".", 1)[0].upper()
            if device_name in _WINDOWS_RESERVED_NAMES:
                errors.append(f"reserved Windows artifact segment: {artifact.path}")
                break
        if any(("." + ext) in forbidden for part in rel.parts for ext in part.rstrip(". ").lower().split(".")[1:]):
            errors.append(f"source artifact extension forbidden: {artifact.path}")
        if target.is_file():
            if verify_hashes:
                expected_sha = artifact.sha256.strip().lower()
                if not re.fullmatch(r"[0-9a-f]{64}", expected_sha):
                    errors.append(f"missing or invalid sha256: {artifact.path}")
                else:
                    try:
                        with target.open("rb") as stream:
                            digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    except OSError as exc:
                        errors.append(f"cannot read artifact for sha256: {artifact.path}: {exc}")
                    else:
                        if digest != expected_sha:
                            errors.append(
                                f"sha256 mismatch: {artifact.path} (expected {expected_sha}, actual {digest})"
                            )
                if artifact.size_bytes <= 0:
                    errors.append(f"invalid artifact size_bytes: {artifact.path}")
                else:
                    try:
                        actual_size = target.stat().st_size
                    except OSError as exc:
                        errors.append(f"cannot stat artifact: {artifact.path}: {exc}")
                    else:
                        if actual_size != artifact.size_bytes:
                            errors.append(
                                f"size mismatch: {artifact.path} (expected {artifact.size_bytes}, actual {actual_size})"
                            )
        elif require_binaries:
            errors.append(f"missing artifact: {artifact.path}")
    return ManifestValidationReport(not errors, errors, manifest)


def read_sdk_summary(sdk_dir: Path | str) -> dict[str, Any]:
    result = dict(ok=False, sdk_version="", abi_version=0, u3d_abi_version=0,
                  engine_arch="x86", artifact_count=0, engine_dll_sha256="",
                  has_binaries=False, errors=[])
    try:
        root = Path(sdk_dir)
        report = validate_runtime_sdk_manifest(root / "abi_manifest.json", require_binaries=True)
        result["errors"] = report.errors
        result["has_binaries"] = all((root / name).is_file() for name in CORE_ARTIFACTS[:4])
        m = report.manifest
        if m:
            result.update(ok=report.ok, sdk_version=m.sdk_version, abi_version=m.abi_version,
                          u3d_abi_version=m.u3d_abi_version, engine_arch=m.engine_arch,
                          artifact_count=len(m.artifacts), engine_dll_sha256=m.engine_dll_sha256)
    except Exception as exc:
        result["errors"].append(str(exc))
    return result


def has_capability(manifest: RuntimeSdkManifest, capability: str) -> bool:
    return capability in manifest.capabilities


def _render_sdk_file(relative: str, tools_dir: Optional[Path]) -> Optional[Path]:
    root = Path(__file__).resolve().parents[2]
    override = os.environ.get("WAR3PY_RUNTIME_SDK_DIR", "").strip()
    roots = [Path(override)] if override else []
    if tools_dir is not None:
        roots.append(Path(tools_dir) / "runtime_sdk")
    roots.extend(base / "runtime_sdk" for base in (
        root.parent, root / "tools", root / "release_app/War3PyStudio_Portable/tools"
    ))
    for base in roots:
        path = base / relative
        if path.is_file():
            return path.resolve()
    return None


def resolve_shader_cook_exe(tools_dir: Optional[Path] = None) -> Optional[Path]:
    return _render_sdk_file("bin/mmr_shader_cook.exe", tools_dir)


def resolve_render_sdk_paths(tools_dir: Optional[Path] = None) -> dict[str, Optional[Path]]:
    return {
        "python": _render_sdk_file("sdk/python/mmr_render.py", tools_dir),
        "lua": _render_sdk_file("sdk/lua/mmr_render.lua", tools_dir),
        "shader_cook": resolve_shader_cook_exe(tools_dir),
        "engine_dll": _render_sdk_file("bin/mmr_engine.dll", tools_dir),
    }
