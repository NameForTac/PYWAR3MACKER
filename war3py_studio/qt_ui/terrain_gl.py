"""GPU 硬件加速 OpenGL 3D 魔兽地形与真实 MDX 单位视口（QOpenGLWidget）。

特性：
- 全 GPU 深度缓冲（GL_DEPTH_TEST）+ 硬件光照（GL_LIGHT0）+ 顶点数组批量绘制，稳定 60-120 FPS
- 实时 3D 地形网格（地表纹理色 + 悬崖岩壁 + 荒芜腐地 + 边界黑幕 + 通行图叠加 + 透明水面 + 可选网格）
- 真实 3D MDX 单位模型硬件渲染（自动读取自定义 resource/assets 与魔兽 MPQ，支持队伍色、缩放与朝向）
- 贴地 3D 圆形/方形笔刷预览圈（悬停与拖动全程实时跟随）、3D 区域矩形框、右下角交互小地图
"""

from __future__ import annotations

import ctypes
from copy import deepcopy
from functools import lru_cache
import logging
import math
import os
import struct
import time
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple, Union

import numpy as np
import OpenGL
if os.environ.get("WAR3PY_GL_DEBUG", "").strip() != "1":
    OpenGL.ERROR_CHECKING = False
from OpenGL import GL
from . import terrain_gl_pipeline as pipeline
from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap, QSurfaceFormat, QWheelEvent
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from ..terrain_editor.d4_splat_store import D4GlbOverrideStore, D4SplatBundle, load_glb_preview_submeshes
from ..terrain_editor.grass_patch_store import brush_radius
from ..terrain_editor.mdx_renderer import (
    MdxMesh, MdxTexturedModel, War3AssetLoader, _eval_mdx_track, _world_matrices,
)
from ..terrain_editor.camera import WECamera
from .terrain_gl_hud import TerrainGLHudMixin
from ..w3i_binary import W3iData, load_w3i
from ..terrain_editor.store import (
    OWNER_COLOR_MAP,
    MapRegion,
    PlacedDoodad,
    PlacedUnit,
    W3eMap,
    build_objects_wpm_overlay,
    tile_label_and_rgb,
)


# Shared with the v0.7.0 engine LookDev contract.  Omitted fields are explicit
# here so callers can safely round-trip a complete state snapshot.
DIABLO4_LOOKDEV_PRESETS: Dict[str, Dict[str, float]] = {
    "scosglen_moss": {
        "lut_preset": 4, "exposure": 0.92, "contrast": 1.16,
        "csm_shadow_strength": 0.95, "ssao_strength": 1.15,
        "grass_density": 0.85, "bloom_threshold": 1.28,
    },
    "fractured_peaks": {
        "lut_preset": 2, "exposure": 0.72, "contrast": 1.14,
        "csm_shadow_strength": 0.90, "ssao_strength": 1.10,
        "height_fog_density": 0.20, "bloom_threshold": 1.30,
    },
    "hawezar_swamp": {
        "lut_preset": 4, "exposure": 0.78, "contrast": 1.18,
        "csm_shadow_strength": 0.88, "ssao_strength": 1.25,
        "height_fog_density": 0.26, "water_enhance": 1.0,
    },
    "dark_cathedral": {
        "lut_preset": 3, "exposure": 0.68, "contrast": 1.22,
        "csm_shadow_strength": 0.88, "ssao_strength": 1.10,
        "vignette": 0.30, "grass_density": 0.0, "bloom_threshold": 1.38,
    },
    "abyss_blood_moon": {
        "lut_preset": 1, "exposure": 0.74, "contrast": 1.20,
        "csm_shadow_strength": 0.92, "ssao_strength": 1.20,
        "vignette": 0.28, "bloom_threshold": 1.32,
    },
    "vanilla_2002": {
        "takeover_mode": 0, "lut_preset": 0, "exposure": 1.0,
        "contrast": 1.0, "csm_shadow_strength": 0.0,
        "ssao_strength": 0.0, "grass_density": 0.0,
    },
}
_DIABLO4_LOOKDEV_DEFAULTS: Dict[str, float] = {
    "takeover_mode": 1, "lut_preset": 0, "exposure": 1.0, "contrast": 1.0,
    "csm_shadow_strength": 0.0, "ssao_strength": 0.0, "grass_density": 0.0,
    "bloom_threshold": 1.25, "height_fog_density": 0.0, "water_enhance": 0.0,
    "vignette": 0.0,
}

# Shared biome material contract used by the fixed-function preview and the
# AI terrain page.  Values are deliberately normalized so they can be copied
# into a JSON-friendly LookDev snapshot without requiring an OpenGL context.
DIABLO4_BIOME_PARAMETERS: Dict[str, Dict[str, object]] = {
    "scosglen_moss": {
        "label": "Scosglen dark moss",
        "base_tint": (0.60, 0.70, 0.58),
        "pbr_roughness_layers": (0.88, 0.66, 0.46),
        "humidity": 0.42, "wet_stone_specular": 0.30, "shadow_coolness": 0.24,
        "height_fog_density": 0.12, "water_enhance": 0.42, "weather_id": "RAhr",
        "wet_moss_degreen_strength": 0.72,
    },
    "fractured_peaks": {
        "label": "Fractured Peaks snowfield",
        "base_tint": (0.86, 0.90, 0.96),
        "pbr_roughness_layers": (0.94, 0.78, 0.58),
        "humidity": 0.22, "wet_stone_specular": 0.22, "shadow_coolness": 0.34,
        "height_fog_density": 0.20, "water_enhance": 0.18, "weather_id": "SNhs",
    },
    "hawezar_swamp": {
        "label": "Hawezar rot swamp",
        "base_tint": (0.54, 0.64, 0.47),
        "pbr_roughness_layers": (0.82, 0.48, 0.28),
        "humidity": 0.86, "wet_stone_specular": 0.62, "shadow_coolness": 0.28,
        "height_fog_density": 0.26, "water_enhance": 1.00, "weather_id": "RAhr",
        "wet_moss_degreen_strength": 0.62,
    },
    "dark_cathedral": {
        "label": "Dark Cathedral",
        "base_tint": (0.46, 0.45, 0.50),
        "pbr_roughness_layers": (0.78, 0.52, 0.34),
        "humidity": 0.28, "wet_stone_specular": 0.72, "shadow_coolness": 0.42,
        "height_fog_density": 0.18, "water_enhance": 0.12, "weather_id": "FDbl",
    },
    "abyss_blood_moon": {
        "label": "Abyss blood moon",
        "base_tint": (0.70, 0.34, 0.30),
        "pbr_roughness_layers": (0.86, 0.58, 0.36),
        "humidity": 0.38, "wet_stone_specular": 0.48, "shadow_coolness": 0.20,
        "height_fog_density": 0.16, "water_enhance": 0.26, "weather_id": "FDbl",
    },
    "dry_steppes_scorch": {
        "label": "Dry Steppes scorched earth",
        "base_tint": (0.78, 0.58, 0.38),
        "pbr_roughness_layers": (0.94, 0.76, 0.48),
        "humidity": 0.12, "wet_stone_specular": 0.24, "shadow_coolness": 0.30,
        "height_fog_density": 0.08, "water_enhance": 0.06, "weather_id": "none",
    },
    "dark_sanctum_py0001": {
        "label": "Dark Sanctum Frontline PY0001",
        "base_tint": (0.38, 0.40, 0.48),
        "pbr_roughness_layers": (0.80, 0.54, 0.34),
        "humidity": 0.34, "wet_stone_specular": 0.56, "shadow_coolness": 0.46,
        "height_fog_density": 0.16, "water_enhance": 0.10, "weather_id": "FDbl",
    },
    "vanilla_2002": {
        "label": "Warcraft III 2002 baseline",
        "base_tint": (1.0, 1.0, 1.0),
        "pbr_roughness_layers": (0.92, 0.82, 0.68),
        "humidity": 0.0, "wet_stone_specular": 0.0, "shadow_coolness": 0.0,
        "height_fog_density": 0.0, "water_enhance": 0.0, "weather_id": "none",
    },
}
# Keep the earlier abyss identifier as a read-compatible alias while the
# canonical renderer contract uses ``blood_moon``.
DIABLO4_BIOME_PARAMETERS["blood_moon"] = dict(DIABLO4_BIOME_PARAMETERS["abyss_blood_moon"])
DIABLO4_BIOME_PARAMETERS["blood_moon"]["label"] = "Abyss blood moon"

DIABLO4_LIGHT_AZIMUTH_DEG = 35.0
DIABLO4_LIGHT_ELEVATION_DEG = 42.0

# v2.0 LookDev sync contract.  The integer order is stable so the Studio
# controls can switch previews without depending on localized preset names.
DIABLO4_V2_BIOMES: Tuple[Dict[str, object], ...] = (
    {
        "key": "fractured_peaks", "label": "Fractured Peaks snowfield",
        "shadow_tint": (0.34, 0.46, 0.72), "brazier_fill": (1.00, 0.42, 0.16),
        "sun_angle_deg": 35.0, "wet_stone_specular": 0.30, "height_fog_density": 0.12,
    },
    {
        "key": "scosglen_moss", "label": "Scosglen dark moss",
        "shadow_tint": (0.20, 0.38, 0.64), "brazier_fill": (1.00, 0.48, 0.18),
        "sun_angle_deg": 35.0, "wet_stone_specular": 0.84, "height_fog_density": 0.18,
    },
    {
        "key": "dark_cathedral", "label": "Dark Cathedral",
        "shadow_tint": (0.18, 0.25, 0.52), "brazier_fill": (1.00, 0.34, 0.10),
        "sun_angle_deg": 35.0, "wet_stone_specular": 0.72, "height_fog_density": 0.14,
    },
    {
        "key": "hawezar_swamp", "label": "Hawezar rot swamp",
        "shadow_tint": (0.24, 0.34, 0.58), "brazier_fill": (1.00, 0.52, 0.20),
        "sun_angle_deg": 34.0, "wet_stone_specular": 0.62, "height_fog_density": 0.20,
    },
    {
        "key": "blood_moon", "label": "Abyss blood moon",
        "shadow_tint": (0.16, 0.28, 0.58), "brazier_fill": (1.00, 0.38, 0.12),
        "sun_angle_deg": 32.0, "wet_stone_specular": 0.48, "height_fog_density": 0.16,
    },
)
DIABLO4_V2_BIOME_KEYS: Tuple[str, ...] = tuple(str(item["key"]) for item in DIABLO4_V2_BIOMES)
DIABLO4_V2_BIOME_LABELS: Tuple[str, ...] = tuple(str(item["label"]) for item in DIABLO4_V2_BIOMES)
DIABLO4_CANONICAL_BIOME_IDS: Tuple[str, ...] = (
    "scosglen_moss", "fractured_peaks", "hawezar_swamp",
    "dark_cathedral", "blood_moon", "vanilla_2002",
)
DIABLO4_CANONICAL_TO_X64_ID = {
    "fractured_peaks": 0, "scosglen_moss": 1, "dark_cathedral": 2,
    "hawezar_swamp": 3, "blood_moon": 4,
}

# Compatibility-profile shader used for terrain batches.  Fixed-function
# rendering remains the fallback for drivers that do not expose GLSL 1.20.
_DIABLO4_TERRAIN_VERTEX_SHADER = """
#version 120
uniform vec4 u_sun_dir;
varying vec3 v_world_pos;
varying vec3 v_world_norm;
varying vec4 v_color;
varying vec2 v_uv;
varying float v_ndotl;
varying float v_eye_depth;
void main() {
    vec3 normal_raw = gl_NormalMatrix * gl_Normal;
    float normal_len = length(normal_raw);
    vec3 normal = normal_len > 1e-5 ? normal_raw / normal_len : vec3(0.0, 0.0, 1.0);
    vec3 light_raw = gl_NormalMatrix * u_sun_dir.xyz;
    float light_len = length(light_raw);
    vec3 light_dir = light_len > 1e-5 ? light_raw / light_len : vec3(0.0, 0.0, 1.0);
    v_ndotl = max(dot(normal, light_dir), 0.0);
    v_world_pos = gl_Vertex.xyz;
    v_world_norm = gl_Normal;
    v_color = gl_Color;
    v_uv = gl_MultiTexCoord0.st;
    v_eye_depth = length((gl_ModelViewMatrix * gl_Vertex).xyz);
    gl_Position = ftransform();
}
"""

@lru_cache(maxsize=2048)
def _doodad_light(path: str):
    path = path.lower()
    if any(k in path for k in ("gothicbronzebrazier", "soul", "celestial", "frost", "ice", "crystal", "arcane",
                               "fountain", "obelisk", "shrine", "portal", "pylon", "throne")):
        return (.20, .62, .86), 460., 132.
    if "void" in path:
        return (.44, .26, .82), 440., 120.
    if any(k in path for k in ("torch", "brazier", "fire", "lantern", "lamp", "candelabra", "flame")):
        return (.86, .46, .18), 440., 120.
    return None


_D4_HEROES = frozenset(f"H{i:03d}" for i in range(1, 16))
_D4_LIGHT_UNIFORMS = ("u_eye_pos", "u_time", "u_pt_count", "u_pt_pos_rad[0]", "u_pt_col_int[0]")
_D4_ENV_UNIFORMS = ("u_sun_dir", "u_mist_density", "u_fog_color", "u_fog_density", "u_fog_start_end", "u_fog_height_params") + pipeline.LIGHT_NAMES
_D4_LIGHTING = pipeline.GRADE + pipeline.SHADOW + """
uniform vec3 u_eye_pos;
uniform float u_time;
uniform int u_pt_count;
uniform vec4 u_pt_pos_rad[16], u_pt_col_int[16];
uniform vec3 u_sky_ambient, u_ground_ambient, u_sun_color;
uniform vec4 u_sun_dir, u_fog_color;
uniform float u_fog_density, u_mist_density;
uniform vec2 u_fog_start_end;
uniform vec3 u_fog_height_params;

vec3 safeDir(vec3 delta){
    return delta/max(length(delta),0.00001);
}
vec3 applyD4HeightFog(vec3 rgb, vec3 pos){
    float dist = length(u_eye_pos-pos);
    float d = max(0.0,dist-u_fog_start_end.x);
    float rangeZ = u_fog_start_end.y-u_fog_start_end.x;
    float height = 0.30+0.70*exp(-max(0.0,pos.z-u_fog_height_params.x)*u_fog_height_params.y*0.72);
    float linearFog=rangeZ>1. ? clamp(d*height/rangeZ,0.,1.) : 0.;
    float extinction=d*u_fog_density+dist*u_mist_density*.00011;
    float a = min(1.-(1.-linearFog)*exp(-height*extinction),
                  clamp(u_fog_height_params.z,0.0,0.92));
    float mu = clamp(dot(safeDir(pos-u_eye_pos),safeDir(u_sun_dir.xyz)),0.0,1.0);
    vec3 haze = u_fog_color.rgb*(1.0+0.18*pow(mu,4.0));
    return mix(rgb,haze,a);
}

vec3 ggx(vec3 n, vec3 v, vec3 l, vec3 color, float rough, float metal,
         float diffuseGain, float specGain) {
    vec3 h = safeDir(v+l);
    float nl = max(dot(n,l),0.0), nv = max(dot(n,v),0.001);
    float nh = max(dot(n,h),0.0);
    float a2 = rough*rough*rough*rough;
    float d = nh*nh*(a2-1.0)+1.0;
    float D = a2 / (3.141593*d*d);
    float k = (rough+1.0)*(rough+1.0)*0.125;
    float G = nl/(nl*(1.0-k)+k) * nv/(nv*(1.0-k)+k);
    vec3 F = mix(vec3(0.04),color,metal);
    F += (1.0-F)*pow(1.0-clamp(dot(v,h),0.0,1.0),5.0);
    return nl*(diffuseGain*(1.0-F)*(1.0-metal)*color/3.141593
               + specGain*D*G*F/max(4.0*nl*nv,0.0001));
}
float pointFalloff(float dist, float radius) {
    float r = max(radius, 1.0);
    float x = (dist * dist) / (r * r);
    if (x >= 1.0) return 0.0;
    float w = 1.0 - x;
    return (w * w) / (1.0 + 2.8 * x);
}
vec3 lighting(vec3 pos, vec3 n, vec3 v, vec3 color, float rough, float metal, float ao, float wetStone) {
    vec3 sun = safeDir(u_sun_dir.xyz);
    vec3 horizon = mix(u_ground_ambient, u_sky_ambient, 0.52) * vec3(1.06, 1.0, 0.93);
    vec3 ambient = mix(horizon, n.z >= 0.0 ? u_sky_ambient : u_ground_ambient,
                       smoothstep(0.0, 1.0, abs(n.z)));
    vec3 result = color * (1.0 - metal) * ambient * ao;
    result += visibility(pos) * u_sun_color * ggx(n, v, sun, color, rough, metal, 1.0, 1.0);
    result += color * (1.0 - metal) * u_sun_color *
              (0.11 * clamp(0.35 + 0.65 * dot(n, sun), 0.0, 1.0) * mix(0.55, 1.0, clamp(ao, 0.0, 1.0)));
    // Compress the moon's reflection before adding local lights. Keep the
    // GGX peak from clipping all three channels together under ACES.
    if(wetStone > 0.0){
        result *= mix(vec3(1.0),vec3(0.53,0.60,0.69),wetStone);
        float peak = max(result.r,max(result.g,result.b));
        result /= 1.0 + wetStone*max(peak-0.09,0.0)/0.52;
    }
    for(int i=0;i<16;i++){
        if(i>=u_pt_count) break;
        vec3 delta = u_pt_pos_rad[i].xyz-pos;
        float dist = length(delta);
        float fall = pointFalloff(dist, u_pt_pos_rad[i].w);
        if(fall>0.0) result += u_pt_col_int[i].rgb*u_pt_col_int[i].w*fall*
            ggx(n, v, delta / max(dist, 0.001), color, rough, metal, 1.75, mix(0.80, 1.75, 1.0 - rough));
    }
    return result;
}
vec3 finishColor(vec3 x, vec3 pos){
    x=applyD4HeightFog(max(x,vec3(0.)),pos);
    return u_hdr_output>.5 ? x : pow(grade(x),vec3(1./2.2));
}
"""

_DIABLO4_WATER_VERTEX_SHADER = """
#version 120
varying vec3 v_pos;
varying vec4 v_water;
void main(){
    v_pos = gl_Vertex.xyz;
    v_water = gl_Color;
    gl_Position = ftransform();
}
"""
_DIABLO4_WATER_FRAGMENT_SHADER = """
#version 120
""" + _D4_LIGHTING + """
uniform vec3 u_water_params;
varying vec3 v_pos;
varying vec4 v_water;
void main(){
    vec2 p = v_pos.xy;
    vec4 phase = vec4(dot(p,vec2(0.018,0.009)),dot(p,vec2(-0.013,0.031)),
                      dot(p,vec2(0.062,-0.023)),dot(p,vec2(0.047,0.084)))
                 + u_time*vec4(0.83,-1.17,1.63,-2.12);
    vec4 wave = cos(phase);
    vec2 slope = vec2(dot(wave,vec4(0.052,-0.017,0.027,0.011)),
                      dot(wave,vec4(0.026,0.041,-0.010,0.020)));
    vec3 n = normalize(vec3(slope*u_water_params.y,1.0));
    vec3 v = safeDir(u_eye_pos-v_pos), r = reflect(-v,n);
    float nv = clamp(dot(n,v),0.0,1.0);
    float fresnel = 0.032+0.968*pow(1.0-nv,5.0);
    float depth = clamp(v_water.a,0.0,1.0);
    float absorb = 1.0-exp(-2.4*depth/max(0.1,u_water_params.x));
    vec3 body = mix(v_water.rgb*vec3(0.24,0.41,0.48),vec3(0.005,0.019,0.036),absorb);
    vec3 sky = mix(u_fog_color.rgb,u_sky_ambient,smoothstep(0.0,0.75,r.z));
    sky += vec3(0.52,0.69,1.0)*pow(max(dot(r,normalize(vec3(0.38,-0.4,0.82))),0.0),48.0);
    vec3 lit = mix(body,sky,fresnel);
    lit += visibility(v_pos)*u_sun_color*pow(max(dot(r,safeDir(u_sun_dir.xyz)),0.0),168.0)*0.72;
    for(int i=0;i<16;i++){
        if(i>=u_pt_count) break;
        vec3 delta = u_pt_pos_rad[i].xyz-v_pos;
        float fall = pointFalloff(length(delta), u_pt_pos_rad[i].w);
        lit += u_pt_col_int[i].rgb*u_pt_col_int[i].w*fall*
               pow(max(dot(r,safeDir(delta)),0.0),64.0);
    }
    float foam = (1.0-smoothstep(0.16,0.58,depth))*u_water_params.z*
                 smoothstep(0.2,1.7,wave.x+wave.y+0.6*wave.w);
    lit += vec3(0.38,0.53,0.59)*foam;
    gl_FragColor = vec4(finishColor(lit,v_pos),clamp(depth+0.32*fresnel+0.24*foam,0.0,1.0));
}
"""

_DIABLO4_GLB_VERTEX_SHADER = """
#version 120
uniform mat3 u_view_to_world;
uniform vec3 u_eye_pos;
varying vec3 v_pos, v_norm;
varying vec2 v_uv;
void main(){
    v_pos = u_eye_pos + u_view_to_world*(gl_ModelViewMatrix*gl_Vertex).xyz;
    v_norm = normalize(u_view_to_world*gl_NormalMatrix*gl_Normal);
    v_uv = gl_MultiTexCoord0.xy;
    gl_FrontColor = gl_BackColor = gl_Color;
    gl_Position = ftransform();
}
"""
_UNIT_EFFECTS = """
    vec3 tint = u_unit_fx_color.rgb;
    float frost = u_unit_fx0.y, stone = u_unit_fx0.z;
    vec3 base = pow(albedo.rgb,vec3(2.2));
    base = mix(base,vec3(0.19,0.45,0.77)*tint+0.18*base,frost);
    base = mix(base,vec3(dot(base,vec3(0.3,0.59,0.11)))*tint,stone);
    mr = mix(mr,vec2(0.22,0.12),frost);
    mr = mix(mr,vec2(0.94,0.0),stone);
    vec3 lit = lighting(v_pos,n,v,base,clamp(mr.x,0.09,1.0),mr.y,1.0,0.0);
    if(u_unit_fx0.w>0.0 && u_unit_fx1.z>0.0){
        float noise = fract(sin(dot(floor(v_uv*128.0),vec2(12.9898,78.233)))*43758.5453);
        float edge = noise-u_unit_fx1.z;
        if(edge<0.0) discard;
        lit += tint*3.0*u_unit_fx0.w*(1.0-smoothstep(0.0,0.09,edge));
    }
    float rim = pow(1.0-clamp(dot(n,v),0.0,1.0),2.6);
    float sweep = fract(v_uv.y+0.32*v_uv.x-u_time*0.67);
    lit += tint*(2.4*u_unit_fx0.x+rim*(1.8*u_unit_fx1.x+0.48*frost)
                 +u_unit_fx1.y*(1.0-smoothstep(0.0,0.14,abs(sweep-0.5))));
    vec3 reflected=mix(u_ground_ambient,u_sky_ambient,clamp(n.z*.5+.5,0.,1.));
    lit += reflected*rim*(.12+.48*base);
"""
_DIABLO4_GLB_FRAGMENT_SHADER = """
#version 120
""" + _D4_LIGHTING + """
uniform sampler2D u_base, u_normal, u_mr;
uniform vec2 u_factors;
uniform vec4 u_unit_fx0, u_unit_fx1, u_unit_fx_color;
varying vec3 v_pos, v_norm;
varying vec2 v_uv;
void main(){
    vec4 albedo = texture2D(u_base,v_uv);
    vec2 mr = texture2D(u_mr,v_uv).gb*u_factors;
    vec3 n = normalize(v_norm), v = normalize(u_eye_pos-v_pos);
    vec3 dx = dFdx(v_pos), dy = dFdy(v_pos);
    vec2 ux = dFdx(v_uv), uy = dFdy(v_uv);
    vec3 t = cross(dy,n)*ux.x + cross(n,dx)*uy.x;
    vec3 b = cross(dy,n)*ux.y + cross(n,dx)*uy.y;
    vec3 tn = texture2D(u_normal,v_uv).xyz*2.0-1.0;
    n = normalize(n*tn.z + (t*tn.x+b*tn.y)*inversesqrt(max(max(dot(t,t),dot(b,b)),1e-12)));
""" + _UNIT_EFFECTS + """
    vec3 s = albedo.rgb;
    float runeCyan = smoothstep(0.16,0.54,min(s.g,s.b)-s.r)*smoothstep(0.42,0.95,s.b);
    float runeCore = runeCyan*smoothstep(0.70,0.98,s.g);
    float runeAmber = smoothstep(0.48,0.85,s.r-s.b)*smoothstep(0.55,0.90,s.g)
                      *smoothstep(0.80,1.0,s.r);
    lit += (vec3(0.04,0.86,1.85)*runeCyan + vec3(0.48,1.12,1.55)*runeCore
            + vec3(1.9,0.72,0.11)*runeAmber)*(1.0-stone);
    gl_FragColor = vec4(finishColor(lit,v_pos),albedo.a*gl_Color.a);
}
"""

_HDR_SPRITE_VERTEX = """
#version 120
varying vec4 v_rgba;
varying vec2 v_uv;
void main(){
    gl_Position = ftransform();
    v_rgba = gl_Color;
    v_uv = gl_MultiTexCoord0.xy;
}
"""
_HDR_SPRITE_FRAGMENT = """
#version 120
varying vec4 v_rgba;
varying vec2 v_uv;
uniform sampler2D u_sprite;
uniform float u_textured, u_gain;
void main(){
    vec4 c = v_rgba;
    if(u_textured > 0.5) c *= texture2D(u_sprite,v_uv);
    gl_FragColor = vec4(c.rgb*c.rgb*u_gain,c.a);
}
"""

_DIABLO4_TERRAIN_FRAGMENT_SHADER = """
#version 120
""" + _D4_LIGHTING + """
uniform sampler2D u_terrain_texture;
uniform float u_d4_pom_enabled;
uniform float u_d4_splat_active, u_d4_is_cliff, u_d4_cliff_slice;
uniform vec4 u_d4_map_bounds;
uniform vec2 u_d4_splat_size, u_d4_atlas_grid;
uniform float u_d4_atlas_tile_px;
uniform sampler2D u_d4_splat_tex, u_d4_atlas_tex;
uniform vec4 u_d4_biome_p0[64];
uniform vec4 u_d4_biome_p1[64];
uniform sampler2D u_d4_nh_atlas_tex, u_d4_orm_atlas_tex;
varying vec3 v_world_pos;
varying vec3 v_world_norm;
uniform vec3 u_shadow_tint;
uniform vec3 u_brazier_fill;
uniform float u_shadow_strength;
uniform float u_wetness_specular;
varying vec4 v_color;
varying vec2 v_uv;
varying float v_ndotl;
varying float v_eye_depth;
struct Surface { vec3 color; vec3 normal; vec4 orm; float height; vec3 glow; };
float hash21(vec2 p){
    vec3 q = fract(p.xyx*vec3(0.1031,0.1030,0.0973));
    q += dot(q,q.yzx+33.33);
    return fract((q.x+q.y)*q.z);
}
float field(vec2 p){
    vec2 i=floor(p), f=fract(p);
    f=f*f*(3.0-2.0*f);
    return mix(mix(hash21(i),hash21(i+vec2(1,0)),f.x),
               mix(hash21(i+vec2(0,1)),hash21(i+1.0),f.x),f.y);
}
float fbm(vec2 p){
    return 0.57*field(p)+0.29*field(p*2.07+13.0)+0.14*field(p*4.19-5.0);
}
Surface combine(Surface a, Surface b, float w){
    return Surface(mix(a.color,b.color,w),mix(a.normal,b.normal,w),mix(a.orm,b.orm,w),
                   mix(a.height,b.height,w),mix(a.glow,b.glow,w));
}
Surface tile(float id, vec2 p, float angle){
    float c=cos(angle), s=sin(angle);
    mat2 rot=mat2(c,s,-s,c);
    vec2 cell=vec2(mod(id,u_d4_atlas_grid.x),floor(id/u_d4_atlas_grid.x));
    vec2 coord=rot*p;
    float depth=u_d4_biome_p0[int(id)].w*(1.-smoothstep(1900.,4300.,v_eye_depth));
    if(u_d4_pom_enabled>.5 && depth>.001 && u_d4_is_cliff<.5){
        vec3 view=safeDir(u_eye_pos-v_world_pos);
        vec2 stepUV=rot*view.xy/max(view.z,.35)*depth*.2;
        float prev=0.;
        for(int k=0;k<=5;k++){
            vec2 sampleUV=(1.+fract(coord)*(u_d4_atlas_tile_px-2.))/u_d4_atlas_tile_px;
            float gap=1.-texture2D(u_d4_nh_atlas_tex,(cell+sampleUV)/u_d4_atlas_grid).a-float(k)*.2;
            if(gap<=0.){
                coord+=stepUV*(-gap/max(prev-gap,.00001));
                break;
            }
            prev=gap;
            coord-=stepUV;
        }
    }
    vec2 local=(vec2(1.0)+fract(coord)*(u_d4_atlas_tile_px-2.0))/u_d4_atlas_tile_px;
    vec2 uv=(cell+local)/u_d4_atlas_grid;
    vec4 nh=texture2D(u_d4_nh_atlas_tex,uv);
    vec3 normal=nh.xyz*2.0-1.0;
    normal.xy=normal.xy*rot;
    return Surface(pow(texture2D(u_d4_atlas_tex,uv).rgb,vec3(2.2)),normal,
                   texture2D(u_d4_orm_atlas_tex,uv),nh.a,vec3(0.0));
}
Surface hexLayer(float id, vec2 p){
    vec2 g=vec2(p.x-p.y*0.57735027,p.y*1.15470054);
    vec2 i=floor(g), f=fract(g);
    float flip=step(1.0,f.x+f.y);
    vec2 origin=i+flip;
    vec2 w=mix(f,1.0-f,flip);
    float dir=1.0-2.0*flip;
    Surface a=tile(id,p,6.283185*hash21(origin));
    Surface b=tile(id,p,6.283185*hash21(origin+vec2(dir,0)));
    Surface c=tile(id,p,6.283185*hash21(origin+vec2(0,dir)));
    return combine(combine(a,b,w.x/max(1.0-w.y,0.00001)),c,w.y);
}
vec3 terrainNormal(){
    if(u_d4_is_cliff < 0.5) return normalize(v_world_norm);
    vec3 geom = normalize(gl_FrontFacing ? v_world_norm : -v_world_norm);
    return dot(geom,u_eye_pos-v_world_pos)<0.0 ? -geom : geom;
}
Surface biome(float id, bool triplanar){
    id=clamp(id,0.0,63.0);
    vec4 params=u_d4_biome_p0[int(id)], tint=u_d4_biome_p1[int(id)];
    vec3 p=v_world_pos*params.x;
    vec3 n=terrainNormal();
    Surface m;
    if(triplanar){
        vec3 w=pow(abs(n),vec3(4.0));
        w/=dot(w,vec3(1.0));
        // Keep Z vertical on both wall axes and mirror U with the tangent basis.
        vec3 side=mix(vec3(-1.0),vec3(1.0),step(vec3(0.0),n));
        Surface x=tile(id,p.yz*vec2(side.x,1.0),0.0);
        Surface y=tile(id,p.xz*vec2(-side.y,1.0),0.0);
        Surface z=tile(id,p.xy*vec2(side.z,1.0),0.0);
        x.normal=vec3(x.normal.z*side.x,x.normal.x*side.x,x.normal.y);
        y.normal=vec3(-y.normal.x*side.y,y.normal.z*side.y,y.normal.y);
        z.normal*=vec3(side.z,1.0,side.z);
        m=combine(combine(x,y,w.y/max(w.x+w.y,0.00001)),z,w.z);
    }else{
        if(id==0.0 || (id>=6.0 && id<=9.0)){
            m=tile(id,p.xy,0.0);
            m.color*=0.70+0.53*fbm(v_world_pos.xy*0.00074);
        }else{
            m=combine(hexLayer(id,p.xy),hexLayer(id,p.xy*1.43+17.3),0.32);
        }
        m.normal=normalize(n*max(0.1,m.normal.z)+vec3(m.normal.xy*1.55,0.0));
    }
    m.orm.a*=params.z;
    if(params.y==1.0){
        vec3 rawSrgb = pow(max(m.color, vec3(1e-6)), vec3(1.0 / 2.2));
        float magma = smoothstep(0.24, 0.72, rawSrgb.r - rawSrgb.b) * smoothstep(0.32, 0.85, rawSrgb.r);
        float phase = fbm(v_world_pos.xy / 90.0);
        float pulse = 0.80 + 0.25 * sin(u_time * 2.4 + phase * 6.283185);
        m.glow = vec3(3.6, 1.15, 0.16) * magma * magma * pulse;
        m.orm.a *= (1.0 - magma);
    }
    float ridge = clamp(tint.w,0.0,1.0);
    m.color *= tint.rgb;
    m.color *= mix(1.0 - ridge, 1.0 + ridge * 1.1, smoothstep(0.20, 0.78, m.height));
    if(params.y==2.0) m.glow=vec3(0.04,0.84,1.8)*smoothstep(0.12,0.8,m.color.b)*(1.0+0.2*sin(u_time*1.6));
    if(params.y==3.0){
        m.color*=vec3(0.86,0.95,1.12);
        m.glow=vec3(0.58,0.76,1.0)*step(0.988,hash21(floor(p.xy*154.0)))*max(0.0,sin(u_time*3.0+p.y));
    }
    return m;
}

vec4 corner(vec2 center) {
    vec4 s = texture2D(u_d4_splat_tex, center / u_d4_splat_size);
    return vec4(floor(s.rg * 255.0 + 0.5), s.ba);
}

Surface groundMaterial() {
    vec2 worldXY = v_world_pos.xy;
    vec2 warp = vec2(field(worldXY*0.004),field(worldXY*0.004+31.0))-0.5;
    warp += 0.34*(vec2(field(worldXY*0.018+7.0),field(worldXY*0.018-5.0))-0.5);
    vec2 uv = (worldXY-u_d4_map_bounds.xy)*u_d4_map_bounds.zw + warp*0.82/u_d4_splat_size;
    vec2 sp = uv * u_d4_splat_size - 0.5;
    vec2 center = floor(sp) + 0.5;
    vec2 f = fract(sp);
    vec4 a = corner(center);
    vec4 b = corner(center + vec2(1.0, 0.0));
    vec4 c = corner(center + vec2(0.0, 1.0));
    vec4 d = corner(center + vec2(1.0));
    vec4 bilinear = vec4(1.0-f.x, f.x, 1.0-f.x, f.x) * vec4(1.0-f.y, 1.0-f.y, f.y, f.y);
    vec4 p = vec4(a.x,b.x,c.x,d.x), q = vec4(a.y,b.y,c.y,d.y);
    vec4 wq = bilinear * vec4(a.z,b.z,c.z,d.z);
    vec4 wp = bilinear - wq;
    vec2 first = vec2(-1.0, 0.0), second = first;
    for (int i = 0; i < 4; ++i) {
        for (int j = 0; j < 2; ++j) {
            float id = (j == 0) ? p[i] : q[i];
            float w = dot(wp, vec4(equal(p, vec4(id)))) + dot(wq, vec4(equal(q, vec4(id))));
            if (id != first.x && id != second.x) {
                if (w > first.y) {
                    second = first;
                    first = vec2(id, w);
                } else if (w > second.y) second = vec2(id, w);
            }
        }
    }
    Surface result=biome(first.x,false);
    if(second.y>0.0){
        Surface other=biome(second.x,false);
        float blend1=second.y/(first.y+second.y);
        float hBlend=smoothstep(-0.14,0.14,(blend1-0.5)*1.38+(other.height-result.height)*0.56);
        result=combine(result,other,hBlend);
    }
    float detail=dot(bilinear,vec4(a.w,b.w,c.w,d.w))-128.0/255.0;
    result.orm.a=clamp(result.orm.a+detail*2.0,0.0,1.0);
    return result;
}
float nearbyWeight(vec4 s, float id){
    return (s.x==id ? 1.0-s.z : 0.0)+(s.y==id ? s.z : 0.0);
}

Surface cliffMaterial(){
    vec3 geom=terrainNormal();
    float h_frac=clamp(v_color.g,0.0,1.0);
    float lip_prox=clamp(v_color.b,0.0,1.0);
    float lastSlice=min(63.0,max(0.0,u_d4_atlas_grid.x*u_d4_atlas_grid.y-1.0));
    Surface cliff=biome(clamp(u_d4_cliff_slice,0.0,lastSlice),true);
    vec2 xy=v_world_pos.xy;
    float weather=fbm(xy*0.004+v_world_pos.z*0.002);
    float streak=field(xy*0.085+v_world_pos.z*0.0015);
    cliff.color*=vec3(.98,1.,1.05)*(.92+.25*weather);
    cliff.color*=1.0-0.24*smoothstep(0.48,0.90,streak);
    float groove=1.0-smoothstep(0.01,0.095,abs(h_frac-0.77));
    float foot=1.0-smoothstep(0.0,0.22,h_frac);
    float eave=1.0-smoothstep(0.0,0.065,abs(h_frac-0.86));
    float occlusion=1.0-0.38*groove-0.22*eave-0.34*foot;
    cliff.orm.r=mix(.28,1.,cliff.orm.r*occlusion);
    cliff.color*=mix(.86,1.,occlusion);

    vec2 outward=geom.xy/max(length(geom.xy),0.0001);
    vec2 probe=(xy+72.0*outward-u_d4_map_bounds.xy)*u_d4_map_bounds.zw;
    vec4 nearTile=corner(floor(probe*u_d4_splat_size)+0.5);
    float lava=nearbyWeight(nearTile,5.0)*pow(1.0-h_frac,2.1);
    float snow=(nearbyWeight(nearTile,2.0)+nearbyWeight(nearTile,3.0))
               *smoothstep(0.05,0.72,geom.z)*(0.38+0.56*weather);
    float moss=nearbyWeight(nearTile,4.0)*smoothstep(0.27,0.68,weather)
               *smoothstep(0.3,0.68,h_frac)*(1.0-smoothstep(0.78,0.94,h_frac));
    cliff.color=mix(cliff.color,vec3(0.032,0.061,0.025),moss);
    cliff.color=mix(cliff.color,vec3(0.55,0.68,0.82),snow);
    float crack=1.0-smoothstep(0.14,0.61,cliff.height);
    cliff.color*=1.0-0.44*lava;
    cliff.glow+=vec3(1.15,0.22,0.032)*lava*(0.28+0.55*crack+0.20*clamp(-cliff.normal.z,0.0,1.0));
    if(geom.z>0.54){
        Surface ground=groundMaterial();
        float copingW=smoothstep(0.32,0.82,lip_prox+(cliff.height-ground.height)*0.34);
        cliff=combine(ground,cliff,copingW);
    }
    float crest=smoothstep(0.87,0.99,h_frac)*smoothstep(0.25,0.82,lip_prox);
    float bevel=crest*(0.42+0.58*weather);
    cliff.color*=1.0+0.24*bevel-0.09*groove-0.08*foot;
    cliff.orm.g=mix(cliff.orm.g,0.29,bevel);
    cliff.glow+=vec3(0.025,0.032,0.041)*bevel;
    return cliff;
}
vec3 shadeTerrain(Surface m){
    vec3 pos=v_world_pos, v=normalize(u_eye_pos-pos);
    vec2 p=pos.xy*0.007*1.05;
    float wet=0.84*clamp(m.orm.a,0.0,1.0);
    float pool=smoothstep(0.34,0.69,wet+0.42*(fbm(p)-0.5)+0.55*(0.5-m.height))
              *smoothstep(0.72,0.98,terrainNormal().z);
    float rough = mix(mix(clamp(m.orm.g, 0.64, 0.78), 0.56, clamp(wet, 0.0, 1.0)), 0.18, pool);
    vec2 ripple=sin(p*vec2(17.0,24.0)+u_time*vec2(1.3,-1.7))*0.018;
    vec3 n=normalize(mix(m.normal,vec3(ripple,1.0),pool*0.84));
    if(u_d4_is_cliff>0.5 && dot(n,v)<0.0) n=-n;
    float wetStone=max(pool,smoothstep(0.0,0.72,wet));
    vec3 stone=m.color*(1.0-0.34*wet)*(1.0-0.15*pool);
    float ao = m.orm.r * mix(0.74, 1.0, smoothstep(0.03, 0.48, m.height));
    vec3 lit=lighting(pos,n,v,stone,rough,m.orm.b,ao,wetStone);
    if(u_d4_is_cliff>.5){
        float rim=pow(1.-clamp(dot(n,v),0.,1.),3.);
        lit+=u_sky_ambient*(stone*.54+rim*.14);
    }
    vec3 r=reflect(-v,n);
    float clouds=fbm(r.xy*3.1/max(0.18,r.z)+vec2(u_time*0.017,0.0));
    float moon=pow(max(dot(r,safeDir(u_sun_dir.xyz)),0.0),112.0);
    vec3 sky=u_sky_ambient*(0.22+0.78*clouds)+u_sun_color*visibility(pos)*moon*smoothstep(0.22,0.71,clouds)*3.0;
    float coat=0.04+0.96*pow(1.0-clamp(dot(n,v),0.0,1.0),5.0);
    lit+=0.60*sky*coat*(wet+pool*2.2)*smoothstep(-0.1,0.18,r.z);
    return finishColor(lit+m.glow,pos);
}
void main() {
    if (u_d4_splat_active > 0.5) {
        Surface m;
        float fade=1.0;
        if(u_d4_is_cliff>0.5){
            m=cliffMaterial();
            fade=clamp(v_color.r,0.03,1.0);
        }else m=groundMaterial();
        gl_FragColor=vec4(shadeTerrain(m)*fade,v_color.a);
        return;
    }
    vec4 texel = texture2D(u_terrain_texture, v_uv);
    float wetness = 1.0;
    vec3 base = texel.rgb * ((u_d4_is_cliff > 0.5) ? v_color.rrr : v_color.rgb);
    float green_cap = max(base.r, base.b) * 1.18 + 0.02;
    base.g = min(base.g, green_cap);
    float shadow = clamp(1.0 - v_ndotl, 0.0, 1.0) * clamp(u_shadow_strength, 0.0, 1.0);
    base = mix(base, base * u_shadow_tint, shadow * 0.42);
    base += u_brazier_fill * (0.035 + shadow * 0.085);
    float wet_spec = clamp(u_wetness_specular, 0.0, 2.0) * pow(max(v_ndotl, 0.0), 8.0) * 0.12;
    base += vec3(0.20, 0.30, 0.46) * wet_spec * wetness;
    vec3 lit=lighting(v_world_pos,terrainNormal(),safeDir(u_eye_pos-v_world_pos),
                      pow(max(base,vec3(0.)),vec3(2.2)),.6,0.,1.,0.);
    gl_FragColor=vec4(finishColor(lit,v_world_pos),texel.a*v_color.a);
}
"""


class _MdxLayerState(NamedTuple):
    mode: int
    unlit: bool
    two_sided: bool
    no_depth_test: bool
    no_depth_set: bool
    sphere_env: bool = False
    layer_idx: int = 0
    unfogged: bool = False


# 魔兽3 常用地表代码 -> MPQ 原版 BLP1 贴图路径映射
_TILE_CODE_TO_BLP: Dict[str, str] = {
    "Ldrt": r"TerrainArt\LordaeronSummer\Lords_Dirt.blp",
    "Ldro": r"TerrainArt\LordaeronSummer\Lords_DirtRough.blp",
    "Ldrg": r"TerrainArt\LordaeronSummer\Lords_DirtGrass.blp",
    "Lrok": r"TerrainArt\LordaeronSummer\Lords_Rock.blp",
    "Lgrs": r"TerrainArt\LordaeronSummer\Lords_Grass.blp",
    "Lgrd": r"TerrainArt\LordaeronSummer\Lords_GrassDark.blp",
    "Adrt": r"TerrainArt\Ashenvale\Ashen_Dirt.blp",
    "Agrs": r"TerrainArt\Ashenvale\Ashen_Grass.blp",
    "Arck": r"TerrainArt\Ashenvale\Ashen_Rock.blp",
    "Bdrt": r"TerrainArt\Barrens\Barrens_Dirt.blp",
    "Bgrr": r"TerrainArt\Barrens\Barrens_Grass.blp",
    "Cdrt": r"TerrainArt\Felwood\Felwood_Dirt.blp",
    "Cgrs": r"TerrainArt\Felwood\Felwood_Grass.blp",
    "Fdrt": r"TerrainArt\LordaeronFall\Lordf_Dirt.blp",
    "Fgrs": r"TerrainArt\LordaeronFall\Lordf_Grass.blp",
    "Wdrt": r"TerrainArt\LordaeronWinter\Lordw_Dirt.blp",
    "Wsnw": r"TerrainArt\LordaeronWinter\Lordw_Snow.blp",
    "Wgrs": r"TerrainArt\LordaeronWinter\Lordw_Grass.blp",
    "Vdrt": r"TerrainArt\Village\Village_Dirt.blp",
    "Vgrs": r"TerrainArt\Village\Village_GrassShort.blp",
    "Ydrt": r"TerrainArt\Cityscape\City_Dirt.blp",
    "Ysqd": r"TerrainArt\Cityscape\City_SquareTiles.blp",
    "Ddrt": r"TerrainArt\Dungeon\Cave_Dirt.blp",
    "__cliff__": r"ReplaceableTextures\Cliff\Cliff0.blp",
    "__cliff_rock__": r"TerrainArt\LordaeronSummer\Lords_Dirt.blp",
    "__blight__": r"TerrainArt\Blight\Lords_Blight.blp",
    "__water__": r"ReplaceableTextures\Water\Water00.blp",
}


def _parse_cliff_mdx_raw(raw: bytes) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """解析魔兽原版 Doodads\\Terrain\\Cliffs\\CliffsXXXX0.mdx，返回展开后的 (verts, norms, uvs)。"""
    import struct
    if not raw or len(raw) < 16 or raw[:4] != b"MDLX":
        return None
    off = 4
    total = len(raw)
    all_v, all_n, all_uv = [], [], []
    while off + 8 <= total:
        tag = raw[off : off + 4]
        sz = struct.unpack_from("<I", raw, off + 4)[0]
        chunk = raw[off + 8 : off + 8 + sz]
        off += 8 + sz
        if tag != b"GEOS":
            continue
        p = 0
        while p + 4 <= len(chunk):
            gsz = struct.unpack_from("<I", chunk, p)[0]
            if gsz <= 8 or p + gsz > len(chunk):
                break
            gc = chunk[p : p + gsz]
            p += gsz
            try:
                pos = 4
                if gc[pos : pos + 4] != b"VRTX":
                    continue
                vc = struct.unpack_from("<I", gc, pos + 4)[0]
                verts = np.frombuffer(gc, dtype="<f4", count=vc * 3, offset=pos + 8).reshape(vc, 3).copy()
                pos += 8 + vc * 12
                norms = None
                if gc[pos : pos + 4] == b"NRMS":
                    nc = struct.unpack_from("<I", gc, pos + 4)[0]
                    norms = np.frombuffer(gc, dtype="<f4", count=nc * 3, offset=pos + 8).reshape(nc, 3).copy()
                    pos += 8 + nc * 12
                if gc[pos : pos + 4] == b"PTYP":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0] * 4
                if gc[pos : pos + 4] == b"PCNT":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0] * 4
                if gc[pos : pos + 4] != b"PVTX":
                    continue
                ic = struct.unpack_from("<I", gc, pos + 4)[0]
                idx = np.frombuffer(gc, dtype="<u2", count=ic, offset=pos + 8).astype(np.int32)
                pos += 8 + ic * 2
                if gc[pos : pos + 4] == b"GNDX":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0]
                if gc[pos : pos + 4] == b"MTGC":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0] * 4
                if gc[pos : pos + 4] == b"MATS":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0] * 4
                pos += 12 + 28
                ext_cnt = struct.unpack_from("<I", gc, pos)[0]
                pos += 4 + ext_cnt * 28
                uvs = None
                if pos + 8 <= len(gc) and gc[pos : pos + 4] == b"UVAS":
                    pos += 8
                    if pos + 8 <= len(gc) and gc[pos : pos + 4] == b"UVBS":
                        uc = struct.unpack_from("<I", gc, pos + 4)[0]
                        uvs = np.frombuffer(gc, dtype="<f4", count=uc * 2, offset=pos + 8).reshape(uc, 2).copy()
                if uvs is None:
                    uvs = np.zeros((vc, 2), dtype=np.float32)
                if norms is None:
                    norms = np.tile(np.array([0.0, 0.0, 1.0], dtype=np.float32), (vc, 1))
                all_v.append(verts[idx])
                all_n.append(norms[idx])
                all_uv.append(uvs[idx])
            except Exception:
                continue
    if not all_v:
        return None
    return (
        np.ascontiguousarray(np.concatenate(all_v, axis=0), dtype=np.float32),
        np.ascontiguousarray(np.concatenate(all_n, axis=0), dtype=np.float32),
        np.ascontiguousarray(np.concatenate(all_uv, axis=0), dtype=np.float32),
    )


def _hex_to_rgb_f(h: str) -> Tuple[float, float, float]:
    s = h.lstrip("#")
    if len(s) == 6:
        return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)
    return (0.96, 0.62, 0.04)


def _number(value, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError):
        return default


def _rgb(values) -> Tuple[float, float, float]:
    r, g, b = (min(255.0, max(0.0, _number(v, 255.0))) / 255.0 for v in values)
    return r, g, b


def _parse_doodad_vert_color(meta: Dict[str, str], variation: int) -> Tuple[float, float, float]:
    colors = (meta.get("vert_colors") or "").strip(";").split(";")
    parts = colors[max(0, min(variation, len(colors) - 1))].split(",")
    if len(parts) == 3 and all(math.isfinite(_number(v, math.nan)) for v in parts):
        return _rgb(parts)
    return _rgb(meta.get(k) for k in ("color_r", "color_g", "color_b"))


def _parse_pitch_roll(meta: Dict[str, str]) -> Tuple[float, float]:
    def angle(key):
        v = _number(meta.get(key))
        return math.radians(v) if abs(v) > 3.2 else v
    return angle("max_pitch"), angle("max_roll")


def _cliff_lattice():
    """15 unique vertices and 16 consistently wound faces per source triangle."""
    nodes = [(i, j) for i in range(5) for j in range(5-i)]
    index = {pair: k for k, pair in enumerate(nodes)}
    faces = []
    for i, j in nodes:
        if i+j < 4:
            faces.append((index[i, j], index[i+1, j], index[i, j+1]))
        if i+j < 3:
            faces.append((index[i+1, j], index[i+1, j+1], index[i, j+1]))
    weights = np.array([(4-i-j, i, j) for i, j in nodes], np.float32) * 0.25
    return weights, np.asarray(faces, np.intp).ravel()


_CLIFF_WEIGHTS, _CLIFF_INDICES = _cliff_lattice()


def _cliff_unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-8)


def _cliff_faces(vertices):
    tri = vertices.reshape(-1, 3, 3)
    return _cliff_unit(np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0]))


def _cliff_sample(grid, x, y, u, v):
    if grid.ndim == 3:
        u, v = u[:, None], v[:, None]
    return ((grid[y, x]*(1-u) + grid[y, x+1]*u)*(1-v)
            + (grid[y+1, x]*(1-u) + grid[y+1, x+1]*u)*v)


def _cliff_displacement(x, y, h, city):
    def smooth(a, b):
        t = np.clip((h-a)/(b-a), 0, 1)
        return t*t*(3-2*t)

    env = smooth(0, 0.07) * smooth(1, 0.93)
    if city:
        plinth = 12.0*np.exp(-((h-0.11)/0.11)**2)
        batter = 6.5*(1-h)
        undercut = -5.0*np.exp(-((h-0.77)/0.055)**2)
        cornice = 11.5*np.exp(-((h-0.90)/0.065)**2)
        wave = np.maximum(0, np.maximum(np.cos(x*(np.pi/128)), np.cos(y*(np.pi/128))))**6
        pilaster = 7.0*wave*smooth(0.08, 0.20)*smooth(0.84, 0.72)
        micro = 2.2*np.sin(x*0.047+y*0.041+h*18.8)*np.cos(x*0.031-y*0.053)
        return env*(plinth+batter+undercut+cornice+pilaster+micro)
    strata = (0.45*(1-h) + 0.42*np.sin(h*13.5+0.019*x+0.017*y)
              + 0.34*np.cos(0.033*x-0.039*y+h*8.4) + 0.22*np.sin(0.067*x+0.059*y-h*17.0))
    talus = 13.0*np.exp(-((h-0.14)/0.13)**2)
    return env*(talus+15.0*strata)


def _cliff_grid_coords(wx, wy, w3e, shape):
    # Transition wings can extend into adjacent cells. Clamp only at map edges.
    fx = np.clip((wx-w3e.center_x)/128, 0, shape[1]-1)
    fy = np.clip((wy-w3e.center_y)/128, 0, shape[0]-1)
    ix = np.minimum(fx.astype(np.intp), shape[1]-2)
    iy = np.minimum(fy.astype(np.intp), shape[0]-2)
    return ix, iy, fx-ix, fy-iy


def _cliff_chunk(cells, layer, ground, fade, normals, downhill, w3e, city, seams):
    """Batch variable-size MDX meshes, expanding only the non-ramp walls."""
    coords = np.asarray([c[:5] for c in cells], np.int32)
    sizes = [len(c[5][0]) for c in cells]
    x, y, low, span, ramp = np.repeat(coords, sizes, axis=0).T
    mv = np.concatenate([c[5][0] for c in cells]).astype(np.float32, copy=False)
    uv = np.concatenate([c[5][2] for c in cells]).astype(np.float32, copy=False)
    xyz = np.empty_like(mv)
    xyz[:, 0] = mv[:, 0] + w3e.center_x + (x+1)*128
    xyz[:, 1] = mv[:, 1] + w3e.center_y + y*128
    x, y, u, v = _cliff_grid_coords(xyz[:, 0], xyz[:, 1], w3e, layer.shape)
    xyz[:, 2] = mv[:, 2] + (low-2)*128 + _cliff_sample(ground, x, y, u, v)
    fn = _cliff_faces(xyz)
    fn[fn[:, 2] < 0] *= -1
    flat = fn[:, 2] > 0.72
    wall = ~flat & (ramp[::3] == 0)
    ramp_faces = ~flat & (ramp[::3] != 0)
    if ramp_faces.any():
        rv = np.repeat(ramp_faces, 3)
        outward = _cliff_sample(downhill, x[rv], y[rv], u[rv], v[rv]).reshape(-1, 3, 2).mean(axis=1)
        inward = ((fn[ramp_faces, :2] * outward).sum(axis=1) < 0) & (fn[ramp_faces, 2] == 0)
        fn[np.flatnonzero(ramp_faces)[inward]] *= -1
    cap = np.repeat(flat, 3)
    keep = np.repeat(~wall, 3)
    color = np.empty_like(xyz)
    color[:, 0] = _cliff_sample(fade, x, y, u, v)
    color[:, 1] = np.clip(mv[:, 2]/(np.clip(span, 1, 2)*128), 0, 1)
    bl = _cliff_sample(layer, x, y, u, v)
    gfrac = np.clip((bl-low)/span, 0, 1)
    color[:, 2] = np.where(cap, np.clip(1-abs(gfrac-0.5)*2.35, 0, 1), 1)
    wn = np.repeat(fn, 3, axis=0)
    wn[cap] = _cliff_unit(_cliff_sample(normals, x[cap], y[cap], u[cap], v[cap]))
    base = (xyz[keep], wn[keep], uv[keep], color[keep])
    if not wall.any():
        return base

    # Evaluate displacement once per lattice point, before expanding to draw arrays.
    source = np.concatenate((xyz, uv, color), axis=1).reshape(-1, 3, 8)[wall]
    points = (_CLIFF_WEIGHTS @ source).reshape(-1, 8)
    wx, wy, h = points[:, 0], points[:, 1], points[:, 6]
    # Use the same global cell at a shared edge, independent of triangle winding.
    ix, iy, du, dv = _cliff_grid_coords(wx, wy, w3e, layer.shape)
    fx, fy = ix + du, iy + dv
    direction = _cliff_unit(_cliff_sample(downhill, ix, iy, du, dv)).astype(np.float32)
    disp = _cliff_displacement(wx, wy, h, city)
    # A ramp has no displaced midpoints. Keep its shared edge straight, as
    # well as edges where neighboring cells use different height profiles.
    for coord, along, mask in ((fx, fy, seams[0]), (fy, fx, seams[1])):
        if mask is not None:
            edge = np.rint(coord).astype(np.intp)
            lo = np.maximum(np.ceil(along).astype(np.intp)-1, 0)
            hi = np.minimum(along.astype(np.intp), mask.shape[0]-1)
            disp[(abs(coord-edge) < 1e-6) & (mask[lo, edge] | mask[hi, edge])] = 0
    points[:, :2] += direction * disp[:, None]
    ids = (np.arange(len(source))[:, None]*len(_CLIFF_WEIGHTS) + _CLIFF_INDICES).ravel()
    micro = points[ids]
    face = _cliff_faces(micro[:, :3])
    outward = direction[ids]
    # Some MDX geosets use inward winding. Orient the normal before blending.
    facing = (face[:, :2]*outward.reshape(-1, 3, 2).mean(axis=1)).sum(axis=1)
    # On inverted slopes the nominal layer gradient points under the surface.
    face[(face[:, 2] < 0) | ((face[:, 2] == 0) & (facing < 0))] *= -1
    mn = np.repeat(face*0.74, 3, axis=0)
    aligned = (mn[:, :2]*outward).sum(axis=1) >= 0
    mn[aligned, :2] += 0.26*outward[aligned]
    carved = (micro[:, :3], _cliff_unit(mn), micro[:, 3:5], micro[:, 5:8])
    return tuple(np.concatenate((a, b)) for a, b in zip(base, carved))


def _finite(value, default=0.0, low=-1e12, high=1e12):
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(low, min(high, value)) if math.isfinite(value) else default


def _rgba(value, default):
    if not isinstance(value, (tuple, list)) or len(value) not in (3, 4):
        return default
    return tuple(_finite(c, default[i], 0.0, 1.0) for i, c in enumerate(
        tuple(value) + ((1.0,) if len(value) == 3 else ())))


_FX_NAMES = ("hit_flash", "frost", "petrify", "dissolve", "rim_glow", "sheen")
_BOSS_SHAPES = ("ring", "cone", "line", "arrow", "rect")
_PLAYER_SHAPES = _BOSS_SHAPES + ("circle", "self_aoe", "dash_end", "point_pair", "cross")


def _unit_preview(raw):
    if not isinstance(raw, dict):
        return None
    effect = raw.get("effect")
    return dict(effect=effect if effect in _FX_NAMES else "none",
                intensity=_finite(raw.get("intensity"), 1.0, 0.0, 1.0),
                dissolve_progress=_finite(raw.get("dissolve_progress"), 0.0, 0.0, 1.0),
                color=_rgba(raw.get("color"), (1.0, 1.0, 1.0, 1.0)))


def _ground_preview(raw):
    if not isinstance(raw, dict):
        return None
    boss = raw.get("mode") == "telegraph"
    shape = raw.get("shape")
    center = raw.get("center")
    if not isinstance(center, (list, tuple)) or len(center) < 2:
        center = (0, 0)
    default = (1.0, 0.23, 0.06, 0.9) if boss else (0.27, 0.85, 1.0, 0.9)
    return dict(enabled=raw.get("enabled", True) in (True, 1),
                mode="telegraph" if boss else "indicator",
                shape=shape if shape in (_BOSS_SHAPES if boss else _PLAYER_SHAPES)
                else ("ring" if boss else "circle"),
                center=(_finite(center[0]), _finite(center[1])),
                dir_deg=_finite(raw.get("dir_deg")) % 360.0,
                radius=_finite(raw.get("radius"), 380.0, 32.0, 3200.0),
                width=_finite(raw.get("width"), 160.0, 24.0, 1600.0),
                angle_deg=_finite(raw.get("angle_deg"), 60.0, 10.0, 360.0),
                progress=_finite(raw.get("progress"), 0.65, 0.0, 1.0),
                color=_rgba(raw.get("color"), default),
                style=raw.get("style") if isinstance(raw.get("style"), str) else "")


def build_ground_preview_geometry(preview: dict, sample_z_fn=None) -> dict:
    """World XYZ. Fills are paired quad strips, outlines and ticks are line strips."""
    p = _ground_preview(preview)
    result = dict(outlines=[], fills=[], progress=[], ticks=[])
    if not p or not p["enabled"]:
        return result
    shape, radius, half = p["shape"], p["radius"], p["width"] * 0.5
    cx, cy = p["center"]
    angle = math.radians(p["dir_deg"])
    c, s = math.cos(angle), math.sin(angle)
    cache = {}

    def point(x, y):
        key = (x, y)
        if key not in cache:
            wx, wy = cx+c*x-s*y, cy+s*x+c*y
            z = _finite(sample_z_fn(wx, wy)) if sample_z_fn else 0.0
            cache[key] = (wx, wy, z+14.0)
        return cache[key]

    def strip(key, left, right):
        result[key].append([v for pair in zip(left, right) for v in pair])

    def band(offset, inner, outer, arc=360.0):
        count = max(8, math.ceil(math.radians(arc)*outer/64), math.ceil(arc/5))
        angles = [math.radians(arc*(i/count-0.5)) for i in range(count+1)]
        def row(r):
            line = [point(offset+r*math.cos(t), r*math.sin(t)) for t in angles]
            if arc == 360.0:
                line[-1] = line[0]
            return line
        def fill(key, end):
            steps = max(1, math.ceil((end-inner)/96))
            prev = row(inner)
            for j in range(1, steps+1):
                nxt = row(inner+(end-inner)*j/steps)
                strip(key, prev, nxt)
                prev = nxt
        fill("fills", outer)
        result["outlines"].extend([row(outer), row(inner or outer*0.93)])
        if arc == 360.0:
            # Diamond runes sit inside the outer rim, even on thin rings.
            inset = min(outer*0.08, (outer-inner)*0.85)
            for i in range(12):
                t = math.tau*i/12
                x, y = math.cos(t), math.sin(t)
                result["ticks"].append([
                    point(offset+x*(outer-d)-y*w, y*(outer-d)+x*w)
                    for d, w in ((0, 0), (inset/2, inset/4), (inset, 0),
                                 (inset/2, -inset/4), (0, 0))])
        if arc < 360.0:
            for t in (angles[0], angles[-1]):
                result["outlines"].append([point(outer*i/32*math.cos(t), outer*i/32*math.sin(t))
                                           for i in range(33)])
        if p["mode"] == "telegraph" and p["progress"]:
            fill("progress", inner+(outer-inner)*p["progress"])

    def bar(start, end, w0, w1, vertical=False, caps=(True, True)):
        def at(x, y):
            return point(y, x) if vertical else point(x, y)
        def edges(stop, scale):
            steps = max(1, math.ceil((stop-start)/64))
            xs = [start+(stop-start)*i/steps for i in range(steps+1)]
            return [[at(x, k*(w0+(w1-w0)*(x-start)/(end-start))) for x in xs]
                    for k in (-scale, scale)]
        sides = edges(end, 1.0)
        strip("fills", *sides)
        result["outlines"].extend(sides + edges(end, 0.84))
        for i, cap in zip((0, -1), caps):
            if cap:
                result["outlines"].append([sides[0][i], sides[1][i]])
        stop = min(end, radius*p["progress"])
        if p["mode"] == "telegraph" and stop > start:
            strip("progress", *edges(stop, 1.0))

    if shape in ("circle", "self_aoe", "ring", "cone"):
        inner = max(radius*0.15, radius-2*half) if shape == "ring" else 0.0
        band(0, inner, radius, p["angle_deg"] if shape == "cone" else 360.0)
    elif shape in ("dash_end", "point_pair"):
        size = min(half, radius*0.28)
        if shape == "point_pair":
            band(0, size*0.74, size)
        band(radius, size*0.74, size)
        bar(size if shape == "point_pair" else 0, radius-size, size*0.12, size*0.12)
    elif shape == "arrow":
        neck = radius*0.68
        bar(0, neck, half, half, caps=(True, False))
        bar(neck, radius, half*1.85, 0, caps=(False, False))
        for sign in (-1, 1):
            result["outlines"].append([point(neck, sign*half), point(neck, sign*half*1.85)])
    elif shape == "cross":
        w = min(half, radius*0.7)
        bar(-radius, radius, w, w)
        bar(-radius, -w, w, w, True)
        bar(w, radius, w, w, True)
    else:
        bar(0, radius, half, half)
    if shape in ("cone", "line", "arrow", "dash_end", "point_pair", "cross"):
        size = min(radius*0.065, half*0.54, radius*math.sin(math.radians(min(90, p["angle_deg"])/2))*0.23)
        for i in (0.32, 0.50, 0.68):
            x = i*radius
            result["ticks"].append([point(x-size, -size), point(x, 0), point(x-size, size)])
    return result


class TerrainGLWidget(QOpenGLWidget, TerrainGLHudMixin):
    """硬件加速 OpenGL 3D WE 视口。"""

    sig_left_down = Signal(float, float)       # (gx, gy)
    sig_left_drag = Signal(float, float)       # (gx, gy)
    sig_left_up = Signal()
    sig_hover = Signal(float, float)           # (gx, gy)
    sig_select_hit = Signal(int)               # unit_idx or -1
    sig_select_doodad = Signal(int)            # doodad_idx or -1
    sig_box_select = Signal(list, list)        # (unit_idxs, doodad_idxs)
    sig_eyedropper = Signal(float, float, int, int)  # (gx, gy, hit_u, hit_d)
    sig_wheel_modifier = Signal(str, int)      # ("alt"|"shift"|"ctrl", +1|-1)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rt_shadow_map_enabled = self._rt_hdr_post_enabled = True
        self._rt_bloom_enabled = self._rt_pom_enabled = self._rt_mdx_lit_enabled = True
        self._rt_tone_mapper = None
        self._shadow_pass = pipeline.ShadowMapPass()
        self._post = pipeline.HdrPostProcessPipeline()
        self._mdx = pipeline.MdxLitShader()
        self._water_vbo = None
        self._casting = self._classic = self._hdr_output = self._drawing_units = False
        self._shadow_dirty = True
        self._visible_animation = None
        self._re_scene_gizmos: Optional[dict] = None
        self._re_ground_preview = self._re_unit_fx_preview = None
        self._re_ground_paths = None
        self._water_shader_program = None
        self._water_shader_uniforms = {}
        self._d4_environment = None
        self._d4_sun = (*pipeline.DX11_SUN, 0.)
        fmt = QSurfaceFormat()
        fmt.setDepthBufferSize(24)
        fmt.setSamples(4)
        self.setFormat(fmt)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._w3e: Optional[W3eMap] = None
        self._units: List[PlacedUnit] = []
        self._doodads: List[PlacedDoodad] = []
        self._regions: List[MapRegion] = []
        self._unit_name_map: Dict[str, str] = {}
        self._unit_meta_map: Dict[str, Dict[str, str]] = {}
        self._doodad_meta_map: Dict[str, Dict[str, str]] = {}
        self._asset_loader: Optional[War3AssetLoader] = None
        self._d4_splat_bundle = None
        self._grass_patches = ()
        self._grass_meshes = {}
        self._grass_batch = None
        self._grass_ground = None
        self._fog_sample = None
        self._volcanic_transition = None
        self._d4_atlas_tex = self._d4_splat_tex = 0
        self._d4_nh_atlas_tex = self._d4_orm_atlas_tex = 0
        self._glb_shader_program = 0
        self._sprite_program = None
        self._sprite_uniforms = {}
        self._glb_shader_ready = False
        self._glb_shader_uniforms = {}
        self._d4_lights = ((), ())
        self._d4_time = 0.0
        self._d4_preview_explicit = False
        self._d4_scene_paths = None
        self._d4_glb_overrides = None
        self._d4_glb_cache = {}

        self._selected_unit_idx: Optional[int] = None
        self._selected_doodad_idx: Optional[int] = None
        self._selected_unit_idxs: set[int] = set()
        self._selected_doodad_idxs: set[int] = set()
        self._hidden_scene_keys: set[str] = set()
        self._box_select_start: Optional[QPointF] = None
        self._box_select_cur: Optional[QPointF] = None
        self._selected_region_idx: Optional[int] = None
        self._place_preview: Tuple[str, int, float, float] = ("hfoo", 0, 270.0, 1.0)
        self._place_doodad_preview: Tuple[str, int, float, float] = ("LTlt", 0, 270.0, 1.0)
        self._doodad_place_mode: str = "single"
        self._placement_overlay_guide: List[Tuple[float, float]] = []
        self._placement_overlay_points: List[Tuple[float, float]] = []
        self._placement_overlay_closed: bool = False
        self._placement_overlay_label: str = ""
        self._region_drag: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None

        self._tool = "tex"
        self._brush_radius = 2
        self._brush_shape = "circle"
        self._show_grid = False
        self._grid_level: int = 0           # 0 | 512 | 128 | 64 | 32
        self._snap_units: int = 0           # 0 | 32 | 64 | 128 | 512
        self._show_pathing = False
        self._pathing_mode: str = "off"     # "off" | "basic" | "buildable" | "wpm_fine" | "walk_only" | "fly_only" | "water_nav" | "slope_heat" | "blight_bound"
        self._hover_grid: Optional[Tuple[float, float]] = None

        self.cam = WECamera()

        # GPU 地形分纹理批次：基底层(不透明) + 16格四角透明过渡叠加层(按优先级升序)
        self._mesh_dirty = True
        self._obj_wpm_overlay: Optional[Tuple[bytearray, bytearray]] = None
        self._obj_wpm_active = False
        self._wpm_unit_stamp = (0, 0)
        self._w3i_data_cache: Optional[W3iData] = None
        self._w3i_loaded = False
        self._dnc_cache: Dict[Tuple[str, bool, float], Optional[Dict[str, Tuple[float, ...]]]] = {}
        self._N_grid: Optional[np.ndarray] = None
        self._water_grid: Optional[np.ndarray] = None
        self._wpm_grid_cache: Optional[bytearray] = None
        self._wpm_vbo_cache: Optional[Tuple[str, np.ndarray, np.ndarray]] = None
        self._wpm_lines_cache: Optional[np.ndarray] = None
        # 多级地形网格 NumPy 向量化顶点缓存（替代每帧数十万次 Python glVertex3f 调用，提速 100x+）
        self._grid_512_verts: Optional[np.ndarray] = None
        self._grid_128_verts: Optional[np.ndarray] = None
        self._grid_64_cache: Optional[Tuple[int, int, np.ndarray]] = None
        self._grid_32_cache: Optional[Tuple[int, int, np.ndarray]] = None
        # GPU VBO 静态顶点缓存（地形/网格/WPM/装饰物分块一次上传显存，避免每帧从 CPU 重复拷贝数百 MB 顶点）
        self._vbo_supported: bool = False
        self._stale_vbos: List[int] = []
        self._terr_batch_vbos: Dict[str, Tuple[int, int, int, int, int]] = {}
        self._terr_overlay_vbos: List[Tuple[str, int, int, int, int, int]] = []
        self._shadow_overlay_vbo: Optional[Tuple[int, int, int]] = None
        self._wpm_quad_vbo: Optional[Tuple[int, int, int]] = None
        self._wpm_lines_vbo: Optional[Tuple[int, int]] = None
        self._grid_512_vbo: Optional[Tuple[int, int]] = None
        self._grid_128_vbo: Optional[Tuple[int, int]] = None
        self._last_paint_ms: float = 0.0
        self._last_hover_ray_t: float = 0.0
        self._last_hover_emit_t: float = 0.0
        self._gw = 0
        self._gh = 0
        self._Z_grid: Optional[np.ndarray] = None
        self._terr_batches: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
        self._terr_overlay_batches: List[Tuple[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]] = []
        self._shadow_cells: Optional[np.ndarray] = None
        self._shadow_overlay_batch: Optional[Tuple[np.ndarray, np.ndarray]] = None  # (verts_f32, uvs_f32)
        self._shadow_gl_tex: int = 0
        self._shadow_img_rgba: Optional[Tuple[int, int, bytes]] = None
        self._gl_tex_cache: Dict[str, int] = {}
        self._gl_tex_meta: Dict[str, Tuple[bool, int, int]] = {}  # tex_key -> (is_atlas, cols, rows)
        self._custom_tex_overrides: Dict[str, str] = {}  # tile_code -> local image path (.blp/.png/.tga/.jpg)
        self._cliff_mdx_cache: Dict[str, Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]] = {}
        self._water_verts: Optional[np.ndarray] = None
        self._water_uvs: Optional[np.ndarray] = None
        self._water_cols: Optional[np.ndarray] = None
        # 魔兽原版岸浪发射点：(mx, my, z_w, nx_to_shore, ny_to_shore, phase)
        self._shore_emitters: List[Tuple[float, float, float, float, float, float]] = []
        self._shore_gl_tex: int = 0
        self._shore_tex_loaded: bool = False
        self._water_anim_tex_ids: List[int] = []
        self._water_anim_loaded: bool = False
        self._water_frame_idx: int = 0
        self._anim_tick_count: int = 0
        self._anim_t0: float = time.perf_counter()
        self._water_timer = QTimer(self)
        self._water_timer.setInterval(33)  # 30 FPS 驱动单位 Stand 骨骼动画，水面每 2 帧步进保持 15 FPS
        self._water_timer.timeout.connect(self._on_anim_tick)

        # 魔兽3 光照时段 (noon/dawn/dusk/night/dungeon) 与实时天气系统 (none/RAlr/RAhr/SNls/SNhs/WOlw/LRaa/FDwh/FDbl)
        self._light_preset: str = "noon"
        self._weather_id: str = "none"
        self._diablo4_lookdev_state: Dict[str, object] = self._build_diablo4_lookdev_state("vanilla_2002")
        self._terrain_shader_program: int = 0
        self._terrain_shader_uniforms: Dict[str, int] = {}
        self._terrain_shader_ready: bool = False
        self._cleaned_up: bool = False
        try:
            self.destroyed.connect(self.cleanup)
        except (AttributeError, RuntimeError):
            pass
        self._split_compare_enabled: bool = False
        self._split_compare_position: float = 0.5
        self._split_compare_drag: bool = False
        self._frame_triangle_count: int = 0
        self._weather_rng = np.random.default_rng(2026)
        self._weather_pos: Optional[np.ndarray] = None  # (N, 3) 相对相机焦点的局部粒子坐标
        self._weather_seed: Optional[np.ndarray] = None  # (N,) 粒子相位偏移

        # 真实 UV 贴图 MDX 模型缓存：model_path_low -> Optional[MdxTexturedModel]
        self._mdx_tex_cache: Dict[str, Optional[MdxTexturedModel]] = {}
        self._unit_gl_tex_cache: Dict[str, int] = {}

        # 装饰物空间分块静态合批缓存（大幅加速数千棵树/装饰物渲染与向量化拾取）
        self._visible_units: Optional[List[Tuple[int, PlacedUnit, float]]] = None
        self._frame_emitters: List[tuple] = []
        self._particle_profiles: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}
        self._particle_positions = np.empty((64, 3), np.float32)
        self._particle_centers = np.empty_like(self._particle_positions)
        self._particle_values = np.empty((64, 5), np.float32)
        self._particle_slots = np.random.default_rng(127).random((1024, 6), dtype=np.float32)
        self._quad_uv = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], np.float32)
        self._billboard_uv = np.tile(self._quad_uv, (1024, 1))
        self._billboard_vertices = np.empty((1024, 4, 3), np.float32)
        self._billboard_colors = np.empty((1024, 4, 4), np.float32)
        self._fx_doodad_idxs: List[int] = []
        self._fx_indices = np.empty(0, np.intp)
        self._fx_light_mask = np.empty(0, bool)
        self._fx_chunks: Dict[Tuple[int, int], List[int]] = {}
        self._doodad_batch_dirty: bool = True
        self._doodad_dirty_chunks: Optional[Set[Tuple[int, int]]] = None  # None=全量重建，非空集合=仅重建受影响分块
        self._doodad_xyz_dirty: bool = True
        self._doodad_xyz: Optional[np.ndarray] = None  # (N, 3) float32 (x, y, rz)
        self._doodad_chunk_map: Dict[Tuple[int, int], Tuple[np.ndarray, List[List]]] = {}
        self._doodad_idx_chunk: Dict[int, Tuple[int, int]] = {}
        self._doodad_chunks: List[Tuple[np.ndarray, List[List]]] = []
        self._doodad_chunk_corners: Optional[np.ndarray] = None  # (C*8, 3) float32
        self._doodad_batch_excluded: Set[int] = set()
        self._doodad_rest_pose_cache: Dict[Tuple[str, int], Tuple[Optional[MdxTexturedModel], List]] = {}

        # 右下角小地图缓存
        self._minimap_size = 136
        self._minimap_dirty = True
        self._minimap_pm: Optional[QPixmap] = None
        self._minimap_rect = QRectF()
        self._dragging_minimap = False

        # 鼠标拖动状态
        self._drag_mode = ""  # "left" | "pan" | "orbit"
        self._last_mouse: Optional[QPointF] = None

        # 地形魔棒/框选选区与粘贴预览状态
        self._terrain_sel_verts: Set[Tuple[int, int]] = set()
        self._terrain_sel_drag: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None
        self._terrain_lasso_pts: List[Tuple[float, float]] = []
        self._terrain_lasso_active: bool = False
        self._terrain_paste_offsets: List[Tuple[int, int]] = []
        self._terrain_paste_size: Tuple[int, int] = (0, 0)
        self._terrain_paste_active: bool = False

    # ── 外部状态同步 API ─────────────────────────────────────────────────────
    def set_scene(
        self,
        w3e: Optional[W3eMap],
        units: List[PlacedUnit],
        regions: List[MapRegion],
        unit_name_map: Dict[str, str],
        unit_meta_map: Dict[str, Dict[str, str]],
        asset_loader: War3AssetLoader,
        *,
        preserve_splat: bool = False,
    ) -> None:
        self._w3e = w3e
        self._units = units
        self._regions = regions
        self._unit_name_map = unit_name_map
        self._unit_meta_map = unit_meta_map
        self._asset_loader = asset_loader
        paths = (getattr(asset_loader, "_project_dir", None), getattr(asset_loader, "_map_lni_dir", None))
        previous = self._d4_splat_bundle
        if not (preserve_splat and w3e is not None and paths == self._d4_scene_paths):
            # Keep disabled manifests editable so the user can opt back in.
            self._d4_glb_overrides = (D4GlbOverrideStore.discover_and_load(*paths, include_disabled=True)
                                      if w3e is not None else None)
        if not (preserve_splat and w3e is not None and previous and paths == self._d4_scene_paths):
            self._release_d4_textures()
            self._d4_scene_paths = paths
            self._d4_splat_bundle = D4SplatBundle.discover_and_load(*paths) if w3e is not None else None
            if not self._d4_preview_explicit and (previous or self._d4_splat_bundle):
                self._diablo4_lookdev_state = self._build_diablo4_lookdev_state("vanilla_2002")
                if self._d4_splat_bundle:
                    self._diablo4_lookdev_state.update(
                        v2_preview=True, preset="d4_v6", biome="d4_v6", canonical_preset_id="d4_v6",
                        biome_label="D3D11 PBR 同步", preview_mode="D3D11 PBR 同步",
                        hardware_tier=3, takeover_mode=3, tonemapper="agx")
        self._w3i_data_cache = None
        self._w3i_loaded = False
        self._w3i_bounds_cache = None
        self._dnc_cache.clear()
        self._particle_profiles.clear()
        self._mdx_tex_cache.clear()
        self._cliff_mdx_cache.clear()
        self._doodad_rest_pose_cache.clear()
        self.mark_doodads_dirty()
        self._clear_d4_glb_cache()
        self._clear_gl_texture_dict(self._unit_gl_tex_cache)
        self._clear_gl_texture_dict(self._gl_tex_cache)
        self._gl_tex_meta.clear()
        self._delete_gl_texture_ids(self._water_anim_tex_ids)
        self._water_anim_tex_ids.clear()
        self._delete_gl_texture_ids((self._shadow_gl_tex, self._shore_gl_tex))
        self._shadow_gl_tex = 0
        self._shore_gl_tex = 0
        self._water_anim_loaded = False
        self._shore_tex_loaded = False
        self._Z_grid = self._N_grid = self._water_grid = None
        self._invalidate_grass_mesh()
        self._re_ground_paths = None
        self._release_all_vbos()
        self._grid_512_verts = None
        self._grid_128_verts = None
        self._grid_64_cache = None
        self._grid_32_cache = None
        self._xy_grid_cache = None
        self._shd_cache_loaded = False
        self._shd_cached_rgba = None
        self._shadow_img_rgba = None
        self._shadow_cells = None
        self._shadow_overlay_batch = None
        self._minimap_pm = None
        self._hover_grid = None
        self._terrain_sel_verts.clear()
        self._terrain_sel_drag = None
        self._terrain_lasso_pts.clear()
        self._terrain_lasso_active = False
        self._terrain_paste_active = False
        self.mark_terrain_dirty()

    def _queue_vbo_delete(self, vbo_id: int) -> None:
        if vbo_id > 0:
            self._stale_vbos.append(int(vbo_id))

    def _flush_stale_vbos(self) -> None:
        if not self._stale_vbos:
            return
        ids = self._stale_vbos
        self._stale_vbos = []
        if self._vbo_supported and ids:
            try:
                GL.glDeleteBuffers(len(ids), ids)
            except Exception:
                pass

    def _release_terrain_vbos(self) -> None:
        if getattr(self, "_water_vbo", None):
            self._queue_vbo_delete(self._water_vbo[0])
            self._water_vbo = None
        self._shadow_dirty = True
        for vbo_id, *_ in self._terr_batch_vbos.values():
            self._queue_vbo_delete(vbo_id)
        self._terr_batch_vbos.clear()
        for _tk, vbo_id, *_ in self._terr_overlay_vbos:
            self._queue_vbo_delete(vbo_id)
        self._terr_overlay_vbos.clear()
        if self._shadow_overlay_vbo is not None:
            self._queue_vbo_delete(self._shadow_overlay_vbo[0])
            self._shadow_overlay_vbo = None
        if self._grid_512_vbo is not None:
            self._queue_vbo_delete(self._grid_512_vbo[0])
            self._grid_512_vbo = None
        if self._grid_128_vbo is not None:
            self._queue_vbo_delete(self._grid_128_vbo[0])
            self._grid_128_vbo = None

    def _release_wpm_vbos(self) -> None:
        if self._wpm_quad_vbo is not None:
            self._queue_vbo_delete(self._wpm_quad_vbo[0])
            self._wpm_quad_vbo = None
        if self._wpm_lines_vbo is not None:
            self._queue_vbo_delete(self._wpm_lines_vbo[0])
            self._wpm_lines_vbo = None

    def _release_chunk_vbos(self, batches: Sequence) -> None:
        for b in batches:
            if len(b) >= 8 and b[7] is not None:
                self._queue_vbo_delete(b[7][0])

    def _release_all_doodad_vbos(self) -> None:
        for _c8, batches in self._doodad_chunk_map.values():
            self._release_chunk_vbos(batches)
        self._fx_chunks.clear()
        self._fx_doodad_idxs.clear()
        self._fx_indices = np.empty(0, np.intp)
        self._fx_light_mask = np.empty(0, bool)
        self._doodad_chunk_map.clear()
        self._doodad_idx_chunk.clear()
        self._doodad_chunks = []
        self._doodad_chunk_corners = None

    def _release_all_vbos(self) -> None:
        self._release_terrain_vbos()
        self._release_wpm_vbos()
        self._release_all_doodad_vbos()

    @staticmethod
    def _positive_gl_ids(values: Iterable[object]) -> List[int]:
        result: List[int] = []
        for value in values:
            try:
                number = int(value)
            except (TypeError, ValueError, OverflowError):
                continue
            if number > 0:
                result.append(number)
        return result

    def _delete_gl_texture_ids(self, values: Iterable[object]) -> None:
        tids = self._positive_gl_ids(values)
        if not tids:
            return
        try:
            valid = bool(self.isValid())
        except (AttributeError, RuntimeError):
            valid = False
        if not valid:
            return
        made_current = False
        try:
            self.makeCurrent()
            made_current = True
            GL.glDeleteTextures(tids)
        except Exception:
            pass
        finally:
            if made_current:
                try:
                    self.doneCurrent()
                except (AttributeError, RuntimeError):
                    pass

    @Slot()
    def cleanup(self) -> None:
        """Release GL resources while a context is available, idempotently."""
        if getattr(self, "_cleaned_up", False):
            return
        self._cleaned_up = True
        self._release_d4_textures()
        self._clear_d4_glb_cache()
        self._doodad_batch_dirty = True
        self._shadow_img_rgba = getattr(self, "_shd_cached_rgba", None)
        timer = getattr(self, "_water_timer", None)
        if timer is not None:
            try:
                timer.stop()
            except (AttributeError, RuntimeError):
                pass

        made_current = False
        try:
            valid = bool(self.isValid())
            context = self.context()
        except (AttributeError, RuntimeError):
            valid, context = False, None
        try:
            if valid and context is not None:
                self.makeCurrent()
                made_current = True
                self._post.release()
                self._shadow_pass.release()
                self._mdx.release()
                self._release_all_vbos()
                self._flush_stale_vbos()
                for texture_dict in (self._unit_gl_tex_cache, self._gl_tex_cache):
                    tids = self._positive_gl_ids(texture_dict.values())
                    texture_dict.clear()
                    if tids:
                        GL.glDeleteTextures(tids)
                tids = self._positive_gl_ids(self._water_anim_tex_ids)
                self._water_anim_tex_ids.clear()
                if tids:
                    GL.glDeleteTextures(tids)
                for attr in ("_shadow_gl_tex", "_shore_gl_tex"):
                    tid = int(getattr(self, attr, 0) or 0)
                    if tid > 0:
                        GL.glDeleteTextures([tid])
                    setattr(self, attr, 0)
                if self._water_shader_program:
                    GL.glUseProgram(0)
                    GL.glDeleteProgram(self._water_shader_program)
                if self._glb_shader_program:
                    GL.glUseProgram(0)
                    GL.glDeleteProgram(self._glb_shader_program)
                if self._sprite_program:
                    GL.glDeleteProgram(self._sprite_program)
                program = int(getattr(self, "_terrain_shader_program", 0) or 0)
                if program > 0:
                    GL.glUseProgram(0)
                    GL.glDeleteProgram(program)
                self._terrain_shader_program = 0
                self._terrain_shader_uniforms = {}
                self._terrain_shader_ready = False
            else:
                self._release_all_vbos()
                self._stale_vbos.clear()
                self._unit_gl_tex_cache.clear()
                self._gl_tex_cache.clear()
                self._water_anim_tex_ids.clear()
                self._shadow_gl_tex = 0
                self._shore_gl_tex = 0
                self._terrain_shader_program = 0
                self._terrain_shader_uniforms = {}
                self._terrain_shader_ready = False
        except Exception:
            # Destruction must remain safe even when the context is already
            # being torn down or a driver rejects one late delete call.
            self._stale_vbos.clear()
            self._unit_gl_tex_cache.clear()
            self._gl_tex_cache.clear()
            self._water_anim_tex_ids.clear()
            self._shadow_gl_tex = 0
            self._shore_gl_tex = 0
            self._terrain_shader_program = 0
            self._terrain_shader_uniforms = {}
            self._terrain_shader_ready = False
        finally:
            self._water_shader_program = None
            self._water_shader_uniforms = {}
            self._glb_shader_program = 0
            self._sprite_program = None
            self._sprite_uniforms = {}
            self._glb_shader_ready = False
            self._glb_shader_uniforms = {}
            if made_current:
                try:
                    self.doneCurrent()
                except (AttributeError, RuntimeError):
                    pass

        self._mdx_tex_cache.clear()
        self._cliff_mdx_cache.clear()
        self._doodad_rest_pose_cache.clear()
        self._particle_profiles.clear()

    def closeEvent(self, event) -> None:
        self.cleanup()
        try:
            super().closeEvent(event)
        except (AttributeError, RuntimeError):
            if event is not None:
                event.accept()

    def _upload_vbo_arrays(self, *arrays: Optional[np.ndarray]) -> Tuple[int, List[int]]:
        """将多个连续 float32 数组打包上传至单个 GPU VBO，返回 (vbo_id, offsets)。"""
        offsets: List[int] = []
        total_bytes = 0
        c_arrays: List[Optional[np.ndarray]] = []
        for a in arrays:
            if a is not None and a.nbytes > 0:
                ca = a if (a.dtype == np.float32 and a.flags["C_CONTIGUOUS"]) else np.ascontiguousarray(a, dtype=np.float32)
                offsets.append(total_bytes)
                total_bytes += ca.nbytes
                c_arrays.append(ca)
            else:
                offsets.append(-1)
                c_arrays.append(None)
        if total_bytes <= 0 or not self._vbo_supported:
            return 0, offsets
        vbo_id = int(GL.glGenBuffers(1))
        if vbo_id <= 0:
            return 0, offsets
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vbo_id)
        try:
            GL.glBufferData(GL.GL_ARRAY_BUFFER, total_bytes, None, GL.GL_STATIC_DRAW)
            for ca, off in zip(c_arrays, offsets):
                if ca is not None and off >= 0:
                    GL.glBufferSubData(GL.GL_ARRAY_BUFFER, off, ca.nbytes, ca)
        except Exception:
            self._queue_vbo_delete(vbo_id)
            raise
        finally:
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        return vbo_id, offsets

    def _clear_gl_texture_dict(self, tex_dict: Dict[str, int]) -> None:
        if not tex_dict:
            return
        tids = self._positive_gl_ids(tex_dict.values())
        tex_dict.clear()
        self._delete_gl_texture_ids(tids)

    def invalidate_asset_caches(self, include_terrain_tex: bool = True) -> None:
        """热重载外部模型与贴图资源缓存（保留当前镜头与未保存地形编辑）。"""
        self._w3i_data_cache = None
        self._w3i_loaded = False
        self._w3i_bounds_cache = None
        self._dnc_cache.clear()
        self._particle_profiles.clear()
        self._mdx_tex_cache.clear()
        self._cliff_mdx_cache.clear()
        self._doodad_rest_pose_cache.clear()
        self.mark_doodads_dirty()
        self._clear_d4_glb_cache()
        self._clear_gl_texture_dict(self._unit_gl_tex_cache)
        if include_terrain_tex:
            self._clear_gl_texture_dict(self._gl_tex_cache)
            self._gl_tex_meta.clear()
            self._custom_tex_overrides.clear()
            self._delete_gl_texture_ids(self._water_anim_tex_ids)
            self._water_anim_tex_ids.clear()
            self._delete_gl_texture_ids((self._shadow_gl_tex, self._shore_gl_tex))
            self._shadow_gl_tex = 0
            self._shore_gl_tex = 0
            self._water_anim_loaded = False
            self._shore_tex_loaded = False
            self._minimap_pm = None
            self._minimap_dirty = True
            self.mark_terrain_dirty()
        try:
            self.update()
        except (AttributeError, RuntimeError):
            pass

    def set_terrain_selection(
        self,
        verts: Optional[Set[Tuple[int, int]]] = None,
        drag_rect: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None,
    ) -> None:
        if verts is not None:
            self._terrain_sel_verts = set(verts)
        self._terrain_sel_drag = drag_rect
        self.update()

    def set_terrain_lasso(
        self,
        pts: Optional[List[Tuple[float, float]]] = None,
        active: bool = False,
    ) -> None:
        self._terrain_lasso_pts = list(pts) if pts else []
        self._terrain_lasso_active = bool(active)
        self.update()

    def set_terrain_paste_preview(
        self,
        offsets: Optional[List[Tuple[int, int]]] = None,
        size: Tuple[int, int] = (0, 0),
        active: bool = False,
    ) -> None:
        self._terrain_paste_offsets = list(offsets) if offsets else []
        self._terrain_paste_size = (int(size[0]), int(size[1]))
        self._terrain_paste_active = bool(active)
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_anim_timer()
        self.update()

    def _has_animated_units(self) -> bool:
        if self._tool == "place_unit" and self._hover_grid is not None:
            return True
        return any(u.type_id != "sloc" for u in self._units)

    def _has_local_fx(self) -> bool:
        return bool(self._fx_doodad_idxs) or any(r.weather_id and r.weather_id != "none" for r in self._regions)

    def _idle_animation(self):
        return (self._visible_animation is False and self._water_verts is None
                and self._weather_id in ("none", "FDwh", "FDbl")
                and not self._preview_animating()
                and not any(r.weather_id and r.weather_id != "none" for r in self._regions))

    def _sync_anim_timer(self) -> None:
        need = (
            (self._water_verts is not None)
            or self._preview_animating()
            or (self._weather_id not in ("none", "FDwh", "FDbl"))
            or self._has_local_fx()
            or self._has_animated_units()
        )
        if need and self.isVisible():
            if self._idle_animation():
                self._water_timer.setInterval(350)
            if not self._water_timer.isActive():
                self._water_timer.start()
        else:
            self._water_timer.stop()

    def _on_anim_tick(self) -> None:
        if getattr(self, "_cleaned_up", False):
            return
        self._anim_tick_count += 1
        has_w = self._water_verts is not None
        has_p = self._weather_id not in ("none", "FDwh", "FDbl")
        has_u = self._has_animated_units()
        if (has_w or self._preview_animating() or has_p or has_u or self._has_local_fx()) and self.isVisible():
            if has_w and self._water_anim_tex_ids and (self._anim_tick_count % 2 == 0):
                self._water_frame_idx = (self._water_frame_idx + 1) % len(self._water_anim_tex_ids)
            if has_p and self._weather_pos is not None:
                self._step_weather_particles(0.033)
            # 自适应帧率保护：若单帧耗时较高则自动拉长动画间隔，防止阻塞主线程事件队列
            want_ms = 33 if self._last_paint_ms < 22.0 else min(160, max(50, int(self._last_paint_ms * 2.2)))
            if self._idle_animation():
                want_ms = 350
            if self._water_timer.interval() != want_ms:
                self._water_timer.setInterval(want_ms)
            self.update()
        else:
            self._water_timer.stop()

    def set_lighting_preset(self, preset: str) -> None:
        """切换魔兽3 DNC 昼夜光照时段：noon / dawn / dusk / night / dungeon（自动重算太阳方向地面阴影）。"""
        np_val = preset or "noon"
        if np_val != getattr(self, "_light_preset", "noon"):
            self._light_preset = np_val
            if not (getattr(self, "_terrain_shader_ready", False)
                    and getattr(self, "_diablo4_lookdev_state", {}).get("v2_preview")):
                self._mesh_dirty = True
        try:
            self.update()
        except (AttributeError, RuntimeError):
            pass

    @staticmethod
    def _coerce_diablo4_v2_biome_index(value) -> Optional[int]:
        try:
            if isinstance(value, bool):
                return None
            index = int(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return index if 0 <= index < len(DIABLO4_V2_BIOMES) else None

    @staticmethod
    def _build_diablo4_lookdev_state(name: Union[int, str], overrides: Optional[Dict[str, object]] = None) -> Dict[str, object]:
        v2_index = TerrainGLWidget._coerce_diablo4_v2_biome_index(name)
        if isinstance(overrides, dict) and "biome_index" in overrides:
            override_index = TerrainGLWidget._coerce_diablo4_v2_biome_index(overrides.get("biome_index"))
            if override_index is not None:
                v2_index = override_index
        if v2_index is not None:
            v2_profile = DIABLO4_V2_BIOMES[v2_index]
            key = str(v2_profile["key"])
        else:
            key = str(name or "vanilla_2002").strip().lower()
            if key not in DIABLO4_LOOKDEV_PRESETS and key not in DIABLO4_V2_BIOME_KEYS:
                key = "vanilla_2002"
            # Named presets keep their legacy contract.  A v2.0 status is
            # activated by the stable integer index or explicit biome_index.
            v2_profile = None
        preset_key = key if key in DIABLO4_LOOKDEV_PRESETS else "abyss_blood_moon"
        state: Dict[str, object] = dict(_DIABLO4_LOOKDEV_DEFAULTS)
        state.update(DIABLO4_LOOKDEV_PRESETS[preset_key])
        profile = DIABLO4_BIOME_PARAMETERS.get(key, DIABLO4_BIOME_PARAMETERS["vanilla_2002"])
        state["preset"] = key
        state["biome"] = key
        state["canonical_preset_id"] = key if key in DIABLO4_CANONICAL_BIOME_IDS else "vanilla_2002"
        state["x64_biome_id"] = DIABLO4_CANONICAL_TO_X64_ID.get(key, -1)
        state["biome_label"] = str(profile.get("label", key))
        state["tonemapper"] = "agx" if key != "vanilla_2002" else "legacy"
        state["shadow_mode"] = "csm_soft_cool" if key != "vanilla_2002" else "legacy"
        state["hardware_tier"] = 2
        state["sun_azimuth"] = DIABLO4_LIGHT_AZIMUTH_DEG
        state["sun_elevation"] = DIABLO4_LIGHT_ELEVATION_DEG
        state["base_tint"] = tuple(profile.get("base_tint", (1.0, 1.0, 1.0)))
        state["pbr_roughness_layers"] = tuple(profile.get("pbr_roughness_layers", (0.9, 0.75, 0.5)))
        state["humidity"] = profile.get("humidity", 0.0)
        state["wet_stone_specular"] = profile.get("wet_stone_specular", 0.0)
        state["shadow_coolness"] = profile.get("shadow_coolness", 0.0)
        state["wet_moss_degreen_strength"] = profile.get("wet_moss_degreen_strength", 0.0)
        state["height_fog_density"] = profile.get("height_fog_density", state.get("height_fog_density", 0.0))
        state["water_enhance"] = profile.get("water_enhance", state.get("water_enhance", 0.0))
        state["weather_id"] = profile.get("weather_id", "none")
        state["biome_index"] = -1 if v2_profile is None else v2_index
        state["v2_preview"] = v2_profile is not None
        state["v2_version"] = "2.0" if v2_profile is not None else ""
        state["preview_mode"] = "Mode 3 x64" if v2_profile is not None else ""
        state["sun_angle_deg"] = DIABLO4_LIGHT_AZIMUTH_DEG
        state["shadow_tint"] = (0.22, 0.34, 0.62)
        state["brazier_fill"] = (1.0, 0.42, 0.14)
        if v2_profile is not None:
            state["biome_label"] = str(v2_profile.get("label", state["biome_label"]))
            for field in ("sun_angle_deg", "shadow_tint", "brazier_fill", "wet_stone_specular", "height_fog_density"):
                if field in v2_profile:
                    state[field] = v2_profile[field]
        if isinstance(overrides, dict):
            for field in _DIABLO4_LOOKDEV_DEFAULTS:
                if field in overrides:
                    state[field] = overrides[field]
            if "hardware_tier" in overrides:
                state["hardware_tier"] = overrides["hardware_tier"]
            for field in (
                "sun_azimuth", "sun_elevation", "humidity", "wet_stone_specular",
                "shadow_coolness", "wet_moss_degreen_strength", "height_fog_density", "water_enhance", "weather_id",
                "sun_angle_deg", "shadow_tint", "brazier_fill", "ground_wetness_specular",
                "agx_exposure", "fog_density", "wetness", "ambient_rgb",
            ):
                if field in overrides:
                    state[field] = overrides[field]
            for field in ("base_tint", "pbr_roughness_layers"):
                if field in overrides and isinstance(overrides[field], (tuple, list)):
                    state[field] = tuple(overrides[field])
            if "sun_angle_deg" not in overrides and "sun_azimuth" in overrides:
                state["sun_angle_deg"] = state["sun_azimuth"]
        for field in _DIABLO4_LOOKDEV_DEFAULTS:
            try:
                value = float(state[field])
                if not math.isfinite(value):
                    raise ValueError
            except (TypeError, ValueError, KeyError):
                value = _DIABLO4_LOOKDEV_DEFAULTS[field]
            if field == "lut_preset":
                value = int(max(0, min(4, value)))
            elif field == "takeover_mode":
                value = int(max(0, min(3, value)))
            elif field == "contrast":
                value = max(0.25, min(3.0, value))
            elif field == "exposure":
                value = max(0.05, min(4.0, value))
            else:
                value = max(0.0, min(2.0, value))
            state[field] = value
        try:
            tier = int(state.get("hardware_tier", 2))
        except (TypeError, ValueError):
            tier = 2
        state["hardware_tier"] = max(0, min(4, tier))
        for field, default, upper in (
            ("sun_azimuth", DIABLO4_LIGHT_AZIMUTH_DEG, 360.0),
            ("sun_elevation", DIABLO4_LIGHT_ELEVATION_DEG, 90.0),
            ("humidity", 0.0, 1.0),
            ("wet_stone_specular", 0.0, 2.0),
            ("shadow_coolness", 0.0, 1.0),
        ):
            try:
                value = float(state.get(field, default))
                if not math.isfinite(value):
                    raise ValueError
            except (TypeError, ValueError):
                value = default
            if field == "sun_elevation":
                value = max(-90.0, min(90.0, value))
            else:
                value = max(0.0, min(upper, value))
            state[field] = value
        for field, fallback in (("base_tint", (1.0, 1.0, 1.0)), ("pbr_roughness_layers", (0.9, 0.75, 0.5)), ("shadow_tint", (0.22, 0.34, 0.62)), ("brazier_fill", (1.0, 0.42, 0.14))):
            raw = state.get(field, fallback)
            try:
                values = tuple(float(v) for v in raw)
            except (TypeError, ValueError):
                values = fallback
            if len(values) != 3 or not all(math.isfinite(v) for v in values):
                values = fallback
            state[field] = tuple(max(0.0, min(1.0, v)) for v in values)
        try:
            sun_angle = float(state.get("sun_angle_deg", DIABLO4_LIGHT_AZIMUTH_DEG))
            if not math.isfinite(sun_angle):
                raise ValueError
        except (TypeError, ValueError):
            sun_angle = DIABLO4_LIGHT_AZIMUTH_DEG
        state["sun_angle_deg"] = max(0.0, min(360.0, sun_angle))
        try:
            wet_specular = float(state.get("ground_wetness_specular", state.get("wet_stone_specular", 0.0)))
            if not math.isfinite(wet_specular):
                raise ValueError
        except (TypeError, ValueError):
            wet_specular = float(state.get("wet_stone_specular", 0.0))
        state["ground_wetness_specular"] = max(0.0, min(2.0, wet_specular))
        try:
            degreen = float(state.get("wet_moss_degreen_strength", 0.0))
            if not math.isfinite(degreen):
                raise ValueError
        except (TypeError, ValueError):
            degreen = 0.0
        state["wet_moss_degreen_strength"] = max(0.0, min(1.0, degreen))
        if "agx_exposure" in state:
            try:
                agx_exposure = float(state["agx_exposure"])
                if math.isfinite(agx_exposure):
                    state["exposure"] = max(0.05, min(4.0, agx_exposure))
            except (TypeError, ValueError):
                pass
        if "fog_density" in state:
            try:
                x64_fog = float(state["fog_density"])
                if math.isfinite(x64_fog):
                    state["height_fog_density"] = max(0.0, min(1.0, x64_fog))
            except (TypeError, ValueError):
                pass
        if isinstance(overrides, dict) and "wetness" in overrides:
            try:
                x64_wetness = float(state.get("wetness", 0.0))
                if not math.isfinite(x64_wetness):
                    raise ValueError
            except (TypeError, ValueError):
                x64_wetness = 0.0
            x64_wetness = max(0.0, min(1.0, x64_wetness))
            # The x64 contract exposes one normalized wetness control.  Feed
            # it into both material humidity and the wet-stone highlight so
            # headless previews and the GLSL path share the same response.
            state["wetness"] = x64_wetness
            state["humidity"] = x64_wetness
            state["wet_stone_specular"] = max(0.0, min(2.0, x64_wetness * 2.0))
            state["ground_wetness_specular"] = state["wet_stone_specular"]
        if isinstance(overrides, dict) and "ambient_rgb" in overrides:
            try:
                ambient = tuple(float(channel) for channel in state.get("ambient_rgb", ()))
            except (TypeError, ValueError):
                ambient = ()
            if len(ambient) == 3 and all(math.isfinite(channel) for channel in ambient):
                ambient = tuple(max(0.0, min(1.0, channel)) for channel in ambient)
                green_cap = max(ambient[0], ambient[2]) * 1.18 + 0.02
                ambient = (ambient[0], min(ambient[1], green_cap), ambient[2])
                state["ambient_rgb"] = ambient
                state["base_tint"] = ambient
                state["shadow_tint"] = tuple(max(0.0, min(1.0, channel * 0.85)) for channel in ambient)
        if v2_profile is not None:
            if not isinstance(overrides, dict) or "hardware_tier" not in overrides:
                state["hardware_tier"] = 3
            if not isinstance(overrides, dict) or "takeover_mode" not in overrides:
                state["takeover_mode"] = 3
            if not isinstance(overrides, dict) or "sun_azimuth" not in overrides:
                state["sun_azimuth"] = state["sun_angle_deg"]
        return state

    def apply_diablo4_lookdev_preview(self, preset_dict) -> Dict[str, object]:
        """Apply a LookDev preset without requiring a current OpenGL context.

        ``preset_dict`` may be a preset name, a contract-shaped mapping, or a
        mapping with ``preset``/``biome`` plus field overrides.  A copy of the
        normalized state is returned for headless callers and HUD consumers.
        """
        if isinstance(preset_dict, (int, float)) and not isinstance(preset_dict, bool):
            name, overrides = preset_dict, None
        elif isinstance(preset_dict, str):
            name, overrides = preset_dict, None
        elif isinstance(preset_dict, dict):
            name = preset_dict.get("preset", preset_dict.get("biome", "vanilla_2002"))
            overrides = preset_dict
        else:
            name, overrides = "vanilla_2002", None
        self._diablo4_lookdev_state = self._build_diablo4_lookdev_state(name, overrides)
        self._d4_preview_explicit = True
        if overrides and "v2_preview" in overrides:
            self._diablo4_lookdev_state["v2_preview"] = bool(overrides["v2_preview"])
        try:
            if not (getattr(self, "_terrain_shader_ready", False)
                    and getattr(self, "_diablo4_lookdev_state", {}).get("v2_preview")):
                self._mesh_dirty = True
        except (AttributeError, RuntimeError):
            setattr(self, "_mesh_dirty", True)
        try:
            self.update()
        except (AttributeError, RuntimeError):
            # QOpenGLWidget can be constructed in a pure-Qt headless test
            # without a backing surface. State application remains valid.
            pass
        return dict(self._diablo4_lookdev_state)

    def get_diablo4_lookdev_state(self) -> Dict[str, object]:
        """Return a detached, JSON-friendly snapshot of the active LookDev."""
        state = getattr(self, "_diablo4_lookdev_state", None)
        if not isinstance(state, dict):
            state = self._build_diablo4_lookdev_state("vanilla_2002")
        return dict(state)

    def set_diablo4_biome(self, biome: Union[int, str], **overrides) -> Dict[str, object]:
        """Select a named preset or one of the v2.0 integer biome previews."""
        return self.apply_diablo4_lookdev_preview({"preset": biome, **overrides})

    def set_diablo4_v2_biome(self, biome_index: int, **overrides) -> Dict[str, object]:
        """Select a v2.0 biome by its stable 0..4 preview index."""
        index = self._coerce_diablo4_v2_biome_index(biome_index)
        if index is None:
            try:
                index = max(0, min(len(DIABLO4_V2_BIOMES) - 1, int(biome_index)))
            except (TypeError, ValueError, OverflowError):
                index = 0
        return self.apply_diablo4_lookdev_preview({"biome_index": index, **overrides})

    def get_diablo4_v2_biome_state(self) -> Dict[str, object]:
        """Return the active v2.0 biome index and presentation status."""
        look = self.get_diablo4_lookdev_state()
        return {
            "biome_index": int(look.get("biome_index", -1)),
            "biome_label": str(look.get("biome_label", "")),
            "version": str(look.get("v2_version", "")),
            "mode": str(look.get("preview_mode", "")),
            "active": bool(look.get("v2_preview", False)),
        }

    def set_diablo4_split_compare(self, enabled: bool, position: float = 0.5) -> None:
        """Enable the 2002/2026 split preview without assuming a GL surface."""
        self._split_compare_enabled = bool(enabled)
        try:
            value = float(position)
            if not math.isfinite(value):
                raise ValueError
        except (TypeError, ValueError):
            value = 0.5
        self._split_compare_position = max(0.0, min(1.0, value))
        try:
            self.update()
        except (AttributeError, RuntimeError):
            pass

    def set_diablo4_compare_slider(self, position: float) -> None:
        self.set_diablo4_split_compare(True, position)

    def get_diablo4_split_compare_state(self) -> Dict[str, object]:
        return {
            "enabled": bool(getattr(self, "_split_compare_enabled", False)),
            "position": float(max(0.0, min(1.0, getattr(self, "_split_compare_position", 0.5)))),
            "left": "vanilla_2002",
            "right": str(self.get_diablo4_lookdev_state().get("preset", "vanilla_2002")),
        }

    def set_weather(self, weather_id: str) -> None:
        """切换魔兽3 原版天气效果（TerrainArt\\Weather.slk ID）：none / RAlr / RAhr / SNls / SNhs / WOlw / LRaa / FDwh / FDbl。"""
        wid = weather_id or "none"
        if wid == getattr(self, "_weather_id", "none"):
            return
        self._weather_id = wid
        try:
            self._init_weather_particles()
            self._sync_anim_timer()
        except (AttributeError, RuntimeError):
            pass
        try:
            self.update()
        except (AttributeError, RuntimeError):
            pass

    def _init_weather_particles(self) -> None:
        wid = self._weather_id
        counts = {"RAlr": 260, "RAhr": 620, "SNls": 220, "SNhs": 540, "WOlw": 130, "LRaa": 14}
        n = counts.get(wid, 0)
        if n <= 0:
            self._weather_pos = None
            self._weather_seed = None
            return
        rng = self._weather_rng
        pos = np.empty((n, 3), dtype=np.float32)
        if wid == "LRaa":
            pos[:, 0] = rng.uniform(-1100.0, 1100.0, n)
            pos[:, 1] = rng.uniform(-1100.0, 1100.0, n)
            pos[:, 2] = rng.uniform(0.0, 80.0, n)
        else:
            pos[:, 0] = rng.uniform(-1400.0, 1400.0, n)
            pos[:, 1] = rng.uniform(-1400.0, 1400.0, n)
            pos[:, 2] = rng.uniform(0.0, 1150.0, n)
        self._weather_pos = pos
        self._weather_seed = rng.uniform(0.0, 6.28318, n).astype(np.float32)

    def _step_weather_particles(self, dt: float) -> None:
        pos = self._weather_pos
        seed = self._weather_seed
        if pos is None or seed is None:
            return
        wid = self._weather_id
        t = self._anim_tick_count * dt
        if wid in ("RAlr", "RAhr"):
            vz = -1450.0 if wid == "RAhr" else -1050.0
            vx = -220.0 if wid == "RAhr" else -90.0
            pos[:, 0] += vx * dt
            pos[:, 2] += vz * dt
        elif wid in ("SNls", "SNhs"):
            vz = -210.0 if wid == "SNhs" else -125.0
            vx = (-160.0 if wid == "SNhs" else -50.0) + np.sin(t * 1.8 + seed) * 55.0
            vy = np.cos(t * 1.4 + seed) * 45.0
            pos[:, 0] += vx * dt
            pos[:, 1] += vy * dt
            pos[:, 2] += vz * dt
        elif wid == "WOlw":
            pos[:, 0] += (240.0 + np.sin(t * 2.1 + seed) * 80.0) * dt
            pos[:, 1] += (110.0 + np.cos(t * 1.7 + seed) * 70.0) * dt
            pos[:, 2] += (-95.0 + np.sin(t * 3.0 + seed) * 40.0) * dt
        else:
            return
        # 循环包裹在镜头焦点周围 2800x2800x1150 盒内
        pos[:, 0] = ((pos[:, 0] + 1400.0) % 2800.0) - 1400.0
        pos[:, 1] = ((pos[:, 1] + 1400.0) % 2800.0) - 1400.0
        below = pos[:, 2] < -120.0
        if np.any(below):
            pos[below, 2] = 1100.0 + self._weather_rng.uniform(0.0, 120.0, int(below.sum()))

    def _load_w3i_data(self, w3e: W3eMap) -> Optional[W3iData]:
        if not self._w3i_loaded:
            self._w3i_loaded = True
            base = getattr(self._asset_loader, "_map_lni_dir", None)
            if base is not None:
                try:
                    self._w3i_data_cache = load_w3i(base / "map" / "war3map.w3i")
                except (OSError, ValueError, IndexError, struct.error):
                    self._w3i_data_cache = None
        return self._w3i_data_cache

    def _dnc_lighting(self, is_unit: bool):
        if self._asset_loader is None or self._w3e is None:
            return None
        data = self._load_w3i_data(self._w3e)
        env = "L"
        for code in (data.light_env if data else b"", self._w3e.tileset):
            char = code[:1].decode("ascii", "ignore") if isinstance(code, bytes) else str(code or "")[:1]
            if char.isascii() and char.isalpha():
                env = char.upper()
                break
        if self._light_preset == "dungeon":
            env = "D"
        tod = {"noon": 0.5, "dawn": 0.25, "dusk": 0.75, "night": 0.0, "dungeon": 0.5}.get(self._light_preset, 0.5)
        key = (env, is_unit, tod)
        if key not in self._dnc_cache:
            self._dnc_cache[key] = self._asset_loader.load_dnc_lighting(env, is_unit=is_unit, time_01=tod)
        return self._dnc_cache[key]

    @staticmethod
    def _light_rgb(sample, preset, low=0.06, high=1.0) -> Tuple[float, ...]:
        return (*[min(high, max(low, 0.8 * v + 0.2 * base))
                  for v, base in zip(sample[:3], preset[:3])], 1.0)

    def _current_unit_lighting(self) -> Tuple[Tuple[float, ...], Tuple[float, ...]]:
        amb, diff = (0.42, 0.44, 0.46, 1.0), (0.78, 0.78, 0.80, 1.0)
        dnc = self._dnc_lighting(True)
        if dnc:
            amb = self._light_rgb(dnc["amb"], amb, 0.32, 0.46)
            diff = self._light_rgb(dnc["diff"], diff, 0.65, 0.85)
        return amb, diff

    def _current_fog_params(self):
        if self._w3e is None or self._weather_id != "none":
            return None
        data = self._load_w3i_data(self._w3e)
        if data is None or not 0 <= data.fog_z_start < data.fog_z_end < math.inf:
            return None
        if data.fog_color == (0, 0, 0, 255) and (data.fog_z_start, data.fog_z_end) == (3000, 5000):
            return None
        mode = {1: GL.GL_EXP, 2: GL.GL_EXP2}.get(data.fog_style, GL.GL_LINEAR)
        color = (*[c / 255.0 for c in data.fog_color[:3]], 1.0)
        # W3I density is normalized. GL exponential fog uses inverse world units.
        density = max(0.0, data.fog_density) / max(1.0, data.fog_z_end - data.fog_z_start)
        return color, data.fog_z_start, data.fog_z_end, mode, density

    def _current_lighting_params(self) -> Tuple[Tuple[float, ...], Tuple[float, ...], Tuple[float, ...], Tuple[float, ...], Tuple[float, ...], float, float]:
        """返回当前 DNC 时段 + 天气叠加后的 (clear_rgba, amb_rgba, diff_rgba, sun_dir, fog_rgba, fog_start, fog_end)。"""
        # 基础 DNC 时段参数（对齐魔兽3 DNC*Terrain）
        presets = {
            "noon": (
                (0.05, 0.07, 0.10, 1.0),
                (0.16, 0.24, 0.34, 1.0),
                (0.50, 0.68, 0.90, 1.0),
                (-0.64, -0.50, 0.58, 0.0),
                (0.06, 0.09, 0.14, 1.0),
                5200.0,
                16500.0,
            ),
            "dawn": (
                (0.18, 0.14, 0.16, 1.0),
                (0.24, 0.18, 0.24, 1.0),
                (0.84, 0.62, 0.46, 1.0),
                (0.76, -0.35, 0.42, 0.0),
                (0.32, 0.24, 0.26, 1.0),
                3200.0,
                11500.0,
            ),
            "dusk": (
                (0.16, 0.10, 0.12, 1.0),
                (0.22, 0.14, 0.20, 1.0),
                (0.90, 0.48, 0.28, 1.0),
                (-0.78, -0.30, 0.36, 0.0),
                (0.28, 0.17, 0.18, 1.0),
                3000.0,
                11000.0,
            ),
            "night": (
                (0.02, 0.03, 0.08, 1.0),
                (0.06, 0.10, 0.22, 1.0),
                (0.18, 0.28, 0.56, 1.0),
                (-0.25, 0.45, 0.80, 0.0),
                (0.03, 0.05, 0.14, 1.0),
                2600.0,
                9500.0,
            ),
            "dungeon": (
                (0.03, 0.03, 0.04, 1.0),
                (0.10, 0.10, 0.14, 1.0),
                (0.38, 0.34, 0.40, 1.0),
                (-0.20, -0.30, 0.88, 0.0),
                (0.05, 0.05, 0.08, 1.0),
                2000.0,
                7500.0,
            ),
        }
        clear_c, amb, diff, sun, fog_c, f0, f1 = presets.get(self._light_preset, presets["noon"])
        dnc = self._dnc_lighting(False)
        if dnc:
            amb = self._light_rgb(dnc["amb"], amb)
            diff = self._light_rgb(dnc["diff"], diff)
            x, y, z = dnc["sun_dir"][:3]
            sun = (x, y, max(0.16, z), 0.0)
        custom = self._current_fog_params()
        if custom:
            fog_c, f0, f1 = custom[:3]
        wid = self._weather_id
        if wid == "RAhr":
            # 暴雨天色压暗 + 偶尔闪电闪白
            amb = (amb[0] * 0.78, amb[1] * 0.80, amb[2] * 0.86, 1.0)
            diff = (diff[0] * 0.72, diff[1] * 0.75, diff[2] * 0.85, 1.0)
            if (self._anim_tick_count % 97) in (0, 1):
                amb = (min(1.0, amb[0] + 0.35), min(1.0, amb[1] + 0.38), min(1.0, amb[2] + 0.45), 1.0)
            fog_c, f0, f1 = (0.09, 0.12, 0.18, 1.0), 2200.0, 8800.0
        elif wid == "SNhs":
            fog_c, f0, f1 = (0.48, 0.54, 0.64, 1.0), 2100.0, 8200.0
        elif wid == "FDwh":
            fog_c, f0, f1 = (0.72, 0.75, 0.78, 1.0), 1100.0, 4800.0
        elif wid == "FDbl":
            fog_c, f0, f1 = (0.16, 0.28, 0.56, 1.0), 1100.0, 4800.0
        look = getattr(self, "_diablo4_lookdev_state", None)
        if isinstance(look, dict) and int(look.get("takeover_mode", 0)):
            exposure = float(look.get("exposure", 1.0))
            contrast = float(look.get("contrast", 1.0))
            shadow = float(look.get("csm_shadow_strength", 0.0))

            def grade(color):
                rgb = [max(0.0, min(1.0, (float(c) * exposure - 0.5) * contrast + 0.5)) for c in color[:3]]
                return (*rgb, 1.0)

            if not look.get("v2_preview"):
                clear_c, amb, diff, fog_c = grade(clear_c), grade(amb), grade(diff), grade(fog_c)
            # Oblique cool-blue sun direction gives the LookDev preview a
            # readable diagonal shadow cue while preserving the legacy path.
            if shadow > 0.0:
                az = math.radians(float(look.get("sun_angle_deg", look.get("sun_azimuth", DIABLO4_LIGHT_AZIMUTH_DEG))))
                if look.get("v2_preview"):
                    az += math.atan2(-sun[1], -sun[0])
                el = math.radians(float(look.get("sun_elevation", DIABLO4_LIGHT_ELEVATION_DEG)))
                sun = (-math.cos(az) * math.cos(el), -math.sin(az) * math.cos(el), max(0.32, math.sin(el) - shadow * 0.08), 0.0)
                amb = (amb[0] * (1.0 - 0.24 * shadow), amb[1] * (1.0 - 0.20 * shadow), amb[2] * (1.0 - 0.12 * shadow), 1.0)
                diff = (min(1.0, diff[0] * (1.0 + 0.10 * shadow)), min(1.0, diff[1] * (1.0 + 0.10 * shadow)), min(1.0, diff[2] * (1.0 + 0.12 * shadow)), 1.0)
                shadow_tint = tuple(float(v) for v in look.get("shadow_tint", (0.22, 0.34, 0.62)))
                brazier_fill = tuple(float(v) for v in look.get("brazier_fill", (1.0, 0.42, 0.14)))
                cool_mix = max(0.0, min(1.0, float(look.get("shadow_coolness", 0.0))))
                amb = tuple(max(0.0, min(1.0, amb[i] * (1.0 - 0.12 * cool_mix) + shadow_tint[i] * 0.12 * cool_mix + brazier_fill[i] * 0.025)) for i in range(3)) + (1.0,)
                diff = tuple(max(0.0, min(1.0, diff[i] + brazier_fill[i] * 0.035)) for i in range(3)) + (1.0,)
            fog_density = max(0.0, min(0.32, float(look.get("height_fog_density", 0.0))))
            if fog_density > 0.0:
                fog_c = (0.055, 0.075, 0.12, 1.0)
                f0 = min(f0, 1200.0 + (1.0 - fog_density) * 900.0)
                f1 = min(f1, max(f0 + 600.0, 9000.0 - fog_density * 15000.0))
            # Keep renderer-owned fog neutral and below clipping.  Warcraft's
            # map fog can be saturated green or nearly white, which otherwise
            # mixes with the LookDev grade and washes out the terrain.
            fog_rgb = [max(0.0, min(0.62, float(channel))) for channel in fog_c[:3]]
            green_cap = max(fog_rgb[0], fog_rgb[2]) * 1.18 + 0.02
            fog_rgb[1] = min(fog_rgb[1], green_cap)
            fog_c = (*fog_rgb, 1.0)
        return clear_c, amb, diff, sun, fog_c, f0, f1

    def _apply_diablo4_pbr_colors(
        self,
        colors: np.ndarray,
        normals: np.ndarray,
        heights: np.ndarray,
        has_water: np.ndarray,
        has_blight: np.ndarray,
    ) -> np.ndarray:
        """Approximate the Diablo IV material response in the legacy pipeline.

        The renderer still uses OpenGL's fixed-function vertex colors.  We use
        those colors as a stable, context-free material layer driven by slope,
        height and nearby water, including a restrained wet-stone highlight.
        """
        look = getattr(self, "_diablo4_lookdev_state", None)
        if not isinstance(look, dict) or not int(look.get("takeover_mode", 0)):
            return colors
        if colors.size == 0 or normals.shape != colors.shape:
            return colors
        try:
            profile_tint = np.asarray(look.get("base_tint", (1.0, 1.0, 1.0)), dtype=np.float32)
            rough_layers = np.asarray(look.get("pbr_roughness_layers", (0.9, 0.75, 0.5)), dtype=np.float32)
            if profile_tint.size != 3 or rough_layers.size != 3:
                return colors
            profile_tint = np.clip(profile_tint, 0.0, 1.0)
            rough_layers = np.clip(rough_layers, 0.0, 1.0)
            z = np.asarray(heights, dtype=np.float32)
            finite_z = z[np.isfinite(z)]
            if finite_z.size:
                z0, z1 = float(np.percentile(finite_z, 5.0)), float(np.percentile(finite_z, 95.0))
            else:
                z0, z1 = 0.0, 1.0
            z = np.nan_to_num(z, nan=z0, posinf=z1, neginf=z0)
            height_w = np.nan_to_num(np.clip((z - z0) / max(1.0, z1 - z0), 0.0, 1.0), nan=0.0, posinf=1.0, neginf=0.0)
            safe_normals = np.nan_to_num(np.asarray(normals, dtype=np.float32), nan=0.0, posinf=1.0, neginf=-1.0)
            slope_w = np.clip(1.0 - safe_normals[..., 2], 0.0, 1.0)
            water = np.nan_to_num(np.asarray(has_water, dtype=np.float32), nan=0.0, posinf=1.0, neginf=0.0)
            water_pad = np.pad(water, 1, mode="edge")
            wet_near = np.maximum.reduce((
                water_pad[1:-1, 1:-1], water_pad[:-2, 1:-1],
                water_pad[2:, 1:-1], water_pad[1:-1, :-2], water_pad[1:-1, 2:],
            ))
            blight = np.nan_to_num(np.asarray(has_blight, dtype=np.float32), nan=0.0, posinf=1.0, neginf=0.0)
            humidity_value = float(look.get("humidity", 0.0))
            humidity = max(0.0, min(1.0, humidity_value)) if math.isfinite(humidity_value) else 0.0
            wetness = np.clip(humidity * (0.28 + 0.72 * wet_near + 0.18 * blight) * (1.0 - 0.30 * height_w), 0.0, 1.0)
            low_w = np.clip(1.0 - 1.35 * slope_w - 0.28 * height_w, 0.0, 1.0)
            high_w = np.clip(1.25 * height_w + 0.48 * slope_w, 0.0, 1.0)
            mid_w = np.clip(1.0 - low_w - high_w, 0.0, 1.0)
            roughness = np.clip(low_w * rough_layers[0] + mid_w * rough_layers[1] + high_w * rough_layers[2], 0.0, 1.0)

            az = math.radians(float(look.get("sun_angle_deg", look.get("sun_azimuth", DIABLO4_LIGHT_AZIMUTH_DEG))))
            el = math.radians(float(look.get("sun_elevation", DIABLO4_LIGHT_ELEVATION_DEG)))
            sun = np.array((-math.cos(az) * math.cos(el), -math.sin(az) * math.cos(el), math.sin(el)), dtype=np.float32)
            ndotl = np.clip(np.sum(safe_normals * sun, axis=-1), 0.0, 1.0)
            shade = 0.70 + 0.30 * ndotl
            coolness_value = float(look.get("shadow_coolness", 0.0))
            coolness = max(0.0, min(1.0, coolness_value)) if math.isfinite(coolness_value) else 0.0
            shadow = np.clip((0.50 - ndotl) * 1.5, 0.0, 1.0) * coolness
            cool_tint = np.stack((1.0 - 0.08 * shadow, 1.0 - 0.02 * shadow, 1.0 + 0.12 * shadow), axis=-1)
            result = np.asarray(colors, dtype=np.float32) * profile_tint * shade[..., None] * cool_tint
            degreen_value = float(look.get("wet_moss_degreen_strength", 0.0))
            degreen = max(0.0, min(1.0, degreen_value)) if math.isfinite(degreen_value) else 0.0
            if degreen > 0.0:
                luminance = (
                    result[..., 0] * 0.299 + result[..., 1] * 0.587 + result[..., 2] * 0.114
                )
                neutral = np.stack((luminance * 0.86, luminance, luminance * 0.94), axis=-1)
                result = result * (1.0 - 0.55 * degreen) + neutral * (0.55 * degreen)
                green_cap = np.maximum(result[..., 0], result[..., 2]) * 1.18 + 0.02
                result[..., 1] = np.minimum(result[..., 1], green_cap)
            specular_value = float(look.get("ground_wetness_specular", look.get("wet_stone_specular", 0.0)))
            wet_stone_specular = max(0.0, min(2.0, specular_value)) if math.isfinite(specular_value) else 0.0
            specular = wetness * (1.0 - roughness) * wet_stone_specular
            result += specular[..., None] * np.array((0.20, 0.30, 0.42), dtype=np.float32)
            # Apply the palette guard after wet highlights as well.  Raw tile
            # texels can be saturated green even when the preset tint is safe.
            green_cap = np.maximum(result[..., 0], result[..., 2]) * 1.18 + 0.02
            result[..., 1] = np.minimum(result[..., 1], green_cap)
            return np.ascontiguousarray(np.clip(result, 0.0, 1.0), dtype=np.float32)
        except (TypeError, ValueError, FloatingPointError):
            return colors

    def _draw_weather_particles(self) -> None:
        if self._weather_pos is None and not any(r.weather_id and r.weather_id != "none" for r in self._regions):
            return
        weather = self._asset_loader.get_weather_slk() if self._asset_loader else {}
        _, _, right, up = self.cam.basis()
        try:
            if self._weather_pos is not None:
                pos = self._weather_pos + np.array(
                    [self.cam.target_x, self.cam.target_y, self.cam.target_z], np.float32
                )
                self._weather_batch(self._weather_id, weather, pos, right, up)
            for region in self._regions:
                wid = (region.weather_id or "").strip()
                if not wid or wid == "none":
                    continue
                w, h = region.right-region.left, region.top-region.bottom
                if w <= 0 or h <= 0:
                    continue
                meta = weather.get(wid, {})
                density = 600 if wid in ("RAhr", "SNhs") else 240
                count = min(512, max(4, int(density * w*h / 2800**2)))
                offset = (int(region.region_id)*43 + sum(map(ord, wid))) % 512
                seed = self._particle_slots[offset:offset+count]
                height = _number(meta.get("height")) or 1150.0
                rain = wid.startswith("RA")
                velocity = _number(meta.get("veloc")) or (-1150.0 if rain else -145.0)
                elapsed = time.perf_counter() - self._anim_t0
                ground = self.sample_ground_z(*self._w3e.world_to_grid(
                    region.left + w/2, region.bottom + h/2)) if self._w3e else 0.0
                pos = np.empty((count, 3), np.float32)
                pos[:, 0] = region.left + (seed[:, 0]*w - elapsed*(120 if rain else 35)) % w
                pos[:, 1] = region.bottom + (seed[:, 1]*h + 14*np.sin(seed[:, 2]*6 + elapsed)) % h
                pos[:, 2] = ground + (seed[:, 3]*height + velocity*elapsed) % height
                self._weather_batch(wid, weather, pos, right, up, region, ground, height)
        finally:
            self._reset_mdx_state()

    def _weather_batch(self, wid, weather, pos, right, up, region=None, ground=None, height=1150.0):
        meta = weather.get(wid, {})
        path = str(meta.get("tex_path") or "")
        tid = self._get_unit_gl_tex(path) if path else 0
        if not tid and region is None:
            self._procedural_weather(wid, pos)
            return
        if ground is None:
            ground = self.cam.target_z
        age = np.clip(1.0 - (pos[:, 2]-ground)/max(1.0, height), 0, 1)
        stages = ("start", "mid", "end")
        rain = wid.startswith("RA")
        beam = wid == "LRaa"
        fog = wid.startswith("FD")
        fallback = {"WOlw": (0.76, 0.66, 0.24), "LRaa": (1, 0.96, 0.78),
                    "FDbl": (0.16, 0.28, 0.56)}.get(wid, (0.8, 0.9, 1.0) if rain else (0.95, 0.97, 1.0))
        values = self._life_values(
            age, [meta.get("color_" + stage, fallback) for stage in stages],
            [meta.get("alpha_" + stage, 0.08 if beam or fog else 0.65) for stage in stages],
            [meta.get("scale_" + stage, 1.0) for stage in stages],
        )
        scale = values[:, 4:5]
        if rain:
            dx, dy = right*scale, (up*36 + right*5)*scale
        elif beam:
            dx, dy = right*78*scale, (up*550 - right*130)*scale
        else:
            radius = scale * (90 if fog else 4)
            dx, dy = right*radius, up*radius
        mode = 4 if meta.get("alpha_mode", int(beam)) == 1 else 2
        self._draw_billboards(pos, dx, dy, values[:, :4], tid, mode, region, weather=True)

    def _procedural_weather(self, wid: str, pos: np.ndarray) -> None:
        wx, wy, wz = pos.T
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glEnable(GL.GL_BLEND)

        if wid in ("RAlr", "RAhr"):
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glLineWidth(1.4 if wid == "RAhr" else 1.1)
            GL.glColor4f(0.72, 0.84, 0.98, 0.52 if wid == "RAhr" else 0.42)
            dx = -16.0 if wid == "RAhr" else -6.0
            dz = -92.0 if wid == "RAhr" else -64.0
            n = len(wx)
            if n > 0:
                verts = np.empty((n * 2, 3), dtype=np.float32)
                verts[0::2, 0] = wx
                verts[0::2, 1] = wy
                verts[0::2, 2] = wz
                verts[1::2, 0] = wx + dx
                verts[1::2, 1] = wy
                verts[1::2, 2] = wz + dz
                GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts)
                GL.glDrawArrays(GL.GL_LINES, 0, n * 2)
                GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        elif wid in ("SNls", "SNhs", "WOlw"):
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            if wid == "WOlw":
                GL.glPointSize(4.5)
                GL.glColor4f(0.76, 0.66, 0.24, 0.82)
            else:
                GL.glPointSize(4.2 if wid == "SNhs" else 3.2)
                GL.glColor4f(0.95, 0.97, 1.0, 0.85)
            n = len(wx)
            if n > 0:
                verts = np.column_stack((wx, wy, wz)).astype(np.float32, copy=False)
                GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts)
                GL.glDrawArrays(GL.GL_POINTS, 0, n)
                GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        elif wid == "LRaa":
            # 洛丹伦斜射光柱（加法混合体积光束，向量化批渲染）
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE)
            t_pulse = 0.08 + 0.03 * math.sin(self._anim_tick_count * 0.08)
            n = len(wx)
            if n > 0:
                w_beam = 78.0
                verts = np.empty((n * 4, 3), dtype=np.float32)
                verts[0::4, 0] = wx - w_beam
                verts[0::4, 1] = wy
                verts[0::4, 2] = wz + 1150.0
                verts[1::4, 0] = wx + w_beam
                verts[1::4, 1] = wy
                verts[1::4, 2] = wz + 1150.0
                verts[2::4, 0] = wx + w_beam + 260.0
                verts[2::4, 1] = wy + 180.0
                verts[2::4, 2] = wz - 40.0
                verts[3::4, 0] = wx - w_beam + 260.0
                verts[3::4, 1] = wy + 180.0
                verts[3::4, 2] = wz - 40.0
                cols = np.empty((n * 4, 4), dtype=np.float32)
                cols[0::4] = (1.0, 0.96, 0.78, t_pulse)
                cols[1::4] = (1.0, 0.96, 0.78, t_pulse)
                cols[2::4] = (1.0, 0.94, 0.70, 0.0)
                cols[3::4] = (1.0, 0.94, 0.70, 0.0)
                GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                GL.glEnableClientState(GL.GL_COLOR_ARRAY)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts)
                GL.glColorPointer(4, GL.GL_FLOAT, 0, cols)
                GL.glDrawArrays(GL.GL_QUADS, 0, n * 4)
                GL.glDisableClientState(GL.GL_COLOR_ARRAY)
                GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)

        GL.glDepthMask(GL.GL_TRUE)
        GL.glEnable(GL.GL_LIGHTING)

    def _ensure_water_anim_textures(self) -> int:
        if not self._water_anim_loaded:
            self._water_anim_loaded = True
            if self._asset_loader is not None:
                # 完整加载魔兽原版 45 帧动态水波（Water00~Water44.blp，保留原版自然涟漪质感，不做过曝裁切）
                for fi in range(45):
                    im = self._asset_loader.load_blp(rf"ReplaceableTextures\Water\Water{fi:02d}.blp")
                    if im is None:
                        continue
                    arr = np.array(im.convert("RGB"), dtype=np.float32)
                    arr = np.clip((arr - 135.0) * 1.15 + 140.0, 0.0, 255.0).astype(np.uint8)
                    th, tw, _ = arr.shape
                    tid = int(GL.glGenTextures(1))
                    GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_REPEAT)
                    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGB, tw, th, 0, GL.GL_RGB, GL.GL_UNSIGNED_BYTE, arr.tobytes())
                    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                    self._water_anim_tex_ids.append(tid)
        if self._water_anim_tex_ids:
            return self._water_anim_tex_ids[self._water_frame_idx % len(self._water_anim_tex_ids)]
        return self._get_terrain_gl_tex("__water__", (38, 72, 196))

    def _ensure_shore_wave_texture(self) -> int:
        if not self._shore_tex_loaded:
            self._shore_tex_loaded = True
            if self._asset_loader is not None:
                im = self._asset_loader.load_blp(r"Textures\ShorelineParticleXY.blp")
                if im is not None:
                    rgba = im.convert("RGBA")
                    tw, th = rgba.size
                    tid = int(GL.glGenTextures(1))
                    GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
                    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, tw, th, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, rgba.tobytes())
                    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                    self._shore_gl_tex = tid
        return self._shore_gl_tex

    def _invalidate_obj_wpm_overlay(self) -> None:
        self._obj_wpm_overlay = None
        self._obj_wpm_active = False
        self._wpm_grid_cache = None
        self._wpm_vbo_cache = None
        self._release_wpm_vbos()
        self._wpm_lines_cache = None

    def _get_obj_wpm_overlay(self) -> Tuple[bytearray, bytearray]:
        # In-place transforms invalidate explicitly. Also detect list replacement and resizing.
        stamp = (id(self._units), len(self._units))
        if self._obj_wpm_overlay is not None and self._wpm_unit_stamp != stamp:
            self._invalidate_obj_wpm_overlay()
        if self._obj_wpm_overlay is None:
            if self._w3e is None:
                return bytearray(), bytearray()
            load = self._asset_loader.load_path_tex_grid if self._asset_loader else lambda path: None
            self._obj_wpm_overlay = build_objects_wpm_overlay(
                self._w3e, self._doodads, self._doodad_meta_map, load, self._units, self._unit_meta_map
            )
            self._wpm_unit_stamp = stamp
            self._obj_wpm_active = any(np.frombuffer(a, np.uint8).any() for a in self._obj_wpm_overlay)
        return self._obj_wpm_overlay

    def _remove_generated_wpm_overrides(self) -> None:
        """On reload only, discard disk differences fully explained by pathTex."""
        w3e = self._w3e
        if w3e is None or w3e.wpm_override is None:
            return
        block, clear = self._get_obj_wpm_overlay()
        if self._obj_wpm_active:
            generated = w3e.build_wpm_grid(apply_override=False, extra_path_overlay=block,
                                           walkable_clear_mask=clear)
            overrides = np.frombuffer(w3e.wpm_override, np.uint8)
            overrides[overrides == np.frombuffer(generated, np.uint8)] = 0xFF
            if not np.any(overrides != 0xFF):
                w3e.wpm_override = None

    def mark_doodads_dirty(self) -> None:
        """标记装饰物静态分块合批与坐标缓存全量失效（在增删/地形高度变化时调用）。"""
        self._shadow_dirty = True
        self._invalidate_obj_wpm_overlay()
        self._doodad_batch_dirty = True
        self._doodad_dirty_chunks = None
        self._doodad_xyz_dirty = True

    def mark_doodad_indices_dirty(self, idxs: Iterable[int]) -> None:
        """仅标记指定索引装饰物所属的 1~2 个空间分块脏（平移/改高度/改朝向缩放时避免全量重建上万装饰物）。"""
        self._shadow_dirty = True
        self._invalidate_obj_wpm_overlay()
        idx_list = [int(i) for i in idxs if 0 <= int(i) < len(self._doodads)]
        if not idx_list:
            return
        self._doodad_xyz_dirty = True
        if self._doodad_batch_dirty and self._doodad_dirty_chunks is None:
            return
        if not self._doodad_chunk_map:
            self.mark_doodads_dirty()
            return
        dirty: Set[Tuple[int, int]] = set(self._doodad_dirty_chunks) if self._doodad_dirty_chunks is not None else set()
        chunk_sz = 2048.0
        for i in idx_list:
            old_ck = self._doodad_idx_chunk.get(i)
            if old_ck is not None:
                dirty.add(old_ck)
            d = self._doodads[i]
            new_ck = (int(math.floor(float(d.x) / chunk_sz)), int(math.floor(float(d.y) / chunk_sz)))
            dirty.add(new_ck)
        if dirty:
            self._doodad_dirty_chunks = dirty
            self._doodad_batch_dirty = True

    def set_dragging_doodads(self, dragging_idxs: Optional[Set[int]]) -> None:
        """仅在真正拖拽移动装饰物时将其临时移出静态分块，松手或普通点选不触发重建。"""
        want = set(dragging_idxs) if (dragging_idxs and len(dragging_idxs) <= 200) else set()
        if want == self._doodad_batch_excluded:
            return
        changed = want ^ self._doodad_batch_excluded
        self._doodad_batch_excluded = want
        self.mark_doodad_indices_dirty(changed)
        self.update()

    def mark_terrain_dirty(
        self,
        rebuild_minimap: bool = True,
        *,
        mesh_dirty: bool = True,
        doodads_dirty: Optional[bool] = None,
    ) -> None:
        if mesh_dirty:
            self._mesh_dirty = True
            self._invalidate_grass_mesh()
        self._wpm_grid_cache = None
        self._wpm_vbo_cache = None
        self._wpm_lines_cache = None
        self._release_wpm_vbos()
        if rebuild_minimap:
            self._minimap_dirty = True
        need_dood = rebuild_minimap if doodads_dirty is None else bool(doodads_dirty)
        if need_dood:
            self.mark_doodads_dirty()
        self.update()

    def set_doodads(
        self,
        doodads: List[PlacedDoodad],
        doodad_meta_map: Optional[Dict[str, Dict[str, str]]] = None,
        *,
        reset_pose_cache: bool = False,
    ) -> None:
        self._doodads = doodads
        if doodad_meta_map is not None:
            if reset_pose_cache or doodad_meta_map is not self._doodad_meta_map:
                self._doodad_meta_map = doodad_meta_map
                self._doodad_rest_pose_cache.clear()
                self._particle_profiles.clear()
        self.mark_doodads_dirty()
        self.update()

    def set_place_doodad_preview(self, did: str, variation: int, angle_deg: float, scale: float) -> None:
        self._place_doodad_preview = (did or "LTlt", max(0, int(variation)), float(angle_deg), float(scale))
        self.update()

    def set_doodad_place_mode(self, mode: str) -> None:
        self._doodad_place_mode = mode or "single"
        self.update()

    def set_placement_overlay(
        self,
        guide: Optional[List[Tuple[float, float]]] = None,
        points: Optional[List[Tuple[float, float]]] = None,
        closed: bool = False,
        label: str = "",
    ) -> None:
        self._placement_overlay_guide = list(guide) if guide else []
        self._placement_overlay_points = list(points) if points else []
        self._placement_overlay_closed = bool(closed)
        self._placement_overlay_label = str(label or "")
        self.update()

    def set_place_unit_preview(self, uid: str, player: int, angle_deg: float, scale: float) -> None:
        self._place_preview = (uid or "hfoo", int(player), float(angle_deg), float(scale))
        self._sync_anim_timer()
        self.update()

    def set_tool_state(
        self,
        tool: str,
        brush_radius: int,
        brush_shape: str,
        show_grid,
        show_pathing,
    ) -> None:
        g_lvl = int(show_grid) if isinstance(show_grid, int) and not isinstance(show_grid, bool) else (128 if show_grid else 0)
        p_mode = str(show_pathing) if isinstance(show_pathing, str) else ("basic" if show_pathing else "off")
        need_rebuild = (p_mode != self._pathing_mode) or ((tool == "flags") != (self._tool == "flags"))
        self._tool = tool
        self._brush_radius = max(1, int(brush_radius))
        self._brush_shape = brush_shape
        self._grid_level = g_lvl
        self._show_grid = g_lvl > 0
        self._pathing_mode = p_mode
        self._show_pathing = p_mode != "off"
        if need_rebuild:
            self._mesh_dirty = True
        self.update()

    def set_snap_units(self, snap_units: int) -> None:
        self._snap_units = max(0, int(snap_units))
        self.update()

    def set_hidden_scene_keys(self, hidden_keys: set[str]) -> None:
        new_h = set(hidden_keys)
        if new_h != self._hidden_scene_keys:
            self._hidden_scene_keys = new_h
            self._doodad_batch_dirty = True
            self._doodad_dirty_chunks = None
        self.update()

    def set_selection(
        self,
        unit_idx: Optional[int],
        region_idx: Optional[int],
        region_drag: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None,
        doodad_idx: Optional[int] = None,
        unit_idxs: Optional[set[int]] = None,
        doodad_idxs: Optional[set[int]] = None,
    ) -> None:
        self._selected_unit_idx = unit_idx
        self._selected_doodad_idx = doodad_idx
        self._selected_unit_idxs = set(unit_idxs) if unit_idxs is not None else ({unit_idx} if unit_idx is not None else set())
        self._selected_doodad_idxs = set(doodad_idxs) if doodad_idxs is not None else ({doodad_idx} if doodad_idx is not None else set())
        # 普通点选/框选不再移出静态分块，直接叠加绿色选中光圈（零重建、0ms 响应）
        if self._doodad_batch_excluded and not (self._doodad_batch_excluded <= self._selected_doodad_idxs):
            stale = self._doodad_batch_excluded - self._selected_doodad_idxs
            self._doodad_batch_excluded &= self._selected_doodad_idxs
            self.mark_doodad_indices_dirty(stale)
        self._selected_region_idx = region_idx
        self._region_drag = region_drag
        self.update()

    def reset_camera(self) -> None:
        if self._w3e is None:
            return
        self._ensure_terrain_mesh()
        mx, my = self._w3e.grid_to_world((self._w3e.grid_w - 1) * 0.5, (self._w3e.grid_h - 1) * 0.5)
        mz = self.sample_ground_z((self._w3e.grid_w - 1) * 0.5, (self._w3e.grid_h - 1) * 0.5)
        self.cam.reset_to_we(mx, my, mz, distance=1850.0)
        self.update()

    def set_custom_tex_override(self, tile_code: str, img_path: Optional[str]) -> None:
        if img_path:
            self._custom_tex_overrides[tile_code] = img_path
        else:
            self._custom_tex_overrides.pop(tile_code, None)
        self.invalidate_terrain_textures()

    def invalidate_terrain_textures(self) -> None:
        self._clear_gl_texture_dict(self._gl_tex_cache)
        self._gl_tex_meta.clear()
        self._mesh_dirty = True
        self._minimap_dirty = True
        self.update()

    def _resolve_blp_path(self, tex_key: str) -> Optional[str]:
        """优先从魔兽客户端 SLK (Terrain.slk / CliffTypes.slk) 动态解析贴图路径，兼容全部 100+ 原版图块与悬崖类型。"""
        if self._asset_loader is not None:
            if tex_key.startswith("__cliff__:"):
                cid = tex_key.split(":", 1)[1]
                cinfo = self._asset_loader.get_cliff_slk().get(cid)
                if cinfo and cinfo.get("tex"):
                    return cinfo["tex"]
                return _TILE_CODE_TO_BLP.get("__cliff__")
            t_slk = self._asset_loader.get_terrain_slk()
            if tex_key in t_slk:
                return t_slk[tex_key]
        return _TILE_CODE_TO_BLP.get(tex_key)

    @staticmethod
    def _classify_terrain_atlas(w: int, h: int) -> Tuple[bool, int, int]:
        """判定魔兽地表图集维度（支持标清 256/512 与高清 512x512/1024x512/2048x1024：恒定 4 行，2:1 为 8×4，1:1 为 4×4）。"""
        if h >= 256 and w >= 256 and h % 4 == 0:
            if w == h * 2:
                return (True, 8, 4)
            if w == h:
                return (True, 4, 4)
        return (False, 1, 1)

    def _probe_terrain_atlas_meta(self, tex_key: str) -> Tuple[bool, int, int]:
        """探测地表纹理是否为魔兽 16/32 格透明过渡图集（兼容标清与 2x/4x 高清图集：8x4 或 4x4）。"""
        if tex_key in self._gl_tex_meta:
            return self._gl_tex_meta[tex_key]
        if tex_key.startswith("__cliff__") or tex_key in ("__cliff_rock__", "__water__"):
            meta = (False, 1, 1)
            self._gl_tex_meta[tex_key] = meta
            return meta
        override_path = self._custom_tex_overrides.get(tex_key)
        if override_path:
            try:
                from pathlib import Path as _P
                from ..terrain_editor.mdx_renderer import decode_blp1
                p = _P(override_path)
                if p.is_file():
                    raw = p.read_bytes()
                    im = decode_blp1(raw) if raw[:4] == b"BLP1" else Image.open(p)
                    if im is not None:
                        w, h = im.size
                        meta = self._classify_terrain_atlas(w, h) if raw[:4] == b"BLP1" else (False, 1, 1)
                        self._gl_tex_meta[tex_key] = meta
                        return meta
            except Exception:
                pass
        blp_path = self._resolve_blp_path(tex_key)
        if blp_path and self._asset_loader is not None:
            raw_img = self._asset_loader.load_blp(blp_path)
            if raw_img is not None:
                w, h = raw_img.size
                meta = self._classify_terrain_atlas(w, h)
                self._gl_tex_meta[tex_key] = meta
                return meta
        meta = (False, 1, 1)
        self._gl_tex_meta[tex_key] = meta
        return meta

    # ── 魔兽原版 BLP1 地表与悬崖 GPU 纹理加载 ─────────────────────────────────
    def _get_terrain_gl_tex(self, tex_key: str, fallback_rgb: Tuple[int, int, int] = (92, 134, 62)) -> int:
        if tex_key in self._gl_tex_cache:
            return self._gl_tex_cache[tex_key]
        img_rgba: Optional[Image.Image] = None
        is_atlas = False
        atlas_cols, atlas_rows = 1, 1

        # 1. 优先使用项目内绑定的自定义纹理图（.blp/.png/.tga/.jpg）
        override_path = self._custom_tex_overrides.get(tex_key)
        if override_path:
            try:
                from pathlib import Path as _P
                from ..terrain_editor.mdx_renderer import decode_blp1
                p = _P(override_path)
                if p.is_file():
                    raw = p.read_bytes()
                    im = decode_blp1(raw) if raw[:4] == b"BLP1" else Image.open(p)
                    if im is not None:
                        img_rgba = im.convert("RGBA")
                        w, h = img_rgba.size
                        if raw[:4] == b"BLP1":
                            is_atlas, atlas_cols, atlas_rows = self._classify_terrain_atlas(w, h)
            except Exception:
                img_rgba = None

        blp_path = self._resolve_blp_path(tex_key)
        if img_rgba is None and blp_path and self._asset_loader is not None:
            raw_img = self._asset_loader.load_blp(blp_path)
            if raw_img is not None:
                img_rgba = raw_img.convert("RGBA")
                w, h = img_rgba.size
                if tex_key.startswith("__cliff__") or tex_key in ("__cliff_rock__", "__water__"):
                    if tex_key == "__cliff_rock__":
                        tpx = h // 4 if (h >= 256 and (w == h or w == h * 2)) else 64
                        img_rgba = img_rgba.crop((0, 0, tpx, tpx)) if (w >= 256 and h >= 256) else img_rgba
                    is_atlas, atlas_cols, atlas_rows = False, 1, 1
                else:
                    # 完整加载魔兽 8x4 / 4x4 RGBA 过渡图集（兼容 512x256 / 256x256 及 2x/4x 高清 1024x512 / 512x512）
                    is_atlas, atlas_cols, atlas_rows = self._classify_terrain_atlas(w, h)

        if img_rgba is None:
            # 兜底程序化纹理
            rng = np.random.default_rng(abs(hash(tex_key)) & 0xFFFFFFFF)
            noise = rng.uniform(0.86, 1.12, (64, 64, 1)).astype(np.float32)
            base = np.array(fallback_rgb, dtype=np.float32).reshape(1, 1, 3)
            rgb_arr = np.clip(base * noise, 0, 255).astype(np.uint8)
            a_arr = np.full((64, 64, 1), 255, dtype=np.uint8)
            img_rgba = Image.fromarray(np.concatenate([rgb_arr, a_arr], axis=-1), "RGBA")
            is_atlas, atlas_cols, atlas_rows = False, 1, 1

        tw, th = img_rgba.size
        self._gl_tex_meta[tex_key] = (is_atlas, atlas_cols, atlas_rows)
        tid = int(GL.glGenTextures(1))
        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        wrap_mode = GL.GL_CLAMP_TO_EDGE if is_atlas else GL.GL_REPEAT
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, wrap_mode)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, wrap_mode)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, tw, th, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, img_rgba.tobytes())
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        self._gl_tex_cache[tex_key] = tid
        return tid

    def _get_cliff_mdx(self, code: str, model_dir: str = "Cliffs", var: int = 0) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
        key = f"{model_dir}|{code}|{var}"
        if key in self._cliff_mdx_cache:
            return self._cliff_mdx_cache[key]
        if self._asset_loader is None:
            return None
        raw = self._asset_loader.read_asset_bytes(rf"Doodads\Terrain\{model_dir}\{model_dir}{code}{var}.mdx")
        if not raw and var != 0:
            raw = self._asset_loader.read_asset_bytes(rf"Doodads\Terrain\{model_dir}\{model_dir}{code}0.mdx")
        if not raw and model_dir != "Cliffs":
            raw = self._asset_loader.read_asset_bytes(rf"Doodads\Terrain\Cliffs\Cliffs{code}0.mdx")
        parsed = _parse_cliff_mdx_raw(raw) if raw else None
        self._cliff_mdx_cache[key] = parsed
        return parsed

    def _build_cliff_mdx_batch(
        self,
        cell_cliff: np.ndarray,
        layer: np.ndarray,
        gh_arr: np.ndarray,
        C_grid: np.ndarray,
        N_grid: np.ndarray,
        w3e: W3eMap,
        has_ramp: Optional[np.ndarray] = None,
        ramp_mid_lift: Optional[np.ndarray] = None,
    ) -> Tuple[Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]], np.ndarray]:
        """按悬崖类型分批构建原版 CliffsXXXX{var}.mdx（支持 CLdi/CLgr 及全部图块集 CliffTypes.slk 贴图与变体）。"""
        fallback_mask = np.zeros_like(cell_cliff, dtype=bool)
        ys_m, xs_m = np.nonzero(cell_cliff)
        if len(ys_m) == 0:
            return {}, fallback_mask
        cliff_type_arr = ((np.asarray(w3e.cliff_and_layers, dtype=np.uint8) >> 4) & 0x0F).reshape(w3e.grid_h, w3e.grid_w)
        cliff_var_arr = ((np.asarray(w3e.details, dtype=np.uint8) >> 5) & 0x07).reshape(w3e.grid_h, w3e.grid_w)
        cliff_slk = self._asset_loader.get_cliff_slk() if self._asset_loader is not None else {}

        layer = np.asarray(layer, np.float32)
        ground = (np.asarray(gh_arr, np.float32)-8192.0)*0.25
        if ramp_mid_lift is not None:
            ground += ramp_mid_lift
        padded = np.pad(layer, 1, mode="edge")
        downhill = _cliff_unit(np.stack((
            padded[1:-1, :-2]-padded[1:-1, 2:],
            padded[:-2, 1:-1]-padded[2:, 1:-1]), axis=-1))
        grouped = {}
        profiles = np.zeros(cell_cliff.shape, np.int32)

        for gy, gx in zip(ys_m.tolist(), xs_m.tolist()):
            l_bl = int(layer[gy, gx])
            l_tl = int(layer[gy + 1, gx])
            l_tr = int(layer[gy + 1, gx + 1])
            l_br = int(layer[gy, gx + 1])
            l_min = min(l_bl, l_tl, l_tr, l_br)
            l_max = max(l_bl, l_tl, l_tr, l_br)
            span = l_max - l_min
            if span <= 0:
                continue

            n_cliffs = len(w3e.cliff_tiles)
            # 优先从抬高侧角点解析本悬崖格的真实悬崖类型（避免底边悬崖因左下角在低地 ct=15 而错误回退为 0 号悬崖）
            corners_info = (
                (l_bl, int(cliff_type_arr[gy, gx])),
                (l_tl, int(cliff_type_arr[gy + 1, gx])),
                (l_tr, int(cliff_type_arr[gy + 1, gx + 1])),
                (l_br, int(cliff_type_arr[gy, gx + 1])),
            )
            ct = -1
            for lv_c, ct_c in corners_info:
                if lv_c == l_max and ct_c < n_cliffs:
                    ct = ct_c
                    break
            if ct < 0:
                for _lv_c, ct_c in corners_info:
                    if ct_c < n_cliffs:
                        ct = ct_c
                        break
            if ct < 0:
                ct = 0
            cid = w3e.cliff_tiles[ct] if w3e.cliff_tiles else "CLdi"
            mdir = cliff_slk.get(cid, {}).get("model_dir") or ("CityCliffs" if cid == "CDsq" else "Cliffs")
            cvar = int(cliff_var_arr[gy, gx]) % 3

            ramps = ()
            used_c = (
                min(2, l_bl - l_min),
                min(2, l_tl - l_min),
                min(2, l_tr - l_min),
                min(2, l_br - l_min),
            )
            code = "".join(chr(65 + c) for c in used_c)
            mesh = None
            if has_ramp is not None:
                ramps = (bool(has_ramp[gy, gx]), bool(has_ramp[gy + 1, gx]),
                         bool(has_ramp[gy + 1, gx + 1]), bool(has_ramp[gy, gx + 1]))
                if any(ramps) and not all(ramps):
                    ramp_dir = cliff_slk.get(cid, {}).get("ramp_dir") or "CliffTrans"
                    low = "X" if span >= 2 else "L"
                    trans_code = "".join(("H" if d else low) if ramp else chr(65 + d)
                                         for d, ramp in zip(used_c, ramps))
                    for trans in dict.fromkeys((trans_code, trans_code.replace("X", "L"))):
                        mesh = self._get_cliff_mdx(trans, ramp_dir, cvar)
                        if mesh is None and cvar:
                            mesh = self._get_cliff_mdx(trans, ramp_dir, 0)
                        if mesh is not None:
                            break
            if mesh is None:
                mesh = self._get_cliff_mdx(code, mdir, cvar)
            if mesh is None:
                used_c = (
                    1 if l_bl > l_min else 0,
                    1 if l_tl > l_min else 0,
                    1 if l_tr > l_min else 0,
                    1 if l_br > l_min else 0,
                )
                code = "".join(chr(65 + c) for c in used_c)
                mesh = self._get_cliff_mdx(code, mdir, 0)
            if mesh is None:
                fallback_mask[gy, gx] = True
                continue

            if not len(mesh[0]) or len(mesh[0]) % 3 or len(mesh[2]) != len(mesh[0]):
                fallback_mask[gy, gx] = True
                continue
            ramp = any(ramps)
            grouped.setdefault((cid, mdir), []).append((gx, gy, l_min, span, ramp, mesh))
            profiles[gy, gx] = -1 if ramp else 1 + 4*l_min + 2*(min(span, 2)-1) + (mdir == "CityCliffs")

        def shared_seams(p):
            a, b = p[:, :-1], p[:, 1:]
            mask = (a != b) & (a != 0) & (b != 0)
            return np.pad(mask, ((0, 0), (1, 1))) if mask.any() else None

        seams = shared_seams(profiles), shared_seams(profiles.T)
        out = {}
        for (cid, mdir), cells in grouped.items():
            # Bound intermediate memory for unusually detailed custom MDX meshes.
            chunks = []
            start = count = 0
            for i, cell in enumerate(cells):
                size = len(cell[5][0])
                if count and count + size > 24576:
                    chunks.append(_cliff_chunk(cells[start:i], layer, ground, C_grid[..., 0],
                                               N_grid, downhill, w3e, mdir == "CityCliffs", seams))
                    start, count = i, 0
                count += size
            chunks.append(_cliff_chunk(cells[start:], layer, ground, C_grid[..., 0],
                                       N_grid, downhill, w3e, mdir == "CityCliffs", seams))
            out[f"__cliff__:{cid}"] = (chunks[0] if len(chunks) == 1 else
                                      tuple(np.concatenate(parts) for parts in zip(*chunks)))
        return out, fallback_mask

    def _ensure_terrain_mesh(self) -> None:
        if not self._mesh_dirty or self._w3e is None:
            return
        w3e = self._w3e
        gw, gh = w3e.grid_w, w3e.grid_h
        self._gw, self._gh = gw, gh

        gh_arr = np.asarray(w3e.ground_heights, dtype=np.float32).reshape(gh, gw)
        layer = (np.asarray(w3e.cliff_and_layers, dtype=np.uint8) & 0x0F).reshape(gh, gw)
        ft = np.asarray(w3e.flags_and_texs, dtype=np.uint8).reshape(gh, gw)
        tex_idx = ft & 0x0F
        has_ramp = (ft & 0x10) != 0
        has_blight = (ft & 0x20) != 0
        has_water = (ft & 0x40) != 0
        has_bound = (ft & 0x80) != 0

        # 魔兽3 原版 2 格深斜坡中间顶点抬升半层 (+64)：自身带 0x10 且一侧邻点为 (layer+1)*、对侧邻点为 (layer)*
        ramp_pad = np.pad(has_ramp, 1, mode="constant", constant_values=False)
        lay_pad = np.pad(layer.astype(np.int16), 1, mode="edge")
        l_cur = layer.astype(np.int16)
        mid_h1 = has_ramp & ramp_pad[1:-1, :-2] & ramp_pad[1:-1, 2:] & (lay_pad[1:-1, :-2] == l_cur + 1) & (lay_pad[1:-1, 2:] == l_cur)
        mid_h2 = has_ramp & ramp_pad[1:-1, :-2] & ramp_pad[1:-1, 2:] & (lay_pad[1:-1, 2:] == l_cur + 1) & (lay_pad[1:-1, :-2] == l_cur)
        mid_v1 = has_ramp & ramp_pad[:-2, 1:-1] & ramp_pad[2:, 1:-1] & (lay_pad[:-2, 1:-1] == l_cur + 1) & (lay_pad[2:, 1:-1] == l_cur)
        mid_v2 = has_ramp & ramp_pad[:-2, 1:-1] & ramp_pad[2:, 1:-1] & (lay_pad[2:, 1:-1] == l_cur + 1) & (lay_pad[:-2, 1:-1] == l_cur)
        ramp_mid_lift = np.where(mid_h1 | mid_h2 | mid_v1 | mid_v2, 64.0, 0.0).astype(np.float32)

        Z = (gh_arr - 8192.0) * 0.25 + (layer.astype(np.float32) - 2.0) * 128.0 + ramp_mid_lift
        self._Z_grid = Z
        self._invalidate_grass_mesh()
        self._re_ground_paths = None
        self._release_terrain_vbos()
        self._grid_512_verts = None
        self._grid_128_verts = None
        self._grid_64_cache = None
        self._grid_32_cache = None

        xy_key = (gw, gh, float(w3e.center_x), float(w3e.center_y))
        xy_cache = getattr(self, "_xy_grid_cache", None)
        if xy_cache is not None and xy_cache[0] == xy_key:
            xs, ys, XX, YY = xy_cache[1], xy_cache[2], xy_cache[3], xy_cache[4]
        else:
            xs = w3e.center_x + np.arange(gw, dtype=np.float32) * 128.0
            ys = w3e.center_y + np.arange(gh, dtype=np.float32) * 128.0
            XX, YY = np.meshgrid(xs, ys)
            self._xy_grid_cache = (xy_key, xs, ys, XX, YY)

        # 平滑顶点法线（严格对齐 WE：仅对地形起伏与斜坡过渡求导，绝不混入陡崖阶跃）
        Z_gh = (gh_arr - 8192.0) * 0.25 + ramp_mid_lift
        dzdx = np.zeros_like(Z_gh)
        dzdy = np.zeros_like(Z_gh)
        dzdx[:, 1:-1] = (Z_gh[:, 2:] - Z_gh[:, :-2]) / 256.0
        dzdy[1:-1, :] = (Z_gh[2:, :] - Z_gh[:-2, :]) / 256.0
        nx, ny, nz = -dzdx, -dzdy, np.ones_like(Z_gh)
        inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-6)
        N_grid = np.stack([nx * inv_l, ny * inv_l, nz * inv_l], axis=-1).astype(np.float32)

        self._N_grid = N_grid
        self._water_grid = None
        # 顶点调制色（保持纯白不压黑悬崖，叠加魔兽3 地图边界黑幕平滑渐变：w3i.ini 镜头范围 + 0x4000 边缘位 + 0x80 用户黑幕位）
        C_grid = np.ones((gh, gw, 3), dtype=np.float32)
        wr_all = np.asarray(w3e.water_raws, dtype=np.uint16).reshape(gh, gw)
        map_edge = (wr_all & 0x4000) != 0
        bnd_fade = self._compute_boundary_fade(XX, YY, has_bound | map_edge, w3e)
        C_grid *= bnd_fade[..., None]

        # 判定每个格（(gh-1) x (gw-1)）的悬崖状态与纹理归属
        l00 = layer[:-1, :-1]
        l10 = layer[:-1, 1:]
        l01 = layer[1:, :-1]
        l11 = layer[1:, 1:]
        l_min = np.minimum(np.minimum(l00, l10), np.minimum(l01, l11))
        l_max = np.maximum(np.maximum(l00, l10), np.maximum(l01, l11))
        # 对齐魔兽3 WE 斜坡判定：严格跨 1 层直边无水悬崖、四角带斜坡位、且沿悬崖方向至少 2 格宽
        cell_water_any = has_water[:-1, :-1] | has_water[:-1, 1:] | has_water[1:, :-1] | has_water[1:, 1:]
        all4_ramp = has_ramp[:-1, :-1] & has_ramp[:-1, 1:] & has_ramp[1:, :-1] & has_ramp[1:, 1:]
        is_h1 = ((l_max - l_min) == 1) & (l00 == l10) & (l01 == l11) & (l00 != l01) & all4_ramp & (~cell_water_any)
        is_v1 = ((l_max - l_min) == 1) & (l00 == l01) & (l10 == l11) & (l00 != l10) & all4_ramp & (~cell_water_any)
        ph = np.pad(is_h1, ((0, 0), (1, 1)), mode="constant", constant_values=False)
        pv = np.pad(is_v1, ((1, 1), (0, 0)), mode="constant", constant_values=False)
        cell_ramp = (is_h1 & (ph[:, :-2] | ph[:, 2:])) | (is_v1 & (pv[:-2, :] | pv[2:, :]))
        cell_cliff = (l_min != l_max) & (~cell_ramp)
        cell_blight = has_blight[:-1, :-1] & (~cell_cliff)

        if self._pathing_mode != "off":
            l_pad = np.pad(layer, 1, mode="edge")
            cliff_v = (
                (layer != l_pad[:-2, 1:-1])
                | (layer != l_pad[2:, 1:-1])
                | (layer != l_pad[1:-1, :-2])
                | (layer != l_pad[1:-1, 2:])
            ) & (~has_ramp)
            deep_w = has_water & (layer == 0)
            shallow_w = has_water & (layer > 0)
            unwalk = cliff_v | has_bound | deep_w
            if self._pathing_mode == "buildable":
                # 可建造坡度分析：检测相邻起伏高度差（魔兽不可建造坡度阈值约 > 64 单位/格）
                z_pad = np.pad(Z_gh, 1, mode="edge")
                steep_slope = (
                    (np.abs(Z_gh - z_pad[:-2, 1:-1]) > 42.0)
                    | (np.abs(Z_gh - z_pad[2:, 1:-1]) > 42.0)
                    | (np.abs(Z_gh - z_pad[1:-1, :-2]) > 42.0)
                    | (np.abs(Z_gh - z_pad[1:-1, 2:]) > 42.0)
                )
                buildable = (~unwalk) & (~shallow_w) & (~has_ramp) & (~steep_slope)
                C_grid = np.where(buildable[..., None], np.array([0.38, 0.92, 0.45], dtype=np.float32), C_grid)
                C_grid = np.where((steep_slope & (~unwalk) & (~shallow_w))[..., None], np.array([0.98, 0.80, 0.22], dtype=np.float32), C_grid)
                C_grid = np.where(shallow_w[..., None], np.array([0.75, 0.35, 0.95], dtype=np.float32), C_grid)
                C_grid = np.where(unwalk[..., None], np.array([1.0, 0.25, 0.25], dtype=np.float32), C_grid)
                C_grid = np.where(has_ramp[..., None], np.array([0.22, 0.95, 1.0], dtype=np.float32), C_grid)
            elif self._pathing_mode == "walk_only":
                # 纯地面行走通道分析：绿色可走、青色斜坡打通、浅蓝浅水涉水、鲜红禁走（悬崖/深水/边界）
                walkable_g = (~unwalk) & (~shallow_w) & (~has_ramp)
                C_grid = np.where(walkable_g[..., None], np.array([0.34, 0.90, 0.46], dtype=np.float32), C_grid)
                C_grid = np.where(shallow_w[..., None], np.array([0.38, 0.78, 0.98], dtype=np.float32), C_grid)
                C_grid = np.where(unwalk[..., None], np.array([1.0, 0.22, 0.22], dtype=np.float32), C_grid)
                C_grid = np.where(has_ramp[..., None], np.array([0.22, 0.96, 1.0], dtype=np.float32), C_grid)
            elif self._pathing_mode == "fly_only":
                # 纯空中飞行通道分析：仅地图边界黑幕与手刷禁飞 (0x04) 阻挡，其余全图绿色可飞
                fly_ok = ~has_bound
                C_grid = np.where(fly_ok[..., None], np.array([0.30, 0.88, 0.62], dtype=np.float32), C_grid)
                C_grid = np.where(has_bound[..., None], np.array([0.95, 0.20, 0.45], dtype=np.float32), C_grid)
            elif self._pathing_mode == "water_nav":
                # 水域与两栖导航分析：深蓝深水(船只)、青蓝浅水(涉水/两栖)、灰绿陆地、红悬崖边界
                land_ok = (~has_water) & (~cliff_v) & (~has_bound)
                C_grid = np.where(land_ok[..., None], np.array([0.52, 0.74, 0.48], dtype=np.float32), C_grid)
                C_grid = np.where(shallow_w[..., None], np.array([0.24, 0.86, 0.96], dtype=np.float32), C_grid)
                C_grid = np.where(deep_w[..., None], np.array([0.16, 0.42, 0.98], dtype=np.float32), C_grid)
                C_grid = np.where((cliff_v | has_bound)[..., None], np.array([0.95, 0.25, 0.25], dtype=np.float32), C_grid)
            elif self._pathing_mode == "slope_heat":
                # 高地层级与坡度热力分析：按悬崖层高梯度着色 + 陡坡橙红预警
                z_pad = np.pad(Z_gh, 1, mode="edge")
                dz = np.maximum.reduce([
                    np.abs(Z_gh - z_pad[:-2, 1:-1]),
                    np.abs(Z_gh - z_pad[2:, 1:-1]),
                    np.abs(Z_gh - z_pad[1:-1, :-2]),
                    np.abs(Z_gh - z_pad[1:-1, 2:]),
                ])
                l_norm = np.clip((layer.astype(np.float32) - 1.0) / 5.0, 0.0, 1.0)
                heat_r = np.clip(0.18 + 0.78 * l_norm, 0.0, 1.0)
                heat_g = np.clip(0.76 - 0.42 * np.abs(l_norm - 0.45), 0.0, 1.0)
                heat_b = np.clip(0.92 - 0.78 * l_norm, 0.0, 1.0)
                C_grid = np.stack([heat_r, heat_g, heat_b], axis=-1).astype(np.float32)
                C_grid = np.where((dz > 42.0)[..., None], np.array([0.98, 0.62, 0.14], dtype=np.float32), C_grid)
                C_grid = np.where(cliff_v[..., None], np.array([0.96, 0.18, 0.26], dtype=np.float32), C_grid)
                C_grid = np.where(has_ramp[..., None], np.array([0.22, 0.96, 1.0], dtype=np.float32), C_grid)
            elif self._pathing_mode == "blight_bound":
                # 荒芜 / 边界 / 斜坡专项检查
                C_grid = np.where(has_blight[..., None], np.array([0.68, 0.30, 0.95], dtype=np.float32), C_grid)
                C_grid = np.where((has_ramp & (~has_bound))[..., None], np.array([0.22, 0.96, 1.0], dtype=np.float32), C_grid)
                C_grid = np.where(has_bound[..., None], np.array([0.96, 0.14, 0.34], dtype=np.float32), C_grid)
            else:
                C_grid = np.where(shallow_w[..., None], np.array([0.75, 0.35, 0.95], dtype=np.float32), C_grid)
                C_grid = np.where(unwalk[..., None], np.array([1.0, 0.25, 0.25], dtype=np.float32), C_grid)
                C_grid = np.where(has_ramp[..., None], np.array([0.22, 0.95, 1.0], dtype=np.float32), C_grid)
        elif self._tool == "flags":
            # 坡道工具模式下青色高亮无黑幕覆盖的已铺设斜坡，绝不冲掉边界黑幕 (0x80)
            C_grid = np.where((has_ramp & (~has_bound))[..., None], np.array([0.35, 0.96, 1.0], dtype=np.float32), C_grid)

        if (self._pathing_mode == "off" and self._tool != "flags"
                and not (self._terrain_shader_ready and self._diablo4_lookdev_state.get("v2_preview"))):
            C_grid = self._apply_diablo4_pbr_colors(C_grid, N_grid, Z, has_water, has_blight)

        # ── 魔兽3 悬崖关联顶点地表覆写（严格读取 CliffTypes.slk: groundTile，即使已被移出 ground_tiles 槽位仍按原版引擎渲染）──
        render_tiles = list(w3e.ground_tiles)
        eff_tex = tex_idx.copy()
        if np.any(cell_cliff):
            cliff_type_arr = ((np.asarray(w3e.cliff_and_layers, dtype=np.uint8) >> 4) & 0x0F).reshape(gh, gw)
            cliff_slk = self._asset_loader.get_cliff_slk() if self._asset_loader is not None else {}
            cliff_ground_map: Dict[int, int] = {}
            for ci, ccode in enumerate(w3e.cliff_tiles):
                gt_code = cliff_slk.get(ccode, {}).get("ground_tile", "")
                gt_idx = 0
                if gt_code:
                    if gt_code not in render_tiles:
                        render_tiles.append(gt_code)
                    gt_idx = render_tiles.index(gt_code)
                elif ccode.endswith("gr") or ccode == "CLgr":
                    for gi, gcode in enumerate(render_tiles):
                        if gcode.endswith("grs") or gcode == "Lgrs":
                            gt_idx = gi
                            break
                cliff_ground_map[ci] = gt_idx
            # 标记所有接触悬崖格的顶点（含四角），并按悬崖格抬高侧真实悬崖类型传播到未设置(15)的山脚顶点
            n_cliffs = len(w3e.cliff_tiles)
            cliff_touch = np.zeros((gh, gw), dtype=bool)
            inferred_ct = np.full((gh, gw), -1, dtype=np.int16)
            ys_cc, xs_cc = np.nonzero(cell_cliff)
            for cy_i, cx_i in zip(ys_cc.tolist(), xs_cc.tolist()):
                l00, l01 = int(layer[cy_i, cx_i]), int(layer[cy_i + 1, cx_i])
                l11, l10 = int(layer[cy_i + 1, cx_i + 1]), int(layer[cy_i, cx_i + 1])
                lmx = max(l00, l01, l11, l10)
                cinfo = (
                    (cy_i, cx_i, l00, int(cliff_type_arr[cy_i, cx_i])),
                    (cy_i + 1, cx_i, l01, int(cliff_type_arr[cy_i + 1, cx_i])),
                    (cy_i + 1, cx_i + 1, l11, int(cliff_type_arr[cy_i + 1, cx_i + 1])),
                    (cy_i, cx_i + 1, l10, int(cliff_type_arr[cy_i, cx_i + 1])),
                )
                cell_ct = -1
                for _vy, _vx, lv_c, ct_c in cinfo:
                    if lv_c == lmx and ct_c < n_cliffs:
                        cell_ct = ct_c
                        break
                if cell_ct < 0:
                    for _vy, _vx, _lv_c, ct_c in cinfo:
                        if ct_c < n_cliffs:
                            cell_ct = ct_c
                            break
                if cell_ct < 0:
                    cell_ct = 0
                for vy, vx, _lv_c, _ct_c in cinfo:
                    cliff_touch[vy, vx] = True
                    if inferred_ct[vy, vx] < 0:
                        inferred_ct[vy, vx] = cell_ct

            ys_ct, xs_ct = np.nonzero(cliff_touch)
            for vy, vx in zip(ys_ct.tolist(), xs_ct.tolist()):
                ct = int(cliff_type_arr[vy, vx])
                if ct >= n_cliffs:
                    ct = int(inferred_ct[vy, vx]) if inferred_ct[vy, vx] >= 0 else 0
                eff_tex[vy, vx] = cliff_ground_map.get(ct, 0)

        # 构建单元格四角数组 (H-1, W-1, 3)
        P00 = np.stack([XX[:-1, :-1], YY[:-1, :-1], Z[:-1, :-1]], axis=-1)
        P10 = np.stack([XX[:-1, 1:], YY[:-1, 1:], Z[:-1, 1:]], axis=-1)
        P01 = np.stack([XX[1:, :-1], YY[1:, :-1], Z[1:, :-1]], axis=-1)
        P11 = np.stack([XX[1:, 1:], YY[1:, 1:], Z[1:, 1:]], axis=-1)

        N00, N10, N01, N11 = N_grid[:-1, :-1], N_grid[:-1, 1:], N_grid[1:, :-1], N_grid[1:, 1:]
        C00, C10, C01, C11 = C_grid[:-1, :-1], C_grid[:-1, 1:], C_grid[1:, :-1], C_grid[1:, 1:]

        # 每格 1x1 UV 映射到单块平铺纹理
        uv_quad = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float32)

        def _pack_cliff_fallback(mask):
            y, x = np.nonzero(mask)
            corners = (P00, P10, P11, P00, P11, P01)
            verts = np.stack([p[y, x] for p in corners], axis=1).reshape(-1, 3).astype(np.float32, copy=False)
            # CCW grid triangles face upward in Z and outward in XY.
            norms = np.repeat(_cliff_faces(verts), 3, axis=0)
            levels = layer[y[:, None] + (0, 0, 1, 0, 1, 1), x[:, None] + (0, 1, 1, 0, 1, 0)]
            low = l_min[y, x, None]
            height = (levels - low) / np.maximum(l_max[y, x, None] - low, 1)
            cols = np.ones_like(verts)
            cols[:, 1] = height.ravel()
            cols[:, 2] = np.where(norms[:, 2] > 0.72, 0.0, 1.0)
            uv = np.tile(uv_quad, (len(y), 1))
            uv[:, 1] *= 1.5
            return verts, norms, uv, cols

        def _pack_atlas_cells(
            ys_m: np.ndarray,
            xs_m: np.ndarray,
            sub_col: np.ndarray,
            sub_row: np.ndarray,
            is_atlas: bool,
            atlas_cols: int,
            atlas_rows: int,
        ) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
            cnt = len(ys_m)
            if cnt == 0:
                return None
            p00, p10, p01, p11 = P00[ys_m, xs_m], P10[ys_m, xs_m], P01[ys_m, xs_m], P11[ys_m, xs_m]
            n00, n10, n01, n11 = N00[ys_m, xs_m], N10[ys_m, xs_m], N01[ys_m, xs_m], N11[ys_m, xs_m]
            c00, c10, c01, c11 = C00[ys_m, xs_m], C10[ys_m, xs_m], C01[ys_m, xs_m], C11[ys_m, xs_m]
            verts = np.stack([p00, p10, p11, p00, p11, p01], axis=1).reshape(-1, 3).astype(np.float32)
            norms = np.stack([n00, n10, n11, n00, n11, n01], axis=1).reshape(-1, 3).astype(np.float32)
            cols = np.stack([c00, c10, c11, c00, c11, c01], axis=1).reshape(-1, 3).astype(np.float32)
            if is_atlas:
                # 魔兽 BLP 图集坐标系：v=0 在图像顶部(TL/TR)，v=1 在图像底部(BL/BR)；微缩 0.015 防双线性渗边
                eps = 0.015
                u0 = (sub_col.astype(np.float32) + eps) / float(atlas_cols)
                u1 = (sub_col.astype(np.float32) + 1.0 - eps) / float(atlas_cols)
                v0 = (sub_row.astype(np.float32) + eps) / float(atlas_rows)
                v1 = (sub_row.astype(np.float32) + 1.0 - eps) / float(atlas_rows)
                # 顶点顺序：P00(BL), P10(BR), P11(TR), P00(BL), P11(TR), P01(TL)
                uv = np.stack(
                    [
                        np.stack([u0, v1], axis=-1),
                        np.stack([u1, v1], axis=-1),
                        np.stack([u1, v0], axis=-1),
                        np.stack([u0, v1], axis=-1),
                        np.stack([u1, v0], axis=-1),
                        np.stack([u0, v0], axis=-1),
                    ],
                    axis=1,
                ).reshape(-1, 2).astype(np.float32)
            else:
                uv = np.tile(uv_quad, (cnt, 1))
            return (
                np.ascontiguousarray(verts, dtype=np.float32),
                np.ascontiguousarray(norms, dtype=np.float32),
                np.ascontiguousarray(uv, dtype=np.float32),
                np.ascontiguousarray(cols, dtype=np.float32),
            )

        batches: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
        overlays: List[Tuple[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]] = []

        # 1. 按悬崖类型分批绘制原版 CliffsXXXX{var}.mdx（支持 CLdi/CLgr 及全部图块集悬崖贴图）
        cliff_batches, cliff_fb_mask = self._build_cliff_mdx_batch(
            cell_cliff, layer, gh_arr, C_grid, N_grid, w3e, has_ramp, ramp_mid_lift)
        batches.update(cliff_batches)
        fallback = cliff_fb_mask if cliff_batches else cell_cliff
        if np.any(fallback):
            batches["__cliff_rock__"] = _pack_cliff_fallback(fallback)

        # 2. 魔兽原版 4 角 16 格透明混合地表（基底层 + 按 tileset 优先级升序透明叠加过渡层）
        normal_mask = ~cell_cliff
        palette = [np.asarray(tile_label_and_rgb(key, 0)[1]) / 255 for key in render_tiles]
        self._grass_ground = (eff_tex, palette)
        t_bl = eff_tex[:-1, :-1]
        t_br = eff_tex[:-1, 1:]
        t_tl = eff_tex[1:, :-1]
        t_tr = eff_tex[1:, 1:]
        t_min = np.minimum(np.minimum(t_bl, t_br), np.minimum(t_tl, t_tr))
        var_grid = (np.asarray(w3e.details, dtype=np.uint8) & 0x1F).reshape(gh, gw)[:-1, :-1]

        # 预查各纹理图集维度（含悬崖关联地表 render_tiles）
        for ti, code in enumerate(render_tiles):
            is_atlas, a_cols, a_rows = self._probe_terrain_atlas_meta(code)
            # 2a. 基底层：凡是该纹理为本格四角最低优先级（t_min == ti）的格，按 w3e.details 真实变体号铺底
            base_m = normal_mask & (t_min == ti)
            ys_b, xs_b = np.nonzero(base_m)
            if len(ys_b) > 0:
                if is_atlas and a_cols >= 8:
                    v_idx = var_grid[ys_b, xs_b].astype(np.int32)
                    # War3 512x256 图集变体映射：0 -> (0,0) 主草块，16 -> (3,3)，1..15 -> 右侧 4x4 变体区
                    sc = np.where(v_idx == 0, 0, np.where(v_idx == 16, 3, 4 + ((v_idx - 1) & 3)))
                    sr = np.where(v_idx == 0, 0, np.where(v_idx == 16, 3, ((v_idx - 1) >> 2) & 3))
                else:
                    sc = np.zeros_like(xs_b)
                    sr = np.zeros_like(ys_b)
                bpack = _pack_atlas_cells(ys_b, xs_b, sc, sr, is_atlas, a_cols, a_rows)
                if bpack is not None:
                    batches[code] = bpack

            # 2b. 透明过渡叠加层：四角中至少有一角是 ti 且 t_min < ti 的格，按 4-bit 掩码选取 1..15 号透明过渡子块
            ov_m = normal_mask & (t_min < ti) & ((t_bl == ti) | (t_br == ti) | (t_tl == ti) | (t_tr == ti))
            ys_o, xs_o = np.nonzero(ov_m)
            if len(ys_o) > 0:
                m_tl = (t_tl[ys_o, xs_o] == ti).astype(np.int32)
                m_tr = (t_tr[ys_o, xs_o] == ti).astype(np.int32)
                m_bl = (t_bl[ys_o, xs_o] == ti).astype(np.int32)
                m_br = (t_br[ys_o, xs_o] == ti).astype(np.int32)
                bitmask = (m_tl << 3) | (m_tr << 2) | (m_bl << 1) | m_br
                # 魔兽 BLP 16 格标准排列：row = mask // 4, col = mask % 4
                sr = bitmask >> 2
                sc = bitmask & 3
                opack = _pack_atlas_cells(ys_o, xs_o, sc, sr, is_atlas, a_cols, a_rows)
                if opack is not None:
                    overlays.append((code, opack))

        # 3. 荒芜之地（Blight）作为最高优先级透明过渡层叠加
        b_bl = has_blight[:-1, :-1]
        b_br = has_blight[:-1, 1:]
        b_tl = has_blight[1:, :-1]
        b_tr = has_blight[1:, 1:]
        blight_any = normal_mask & (b_bl | b_br | b_tl | b_tr)
        ys_bl, xs_bl = np.nonzero(blight_any)
        if len(ys_bl) > 0:
            is_ba, ba_c, ba_r = self._probe_terrain_atlas_meta("__blight__")
            bitmask = (
                (b_tl[ys_bl, xs_bl].astype(np.int32) << 3)
                | (b_tr[ys_bl, xs_bl].astype(np.int32) << 2)
                | (b_bl[ys_bl, xs_bl].astype(np.int32) << 1)
                | b_br[ys_bl, xs_bl].astype(np.int32)
            )
            sr = np.where(bitmask == 15, 0, bitmask >> 2)
            sc = np.where(bitmask == 15, 0, bitmask & 3)
            bl_pack = _pack_atlas_cells(ys_bl, xs_bl, sc, sr, is_ba, ba_c, ba_r)
            if bl_pack is not None:
                overlays.append(("__blight__", bl_pack))

        self._terr_batches = batches
        self._terr_overlay_batches = overlays

        self._shadow_cells = normal_mask
        # 4. 魔兽原版 4x4 阴影贴图（缓存已加载的 war3map.shd，避免画笔拖拽每帧重读磁盘）
        if not self._show_pathing:
            if not getattr(self, "_shd_cache_loaded", False):
                self._shd_cached_rgba = self._load_war3_shd_rgba(w3e)
                self._shd_cache_loaded = True
            self._shadow_img_rgba = self._shd_cached_rgba
            self._shadow_overlay_batch = self._make_shadow_batch() if self._shadow_img_rgba else None
        else:
            self._shadow_overlay_batch = None

        # 水面网格（严格读取 Water.slk 对应图块集的水位偏移、岸边渐隐色、深浅水色与平铺密度）
        if np.any(has_water):
            ts_char = (w3e.tileset.decode("ascii", errors="ignore") if isinstance(w3e.tileset, (bytes, bytearray)) else str(w3e.tileset or "L"))[:1].upper()
            w_slk = (self._asset_loader.get_water_slk() if self._asset_loader is not None else {}).get(ts_char, {})
            w_height_off = float(w_slk.get("height_off", -89.6))
            w_cells = float(w_slk.get("cells", 2.0))
            w_uv_step = 1.0 / max(1.0, w_cells)
            smin = w_slk.get("smin", (1.0, 1.0, 1.0, 10.0 / 255.0))
            smax = w_slk.get("smax", (92.0 / 255.0, 108.0 / 255.0, 196.0 / 255.0, 165.0 / 255.0))
            dmax = w_slk.get("dmax", (62.0 / 255.0, 78.0 / 255.0, 192.0 / 255.0, 245.0 / 255.0))

            wr_raw = np.asarray(w3e.water_raws, dtype=np.uint16).reshape(gh, gw) & 0x3FFF
            Zw_raw = (wr_raw.astype(np.float32) - 8192.0) * 0.25 + w_height_off
            self._water_grid = np.where(has_water, Zw_raw, -np.inf)
            w_cell = has_water[:-1, :-1] | has_water[:-1, 1:] | has_water[1:, :-1] | has_water[1:, 1:]
            ys_w, xs_w = np.nonzero(w_cell)
            if len(ys_w) > 0:
                wv_list: List[np.ndarray] = []
                wuv_list: List[np.ndarray] = []
                wc_list: List[np.ndarray] = []
                shore_em: List[Tuple[float, float, float, float, float, float]] = []
                for gy, gx in zip(ys_w.tolist(), xs_w.tolist()):
                    zw00 = float(Zw_raw[gy, gx])
                    zw10 = float(Zw_raw[gy, gx + 1])
                    zw01 = float(Zw_raw[gy + 1, gx])
                    zw11 = float(Zw_raw[gy + 1, gx + 1])
                    z00, z10, z01, z11 = float(Z[gy, gx]), float(Z[gy, gx + 1]), float(Z[gy + 1, gx]), float(Z[gy + 1, gx + 1])
                    if max(zw00, zw10, zw01, zw11) <= min(z00, z10, z01, z11) - 2.0:
                        continue
                    x0, x1 = float(xs[gx]), float(xs[gx + 1])
                    y0, y1 = float(ys[gy]), float(ys[gy + 1])

                    # 提取岸线交点与指向岸边的单位法线，供魔兽原版 ShorelineParticleXY.blp 拍岸浪花使用
                    zw_m = 0.25 * (zw00 + zw10 + zw01 + zw11)
                    d00, d10, d11, d01 = zw_m - z00, zw_m - z10, zw_m - z11, zw_m - z01
                    if (min(d00, d10, d11, d01) < -2.0) and (max(d00, d10, d11, d01) > 2.0):
                        pts: List[Tuple[float, float]] = []
                        edge_defs = (
                            ((x0, y0), (x1, y0), d00, d10),
                            ((x1, y0), (x1, y1), d10, d11),
                            ((x1, y1), (x0, y1), d11, d01),
                            ((x0, y1), (x0, y0), d01, d00),
                        )
                        for (ax, ay), (bx, by), da, db in edge_defs:
                            if (da <= 0.0 < db) or (db <= 0.0 < da):
                                t_e = da / (da - db) if abs(da - db) > 1e-5 else 0.5
                                pts.append((ax + (bx - ax) * t_e, ay + (by - ay) * t_e))
                        if len(pts) >= 2:
                            (p0x, p0y), (p1x, p1y) = pts[0], pts[1]
                            ex, ey = p1x - p0x, p1y - p0y
                            elen = math.hypot(ex, ey)
                            if elen > 16.0:
                                # 指向岸边（干地 d <= 0 一侧）的单位法线
                                nx_s, ny_s = -ey / elen, ex / elen
                                dry_pts = [(cx, cy) for cx, cy, dd in ((x0, y0, d00), (x1, y0, d10), (x1, y1, d11), (x0, y1, d01)) if dd <= 0]
                                d_cx = sum(p[0] for p in dry_pts) / max(1, len(dry_pts))
                                d_cy = sum(p[1] for p in dry_pts) / max(1, len(dry_pts))
                                mid_x, mid_y = 0.5 * (p0x + p1x), 0.5 * (p0y + p1y)
                                if (d_cx - mid_x) * nx_s + (d_cy - mid_y) * ny_s < 0.0:
                                    nx_s, ny_s = -nx_s, -ny_s
                                phase = float(((gx * 37 + gy * 73) % 100)) / 100.0
                                shore_em.append((mid_x, mid_y, zw_m + 1.4, nx_s, ny_s, phase))

                    def _wcol(zw_c: float, zg_c: float) -> Tuple[float, float, float, float]:
                        # 对齐魔兽 Water.slk：岸边柔和蓝白透明过渡，浅水清透显底，深水浓郁不透明钴蓝（避免亮白三角块）
                        d = max(0.0, zw_c - zg_c)
                        if d < 56.0:
                            t = d / 56.0
                            r = 0.62 + (float(smax[0]) * 0.96 - 0.62) * t
                            g = 0.68 + (float(smax[1]) * 1.02 - 0.68) * t
                            b = 0.88 + (float(smax[2]) * 1.00 - 0.88) * t
                            a = 0.05 + (0.60 - 0.05) * t
                            return (min(1.0, r), min(1.0, g), min(1.0, b), a)
                        t = min(1.0, (d - 56.0) / 115.0)
                        r = float(smax[0]) * 0.96 + (float(dmax[0]) * 0.58 - float(smax[0]) * 0.96) * t
                        g = float(smax[1]) * 1.02 + (float(dmax[1]) * 0.68 - float(smax[1]) * 1.02) * t
                        b = float(smax[2]) * 1.00 + (float(dmax[2]) * 0.98 - float(smax[2]) * 1.00) * t
                        a = 0.60 + (0.94 - 0.60) * t
                        return (min(1.0, r), min(1.0, g), min(1.0, b), a)

                    c00 = _wcol(zw00, z00)
                    c10 = _wcol(zw10, z10)
                    c01 = _wcol(zw01, z01)
                    c11 = _wcol(zw11, z11)
                    u0, u1 = gx * w_uv_step, (gx + 1) * w_uv_step
                    v0, v1 = gy * w_uv_step, (gy + 1) * w_uv_step
                    wv_list.append(np.array([[x0, y0, zw00], [x1, y0, zw10], [x1, y1, zw11], [x0, y0, zw00], [x1, y1, zw11], [x0, y1, zw01]], dtype=np.float32))
                    wuv_list.append(np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v0], [u1, v1], [u0, v1]], dtype=np.float32))
                    wc_list.append(np.array([c00, c10, c11, c00, c11, c01], dtype=np.float32))
                if wv_list:
                    self._water_verts = np.ascontiguousarray(np.concatenate(wv_list, axis=0), dtype=np.float32)
                    self._water_uvs = np.ascontiguousarray(np.concatenate(wuv_list, axis=0), dtype=np.float32)
                    self._water_cols = np.ascontiguousarray(np.concatenate(wc_list, axis=0), dtype=np.float32)
                    data = self._load_w3i_data(w3e)
                    if data and data.water_color != (255, 255, 255, 255):
                        self._water_cols *= np.asarray(data.water_color, dtype=np.float32) / 255.0
                    self._shore_emitters = shore_em
                else:
                    self._water_verts = self._water_uvs = self._water_cols = None
                    self._shore_emitters = []
            else:
                self._water_verts = self._water_uvs = self._water_cols = None
                self._shore_emitters = []
        else:
            self._water_verts = self._water_uvs = self._water_cols = None
            self._shore_emitters = []
            self._shore_verts = self._shore_uvs = self._shore_cols = None
        self._sync_anim_timer()

        self._mesh_dirty = False

    def _read_w3i_camera_bounds(self, w3e: W3eMap) -> Tuple[float, float, float, float]:
        """读取地图镜头范围（优先二进制 map/war3map.w3i，回退旧版 table/w3i.ini），带缓存避免拖拽每帧读盘。"""
        cached = getattr(self, "_w3i_bounds_cache", None)
        if cached is not None:
            return cached
        min_x = w3e.center_x + 4.0 * 128.0
        min_y = w3e.center_y + 4.0 * 128.0
        max_x = w3e.center_x + (w3e.grid_w - 5.0) * 128.0
        max_y = w3e.center_y + (w3e.grid_h - 5.0) * 128.0
        base_dir = getattr(self._asset_loader, "_map_lni_dir", None)
        if base_dir is not None:
            data = self._load_w3i_data(w3e)
            if data and len(data.camera_bounds) >= 4:
                xs_b, ys_b = data.camera_bounds[0::2], data.camera_bounds[1::2]
                self._w3i_bounds_cache = (min(xs_b), min(ys_b), max(xs_b), max(ys_b))
                return self._w3i_bounds_cache
            w3i = base_dir / "table" / "w3i.ini"
            if w3i.is_file():
                try:
                    import re
                    txt = w3i.read_text(encoding="utf-8", errors="ignore")
                    m = re.search(r"镜头范围\s*=\s*\{([^}]+)\}", txt)
                    if m:
                        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", m.group(1))]
                        if len(nums) >= 4:
                            xs_b = nums[0::2]
                            ys_b = nums[1::2]
                            min_x, max_x = min(xs_b), max(xs_b)
                            min_y, max_y = min(ys_b), max(ys_b)
                except Exception:
                    pass
        res = (min_x, min_y, max_x, max_y)
        self._w3i_bounds_cache = res
        return res

    def _compute_boundary_fade(self, XX: np.ndarray, YY: np.ndarray, hard_mask: np.ndarray, w3e: W3eMap) -> np.ndarray:
        """计算魔兽3 地图边界与黑幕的柔和渐变阴影因子（0.14 边界黑幕 -> 约 2 格平滑过渡到 1.0 可玩区）。"""
        min_x, min_y, max_x, max_y = self._read_w3i_camera_bounds(w3e)
        # 距可玩区边界的有符号距离（>0 在可玩区内，<0 在边界黑幕外）
        d_in = np.minimum(np.minimum(XX - min_x, max_x - XX), np.minimum(YY - min_y, max_y - YY))
        # 在 [-160, +160] 世界单位（约 2.5 格）内做平滑 S 曲线渐隐，与 WE 边界黑幕过渡完全一致
        t = np.clip((d_in + 160.0) / 320.0, 0.0, 1.0)
        smooth_edge = t * t * (3.0 - 2.0 * t)
        fade = 0.14 + 0.86 * smooth_edge

        if np.any(hard_mask):
            # 对齐魔兽3 游戏内黑幕：凡带 0x80 边界黑幕或 0x4000 边缘位的顶点直接压至纯黑 (0.03)，
            # 由 GPU 顶点线性插值自然形成紧贴网格的 1 格黑边过渡，不再做模糊冲淡
            fade = np.where(hard_mask, 0.03, fade)
        return fade.astype(np.float32)

    def _load_war3_shd_rgba(self, w3e: W3eMap) -> Optional[Tuple[int, int, bytes]]:
        """严格读取魔兽原版 war3map.shd（每格 4x4 预计算阴影图）；若不存在或全 0 则返回 None（对齐 WE）。"""
        base_dir = getattr(self._asset_loader, "_map_lni_dir", None)
        if base_dir is None:
            return None
        shd_path = base_dir / "map" / "war3map.shd"
        if not shd_path.is_file():
            return None
        try:
            return self._shadow_rgba(w3e, shd_path.read_bytes())
        except OSError:
            return None

    def _make_shadow_batch(self) -> Optional[Tuple[np.ndarray, np.ndarray]]:
        if self._shadow_cells is None or self._Z_grid is None or self._w3e is None:
            return None
        y, x = np.nonzero(self._shadow_cells)
        if not len(x):
            return None
        # Exactly the ground triangles, excluding vertical cliff cells.
        ix = (x[:, None] + (0, 1, 1, 0, 1, 0)).ravel()
        iy = (y[:, None] + (0, 0, 1, 0, 1, 1)).ravel()
        uv = np.column_stack((ix, iy)).astype(np.float32)
        verts = np.empty((len(ix), 3), np.float32)
        verts[:, :2] = uv * 128 + (self._w3e.center_x, self._w3e.center_y)
        verts[:, 2] = self._Z_grid[iy, ix]
        uv /= (max(1, self._gw - 1), max(1, self._gh - 1))
        return verts, uv

    def set_shadow_bytes(self, shd_bytes: Optional[bytes]) -> None:
        rgba = self._shadow_rgba(self._w3e, shd_bytes) if self._w3e and shd_bytes else None
        self._shd_cached_rgba = self._shadow_img_rgba = rgba
        self._shd_cache_loaded = True
        if rgba is None:
            self._shadow_overlay_batch = None
            if self._shadow_overlay_vbo is not None:
                self._queue_vbo_delete(self._shadow_overlay_vbo[0])
                self._shadow_overlay_vbo = None
        elif self._shadow_overlay_batch is None and not self._show_pathing:
            if not self._mesh_dirty:
                self._shadow_overlay_batch = self._make_shadow_batch()
        self.update()

    @staticmethod
    def _shadow_rgba(w3e: W3eMap, raw: bytes) -> Optional[Tuple[int, int, bytes]]:
        sw, sh = w3e.wpm_w, w3e.wpm_h
        if sw <= 0 or sh <= 0:
            return None
        try:
            if len(raw) < sw * sh:
                return None
            shd = (np.frombuffer(raw[: sw * sh], dtype=np.uint8).reshape(sh, sw) > 127).astype(np.float32)
            if not np.any(shd > 0.0):
                return None
            sp = np.pad(shd, 1, mode="edge")
            shd = (
                sp[:-2, :-2] + 2.0 * sp[:-2, 1:-1] + sp[:-2, 2:]
                + 2.0 * sp[1:-1, :-2] + 4.0 * sp[1:-1, 1:-1] + 2.0 * sp[1:-1, 2:]
                + sp[2:, :-2] + 2.0 * sp[2:, 1:-1] + sp[2:, 2:]
            ) / 16.0
            rgba = np.zeros((sh, sw, 4), dtype=np.uint8)
            rgba[:, :, 3] = np.clip(shd * 105.0, 0, 128).astype(np.uint8)
            return (sw, sh, rgba.tobytes())
        except Exception:
            return None

    def sample_ground_z(self, gx: float, gy: float) -> float:
        if self._Z_grid is None:
            return 0.0
        x = max(0.0, min(self._gw - 1.001, float(gx)))
        y = max(0.0, min(self._gh - 1.001, float(gy)))
        x0, y0 = int(x), int(y)
        fx, fy = x - x0, y - y0
        z = self._Z_grid
        return (
            (float(z[y0, x0]) * (1 - fx) + float(z[y0, x0 + 1]) * fx) * (1 - fy)
            + (float(z[y0 + 1, x0]) * (1 - fx) + float(z[y0 + 1, x0 + 1]) * fx) * fy
        )

    def _safe_fov_radians(self) -> float:
        """Return a finite camera FOV suitable for projection math."""
        try:
            fov = float(self.cam.fov_y_deg)
            if not math.isfinite(fov):
                raise ValueError
        except (AttributeError, TypeError, ValueError, OverflowError):
            fov = 55.0
        return math.radians(max(5.0, min(170.0, fov)))

    def project_world(self, wx: float, wy: float, wz: float) -> Optional[Tuple[float, float, float]]:
        vw = max(1, self.width())
        vh = max(1, self.height())
        eye, forward, right, up = self.cam.basis()
        rel = np.array([wx - float(eye[0]), wy - float(eye[1]), wz - float(eye[2])], dtype=np.float32)
        cz = float(np.dot(rel, forward))
        if cz <= 25.0:
            return None
        cx = float(np.dot(rel, right))
        cy = float(np.dot(rel, up))
        f = (vh * 0.5) / math.tan(self._safe_fov_radians() * 0.5)
        sx = vw * 0.5 + (cx / cz) * f
        sy = vh * 0.5 - (cy / cz) * f
        return (sx, sy, cz)

    def _project_world_batch(self, pts: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """用 NumPy 批量将 (M, 3) 世界坐标投影为屏幕坐标 (sx, sy, cz)。"""
        vw = max(1, self.width())
        vh = max(1, self.height())
        eye, forward, right, up = self.cam.basis()
        rel = pts - np.asarray(eye, dtype=np.float32)
        cz = rel @ np.asarray(forward, dtype=np.float32)
        cx = rel @ np.asarray(right, dtype=np.float32)
        cy = rel @ np.asarray(up, dtype=np.float32)
        f = np.float32((vh * 0.5) / math.tan(self._safe_fov_radians() * 0.5))
        safe_cz = np.where(cz > 1.0, cz, np.float32(1.0))
        sx = np.float32(vw * 0.5) + (cx / safe_cz) * f
        sy = np.float32(vh * 0.5) - (cy / safe_cz) * f
        return sx, sy, cz

    def screen_to_grid(self, sx: float, sy: float) -> Tuple[float, float]:
        assert self._w3e is not None
        vw = max(1, self.width())
        vh = max(1, self.height())
        eye, forward, right, up = self.cam.basis()
        f = (vh * 0.5) / math.tan(self._safe_fov_radians() * 0.5)
        ndc_x = (sx - vw * 0.5) / f
        ndc_y = (vh * 0.5 - sy) / f
        ray = forward + right * float(ndc_x) + up * float(ndc_y)
        ray /= float(np.linalg.norm(ray) + 1e-8)

        t_max = max(9000.0, self.cam.distance * 4.5)
        step = max(32.0, self.cam.distance * 0.018)
        prev_t = 30.0
        hit_lo = hit_hi = -1.0
        t = prev_t
        while t <= t_max:
            px = float(eye[0] + ray[0] * t)
            py = float(eye[1] + ray[1] * t)
            pz = float(eye[2] + ray[2] * t)
            gx, gy = self._w3e.world_to_grid(px, py)
            if 0.0 <= gx <= self._w3e.grid_w - 1 and 0.0 <= gy <= self._w3e.grid_h - 1:
                if pz <= self.sample_ground_z(gx, gy):
                    hit_lo, hit_hi = prev_t, t
                    break
            prev_t = t
            t += step

        if hit_hi > 0.0:
            lo, hi = hit_lo, hit_hi
            for _ in range(10):
                mid = 0.5 * (lo + hi)
                px = float(eye[0] + ray[0] * mid)
                py = float(eye[1] + ray[1] * mid)
                pz = float(eye[2] + ray[2] * mid)
                gx, gy = self._w3e.world_to_grid(px, py)
                if pz <= self.sample_ground_z(gx, gy):
                    hi = mid
                else:
                    lo = mid
            gx, gy = self._w3e.world_to_grid(float(eye[0] + ray[0] * hi), float(eye[1] + ray[1] * hi))
        elif abs(float(ray[2])) > 1e-5:
            tp = (self.cam.target_z - float(eye[2])) / float(ray[2])
            if tp > 0:
                gx, gy = self._w3e.world_to_grid(float(eye[0] + ray[0] * tp), float(eye[1] + ray[1] * tp))
            else:
                gx, gy = self._w3e.world_to_grid(self.cam.target_x, self.cam.target_y)
        else:
            gx, gy = self._w3e.world_to_grid(self.cam.target_x, self.cam.target_y)

        if self._snap_units > 0:
            step_g = self._snap_units / 128.0
            gx = round(gx / step_g) * step_g
            gy = round(gy / step_g) * step_g
        return (gx, gy)

    # ── OpenGL 生命周期与 GPU 渲染 ───────────────────────────────────────────
    @staticmethod
    def _compile_d4_shader(vertex, fragment, names):
        program, shaders = 0, []
        try:
            program = int(GL.glCreateProgram())
            for stage, source in ((GL.GL_VERTEX_SHADER, vertex), (GL.GL_FRAGMENT_SHADER, fragment)):
                shader = int(GL.glCreateShader(stage))
                shaders.append(shader)
                GL.glShaderSource(shader, source)
                GL.glCompileShader(shader)
                if not GL.glGetShaderiv(shader, GL.GL_COMPILE_STATUS):
                    raise RuntimeError(GL.glGetShaderInfoLog(shader))
                GL.glAttachShader(program, shader)
            GL.glLinkProgram(program)
            if not GL.glGetProgramiv(program, GL.GL_LINK_STATUS):
                raise RuntimeError(GL.glGetProgramInfoLog(program))
            return program, {k: int(GL.glGetUniformLocation(program, k)) for k in names + _D4_LIGHT_UNIFORMS}
        except Exception:
            logging.exception("D4 shader unavailable, using fixed pipeline")
            if program:
                GL.glDeleteProgram(program)
            return 0, {}
        finally:
            for shader in shaders:
                if shader:
                    GL.glDeleteShader(shader)

    def _init_diablo4_glb_shader(self):
        if self._glb_shader_program:
            GL.glDeleteProgram(self._glb_shader_program)
        self._glb_shader_program, self._glb_shader_uniforms = self._compile_d4_shader(
            _DIABLO4_GLB_VERTEX_SHADER, _DIABLO4_GLB_FRAGMENT_SHADER,
            ("u_view_to_world", "u_base", "u_normal", "u_mr", "u_factors",
             "u_unit_fx0", "u_unit_fx1", "u_unit_fx_color") + _D4_ENV_UNIFORMS)
        self._glb_shader_ready = bool(self._glb_shader_program)

    def _init_diablo4_terrain_shader(self):
        if self._terrain_shader_program:
            GL.glDeleteProgram(self._terrain_shader_program)
        names = (
            *_D4_ENV_UNIFORMS, "u_terrain_texture", "u_shadow_tint", "u_brazier_fill",
            "u_shadow_strength", "u_wetness_specular",
            "u_d4_pom_enabled",
            "u_d4_splat_active", "u_d4_is_cliff", "u_d4_cliff_slice", "u_d4_map_bounds",
            "u_d4_splat_size", "u_d4_atlas_grid", "u_d4_atlas_tile_px", "u_d4_splat_tex", "u_d4_atlas_tex",
            "u_d4_biome_p0[0]", "u_d4_biome_p1[0]", "u_d4_nh_atlas_tex", "u_d4_orm_atlas_tex",
        )
        self._terrain_shader_program, self._terrain_shader_uniforms = self._compile_d4_shader(
            _DIABLO4_TERRAIN_VERTEX_SHADER, _DIABLO4_TERRAIN_FRAGMENT_SHADER, names)
        self._terrain_shader_ready = bool(self._terrain_shader_program)

    def _collect_d4_lights(self):
        candidates = []
        target = (self.cam.target_x, self.cam.target_y, self.cam.target_z)

        def add(x, y, z, color, radius, offset):
            position = (x, y, z + offset)
            candidates.append((math.dist(position, target), (*position, radius), (*color, 1.0)))

        for _, unit, z in self._visible_units or ():
            uid = unit.type_id
            if uid == "s001":
                add(unit.x, unit.y, z, (0.36, 1.05, 1.68), 760, 185)
            elif uid in ("n000", "n001", "n002", "n003"):
                add(unit.x, unit.y, z, (0.26, 0.90, 1.48), 560, 115)
            elif uid == "e001":
                add(unit.x, unit.y, z, (0.28, 0.48, 0.88), 310, 64)
            elif uid[:1].isupper() and (uid in _D4_HEROES or
                    str(self._unit_meta_map.get(uid, {}).get("is_bldg", "0")) != "1"):
                add(unit.x, unit.y, z, (0.78, 0.58, 0.38), 370, 96)
        if self._doodads:
            xyz = self._ensure_doodad_xyz()
            nearby = ((xyz[:, 0] - target[0]) ** 2 + (xyz[:, 1] - target[1]) ** 2) < 2400.0 ** 2
            lamps = {}
            for i in np.flatnonzero(nearby):
                d = self._doodads[i]
                if d.type_id not in lamps:
                    meta = self._doodad_meta_map.get(d.type_id) or {}
                    lamps[d.type_id] = _doodad_light(str(meta.get("file") or ""))
                lamp = lamps[d.type_id]
                if lamp and f"doodad:{d.creation_id if d.creation_id > 0 else i+1}" not in self._hidden_scene_keys:
                    add(*xyz[i], *lamp)
        preview = []
        for light in (self._re_scene_gizmos or {}).get("lights") or ():
            if (not isinstance(light, dict) or not light.get("enabled", True)
                    or not light.get("active", True)
                    or str(light.get("type", "point")).lower() not in ("point", "spot")):
                continue
            pos = pipeline.vector(light.get("position"), (0.,)*3)
            color = pipeline.vector(light.get("color"), (1.,)*3)
            radius = pipeline.number(light.get("range", light.get("radius")), 256.)
            intensity = pipeline.number(light.get("intensity"), 1.)
            if radius and intensity:
                preview.append((math.dist(pos, target), (*pos, radius), (*color, intensity)))
        nearest = (sorted(preview) + sorted(candidates))[:16]
        self._d4_lights = (np.asarray([p for _, p, _ in nearest], np.float32),
                           np.asarray([c for _, _, c in nearest], np.float32))

    def resolve_dx11_volume_fog_water(self) -> dict:
        return TerrainGLWidget._resolve_d4_environment(self)

    def _volcanic_fog_weight(self, bundle):
        left, bottom, right, top = bundle.map_bounds
        h, w = bundle.splat.shape[:2]
        x, y = self.cam.target_x, self.cam.target_y
        if not (w and h and left <= x <= right and bottom <= y <= top
                and right > left and top > bottom):
            self._volcanic_transition = None
            return 0.0
        col = min(w-1, int((x-left)*w/(right-left)))
        row = min(h-1, int((y-bottom)*h/(top-bottom)))
        key = (id(bundle.splat), row, col)
        sample = getattr(self, "_fog_sample", None)
        if sample is None or sample[0] != key:
            primary, secondary, mix = bundle.splat[row, col, :3]
            dominant = secondary if mix >= 128 else primary
            self._fog_sample = sample = (key, float(dominant == 5))
        target = sample[1]
        now = time.perf_counter()
        transition = getattr(self, "_volcanic_transition", None)
        if transition is None:
            self._volcanic_transition = (target, target, now)
            return target
        start, end, since = transition
        t = min(1.0, (now-since)/0.35)
        weight = end if t == 1.0 else start + (end-start)*t*t*(3.0-2.0*t)
        if target != end:
            self._volcanic_transition = (weight, target, now)
        if weight != target:
            self.update()
        return weight

    def _resolve_d4_environment(self, lighting=None):
        try:
            custom = self._current_fog_params()
            if lighting is None:
                lighting = self._current_lighting_params()
        except (AttributeError, TypeError, ValueError, OverflowError, IndexError, KeyError):
            custom = None
        eye = self.cam.basis()[0] if getattr(self, "cam", None) is not None else (0.,)*3
        if lighting and getattr(self, "_light_preset", "noon") == "noon":
            # Only modern shaders use this environment. Keep classic DNC for A/B.
            lighting = (*lighting[:3], pipeline.DX11_SUN, *lighting[4:])
        scene = getattr(self, "_re_scene_gizmos", None)
        look = getattr(self, "_diablo4_lookdev_state", None)
        env = pipeline.resolve_scene_volume_environment(scene, eye, lighting, custom, look)
        bundle = getattr(self, "_d4_splat_bundle", None)
        if bundle is not None and custom is None and getattr(self, "_light_preset", "noon") == "noon":
            weight = TerrainGLWidget._volcanic_fog_weight(self, bundle)
            if weight and scene and scene.get("volumes"):
                # Let the resolver decide which volumes actually affect this camera.
                base = pipeline.resolve_scene_volume_environment(
                    dict(scene, volumes=[]), eye, lighting, custom, look)
                if (tuple(env["fog_color"]) != tuple(base["fog_color"])
                        or env["fog_density"] != base["fog_density"]):
                    weight = 0.0
            if weight:
                warm = (0.095, 0.042, 0.020, 1.0)
                env["fog_color"] = tuple((1-weight)*c + weight*w for c, w in zip(env["fog_color"], warm))
                env["fog_density"] = (1-weight)*env["fog_density"] + weight*0.00032
        if getattr(self, "_rt_tone_mapper", None):
            env["tone_mapper"] = self._rt_tone_mapper
        return env

    def set_realtime_render_options(self, *, shadow_map=None, bloom=None, pom=None,
                                    mdx_lit=None, tone_mapper=None, hdr_post=None) -> dict:
        for key, value in (("shadow_map", shadow_map), ("bloom", bloom), ("pom", pom),
                           ("mdx_lit", mdx_lit), ("hdr_post", hdr_post)):
            if value is not None:
                setattr(self, f"_rt_{key}_enabled", bool(value))
        if tone_mapper is not None:
            self._rt_tone_mapper = str(tone_mapper).strip().lower() or None
        self.update()
        return self.get_realtime_render_status()

    def get_realtime_render_status(self) -> dict:
        env = self.resolve_dx11_volume_fog_water()
        return dict(hdr_post=self._rt_hdr_post_enabled, bloom=self._rt_bloom_enabled,
                    shadow_map=self._rt_shadow_map_enabled, pom=self._rt_pom_enabled,
                    mdx_lit=self._rt_mdx_lit_enabled, tone_mapper=env["tone_mapper"],
                    scene_name=env["scene_name"], volume_name=env["volume_name"],
                    split_compare=self._split_compare_enabled, split_position=self._split_compare_position)

    def apply_re_scene_document(self, doc_or_dict, scene_name="") -> None:
        doc = doc_or_dict
        if doc is None:
            self.set_re_scene_gizmos(None)
            return
        if hasattr(doc, "to_dict"):
            doc = doc.to_dict()
        if not isinstance(doc, dict):
            doc = getattr(doc, "data", getattr(doc, "scene", doc))
        get = doc.get if isinstance(doc, dict) else lambda k, d=None: getattr(doc, k, d)
        state = dict(doc) if isinstance(doc, dict) else {}
        state["scene_name"] = scene_name or get("scene_name") or get("name") or "Untitled"
        state["volumes"] = []
        for volume in get("volumes") or ():
            if not isinstance(volume, dict):
                continue
            bounds = volume.get("bounds")
            row = {**(bounds if isinstance(bounds, dict) else {}), **volume}
            if row.get("is_global"):
                row["global"] = True
            if row.get("global") is False:
                row.setdefault("shape", "box")
            state["volumes"].append(row)
        state["terrain_layers"] = get("terrain_layers", [])
        objects = deepcopy(get("game_objects") or get("objects") or [])
        lights = list(get("lights") or [])
        for obj in objects:
            if isinstance(obj, dict):
                transform = obj.get("transform")
                transform = transform if isinstance(transform, dict) else obj
                obj.setdefault("position", transform.get("pos", obj.get("pos", (0.,)*3)))
                for key in ("rot_quat", "rot_euler_deg", "scale"):
                    if key in transform:
                        obj.setdefault(key, transform[key])
                if (obj.get("active", True) and obj.get("enabled", True)
                        and isinstance(obj.get("light"), dict)
                        and str(obj["light"].get("type", "")).lower() != "directional"):
                    lights.append(dict(obj["light"], position=obj["position"], id=obj.get("id")))
        state.update(objects=objects, game_objects=objects, lights=lights)
        self.set_re_scene_gizmos(state)

    @staticmethod
    def _uniform(u, name, setter, *args):
        loc = u.get(name, -1)
        if loc >= 0:
            setter(loc, *args)

    def _upload_d4_lights(self, u):
        eye, forward, right, up = self.cam.basis()
        put = self._uniform
        put(u, "u_eye_pos", GL.glUniform3f, *eye)
        put(u, "u_time", GL.glUniform1f, self._d4_time)
        if u.get("u_view_to_world", -1) >= 0:
            axes = np.array([right, up, -forward], np.float32)
            GL.glUniformMatrix3fv(u["u_view_to_world"], 1, GL.GL_FALSE, axes)
        pos, col = self._d4_lights
        put(u, "u_pt_count", GL.glUniform1i, len(pos))
        if len(pos):
            put(u, "u_pt_pos_rad[0]", GL.glUniform4fv, len(pos), pos)
            put(u, "u_pt_col_int[0]", GL.glUniform4fv, len(pos), col)
        env = self._d4_environment or self.resolve_dx11_volume_fog_water()
        put(u, "u_sun_dir", GL.glUniform4f, *self._d4_sun)
        pipeline.upload_grade(u, env)
        put(u, "u_hdr_output", GL.glUniform1f, float(self._hdr_output))
        put(u, "u_sun_color", GL.glUniform3f,
            *(v*env["main_light_intensity"] for v in env["main_light_color"]))
        for key in ("sky_ambient", "ground_ambient"):
            put(u, "u_"+key, GL.glUniform3f, *env[key])
        shadow = self._shadow_pass
        put(u, "u_shadow_map", GL.glUniform1i, 6)
        put(u, "u_shd", GL.glUniform1i, 5)
        if self._rt_shadow_map_enabled and shadow.program:
            shadow.bind_shadow_texture(6)
            put(u, "u_light_vp", GL.glUniformMatrix4fv, 1, GL.GL_TRUE, shadow.light_vp)
            put(u, "u_shadow_step", GL.glUniform1f, 1./shadow.size)
        else:
            put(u, "u_shadow_step", GL.glUniform1f, 0.)
        bounds = (0.,)*4
        if (self._rt_shadow_map_enabled and u is self._terrain_shader_uniforms
                and self._shadow_gl_tex and self._shadow_overlay_batch is not None):
            pipeline.bind(5, self._shadow_gl_tex)
            bounds = (self._w3e.center_x, self._w3e.center_y,
                      1./max(1, (self._gw-1)*128), 1./max(1, (self._gh-1)*128))
        put(u, "u_shd_bounds", GL.glUniform4f, *bounds)
        put(u, "u_fog_color", GL.glUniform4f, *env["fog_color"])
        put(u, "u_fog_density", GL.glUniform1f, env["fog_density"])
        put(u, "u_fog_start_end", GL.glUniform2f, env["fog_start"], env["fog_end"])
        fog_focus_z = _finite(getattr(self.cam, "target_z", 0.0))
        put(u, "u_fog_height_params", GL.glUniform3f, fog_focus_z + env["fog_height_datum"],
            env["fog_height_falloff"], env["fog_max_opacity"])
        put(u, "u_mist_density", GL.glUniform1f, env["mist_density"])
        if "u_water_params" in u:
            put(u, "u_water_params", GL.glUniform3f, env["water_clarity"],
                env["water_wave_scale"], env["water_foam_scale"])
        if "u_unit_fx0" in u:
            fx = (self._re_unit_fx_preview or {}) if self._drawing_units else {}
            color = fx.get("color", (0.0,)*4) if fx.get("effect") in _FX_NAMES else (0.0,)*4
            weights = [fx["intensity"]*color[3] if fx.get("effect") == name else 0.0 for name in _FX_NAMES]
            put(u, "u_unit_fx0", GL.glUniform4f, *weights[:4])
            put(u, "u_unit_fx1", GL.glUniform4f, *weights[4:],
                fx["dissolve_progress"] if weights[3] else 0.0, 0.0)
            put(u, "u_unit_fx_color", GL.glUniform4f, *color)

    def _update_diablo4_terrain_shader_uniforms(self) -> None:
        look = getattr(self, "_diablo4_lookdev_state", None)
        if not isinstance(look, dict):
            return
        try:
            uniforms = self._terrain_shader_uniforms
            for name, fallback in (("u_shadow_tint", (0.22, 0.34, 0.62)), ("u_brazier_fill", (1.0, 0.42, 0.14))):
                raw = look.get(name[2:], fallback)
                values = tuple(float(v) for v in raw)
                loc = uniforms.get(name, -1)
                if loc >= 0 and len(values) == 3:
                    GL.glUniform3f(loc, *values)
            for name, value in (
                ("u_shadow_strength", float(look.get("csm_shadow_strength", 0.0))),
                ("u_wetness_specular", float(look.get("ground_wetness_specular", look.get("wet_stone_specular", 0.0)))),
            ):
                loc = uniforms.get(name, -1)
                if loc >= 0:
                    GL.glUniform1f(loc, max(0.0, value))
        except Exception:
            pass

    def _release_d4_textures(self):
        if getattr(self, "_d4_atlas_tex", 0):
            self._delete_gl_texture_ids((self._d4_atlas_tex, self._d4_splat_tex,
                                         self._d4_nh_atlas_tex, self._d4_orm_atlas_tex))
        self._d4_atlas_tex = self._d4_splat_tex = 0
        self._d4_nh_atlas_tex = self._d4_orm_atlas_tex = 0
        self._d4_refresh_pending = False
        self._fog_sample = self._volcanic_transition = None

    def refresh_d4_splat_gl(self):
        # Coalesce drag events and upload only inside the current paint context.
        self._fog_sample = None
        self._d4_refresh_pending = True
        self.update()

    def _ensure_d4_splat_gl_textures(self):
        bundle = self._d4_splat_bundle
        u = self._terrain_shader_uniforms
        self._uniform(u, "u_d4_splat_active", GL.glUniform1f, 0.0)
        if bundle is None or any(loc < 0 for name, loc in u.items() if name.startswith("u_d4_")):
            return False
        target = GL.GL_TEXTURE_2D
        h, w = bundle.splat.shape[:2]
        try:
            if not self._d4_atlas_tex:
                atlas, nh, orm, grid, scales, tints, modes, wet, ridge = bundle.build_biome_pbr_atlases()
                params = np.column_stack((scales, modes, wet, bundle.build_biome_pom_depths()))
                x, y, right, top = bundle.map_bounds
                if right <= x or top <= y or min(grid) <= 0:
                    return False
                GL.glUniform4f(u["u_d4_map_bounds"], x, y, 1/(right-x), 1/(top-y))
                GL.glUniform2f(u["u_d4_splat_size"], w, h)
                GL.glUniform2f(u["u_d4_atlas_grid"], *grid)
                GL.glUniform1f(u["u_d4_atlas_tile_px"], atlas.shape[1] // grid[0])
                self._biome_base = params, np.column_stack((tints, ridge))
                GL.glUniform1i(u["u_d4_atlas_tex"], 1)
                GL.glUniform1i(u["u_d4_splat_tex"], 2)
                GL.glUniform1i(u["u_d4_nh_atlas_tex"], 3)
                GL.glUniform1i(u["u_d4_orm_atlas_tex"], 4)
                (self._d4_atlas_tex, self._d4_splat_tex, self._d4_nh_atlas_tex,
                 self._d4_orm_atlas_tex) = map(int, GL.glGenTextures(4))
                for unit, tid, data, filtering in (
                    (GL.GL_TEXTURE1, self._d4_atlas_tex, atlas, GL.GL_LINEAR),
                    (GL.GL_TEXTURE2, self._d4_splat_tex, bundle.splat, GL.GL_NEAREST),
                    (GL.GL_TEXTURE3, self._d4_nh_atlas_tex, nh, GL.GL_LINEAR),
                    (GL.GL_TEXTURE4, self._d4_orm_atlas_tex, orm, GL.GL_LINEAR),
                ):
                    GL.glActiveTexture(unit)
                    GL.glBindTexture(target, tid)
                    GL.glTexParameteri(target, GL.GL_TEXTURE_MIN_FILTER, filtering)
                    GL.glTexParameteri(target, GL.GL_TEXTURE_MAG_FILTER, filtering)
                    GL.glTexParameteri(target, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
                    GL.glTexParameteri(target, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
                    GL.glTexImage2D(target, 0, GL.GL_RGBA8, data.shape[1], data.shape[0],
                                    0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, data)
            else:
                GL.glActiveTexture(GL.GL_TEXTURE3)
                GL.glBindTexture(target, self._d4_nh_atlas_tex)
                GL.glActiveTexture(GL.GL_TEXTURE4)
                GL.glBindTexture(target, self._d4_orm_atlas_tex)
                GL.glActiveTexture(GL.GL_TEXTURE1)
                GL.glBindTexture(target, self._d4_atlas_tex)
                GL.glActiveTexture(GL.GL_TEXTURE2)
                GL.glBindTexture(target, self._d4_splat_tex)
                if self._d4_refresh_pending:
                    GL.glTexSubImage2D(target, 0, 0, 0, w, h, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, bundle.splat)
            params, colors = pipeline.layer_parameters(self._biome_base, self._d4_environment["terrain_layers"])
            GL.glUniform4fv(u["u_d4_biome_p0[0]"], 64, params)
            GL.glUniform4fv(u["u_d4_biome_p1[0]"], 64, colors)
            GL.glUniform1f(u["u_d4_pom_enabled"], float(self._rt_pom_enabled))
            self._d4_refresh_pending = False
            GL.glUniform1f(u["u_d4_splat_active"], 1.0)
            return True
        finally:
            GL.glActiveTexture(GL.GL_TEXTURE0)

    def _upload_static_shadow(self):
        if self._shadow_img_rgba is not None:
            sw, sh, sbytes = self._shadow_img_rgba
            if not self._shadow_gl_tex:
                self._shadow_gl_tex = int(GL.glGenTextures(1))
            GL.glBindTexture(GL.GL_TEXTURE_2D, self._shadow_gl_tex)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, sw, sh, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, sbytes)
            self._shadow_img_rgba = None

    def _draw_terrain_pass_with_diablo4_shader(self, amb_c, diff_c) -> None:
        look = getattr(self, "_diablo4_lookdev_state", None)
        active = (
            bool(getattr(self, "_terrain_shader_ready", False))
            and int(getattr(self, "_terrain_shader_program", 0)) > 0
            and isinstance(look, dict)
            and bool(look.get("v2_preview", False))
            and bool(getattr(self, "_terr_batches", None) or getattr(self, "_terr_overlay_batches", None))
        )
        if not active:
            self._draw_terrain_passes(amb_c, diff_c)
            return
        try:
            GL.glUseProgram(self._terrain_shader_program)
            self._upload_static_shadow()
            self._update_diablo4_terrain_shader_uniforms()
            splat_active = self._ensure_d4_splat_gl_textures()
            self._upload_d4_lights(self._terrain_shader_uniforms)
        except Exception:
            logging.exception("Terrain uniforms unavailable")
            self._terrain_shader_ready = False
            try:
                GL.glUseProgram(0)
            except Exception:
                pass
            self._draw_terrain_passes(amb_c, diff_c)
            return
        fixed_fog_enabled = False
        try:
            fixed_fog_enabled = bool(GL.glIsEnabled(GL.GL_FOG))
        except Exception:
            fixed_fog_enabled = True
        try:
            # The GLSL pass applies its own bounded fog term.  Disable the
            # fixed-function fog while it draws to avoid double fogging.
            GL.glDisable(GL.GL_FOG)
            self._draw_terrain_passes(amb_c, diff_c, splat_active, shader_active=True)
        finally:
            try:
                if fixed_fog_enabled:
                    GL.glEnable(GL.GL_FOG)
                else:
                    GL.glDisable(GL.GL_FOG)
                GL.glUseProgram(0)
            except Exception:
                pass

    def initializeGL(self) -> None:
        self._cleaned_up = False
        context = self.context()
        if context is not None:
            context.aboutToBeDestroyed.connect(self.cleanup, Qt.UniqueConnection)
        self._water_shader_program = None
        self._water_shader_uniforms = {}
        self._terrain_shader_program = self._glb_shader_program = 0
        self._sprite_program = None
        self._sprite_uniforms = {}
        self._terrain_shader_ready = self._glb_shader_ready = False
        self._terrain_shader_uniforms = {}
        self._glb_shader_uniforms = {}
        self._d4_glb_cache.clear()
        self._vbo_supported = bool(
            getattr(GL, "glGenBuffers", None)
            and getattr(GL, "glBindBuffer", None)
            and getattr(GL, "glBufferData", None)
            and getattr(GL, "glBufferSubData", None)
            and getattr(GL, "glDeleteBuffers", None)
        )
        GL.glClearColor(0.05, 0.07, 0.10, 1.0)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glShadeModel(GL.GL_SMOOTH)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)

        # 定向太阳光（对齐 WE 温暖明快光照）
        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_LIGHT0)
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)
        GL.glLightModeli(GL.GL_LIGHT_MODEL_TWO_SIDE, GL.GL_TRUE)
        GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT, (0.0, 0.0, 0.0, 1.0))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, (0.12, 0.19, 0.28, 1.0))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, (0.43, 0.62, 0.84, 1.0))
        self._init_diablo4_terrain_shader()
        self._init_diablo4_glb_shader()
        self._mdx.initialize(self._compile_d4_shader, _DIABLO4_GLB_VERTEX_SHADER,
                             _D4_LIGHTING, _UNIT_EFFECTS, _D4_ENV_UNIFORMS)

    def resizeGL(self, w: int, h: int) -> None:
        try:
            if not self.isValid():
                return
        except (AttributeError, RuntimeError):
            return
        self._post.release()
        dpr = self.devicePixelRatioF()
        GL.glViewport(0, 0, max(1, int(w * dpr)), max(1, int(h * dpr)))

    def _clamp_camera_above_terrain(self) -> None:
        """防止镜头穿地或穿入高山/悬崖内部（对齐 WE 镜头防穿透机制）。"""
        if self._w3e is None or self._Z_grid is None:
            return
        tgx, tgy = self._w3e.world_to_grid(self.cam.target_x, self.cam.target_y)
        if 0.0 <= tgx <= self._w3e.grid_w - 1 and 0.0 <= tgy <= self._w3e.grid_h - 1:
            self.cam.target_z = self.sample_ground_z(tgx, tgy)
        eye, _f, _r, _u = self.cam.basis()
        egx, egy = self._w3e.world_to_grid(float(eye[0]), float(eye[1]))
        if 0.0 <= egx <= self._w3e.grid_w - 1 and 0.0 <= egy <= self._w3e.grid_h - 1:
            g_eye = self.sample_ground_z(egx, egy)
            min_eye_z = g_eye + 160.0
            if float(eye[2]) < min_eye_z:
                self.cam.target_z += (min_eye_z - float(eye[2]))

    def _apply_camera_matrices(self) -> None:
        self._clamp_camera_above_terrain()
        vw = max(1, self.width())
        vh = max(1, self.height())
        aspect = vw / float(vh)
        fov_rad = self._safe_fov_radians()
        f = 1.0 / math.tan(fov_rad * 0.5)
        z_near, z_far = 16.0, 28000.0
        proj = np.array(
            [
                [f / aspect, 0.0, 0.0, 0.0],
                [0.0, f, 0.0, 0.0],
                [0.0, 0.0, (z_far + z_near) / (z_near - z_far), -1.0],
                [0.0, 0.0, (2.0 * z_far * z_near) / (z_near - z_far), 0.0],
            ],
            dtype=np.float32,
        )
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadMatrixf(proj)

        eye, forward, right, up = self.cam.basis()
        # 列主序 View 矩阵
        mv = np.array(
            [
                [right[0], up[0], -forward[0], 0.0],
                [right[1], up[1], -forward[1], 0.0],
                [right[2], up[2], -forward[2], 0.0],
                [
                    -float(np.dot(right, eye)),
                    -float(np.dot(up, eye)),
                    float(np.dot(forward, eye)),
                    1.0,
                ],
            ],
            dtype=np.float32,
        )
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadMatrixf(mv)
        sun_dir = (self._d4_sun if self._diablo4_lookdev_state.get("v2_preview")
                   else self._current_lighting_params()[3])
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_POSITION, sun_dir)

    def _get_unit_gl_tex(self, tex_path: str, team_rgb_hex: str = "") -> int:
        key = f"{tex_path.strip().lower()}|{team_rgb_hex}"
        if key in self._unit_gl_tex_cache:
            return self._unit_gl_tex_cache[key]
        if self._asset_loader is None or not tex_path:
            self._unit_gl_tex_cache[key] = 0
            return 0
        img = self._asset_loader.load_blp(tex_path)
        if img is None:
            self._unit_gl_tex_cache[key] = 0
            return 0
        rgba = img.convert("RGBA")
        if team_rgb_hex:
            # 魔兽双层材质（底层 TeamColor + 顶层主贴图）：Alpha 透明区域透出玩家队伍色
            arr = np.array(rgba, dtype=np.float32)
            a = arr[:, :, 3:4] / 255.0
            tr, tg, tb = _hex_to_rgb_f(team_rgb_hex)
            team = np.array([tr * 255.0, tg * 255.0, tb * 255.0], dtype=np.float32).reshape(1, 1, 3)
            comp = np.clip(arr[:, :, :3] * a + team * (1.0 - a), 0, 255).astype(np.uint8)
            out = np.empty((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
            out[:, :, :3] = comp
            out[:, :, 3] = 255
            rgba = Image.fromarray(out, "RGBA")
        return self._cache_rgba_texture(key, rgba)

    def _cache_rgba_texture(self, key: str, rgba: Image.Image) -> int:
        tw, th = rgba.size
        tid = int(GL.glGenTextures(1))
        if not tid:
            return 0
        try:
            GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_REPEAT)
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, tw, th, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, rgba.tobytes())
        except Exception:
            GL.glDeleteTextures([tid])
            raise
        finally:
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        self._unit_gl_tex_cache[key] = tid
        return tid

    def _get_team_glow_gl_tex(self, team_rgb_hex: str, additive: bool = False) -> int:
        key = ("glow-add|" if additive else "glow|") + team_rgb_hex
        if key in self._unit_gl_tex_cache:
            return self._unit_gl_tex_cache[key]
        path = r"ReplaceableTextures\TeamGlow\TeamGlow00.blp"
        img = self._asset_loader.load_blp(path) if self._asset_loader else None
        if img is not None:
            source = np.asarray(img.convert("RGBA"), np.float32)
            alpha = source[..., 3] * source[..., :3].max(axis=2) / 255.0
        else:
            y, x = np.mgrid[-1:1:64j, -1:1:64j]
            alpha = 255 * np.maximum(0, 1 - x*x - y*y) ** 3
        rgba = np.empty((*alpha.shape, 4), np.uint8)
        # GL_ONE ignores texture alpha, so bake the generated glow falloff into RGB.
        rgba[..., :3] = np.asarray(_hex_to_rgb_f(team_rgb_hex)) * (alpha[..., None] if additive else 255)
        rgba[..., 3] = 255 if additive else alpha
        return self._cache_rgba_texture(key, Image.fromarray(rgba))

    def _apply_mdx_layer_state(
        self, filter_mode: int, unshaded: bool, two_sided: bool,
        no_depth_test: bool = False, no_depth_set: bool = False,
        sphere_env: bool = False, layer_idx: int = 0, unfogged: bool = False,
        ghost_alpha: float = 1.0, eff_alpha: float = 1.0,
    ) -> None:
        if sphere_env:
            GL.glTexGeni(GL.GL_S, GL.GL_TEXTURE_GEN_MODE, GL.GL_SPHERE_MAP)
            GL.glTexGeni(GL.GL_T, GL.GL_TEXTURE_GEN_MODE, GL.GL_SPHERE_MAP)
            GL.glEnable(GL.GL_TEXTURE_GEN_S)
            GL.glEnable(GL.GL_TEXTURE_GEN_T)
        else:
            GL.glDisable(GL.GL_TEXTURE_GEN_S)
            GL.glDisable(GL.GL_TEXTURE_GEN_T)
        (GL.glDisable if two_sided else GL.glEnable)(GL.GL_CULL_FACE)
        if not two_sided:
            GL.glCullFace(GL.GL_BACK)
        (GL.glDisable if unshaded else GL.glEnable)(GL.GL_LIGHTING)
        (GL.glDisable if unfogged else GL.glEnable)(GL.GL_FOG)
        (GL.glDisable if no_depth_test else GL.glEnable)(GL.GL_DEPTH_TEST)
        if layer_idx > 0:
            GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glDepthMask(GL.GL_TRUE if filter_mode <= 1 and not no_depth_set else GL.GL_FALSE)
        if filter_mode == 1 or (filter_mode == 2 and not (unshaded and two_sided and unfogged)):
            GL.glEnable(GL.GL_ALPHA_TEST)
            # The preview fade also multiplies fragment alpha. Keep its cutout mask unchanged.
            cutoff = (0.75 if layer_idx > 0 else 0.50) * ghost_alpha
            GL.glAlphaFunc(GL.GL_GREATER, cutoff if filter_mode == 1 else 0.02)
        else:
            GL.glDisable(GL.GL_ALPHA_TEST)
        if filter_mode <= 1 and ghost_alpha >= 0.99 and (filter_mode == 1 or eff_alpha >= 0.99):
            GL.glDisable(GL.GL_BLEND)
            return
        GL.glEnable(GL.GL_BLEND)
        if filter_mode == 3:
            GL.glBlendFunc(GL.GL_ONE, GL.GL_ONE)
        elif filter_mode == 4:
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE)
        elif filter_mode == 5:
            GL.glBlendFunc(GL.GL_ZERO, GL.GL_SRC_COLOR)
        elif filter_mode == 6:
            GL.glBlendFunc(GL.GL_DST_COLOR, GL.GL_SRC_COLOR)
        else:
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)

    def _reset_mdx_state(self) -> None:
        if self._vbo_supported:
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        for array in (GL.GL_TEXTURE_COORD_ARRAY, GL.GL_NORMAL_ARRAY, GL.GL_VERTEX_ARRAY, GL.GL_COLOR_ARRAY):
            GL.glDisableClientState(array)
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDisable(GL.GL_TEXTURE_GEN_S)
        GL.glDisable(GL.GL_TEXTURE_GEN_T)
        GL.glDisable(GL.GL_CULL_FACE)
        GL.glDisable(GL.GL_ALPHA_TEST)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthMask(GL.GL_TRUE)
        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_FOG)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)

    def _model_rotations(self, x, y, yaw, meta) -> np.ndarray:
        """Batched Rz(yaw) Ry(pitch) Rx(roll) in model-local slope axes."""
        c, s = np.cos(yaw), np.sin(yaw)
        pitch, roll = np.zeros_like(c), np.zeros_like(c)
        mp, mr = _parse_pitch_roll(meta)
        grid = self._N_grid
        if (mp > 0 or mr > 0) and grid is not None and self._w3e is not None:
            h, w = grid.shape[:2]
            gx = np.clip((x - self._w3e.center_x) / 128, 0, w - 1)
            gy = np.clip((y - self._w3e.center_y) / 128, 0, h - 1)
            ix, iy = gx.astype(int), gy.astype(int)
            jx, jy = np.minimum(ix + 1, w - 1), np.minimum(iy + 1, h - 1)
            fx, fy = (gx - ix)[:, None], (gy - iy)[:, None]
            nx, ny, nz = ((grid[iy, ix]*(1-fx) + grid[iy, jx]*fx)*(1-fy)
                          + (grid[jy, ix]*(1-fx) + grid[jy, jx]*fx)*fy).T
            forward = nx*c + ny*s
            if mp > 0:
                pitch = np.clip(np.arctan2(forward, nz), -mp, mp)
            if mr > 0:
                roll = np.clip(np.arctan2(nx*s - ny*c, np.hypot(forward, nz)), -mr, mr)
        if mp < 0:
            pitch.fill(mp)
        if mr < 0:
            roll.fill(mr)
        cp, sp, cr, sr = np.cos(pitch), np.sin(pitch), np.cos(roll), np.sin(roll)
        return np.array([[c*cp, c*sp*sr-s*cr, c*sp*cr+s*sr],
                         [s*cp, s*sp*sr+c*cr, s*sp*cr-c*sr],
                         [-sp, cp*sr, cp*cr]], np.float32).transpose(2, 0, 1)

    def _object_rotation(self, obj, meta) -> np.ndarray:
        if not any(_parse_pitch_roll(meta)):
            angle = math.radians(obj.angle_deg)
            c, s = math.cos(angle), math.sin(angle)
            return np.array(((c, -s, 0), (s, c, 0), (0, 0, 1)), np.float32)
        return self._model_rotations(np.array([obj.x]), np.array([obj.y]),
                                     np.radians([obj.angle_deg]), meta)[0]

    def _mdx_layers(self, mdl, geo, owner, ms, alternate):
        layers = geo.layers or (None,)
        composite = False
        if len(layers) == 2:
            base, main = layers
            if (base.replaceable_id == 1 and base.filter_mode == 0
                    and main.replaceable_id == 0 and main.filter_mode == 2
                    and main.tvertex_anim_id < 0 and main.kmta is None and base.kmta is None):
                # The cached texture already contains the team color behind the main image.
                layers = (main,)
                composite = True

        base_writes_depth = False
        for layer_idx, layer in enumerate(layers):
            if layer is None:
                unlit, two = geo.unshaded, geo.two_sided
                no_test, no_set = geo.no_depth_test, geo.no_depth_set
                sphere_env = bool(getattr(geo, "shading_flags", 0) & 0x02)
                unfogged = bool(getattr(geo, "shading_flags", 0) & 0x20)
                team, glow = geo.is_team_color, geo.is_team_glow
                uv_id, alpha = -1, 1.0
            else:
                flags = layer.shading_flags
                unlit, two = bool(flags & 1), bool(flags & 0x10)
                sphere_env = bool(flags & 0x02)
                unfogged = bool(flags & 0x20)
                no_test, no_set = bool(flags & 0x40), bool(flags & 0x80)
                team = layer.replaceable_id == 1
                glow = layer.replaceable_id == 2 or (geo.is_team_glow and len(geo.layers) == 1)
                uv_id, alpha = layer.tvertex_anim_id, 1.0 if composite else layer.alpha
                if layer.kmta:
                    alpha = float(_eval_mdx_track(layer.kmta, *mdl._timing(ms, alternate), np.array([alpha]))[0])
            if alpha <= 0.001:
                continue
            source = layer or geo
            mode = source.filter_mode
            if composite:
                tid = self._get_unit_gl_tex(source.tex_path, owner)
                mode = 0
            elif glow:
                mode = mode if mode in (2, 3, 4) else 3
                tid = self._get_team_glow_gl_tex(owner, additive=mode == 3)
                unlit = two = True
            elif team:
                tid = 0
            else:
                tid = self._get_unit_gl_tex(source.tex_path, owner if not layer and geo.has_team_layer else "")
                if not tid and source.tex_path and mode >= 2:
                    continue
                if (mode == 2 and unlit and two and source.tex_path
                        and source.tex_path.replace("\\", "/").rsplit("/", 1)[-1].lower() == "vfxsunice.blp"):
                    # Split the veil's opacity across both cylinder surfaces.
                    # Keep RGB straight for SRC_ALPHA and avoid adding fog twice.
                    alpha *= 0.5
                    unfogged = True
            if layer_idx == 0:
                base_writes_depth = mode <= 1 and not no_test and not no_set
            elif base_writes_depth:
                no_set = True
            rgb = _hex_to_rgb_f(owner) if team else (1.0, 1.0, 1.0)
            uv = mdl.evaluate_uv(geo.uvs, uv_id, ms, alternate) if uv_id >= 0 else geo.uvs
            state = _MdxLayerState(mode, unlit, two, no_test, no_set, sphere_env, layer_idx, unfogged)
            yield tid, state, rgb, alpha, uv

    @staticmethod
    def _mdx_translucent(opacity, layers) -> bool:
        return opacity < 0.99 or not any(layer[1].mode <= 1 for layer in layers)

    def _get_unit_textured_model(self, model_path: str) -> Optional[MdxTexturedModel]:
        key = model_path.strip().lower()
        if key in self._mdx_tex_cache:
            return self._mdx_tex_cache[key]
        if self._asset_loader is None or not model_path:
            self._mdx_tex_cache[key] = None
            return None
        mdl = self._asset_loader.load_mdx_textured(model_path)
        self._mdx_tex_cache[key] = mdl
        return mdl

    def _build_grid_full_verts(self, *, step4_only: bool) -> np.ndarray:
        """用 NumPy 向量化构建全图 512 大网格或 128 标准网格顶点数组 (N, 3) float32。"""
        w3e = self._w3e
        Z = self._Z_grid
        if w3e is None or Z is None or self._gw < 2 or self._gh < 2:
            return np.empty((0, 3), dtype=np.float32)
        gw, gh = self._gw, self._gh
        xs = w3e.center_x + np.arange(gw, dtype=np.float32) * 128.0
        ys = w3e.center_y + np.arange(gh, dtype=np.float32) * 128.0
        z_lift = np.float32(3.2 if step4_only else 2.6)
        if step4_only:
            row_idx = np.arange(0, gh, 4, dtype=np.int32)
            col_idx = np.arange(0, gw, 4, dtype=np.int32)
        else:
            all_r = np.arange(gh, dtype=np.int32)
            all_c = np.arange(gw, dtype=np.int32)
            row_idx = all_r[(all_r % 4) != 0]
            col_idx = all_c[(all_c % 4) != 0]
        parts: List[np.ndarray] = []
        if len(row_idx) > 0:
            hv = np.empty((len(row_idx), gw - 1, 2, 3), dtype=np.float32)
            hv[:, :, 0, 0] = xs[:-1][None, :]
            hv[:, :, 1, 0] = xs[1:][None, :]
            hv[:, :, 0, 1] = ys[row_idx][:, None]
            hv[:, :, 1, 1] = ys[row_idx][:, None]
            hv[:, :, 0, 2] = Z[row_idx, :-1] + z_lift
            hv[:, :, 1, 2] = Z[row_idx, 1:] + z_lift
            parts.append(hv.reshape(-1, 3))
        if len(col_idx) > 0:
            vv = np.empty((gh - 1, len(col_idx), 2, 3), dtype=np.float32)
            vv[:, :, 0, 0] = xs[col_idx][None, :]
            vv[:, :, 1, 0] = xs[col_idx][None, :]
            vv[:, :, 0, 1] = ys[:-1][:, None]
            vv[:, :, 1, 1] = ys[1:][:, None]
            vv[:, :, 0, 2] = Z[:-1, col_idx] + z_lift
            vv[:, :, 1, 2] = Z[1:, col_idx] + z_lift
            parts.append(vv.reshape(-1, 3))
        if not parts:
            return np.empty((0, 3), dtype=np.float32)
        return np.ascontiguousarray(np.concatenate(parts, axis=0), dtype=np.float32)

    def _build_grid_sub_verts(
        self,
        cgx: int,
        cgy: int,
        radius: int,
        fracs: Tuple[float, ...],
        z_lift: float,
    ) -> np.ndarray:
        """用 NumPy 向量化构建视口中心局部 64 建筑半格或 32 寻路微格顶点数组 (N, 3) float32。"""
        w3e = self._w3e
        Z = self._Z_grid
        if w3e is None or Z is None or self._gw < 2 or self._gh < 2:
            return np.empty((0, 3), dtype=np.float32)
        x0 = max(0, int(cgx) - radius)
        x1 = min(self._gw - 2, int(cgx) + radius)
        y0 = max(0, int(cgy) - radius)
        y1 = min(self._gh - 2, int(cgy) + radius)
        if x1 < x0 or y1 < y0:
            return np.empty((0, 3), dtype=np.float32)
        wx0 = w3e.center_x + np.arange(x0, x1 + 1, dtype=np.float32) * 128.0
        wy0 = w3e.center_y + np.arange(y0, y1 + 1, dtype=np.float32) * 128.0
        Z00 = Z[y0 : y1 + 1, x0 : x1 + 1]
        Z01 = Z[y0 : y1 + 1, x0 + 1 : x1 + 2]
        Z10 = Z[y0 + 1 : y1 + 2, x0 : x1 + 1]
        Z11 = Z[y0 + 1 : y1 + 2, x0 + 1 : x1 + 2]
        ny, nx = Z00.shape
        zl = np.float32(z_lift)
        parts: List[np.ndarray] = []
        for q in fracs:
            qf = np.float32(q)
            iq = np.float32(1.0 - q)
            # 水平细分线
            hv = np.empty((ny, nx, 2, 3), dtype=np.float32)
            hv[:, :, 0, 0] = wx0[None, :]
            hv[:, :, 1, 0] = (wx0 + 128.0)[None, :]
            wy_q = wy0 + qf * np.float32(128.0)
            hv[:, :, 0, 1] = wy_q[:, None]
            hv[:, :, 1, 1] = wy_q[:, None]
            hv[:, :, 0, 2] = iq * Z00 + qf * Z10 + zl
            hv[:, :, 1, 2] = iq * Z01 + qf * Z11 + zl
            parts.append(hv.reshape(-1, 3))
            # 垂直细分线
            vv = np.empty((ny, nx, 2, 3), dtype=np.float32)
            wx_q = wx0 + qf * np.float32(128.0)
            vv[:, :, 0, 0] = wx_q[None, :]
            vv[:, :, 1, 0] = wx_q[None, :]
            vv[:, :, 0, 1] = wy0[:, None]
            vv[:, :, 1, 1] = (wy0 + 128.0)[:, None]
            vv[:, :, 0, 2] = iq * Z00 + qf * Z01 + zl
            vv[:, :, 1, 2] = iq * Z10 + qf * Z11 + zl
            parts.append(vv.reshape(-1, 3))
        return np.ascontiguousarray(np.concatenate(parts, axis=0), dtype=np.float32)

    def _estimate_frame_triangles(self) -> int:
        total = 0
        for pack in getattr(self, "_terr_batches", {}).values():
            if pack and len(pack) > 0:
                total += len(pack[0]) // 3
        for _key, pack in getattr(self, "_terr_overlay_batches", []):
            if pack and len(pack) > 0:
                total += len(pack[0]) // 3
        water = getattr(self, "_water_verts", None)
        if water is not None:
            total += len(water) // 3
        shadow = getattr(self, "_shadow_overlay_batch", None)
        if shadow and len(shadow) > 0:
            total += len(shadow[0]) // 3
        return max(0, int(total))

    def _draw_split_direct(self, default_fbo):
        """Scissor complete scenes when HDR or floating-point targets are unavailable."""
        width, height = map(int, GL.glGetIntegerv(GL.GL_VIEWPORT)[2:])
        cut = round(width*self._split_compare_position)
        GL.glPushAttrib(GL.GL_ALL_ATTRIB_BITS)
        try:
            GL.glEnable(GL.GL_SCISSOR_TEST)
            for left, span, classic in ((0, cut, True), (cut, width-cut, False)):
                if span:
                    GL.glScissor(left, 0, span, height)
                    self._draw_scene_target(default_fbo, None, classic)
            if 0 < cut < width:
                GL.glScissor(cut, 0, 1, height)
                GL.glClearColor(1., .89, .61, 1.)
                GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        finally:
            GL.glPopAttrib()

    def _render_shadow(self, default_fbo):
        shadow = self._shadow_pass
        cam = self.cam
        target = cam.target_x, cam.target_y, cam.target_z
        radius = max(512., cam.distance*max(1., self.width()/max(1, self.height())))
        GL.glPushAttrib(GL.GL_ALL_ATTRIB_BITS)
        try:
            # Invalidate immediately on movement. Bound animation-only shadow refresh to 12 Hz.
            view = (tuple(self.cam.basis()[1]), tuple(
                (i, u.type_id, u.x, u.y, z, u.angle_deg, u.scale) for i, u, z in self._visible_units))
            dirty = (self._shadow_dirty or bool(self._doodad_batch_excluded)
                     or getattr(self, "_shadow_view", None) != view
                     or (bool(self._visible_units) and self._frame_ms - self._shadow_ms >= 1000/12))
            if not shadow.begin_shadow_pass(default_fbo, self._compile_d4_shader, target,
                                            self._d4_sun, radius, dirty):
                return
            self._casting = True
            GL.glMatrixMode(GL.GL_PROJECTION)
            GL.glLoadMatrixf(np.ascontiguousarray(shadow.light_vp.T))
            GL.glMatrixMode(GL.GL_MODELVIEW)
            GL.glLoadIdentity()
            GL.glUseProgram(shadow.program)
            GL.glUniform1f(shadow.u["u_has_tex"], 0.)
            GL.glDisable(GL.GL_CULL_FACE)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            for key, (verts, *_) in self._terr_batches.items():
                if key.startswith(("__cliff__", "__cliff_rock__")):
                    vid = self._terr_batch_vbos.get(key, (0,))[0]
                    if vid:
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vid)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0) if vid else verts)
                    GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(verts))
                    if vid:
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glUseProgram(0)
            self._draw_doodads_gl()
            self._draw_units_gl()
            shadow.end_shadow_pass(default_fbo)
            self._shadow_ms = self._frame_ms
            self._shadow_view = view
            self._shadow_dirty = False
        except Exception:
            GL.glUseProgram(0)
            shadow.disable()
        finally:
            if self._casting:
                self._casting = False
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, default_fbo)
                self._reset_mdx_state()
                self._apply_camera_matrices()
            GL.glPopAttrib()

    def _draw_scene_color(self, amb, diff):
        self._draw_terrain_pass_with_diablo4_shader(amb, diff)
        self._draw_doodads_gl()
        self._drawing_units = True
        try:
            self._draw_units_gl()
        finally:
            self._drawing_units = False
        self._draw_mdx_fx_gl()
        self._draw_weather_particles()

    def _draw_scene_target(self, default_fbo, target, classic=False):
        saved = self._diablo4_lookdev_state
        GL.glPushAttrib(GL.GL_ALL_ATTRIB_BITS)
        try:
            self._classic = classic
            self._hdr_output = target is not None and not classic
            if classic:
                self._diablo4_lookdev_state = self._build_diablo4_lookdev_state("vanilla_2002")
            clear, amb, diff, sun, fog, start, end = self._current_lighting_params()
            if target is not None:
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, target[0])
                GL.glViewport(0, 0, *target[2:])
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, amb)
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, diff)
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_POSITION, sun if classic else self._d4_sun)
            if classic:
                GL.glFogfv(GL.GL_FOG_COLOR, fog)
                GL.glFogf(GL.GL_FOG_START, start)
                GL.glFogf(GL.GL_FOG_END, end)
            else:
                clear = self._d4_environment["fog_color"]
                if self._hdr_output:
                    clear = tuple(max(0., c)**2.2 for c in clear[:3])
            GL.glClearColor(*clear[:3], 1.)
            GL.glDepthMask(True)
            GL.glColorMask(True, True, True, True)
            GL.glClear(GL.GL_DEPTH_BUFFER_BIT | GL.GL_COLOR_BUFFER_BIT)
            GL.glColorMask(True, True, True, False)
            self._draw_scene_color(amb, diff)
        finally:
            self._classic = self._hdr_output = False
            self._diablo4_lookdev_state = saved
            GL.glUseProgram(0)
            if target is not None:
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, default_fbo)
            GL.glPopAttrib()

    def _render_world(self, default_fbo, amb, diff):
        modern = self._terrain_shader_ready and self._diablo4_lookdev_state.get("v2_preview")
        fbo_available = bool(getattr(GL, "glBindFramebuffer", None))
        if modern and fbo_available and self._rt_shadow_map_enabled:
            self._render_shadow(default_fbo)
        if modern and fbo_available and self._rt_hdr_post_enabled:
            size = tuple(int(v) for v in GL.glGetIntegerv(GL.GL_VIEWPORT)[2:])
            post = self._post
            split = self._split_compare_enabled
            if post.prepare(default_fbo, size, split, self._compile_d4_shader):
                try:
                    if split:
                        self._draw_scene_target(default_fbo, post.classic, True)
                    self._draw_scene_target(default_fbo, post.scene)
                    post.composite(default_fbo, self._d4_environment, self._rt_bloom_enabled,
                                   self._split_compare_position if split else -1.)
                    return
                except Exception:
                    post.disable()
                    GL.glDepthMask(True)
                    GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        if modern and self._split_compare_enabled:
            self._draw_split_direct(default_fbo)
        else:
            self._draw_scene_color(amb, diff)

    def paintGL(self) -> None:
        try:
            if not self.isValid():
                return
        except (AttributeError, RuntimeError):
            return
        default_fbo = int(self.defaultFramebufferObject())
        _t_paint0 = time.perf_counter()
        self._flush_stale_vbos()
        previous_program = int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM))
        # QPainter 每帧绘制 HUD 会重置 OpenGL 状态（关闭 GL_DEPTH_TEST），必须在每帧开头重新启用 3D 深度、光照与雾效状态
        GL.glPushAttrib(GL.GL_ALL_ATTRIB_BITS)
        try:
            lighting = self._current_lighting_params()
            clear_c, amb_c, diff_c, sun, fog_c, fog_s, fog_e = lighting
            self._ensure_terrain_mesh()
            self._clamp_camera_above_terrain()
            self._d4_environment = env = self._resolve_d4_environment(lighting)
            self._d4_sun = (*env["main_light_direction"], 0.)
            if self._d4_splat_bundle and self._diablo4_lookdev_state.get("v2_preview"):
                clear_c = env["fog_color"]
            GL.glClearColor(*clear_c[:3], 1.0)
            GL.glDepthMask(GL.GL_TRUE)
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDepthFunc(GL.GL_LEQUAL)
            GL.glShadeModel(GL.GL_SMOOTH)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glEnable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_LIGHT0)
            GL.glEnable(GL.GL_COLOR_MATERIAL)
            GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)
            GL.glLightModeli(GL.GL_LIGHT_MODEL_TWO_SIDE, GL.GL_TRUE)
            GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT, (0.0, 0.0, 0.0, 1.0))
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, amb_c)
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, diff_c)
            # 魔兽3 远景大气雾（自动联动昼夜时段与迷雾天气 FDwh/FDbl/RAhr/SNhs）
            GL.glEnable(GL.GL_FOG)
            custom_fog = self._current_fog_params()
            GL.glFogi(GL.GL_FOG_MODE, custom_fog[3] if custom_fog else GL.GL_LINEAR)
            if custom_fog:
                GL.glFogf(GL.GL_FOG_DENSITY, custom_fog[4])
            GL.glFogfv(GL.GL_FOG_COLOR, fog_c)
            GL.glFogf(GL.GL_FOG_START, fog_s)
            GL.glFogf(GL.GL_FOG_END, fog_e)

            GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
            GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
            # Keep the Qt framebuffer opaque while blending the 3D scene.
            GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_FALSE)
            if self._w3e is None:
                return
            GL.glUseProgram(0)
            self._apply_camera_matrices()
            self._ensure_doodad_batches()
            GL.glDisable(GL.GL_CULL_FACE)
            self._disable_dynamic_point_lights()
            try:
                self._frame_ms = (_t_paint0 - self._anim_t0)*1000.
                self._frame_poses = {}
                self._mdx_light_state = None
                self._visible_units = self._collect_visible_units()
                self._d4_time = self._frame_ms * .001
                self._collect_d4_lights()
                self._setup_dynamic_point_lights()
                self._visible_animation = bool(self._visible_units or self._frame_emitters or
                                               (self._tool == "place_unit" and self._hover_grid is not None))
                self._render_world(default_fbo, amb_c, diff_c)
            finally:
                self._frame_poses.clear()
                self._disable_dynamic_point_lights()
                self._reset_mdx_state()
                self._visible_units = None

            # 5. 3D 区域矩形框 + 地形魔棒选区/粘贴预览 + 贴地笔刷圈 + 实时 GPU 天气粒子
            self._draw_grid_and_pathing()
            self._draw_regions_gl()
            self._draw_terrain_selection_gl()
            self._draw_grass_patches()
            self._draw_brush_ring_gl()
            self._draw_re_scene_gizmos_gl()
            self._draw_re_ground_preview_gl()
        finally:
            if self._post.program or self._shadow_pass.program:
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, default_fbo)
            GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
            GL.glPopAttrib()
            GL.glUseProgram(previous_program)

        # 6. Qt 2D HUD 叠加层（相机角标、单位/区域名称标签、右下角交互小地图）
        dt_ms = (time.perf_counter() - _t_paint0) * 1000.0
        self._last_paint_ms = dt_ms if self._last_paint_ms <= 0.0 else (self._last_paint_ms * 0.7 + dt_ms * 0.3)
        self._frame_triangle_count = self._estimate_frame_triangles()
        self._paint_hud_overlay()

    @staticmethod
    def _draw_terrain_triangles(count, is_cliff):
        if not is_cliff:
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, count)
            return
        GL.glPushAttrib(GL.GL_POLYGON_BIT)
        try:
            GL.glDisable(GL.GL_CULL_FACE)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, count)
        finally:
            GL.glPopAttrib()

    def _draw_terrain_passes(self, amb_c, diff_c, splat_active=False, shader_active=False) -> None:
        assert self._w3e is not None
        # 1. GPU 分批次绘制原版 BLP 贴图 3D 地形基底层与悬崖石壁 + 16 格四角透明过渡叠加层
        if self._terr_batches or self._terr_overlay_batches:
            GL.glEnable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glEnableClientState(GL.GL_COLOR_ARRAY)
            # 1a. 不透明基底层 + 3D 悬崖模型（GPU VBO 驻留显存，告别每帧 CPU->GPU 拷贝）
            GL.glDisable(GL.GL_BLEND)
            GL.glDepthMask(GL.GL_TRUE)
            for tkey, (v_arr, n_arr, uv_arr, c_arr) in self._terr_batches.items():
                is_cliff = tkey.startswith(("__cliff__", "__cliff_rock__"))
                if shader_active:
                    self._uniform(self._terrain_shader_uniforms, "u_d4_is_cliff", GL.glUniform1f, float(is_cliff))
                if splat_active and is_cliff:
                    cliffs = self._d4_splat_bundle.cliff_slices
                    default = _finite(cliffs.get("default"), 12, 0, 63)
                    index = int(_finite(cliffs.get(tkey.partition(":")[2]), default, 0, 63))
                    self._uniform(self._terrain_shader_uniforms, "u_d4_cliff_slice", GL.glUniform1f, index)
                # Fixed-function color material cannot unpack the two metadata channels.
                fixed_cliff = is_cliff and not shader_active
                cache_key = tkey + ":fixed" if fixed_cliff else tkey
                if fixed_cliff and (not self._vbo_supported or not self._terr_batch_vbos.get(cache_key, (0,))[0]):
                    c_arr = np.repeat(c_arr[:, :1], 3, axis=1)
                _lbl, fb_rgb = tile_label_and_rgb(tkey, 0)
                if is_cliff:
                    fb_rgb = (115, 108, 98)
                elif tkey == "__blight__":
                    fb_rgb = (82, 66, 94)
                tid = self._get_terrain_gl_tex(tkey, fb_rgb)
                GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                if self._vbo_supported:
                    vbo_rec = self._terr_batch_vbos.get(cache_key)
                    if vbo_rec is None:
                        vid, offs = self._upload_vbo_arrays(v_arr, n_arr, uv_arr, c_arr)
                        vbo_rec = (vid, len(v_arr), offs[1], offs[2], offs[3])
                        self._terr_batch_vbos[cache_key] = vbo_rec
                    vid, n_verts, n_off, uv_off, c_off = vbo_rec
                    if vid > 0:
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vid)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                        GL.glNormalPointer(GL.GL_FLOAT, 0, ctypes.c_void_p(n_off))
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, ctypes.c_void_p(uv_off))
                        GL.glColorPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(c_off))
                        self._draw_terrain_triangles(n_verts, is_cliff)
                        continue
                if self._vbo_supported:
                    GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv_arr)
                GL.glColorPointer(3, GL.GL_FLOAT, 0, c_arr)
                self._draw_terrain_triangles(len(v_arr), is_cliff)
            if self._vbo_supported:
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            # 1b. 16 格四角透明过渡叠加层（按 tileset 优先级升序，带多边形偏移杜绝 Z-Fighting）
            if shader_active:
                self._uniform(self._terrain_shader_uniforms, "u_d4_is_cliff", GL.glUniform1f, 0.0)
            if self._terr_overlay_batches and not splat_active:
                GL.glEnable(GL.GL_BLEND)
                GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                GL.glDepthMask(GL.GL_FALSE)
                GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                GL.glPolygonOffset(-1.0, -1.0)
                if self._vbo_supported and len(self._terr_overlay_vbos) != len(self._terr_overlay_batches):
                    for _tk, old_vid, *_ in self._terr_overlay_vbos:
                        self._queue_vbo_delete(old_vid)
                    self._terr_overlay_vbos = []
                    for tkey, (v_arr, n_arr, uv_arr, c_arr) in self._terr_overlay_batches:
                        vid, offs = self._upload_vbo_arrays(v_arr, n_arr, uv_arr, c_arr)
                        self._terr_overlay_vbos.append((tkey, vid, len(v_arr), offs[1], offs[2], offs[3]))
                if self._vbo_supported and len(self._terr_overlay_vbos) == len(self._terr_overlay_batches):
                    for tkey, vid, n_verts, n_off, uv_off, c_off in self._terr_overlay_vbos:
                        if vid <= 0:
                            continue
                        _lbl, fb_rgb = tile_label_and_rgb(tkey, 0)
                        if tkey == "__blight__":
                            fb_rgb = (82, 66, 94)
                        tid = self._get_terrain_gl_tex(tkey, fb_rgb)
                        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vid)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                        GL.glNormalPointer(GL.GL_FLOAT, 0, ctypes.c_void_p(n_off))
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, ctypes.c_void_p(uv_off))
                        GL.glColorPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(c_off))
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, n_verts)
                else:
                    if self._vbo_supported:
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                    for tkey, (v_arr, n_arr, uv_arr, c_arr) in self._terr_overlay_batches:
                        _lbl, fb_rgb = tile_label_and_rgb(tkey, 0)
                        if tkey == "__blight__":
                            fb_rgb = (82, 66, 94)
                        tid = self._get_terrain_gl_tex(tkey, fb_rgb)
                        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                        GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv_arr)
                        GL.glColorPointer(3, GL.GL_FLOAT, 0, c_arr)
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v_arr))
                GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
                GL.glDepthMask(GL.GL_TRUE)
            else:
                GL.glEnable(GL.GL_BLEND)
            if self._vbo_supported:
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            # 1c. 魔兽原版 4x4/格 高精度软阴影贴图叠加（仅叠在地表，双线性平滑过渡，绝不压黑悬崖石壁）
            # Shadow, grid, WPM, and water passes use fixed-function state.
            # Keep the v2 shader scoped to textured terrain batches only.
            if bool(getattr(self, "_terrain_shader_ready", False)):
                try:
                    GL.glUseProgram(0)
                except Exception:
                    pass
            if not shader_active and self._shadow_overlay_batch is not None:
                self._upload_static_shadow()
                if self._shadow_gl_tex:
                    sv_arr, suv_arr = self._shadow_overlay_batch
                    GL.glDisable(GL.GL_LIGHTING)
                    GL.glDisableClientState(GL.GL_COLOR_ARRAY)
                    GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                    GL.glDepthMask(GL.GL_FALSE)
                    GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                    GL.glPolygonOffset(-2.0, -2.0)
                    GL.glColor4f(1.0, 1.0, 1.0, 1.0)
                    GL.glBindTexture(GL.GL_TEXTURE_2D, self._shadow_gl_tex)
                    if self._vbo_supported:
                        if self._shadow_overlay_vbo is None:
                            svid, soffs = self._upload_vbo_arrays(sv_arr, suv_arr)
                            self._shadow_overlay_vbo = (svid, len(sv_arr), soffs[1])
                        svid, sn_verts, suv_off = self._shadow_overlay_vbo
                        if svid > 0:
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, svid)
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, ctypes.c_void_p(suv_off))
                            GL.glDrawArrays(GL.GL_TRIANGLES, 0, sn_verts)
                        else:
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, sv_arr)
                            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, suv_arr)
                            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(sv_arr))
                    else:
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, sv_arr)
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, suv_arr)
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(sv_arr))
                    GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
                    GL.glDepthMask(GL.GL_TRUE)
                    GL.glEnable(GL.GL_LIGHTING)
            if self._vbo_supported:
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glDisableClientState(GL.GL_COLOR_ARRAY)
            GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glDisable(GL.GL_TEXTURE_2D)

        self._draw_water_pass(shader_active)

    def _draw_grid_and_pathing(self):
        # 2. 多级细化 WE 地形网格（NumPy 缓存 + glDrawArrays 批渲染，512/128/64/32 全开依然 60+ FPS）
        if self._grid_level > 0 and self._Z_grid is not None:
            GL.glDisable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            w3e = self._w3e
            cgx, cgy = w3e.world_to_grid(self.cam.target_x, self.cam.target_y)
            icgx, icgy = int(cgx), int(cgy)

            # 2a. 512 大网格（每 4 格，暖金色主线）
            if self._grid_512_verts is None:
                self._grid_512_verts = self._build_grid_full_verts(step4_only=True)
                if self._grid_512_vbo is not None:
                    self._queue_vbo_delete(self._grid_512_vbo[0])
                    self._grid_512_vbo = None
            if len(self._grid_512_verts) > 0:
                GL.glLineWidth(1.8)
                GL.glColor4f(0.95, 0.85, 0.28, 0.68)
                if self._vbo_supported:
                    if self._grid_512_vbo is None:
                        gvid, _ = self._upload_vbo_arrays(self._grid_512_verts)
                        self._grid_512_vbo = (gvid, len(self._grid_512_verts))
                    gvid, gn = self._grid_512_vbo
                    if gvid > 0:
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, gvid)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                        GL.glDrawArrays(GL.GL_LINES, 0, gn)
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                    else:
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._grid_512_verts)
                        GL.glDrawArrays(GL.GL_LINES, 0, len(self._grid_512_verts))
                else:
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._grid_512_verts)
                    GL.glDrawArrays(GL.GL_LINES, 0, len(self._grid_512_verts))

            # 2b. 128 标准地形格（每 1 格）
            if self._grid_level <= 128:
                if self._grid_128_verts is None:
                    self._grid_128_verts = self._build_grid_full_verts(step4_only=False)
                    if self._grid_128_vbo is not None:
                        self._queue_vbo_delete(self._grid_128_vbo[0])
                        self._grid_128_vbo = None
                if len(self._grid_128_verts) > 0:
                    GL.glLineWidth(1.05)
                    GL.glColor4f(0.84, 0.94, 0.90, 0.38)
                    if self._vbo_supported:
                        if self._grid_128_vbo is None:
                            gvid, _ = self._upload_vbo_arrays(self._grid_128_verts)
                            self._grid_128_vbo = (gvid, len(self._grid_128_verts))
                        gvid, gn = self._grid_128_vbo
                        if gvid > 0:
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, gvid)
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                            GL.glDrawArrays(GL.GL_LINES, 0, gn)
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                        else:
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._grid_128_verts)
                            GL.glDrawArrays(GL.GL_LINES, 0, len(self._grid_128_verts))
                    else:
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._grid_128_verts)
                        GL.glDrawArrays(GL.GL_LINES, 0, len(self._grid_128_verts))

            # 2c. 64 建筑半格（视口中心 ±16 格内绘制，相机跨格时按需 NumPy 重建）
            if self._grid_level <= 64:
                if self._grid_64_cache is None or self._grid_64_cache[0] != icgx or self._grid_64_cache[1] != icgy:
                    self._grid_64_cache = (icgx, icgy, self._build_grid_sub_verts(icgx, icgy, 16, (0.5,), 2.2))
                g64 = self._grid_64_cache[2]
                if len(g64) > 0:
                    GL.glLineWidth(0.85)
                    GL.glColor4f(0.38, 0.84, 0.98, 0.34)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, g64)
                    GL.glDrawArrays(GL.GL_LINES, 0, len(g64))

            # 2d. 32 寻路微格（视口中心 ±9 格内绘制 1/4 格细分线，相机跨格时按需 NumPy 重建）
            if self._grid_level <= 32:
                if self._grid_32_cache is None or self._grid_32_cache[0] != icgx or self._grid_32_cache[1] != icgy:
                    self._grid_32_cache = (icgx, icgy, self._build_grid_sub_verts(icgx, icgy, 9, (0.25, 0.75), 2.0))
                g32 = self._grid_32_cache[2]
                if len(g32) > 0:
                    GL.glLineWidth(0.75)
                    GL.glColor4f(0.96, 0.62, 0.90, 0.30)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, g32)
                    GL.glDrawArrays(GL.GL_LINES, 0, len(g32))

            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

        # 2e. 32 精度 WPM 4×4 寻路微格全图叠加（NumPy 向量化缓存 + glDrawArrays 零截断 + PolygonOffset 防山坡穿模）
        if self._pathing_mode != "off" and self._Z_grid is not None:
            w3e = self._w3e
            Z = self._Z_grid
            block_ov, walk_clr = self._get_obj_wpm_overlay()
            if self._wpm_grid_cache is None or len(self._wpm_grid_cache) != w3e.wpm_w * w3e.wpm_h:
                self._wpm_grid_cache = w3e.build_wpm_grid(
                    apply_override=True, extra_path_overlay=block_ov, walkable_clear_mask=walk_clr
                )
                self._wpm_vbo_cache = None
            wpm = self._wpm_grid_cache
            pw, ph = w3e.wpm_w, w3e.wpm_h
            ov = w3e.wpm_override
            show_all_cells = (self._pathing_mode == "wpm_fine")
            show_objects = self._obj_wpm_active and self._pathing_mode in (
                "basic", "buildable", "walk_only", "fly_only", "wpm_fine"
            )
            has_any_ov = ov is not None or show_objects
            if show_all_cells or has_any_ov:
                if self._wpm_vbo_cache is None or self._wpm_vbo_cache[0] != self._pathing_mode:
                    wpm_arr = np.frombuffer(wpm, dtype=np.uint8).reshape(ph, pw)
                    if ov is not None and len(ov) == pw * ph:
                        is_custom_arr = np.frombuffer(ov, dtype=np.uint8).reshape(ph, pw) != 0xFF
                    else:
                        is_custom_arr = np.zeros((ph, pw), dtype=bool)

                    if show_objects:
                        for overlay in (block_ov, walk_clr):
                            is_custom_arr |= np.frombuffer(overlay, np.uint8).reshape(ph, pw) != 0
                    mask = np.ones((ph, pw), dtype=bool) if show_all_cells else is_custom_arr.copy()
                    mask &= (wpm_arr != 0) | is_custom_arr
                    if self._pathing_mode == "walk_only":
                        mask &= ((wpm_arr & 0x02) != 0) | ((wpm_arr == 0) & is_custom_arr)
                    elif self._pathing_mode == "fly_only":
                        mask &= ((wpm_arr & 0x04) != 0) | ((wpm_arr == 0) & is_custom_arr)

                    py_i, px_i = np.nonzero(mask)
                    n_cells = len(px_i)
                    if n_cells > 0:
                        fl = wpm_arr[py_i, px_i]
                        ic = is_custom_arr[py_i, px_i]
                        cols = np.empty((n_cells, 4), dtype=np.float32)
                        cols[:] = (0.75, 0.40, 0.96, 0.45)
                        cols[(fl == 0) & ic] = (0.22, 0.94, 0.48, 0.50)
                        cols[(fl & 0x08) != 0] = (0.98, 0.82, 0.14, 0.52)
                        cols[(fl & 0x04) != 0] = (0.20, 0.66, 1.00, 0.56)
                        cols[((fl & 0x02) != 0) & ((fl & 0x08) == 0)] = (0.98, 0.56, 0.20, 0.56)
                        cols[(fl & 0x0A) == 0x0A] = (0.96, 0.22, 0.22, 0.56)
                        cols[(fl & 0x0E) == 0x0E] = (0.92, 0.14, 0.56, 0.62)

                        gx = np.minimum(px_i >> 2, self._gw - 2)
                        gy = np.minimum(py_i >> 2, self._gh - 2)
                        fx0 = (px_i & 3).astype(np.float32) * 0.25
                        fx1 = fx0 + 0.25
                        fy0 = (py_i & 3).astype(np.float32) * 0.25
                        fy1 = fy0 + 0.25

                        wx0 = w3e.center_x + (gx.astype(np.float32) + fx0) * 128.0
                        wx1 = wx0 + 32.0
                        wy0 = w3e.center_y + (gy.astype(np.float32) + fy0) * 128.0
                        wy1 = wy0 + 32.0

                        z00 = Z[gy, gx].astype(np.float32)
                        z10 = Z[gy, gx + 1].astype(np.float32)
                        z01 = Z[gy + 1, gx].astype(np.float32)
                        z11 = Z[gy + 1, gx + 1].astype(np.float32)
                        zb0 = z00 + (z10 - z00) * fx0
                        zb1 = z00 + (z10 - z00) * fx1
                        zt0 = z01 + (z11 - z01) * fx0
                        zt1 = z01 + (z11 - z01) * fx1

                        lift = 6.5
                        z_bl = zb0 + (zt0 - zb0) * fy0 + lift
                        z_br = zb1 + (zt1 - zb1) * fy0 + lift
                        z_tr = zb1 + (zt1 - zb1) * fy1 + lift
                        z_tl = zb0 + (zt0 - zb0) * fy1 + lift

                        verts = np.empty((n_cells, 4, 3), dtype=np.float32)
                        verts[:, 0, 0], verts[:, 0, 1], verts[:, 0, 2] = wx0, wy0, z_bl
                        verts[:, 1, 0], verts[:, 1, 1], verts[:, 1, 2] = wx1, wy0, z_br
                        verts[:, 2, 0], verts[:, 2, 1], verts[:, 2, 2] = wx1, wy1, z_tr
                        verts[:, 3, 0], verts[:, 3, 1], verts[:, 3, 2] = wx0, wy1, z_tl
                        verts_flat = np.ascontiguousarray(verts.reshape(-1, 3))
                        cols_flat = np.ascontiguousarray(np.repeat(cols, 4, axis=0))
                    else:
                        verts_flat = np.empty((0, 3), dtype=np.float32)
                        cols_flat = np.empty((0, 4), dtype=np.float32)
                    self._wpm_vbo_cache = (self._pathing_mode, verts_flat, cols_flat)
                    if self._wpm_quad_vbo is not None:
                        self._queue_vbo_delete(self._wpm_quad_vbo[0])
                        self._wpm_quad_vbo = None

                _, verts_flat, cols_flat = self._wpm_vbo_cache
                if len(verts_flat) > 0:
                    GL.glDisable(GL.GL_LIGHTING)
                    GL.glDisable(GL.GL_TEXTURE_2D)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                    GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                    GL.glPolygonOffset(-2.0, -6.0)
                    GL.glDepthMask(GL.GL_FALSE)
                    GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                    GL.glEnableClientState(GL.GL_COLOR_ARRAY)
                    if self._vbo_supported:
                        if self._wpm_quad_vbo is None:
                            wvid, woffs = self._upload_vbo_arrays(verts_flat, cols_flat)
                            self._wpm_quad_vbo = (wvid, len(verts_flat), woffs[1])
                        wvid, wn, wc_off = self._wpm_quad_vbo
                        if wvid > 0:
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, wvid)
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                            GL.glColorPointer(4, GL.GL_FLOAT, 0, ctypes.c_void_p(wc_off))
                            GL.glDrawArrays(GL.GL_QUADS, 0, wn)
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                        else:
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts_flat)
                            GL.glColorPointer(4, GL.GL_FLOAT, 0, cols_flat)
                            GL.glDrawArrays(GL.GL_QUADS, 0, len(verts_flat))
                    else:
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts_flat)
                        GL.glColorPointer(4, GL.GL_FLOAT, 0, cols_flat)
                        GL.glDrawArrays(GL.GL_QUADS, 0, len(verts_flat))
                    GL.glDisableClientState(GL.GL_COLOR_ARRAY)
                    GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
                    GL.glDepthMask(GL.GL_TRUE)
                    GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)

                if show_all_cells:
                    if self._wpm_lines_cache is None:
                        tw, th = self._gw - 1, self._gh - 1
                        if tw > 0 and th > 0:
                            gy_a, gx_a = np.mgrid[0:th, 0:tw]
                            wx0 = (w3e.center_x + gx_a.astype(np.float32) * 128.0).ravel()
                            wy0 = (w3e.center_y + gy_a.astype(np.float32) * 128.0).ravel()
                            z00 = Z[:th, :tw].astype(np.float32).ravel()
                            z10 = Z[:th, 1 : tw + 1].astype(np.float32).ravel()
                            z01 = Z[1 : th + 1, :tw].astype(np.float32).ravel()
                            z11 = Z[1 : th + 1, 1 : tw + 1].astype(np.float32).ravel()
                            n_tiles = len(wx0)
                            # 每格 4 条横线 + 4 条竖线，共 8 条线段（16 个顶点），全图静态锚定不随镜头移动
                            segs = np.empty((n_tiles, 8, 2, 3), dtype=np.float32)
                            lift_l = 7.0
                            for k in range(4):
                                t = k * 0.25
                                segs[:, k, 0, 0] = wx0
                                segs[:, k, 0, 1] = wy0 + t * 128.0
                                segs[:, k, 0, 2] = z00 + (z01 - z00) * t + lift_l
                                segs[:, k, 1, 0] = wx0 + 128.0
                                segs[:, k, 1, 1] = wy0 + t * 128.0
                                segs[:, k, 1, 2] = z10 + (z11 - z10) * t + lift_l

                                segs[:, 4 + k, 0, 0] = wx0 + t * 128.0
                                segs[:, 4 + k, 0, 1] = wy0
                                segs[:, 4 + k, 0, 2] = z00 + (z10 - z00) * t + lift_l
                                segs[:, 4 + k, 1, 0] = wx0 + t * 128.0
                                segs[:, 4 + k, 1, 1] = wy0 + 128.0
                                segs[:, 4 + k, 1, 2] = z01 + (z11 - z01) * t + lift_l
                            self._wpm_lines_cache = np.ascontiguousarray(segs.reshape(-1, 3))
                        else:
                            self._wpm_lines_cache = np.empty((0, 3), dtype=np.float32)

                    if len(self._wpm_lines_cache) > 0:
                        GL.glDisable(GL.GL_LIGHTING)
                        GL.glDisable(GL.GL_TEXTURE_2D)
                        GL.glEnable(GL.GL_BLEND)
                        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                        GL.glLineWidth(0.7)
                        GL.glColor4f(0.85, 0.95, 0.90, 0.16)
                        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                        if self._vbo_supported:
                            if self._wpm_lines_vbo is None:
                                wlvid, _ = self._upload_vbo_arrays(self._wpm_lines_cache)
                                self._wpm_lines_vbo = (wlvid, len(self._wpm_lines_cache))
                            wlvid, wln = self._wpm_lines_vbo
                            if wlvid > 0:
                                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, wlvid)
                                GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                                GL.glDrawArrays(GL.GL_LINES, 0, wln)
                                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                            else:
                                GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._wpm_lines_cache)
                                GL.glDrawArrays(GL.GL_LINES, 0, len(self._wpm_lines_cache))
                        else:
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._wpm_lines_cache)
                            GL.glDrawArrays(GL.GL_LINES, 0, len(self._wpm_lines_cache))
                        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

    def _draw_water_pass(self, shader_active):
        # 3. 魔兽原版 45 帧动态水波 3D 透明水面（Water00~Water44.blp 15 FPS 原地荡漾，不额外平移 UV）
        if (
            self._water_verts is not None
            and self._water_uvs is not None
            and self._water_cols is not None
            and len(self._water_verts) > 0
        ):
            if not self._water_timer.isActive():
                self._water_timer.start()
            previous = int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM))
            GL.glPushAttrib(GL.GL_ALL_ATTRIB_BITS)
            try:
                GL.glPushClientAttrib(GL.GL_CLIENT_VERTEX_ARRAY_BIT)
                try:
                    GL.glUseProgram(0)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                    self._draw_water_surface(shader_active)
                finally:
                    GL.glPopClientAttrib()
            finally:
                GL.glPopAttrib()
                GL.glUseProgram(previous)

    def _draw_water_surface(self, shader_active):
        if self._water_verts is not None:
            GL.glEnable(GL.GL_LIGHTING)
            w_scale = 0.42 if self._light_preset == "night" else (0.78 if self._light_preset in ("dawn", "dusk") else 1.0)
            look = getattr(self, "_diablo4_lookdev_state", None)
            if isinstance(look, dict) and _finite(look.get("takeover_mode")):
                w_scale *= 0.82 + 0.18 * _finite(look.get("water_enhance"), 0.0, 0.0, 2.0)
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, (0.36 * w_scale, 0.40 * w_scale, 0.50 * w_scale, 1.0))
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, (0.68 * w_scale, 0.72 * w_scale, 0.86 * w_scale, 1.0))
            GL.glNormal3f(0.0, 0.0, 1.0)
            GL.glDepthMask(GL.GL_FALSE)
            wtid = self._ensure_water_anim_textures()
            GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glBindTexture(GL.GL_TEXTURE_2D, wtid)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glEnableClientState(GL.GL_COLOR_ARRAY)
            arrays = self._water_verts, self._water_uvs, self._water_cols
            if self._water_vbo is None and self._vbo_supported:
                self._water_vbo = self._upload_vbo_arrays(*arrays)
            if self._water_vbo and self._water_vbo[0]:
                vid, offsets = self._water_vbo
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vid)
                arrays = tuple(ctypes.c_void_p(offset) for offset in offsets)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, arrays[0])
            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, arrays[1])
            GL.glColorPointer(4, GL.GL_FLOAT, 0, arrays[2])
            if self._vbo_supported:
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            try:
                if shader_active:
                    if self._water_shader_program is None:
                        self._water_shader_program, self._water_shader_uniforms = self._compile_d4_shader(
                            _DIABLO4_WATER_VERTEX_SHADER, _DIABLO4_WATER_FRAGMENT_SHADER,
                            ("u_water_params",) + _D4_ENV_UNIFORMS)
                    if self._water_shader_program:
                        try:
                            GL.glUseProgram(self._water_shader_program)
                            self._upload_d4_lights(self._water_shader_uniforms)
                        except Exception:
                            GL.glUseProgram(0)
                            GL.glDeleteProgram(self._water_shader_program)
                            self._water_shader_program = 0
                            self._water_shader_uniforms = {}
                            logging.exception("Water uniforms unavailable, using fixed pipeline")
                GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(self._water_verts))
            finally:
                GL.glUseProgram(0)
            # 3b. 魔兽原版岸浪粒子贴图（向量化 NumPy 单次 glDrawArrays 批量渲染，告别 Python glBegin 循环）
            if self._shore_emitters:
                stid = self._ensure_shore_wave_texture()
                if stid:
                    t_sec = time.perf_counter() - self._anim_t0
                    em_arr = np.asarray(self._shore_emitters, dtype=np.float32)  # (M, 6)
                    mx = np.repeat(em_arr[:, 0], 2)
                    my = np.repeat(em_arr[:, 1], 2)
                    zw_f = np.repeat(em_arr[:, 2], 2)
                    nx_s = np.repeat(em_arr[:, 3], 2)
                    ny_s = np.repeat(em_arr[:, 4], 2)
                    ph = np.repeat(em_arr[:, 5], 2) + np.tile(np.array([0.0, 0.5], dtype=np.float32), len(em_arr))
                    life = (t_sec / 3.4 + ph) % 1.0
                    alpha = (np.sin(np.pi * life) ** 1.35) * (0.56 * w_scale)
                    keep = alpha >= 0.02
                    if np.any(keep):
                        mx, my, zw_f = mx[keep], my[keep], zw_f[keep]
                        nx_s, ny_s, life, alpha = nx_s[keep], ny_s[keep], life[keep], alpha[keep]
                        tx_s, ty_s = -ny_s, nx_s
                        drift = -26.0 + 34.0 * life
                        cx, cy = mx + nx_s * drift, my + ny_s * drift
                        hw = 48.0 + 18.0 * life
                        hh = 30.0 + 10.0 * life
                        p00 = np.stack([cx - tx_s * hw + nx_s * hh, cy - ty_s * hw + ny_s * hh, zw_f], axis=-1)
                        p10 = np.stack([cx + tx_s * hw + nx_s * hh, cy + ty_s * hw + ny_s * hh, zw_f], axis=-1)
                        p11 = np.stack([cx + tx_s * hw - nx_s * hh, cy + ty_s * hw - ny_s * hh, zw_f], axis=-1)
                        p01 = np.stack([cx - tx_s * hw - nx_s * hh, cy - ty_s * hw - ny_s * hh, zw_f], axis=-1)
                        sv = np.ascontiguousarray(np.stack([p00, p10, p11, p00, p11, p01], axis=1).reshape(-1, 3), dtype=np.float32)
                        suv = np.ascontiguousarray(
                            np.tile(np.array([[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]], dtype=np.float32), (len(cx), 1)),
                            dtype=np.float32,
                        )
                        sc = np.empty((len(cx), 6, 4), dtype=np.float32)
                        sc[:, :, 0] = 0.90; sc[:, :, 1] = 0.94; sc[:, :, 2] = 1.0; sc[:, :, 3] = alpha[:, None]
                        sc = np.ascontiguousarray(sc.reshape(-1, 4), dtype=np.float32)
                        GL.glDisable(GL.GL_LIGHTING)
                        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                        GL.glBindTexture(GL.GL_TEXTURE_2D, stid)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, sv)
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, suv)
                        GL.glColorPointer(4, GL.GL_FLOAT, 0, sc)
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(sv))
                        GL.glEnable(GL.GL_LIGHTING)
            GL.glDisableClientState(GL.GL_COLOR_ARRAY)
            GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glDisable(GL.GL_TEXTURE_2D)
            GL.glDepthMask(GL.GL_TRUE)

    def _get_doodad_textured_model(self, did: str, variation: int = 0) -> Optional[MdxTexturedModel]:
        if self._asset_loader is None or not did:
            return None
        meta = self._doodad_meta_map.get(did)
        if not meta:
            meta = self._asset_loader.get_doodad_catalog().get(did, {})
        mpath = meta.get("file", "")
        if not mpath:
            return None
        rep_tex: Optional[Dict[int, str]] = None
        tid_s = meta.get("tex_id", "")
        tfile = meta.get("tex_file", "")
        if tid_s and tfile:
            try:
                rep_tex = {int(tid_s): tfile}
            except ValueError:
                rep_tex = None
        return self._asset_loader.load_mdx_textured(mpath, variation=max(0, int(variation)), replaceable_tex=rep_tex)

    def _ensure_doodad_xyz(self) -> np.ndarray:
        """批量预计算全部装饰物世界坐标 (N, 3) float32（用于 0.1ms 级视锥裁剪、拾取与框选）。"""
        n = len(self._doodads)
        if not self._doodad_xyz_dirty and self._doodad_xyz is not None and len(self._doodad_xyz) == n:
            return self._doodad_xyz
        if n == 0 or self._w3e is None:
            self._doodad_xyz = np.empty((0, 3), dtype=np.float32)
            self._doodad_xyz_dirty = False
            return self._doodad_xyz
        w3e = self._w3e
        xs = np.fromiter((float(d.x) for d in self._doodads), dtype=np.float32, count=n)
        ys = np.fromiter((float(d.y) for d in self._doodads), dtype=np.float32, count=n)
        dzs = np.fromiter((float(d.z) for d in self._doodads), dtype=np.float32, count=n)
        if self._Z_grid is not None and self._Z_grid.shape == (w3e.grid_h, w3e.grid_w):
            gxf = np.clip((xs - np.float32(w3e.center_x)) * np.float32(1.0 / 128.0), 0.0, float(w3e.grid_w - 1))
            gyf = np.clip((ys - np.float32(w3e.center_y)) * np.float32(1.0 / 128.0), 0.0, float(w3e.grid_h - 1))
            ix0 = np.floor(gxf).astype(np.int32)
            iy0 = np.floor(gyf).astype(np.int32)
            ix1 = np.minimum(ix0 + 1, w3e.grid_w - 1)
            iy1 = np.minimum(iy0 + 1, w3e.grid_h - 1)
            fx = gxf - ix0
            fy = gyf - iy0
            Z = self._Z_grid
            z00 = Z[iy0, ix0]
            z10 = Z[iy0, ix1]
            z01 = Z[iy1, ix0]
            z11 = Z[iy1, ix1]
            gzs = ((z00 * (1.0 - fx) + z10 * fx) * (1.0 - fy) + (z01 * (1.0 - fx) + z11 * fx) * fy).astype(np.float32)
        else:
            gzs = np.array(
                [self.sample_ground_z(*w3e.world_to_grid(float(d.x), float(d.y))) for d in self._doodads],
                dtype=np.float32,
            )
        use_custom_z = (np.abs(dzs - gzs) > 1.5) & ((np.abs(dzs) > 1e-3) | (np.abs(gzs) < 1.5))
        rzs = np.where(use_custom_z, dzs, gzs).astype(np.float32)
        xyz = np.empty((n, 3), dtype=np.float32)
        xyz[:, 0] = xs
        xyz[:, 1] = ys
        xyz[:, 2] = rzs
        self._doodad_xyz = xyz
        self._doodad_xyz_dirty = False
        return xyz

    @staticmethod
    def _fallback_box_mesh() -> Tuple[np.ndarray, np.ndarray]:
        r0, h0 = 28.0, 72.0
        verts: List[Tuple[float, float, float]] = []
        norms: List[Tuple[float, float, float]] = []
        for a0, a1 in ((0, 90), (90, 180), (180, 270), (270, 360)):
            c0, s0 = math.cos(math.radians(a0)) * r0, math.sin(math.radians(a0)) * r0
            c1, s1 = math.cos(math.radians(a1)) * r0, math.sin(math.radians(a1)) * r0
            nx, ny, nz = (c0 + c1) * 0.5, (s0 + s1) * 0.5, 0.2
            inv_l = 1.0 / max(1e-6, math.sqrt(nx * nx + ny * ny + nz * nz))
            n_t = (nx * inv_l, ny * inv_l, nz * inv_l)
            verts.extend([(c0, s0, 0.0), (c1, s1, 0.0), (c1, s1, h0), (c0, s0, 0.0), (c1, s1, h0), (c0, s0, h0)])
            norms.extend([n_t] * 6)
        return np.asarray(verts, dtype=np.float32), np.asarray(norms, dtype=np.float32)

    def _ensure_doodad_batches(self) -> None:
        """按 2048 世界单位空间分块 + (纹理/混合/无光照) 材质合批静态装饰物，支持局部单块增量重建与 GPU VBO 缓存。"""
        if not self._doodad_batch_dirty:
            return
        self._shadow_dirty = True
        dirty_chunks = self._doodad_dirty_chunks
        self._doodad_batch_dirty = False
        self._doodad_dirty_chunks = None

        if self._w3e is None or not self._doodads:
            self._release_all_doodad_vbos()
            self._sync_anim_timer()
            return

        full_rebuild = (dirty_chunks is None) or (not self._doodad_chunk_map)
        if full_rebuild:
            self._release_all_doodad_vbos()
        else:
            for ck in dirty_chunks:
                self._fx_chunks.pop(ck, None)
                old_entry = self._doodad_chunk_map.pop(ck, None)
                if old_entry is not None:
                    self._release_chunk_vbos(old_entry[1])

        xyz = self._ensure_doodad_xyz()
        hidden = self._hidden_scene_keys
        excluded = self._doodad_batch_excluded
        chunk_sz = 2048.0

        # 向量化计算每个装饰物所属分块坐标（11,733 个点仅需 ~0.15ms）
        cx_arr = np.floor(xyz[:, 0] * np.float32(1.0 / chunk_sz)).astype(np.int32)
        cy_arr = np.floor(xyz[:, 1] * np.float32(1.0 / chunk_sz)).astype(np.int32)

        chunk_groups: Dict[Tuple[int, int], Dict[Tuple[str, int], List[int]]] = {}
        chunk_bounds: Dict[Tuple[int, int], List[float]] = {}

        if full_rebuild:
            self._doodad_idx_chunk.clear()
            for idx, d in enumerate(self._doodads):
                ck = (int(cx_arr[idx]), int(cy_arr[idx]))
                self._doodad_idx_chunk[idx] = ck
                if idx in excluded:
                    continue
                if hidden:
                    dkey = f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}"
                    if dkey in hidden:
                        continue
                wx = float(xyz[idx, 0])
                wy = float(xyz[idx, 1])
                wz = float(xyz[idx, 2])
                tkey = (d.type_id, max(0, int(d.variation)))
                chunk_groups.setdefault(ck, {}).setdefault(tkey, []).append(idx)
                b = chunk_bounds.get(ck)
                if b is None:
                    chunk_bounds[ck] = [wx, wy, wz, wx, wy, wz]
                else:
                    if wx < b[0]: b[0] = wx
                    if wy < b[1]: b[1] = wy
                    if wz < b[2]: b[2] = wz
                    if wx > b[3]: b[3] = wx
                    if wy > b[4]: b[4] = wy
                    if wz > b[5]: b[5] = wz
        else:
            assert dirty_chunks is not None
            # 仅筛选落入 dirty_chunks 的索引（NumPy 布尔掩码极速过滤）
            in_dirty = np.zeros(len(self._doodads), dtype=bool)
            for dcx, dcy in dirty_chunks:
                in_dirty |= (cx_arr == dcx) & (cy_arr == dcy)
            cand_idxs = np.flatnonzero(in_dirty)
            for ci in cand_idxs:
                idx = int(ci)
                ck = (int(cx_arr[idx]), int(cy_arr[idx]))
                self._doodad_idx_chunk[idx] = ck
                if idx in excluded:
                    continue
                d = self._doodads[idx]
                if hidden:
                    dkey = f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}"
                    if dkey in hidden:
                        continue
                wx = float(xyz[idx, 0])
                wy = float(xyz[idx, 1])
                wz = float(xyz[idx, 2])
                tkey = (d.type_id, max(0, int(d.variation)))
                chunk_groups.setdefault(ck, {}).setdefault(tkey, []).append(idx)
                b = chunk_bounds.get(ck)
                if b is None:
                    chunk_bounds[ck] = [wx, wy, wz, wx, wy, wz]
                else:
                    if wx < b[0]: b[0] = wx
                    if wy < b[1]: b[1] = wy
                    if wz < b[2]: b[2] = wz
                    if wx > b[3]: b[3] = wx
                    if wy > b[4]: b[4] = wy
                    if wz > b[5]: b[5] = wz

        if chunk_groups:
            fb_v, fb_n = self._fallback_box_mesh()
            for ck, tmap in chunk_groups.items():
                mat_accum: Dict[tuple, Tuple[List[np.ndarray], ...]] = {}
                max_rad = 180.0
                for (did, var), idxs in tmap.items():
                    cached_pose = self._doodad_rest_pose_cache.get((did, var))
                    if cached_pose is None:
                        mdl = self._get_doodad_textured_model(did, var)
                        if mdl is not None and mdl.geoas:
                            rest, _ = mdl.evaluate_pose_ex(0.0, alternate=False)
                            posed = [(geo, v, n, alpha) for geo, v, n, alpha, _rgb in rest]
                        else:
                            posed = mdl.evaluate_pose(0.0, alternate=False) if mdl is not None else []
                        cached_pose = (mdl, posed)
                        self._doodad_rest_pose_cache[(did, var)] = cached_pose
                    mdl, posed_geos = cached_pose

                    if mdl and (mdl.lights or mdl.emitters2 or mdl.ribbons):
                        self._fx_chunks.setdefault(ck, []).extend(idxs)
                    meta = self._doodad_meta_map.get(did, {})
                    tint = np.asarray(_parse_doodad_vert_color(meta, var), np.float32)
                    k = len(idxs)
                    idx_arr = np.asarray(idxs, dtype=np.int32)
                    positions = xyz[idx_arr]
                    angles = np.fromiter((math.radians(self._doodads[i].angle_deg) for i in idxs),
                                         dtype=np.float32, count=k)
                    rotation = self._model_rotations(positions[:, 0], positions[:, 1], angles, meta)
                    scales = np.array([(self._doodads[i].scale_x or 1, self._doodads[i].scale_y or 1,
                                        self._doodads[i].scale_z or 1) for i in idxs], np.float32)
                    np.clip(scales, 0.2, 4.0, out=scales)
                    if mdl is not None:
                        max_rad = max(max_rad, float(mdl.radius) * float(scales.max()) + 80.0)

                    # Only missing assets get a box. FX-only models intentionally have no mesh.
                    entries = posed_geos if mdl else [(None, fb_v, fb_n, 1.0)]
                    for geo, v_arr, n_arr, g_alpha in entries:
                        nv = len(v_arr)
                        if not nv:
                            continue
                        rot_t = rotation.transpose(0, 2, 1)
                        verts = (v_arr * scales[:, None, :]) @ rot_t
                        verts += positions[:, None, :]
                        norms = (n_arr / scales[:, None, :]) @ rot_t
                        norms /= np.maximum(np.linalg.norm(norms, axis=2, keepdims=True), 1e-6)
                        if geo is not None and mdl is not None:
                            ga = mdl.geoas.get(geo.geoset_id)
                            color = tint * np.asarray(ga.default_color, np.float32) if ga else tint
                            layers = list(self._mdx_layers(mdl, geo, "#FFFFFF", 0.0, False))
                        else:
                            color = tint
                            fallback = _MdxLayerState(0, False, True, False, False)
                            layers = [(0, fallback, (0.45, 0.62, 0.38), 1.0, None)]
                        # Only merge matching material sequences, keeping LAYS order within each.
                        transparent = self._mdx_translucent(g_alpha, layers)
                        material = tuple((state, tid, round(float(g_alpha * alpha), 2))
                                         for tid, state, _, alpha, _ in layers)
                        for index, (tid, state, rgb, alpha, uv) in enumerate(layers):
                            if material[index][2] <= 0:
                                continue
                            key = (transparent, material, index)
                            bucket = mat_accum.setdefault(key, ([], [], [], []))
                            bucket[0].append(verts.reshape(-1, 3))
                            bucket[1].append(norms.reshape(-1, 3))
                            if tid:
                                bucket[2].append(np.tile(uv, (k, 1)))
                            layer_rgb = color * np.asarray(rgb, np.float32)
                            if state.mode == 3:
                                layer_rgb *= g_alpha * alpha
                            bucket[3].append(np.broadcast_to(layer_rgb, (k * nv, 3)))

                batches: List[List] = []
                for (transparent, material, index), (v_l, n_l, uv_l, c_l) in sorted(mat_accum.items()):
                    state, tid, opacity = material[index]
                    if state.mode == 3:
                        opacity = 1.0  # Already premultiplied into the RGB array.
                    va = v_l[0] if len(v_l) == 1 else np.concatenate(v_l)
                    na = n_l[0] if len(n_l) == 1 else np.concatenate(n_l)
                    uva = np.concatenate(uv_l) if uv_l else None
                    ca = np.concatenate(c_l)
                    # Preserve slots 4..7 for the existing VBO lifecycle.
                    batches.append([tid, state, transparent, opacity, va, na, uva, None, ca])

                if batches:
                    b = chunk_bounds[ck]
                    x0, y0, z0 = b[0] - max_rad, b[1] - max_rad, b[2] - 60.0
                    x1, y1, z1 = b[3] + max_rad, b[4] + max_rad, b[5] + max_rad + 220.0
                    c8 = np.array(
                        [
                            [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
                            [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
                        ],
                        dtype=np.float32,
                    )
                    self._doodad_chunk_map[ck] = (c8, batches)

        self._fx_doodad_idxs = [i for indices in self._fx_chunks.values() for i in indices]
        self._fx_indices = np.asarray(self._fx_doodad_idxs, np.intp)
        light_models = {key for key, (model, _) in self._doodad_rest_pose_cache.items()
                        if model and any(light.light_type == 0 for light in model.lights)}
        self._fx_light_mask = np.array([
            (self._doodads[i].type_id, max(0, self._doodads[i].variation)) in light_models
            for i in self._fx_doodad_idxs
        ], dtype=bool)
        self._sync_anim_timer()
        self._doodad_chunks = list(self._doodad_chunk_map.values())
        if self._doodad_chunks:
            self._doodad_chunk_corners = np.concatenate([c[0] for c in self._doodad_chunks], axis=0)
        else:
            self._doodad_chunk_corners = None

    def _begin_mdx(self):
        shader = self._shadow_pass if self._casting else self._mdx
        if not self._casting and not (self._rt_mdx_lit_enabled and shader.program
                                     and self._diablo4_lookdev_state.get("v2_preview")):
            return None
        try:
            GL.glUseProgram(shader.program)
            self._mdx_last_material = None
            if not self._casting and self._mdx_light_state != (self._drawing_units, self._hdr_output):
                self._upload_d4_lights(shader.u)
                self._mdx_light_state = self._drawing_units, self._hdr_output
            return shader.u
        except Exception:
            GL.glUseProgram(0)
            if self._casting:
                raise
            shader.disable()
            return None

    def _mdx_material(self, u, state, tid, opacity=1., fade=1.):
        if u is None:
            return
        cutoff = (.75 if state.layer_idx else .5)*fade if state.mode == 1 else -.01
        material = (cutoff, bool(tid), opacity, state.unlit, state.mode, state.unfogged, state.sphere_env)
        if self._mdx_last_material == material:
            return
        self._mdx_last_material = material
        GL.glUniform1f(u["u_alpha_cutoff"], cutoff)
        GL.glUniform1f(u["u_has_tex"], float(bool(tid)))
        if not self._casting:
            GL.glUniform1f(u["u_opacity"], opacity)
            if "u_blend_mode" in u and u["u_blend_mode"] >= 0:
                GL.glUniform1f(u["u_blend_mode"], float(state.mode))
            GL.glUniform1f(u["u_unshaded"], float(state.unlit or state.mode in (3, 4, 5, 6)))
            GL.glUniform1f(u["u_emission"], float(state.mode in (3,4)))
            GL.glUniform1f(u["u_unfogged"], float(state.unfogged or state.mode in (5, 6)))
            GL.glUniform1f(u["u_sphere_env"], float(state.sphere_env))

    def _draw_visible_chunks(self, vis_idxs: np.ndarray) -> None:
        uniforms = self._begin_mdx()
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        if not self._casting:
            GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
            GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        last_textured = False
        last_state = None
        last_tid = -1
        last_alpha = 1.0
        visible = [self._doodad_chunks[int(i)][1] for i in vis_idxs]
        for transparent in (False, True):
            for batches in visible:
                for batch in batches:
                    tid, state, translucent, alpha, va, na, uva, info, ca = batch
                    if self._casting and (state.mode > 1 or state.no_depth_set or alpha < .99):
                        continue
                    if translucent != transparent:
                        continue
                    if (state, alpha) != last_state:
                        if self._casting:
                            (GL.glDisable if state.two_sided else GL.glEnable)(GL.GL_CULL_FACE)
                        else:
                            self._apply_mdx_layer_state(*state, eff_alpha=alpha)
                        last_state = (state, alpha)
                    if self._vbo_supported and info is None:
                        vid, offsets = self._upload_vbo_arrays(va, na, uva, ca)
                        if vid:
                            info = (vid, len(va), offsets[1], offsets[2], offsets[3])
                            batch[7] = info
                            batch[4] = batch[5] = batch[6] = batch[8] = None
                    # RGB color arrays supply alpha=1. Modulate only texture alpha by GEOA.
                    if uniforms is None and alpha != last_alpha:
                        if alpha < 1:
                            GL.glTexEnvi(GL.GL_TEXTURE_ENV, GL.GL_TEXTURE_ENV_MODE, GL.GL_COMBINE)
                            GL.glTexEnvi(GL.GL_TEXTURE_ENV, GL.GL_COMBINE_ALPHA, GL.GL_MODULATE)
                            GL.glTexEnvi(GL.GL_TEXTURE_ENV, GL.GL_SOURCE1_ALPHA, GL.GL_CONSTANT)
                            GL.glTexEnvfv(GL.GL_TEXTURE_ENV, GL.GL_TEXTURE_ENV_COLOR, (1, 1, 1, alpha))
                        else:
                            GL.glTexEnvi(GL.GL_TEXTURE_ENV, GL.GL_TEXTURE_ENV_MODE, GL.GL_MODULATE)
                        last_alpha = alpha
                    if not tid and alpha < 1:
                        tid = self._unit_gl_tex_cache.get("white")
                        if not tid:
                            tid = self._cache_rgba_texture("white", Image.new("RGBA", (1, 1), "white"))
                    if tid != last_tid:
                        (GL.glEnable if tid else GL.glDisable)(GL.GL_TEXTURE_2D)
                        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                        last_tid = tid
                    self._mdx_material(uniforms, state, tid, alpha)
                    textured = bool(batch[0])
                    if info is not None:
                        vid, count, n_off, uv_off, c_off = info
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vid)
                        va, na, ca = ctypes.c_void_p(0), ctypes.c_void_p(n_off), ctypes.c_void_p(c_off)
                        uva = ctypes.c_void_p(uv_off) if textured else None
                    else:
                        if self._vbo_supported:
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                        count = len(va)
                    if textured != last_textured:
                        (GL.glEnableClientState if textured else GL.glDisableClientState)(GL.GL_TEXTURE_COORD_ARRAY)
                        last_textured = textured
                    if textured:
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uva)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, va)
                    if not self._casting:
                        GL.glNormalPointer(GL.GL_FLOAT, 0, na)
                        GL.glColorPointer(3, GL.GL_FLOAT, 0, ca)
                    GL.glDrawArrays(GL.GL_TRIANGLES, 0, count)

    def _draw_doodads_gl(self) -> None:
        if self._w3e is None:
            return
        has_ghost = (
            self._tool == "place_doodad"
            and self._doodad_place_mode == "single"
            and self._hover_grid is not None
            and 0.0 <= self._hover_grid[0] <= self._w3e.grid_w - 1
            and 0.0 <= self._hover_grid[1] <= self._w3e.grid_h - 1
        )
        if not self._doodads and not has_ghost:
            return
        vw, vh = max(1, self.width()), max(1, self.height())
        GL.glEnable(GL.GL_LIGHTING)
        amb, diff = self._current_unit_lighting()
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, amb)
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, diff)

        # 1. 高速绘制所有静态装饰物分块（空间视锥裁剪 + 材质合批 + GPU VBO 零拷贝驻留显存）
        self._ensure_doodad_batches()
        if self._doodad_chunks and self._doodad_chunk_corners is not None:
            sx, sy, cz = self._project_world_batch(self._doodad_chunk_corners)
            num_c = len(self._doodad_chunks)
            sx8 = sx.reshape(num_c, 8)
            sy8 = sy.reshape(num_c, 8)
            cz8 = cz.reshape(num_c, 8)
            in_front = np.any(cz8 > 25.0, axis=1)
            straddle = np.any(cz8 <= 25.0, axis=1)
            pad = 240.0
            in_rect = (
                (sx8.max(axis=1) >= -pad)
                & (sx8.min(axis=1) <= vw + pad)
                & (sy8.max(axis=1) >= -pad)
                & (sy8.min(axis=1) <= vh + pad)
            )
            vis_mask = in_front & (straddle | in_rect)
            vis_idxs = np.flatnonzero(vis_mask)

            if len(vis_idxs):
                try:
                    self._draw_visible_chunks(vis_idxs)
                finally:
                    GL.glTexEnvi(GL.GL_TEXTURE_ENV, GL.GL_TEXTURE_ENV_MODE, GL.GL_MODULATE)
                    GL.glUseProgram(0)
                    self._reset_mdx_state()
        anim_time_ms = self._frame_ms
        pose_cache = self._frame_poses
        if self._doodad_batch_excluded:
            for idx in sorted(self._doodad_batch_excluded):
                if not (0 <= idx < len(self._doodads)):
                    continue
                d = self._doodads[idx]
                if self._hidden_scene_keys:
                    dkey = f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}"
                    if dkey in self._hidden_scene_keys:
                        continue
                self._draw_single_doodad_gl(d, idx, anim_time_ms, is_sel=not self._casting, ghost_alpha=1.0, pose_cache=pose_cache)
        if self._casting:
            return

        # 2b. 仅点选/框选（未拖拽）的装饰物保留在静态 VBO 中，直接零开销叠加绿色选中光圈/高亮标记
        static_sel = (
            self._selected_doodad_idxs - self._doodad_batch_excluded
            if self._doodad_batch_excluded
            else self._selected_doodad_idxs
        )
        if static_sel:
            xyz = self._ensure_doodad_xyz()
            valid_sel = [i for i in static_sel if 0 <= i < len(xyz)]
            if valid_sel:
                GL.glDisable(GL.GL_LIGHTING)
                GL.glEnable(GL.GL_BLEND)
                GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                if len(valid_sel) <= 200:
                    GL.glLineWidth(2.4)
                    GL.glColor4f(0.20, 0.92, 0.56, 1.0)
                    for idx in valid_sel:
                        d = self._doodads[idx]
                        if self._hidden_scene_keys:
                            dkey = f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}"
                            if dkey in self._hidden_scene_keys:
                                continue
                        sx_d = max(0.2, min(4.0, float(d.scale_x or 1.0)))
                        sy_d = max(0.2, min(4.0, float(d.scale_y or 1.0)))
                        cached = self._doodad_rest_pose_cache.get((d.type_id, max(0, int(d.variation))))
                        mdl = cached[0] if cached is not None else None
                        rad = (float(mdl.radius) if mdl is not None else 42.0) * max(sx_d, sy_d) * 1.1
                        wx_d, wy_d, wz_d = float(xyz[idx, 0]), float(xyz[idx, 1]), float(xyz[idx, 2]) + 3.0
                        GL.glPushMatrix()
                        GL.glTranslatef(wx_d, wy_d, wz_d)
                        GL.glBegin(GL.GL_LINE_LOOP)
                        for s in range(24):
                            a = 2.0 * math.pi * s / 24
                            GL.glVertex3f(math.cos(a) * rad, math.sin(a) * rad, 0.0)
                        GL.glEnd()
                        GL.glPopMatrix()
                else:
                    sel_arr = np.asarray(valid_sel, dtype=np.int32)
                    GL.glPointSize(7.0)
                    GL.glColor4f(0.20, 0.92, 0.56, 1.0)
                    pts_sel = xyz[sel_arr].copy()
                    pts_sel[:, 2] += 18.0
                    GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, pts_sel)
                    GL.glDrawArrays(GL.GL_POINTS, 0, len(pts_sel))
                    GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
                GL.glEnable(GL.GL_LIGHTING)

        # 3. 摆放虚影预览
        if has_ghost and self._hover_grid is not None:
            if anim_time_ms == 0.0:
                anim_time_ms = (time.perf_counter() - self._anim_t0) * 1000.0
            gx, gy = self._hover_grid
            wx, wy = self._w3e.grid_to_world(gx, gy)
            p_did, p_var, p_ang, p_sc = self._place_doodad_preview
            ghost_d = PlacedDoodad(
                type_id=p_did, variation=p_var, x=wx, y=wy, z=0.0,
                angle_deg=p_ang, scale_x=p_sc, scale_y=p_sc, scale_z=p_sc, creation_id=0,
            )
            self._draw_single_doodad_gl(ghost_d, -1, anim_time_ms, is_sel=False, ghost_alpha=0.55, pose_cache=pose_cache)

    def _draw_posed_model(self, mdl, rotation, ms, bucket, use_alt, owner, tint, ghost_alpha, pose_cache):
        is_ghost = ghost_alpha < 0.99
        # Reuse identical poses for depth, classic, and modern passes within one frame.
        billboard = any(n.flags & 0x78 for n in mdl.nodes.values())
        key = (id(mdl), use_alt, bucket, rotation.tobytes() if billboard else None)
        posed = pose_cache.get(key) if pose_cache is not None else None
        if posed is None:
            _, fwd, right, up = self.cam.basis()
            if billboard:
                fwd, right, up = (rotation.T @ v for v in (fwd, right, up))
            posed, _ = mdl.evaluate_pose_ex(ms + bucket * 165.0, alternate=use_alt,
                                            cam_forward=fwd, cam_right=right, cam_up=up)
            if pose_cache is not None:
                pose_cache[key] = posed
        passes = ([], [])
        for geo, verts, norms, opacity, geo_rgb in posed:
            geo_layers = []
            layers = self._mdx_layers(mdl, geo, owner, ms + bucket * 165.0, use_alt)
            for tid, state, rgb, alpha, uv in layers:
                color = tuple(a*b*c for a, b, c in zip(tint, geo_rgb, rgb))
                geo_layers.append((tid, state, color, opacity * alpha, uv))
            if geo_layers:
                transparent = self._mdx_translucent(opacity, geo_layers)
                passes[int(transparent)].append((verts, norms, geo_layers))

        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        GL.glEnable(GL.GL_NORMALIZE)
        try:
            uniforms = self._begin_mdx()
            # Repeat only solid surfaces for the ghost depth prepass, honoring cutout textures.
            for depth_only, entries in ((True, passes[0] if is_ghost else ()),
                                        (False, passes[0]), (False, passes[1])):
                if not entries:
                    continue
                if depth_only:
                    GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE)
                else:
                    GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_FALSE)
                fade = 1.0 if depth_only else ghost_alpha
                for verts, norms, geo_layers in entries:
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts)
                    GL.glNormalPointer(GL.GL_FLOAT, 0, norms)
                    for tid, state, color, opacity, uv in geo_layers:
                        if depth_only and state.mode > 1:
                            continue
                        alpha = opacity * fade
                        if self._casting and (state.mode > 1 or state.no_depth_set or alpha < .99):
                            continue
                        self._mdx_material(uniforms, state, tid, fade=fade)
                        self._apply_mdx_layer_state(*state, ghost_alpha=fade, eff_alpha=alpha)
                        if tid:
                            GL.glEnable(GL.GL_TEXTURE_2D)
                            GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv)
                        else:
                            GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                            GL.glDisable(GL.GL_TEXTURE_2D)
                        if state.mode == 3:
                            r, g, b = color
                            GL.glColor4f(r * alpha, g * alpha, b * alpha, 1.0)
                        else:
                            GL.glColor4f(*color, alpha)
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(verts))
        finally:
            GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_FALSE)
            GL.glUseProgram(0)
            GL.glDisable(GL.GL_NORMALIZE)
            self._reset_mdx_state()

    def _rotate_object_gl(self, obj, meta) -> np.ndarray:
        rotation = self._object_rotation(obj, meta)
        matrix = np.eye(4, dtype=np.float32)
        matrix[:3, :3] = rotation.T
        GL.glMultMatrixf(matrix)
        return rotation

    def _draw_single_doodad_gl(
        self,
        d: PlacedDoodad,
        idx: int,
        anim_time_ms: float,
        is_sel: bool = False,
        ghost_alpha: float = 1.0,
        pose_cache: Optional[Dict[Tuple[int, bool, int], List]] = None,
    ) -> None:
        assert self._w3e is not None
        is_ghost = ghost_alpha < 0.99
        gx, gy = self._w3e.world_to_grid(d.x, d.y)
        gz = self.sample_ground_z(gx, gy)
        rz = float(d.z) if (not is_ghost and abs(float(d.z) - gz) > 1.5 and (abs(float(d.z)) > 1e-3 or abs(gz) < 1.5)) else gz
        sx = max(0.2, min(4.0, float(d.scale_x or 1.0)))
        sy = max(0.2, min(4.0, float(d.scale_y or 1.0)))
        sz = max(0.2, min(4.0, float(d.scale_z or 1.0)))
        mdl = self._get_doodad_textured_model(d.type_id, d.variation)
        rad = (mdl.radius * max(sx, sy)) if mdl is not None else 42.0 * max(sx, sy)

        if is_sel or is_ghost:
            GL.glDisable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glPushMatrix()
            GL.glTranslatef(d.x, d.y, gz + 3.0)
            GL.glLineWidth(2.4)
            GL.glColor4f(0.98, 0.84, 0.16, 0.92) if is_ghost else GL.glColor4f(0.20, 0.92, 0.56, 1.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for s in range(28):
                a = 2.0 * math.pi * s / 28
                GL.glVertex3f(math.cos(a) * rad * 1.1, math.sin(a) * rad * 1.1, 0.0)
            GL.glEnd()
            GL.glPopMatrix()
            GL.glEnable(GL.GL_LIGHTING)

        GL.glPushMatrix()
        GL.glTranslatef(d.x, d.y, rz)
        meta = self._doodad_meta_map.get(d.type_id, {})
        rotation = self._rotate_object_gl(d, meta)
        GL.glScalef(sx, sy, sz)
        if mdl is not None:
            bucket = 0 if is_ghost else ((d.creation_id or (idx + 1)) % 8)
            self._draw_posed_model(mdl, rotation, anim_time_ms, bucket, False, "#FFFFFF",
                                   _parse_doodad_vert_color(meta, d.variation), ghost_alpha, pose_cache)
        else:
            GL.glColor4f(0.28, 0.68, 0.36, ghost_alpha)
            r0, h0 = 28.0, 72.0
            GL.glBegin(GL.GL_QUADS)
            for a0, a1 in ((0, 90), (90, 180), (180, 270), (270, 360)):
                c0, s0 = math.cos(math.radians(a0)) * r0, math.sin(math.radians(a0)) * r0
                c1, s1 = math.cos(math.radians(a1)) * r0, math.sin(math.radians(a1)) * r0
                GL.glNormal3f((c0 + c1) * 0.5, (s0 + s1) * 0.5, 0.2)
                GL.glVertex3f(c0, s0, 0); GL.glVertex3f(c1, s1, 0)
                GL.glVertex3f(c1, s1, h0); GL.glVertex3f(c0, s0, h0)
            GL.glEnd()
        GL.glPopMatrix()

    def _collect_visible_units(self) -> List[Tuple[int, PlacedUnit, float]]:
        if self._w3e is None or not self._units:
            return []
        vw, vh = self.width(), self.height()
        candidates = []
        positions = np.empty((len(self._units), 3), dtype=np.float32)
        for idx, u in enumerate(self._units):
            if self._hidden_scene_keys and f"unit:{u.creation_id if u.creation_id > 0 else idx + 1}" in self._hidden_scene_keys:
                continue
            gz = self.sample_ground_z(*self._w3e.world_to_grid(u.x, u.y))
            z = u.z if abs(u.z - gz) > 1.5 and abs(u.z) > 1e-3 else gz
            positions[len(candidates)] = (u.x, u.y, z + 40)
            candidates.append((idx, u, z))
        sx, sy, depth = self._project_world_batch(positions[:len(candidates)])
        inside = ((depth > 25.0) & (sx >= -220) & (sx <= vw + 220)
                  & (sy >= -220) & (sy <= vh + 220))
        return [candidates[i] for i in np.flatnonzero(inside)]

    def _visible_fx_sources(self):
        if self._fx_doodad_idxs:
            xyz = self._ensure_doodad_xyz()
            ids = self._fx_indices
            pos = xyz[ids]
            sx, sy, depth = self._project_world_batch(pos)
            dist2 = (pos[:, 0] - self.cam.target_x)**2 + (pos[:, 1] - self.cam.target_y)**2
            inside = ((depth > 16) & (sx >= -120) & (sx <= self.width()+120)
                      & (sy >= -120) & (sy <= self.height()+120) & (dist2 <= 5000**2))
            # Bound node animation work before evaluating rigs in FX-heavy maps.
            candidates = np.flatnonzero(inside)
            if len(candidates) > 48:
                nearest = candidates[np.argsort(dist2[candidates])[:48]]
                lamps = np.flatnonzero(inside & self._fx_light_mask)
                candidates = np.union1d(nearest, lamps[np.argsort(dist2[lamps])[:16]])
            for idx in ids[candidates]:
                d = self._doodads[idx]
                mdl = self._doodad_rest_pose_cache[d.type_id, max(0, d.variation)][0]
                if mdl:
                    scale = (d.scale_x, d.scale_y, d.scale_z)
                    yield idx, d, xyz[idx], mdl, self._doodad_meta_map.get(d.type_id, {}), scale, False
        props = self._asset_loader.get_unit_anim_props() if self._asset_loader and self._visible_units else {}
        for idx, u, z in self._visible_units or ():
            if u.type_id == "sloc":
                continue
            meta = self._unit_meta_map.get(u.type_id, {})
            mdl = self._get_unit_textured_model(meta.get("file", ""))
            if mdl and (mdl.lights or mdl.emitters2 or mdl.ribbons):
                yield idx, u, (u.x, u.y, z), mdl, meta, self._unit_scale(u, meta), self._unit_alternate(u, meta, props)

    @staticmethod
    def _track_scalar(track, timing, value):
        if track is None:
            return value
        return float(_eval_mdx_track(track, *timing, np.array([value]))[0])

    def _setup_dynamic_point_lights(self) -> None:
        self._frame_emitters.clear()
        lights = []
        now = (time.perf_counter() - self._anim_t0) * 1000.0
        cx, cy = self.cam.target_x, self.cam.target_y
        for idx, obj, pos, mdl, meta, scale, alt in self._visible_fx_sources():
            seed = int(obj.creation_id or (idx + 1))
            timing = mdl._timing(now + (seed % 8)*165, alt)
            world = _world_matrices(mdl.nodes, mdl.node_order or list(mdl.nodes), timing)
            rotation = self._object_rotation(obj, meta) * np.asarray(scale, np.float32)
            for effect in (*mdl.lights, *mdl.emitters2, *mdl.ribbons):
                node = mdl.nodes.get(effect.node_id)
                matrix = world.get(effect.node_id)
                origin, axes = np.asarray(pos, np.float32), rotation
                if matrix is not None and node is not None:
                    axes = rotation @ matrix[:3, :3]
                    origin = origin + axes @ node.pivot + rotation @ matrix[:3, 3]
                distance = (float(origin[0])-cx)**2 + (float(origin[1])-cy)**2
                if hasattr(effect, "light_type"):
                    if effect.light_type != 0:
                        continue
                    power = self._track_scalar(effect.klai, timing, effect.intensity)
                    power *= self._track_scalar(effect.klav, timing, 1.0)
                    if power > 0:
                        rgb = effect.color_rgb
                        if effect.klac:
                            rgb = _eval_mdx_track(effect.klac, *timing, np.array(rgb[::-1]))[::-1]
                        eff_power = min(0.75, 0.55 * (power / (1.0 + 0.35 * power)))
                        color = (*[min(0.75, max(0.0, v * eff_power)) for v in rgb], 1.0)
                        lights.append((distance, origin, color, effect.atten_end))
                else:
                    self._frame_emitters.append((distance, origin, axes, seed, effect, timing))
        self._frame_emitters.sort(key=lambda entry: entry[0])
        del self._frame_emitters[48:]
        lights.sort(key=lambda entry: entry[0])
        for i, (_, origin, color, radius) in enumerate(lights[:4]):
            slot = GL.GL_LIGHT1 + i
            GL.glLightfv(slot, GL.GL_POSITION, (*origin, 1.0))
            GL.glLightfv(slot, GL.GL_AMBIENT, (0.0, 0.0, 0.0, 1.0))
            GL.glLightfv(slot, GL.GL_DIFFUSE, color)
            GL.glLightfv(slot, GL.GL_SPECULAR, (0.0, 0.0, 0.0, 1.0))
            GL.glLightf(slot, GL.GL_CONSTANT_ATTENUATION, 1.0)
            GL.glLightf(slot, GL.GL_LINEAR_ATTENUATION, 0.0)
            GL.glLightf(slot, GL.GL_QUADRATIC_ATTENUATION, 15.0 / max(32.0, radius)**2)
            GL.glEnable(slot)

    def _disable_dynamic_point_lights(self) -> None:
        for slot in (GL.GL_LIGHT1, GL.GL_LIGHT2, GL.GL_LIGHT3, GL.GL_LIGHT4):
            GL.glDisable(slot)

    @staticmethod
    def _life_values(age, colors, alphas, scales):
        stages = np.empty((3, 5), np.float32)
        stages[:, :3], stages[:, 3], stages[:, 4] = colors, alphas, scales
        i = (age >= 0.5).astype(np.intp)
        t = (2 * age - i)[:, None]
        return (stages[i] + t * (stages[i+1] - stages[i])).astype(np.float32)

    def _draw_billboards(self, centers, right, up, rgba, tid, mode, region=None, uv=None, *, weather=False):
        # All slots of an emitter share a single draw. Clip corners too, including long streaks.
        verts = self._billboard_vertices[:len(centers)]
        verts[:, 0], verts[:, 1] = centers-right-up, centers+right-up
        verts[:, 2], verts[:, 3] = centers+right+up, centers-right+up
        if region is not None:
            np.clip(verts[:, :, 0], region.left, region.right, out=verts[:, :, 0])
            np.clip(verts[:, :, 1], region.bottom, region.top, out=verts[:, :, 1])
        colors = self._billboard_colors[:len(centers)]
        colors[:] = np.asarray(rgba, np.float32)[:, None, :]
        # Apply gain after texture modulation to avoid fixed-function vertex clamping.
        hdr = not weather and self._hdr_output and mode in (2, 3, 4)
        if hdr and self._sprite_program is None:
            self._sprite_program, self._sprite_uniforms = self._compile_d4_shader(
                _HDR_SPRITE_VERTEX, _HDR_SPRITE_FRAGMENT, ("u_sprite", "u_textured", "u_gain"))
        program = self._sprite_program if hdr else 0
        if mode == 3:
            opacity = colors[..., 3:4]
            colors[..., :3] *= np.sqrt(np.maximum(opacity, 0)) if program else opacity
            colors[..., 3] = 1.0
        self._apply_mdx_layer_state(mode, True, True, no_depth_set=True, unfogged=not weather)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        # Keep client arrays alive through glDrawArrays.
        verts_arr = verts.reshape(-1, 3)
        cols_arr = colors.reshape(-1, 4)
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts_arr)
        GL.glColorPointer(4, GL.GL_FLOAT, 0, cols_arr)
        if tid:
            GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            coords = self._billboard_uv[:len(centers)*4] if uv is None else uv
            coords_arr = np.ascontiguousarray(coords, np.float32).reshape(-1, 2)
            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, coords_arr)
        else:
            GL.glDisable(GL.GL_TEXTURE_2D)
            GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
        if not program:
            GL.glDrawArrays(GL.GL_QUADS, 0, len(centers)*4)
            return
        GL.glUseProgram(program)
        try:
            u = self._sprite_uniforms
            GL.glUniform1i(u["u_sprite"], 0)
            GL.glUniform1f(u["u_textured"], float(bool(tid)))
            GL.glUniform1f(u["u_gain"], 2.4 if mode in (3, 4) else 1.0)
            GL.glDrawArrays(GL.GL_QUADS, 0, len(centers)*4)
        finally:
            GL.glUseProgram(0)

    def _particle_profile(self, fx) -> Tuple[np.ndarray, np.ndarray]:
        # Reuse launch velocities and the color/scale curve across instances and frames.
        key = id(fx)
        if key not in self._particle_profiles:
            slots = self._particle_slots
            theta = slots[:, 1] * math.tau
            phi = slots[:, 2] * math.radians(fx.latitude)
            speed = fx.speed * (1 + (2*slots[:, 3]-1) * fx.variation)
            radial = speed * np.sin(phi)
            velocity = np.column_stack((radial*np.cos(theta), radial*np.sin(theta), speed*np.cos(phi)))
            profile = self._life_values(np.linspace(0, 1, 257, dtype=np.float32),
                                        fx.segment_colors, fx.segment_alphas, fx.segment_scales)
            self._particle_profiles[key] = velocity, profile
        return self._particle_profiles[key]

    def _draw_mdx_fx_gl(self) -> None:
        if not self._frame_emitters:
            return
        now = time.perf_counter() - self._anim_t0
        _, _, right, up = self.cam.basis()
        for _, origin, axes, seed, fx, timing in self._frame_emitters:
            size = float(np.linalg.norm(axes[:, 0]))
            life = max(0.01, fx.lifespan)
            start = (seed * 37 + fx.node_id * 13) % 960
            tid = self._get_unit_gl_tex(fx.tex_path) if fx.tex_path else 0
            if hasattr(fx, "height_above"):
                # Short trailing strip in the emitter frame, pulsing over the ribbon lifetime.
                axis = axes[:, 2]
                half = 0.5 * (fx.height_above + fx.height_below)
                tail = axes[:, 0] * min(80.0, 35.0*life)
                center = origin + axis * (fx.height_above - half) - tail
                alpha = fx.alpha * (0.5 + 0.12*math.sin(now * math.tau/life + seed))
                self._draw_billboards(center[None], tail, axis*half, [[*fx.color_rgb, alpha]],
                                      tid, fx.filter_mode if fx.filter_mode >= 2 else 3)
                continue
            rate = self._track_scalar(fx.kp2e, timing, fx.emission_rate)
            visibility = self._track_scalar(fx.kp2v, timing, 1.0)
            if rate <= 0 or visibility <= 0:
                continue
            count = min(64, max(1, math.ceil(rate * life)))
            slots = self._particle_slots[start:start+count]
            age = (slots[:, 0] + now/life) % 1.0
            dt = age * life
            velocity, profile = self._particle_profile(fx)
            local = self._particle_positions[:count]
            np.multiply(velocity[start:start+count], dt[:, None], out=local)
            local[:, 0] += (slots[:, 4] - 0.5) * fx.width
            local[:, 1] += (slots[:, 5] - 0.5) * fx.length
            local[:, 2] -= 0.5 * fx.gravity * dt * dt
            centers = self._particle_centers[:count]
            np.matmul(local, axes.T, out=centers)
            centers += origin
            values = self._particle_values[:count]
            np.take(profile, (age*256).astype(np.intp), axis=0, out=values)
            values[:, 3] *= visibility
            radius = values[:, 4:5] * (0.5 * size)
            rows, cols = max(1, fx.rows), max(1, fx.cols)
            uv = None
            if rows*cols > 1:
                frame = (age * (rows*cols)).astype(int)
                cell = np.column_stack((frame % cols, frame // cols))
                uv = (self._quad_uv + cell[:, None, :]) / (cols, rows)
            # PRE2 additive sprites retain their texture alpha (SRC_ALPHA, ONE).
            mode = {0: 2, 1: 4, 2: 5, 3: 6, 4: 1}.get(fx.filter_mode, 2)
            self._draw_billboards(centers, right*radius, up*radius, values[:, :4], tid, mode, uv=uv)

    def _clear_d4_glb_cache(self):
        # Base color textures share the unit texture cache's lifetime.
        for batches in self._d4_glb_cache.values():
            for vid, *_ in batches:
                self._queue_vbo_delete(vid)
        self._d4_glb_cache.clear()

    def _d4_glb_batches(self, entry):
        if entry in self._d4_glb_cache:
            return self._d4_glb_cache[entry]
        batches = []
        path = self._d4_glb_overrides.root / entry.glb.replace("\\", "/")
        try:
            parts = load_glb_preview_submeshes(path, entry, pbr=True)
            for i, (vertices, normals, uv, rgba, normal, mr, factors) in enumerate(parts):
                textures = tuple(self._cache_rgba_texture(f"glb:{entry.match}:{i}:{j}", Image.fromarray(data))
                                 for j, data in enumerate((rgba, normal, mr)))
                if not all(textures):
                    raise RuntimeError("GLB texture upload failed")
                vid, offsets = self._upload_vbo_arrays(vertices, normals, uv)
                if not vid:
                    raise RuntimeError("GLB vertex upload failed")
                batches.append((vid, textures, len(vertices), offsets, factors))
        except Exception:
            logging.warning("GLB preview failed for %s, using MDX", path, exc_info=True)
            for vid, *_ in batches:
                self._queue_vbo_delete(vid)
            batches.clear()
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        # Remember failures until the next scene or asset reload.
        self._d4_glb_cache[entry] = batches
        return batches

    def _draw_d4_glb(self, model_path, seconds, alpha):
        store = self._d4_glb_overrides
        if self._classic or not store or not self._vbo_supported:
            return False
        entry = store.match_model_path(model_path)
        if entry is None:
            return False
        batches = self._d4_glb_batches(entry)
        if not batches:
            return False
        GL.glPushMatrix()
        GL.glPushAttrib(GL.GL_ENABLE_BIT | GL.GL_CURRENT_BIT | GL.GL_TEXTURE_BIT)
        try:
            GL.glTranslatef(0, 0, entry.bob_amp * math.sin(seconds))
            GL.glRotatef((entry.idle_spin_dps * seconds) % 360, 0, 0, 1)
            GL.glEnable(GL.GL_NORMALIZE)
            GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glDisable(GL.GL_CULL_FACE)
            GL.glDisableClientState(GL.GL_COLOR_ARRAY)
            GL.glColor4f(1, 1, 1, alpha)
            for state in (GL.GL_VERTEX_ARRAY, GL.GL_NORMAL_ARRAY, GL.GL_TEXTURE_COORD_ARRAY):
                GL.glEnableClientState(state)
            if self._casting:
                u = self._begin_mdx()
                GL.glUniform1f(u["u_has_tex"], 1.)
                GL.glUniform1f(u["u_alpha_cutoff"], .5)
            elif self._glb_shader_ready:
                GL.glUseProgram(self._glb_shader_program)
                u = self._glb_shader_uniforms
                self._upload_d4_lights(u)
                for unit, name in enumerate(("u_base", "u_normal", "u_mr")):
                    self._uniform(u, name, GL.glUniform1i, unit)
            for vid, textures, count, offsets, factors in batches:
                if self._glb_shader_ready and not self._casting:
                    self._uniform(u, "u_factors", GL.glUniform2f, *factors)
                    for unit in (1, 2):
                        GL.glActiveTexture(GL.GL_TEXTURE0 + unit)
                        GL.glBindTexture(GL.GL_TEXTURE_2D, textures[unit])
                    GL.glActiveTexture(GL.GL_TEXTURE0)
                GL.glBindTexture(GL.GL_TEXTURE_2D, textures[0])
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vid)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(offsets[0]))
                GL.glNormalPointer(GL.GL_FLOAT, 0, ctypes.c_void_p(offsets[1]))
                GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, ctypes.c_void_p(offsets[2]))
                GL.glDrawArrays(GL.GL_TRIANGLES, 0, count)
            return True
        except Exception:
            logging.warning("GLB draw failed for %s, using MDX", model_path, exc_info=True)
            for vid, *_ in batches:
                self._queue_vbo_delete(vid)
            batches.clear()
            return False
        finally:
            if self._glb_shader_ready or self._casting:
                GL.glUseProgram(0)
                GL.glActiveTexture(GL.GL_TEXTURE0)
            self._reset_mdx_state()
            GL.glPopAttrib()
            GL.glPopMatrix()

    def _draw_units_gl(self) -> None:
        if self._w3e is None:
            return
        has_ghost = (
            self._tool == "place_unit"
            and self._hover_grid is not None
            and 0.0 <= self._hover_grid[0] <= self._w3e.grid_w - 1
            and 0.0 <= self._hover_grid[1] <= self._w3e.grid_h - 1
        )
        if not self._units and not has_ghost:
            return
        if self._has_animated_units() and not self._water_timer.isActive():
            self._water_timer.start()
        anim_time_ms = self._frame_ms
        anim_props_map = self._asset_loader.get_unit_anim_props() if self._asset_loader is not None else {}
        pose_cache = self._frame_poses

        GL.glEnable(GL.GL_LIGHTING)
        # 对齐 WE DNCLordaeronUnit：单位模型使用独立明亮中性光照
        amb, diff = self._current_unit_lighting()
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, amb)
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, diff)
        visible = self._visible_units if self._visible_units is not None else self._collect_visible_units()
        for idx, u, _ in visible:
            is_sel = (idx == self._selected_unit_idx) or (idx in self._selected_unit_idxs)
            self._draw_single_unit_gl(
                u, idx, anim_time_ms, anim_props_map, is_sel=is_sel, ghost_alpha=1.0, pose_cache=pose_cache
            )
        if not self._casting and has_ghost and self._hover_grid is not None:
            gx, gy = self._hover_grid
            wx, wy = self._w3e.grid_to_world(gx, gy)
            p_uid, p_owner, p_ang, p_sc = self._place_preview
            ghost_u = PlacedUnit(
                type_id=p_uid, x=wx, y=wy, z=0.0, angle_deg=p_ang, scale=p_sc, player=p_owner, creation_id=0
            )
            self._draw_single_unit_gl(
                ghost_u, -1, anim_time_ms, anim_props_map, is_sel=False, ghost_alpha=0.55, pose_cache=pose_cache
            )

    def _unit_shadow(self, meta, gx, gy, gz, radius, opacity) -> None:
        level = gz
        if self._water_grid is not None:
            h, w = self._water_grid.shape
            water = self._water_grid[min(h-1, max(0, round(gy))), min(w-1, max(0, round(gx)))]
            if water > gz:
                if not _number(meta.get("shadow_on_water")):
                    return
                level = float(water)
        names = ("unit_shadow", "building_shadow")
        if meta.get("is_bldg") == "1":
            names = names[::-1]
        tid = 0
        for key in names:
            name = (meta.get(key) or "").strip().replace("/", "\\")
            if name.lower() in ("", "-", "_", "none"):
                continue
            if "\\" not in name:
                name = "ReplaceableTextures\\Shadows\\" + name
            tid = self._get_unit_gl_tex(name if name.lower().endswith(".blp") else name + ".blp")
            if tid:
                break
        GL.glDepthMask(GL.GL_FALSE)
        z = level - gz
        if tid:
            w = max(0.0, _number(meta.get("shadow_w"))) or 2 * radius
            h = max(0.0, _number(meta.get("shadow_h"))) or 2 * radius
            x, y = -_number(meta.get("shadow_x"), w/2), -_number(meta.get("shadow_y"), h/2)
            GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glColor4f(0.0, 0.0, 0.0, opacity)
            GL.glBegin(GL.GL_QUADS)
            for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
                GL.glTexCoord2f(u, 1-v)
                GL.glVertex3f(x + u*w, y + v*h, z)
            GL.glEnd()
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glDisable(GL.GL_TEXTURE_2D)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        else:
            GL.glBegin(GL.GL_TRIANGLE_FAN)
            GL.glColor4f(0.03, 0.05, 0.08, 0.55 * opacity)
            GL.glVertex3f(0, 0, z)
            GL.glColor4f(0.03, 0.05, 0.08, 0)
            for s in range(17):
                angle = 2 * math.pi * s / 16
                GL.glVertex3f(math.cos(angle) * radius, math.sin(angle) * radius * 0.85, z)
            GL.glEnd()
        GL.glDepthMask(GL.GL_TRUE)

    @staticmethod
    def _unit_scale(u, meta):
        base = max(0.35, min(3.0, _number(meta.get("model_scale"), 1.0)))
        return max(0.3, min(3.5, float(u.scale or 1.0))) * base

    @staticmethod
    def _unit_alternate(u, meta, anim_props):
        pid = meta.get("parent_id") or u.type_id
        props = meta.get("anim_props") or anim_props.get(u.type_id) or anim_props.get(pid, "")
        return "alternate" in props.lower()

    def _draw_single_unit_gl(
        self,
        u: PlacedUnit,
        idx: int,
        anim_time_ms: float,
        anim_props_map: Dict[str, str],
        is_sel: bool = False,
        ghost_alpha: float = 1.0,
        pose_cache: Optional[Dict[Tuple[int, bool, int], List]] = None,
    ) -> None:
        assert self._w3e is not None
        is_ghost = ghost_alpha < 0.99
        gx, gy = self._w3e.world_to_grid(u.x, u.y)
        gz = self.sample_ground_z(gx, gy)
        rz = float(u.z) if (not is_ghost and abs(float(u.z) - gz) > 1.5 and (abs(float(u.z)) > 1e-3 or abs(gz) < 1.5)) else gz
        owner_hex = OWNER_COLOR_MAP.get(u.player, "#F59E0B")
        or_r, or_g, or_b = _hex_to_rgb_f(owner_hex)

        if u.type_id == "sloc":
            # 金色 3D 菱形出生点信标
            GL.glDisable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glPushMatrix()
            GL.glTranslatef(u.x, u.y, gz + 35.0)
            GL.glColor4f(1.0, 0.85, 0.15, 0.92 * ghost_alpha)
            r_s = 42.0
            GL.glBegin(GL.GL_TRIANGLES)
            for a0, a1 in ((0, 90), (90, 180), (180, 270), (270, 360)):
                c0, s0 = math.cos(math.radians(a0)) * r_s, math.sin(math.radians(a0)) * r_s
                c1, s1 = math.cos(math.radians(a1)) * r_s, math.sin(math.radians(a1)) * r_s
                GL.glVertex3f(0, 0, 55.0); GL.glVertex3f(c0, s0, 0); GL.glVertex3f(c1, s1, 0)
                GL.glVertex3f(0, 0, -30.0); GL.glVertex3f(c1, s1, 0); GL.glVertex3f(c0, s0, 0)
            GL.glEnd()
            GL.glPopMatrix()
            GL.glEnable(GL.GL_LIGHTING)
            return

        meta = self._unit_meta_map.get(u.type_id, {})
        model_path = meta.get("file", "")
        sc = self._unit_scale(u, meta)
        mdl = self._get_unit_textured_model(model_path)
        rad = mdl.radius * sc if mdl is not None else 42.0 * sc

        # 地面投影阴影 + 选中/摆放预览光环 + 朝向箭头
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glPushMatrix()
        GL.glTranslatef(u.x, u.y, gz + 2.5)
        if not self._casting and (self._classic or not self._rt_shadow_map_enabled or not self._shadow_pass.program):
            self._unit_shadow(meta, gx, gy, gz, rad, ghost_alpha)
        if not self._casting and (is_sel or is_ghost):
            GL.glLineWidth(2.4)
            if is_ghost:
                GL.glColor4f(0.98, 0.84, 0.16, 0.92)
            else:
                GL.glColor4f(0.20, 0.92, 0.56, 1.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for s in range(28):
                a = 2.0 * math.pi * s / 28
                GL.glVertex3f(math.cos(a) * rad * 1.15, math.sin(a) * rad * 1.15, 3.0)
            GL.glEnd()
            ang = math.radians(u.angle_deg)
            GL.glColor4f(0.98, 0.80, 0.10, 1.0)
            GL.glBegin(GL.GL_LINES)
            GL.glVertex3f(0, 0, 8.0)
            GL.glVertex3f(math.cos(ang) * rad * 1.65, math.sin(ang) * rad * 1.65, 8.0)
            GL.glEnd()
        GL.glPopMatrix()
        GL.glEnable(GL.GL_LIGHTING)

        # 3D 单位主体（优先 GPU 绘制真实 MDX 骨骼蒙皮 Stand 动画网格；虚影使用双遍深度预写避免内部重影）
        GL.glPushMatrix()
        GL.glTranslatef(u.x, u.y, rz)
        rotation = self._rotate_object_gl(u, meta)
        GL.glScalef(sc, sc, sc)
        if self._draw_d4_glb(model_path, anim_time_ms * 0.001, ghost_alpha):
            GL.glPopMatrix()
            return
        if mdl is not None:
            use_alt = self._unit_alternate(u, meta, anim_props_map)
            bucket = 0 if is_ghost else ((u.creation_id or (idx + 1)) % 8)
            tint = _rgb(meta.get(k) for k in ("red", "green", "blue"))
            self._draw_posed_model(mdl, rotation, anim_time_ms, bucket, use_alt, owner_hex,
                                   tint, ghost_alpha, pose_cache)
        else:
            # 无模型兜底：立体队伍色棱柱
            if is_ghost:
                GL.glEnable(GL.GL_BLEND)
                GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glColor4f(or_r, or_g, or_b, ghost_alpha)
            r0, h0 = 32.0, 78.0
            GL.glBegin(GL.GL_QUADS)
            for a0, a1 in ((0, 90), (90, 180), (180, 270), (270, 360)):
                c0, s0 = math.cos(math.radians(a0)) * r0, math.sin(math.radians(a0)) * r0
                c1, s1 = math.cos(math.radians(a1)) * r0, math.sin(math.radians(a1)) * r0
                GL.glNormal3f((c0 + c1) * 0.5, (s0 + s1) * 0.5, 0.2)
                GL.glVertex3f(c0, s0, 0); GL.glVertex3f(c1, s1, 0)
                GL.glVertex3f(c1, s1, h0); GL.glVertex3f(c0, s0, h0)
            GL.glEnd()
        GL.glPopMatrix()

    def _draw_regions_gl(self) -> None:
        if self._w3e is None:
            return
        GL.glDisable(GL.GL_LIGHTING)
        for idx, r in enumerate(self._regions):
            is_sel = idx == self._selected_region_idx
            GL.glLineWidth(2.6 if is_sel else 1.8)
            if is_sel:
                GL.glColor4f(0.98, 0.80, 0.10, 1.0)
            else:
                GL.glColor4f(r.color_rgb[0] / 255.0, r.color_rgb[1] / 255.0, r.color_rgb[2] / 255.0, 0.92)
            corners = [(r.left, r.bottom), (r.right, r.bottom), (r.right, r.top), (r.left, r.top)]
            GL.glBegin(GL.GL_LINE_LOOP)
            for ci in range(4):
                x0, y0 = corners[ci]
                x1, y1 = corners[(ci + 1) % 4]
                for s in range(5):
                    t = s / 5.0
                    wx, wy = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                    gx, gy = self._w3e.world_to_grid(wx, wy)
                    GL.glVertex3f(wx, wy, self.sample_ground_z(gx, gy) + 12.0)
            GL.glEnd()

        if self._region_drag is not None:
            (g0x, g0y), (g1x, g1y) = self._region_drag
            w0x, w0y = self._w3e.grid_to_world(min(g0x, g1x), min(g0y, g1y))
            w1x, w1y = self._w3e.grid_to_world(max(g0x, g1x), max(g0y, g1y))
            GL.glLineWidth(2.2)
            GL.glColor4f(0.22, 0.74, 0.97, 1.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for wx, wy in ((w0x, w0y), (w1x, w0y), (w1x, w1y), (w0x, w1y)):
                gx, gy = self._w3e.world_to_grid(wx, wy)
                GL.glVertex3f(wx, wy, self.sample_ground_z(gx, gy) + 14.0)
            GL.glEnd()

    def _draw_terrain_selection_gl(self) -> None:
        if self._w3e is None:
            return
        if (
            not self._terrain_sel_verts
            and self._terrain_sel_drag is None
            and not self._terrain_lasso_pts
            and not self._terrain_paste_active
        ):
            return

        w3e = self._w3e
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(GL.GL_FALSE)

        def _draw_vert_mask(
            verts: Set[Tuple[int, int]],
            fill_rgba: Tuple[float, float, float, float],
            edge_rgba: Tuple[float, float, float, float],
            z_off: float,
        ) -> None:
            if not verts:
                return
            half = 62.0
            # NumPy 向量化批量绘制选区填充 + 外轮廓边，替代每帧最多 6.4 万次 Python glVertex3f 调用
            pts_list = [(gx, gy) for (gx, gy) in verts if w3e.in_bounds(gx, gy)]
            if not pts_list:
                return
            arr = np.asarray(pts_list, dtype=np.int32)
            gxs = arr[:, 0]
            gys = arr[:, 1]
            wxs = w3e.center_x + gxs.astype(np.float32) * 128.0
            wys = w3e.center_y + gys.astype(np.float32) * 128.0
            if self._Z_grid is not None and self._Z_grid.shape == (w3e.grid_h, w3e.grid_w):
                gzs = self._Z_grid[gys, gxs].astype(np.float32) + float(z_off)
            else:
                gzs = np.array([self.sample_ground_z(int(gx), int(gy)) + z_off for gx, gy in pts_list], dtype=np.float32)

            n = len(pts_list)
            q_verts = np.empty((n * 4, 3), dtype=np.float32)
            q_verts[0::4, 0] = wxs - half
            q_verts[0::4, 1] = wys - half
            q_verts[0::4, 2] = gzs
            q_verts[1::4, 0] = wxs + half
            q_verts[1::4, 1] = wys - half
            q_verts[1::4, 2] = gzs
            q_verts[2::4, 0] = wxs + half
            q_verts[2::4, 1] = wys + half
            q_verts[2::4, 2] = gzs
            q_verts[3::4, 0] = wxs - half
            q_verts[3::4, 1] = wys + half
            q_verts[3::4, 2] = gzs

            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glColor4f(*fill_rgba)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, q_verts)
            GL.glDrawArrays(GL.GL_QUADS, 0, n * 4)

            # 仅绘制选区外轮廓边（魔棒边界效果）
            mask = np.zeros((w3e.grid_h, w3e.grid_w), dtype=np.bool_)
            mask[gys, gxs] = True
            gz_e = gzs + 3.0
            edge_chunks: List[np.ndarray] = []

            m_l = (gxs == 0) | (~mask[gys, np.maximum(0, gxs - 1)])
            if np.any(m_l):
                x_e, y_e, z_e = wxs[m_l] - half, wys[m_l], gz_e[m_l]
                seg = np.empty((len(x_e) * 2, 3), dtype=np.float32)
                seg[0::2, 0] = x_e; seg[0::2, 1] = y_e - half; seg[0::2, 2] = z_e
                seg[1::2, 0] = x_e; seg[1::2, 1] = y_e + half; seg[1::2, 2] = z_e
                edge_chunks.append(seg)

            m_r = (gxs == w3e.grid_w - 1) | (~mask[gys, np.minimum(w3e.grid_w - 1, gxs + 1)])
            if np.any(m_r):
                x_e, y_e, z_e = wxs[m_r] + half, wys[m_r], gz_e[m_r]
                seg = np.empty((len(x_e) * 2, 3), dtype=np.float32)
                seg[0::2, 0] = x_e; seg[0::2, 1] = y_e - half; seg[0::2, 2] = z_e
                seg[1::2, 0] = x_e; seg[1::2, 1] = y_e + half; seg[1::2, 2] = z_e
                edge_chunks.append(seg)

            m_d = (gys == 0) | (~mask[np.maximum(0, gys - 1), gxs])
            if np.any(m_d):
                x_e, y_e, z_e = wxs[m_d], wys[m_d] - half, gz_e[m_d]
                seg = np.empty((len(x_e) * 2, 3), dtype=np.float32)
                seg[0::2, 0] = x_e - half; seg[0::2, 1] = y_e; seg[0::2, 2] = z_e
                seg[1::2, 0] = x_e + half; seg[1::2, 1] = y_e; seg[1::2, 2] = z_e
                edge_chunks.append(seg)

            m_u = (gys == w3e.grid_h - 1) | (~mask[np.minimum(w3e.grid_h - 1, gys + 1), gxs])
            if np.any(m_u):
                x_e, y_e, z_e = wxs[m_u], wys[m_u] + half, gz_e[m_u]
                seg = np.empty((len(x_e) * 2, 3), dtype=np.float32)
                seg[0::2, 0] = x_e - half; seg[0::2, 1] = y_e; seg[0::2, 2] = z_e
                seg[1::2, 0] = x_e + half; seg[1::2, 1] = y_e; seg[1::2, 2] = z_e
                edge_chunks.append(seg)

            if edge_chunks:
                e_verts = np.concatenate(edge_chunks, axis=0)
                GL.glLineWidth(2.2)
                GL.glColor4f(*edge_rgba)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, e_verts)
                GL.glDrawArrays(GL.GL_LINES, 0, len(e_verts))
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

        # 1. 已选地形选区（青蓝色高亮 + 外轮廓）
        if self._terrain_sel_verts:
            _draw_vert_mask(
                self._terrain_sel_verts,
                (0.22, 0.74, 0.97, 0.30),
                (0.38, 0.88, 1.0, 0.95),
                10.0,
            )

        # 2. 框选拖拽中的实时矩形框
        if self._terrain_sel_drag is not None:
            (g0x, g0y), (g1x, g1y) = self._terrain_sel_drag
            x0, x1 = min(g0x, g1x), max(g0x, g1x)
            y0, y1 = min(g0y, g1y), max(g0y, g1y)
            w0x, w0y = w3e.grid_to_world(x0, y0)
            w1x, w1y = w3e.grid_to_world(x1, y1)
            GL.glLineWidth(2.4)
            GL.glColor4f(0.38, 0.88, 1.0, 1.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for wx, wy in ((w0x, w0y), (w1x, w0y), (w1x, w1y), (w0x, w1y)):
                gx_c, gy_c = w3e.world_to_grid(wx, wy)
                GL.glVertex3f(wx, wy, self.sample_ground_z(gx_c, gy_c) + 15.0)
            GL.glEnd()

        # 2b. 钢笔 / 自由套索实时绘制路径 + 起点闭合圆环
        if self._terrain_lasso_pts:
            pts_l = self._terrain_lasso_pts
            GL.glLineWidth(2.8)
            GL.glColor4f(0.98, 0.80, 0.18, 0.98)
            GL.glBegin(GL.GL_LINE_STRIP)
            for lgx, lgy in pts_l:
                wx, wy = w3e.grid_to_world(lgx, lgy)
                GL.glVertex3f(wx, wy, self.sample_ground_z(lgx, lgy) + 16.0)
            GL.glEnd()

            # 从末点到当前鼠标的橡皮筋预览线，以及靠近起点时的闭合高亮
            close_snap = False
            if self._terrain_lasso_active and self._hover_grid is not None:
                hgx, hgy = self._hover_grid
                if 0.0 <= hgx <= w3e.grid_w - 1 and 0.0 <= hgy <= w3e.grid_h - 1:
                    if len(pts_l) >= 3 and math.hypot(hgx - pts_l[0][0], hgy - pts_l[0][1]) <= 1.25:
                        close_snap = True
                    lx, ly = pts_l[-1]
                    w0x, w0y = w3e.grid_to_world(lx, ly)
                    w1x, w1y = w3e.grid_to_world(pts_l[0][0], pts_l[0][1]) if close_snap else w3e.grid_to_world(hgx, hgy)
                    GL.glLineWidth(2.0)
                    GL.glColor4f(0.35, 1.0, 0.65, 0.92) if close_snap else GL.glColor4f(0.98, 0.92, 0.55, 0.72)
                    GL.glBegin(GL.GL_LINES)
                    GL.glVertex3f(w0x, w0y, self.sample_ground_z(lx, ly) + 16.0)
                    GL.glVertex3f(w1x, w1y, self.sample_ground_z(pts_l[0][0] if close_snap else hgx, pts_l[0][1] if close_snap else hgy) + 16.0)
                    GL.glEnd()

            # 起点（“头”）醒目圆环标记：靠近可闭合时变亮绿放大
            s_gx, s_gy = pts_l[0]
            swx, swy = w3e.grid_to_world(s_gx, s_gy)
            swz = self.sample_ground_z(s_gx, s_gy) + 18.0
            r_head = 76.0 if close_snap else 46.0
            GL.glLineWidth(3.0 if close_snap else 2.2)
            GL.glColor4f(0.20, 1.0, 0.55, 1.0) if close_snap else GL.glColor4f(1.0, 0.45, 0.25, 1.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for seg_i in range(20):
                ang = 2.0 * math.pi * seg_i / 20.0
                GL.glVertex3f(swx + math.cos(ang) * r_head, swy + math.sin(ang) * r_head, swz)
            GL.glEnd()

        # 3. 粘贴模式实时悬停预览（翠绿色贴地虚影 + 中心准星）
        if self._terrain_paste_active and self._terrain_paste_offsets and self._hover_grid is not None:
            hgx, hgy = self._hover_grid
            if 0.0 <= hgx <= w3e.grid_w - 1 and 0.0 <= hgy <= w3e.grid_h - 1:
                pw, ph = self._terrain_paste_size
                base_gx = int(round(hgx - (pw - 1) * 0.5))
                base_gy = int(round(hgy - (ph - 1) * 0.5))
                preview_set = {
                    (base_gx + dx, base_gy + dy)
                    for dx, dy in self._terrain_paste_offsets
                    if w3e.in_bounds(base_gx + dx, base_gy + dy)
                }
                _draw_vert_mask(
                    preview_set,
                    (0.16, 0.85, 0.52, 0.36),
                    (0.35, 1.0, 0.68, 0.98),
                    13.0,
                )
                # 中心十字准星
                cx_w, cy_w = w3e.grid_to_world(base_gx + (pw - 1) * 0.5, base_gy + (ph - 1) * 0.5)
                cz = self.sample_ground_z(hgx, hgy) + 18.0
                GL.glLineWidth(2.5)
                GL.glColor4f(0.98, 0.92, 0.25, 0.98)
                GL.glBegin(GL.GL_LINES)
                GL.glVertex3f(cx_w - 96.0, cy_w, cz)
                GL.glVertex3f(cx_w + 96.0, cy_w, cz)
                GL.glVertex3f(cx_w, cy_w - 96.0, cz)
                GL.glVertex3f(cx_w, cy_w + 96.0, cz)
                GL.glEnd()

        GL.glDepthMask(GL.GL_TRUE)

    def set_re_scene_gizmos(self, gizmo_state: Optional[dict]) -> None:
        # Normalize once, outside paintGL. Ignore malformed editor input.
        state = deepcopy(gizmo_state) if isinstance(gizmo_state, dict) else None
        preview = _ground_preview((state or {}).get("ground_preview"))
        if preview != self._re_ground_preview:
            self._re_ground_paths = None
        self._re_ground_preview = preview
        self._re_unit_fx_preview = _unit_preview((state or {}).get("unit_fx_preview"))

        def number(value):
            value = float(value)
            if not math.isfinite(value) or abs(value) > 1e12:
                raise ValueError
            return value

        def vector(value):
            return tuple(number(value[i]) for i in range(3))

        if state:
            selected = state.get("selected") if isinstance(state.get("selected"), dict) else {}
            # Both raw documents and editor snapshots can contain a flattened light list.
            objects = state.get("game_objects") or state.get("objects") or []
            for obj in objects if isinstance(objects, (list, tuple)) else ():
                if not isinstance(obj, dict) or not obj.get("active", True) or not obj.get("enabled", True):
                    continue
                light = obj.get("light")
                if (not isinstance(light, dict) or str(light.get("type", "")).lower() != "directional"
                        or not light.get("active", True) or not light.get("enabled", True)):
                    continue
                transform = obj.get("transform")
                transform = transform if isinstance(transform, dict) else obj
                sun = dict(light, id=obj.get("id"), position=transform.get("pos", obj.get("position")))
                for key in ("rot_quat", "rot_euler_deg"):
                    sun[key] = transform.get(key, obj.get(key, light.get(key)))
                entries = state.get("lights")
                state["lights"] = [sun] + (list(entries) if isinstance(entries, (tuple, list)) else [])
                break
            has_sun = False
            for key in ("volumes", "lights", "game_objects"):
                clean = []
                entries = state.get(key, state.get("objects", []) if key == "game_objects" else [])
                for item in entries if isinstance(entries, (tuple, list)) else ():
                    if not isinstance(item, dict) or not item.get("enabled", True) or not item.get("active", True):
                        continue
                    if key == "lights" and str(item.get("type", "")).lower() == "directional":
                        if not has_sun:
                            item["position"] = pipeline.vector(item.get("position"), (0.,)*3)
                            clean.append(item)
                            has_sun = True
                        continue
                    if key == "volumes":
                        item["priority"] = _finite(item.get("priority"))
                        if str(item.get("shape", "global")).lower() not in ("box", "sphere"):
                            clean.append(item)
                            continue
                    try:
                        item["position"] = vector(item.get("position", item.get("pos", item.get("center"))))
                        section = "game_objects" if key == "lights" else key
                        item.setdefault("selected", selected.get("section") == section and
                                        selected.get("id") == item.get("id"))
                        if key == "lights":
                            if str(item.get("type", "point")).lower() not in ("point", "spot"):
                                continue
                            item["range"] = number(item.get("range", item.get("radius", 256)))
                            item["color"] = vector(item.get("color", (1, 1, 1)))
                            item["intensity"] = number(item.get("intensity", 1))
                            if min(item["range"], item["intensity"]) <= 0:
                                continue
                        elif key == "volumes":
                            item["shape"] = str(item.get("shape", "global")).lower()
                            if item["shape"] not in ("box", "sphere"):
                                continue
                            if "half_extents" not in item:
                                item["half_extents"] = tuple(v*.5 for v in vector(item.get("size", (256,)*3)))
                            item["half_extents"] = vector(item["half_extents"])
                            item["radius"] = max(0, number(item.get("radius", 128)))
                            item["blend_distance"] = max(0, number(item.get("blend_distance", 0)))
                        clean.append(item)
                    except (ValueError, TypeError, KeyError, IndexError, OverflowError):
                        if key == "volumes":
                            clean.append({"priority": item["priority"], "profile": item.get("profile")})
                        continue
                state[key] = clean
        self._re_scene_gizmos = state
        if self._preview_animating():
            self._sync_anim_timer()
        self.update()

    build_ground_preview_geometry = staticmethod(build_ground_preview_geometry)

    def _preview_animating(self):
        p = self._re_ground_preview
        return ((p and p["enabled"] and p["mode"] == "telegraph")
                or (self._re_unit_fx_preview or {}).get("effect") == "sheen")

    def _draw_re_ground_preview_gl(self):
        p = self._re_ground_preview
        if not p or not p["enabled"] or self._w3e is None:
            return

        def ground(x, y):
            return self.sample_ground_z(*self._w3e.world_to_grid(x, y))

        if self._re_ground_paths is None:
            geo = build_ground_preview_geometry(p, ground)
            self._re_ground_paths = {
                key: [np.asarray(path, dtype=np.float32) for path in paths]
                for key, paths in geo.items()
            }
        r, g, b, a = p["color"]
        pulse = 0.5+0.5*math.sin((time.perf_counter()-self._anim_t0)*5.0)
        previous = int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM))
        GL.glPushAttrib(GL.GL_ALL_ATTRIB_BITS)
        GL.glPushClientAttrib(GL.GL_CLIENT_VERTEX_ARRAY_BIT)
        try:
            GL.glUseProgram(0)
            if self._vbo_supported:
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            for array in (GL.GL_COLOR_ARRAY, GL.GL_NORMAL_ARRAY, GL.GL_TEXTURE_COORD_ARRAY):
                GL.glDisableClientState(array)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            for cap in (GL.GL_LIGHTING, GL.GL_TEXTURE_2D, GL.GL_FOG, GL.GL_CULL_FACE, GL.GL_ALPHA_TEST):
                GL.glDisable(cap)
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDepthMask(GL.GL_FALSE)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            for key, opacity in (("fills", 0.16), ("progress", 0.28+0.22*pulse),
                                 ("outlines", 0.88), ("ticks", 1.0)):
                fill = key in ("fills", "progress")
                if not fill:
                    GL.glLineWidth(2.0 if key == "ticks" else 1.5)
                GL.glColor4f(r, g, b, a*opacity)
                for path in self._re_ground_paths[key]:
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, path)
                    GL.glDrawArrays(GL.GL_QUAD_STRIP if fill else GL.GL_LINE_STRIP, 0, len(path))
        finally:
            GL.glPopClientAttrib()
            GL.glPopAttrib()
            GL.glUseProgram(previous)

    def _draw_re_scene_gizmos_gl(self) -> None:
        state = self._re_scene_gizmos
        if not state:
            return

        def lines(points, mode=GL.GL_LINES):
            GL.glBegin(mode)
            try:
                for point in points:
                    GL.glVertex3f(*point)
            finally:
                GL.glEnd()

        def ring(pos, radius, axis=2):
            points = []
            for i in range(48):
                angle = math.tau * i / 48
                point = list(pos)
                point[(axis+1) % 3] += radius * math.cos(angle)
                point[(axis+2) % 3] += radius * math.sin(angle)
                points.append(point)
            lines(points, GL.GL_LINE_LOOP)

        def box(pos, half, margin):
            corners = [tuple(pos[i] + (1 if mask & (1 << i) else -1) * (abs(half[i])+margin)
                             for i in range(3)) for mask in range(8)]
            lines(corners[index] for mask in range(8) for bit in (1, 2, 4)
                  if not mask & bit for index in (mask, mask | bit))

        program = int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM))
        GL.glPushAttrib(GL.GL_ALL_ATTRIB_BITS)
        try:
            GL.glUseProgram(0)
            for cap in (GL.GL_LIGHTING, GL.GL_TEXTURE_2D, GL.GL_DEPTH_TEST, GL.GL_FOG):
                GL.glDisable(cap)
            GL.glDepthMask(GL.GL_FALSE)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            gold = (1, .72, .18)
            for group in ("volumes", "lights", "game_objects"):
                for item in state[group]:
                    if group == "volumes" and item.get("shape") not in ("box", "sphere"):
                        continue
                    pos = item["position"]
                    selected = item.get("selected", False)
                    GL.glLineWidth(2.5 if selected else 1.25)
                    if group == "volumes":
                        color = gold if selected else (.18, .9, 1)
                        for margin in dict.fromkeys((0, item["blend_distance"])):
                            GL.glColor4f(*color, .28 if margin else .86)
                            if item["shape"] == "box":
                                box(pos, item["half_extents"], margin)
                            else:
                                for axis in range(3):
                                    ring(pos, item["radius"] + margin, axis)
                        continue
                    light = group == "lights"
                    GL.glColor4f(*gold, .95 if selected else .58)
                    if light:
                        if str(item.get("type", "")).lower() == "directional":
                            sun = pipeline.directional_sun(item)
                            lines([pos, tuple(p-120*s for p, s in zip(pos, sun))])
                        else:
                            ring(pos, item["range"])
                    else:
                        x, y, z = pos
                        lines([(x+16,y,z), (x,y+16,z), (x-16,y,z), (x,y-16,z)], GL.GL_LINE_LOOP)
                    for axis, color in enumerate(((1,.25,.22), (.3,1,.4), (.28,.58,1))):
                        if not light:
                            GL.glColor4f(*color, .95)
                        start, end = list(pos), list(pos)
                        start[axis] -= 28 if light else 0
                        end[axis] += 28 if light else 70
                        lines([start, end])
        finally:
            GL.glPopAttrib()
            GL.glUseProgram(program)

    def _invalidate_grass_mesh(self):
        self._grass_meshes.clear()
        self._grass_batch = None
        self._grass_ground = None

    def set_grass_patches(self, patches):
        patches = tuple(patches)
        if patches != self._grass_patches:
            self._grass_patches = patches
            self._grass_meshes = {p: self._grass_meshes[p] for p in patches if p in self._grass_meshes}
            self._grass_batch = None
        self.update()

    def _build_grass_mesh(self, p):
        # Height, half-width and outward lean in world units.
        height, width, lean = ((23, 4, 10), (56, 3, 14), (76, 2.5, 7),
                               (34, 8, 24), (40, 4, 12))[p.kind]
        count = max(3, min(96, round(p.density * (p.radius / 24) ** 2)))
        i = np.arange(count)
        angle = i * (math.pi * (3 - math.sqrt(5))) + (p.x % 31 + p.y % 23)
        noise = np.sin(angle * 17.13)
        radius = p.radius * np.sqrt(i / count) * (1 + .18 * p.jitter * noise)
        angle += .32 * p.jitter * np.cos(angle * 7)
        roots, indices, soil = [], [], []
        for j, (x, y) in enumerate(zip(p.x + radius * np.cos(angle), p.y + radius * np.sin(angle))):
            gx, gy = self._w3e.world_to_grid(float(x), float(y))
            if not (0 <= gx <= self._gw - 1 and 0 <= gy <= self._gh - 1):
                continue
            roots.append((x, y, self.sample_ground_z(gx, gy)))
            indices.append(j)
            rgb = (.32, .27, .18)
            if self._grass_ground is not None:
                tiles, palette = self._grass_ground
                tile = int(tiles[round(gy), round(gx)])
                if tile < len(palette):
                    rgb = palette[tile]
            soil.append(rgb)
        if not roots:
            return np.empty((0, 6), dtype=np.float32)

        # Three crossed blades per root, interleaved RGB + XYZ for fixed-function GL.
        a = angle[indices, None] + np.arange(3) * (math.tau / 3)
        dx, dy = np.cos(a), np.sin(a)
        mesh = np.empty((len(roots), 3, 3, 6), dtype=np.float32)
        xyz = mesh[..., 3:]
        xyz[:] = np.asarray(roots)[:, None, None, :]
        xyz[:, :, 0, 0] -= width * dy
        xyz[:, :, 0, 1] += width * dx
        xyz[:, :, 1, 0] += width * dy
        xyz[:, :, 1, 1] -= width * dx
        xyz[:, :, 2, 0] += lean * dx
        xyz[:, :, 2, 1] += lean * dy
        xyz[:, :, 2, 2] += height * p.height * (1 + .18 * noise[indices, None] + .13 * dx)
        base = np.asarray(p.color)
        mixed = base * (1 - p.ground_blend) + np.asarray(soil) * p.ground_blend
        mesh[:, :, :2, :3] = .68 * mixed[:, None, None, :]
        mesh[:, :, 2, :3] = np.minimum(1, base * (1.35 + .15 * dy[..., None]))
        if p.kind == 4:
            mesh[::2, 0, 2, :3] = (.55, .19, .64)
            mesh[1::2, 0, 2, :3] = (.94, .57, .14)
        return mesh.reshape(-1, 6)

    def _draw_grass_patches(self):
        if (not self._grass_patches or self._w3e is None or self._Z_grid is None
                or min(self._gw, self._gh) < 2):
            return
        if self._grass_batch is None:
            for p in self._grass_patches:
                if p not in self._grass_meshes:
                    self._grass_meshes[p] = self._build_grass_mesh(p)
            self._grass_batch = np.concatenate([self._grass_meshes[p] for p in self._grass_patches])
        if not len(self._grass_batch):
            return

        GL.glPushAttrib(GL.GL_ENABLE_BIT | GL.GL_CURRENT_BIT | GL.GL_DEPTH_BUFFER_BIT)
        try:
            GL.glDisable(GL.GL_LIGHTING)
            GL.glDisable(GL.GL_TEXTURE_2D)
            GL.glDisable(GL.GL_CULL_FACE)
            GL.glDisable(GL.GL_BLEND)
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDepthFunc(GL.GL_LEQUAL)
            GL.glDepthMask(GL.GL_TRUE)
            GL.glPushClientAttrib(GL.GL_CLIENT_VERTEX_ARRAY_BIT)
            try:
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                GL.glInterleavedArrays(GL.GL_C3F_V3F, 0, self._grass_batch)
                GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(self._grass_batch))
            finally:
                GL.glPopClientAttrib()
        finally:
            GL.glPopAttrib()

    def _draw_brush_ring_gl(self) -> None:
        if self._w3e is None:
            return
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_DEPTH_TEST)

        # 1. 排布/直线铺路/线性坡道 实时引导线与预览落点
        if self._placement_overlay_guide:
            GL.glLineWidth(2.6)
            GL.glColor4f(0.22, 0.88, 0.98, 0.94)
            GL.glBegin(GL.GL_LINE_LOOP if self._placement_overlay_closed else GL.GL_LINE_STRIP)
            for wx, wy in self._placement_overlay_guide:
                gx_p, gy_p = self._w3e.world_to_grid(wx, wy)
                GL.glVertex3f(wx, wy, self.sample_ground_z(gx_p, gy_p) + 14.0)
            GL.glEnd()
        if self._placement_overlay_points:
            GL.glLineWidth(2.0)
            GL.glColor4f(0.98, 0.84, 0.16, 0.95)
            for wx, wy in self._placement_overlay_points[:240]:
                gx_p, gy_p = self._w3e.world_to_grid(wx, wy)
                gz_p = self.sample_ground_z(gx_p, gy_p) + 14.0
                r_pt = 26.0
                GL.glBegin(GL.GL_LINE_LOOP)
                for s in range(12):
                    a = 2.0 * math.pi * s / 12
                    GL.glVertex3f(wx + math.cos(a) * r_pt, wy + math.sin(a) * r_pt, gz_p)
                GL.glEnd()

        show_ring = (
            self._tool in ("tex", "d4_splat", "grass", "cliff", "height", "water", "flags", "pathing")
            or (self._tool == "place_doodad" and self._doodad_place_mode in ("brush", "erase"))
        )
        if not show_ring or self._hover_grid is None:
            GL.glEnable(GL.GL_DEPTH_TEST)
            return
        gx, gy = self._hover_grid
        if not (0.0 <= gx <= self._w3e.grid_w - 1 and 0.0 <= gy <= self._w3e.grid_h - 1):
            GL.glEnable(GL.GL_DEPTH_TEST)
            return

        GL.glLineWidth(2.2)
        if self._tool == "place_doodad":
            if self._doodad_place_mode == "erase":
                GL.glColor4f(0.96, 0.28, 0.28, 0.92)
            else:
                GL.glColor4f(0.20, 0.90, 0.52, 0.92)
            shape = "circle"
        else:
            col_map = {
                "water": (0.22, 0.74, 0.97, 0.88),
                "flags": (0.75, 0.52, 0.99, 0.88),
                "cliff": (0.98, 0.57, 0.24, 0.88),
                "pathing": (0.98, 0.30, 0.55, 0.92),
            }
            GL.glColor4f(*col_map.get(self._tool, (0.13, 0.85, 0.42, 0.88)))
            shape = self._brush_shape

        rad = max(0.22, float(self._brush_radius) * 0.25) if self._tool == "pathing" else max(0.65, float(self._brush_radius) - 0.35)
        if self._tool == "d4_splat":
            shape, rad = "circle", float(self._brush_radius)
        elif self._tool == "grass":
            shape, rad = "circle", brush_radius(self._brush_radius) / 128.0

        if shape == "square":
            GL.glBegin(GL.GL_LINE_LOOP)
            corners = [(gx - rad, gy - rad), (gx + rad, gy - rad), (gx + rad, gy + rad), (gx - rad, gy + rad)]
            for ci in range(4):
                x0, y0 = corners[ci]
                x1, y1 = corners[(ci + 1) % 4]
                for s in range(8):
                    t = s / 8.0
                    px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                    wx, wy = self._w3e.grid_to_world(px, py)
                    GL.glVertex3f(wx, wy, self.sample_ground_z(px, py) + 10.0)
            GL.glEnd()
        elif shape == "diamond":
            GL.glBegin(GL.GL_LINE_LOOP)
            corners = [(gx, gy - rad), (gx + rad, gy), (gx, gy + rad), (gx - rad, gy)]
            for ci in range(4):
                x0, y0 = corners[ci]
                x1, y1 = corners[(ci + 1) % 4]
                for s in range(8):
                    t = s / 8.0
                    px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                    wx, wy = self._w3e.grid_to_world(px, py)
                    GL.glVertex3f(wx, wy, self.sample_ground_z(px, py) + 10.0)
            GL.glEnd()
        elif shape == "spray":
            segs = 48
            GL.glBegin(GL.GL_LINES)
            for s in range(0, segs, 2):
                a0 = 2.0 * math.pi * s / segs
                a1 = 2.0 * math.pi * (s + 1) / segs
                for a in (a0, a1):
                    px, py = gx + math.cos(a) * rad, gy + math.sin(a) * rad
                    wx, wy = self._w3e.grid_to_world(px, py)
                    GL.glVertex3f(wx, wy, self.sample_ground_z(px, py) + 10.0)
            GL.glEnd()
        else:
            segs = 48
            GL.glBegin(GL.GL_LINE_LOOP)
            for s in range(segs):
                a = 2.0 * math.pi * s / segs
                px, py = gx + math.cos(a) * rad, gy + math.sin(a) * rad
                wx, wy = self._w3e.grid_to_world(px, py)
                GL.glVertex3f(wx, wy, self.sample_ground_z(px, py) + 10.0)
            GL.glEnd()
            if shape == "soft":
                # 柔边衰减双圈提示（内圈 55% 核心区）
                r_in = rad * 0.55
                GL.glLineWidth(1.4)
                GL.glBegin(GL.GL_LINE_LOOP)
                for s in range(36):
                    a = 2.0 * math.pi * s / 36
                    px, py = gx + math.cos(a) * r_in, gy + math.sin(a) * r_in
                    wx, wy = self._w3e.grid_to_world(px, py)
                    GL.glVertex3f(wx, wy, self.sample_ground_z(px, py) + 10.0)
                GL.glEnd()
        GL.glEnable(GL.GL_DEPTH_TEST)


    def hit_test_unit(self, sx: float, sy: float) -> int:
        if self._w3e is None:
            return -1
        best_idx = -1
        best_key = (float("inf"), float("inf"))
        for idx, u in enumerate(self._units):
            gx, gy = self._w3e.world_to_grid(u.x, u.y)
            gz = self.sample_ground_z(gx, gy)
            proj = self.project_world(u.x, u.y, gz + 35.0)
            if proj is None:
                continue
            ux, uy, depth = proj
            d = math.hypot(sx - ux, sy - uy)
            if d < 28.0:
                key = (depth, d)
                if key < best_key:
                    best_key = key
                    best_idx = idx
        return best_idx

    def hit_test_doodad(self, sx: float, sy: float) -> int:
        if self._w3e is None or not self._doodads:
            return -1
        xyz = self._ensure_doodad_xyz()
        if len(xyz) == 0:
            return -1
        pts = xyz.copy()
        pts[:, 2] += 38.0
        px, py, cz = self._project_world_batch(pts)
        dx = px - np.float32(sx)
        dy = py - np.float32(sy)
        dist2 = dx * dx + dy * dy
        cand = np.flatnonzero((cz > 25.0) & (dist2 < 900.0))
        if len(cand) == 0:
            return -1
        best_idx = -1
        best_key = (float("inf"), float("inf"))
        hidden = self._hidden_scene_keys
        for ci in cand:
            idx = int(ci)
            if hidden:
                dd = self._doodads[idx]
                if f"doodad:{dd.creation_id if dd.creation_id > 0 else idx + 1}" in hidden:
                    continue
            key = (float(cz[idx]), float(dist2[idx]))
            if key < best_key:
                best_key = key
                best_idx = idx
        return best_idx

    def _split_compare_slider_contains(self, pos) -> bool:
        if not bool(getattr(self, "_split_compare_enabled", False)):
            return False
        try:
            if self.width() <= 260 or self.height() <= 100:
                return False
            if not self._minimap_rect.isEmpty() and self._minimap_rect.contains(pos):
                return False
            return float(pos.y()) >= float(self.height()) - 42.0 and 12.0 <= float(pos.x()) <= float(self.width()) - 12.0
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return False

    def _update_split_compare_from_pos(self, pos) -> None:
        try:
            value = (float(pos.x()) - 24.0) / max(1.0, float(self.width()) - 48.0)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            value = 0.5
        if not math.isfinite(value):
            value = 0.5
        self._split_compare_position = max(0.0, min(1.0, value))
        try:
            self.update()
        except (AttributeError, RuntimeError):
            pass

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and self._split_compare_slider_contains(e.position()):
            self._split_compare_drag = True
            self._update_split_compare_from_pos(e.position())
            return
        if self._w3e is None:
            return
        pos = e.position()
        if e.button() == Qt.MouseButton.LeftButton:
            if not self._minimap_rect.isEmpty() and self._minimap_rect.contains(pos):
                self._dragging_minimap = True
                self._jump_minimap(pos)
                return
            self._drag_mode = "left"
            gx, gy = self.screen_to_grid(pos.x(), pos.y())
            self._hover_grid = (gx, gy)
            if bool(e.modifiers() & Qt.KeyboardModifier.AltModifier):
                # Alt+左键 吸管工具：吸取点击处的单位/装饰物/地表纹理/悬崖层高
                uhit = self.hit_test_unit(pos.x(), pos.y())
                dhit = -1 if uhit >= 0 else self.hit_test_doodad(pos.x(), pos.y())
                self._drag_mode = ""
                self.sig_eyedropper.emit(gx, gy, uhit, dhit)
                self.update()
                return
            if self._tool == "select_unit":
                uhit = self.hit_test_unit(pos.x(), pos.y())
                if uhit >= 0:
                    self.sig_select_hit.emit(uhit)
                else:
                    dhit = self.hit_test_doodad(pos.x(), pos.y())
                    if dhit >= 0:
                        self.sig_select_doodad.emit(dhit)
                    else:
                        # 空地拖动：启动 WE 框选多选选框
                        self._drag_mode = "box_select"
                        self._box_select_start = pos
                        self._box_select_cur = pos
                        self.sig_select_hit.emit(-1)
                        self.update()
                        return
            self.sig_left_down.emit(gx, gy)
            self.update()
        elif e.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
            self._drag_mode = "orbit" if ctrl else "pan"
            self._last_mouse = pos

    def mouseMoveEvent(self, e) -> None:
        if bool(getattr(self, "_split_compare_drag", False)):
            self._update_split_compare_from_pos(e.position())
            return
        if self._w3e is None:
            return
        pos = e.position()
        if self._dragging_minimap:
            self._jump_minimap(pos)
            return
        if self._drag_mode in ("pan", "orbit") and self._last_mouse is not None:
            dx = pos.x() - self._last_mouse.x()
            dy = pos.y() - self._last_mouse.y()
            self._last_mouse = pos
            if self._drag_mode == "orbit" or bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier):
                self.cam.orbit_delta(dx, dy)
            else:
                self.cam.pan_screen_delta(dx, dy, max(1, self.width()), max(1, self.height()))
            self.update()
            return

        if self._drag_mode == "box_select":
            self._box_select_cur = pos
            self.update()
            return

        if not self._minimap_rect.isEmpty() and self._minimap_rect.contains(pos):
            if self._hover_grid is not None:
                self._hover_grid = None
                if self._needs_hover_gl_repaint():
                    self.update()
            return

        now_t = time.perf_counter()
        if self._drag_mode == "left":
            gx, gy = self.screen_to_grid(pos.x(), pos.y())
            self._hover_grid = (gx, gy)
            self.sig_left_drag.emit(gx, gy)
            if now_t - self._last_hover_emit_t >= 0.04:
                self._last_hover_emit_t = now_t
                self.sig_hover.emit(gx, gy)
            self.update()
            return

        # 非拖拽纯悬停：节流射线检测与状态栏刷新，并在选择/区域模式下跳过无意义的 3D 全量重绘
        if now_t - self._last_hover_ray_t < 0.025:
            return
        self._last_hover_ray_t = now_t
        gx, gy = self.screen_to_grid(pos.x(), pos.y())
        self._hover_grid = (gx, gy)
        if now_t - self._last_hover_emit_t >= 0.045:
            self._last_hover_emit_t = now_t
            self.sig_hover.emit(gx, gy)
        if self._needs_hover_gl_repaint():
            self.update()

    def _needs_hover_gl_repaint(self) -> bool:
        """当前工具在纯鼠标悬停时是否需要在 3D 视口内重绘笔刷圈/虚影/粘贴预览。"""
        if self._tool in ("tex", "d4_splat", "grass", "cliff", "height", "water", "flags", "pathing", "place_unit", "place_doodad"):
            return True
        if self._tool == "terrain_copy" and (self._terrain_paste_active or self._terrain_lasso_active):
            return True
        return False

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and bool(getattr(self, "_split_compare_drag", False)):
            self._split_compare_drag = False
            return
        if self._dragging_minimap:
            self._dragging_minimap = False
            return
        if self._drag_mode == "box_select":
            self._drag_mode = ""
            if self._box_select_start is not None and self._box_select_cur is not None and self._w3e is not None:
                x0, y0 = self._box_select_start.x(), self._box_select_start.y()
                x1, y1 = self._box_select_cur.x(), self._box_select_cur.y()
                rx0, rx1 = min(x0, x1), max(x0, x1)
                ry0, ry1 = min(y0, y1), max(y0, y1)
                if (rx1 - rx0) >= 6.0 or (ry1 - ry0) >= 6.0:
                    u_hits: List[int] = []
                    d_hits: List[int] = []
                    for idx, u in enumerate(self._units):
                        if f"unit:{u.creation_id if u.creation_id > 0 else idx + 1}" in self._hidden_scene_keys:
                            continue
                        gx, gy = self._w3e.world_to_grid(u.x, u.y)
                        proj = self.project_world(u.x, u.y, self.sample_ground_z(gx, gy) + 35.0)
                        if proj and rx0 <= proj[0] <= rx1 and ry0 <= proj[1] <= ry1:
                            u_hits.append(idx)
                    if self._doodads:
                        xyz = self._ensure_doodad_xyz()
                        if len(xyz) > 0:
                            pts = xyz.copy()
                            pts[:, 2] += 38.0
                            px, py, cz = self._project_world_batch(pts)
                            hit_arr = np.flatnonzero((cz > 25.0) & (px >= rx0) & (px <= rx1) & (py >= ry0) & (py <= ry1))
                            hidden = self._hidden_scene_keys
                            for ci in hit_arr:
                                idx = int(ci)
                                if hidden:
                                    d = self._doodads[idx]
                                    if f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}" in hidden:
                                        continue
                                d_hits.append(idx)
                    self.sig_box_select.emit(u_hits, d_hits)
            self._box_select_start = None
            self._box_select_cur = None
            self.update()
            return
        if self._drag_mode == "left":
            self._drag_mode = ""
            self.sig_left_up.emit()
        elif self._drag_mode in ("pan", "orbit"):
            self._drag_mode = ""
            self._last_mouse = None

    def leaveEvent(self, _e) -> None:
        self._hover_grid = None
        self.update()

    def wheelEvent(self, e: QWheelEvent) -> None:
        if self._w3e is None:
            return
        delta = e.angleDelta().y()
        if delta == 0:
            return
        step = 1 if delta > 0 else -1
        mods = e.modifiers()
        if mods & Qt.KeyboardModifier.AltModifier:
            self.sig_wheel_modifier.emit("alt", step)
        elif mods & Qt.KeyboardModifier.ShiftModifier:
            self.sig_wheel_modifier.emit("shift", step)
        elif mods & Qt.KeyboardModifier.ControlModifier:
            self.sig_wheel_modifier.emit("ctrl", step)
        else:
            self.cam.zoom_step(step)
            self.update()
