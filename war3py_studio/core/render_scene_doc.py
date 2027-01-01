"""Headless scene editing, offline shader cooking and MMRS02 reflection."""
from __future__ import annotations

import json
import math
import os
import re
import struct
import subprocess
import tempfile
import time
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from .runtime_sdk_manifest import resolve_shader_cook_exe

INDICATOR_SHAPES = ("circle", "ring", "cone", "line", "arrow", "rect", "self_aoe", "dash_end", "point_pair", "cross")
TELEGRAPH_SHAPES = ("ring", "cone", "line", "arrow", "rect")
UNIT_SHADER_FX_MODES = ("none", "hit_flash", "frost", "petrify", "dissolve", "rim_glow", "sheen")
WEATHER_MODES = ("none", "rain", "snow", "ash")
TONE_MAPPERS = ("d4_neutral", "agx", "aces")
_LEGACY_SWITCHES = ("forward_plus_enabled", "depth_decals_enabled",
                   "froxel_fog_enabled", "gpu_particles_enabled", "grass_enabled", "ssr_enabled",
                   "local_shadow_enabled", "footprint_decals")
VOLUME_SWITCHES = _LEGACY_SWITCHES + ("fsr_enabled",)
P6_FIELDS = ("render_scale", "fsr_enabled")
VOLUME_ENUMS = ("tone_mapper", "lut_preset", "aa_mode", "reverb_preset") + VOLUME_SWITCHES
# Default, minimum, maximum. Missing overrides must inherit from lower volumes.
P5_FIELDS = {
    "cloud_shadow_strength": (.32, 0., 1.),
    "cloud_shadow_scale": (.00055, .0001, .003),
    "cloud_shadow_speed": (.025, 0., .25),
    "ssgi_strength": (.38, 0., 1.5),
    "water_caustics_strength": (.55, 0., 1.5),
    "water_ripple_strength": (.75, 0., 2.),
    "distortion_strength": (1., 0., 2.5),
}
REVERB_PRESETS = ("none", "open_field", "cathedral", "cavern", "forest")

VOLUME_FIELDS = {
    "temperature": (0., -1., 1.), "tone_mapper": (0., 0., 2.),
    "lut_preset": (0., 0., 4.), "lut_strength": (0., 0., 1.),
    "cas_sharpness": (.32, 0., 1.), "radial_blur": (0., 0., 1.),
    "csm_shadow_strength": (1., 0., 1.), "aa_mode": (3., 0., 3.),
    "volumetric_fog_strength": (.35, 0., 2.),
    "volumetric_fog_density": (1., 0., 5.),
    "volumetric_fog_anisotropy": (.62, -.8, .95),
    "volumetric_fog_height_falloff": (.0022, .0001, .05),
    "volumetric_fog_scatter_gain": (1., 0., 4.),
    "grass_density": (.75, 0., 1.), "grass_wind_strength": (1., 0., 3.),
    "grass_blade_height": (1., .35, 2.2), "ssr_strength": (.75, 0., 2.),
    "local_shadow_strength": (.85, 0., 1.), "sscs_strength": (.62, 0., 1.),
    "rain_puddle_strength": (0., 0., 1.), "snow_cover_strength": (0., 0., 1.),
    "reverb_preset": (0., 0., 4.), "reverb_wet": (0., 0., .65),
    **P5_FIELDS,
    **dict.fromkeys(_LEGACY_SWITCHES, (1., 0., 1.)),
    "render_scale": (1., .65, 1.),
    "fsr_enabled": (1., 0., 1.),
}
VOLUME_DEFAULTS = {key: spec[0] for key, spec in VOLUME_FIELDS.items()}


def volume_value(key, value):
    default, low, high = VOLUME_FIELDS[key]
    if key == "reverb_preset" and isinstance(value, str):
        name = value.strip().lower()
        return float(REVERB_PRESETS.index(name)) if name in REVERB_PRESETS else default
    if key in VOLUME_SWITCHES and isinstance(value, bool):
        return float(value)
    if key == "tone_mapper" and isinstance(value, str):
        name = value.strip().lower()
        return float(TONE_MAPPERS.index(name)) if name in TONE_MAPPERS else default
    if type(value) not in (int, float) or (isinstance(value, float) and not math.isfinite(value)):
        return default
    value = float(min(high, max(low, value)))
    return float(math.floor(value + .5)) if key in VOLUME_ENUMS else value


def clean_volume_profile(profile):
    return {key: volume_value(key, value) if key in VOLUME_FIELDS else value
            for key, value in profile.items()}


def _normalize_volumes(data):
    for volume in data.get("volumes") or ():
        if isinstance(volume, dict) and isinstance(volume.get("profile"), dict):
            volume["profile"] = clean_volume_profile(volume["profile"])
    return data


