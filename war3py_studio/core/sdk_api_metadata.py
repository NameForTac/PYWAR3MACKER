"""MMR Engine 公开 API 元数据增强与全量函数参考手册（API_REFERENCE.md）确定性生成器。

本模块仅维护公开 C ABI 签名、用途说明与联机安全边界分类（零闭源实现细节），用于：
1. 为 abi_manifest.json 中缺少参数清单或仅含占位说明的 U1~U4 渲染引擎函数（mmr_re_*）补充
   与 mmr_render.py 一致的真实参数与中文功能说明，同步惠及 stubs_zh/ 三端存根；
2. 基于 abi_manifest.json 确定性生成 docs/API_REFERENCE.md，支持 --check 严格字节级校验。
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple


def _p(name: str, typ: str) -> Dict[str, str]:
    jass_map = {"string": "string", "float": "real", "double": "real", "bool": "boolean"}
    return {"name": name, "type": typ, "jass_type": jass_map.get(typ, "integer")}


# 73 个 U1~U4 现代 DX11 渲染引擎公开 C API 的精确签名与中文用途说明（与 sdk/python/mmr_render.py 对齐）
RENDER_ENGINE_U3D_META: Dict[str, Dict[str, Any]] = {
    "mmr_re_get_abi_version": {
        "return_type": "uint32",
        "parameters": [],
        "doc": "查询 U1~U5 渲染引擎当前支持的 ABI 版本号（v2~v5）。",
    },
    "mmr_re_is_ready": {
        "return_type": "int32",
        "parameters": [],
        "doc": "查询现代 DX11 渲染引擎是否已初始化就绪（1=就绪，0=未就绪）。",
    },
    "mmr_re_destroy_handle": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32")],
        "doc": "销毁指定渲染资源句柄（Shader / Texture / Material / MPB / Mesh / GameObject / Volume / Feature / RT / Camera）。",
    },
    "mmr_re_shader_find_builtin": {
        "return_type": "uint32",
        "parameters": [_p("name", "string")],
        "doc": "按名称查找内置着色器（如 MMR/Lit、MMR/Unlit、MMR/Particles），返回着色器句柄。",
    },
    "mmr_re_shader_create_from_source": {
        "return_type": "uint32",
        "parameters": [_p("name", "string"), _p("src", "string"), _p("byte_len", "uint32")],
        "doc": "从 HLSL 源码字符串创建自定义着色器（开发调试用；发布版推荐使用离线 .mmrs）。",
    },
    "mmr_re_shader_create_from_file": {
        "return_type": "uint32",
        "parameters": [_p("path", "string")],
        "doc": "从本地或 VFS 路径加载并编译 HLSL 着色器文件，返回着色器句柄。",
    },
    "mmr_re_shader_reload": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("src", "string"), _p("byte_len", "uint32")],
        "doc": "运行期热重载已有着色器的 HLSL 源码（src 为空时按原文件路径重载）。",
    },
    "mmr_re_shader_get_last_error": {
        "return_type": "uint32",
        "parameters": [_p("handle", "uint32"), _p("out_buf", "uint32"), _p("cap", "uint32")],
        "doc": "读取指定着色器最近一次编译或加载错误日志到 UTF-8 缓冲区，返回写入字节数。",
    },
    "mmr_re_shader_get_reflection_json": {
        "return_type": "uint32",
        "parameters": [_p("handle", "uint32"), _p("out_buf", "uint32"), _p("cap", "uint32")],
        "doc": "导出着色器的材质属性与纹理槽位反射 JSON，供脚本和编辑器动态绑定参数。",
    },
    "mmr_re_texture_load": {
        "return_type": "uint32",
        "parameters": [_p("path", "string"), _p("flags", "uint32")],
        "doc": "从磁盘或 VFS 加载纹理（支持 PNG/DDS/BLP/WebP/TGA，flags 控制 sRGB/Mipmap/CubeMap）。",
    },
    "mmr_re_texture_create_rgba": {
        "return_type": "uint32",
        "parameters": [_p("rgba_ptr", "uint32"), _p("width", "uint32"), _p("height", "uint32"), _p("flags", "uint32")],
        "doc": "从内存 RGBA8 像素缓冲区创建 2D 纹理并返回句柄。",
    },
    "mmr_re_material_create": {
        "return_type": "uint32",
        "parameters": [_p("shader", "uint32")],
        "doc": "基于指定着色器句柄创建新的材质实例。",
    },
    "mmr_re_material_clone": {
        "return_type": "uint32",
        "parameters": [_p("handle", "uint32")],
        "doc": "深拷贝已有材质（保留全部属性、纹理、关键字与渲染状态）并返回新句柄。",
    },
    "mmr_re_material_set_shader": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("shader", "uint32")],
        "doc": "切换材质当前绑定的着色器句柄。",
    },
    "mmr_re_material_set_float": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("prop", "string"), _p("value", "float")],
        "doc": "设置材质浮点属性（如金属度、粗糙度、自发光强度）。",
    },
    "mmr_re_material_set_vec4": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("prop", "string"), _p("x", "float"), _p("y", "float"), _p("z", "float"), _p("w", "float")],
        "doc": "设置材质四维向量或 RGBA 颜色属性。",
    },
    "mmr_re_material_set_texture": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("prop", "string"), _p("tex", "uint32")],
        "doc": "将纹理句柄绑定到材质的指定采样器属性名。",
    },
    "mmr_re_material_set_keyword": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("name", "string"), _p("enabled", "int32")],
        "doc": "启用或关闭材质着色器变体关键字（1=启用，0=关闭）。",
    },
    "mmr_re_material_set_state": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("state_ptr", "uint32")],
        "doc": "设置材质渲染状态结构体（render_queue、混合模式、背面剔除、深度读写与阴影标志）。",
    },
    "mmr_re_mpb_create": {
        "return_type": "uint32",
        "parameters": [],
        "doc": "创建材质属性块（MaterialPropertyBlock），用于同材质多对象轻量逐实例参数覆盖。",
    },
    "mmr_re_mpb_clear": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32")],
        "doc": "清空材质属性块内的全部逐实例属性覆盖。",
    },
    "mmr_re_mpb_set_float": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("prop", "string"), _p("value", "float")],
        "doc": "在材质属性块中覆盖指定浮点属性。",
    },
    "mmr_re_mpb_set_vec4": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("prop", "string"), _p("x", "float"), _p("y", "float"), _p("z", "float"), _p("w", "float")],
        "doc": "在材质属性块中覆盖指定四维向量或 RGBA 颜色属性。",
    },
    "mmr_re_mpb_set_texture": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("prop", "string"), _p("tex", "uint32")],
        "doc": "在材质属性块中覆盖指定纹理槽位。",
    },
    "mmr_re_submit_batch": {
        "return_type": "int32",
        "parameters": [_p("buf", "uint32"), _p("byte_len", "uint32")],
        "doc": "一次性提交紧凑二进制渲染命令批（变换、材质/MPB、光源、粒子、相机等），降低跨语言 FFI 开销。",
    },
    "mmr_re_exec_json": {
        "return_type": "int32",
        "parameters": [_p("cmd_json", "string"), _p("out_buf", "uint32"), _p("cap", "uint32")],
        "doc": "执行渲染与表现层 JSON 指令（配置 P3~P6 气候/草地/镜头脉冲/视觉慢放/后处理冲击/透明折射壳体/GPU 运动体/多轨混音等）。",
    },
    "mmr_re_get_stats_json": {
        "return_type": "uint32",
        "parameters": [_p("out_buf", "uint32"), _p("cap", "uint32")],
        "doc": "查询渲染引擎实时统计 JSON（DrawCall、可见三角形、20-Pass GPU 耗时与活动对象数）。",
    },
    "mmr_re_init_headless": {
        "return_type": "int32",
        "parameters": [_p("allow_warp", "int32")],
        "doc": "初始化无窗口 DX11 渲染设备用于离线验证或工具链预览（allow_warp=1 允许软件光栅化兜底）。",
    },
    "mmr_re_shutdown_headless": {
        "return_type": "void",
        "parameters": [],
        "doc": "关闭无头 DX11 渲染会话并释放离线渲染资源。",
    },
    "mmr_re_get_c_api_table": {
        "return_type": "uint32",
        "parameters": [_p("requested_abi", "uint32")],
        "doc": "按请求的 ABI 版本（2..5）获取渲染引擎 C 函数指针表地址，供高层 SDK 直接分发。",
    },
    "mmr_re_mesh_find_primitive": {
        "return_type": "uint32",
        "parameters": [_p("name", "string")],
        "doc": "查找内置基础几何体网格（如 MMR/Primitive/Cube、Sphere、Plane、Cylinder、Quad）。",
    },
    "mmr_re_mesh_load_glb": {
        "return_type": "uint32",
        "parameters": [_p("path", "string"), _p("scale", "float"), _p("yaw_deg", "float"), _p("y_up_to_z_up", "int32")],
        "doc": "从 glTF 2.0 (.glb) 文件加载 3D 网格（支持缩放、初始偏航角及 Y-Up 转 War3 Z-Up 坐标系）。",
    },
    "mmr_re_mesh_create_raw": {
        "return_type": "uint32",
        "parameters": [_p("verts_ptr", "uint32"), _p("vert_count", "uint32"), _p("indices_ptr", "uint32"), _p("index_count", "uint32")],
        "doc": "从自定义 40 字节顶点数组与 uint32 索引数组直接创建网格资源。",
    },
    "mmr_re_go_create": {
        "return_type": "uint32",
        "parameters": [_p("name", "string")],
        "doc": "创建 U3D 场景树节点（GameObject）并返回句柄。",
    },
    "mmr_re_go_set_active": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("active", "int32")],
        "doc": "控制场景节点的启用与可见性（1=激活，0=隐藏停用）。",
    },
    "mmr_re_go_set_layer": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("layer_mask", "uint32")],
        "doc": "设置场景节点的 32 位渲染图层掩码，供相机与自定义 RenderFeature 过滤。",
    },
    "mmr_re_go_bind_war3_unit": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("unit_handle", "uint32")],
        "doc": "将场景节点绑定到 War3 原生单位句柄，自动同步跟随单位世界位姿与骨骼。",
    },
    "mmr_re_transform_set": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("transform_ptr", "uint32")],
        "doc": "设置场景节点的局部变换结构体（pos[3]、rot_quat[4]、scale[3]）。",
    },
    "mmr_re_transform_get_world": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("out_mat3x4", "uint32")],
        "doc": "读取场景节点当前的 3x4 世界变换矩阵（12 个 float）。",
    },
    "mmr_re_transform_set_parent": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("parent_handle", "uint32"), _p("bone_socket", "string")],
        "doc": "设置节点父子层级，支持按骨骼挂点名挂接（parent_handle=0 表示解除父子关系）。",
    },
    "mmr_re_renderer_set_mesh": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("mesh", "uint32")],
        "doc": "为场景节点挂接要渲染的 3D 网格句柄。",
    },
    "mmr_re_renderer_set_material": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("slot", "uint32"), _p("material", "uint32")],
        "doc": "为场景节点的指定材质槽位绑定材质句柄。",
    },
    "mmr_re_renderer_set_mpb": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("mpb", "uint32")],
        "doc": "为场景节点绑定逐实例材质属性块（MaterialPropertyBlock）。",
    },
    "mmr_re_renderer_set_flags": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("flags", "uint32")],
        "doc": "设置渲染器标志位（1=投射阴影，2=接收阴影，4=Alpha 裁剪，8=隐藏原生 War3 模型）。",
    },
    "mmr_re_light_set": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("light_desc_ptr", "uint32")],
        "doc": "为场景节点挂载或更新动态光源（方向光/点光源/聚光灯，含颜色、强度、范围、聚光角与图层掩码）。",
    },
    "mmr_re_light_remove": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32")],
        "doc": "移除场景节点上的动态光源组件。",
    },
    "mmr_re_animator_set_controller_json": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("controller_json", "string")],
        "doc": "为场景节点加载 JSON 描述的渲染层动画状态机控制器。",
    },
    "mmr_re_animator_set_float": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("param", "string"), _p("value", "float")],
        "doc": "更新节点渲染动画控制器的浮点参数（如移动速率、混合权重）。",
    },
    "mmr_re_animator_set_bool": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("param", "string"), _p("value", "int32")],
        "doc": "更新节点渲染动画控制器的布尔参数。",
    },
    "mmr_re_animator_trigger": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("name", "string")],
        "doc": "触发节点渲染动画控制器的一次性 Trigger 过渡事件。",
    },
    "mmr_re_shader_create_from_mmrs": {
        "return_type": "uint32",
        "parameters": [_p("name", "string"), _p("bytes_ptr", "uint32"), _p("byte_len", "uint32")],
        "doc": "从离线烘焙的 MMRS02 预编译着色器字节码创建着色器（运行期零 D3DCompile 依赖，发布版推荐）。",
    },
    "mmr_re_shader_reload_mmrs": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("bytes_ptr", "uint32"), _p("byte_len", "uint32")],
        "doc": "使用新的离线 MMRS02 字节码热重载已有着色器。",
    },
    "mmr_re_volume_create": {
        "return_type": "uint32",
        "parameters": [_p("name", "string"), _p("is_global", "int32")],
        "doc": "创建场景氛围与后处理体积 Volume（is_global=1 全局生效，0 为局部区域混合）。",
    },
    "mmr_re_volume_set_bounds": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("bounds_ptr", "uint32")],
        "doc": "设置局部 Volume 的几何边界（全局/盒体/球体、中心、半尺寸、过渡距离、优先级与权重）。",
    },
    "mmr_re_volume_set_profile_json": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("profile_json", "string")],
        "doc": "设置 Volume 的光照、雾效、天气、色散、局部阴影、SSCS 与后处理配置 JSON。",
    },
    "mmr_re_volume_get_resolved_json": {
        "return_type": "uint32",
        "parameters": [_p("pos_ptr", "uint32"), _p("out_buf", "uint32"), _p("cap", "uint32")],
        "doc": "根据世界坐标 pos[3] 混合全部生效 Volume 并导出解析后的最终环境参数 JSON。",
    },
    "mmr_re_feature_create": {
        "return_type": "uint32",
        "parameters": [_p("name", "string"), _p("desc_ptr", "uint32")],
        "doc": "创建可编程渲染管线扩展 Pass（RenderFeature，支持全屏 Blit 或按图层绘制，挂载 5 大管线注入点）。",
    },
    "mmr_re_feature_set_desc": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("desc_ptr", "uint32")],
        "doc": "更新 RenderFeature 的注入点、绘制模式、优先级、图层掩码及材质/MPB。",
    },
    "mmr_re_feature_set_enabled": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("enabled", "int32")],
        "doc": "动态开关指定的自定义 RenderFeature 扩展 Pass。",
    },
    "mmr_re_rt_create": {
        "return_type": "uint32",
        "parameters": [_p("width", "uint32"), _p("height", "uint32"), _p("color_format", "uint32"), _p("has_depth", "int32")],
        "doc": "创建离屏渲染目标纹理 RenderTexture（支持 RGBA8 / RGBA16F / R11G11B10F 与可选深度缓冲）。",
    },
    "mmr_re_rt_get_texture": {
        "return_type": "uint32",
        "parameters": [_p("handle", "uint32")],
        "doc": "借用 RenderTexture 的颜色附件纹理句柄，供其他材质或后处理采样。",
    },
    "mmr_re_rt_get_ui_tex_id": {
        "return_type": "uint32",
        "parameters": [_p("handle", "uint32")],
        "doc": "获取 RenderTexture 对应的 w3ui ImGui 纹理 ID，直接显示于 3D 头像或自定义面板。",
    },
    "mmr_re_camera_create": {
        "return_type": "uint32",
        "parameters": [_p("name", "string")],
        "doc": "创建独立离屏相机（用于 3D 单位肖像、画中画、过场渲染或小地图渲染）。",
    },
    "mmr_re_camera_set_desc": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("desc_ptr", "uint32")],
        "doc": "配置相机位姿（eye/target/up）、透视 FOV 或正交尺寸、裁剪面、清屏色、图层掩码与渲染帧间隔。",
    },
    "mmr_re_camera_set_target_rt": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("target_rt", "uint32")],
        "doc": "将离屏相机的渲染输出绑定到指定 RenderTexture 句柄。",
    },
    "mmr_re_particle_set_json": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("desc_json", "string")],
        "doc": "为场景节点配置 U4 GPU 粒子系统描述 JSON（desc_json 为空时移除组件）。",
    },
    "mmr_re_particle_emit": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("burst_count", "uint32")],
        "doc": "从场景节点的 GPU 粒子系统立即爆发发射指定数量粒子。",
    },
    "mmr_re_particle_clear": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32")],
        "doc": "立即清空场景节点粒子系统中当前存活的全部粒子。",
    },
    "mmr_re_trail_set_json": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32"), _p("desc_json", "string")],
        "doc": "为场景节点配置 3D 刀光与运动拖尾渲染器 JSON（desc_json 为空时移除组件）。",
    },
    "mmr_re_trail_clear": {
        "return_type": "int32",
        "parameters": [_p("handle", "uint32")],
        "doc": "清空场景节点拖尾渲染器的历史顶点（单位瞬移或对象池复用时防拉丝）。",
    },
    "mmr_re_terrain_set_layer_json": {
        "return_type": "int32",
        "parameters": [_p("index", "uint32"), _p("desc_json", "string")],
        "doc": "配置指定索引的现代地形 PBR/法线/细节层 JSON（index=0xFFFFFFFF 且 desc_json 为空时重置全部层）。",
    },
    "mmr_re_load_scene_json": {
        "return_type": "uint32",
        "parameters": [_p("input", "string"), _p("out_buf", "uint32"), _p("cap", "uint32")],
        "doc": "从场景 JSON 字符串或文件路径批量创建节点与资源，返回含 scene_id 与句柄表的清单 JSON。",
    },
    "mmr_re_unload_scene": {
        "return_type": "int32",
        "parameters": [_p("scene_id", "uint32")],
        "doc": "按 scene_id 一键卸载并销毁整套场景创建的全部渲染句柄。",
    },
}


def is_placeholder_doc(doc: str) -> bool:
    s = (doc or "").strip()
    return (not s) or ("C-ABI." in s and s.startswith("MMR U3D-Core Render Engine"))


def enrich_export_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """返回补充真实参数与中文说明后的导出项副本（不改动原始 dict）。"""
    name = str(entry.get("name") or "")
    meta = RENDER_ENGINE_U3D_META.get(name)
    if not meta:
        return entry
    out = dict(entry)
    if not out.get("parameters"):
        out["parameters"] = [dict(p) for p in meta["parameters"]]
    if is_placeholder_doc(str(out.get("doc") or "")):
        out["doc"] = meta["doc"]
    if out.get("return_type") in (None, "", "uint32") and meta.get("return_type"):
        out["return_type"] = meta["return_type"]
        if meta["return_type"] == "void":
            out["jass_return"] = "nothing"
    return out


_GROUP_SYNC_BADGE: Dict[str, str] = {
    "RenderEngineU3D": "Render-Only",
    "D3D9Hub": "Render-Only",
    "ModernFX": "Render-Only",
    "AdvancedLighting": "Render-Only",
    "VfxSystem": "Render-Only",
    "Instancing": "Render-Only",
    "MdxAlgo": "Render-Only",
    "ImGui": "Render-Only",
    "Audio": "Render-Only",
    "AssetLoader": "Render-Only",
    "VAGuard": "Local-Only",
    "VaVault": "Local-Only",
    "EnvCompat": "Local-Only",
    "InlineHook": "Local-Only",
    "HttpClient": "Async-NonBlocking",
    "PyHost": "Lifecycle",
    "Core": "Lifecycle",
    "JASS": "Sync-Safe",
    "MmrJapi": "Sync-Safe",
    "Spatial": "Sync-Safe",
    "SyncDiag": "Sync-Safe",
    "AnimHook": "Render-Only",
}


def classify_sync_safety(export_name: str, group: str) -> str:
    """标注单接口的联机安全边界，供文档速查。"""
    lname = export_name.lower()
    if "local_readonly" in lname or "pick_nearest_local" in lname:
        return "Local-Only"
    if "render_instance" in lname or "visual_interp" in lname or "teleport" in lname:
        return "Render-Only"
    if "stats" in lname or "diag_json" in lname or "telemetry" in lname or "profile" in lname or "mock" in lname:
        return "Local-Only"
    if group == "MmrJapi" and ("host_policy" in lname or "defer" in lname or "install_127a" in lname or "is_live_mode" in lname):
        return "Local-Only"
    if group == "AnimHook" and ("reset_unit" in lname or "lock" in lname):
        return "Sync-Safe"
    return _GROUP_SYNC_BADGE.get(group, "Local-Only")


def _md_escape(text: str) -> str:
    return " ".join(str(text).replace("|", "\\|").splitlines()).strip()


def _format_signature(entry: Dict[str, Any]) -> str:
    name = str(entry.get("name", ""))
    params = entry.get("parameters") or []
    parts: List[str] = []
    for p in params:
        pname = str(p.get("name", "arg"))
        ptype = str(p.get("type", "uint32"))
        parts.append(f"{pname}: {ptype}")
    return f"{name}({', '.join(parts)})"


def generate_api_reference_markdown(manifest: Dict[str, Any]) -> str:
    """基于 abi_manifest.json 确定性生成全量中文公开 C API 参考手册（UTF-8 LF）。"""
    try:
        from .sdk_stub_enhancer import GROUP_LABELS_ZH, PREFIX_GROUPS, classify_group
    except ImportError:
        from sdk_stub_enhancer import GROUP_LABELS_ZH, PREFIX_GROUPS, classify_group  # type: ignore[no-redef]

    group_order: List[str] = []
    for _, grp in PREFIX_GROUPS:
        if grp not in group_order:
            group_order.append(grp)

    sdk_ver = str(manifest.get("sdk_version", "0.15.0")).strip()
    abi_ver = int(manifest.get("abi_version", 1))
    raw_exports: Sequence[Dict[str, Any]] = manifest.get("exports") or []
    enriched = [enrich_export_entry(e) for e in raw_exports]

    by_group: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for e in enriched:
        grp = classify_group(str(e.get("name", "")))
        by_group[grp].append(e)
    for grp in by_group:
        by_group[grp].sort(key=lambda item: str(item.get("name", "")))

    active_groups = [g for g in group_order if g in by_group] + [
        g for g in sorted(by_group) if g not in group_order
    ]

    lines: List[str] = [
        f"# 底层引擎 C API 速查表（SDK v{sdk_ver} / ABI v{abi_ver}）",
        "",
        f"> 本页为进阶查表文档，由 `tools/runtime_sdk/abi_manifest.json` 自动生成，共收录 **{len(enriched)} 个公开 C API**（另含无宿主自举入口 `call` / `get`，合计 PE 导出 **{len(enriched) + 2}** 个）。",
        "> 日常写地图推荐先看通俗教程：[地图开发与常用接口指南](../ENGINE_SDK_GUIDE.md) ｜ [5 分钟快速上手](../QUICKSTART_5MIN.md)",
        "",
        "## 联机安全标签速读",
        "",
        "| 标签 | 一句话含义 |",
        "| :--- | :--- |",
        "| **`Sync-Safe`** | 可在多人联机战斗/触发逻辑中放心调用（所有玩家端按相同顺序执行）。 |",
        "| **`Render-Only`** | 只改画面/音效/界面，绝不改游戏逻辑，联机 100% 不会掉线。 |",
        "| **`Local-Only`** | 只读取本机状态/鼠标悬停/诊断信息，严禁用其返回值影响联机逻辑分支。 |",
        "| **`Async-NonBlocking`** | 后台异步网络 I/O（如 HTTPS），收到结果后需经同步通道广播再改游戏逻辑。 |",
        "| **`Lifecycle`** | 引擎启动与退局清理接口，通常由项目模板自动处理。 |",
        "",
        "- **怎么调用**：日常用 Python 写图直接用高层封装（`sdk/mmr_render.py`、`utils/*_client.py`、`core`、`combat`）即可；本表适合用 Lua / JASS 直调或查底层参数时翻阅（`w3ui_*` 为 `stdcall`，其余为 `cdecl`）。",
        "",
        "## 按功能分类目录",
        "",
        "| 子系统 | 说明 | 导出数 | 默认联机属性 |",
        "| :--- | :--- | :---: | :--- |",
    ]

    for grp in active_groups:
        label = GROUP_LABELS_ZH.get(grp, grp)
        count = len(by_group[grp])
        badge = _GROUP_SYNC_BADGE.get(grp, "Local-Only")
        anchor = grp.lower()
        lines.append(f"| [`{grp}`](#{anchor}) | {_md_escape(label)} | {count} | `{badge}` |")

    lines.append("")
    for grp in active_groups:
        label = GROUP_LABELS_ZH.get(grp, grp)
        items = by_group[grp]
        lines.extend([
            f"## {grp}",
            "",
            f"**{label}**（共 **{len(items)}** 个函数）",
            "",
            "| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |",
            "| :--- | :--- | :---: | :--- |",
        ])
        for entry in items:
            sig = _md_escape(_format_signature(entry))
            ret = _md_escape(str(entry.get("return_type", "int32")))
            safety = classify_sync_safety(str(entry.get("name", "")), grp)
            cc = str(entry.get("calling_convention", "cdecl")).strip()
            doc = _md_escape(str(entry.get("doc") or "MMR Engine 导出接口。"))
            if cc != "cdecl":
                doc = f"{doc}（`{cc}`）"
            lines.append(f"| `{sig}` | `{ret}` | `{safety}` | {doc} |")
        lines.append("")

    lines.extend([
        "---",
        "",
        "## 自动同步校验命令",
        "",
        "```powershell",
        "python -m war3py_studio.core.sdk_api_metadata --manifest tools/runtime_sdk/abi_manifest.json --out docs/reference/C_API_REFERENCE.md --check",
        "```",
        "",
    ])
    return "\n".join(lines)


def write_api_reference_markdown(
    manifest_path: str | Path,
    out_path: str | Path,
    check_only: bool = False,
) -> str:
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    rendered = generate_api_reference_markdown(manifest)
    target = Path(out_path)
    if check_only:
        if not target.exists():
            raise ValueError(f"missing API reference doc: {target}")
        if target.read_bytes() != rendered.encode("utf-8"):
            raise ValueError(f"API reference doc mismatch (stale or CRLF/BOM drift): {target}")
        return rendered
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(rendered.encode("utf-8"))
    return rendered


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 MMR Engine 公开 C API 全量参考手册 (docs/API_REFERENCE.md)")
    parser.add_argument("--manifest", required=True, help="abi_manifest.json 路径")
    parser.add_argument("--out", required=True, help="输出的 Markdown 文件路径")
    parser.add_argument("--check", action="store_true", help="仅做严格字节级一致性校验")
    ns = parser.parse_args(argv)
    write_api_reference_markdown(ns.manifest, ns.out, check_only=bool(ns.check))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
