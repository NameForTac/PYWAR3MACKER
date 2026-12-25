"""Pure-Python runtime SDK manifest loading and validation."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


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


@dataclass
class ManifestValidationReport:
    ok: bool
    errors: list[str] = field(default_factory=list)
    manifest: RuntimeSdkManifest | None = None


def load_runtime_sdk_manifest(manifest_path: Path | str) -> RuntimeSdkManifest:
    path = Path(manifest_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("SDK manifest root must be an object")
    artifacts = tuple(SdkArtifactEntry(path=str(x.get("path", "")), sha256=str(x.get("sha256", "")), size_bytes=int(x.get("size_bytes", 0)), signer=str(x.get("signer", "")), timestamped=bool(x.get("timestamped", False))) for x in data.get("artifacts", []))
    exports = tuple(SdkExportEntry(name=str(x.get("name", "")), return_type=str(x.get("return_type", x.get("returns", ""))), parameters=tuple(dict(p) for p in x.get("parameters", x.get("args", []))), doc=str(x.get("doc", x.get("description", "")))) for x in data.get("exports", []))
    return RuntimeSdkManifest(path, int(data.get("schema_version", 0)), str(data.get("sdk_version", "")), int(data.get("abi_version", 0)), int(data.get("min_studio_abi", 0)), str(data.get("generated_at_utc", "")), tuple(str(x) for x in data.get("capabilities", [])), artifacts, exports)


def validate_runtime_sdk_manifest(manifest_path: Path | str, *, expected_abi: int = 1, require_binaries: bool = False, verify_hashes: bool = True) -> ManifestValidationReport:
    try:
        manifest = load_runtime_sdk_manifest(manifest_path)
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return ManifestValidationReport(False, [f"cannot load manifest: {exc}"])
    errors: list[str] = []
    if manifest.schema_version != 1: errors.append("schema_version must be 1")
    if manifest.abi_version < expected_abi: errors.append("abi_version is below expected ABI")
    if manifest.min_studio_abi > expected_abi: errors.append("min_studio_abi is above expected ABI")
    root = Path(manifest.manifest_path).parent.resolve()
    forbidden = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inl", ".rs", ".pdb", ".lib", ".pfx", ".map", ".obj", ".key", ".pem", ".snk"}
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
        try: target = (root / rel).resolve()
        except OSError: errors.append(f"invalid artifact path: {artifact.path}"); continue
        if target != root and root not in target.parents: errors.append(f"artifact path escapes runtime_sdk: {artifact.path}"); continue
        if any(part.endswith(".") or part.endswith(" ") for part in rel.parts):
            errors.append(f"unsafe Windows artifact segment: {artifact.path}")
        if any(("." + ext) in forbidden for part in rel.parts for ext in part.rstrip(". ").lower().split(".")[1:]):
            errors.append(f"source artifact extension forbidden: {artifact.path}")
        if target.is_file():
            if verify_hashes:
                with target.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if artifact.sha256 and digest.lower() != artifact.sha256.lower(): errors.append(f"sha256 mismatch: {artifact.path}")
                if artifact.size_bytes and target.stat().st_size != artifact.size_bytes: errors.append(f"size mismatch: {artifact.path}")
        elif require_binaries: errors.append(f"missing artifact: {artifact.path}")
    return ManifestValidationReport(not errors, errors, manifest)


def has_capability(manifest: RuntimeSdkManifest, capability: str) -> bool:
    return capability in manifest.capabilities