INDICATOR_STYLES = ("diablo4_gothic", "sanctuary_gold", "arcane_azure", "blood_ember")
TELEGRAPH_STYLES = ("boss_hellfire", "void_violet", "frost_abyss")
DEFAULT_GROUND_THEME = dict(indicator_style="diablo4_gothic", telegraph_style="boss_hellfire",
                            indicator_opacity=0.90, telegraph_opacity=0.95, ring_glow_scale=1.0)


def bounded_number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"Expected a number in [{low}, {high}]")
    return float(value)


def clean_ground_theme(patch):
    if not isinstance(patch, dict) or not patch.keys() <= DEFAULT_GROUND_THEME.keys():
        raise ValueError("Invalid ground theme keys")
    theme = {**DEFAULT_GROUND_THEME, **patch}
    if theme["indicator_style"] not in INDICATOR_STYLES or theme["telegraph_style"] not in TELEGRAPH_STYLES:
        raise ValueError("Invalid ground style")
    for key in ("indicator_opacity", "telegraph_opacity", "ring_glow_scale"):
        theme[key] = bounded_number(theme[key], 0, 4 if key == "ring_glow_scale" else 1)
    return theme


SECTION_KEYS = ("shaders", "textures", "render_textures", "materials", "meshes",
                "volumes", "render_features", "cameras", "terrain_layers", "game_objects")
BUILTIN_SHADERS = ("MMR/Lit", "MMR/SimpleLit", "MMR/ToonLit", "MMR/Unlit",
                   "MMR/Particles/Unlit", "MMR/Post/Blit")
BUILTIN_PRIMITIVES = (
    "MMR/Primitive/Sphere",
    "MMR/Primitive/Cube",
    "MMR/Primitive/Plane",
    "MMR/Primitive/Cylinder",
    "MMR/Primitive/Cone",
    "MMR/Primitive/Torus",
)
BLEND_MODES = ("opaque", "alpha", "additive", "premultiplied", "multiply")
CULL_MODES = ("back", "front", "none")
Z_TESTS = ("less_equal", "less", "greater", "always", "equal")
INJECTION_POINTS = ("BeforeOpaques", "AfterOpaques", "BeforeTransparents",
                    "BeforePostProcess", "AfterPostProcess")
FEATURE_MODES = ("FullscreenBlit", "DrawObjects")
VOLUME_SHAPES = ("global", "box", "sphere")
LIGHT_TYPES = ("directional", "point", "spot")
PARTICLE_SHAPES = ("point", "sphere", "cone", "box")

# Float entries are (default, minimum, maximum).
_UNLIT = {"floats": {}, "colors": {"_BaseColor": [1, 1, 1, 1], "_EmissionColor": [0, 0, 0, 0]},
          "textures": ("_BaseMap",)}
BUILTIN_SHADER_PROPERTIES: dict[str, dict] = {
    "MMR/Lit": {
        "floats": {"_Metallic": (0.0, 0, 1), "_Roughness": (0.5, 0, 1),
                   "_OcclusionStrength": (1.0, 0, 1), "_Clearcoat": (0.0, 0, 1),
                   "_ClearcoatRoughness": (0.15, 0, 1), "_BumpScale": (1.0, 0, 4),
                   "_Cutoff": (0.5, 0, 1)},
        "colors": deepcopy(_UNLIT["colors"]),
        "textures": ("_BaseMap", "_BumpMap", "_MetallicGlossMap", "_EmissionMap"),
    },
    "MMR/SimpleLit": {
        "floats": {"_Smoothness": (0.5, 0, 1), "_Cutoff": (0.5, 0, 1)},
        "colors": {**deepcopy(_UNLIT["colors"]), "_SpecColor": [0.2, 0.2, 0.2, 1]},
        "textures": ("_BaseMap", "_BumpMap", "_EmissionMap"),
    },
    "MMR/ToonLit": {
        "floats": {"_ToonStep": (0.5, 0, 1), "_ToonFeather": (0.05, 0, 1),
                   "_RimPower": (3.0, 0.1, 16)},
        "colors": {"_BaseColor": [1, 1, 1, 1], "_ShadeColor": [0.4, 0.35, 0.55, 1],
                   "_RimColor": [0.8, 0.9, 1, 1]},
        "textures": ("_BaseMap",),
    },
    "MMR/Unlit": deepcopy(_UNLIT),
    "MMR/Particles/Unlit": deepcopy(_UNLIT),
    "MMR/Post/Blit": {"floats": {"_EdgeStrength": (1.0, 0, 8), "_Intensity": (1.0, 0, 2)},
                      "colors": {"_TintColor": [1, 1, 1, 1]}, "textures": ()},
}


@dataclass
class MmrsPropInfo:
    name: str
    byte_offset: int
    byte_size: int
    default_val: tuple[float, float, float, float]


@dataclass
class MmrsTexInfo:
    name: str
    bind_point: int


@dataclass
class MmrsReflection:
    magic: str
    flags: int
    cb_size: int
    source_hash64: int
    payload_hash64: int
    default_state: dict
    properties: list[MmrsPropInfo]
    textures: list[MmrsTexInfo]


@dataclass
class ShaderCookDiagnostic:
    file: str
    line: int
    col: int
    severity: str
    code: str
    message: str


@dataclass
class ShaderCookResult:
    ok: bool
    hlsl_path: str
    mmrs_path: str
    mmrs_bytes: bytes
    reflection: Optional[MmrsReflection]
    stdout: str
    stderr: str
    diagnostics: list[ShaderCookDiagnostic]
    duration_ms: float


def parse_mmrs02_bytes(data: bytes) -> Optional[MmrsReflection]:
    try:
        magic, flags, cb, source, payload, vs, ps, size = struct.unpack_from("<8sIIQQIII", data)
        start = 56 + vs + ps
        if magic != b"MMRS02\0\0" or start + size > len(data):
            return None
        keys = ("blend_mode", "cull_mode", "z_test", "z_write", "render_queue", "state_flags")
        state = dict(zip(keys, struct.unpack_from("<4BII", data, 44)))
        meta = memoryview(data)[start:start + size]
        prop_count, tex_count = struct.unpack_from("<HH", meta)
        cursor = 4

        def read_name(length):
            nonlocal cursor
            end = cursor + length
            if end > size:
                raise ValueError("truncated name")
            name = bytes(meta[cursor:end]).decode("utf-8")
            cursor = end
            return name

        props, textures = [], []
        for _ in range(prop_count):
            length, offset, width, _, _, *values = struct.unpack_from("<HHHHI4f", meta, cursor)
            cursor += 28
            if offset + width > cb or not all(map(math.isfinite, values)):
                return None
            props.append(MmrsPropInfo(read_name(length), offset, width, tuple(values)))
        for _ in range(tex_count):
            length, slot, _ = struct.unpack_from("<HHI", meta, cursor)
            cursor += 8
            textures.append(MmrsTexInfo(read_name(length), slot))
        if cursor != size:
            return None
        return MmrsReflection("MMRS02", flags, cb, source, payload, state, props, textures)
    except (struct.error, TypeError, ValueError, BufferError, OverflowError):
        return None


def parse_mmrs02_file(path: Path | str) -> Optional[MmrsReflection]:
    try:
        return parse_mmrs02_bytes(Path(path).read_bytes())
    except (OSError, TypeError, ValueError):
        return None


_DIAGNOSTIC = re.compile(
    r"^(.*?)\((\d{1,9}),\s*(\d{1,9})(?:-\d+)?\)\s*:\s*(error|warning)\s+(\w+)\s*:\s*(.*)$", re.I)


class ShaderCookService:
    def __init__(self, tools_dir: Optional[Path] = None):
        self.tools_dir = tools_dir

    def find_cook_exe(self) -> Optional[Path]:
        return resolve_shader_cook_exe(self.tools_dir)

    @staticmethod
    def parse_diagnostics(output: str) -> list[ShaderCookDiagnostic]:
        result = []
        for line in output.splitlines():
            line = line.strip()
            error = line.startswith("[ERR]")
            if error:
                line = line[5:].lstrip(": ")
            match = _DIAGNOSTIC.match(line)
            if match:
                file, row, col, severity, code, message = match.groups()
                result.append(ShaderCookDiagnostic(file, int(row), int(col), severity.lower(), code, message))
            elif error:
                result.append(ShaderCookDiagnostic("", 0, 0, "error", "", line))
        return result

    def cook_hlsl(self, hlsl_path: Path | str, out_mmrs: Optional[Path | str] = None, *,
                  include_dirs: Sequence[Path] = (), force: bool = True,
                  timeout_sec: float = 20.0) -> ShaderCookResult:
        start = time.perf_counter()
        source = Path(hlsl_path)
        target = Path(out_mmrs) if out_mmrs is not None else source.with_suffix(".mmrs")
        stdout = stderr = ""
        blob = b""
        reflection = None

        def finish(error=""):
            log = "\n".join(filter(None, (stderr, "[ERR] " + error if error else "")))
            return ShaderCookResult(not error, str(source), str(target), blob, reflection, stdout, log,
                                    self.parse_diagnostics(stdout + "\n" + log),
                                    (time.perf_counter() - start) * 1000)

        try:
            if not source.is_file():
                return finish(f"Source not found: {source}")
            if source.resolve() == target.resolve():
                return finish("Source and output must differ")
            if not force and target.is_file() and target.stat().st_mtime_ns >= source.stat().st_mtime_ns:
                cached = target.read_bytes()
                reflection = parse_mmrs02_bytes(cached)
                if reflection:
                    blob = cached
                    return finish()
            exe = self.find_cook_exe()
            if not exe:
                return finish("mmr_shader_cook.exe not found")
            if not math.isfinite(timeout_sec) or timeout_sec <= 0:
                return finish("Invalid timeout")
            target.parent.mkdir(parents=True, exist_ok=True)
            # Preserve the last good shader on compiler failure or malformed output.
            with tempfile.TemporaryDirectory(dir=target.parent) as folder:
                staged = Path(folder) / target.name
                args = [str(exe), "--cook", str(source.resolve()), str(staged.resolve())]
                if force:
                    args.append("--force")
                for directory in include_dirs:
                    if Path(directory).is_dir():
                        args.extend(["--include-dir", str(Path(directory).resolve())])
                proc = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                                      errors="replace", timeout=timeout_sec, shell=False,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                stdout, stderr = proc.stdout, proc.stderr
                if proc.returncode:
                    return finish(f"Compiler exited with {proc.returncode}")
                blob = staged.read_bytes()
                reflection = parse_mmrs02_bytes(blob)
                if reflection is None:
                    return finish("Invalid MMRS02 output")
                staged.replace(target)
            return finish()
        except subprocess.TimeoutExpired as exc:
            stdout = (exc.stdout or b"").decode("utf-8", "replace")
            stderr = (exc.stderr or b"").decode("utf-8", "replace")
            return finish(f"Shader cook timeout after {timeout_sec}s")
        except (OSError, ValueError, OverflowError, RuntimeError) as exc:
            return finish(str(exc))

    def cook_source_temp(self, hlsl_text: str, out_mmrs: Path | str, *,
                         shader_name: str = "custom.hlsl", include_dirs: Sequence[Path] = (),
                         timeout_sec: float = 20.0) -> ShaderCookResult:
        start = time.perf_counter()
        try:
            if not shader_name or shader_name in (".", "..") or any(c in shader_name for c in "/\\:"):
                raise ValueError("Expected a shader filename")
            with tempfile.TemporaryDirectory() as folder:
                source = Path(folder) / shader_name
                source.write_text(hlsl_text, encoding="utf-8")
                return self.cook_hlsl(source, out_mmrs, include_dirs=include_dirs, timeout_sec=timeout_sec)
        except (OSError, ValueError) as exc:
            log = f"[ERR] {exc}"
            return ShaderCookResult(False, shader_name, str(out_mmrs), b"", None, "", log,
                                    self.parse_diagnostics(log), (time.perf_counter() - start) * 1000)


BUILTIN_HLSL_TEMPLATES: dict[str, str] = {
    "surface_pbr": """// @mmr_surface lighting=pbr
cbuffer MMR_MaterialCB : register(b4)
{
    float4 _BaseColor;
    float4 _EmissionColor;
    float _Metallic;
    float _Roughness;
    float _Clearcoat;
    float _Pad;
};
Texture2D _BaseMap : register(t8);

void MmrSurface(MmrSurfaceInput IN, inout MmrSurfaceData OUT)
{
    float4 tex = _BaseMap.Sample(sampler_LinearWrap, IN.uv);
    float grain = frac(sin(dot(floor(IN.uv * 256.0), float2(12.9898, 78.233))) * 43758.5453);
    OUT.albedo = tex.rgb * _BaseColor.rgb;
    OUT.metallic = saturate(_Metallic);
    OUT.roughness = saturate(lerp(_Roughness, _Roughness * 1.15, grain));
    OUT.clearcoat = saturate(_Clearcoat);
    OUT.emission = _EmissionColor.rgb;
    OUT.alpha = tex.a * _BaseColor.a;
}
""",
    "surface_toon": """// @mmr_surface lighting=toon
cbuffer MMR_MaterialCB : register(b4)
{
    float4 _BaseColor;
    float4 _RimColor;
    float _ToonSteps;
    float _RimPower;
    float2 _Pad;
};
Texture2D _BaseMap : register(t8);

void MmrSurface(MmrSurfaceInput IN, inout MmrSurfaceData OUT)
{
    float4 tex = _BaseMap.Sample(sampler_LinearWrap, IN.uv);
    OUT.albedo = tex.rgb * _BaseColor.rgb;
    OUT.toonSteps = max(2.0, _ToonSteps);
    OUT.rimColor = _RimColor.rgb;
    OUT.rimPower = max(0.5, _RimPower);
    OUT.alpha = tex.a * _BaseColor.a;
}
""",
    "fullscreen_post": """// @mmr_vs VSMain
// @mmr_ps PSMain
#include "MMR/Core.hlsl"

cbuffer MMR_MaterialCB : register(b4)
{
    float4 _TintColor;
    float _EdgeStrength;
    float _VignetteStrength;
    float2 _Pad;
};

struct BlitVertex { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
BlitVertex VSMain(uint id : SV_VertexID)
{
    BlitVertex v;
    v.uv = float2((id << 1) & 2, id & 2);
    v.pos = float4(v.uv * float2(2, -2) + float2(-1, 1), 0, 1);
    return v;
}
float4 PSMain(BlitVertex v) : SV_Target
{
    float4 color = _CameraColorTexture.SampleLevel(sampler_LinearClamp, v.uv, 0);
    float depth = _CameraDepthTexture.SampleLevel(sampler_PointClamp, v.uv, 0).r;
    float edge = saturate(64.0 * (abs(ddx(depth)) + abs(ddy(depth))));
    float2 d = v.uv - 0.5;
    float vig = saturate(1.0 - _VignetteStrength * dot(d, d) * 2.0);
    color.rgb = color.rgb * _TintColor.rgb * (1.0 - saturate(_EdgeStrength) * edge) * vig;
    return color;
}
""",
}


def _merge(base, patch):
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = deepcopy(value)
    return base


def _defaults(section, kind):
    if section == "game_objects":
        obj = dict(active=True, layer=0, transform=dict(pos=[0.0, 0.0, 0.0], rot_euler_deg=[0.0, 0.0, 0.0], scale=[1.0, 1.0, 1.0]))
        lights = {"point_light": "point", "spot_light": "spot", "dir_light": "directional"}
        if kind in lights:
            obj["light"] = dict(type=lights[kind], color=[1.0, 0.85, 0.65], intensity=1.5, range=480.0,
                                spot_inner_deg=18.0, spot_outer_deg=42.0)
        elif kind == "mesh":
            obj["mesh"] = "MMR/Primitive/Sphere"
            obj["material"] = ""
        elif kind == "particle":
            obj["particle"] = dict(enabled=True, looping=True, shape="sphere", shape_radius=64.0,
                                   max_particles=96, rate_over_time=32.0, lifetime_min=0.8, lifetime_max=1.6,
                                   speed_min=20.0, speed_max=60.0, size_start=20.0, size_end=4.0,
                                   color_start=[1.0, 0.72, 0.25, 1.0], color_end=[0.9, 0.2, 0.05, 0.0],
                                   gravity=[0.0, 0.0, 40.0], drag=0.1, soft_fade_dist=24.0, material="")
        elif kind == "trail":
            obj["trail"] = dict(enabled=True, emitting=True, time_sec=0.6, width_start=28.0, width_end=2.0,
                                min_vertex_distance=6.0, color_start=[1.0, 0.8, 0.35, 1.0],
                                color_end=[0.8, 0.25, 0.05, 0.0], material="")
        return obj
    if section == "volumes":
        shape = kind if kind in VOLUME_SHAPES else "global"
        return dict(enabled=True, global_flag=None) if False else dict(
            name="Volume", enabled=True, **{"global": (shape == "global")}, shape=shape,
            priority=10, weight=1.0, center=[0.0, -9344.0, 0.0], half_extents=[512.0, 512.0, 256.0],
            radius=512.0, blend_distance=160.0,
            profile=dict(**VOLUME_DEFAULTS, main_light_color=[1.15, 0.96, 0.82], main_light_intensity=1.35,
                         sky_ambient=[0.12, 0.16, 0.24], ground_ambient=[0.07, 0.05, 0.04],
                         fog_color=[0.032, 0.042, 0.058], fog_density=0.0, fog_start=900.0, fog_end=4200.0,
                         fog_height_datum=0.0, fog_height_falloff=0.0028, fog_max_opacity=0.68,
                         water_clarity=1.0, water_wave_scale=1.0, water_foam_scale=1.0,
                         weather_mode="none", weather_intensity=0.0,
                         exposure=1.1, bloom_threshold=0.78, bloom_intensity=0.55,
                         vignette_intensity=0.32, gtao_strength=0.65, mist_density=0.25,
                         color_tint=[1.0, 1.0, 1.0], saturation=1.0, contrast=1.0,
                         rain_intensity=0.0, snow_intensity=0.0, ember_intensity=0.0, wind_strength=0.2))
    return {
        "materials": dict(shader="MMR/Lit",
                          state=dict(blend_mode="opaque", cull_mode="back", z_test="less_equal", z_write=True, render_queue=2000),
                          floats={"_Metallic": 0.2, "_Roughness": 0.45},
                          colors={"_BaseColor": [1.0, 1.0, 1.0, 1.0], "_EmissionColor": [0.0, 0.0, 0.0, 0.0]},
                          textures={}, vec4s={}),
        "shaders": dict(builtin="MMR/Lit", path=""),
        "textures": dict(path="", flags=0),
        "meshes": dict(primitive="MMR/Primitive/Sphere"),
        "render_textures": dict(width=512, height=512, format="rgba8", has_depth=True),
        "terrain_layers": dict(index=0, inv_scale=1.0, pom_depth=0.02, wet_mul=1.0,
                               emissive_mode=0.0, tint=[1.0, 1.0, 1.0], ridge_contrast=1.0, reset=False),
        "render_features": dict(enabled=True, priority=100, mode="FullscreenBlit",
                                injection="BeforePostProcess", layer_mask=4294967295, material=""),
        "cameras": dict(enabled=True, eye=[0.0, -10200.0, 1200.0], target=[0.0, -9344.0, 80.0],
                        up=[0.0, 0.0, 1.0], fov_y_deg=55.0, near_z=16.0, far_z=18000.0,
                        culling_mask=4294967295, priority=10, target_rt=""),
    }[section]


def _decode_scene(text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("Scene root must be an object")
    if "ground_theme" in data:
        data["ground_theme"] = clean_ground_theme(data["ground_theme"])
    for key in SECTION_KEYS:
        items = data.get(key, [])
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            raise ValueError(f"{key} must be an array of objects")
    _normalize_volumes(data)
    json.dumps(data, allow_nan=False)
    return data


def _ensure_ids(data: dict) -> dict:
    for section in SECTION_KEYS:
        rows = data.get(section)
        if not isinstance(rows, list):
            continue
        used = {str(r.get("id")) for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str) and r.get("id").strip()}
        for idx, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            cur = row.get("id")
            if isinstance(cur, str) and cur.strip():
                continue
            if section == "terrain_layers" and isinstance(row.get("index"), int):
                base = f"layer_{row['index']}"
            elif isinstance(row.get("name"), str) and row["name"].strip():
                base = row["name"].strip()
            else:
                base = f"{section.rstrip('s')}_{idx}"
            cand = base
            n = 2
            while cand in used:
                cand = f"{base}_{n}"
                n += 1
            row["id"] = cand
            used.add(cand)
    return data


class RenderSceneDocument:
    def __init__(self, data=None, file_path=None):
        self.data = _normalize_volumes(_ensure_ids(deepcopy(data))) if data is not None else {key: [] for key in SECTION_KEYS}
        self.file_path = Path(file_path) if file_path is not None else None
        self._undo = []
        self._redo = []

    @classmethod
    def from_file(cls, path):
        return cls(_decode_scene(Path(path).read_text(encoding="utf-8-sig")), path)

    @classmethod
    def from_preset(cls, preset_key):
        doc = cls()
        if preset_key == "empty":
            return doc
        palettes = {
            "dark_gothic": ("MMR/Lit", [0.19, 0.14, 0.23, 1], [1, 0.48, 0.22], 0.7),
            "anime_cel": ("MMR/ToonLit", [0.92, 0.55, 0.34, 1], [1, 0.94, 0.87], 1.3),
            "xianxia_jade": ("MMR/Lit", [0.15, 0.76, 0.58, 1], [0.78, 1, 0.95], 1.1),
        }
        if preset_key not in palettes:
            raise ValueError(f"Unknown preset: {preset_key}")
        shader, color, light, power = palettes[preset_key]
        doc.add_item("shaders", id="base_sh", builtin=shader)
        doc.add_item("meshes", id="preview_sphere", primitive="MMR/Primitive/Sphere")
        doc.add_item("materials", id="hero", shader="base_sh", colors={"_BaseColor": color})
        doc.add_item("game_objects", "mesh", id="preview", mesh="preview_sphere", material="hero",
                     transform={"pos": [0.0, -9344.0, 120.0], "rot_euler_deg": [0.0, 0.0, 0.0], "scale": [55.0, 55.0, 55.0]})
        doc.add_item("game_objects", "point_light", id="key_light",
                     light={"type": "point", "color": light, "intensity": power * 1.4, "range": 520.0},
                     transform={"pos": [160.0, -9220.0, 220.0], "rot_euler_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]})
        doc.add_item("volumes", "global", id="environment",
                     profile={"main_light_color": light, "main_light_intensity": power,
                              "weather_mode": "rain" if preset_key == "dark_gothic" else "none",
                              "weather_intensity": 0.35 if preset_key == "dark_gothic" else 0.0,
                              "exposure": 1.12, "bloom_intensity": power * 0.45})
        doc._undo.clear()
        return doc

    def get_ground_theme(self) -> dict:
        return clean_ground_theme(self.data.get("ground_theme", {}))

    def set_ground_theme(self, patch: dict, *, record_undo: bool = True) -> dict:
        current = self.get_ground_theme()
        clean = clean_ground_theme(patch)
        theme = {**current, **{key: clean[key] for key in patch}}
        if theme != self.data.get("ground_theme"):
            if record_undo:
                self.push_undo("Ground theme")
            self.data["ground_theme"] = theme.copy()
        return theme

    def save(self, path=None):
        target = self.file_path if path is None else Path(path)
        if target is None:
            raise ValueError("Missing scene path")
        text = self.to_json_str()
        target.parent.mkdir(parents=True, exist_ok=True)
        stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False)
        temp = Path(stream.name)
        try:
            with stream:
                stream.write(text)
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
        self.file_path = target
        return target

    def export_data(self):
        data = self.data.copy()
        if "volumes" in data:
            data["volumes"] = [v.copy() for v in data["volumes"]]
        return _normalize_volumes(data)

    def to_engine_ops(self):
        """Export profile updates for existing volumes, preserving sparse overrides."""
        return [dict(op="volume_set_profile", id=v["id"], profile=deepcopy(v["profile"]))
                for v in self.export_data().get("volumes", ())
                if v.get("id") and isinstance(v.get("profile"), dict)]

    def to_json_str(self, indent=2):
        return json.dumps(self.export_data(), ensure_ascii=False, indent=indent, allow_nan=False)

    def load_json_str(self, text) -> tuple[bool, str]:
        try:
            data = _decode_scene(text)
        except (ValueError, TypeError, RecursionError) as exc:
            return False, str(exc)
        self.push_undo("Load JSON")
        self.data = data
        return True, ""

    def push_undo(self, label=""):
        self._undo.append((label, deepcopy(self.data)))
        del self._undo[:-100]
        self._redo.clear()

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def _restore(self, source, dest):
        if not source:
            return False
        label, data = source[-1]
        dest.append((label, deepcopy(self.data)))
        source.pop()
        self.data = data
        return True

    def undo(self):
        return self._restore(self._undo, self._redo)

    def redo(self):
        return self._restore(self._redo, self._undo)

    def list_items(self, section):
        if section not in SECTION_KEYS:
            raise KeyError(section)
        return self.data.get(section, [])

    def find_item(self, section, item_id):
        return next((item for item in self.list_items(section) if item.get("id") == item_id), None)

    def _insert(self, section, item, prefix):
        if section == "volumes" and isinstance(item.get("profile"), dict):
            item["profile"] = clean_volume_profile(item["profile"])
        ids = {row.get("id") for row in self.list_items(section) if isinstance(row.get("id"), str)}
        if "id" not in item:
            n = 1
            while f"{prefix}_{n}" in ids:
                n += 1
            item["id"] = f"{prefix}_{n}"
        if not isinstance(item["id"], str) or not item["id"].strip() or item["id"] in ids:
            raise ValueError(f"Invalid or duplicate id in {section}")
        self.push_undo("Add " + item["id"])
        self.data.setdefault(section, []).append(item)
        return item

    def _next_layer_index(self):
        used = {row["index"] for row in self.list_items("terrain_layers")
                if type(row.get("index")) is int}
        return next(i for i in range(len(used) + 1) if i not in used)

    def add_item(self, section, kind="default", **overrides):
        item = _defaults(section, kind)
        if section == "terrain_layers":
            item["index"] = self._next_layer_index()
        elif section == "render_features" and self.list_items("materials"):
            item["material"] = self.list_items("materials")[0].get("id", "")
        prefix = "mesh" if section == "meshes" else section.removesuffix("s")
        return self._insert(section, _merge(item, overrides), prefix)

    def duplicate_item(self, section, item_id):
        item = self.find_item(section, item_id)
        if item is None:
            return None
        copy = deepcopy(item)
        del copy["id"]
        if section == "terrain_layers":
            copy["index"] = self._next_layer_index()
        return self._insert(section, copy, item_id + "_copy")

    def delete_item(self, section, item_id):
        item = self.find_item(section, item_id)
        if item is None:
            return False
        self.push_undo("Delete " + item_id)
        self.list_items(section).remove(item)
        if section == "game_objects":
            for child in self.list_items(section):
                if child.get("parent") == item_id:
                    del child["parent"]
        return True

    def update_item(self, section, item_id, patch, *, record_undo=True):
        item = self.find_item(section, item_id)
        if item is None or not isinstance(patch, dict):
            return False
        updated = _merge(deepcopy(item), patch)
        if section == "volumes" and isinstance(updated.get("profile"), dict):
            updated["profile"] = clean_volume_profile(updated["profile"])
        if record_undo:
            self.push_undo("Update " + item_id)
        else:
            self._redo.clear()
        item.update(updated)
        return True

    def validate(self) -> list[str]:
        errors = []
        try:
            self.to_json_str(indent=None)
        except (ValueError, TypeError, RecursionError) as exc:
            errors.append(f"Invalid JSON or non-finite value: {exc}")
        if not isinstance(self.data, dict):
            return errors + ["Scene root must be an object"]
        tables = {}
        for section in SECTION_KEYS:
            table = tables[section] = {}
            rows = self.data.get(section, [])
            if not isinstance(rows, list):
                errors.append(f"{section}: expected array")
                continue
            for i, row in enumerate(rows):
                key = row.get("id") if isinstance(row, dict) else None
                if not isinstance(key, str) or not key.strip():
                    errors.append(f"{section}[{i}]: missing id")
                elif key in table:
                    errors.append(f"{section}: duplicate id {key}")
                else:
                    table[key] = row
                    if section == "volumes" and isinstance(row.get("profile"), dict):
                        for field, value in row["profile"].items():
                            if field in VOLUME_FIELDS and value != volume_value(field, value):
                                errors.append(f"volumes.{key}: invalid {field}")

        for section, field, targets in (
            ("materials", "shader", set(tables["shaders"]).union(BUILTIN_SHADERS)),
            ("render_features", "material", tables["materials"]),
        ):
            for key, item in tables[section].items():
                ref = item.get(field)
                if not isinstance(ref, str) or ref not in targets:
                    errors.append(f"{section}.{key}: unknown {field} {ref!r}")

        objects = tables["game_objects"]
        done = set()
        for key in objects:
            chain = set()
            while key not in done:
                if key in chain:
                    errors.append(f"game_objects.{key}: parent cycle")
                    break
                chain.add(key)
                parent = objects[key].get("parent")
                if parent is None or parent == "":
                    break
                if not isinstance(parent, str) or parent not in objects:
                    errors.append(f"game_objects.{key}: unknown parent {parent!r}")
                    break
                key = parent
            done.update(chain)
        return errors

    def build_gizmo_snapshot(self, selected_section="", selected_id="") -> dict:
        snapshot = {"selected": {"section": selected_section, "id": selected_id},
                    "volumes": [], "lights": [], "objects": []}
        for volume in self.list_items("volumes"):
            bounds = volume.get("bounds")
            bounds = bounds if isinstance(bounds, dict) else {}
            is_glob = bool(volume.get("global", volume.get("is_global", False)))
            shape = volume.get("shape", bounds.get("shape", "global" if is_glob else "box"))
            center = volume.get("center", bounds.get("center", [0.0, 0.0, 0.0]))
            he = volume.get("half_extents")
            if isinstance(he, (list, tuple)) and len(he) == 3:
                size = [float(he[0]) * 2.0, float(he[1]) * 2.0, float(he[2]) * 2.0]
            else:
                size = bounds.get("size", [512.0, 512.0, 512.0])
            radius = float(volume.get("radius", bounds.get("radius", 256.0)))
            blend_dist = float(volume.get("blend_distance", bounds.get("blend_distance", 0.0)))
            vid = volume.get("id", "")
            profile = volume.get("profile")
            profile = clean_volume_profile(profile) if isinstance(profile, dict) else {}
            snapshot["volumes"].append({
                "id": vid, "name": volume.get("name", vid), "global": (shape == "global" or is_glob),
                "shape": shape, "enabled": volume.get("enabled", True),
                "center": center, "size": size, "half_extents": [size[0] * 0.5, size[1] * 0.5, size[2] * 0.5],
                "radius": radius, "blend_distance": blend_dist,
                "priority": int(volume["priority"]) if type(volume.get("priority")) in (int, float)
                            and -2**31 <= volume["priority"] < 2**31 else 0,
                # Older snapshots omitted weight; preserve their calibrated blend.
                "weight": volume.get("weight", 1.0) if profile.keys() & VOLUME_FIELDS.keys() else 1.0,
                "profile": deepcopy(profile),
                "selected": (selected_section == "volumes" and selected_id == vid),
            })
        for obj in self.list_items("game_objects"):
            transform = obj.get("transform")
            transform = transform if isinstance(transform, dict) else obj
            oid = obj.get("id", "")
            marker = {"id": oid, "name": obj.get("name", oid), "pos": transform.get("pos", [0.0, 0.0, 0.0]),
                      "rot_euler_deg": transform.get("rot_euler_deg", [0.0, 0.0, 0.0]),
                      "scale": transform.get("scale", [1.0, 1.0, 1.0]), "active": obj.get("active", True),
                      "selected": (selected_section == "game_objects" and selected_id == oid)}
            if isinstance(obj.get("light"), dict):
                snapshot["lights"].append({**obj["light"], **marker})
            else:
                snapshot["objects"].append(marker)
        return deepcopy(snapshot)


def asset_directories(key, *bases):
    """Yield existing source and legacy folders once, in preference order."""
    seen = set()
    for base in bases:
        if not base:
            continue
        for parent in ("assets", "resource"):
            for name in (key, key.capitalize()):
                folder = Path(base) / parent / name
                if folder.is_dir():
                    folder = folder.resolve()
                    if folder not in seen:
                        seen.add(folder)
                        yield folder


def scan_project_assets(map_lni_dir: Optional[Path], project_dir: Optional[Path]) -> dict:
    """Return sorted absolute paths. Depth zero is the category directory."""
    groups = {"scenes": (".scene.json",), "shaders": (".hlsl", ".mmrs"),
              "textures": (".png", ".dds", ".blp", ".tga"), "models": (".glb", ".mdx")}
    found = {key: set() for key in groups}
    for key, extensions in groups.items():
        for root in asset_directories(key, map_lni_dir, project_dir):
            for folder, dirs, files in os.walk(root, followlinks=False):
                current = Path(folder)
                if len(current.relative_to(root).parts) >= 3:
                    dirs.clear()
                for name in files:
                    if name.lower().endswith(extensions):
                        found[key].add(current / name)
    return {key: sorted(paths, key=str) for key, paths in found.items()}
