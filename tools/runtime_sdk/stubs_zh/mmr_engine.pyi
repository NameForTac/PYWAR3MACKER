"""MMR Engine SDK Python 类型存根（自动生成，含中文子系统分组注释）。"""
from typing import Any, Literal, TypedDict
MmrFxParamKey = Literal[
    "csm_shadow_strength",
    "pbr_strength",
    "aa_mode",
    "aa_strength",
    "shadow_quality",
    "grass_density",
    "volumetric_light",
    "water_reflection",
    "agx_tonemap",
]

class MmrV060Telemetry(TypedDict, total=False):
    csm_active: bool
    csm_casters: int
    pbr_stage1_ready: bool
    aa_mode: int
    grass_instances: int


SDK_VERSION: str  # 当前版本: 0.15.2
ABI_VERSION: int  # 当前 ABI: 1
CAPABILITIES: tuple[str, ...]  # 能力集: abi_v1, advanced_lighting_intz_dof, anim_hook, anim_hook_visual_interp, asset_async_simd_bleed, asset_bcn_negotiation, audio_spsc_lockfree, audio_stream_bgm_3d, d3d9_gpu_profile, d3d9_hdr_aces_bloom, d3d9_hub, d3d9_instancing_vat, d3d9_intz_scene_depth, d3d9_planb_world_replace, d3d9_render_takeover, d3d9_split_compare, d3d9_stateguard_mask_opt, d3d9_timestamp_nonblocking, dual_runtime, dx11_host_aot_37, dx11_mode3_300fps_turbo, env_compat_127a, env_compat_deep_diag, hostless_boot, imgui_overlay, jass_vm_bridge, linear_hdr, loading_screen_prewarm, mdx_glb_blend_vat_bake, mmr_dominant_chain_e9, mmr_http_async_tls, mmr_japi_unified, mmr_sync_0x6b, modern_assets_zstd, modern_audio_miniaudio, modern_fx_decal_hud, modern_fx_post_process, mpak_v1, planb_3d_lut_cas, planb_distortion_map, planb_dual_kawase_bloom, planb_ssao_contact, planb_water_terrain2, process_mutex, py_host, py_ro_buffer_view, render_thread_watchdog, spatial_engine_v1, spatial_engine_v2_simd, spatial_zerocopy_pod32, sync_diag_diff, sync_fpu_guard, u3d_gpu_instancing, u3d_live_editor_u5, u3d_render_engine_u1, u3d_render_engine_u2, u3d_render_engine_u25_aot, u3d_render_engine_u3, u3d_render_engine_u4, va_guard_laa_trim, va_vault_pagefile_2gb, vat_pbr_multiclip_lod, vfx_modern_4in1, vfx_v2_nextgen, w3ui_dark_sanctuary_ext, w3ui_hidpi_telemetry_hud

# ==================== D3D9Hub：D3D9 设备中心、GPU 画像与渲染接管 ====================
def mmr_d3d9_get_gpu_profile_json(buf: int, cap: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query D3D9 GPU vendor/caps/depth-ladder/takeover profile as JSON.（调用约定：cdecl）"""
    ...

def mmr_d3d9_get_pipeline_stats_json(buf: int, cap: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query Plan B mid-layer D3D9 draw interception, HDR RT, split-compare and GPU timing telemetry JSON.（调用约定：cdecl）"""
    ...

def mmr_d3d9_get_takeover_mode() -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return current render takeover mode (0/1/2).（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_get_depth_capture_stats(out_active: int, out_d3dfmt: int, out_w: int, out_h: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query active readable main-scene depth capture status, format and dimensions.（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_get_evict_managed_count() -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return cumulative D3D9 EvictManagedResources() invocations.（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_get_gpu_timing(out_timing: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query 40-byte non-blocking D3DQUERYTYPE_TIMESTAMP GPU latency and StateGuard reduction stats.（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_get_render_write_violations() -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return count of rejected snapshot writes attempted during render phase.（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_is_in_render_phase() -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return 1 when the current thread is inside the D3D9 hub render phase.（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_publish_render_snapshot(snap: int, instances: int, instance_count: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Publish a read-only frame snapshot into the wait-free S3 triple-buffer mailbox (rejected in render phase).（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_register_trim_handler(cb: int, user_data: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Register a render-thread GPU memory trim handler.（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_request_memory_trim(pressure_level: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Queue render-thread EvictManagedResources() and GPU trim handlers (throttled >=5s).（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_reset_match() -> None:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Clear match-scoped render snapshots, camera and takeover telemetry.（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_set_depth_capture_enabled(enabled: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Enable or disable Mode 2 readable INTZ/DF24 main-scene depth capture (Render-Only).（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_set_trim_throttle_ms(throttle_ms: int) -> None:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Configure minimum interval in milliseconds between GPU memory trims (default 5000).（调用约定：cdecl）"""
    ...

def mmr_d3d9_hub_unregister_trim_handler(handle: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Unregister a render-thread GPU memory trim handler.（调用约定：cdecl）"""
    ...

def mmr_d3d9_set_split_compare(split_x: float) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Set Plan B real-time split-screen compare divider (<=0 off, 0..1 left vanilla vs right Plan B).（调用约定：cdecl）"""
    ...

def mmr_d3d9_set_takeover_mode(mode: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Set render takeover mode (0=passthrough, 1=enhanced overlay, 2=full scene); returns 1 on success.（调用约定：cdecl）"""
    ...

def mmr_engine_d3d9_get_device() -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return active D3D9 device pointer address.（调用约定：cdecl）"""
    ...

def mmr_engine_d3d9_is_ex() -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return 1 when D3D9Ex device mode is active.（调用约定：cdecl）"""
    ...

def mmr_engine_d3d9_register_observer(event_mask: int, priority: int, cb: int, user_data: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Register a D3D9 frame lifecycle observer.（调用约定：cdecl）"""
    ...

def mmr_engine_d3d9_register_resource(desc: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Register a D3DPOOL_DEFAULT resource lifecycle descriptor.（调用约定：cdecl）"""
    ...

def mmr_engine_d3d9_unregister_observer(handle: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Unregister a D3D9 frame lifecycle observer.（调用约定：cdecl）"""
    ...

def mmr_engine_d3d9_unregister_resource(handle: int) -> int:
    """[D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Unregister a managed D3D9 resource.（调用约定：cdecl）"""
    ...

# ==================== JASS：JASS 虚拟机桥接 ====================
def mmr_engine_jass_parse_signature(sig: str, out_info: int) -> int:
    """[JASS | JASS 虚拟机桥接] Parse a JASS native signature descriptor.（调用约定：cdecl）"""
    ...

def mmr_engine_jass_reset_match() -> None:
    """[JASS | JASS 虚拟机桥接] Reset match-scoped JASS callback generation.（调用约定：cdecl）"""
    ...

# ==================== PyHost：嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥 ====================
def mmr_engine_py_exec(code_utf8: str) -> int:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Execute a UTF-8 Python snippet under the GIL.（调用约定：cdecl）"""
    ...

def mmr_engine_py_frame_pump() -> int:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Run throttled studio_bridge frame pump (stays alive when paused).（调用约定：cdecl）"""
    ...

def mmr_engine_py_get_reset_count() -> int:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Return cumulative completed match reset count.（调用约定：cdecl）"""
    ...

def mmr_engine_py_init(py_dll_path: int, py_home_dir: int, pump_interval_ms: int) -> int:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Dynamically initialize embedded PSF CPython 3.14 host without static python314.lib linkage.（调用约定：cdecl）"""
    ...

def mmr_engine_py_is_ready() -> int:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Return 1 when embedded Python host is initialized.（调用约定：cdecl）"""
    ...

def mmr_engine_py_mount_mpak(tag: str, buf: int, size: int) -> int:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Mount an in-memory MPAK v1 archive into _mmr_importer.（调用约定：cdecl）"""
    ...

def mmr_engine_py_run_entry(module_name: str) -> int:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Import and run the map entry module (default war3map).（调用约定：cdecl）"""
    ...

def mmr_engine_py_shutdown() -> None:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Shut down embedded CPython 3.14 host cleanly.（调用约定：cdecl）"""
    ...

def mmr_engine_py_unmount_all_mpaks() -> None:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Unmount all mounted MPAK archives.（调用约定：cdecl）"""
    ...

def mmr_py_host_create_ro_buffer_view(buf_name: str, ptr: int, byte_size: int, elem_size: int, elem_count: int, fmt_code: str) -> int:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Register a generation-tagged read-only zero-copy SoA memoryview buffer handle for Python.（调用约定：cdecl）"""
    ...

def mmr_py_host_get_mem_stats_json(buf: int, cap: int) -> int:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Query CPython 3.14 high-2GB arena allocator and trim telemetry as JSON.（调用约定：cdecl）"""
    ...

def mmr_py_host_trim_memory(pressure_level: int) -> int:
    """[PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Queue a simulation-safepoint Python GC & cache trim request for pressure_level (0..3).（调用约定：cdecl）"""
    ...

# ==================== MmrJapi：1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK ====================
def mmr_engine_japi_api_count() -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return total number of unified pure MMR JAPI functions (838).（调用约定：cdecl）"""
    ...

def mmr_engine_japi_get_tick_interval() -> float:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return calibrated deterministic game tick interval in seconds (default 0.01).（调用约定：cdecl）"""
    ...

def mmr_engine_japi_has_api(func_name: str) -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 when a pure MMR JAPI name is supported.（调用约定：cdecl）"""
    ...

def mmr_engine_japi_install_127a() -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Install verified 1.27a pure MMR JAPI, 0x6B sync and match-teardown hooks.（调用约定：cdecl）"""
    ...

def mmr_engine_japi_slk_load_binary(buf: int, size: int, has_level_col: int) -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Load binary War3 object table (w3u/w3t/w3b/w3d/w3a/w3h/w3q) into global SLK store.（调用约定：cdecl）"""
    ...

def mmr_japi_get_host_policy() -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return active host sovereignty policy (0=dominant, 1=standalone, 2=defer).（调用约定：cdecl）"""
    ...

def mmr_japi_is_defer_effective() -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 only when explicit conservative host defer policy (mode 2) is active; 0 in default MMR-dominant mode.（调用约定：cdecl）"""
    ...

def mmr_japi_set_host_policy(mode: int) -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Set host sovereignty policy (0=MMR dominant default, 1=force standalone, 2=conservative defer); 0 ok, -1 invalid.（调用约定：cdecl）"""
    ...

def mmr_japi_should_defer_to_host(func_name: str) -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 when an API should defer to the host platform under mode 2.（调用约定：cdecl）"""
    ...

def mmr_japi_snapshot_collect_units(handles: int, count: int, out_buf: int, out_cap: int) -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Batch zero-copy read of War3 1.27a CUnit state into 32-byte mmr_unit_snapshot_pod_t array.（调用约定：cdecl）"""
    ...

def mmr_japi_snapshot_collect_units_ex(handles: int, count: int, out_buf: int, out_cap: int, out_valid_count: int) -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Extended batch 32-byte CUnit snapshot collector additionally reporting valid unit count.（调用约定：cdecl）"""
    ...

def mmr_japi_snapshot_is_live_mode() -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 when verified live War3 1.27a CUnit memory snapshot mode is active, 0 otherwise.（调用约定：cdecl）"""
    ...

def mmr_japi_snapshot_set_mock_reader(reader: int, user_data: int) -> None:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Register or clear offline CUnit snapshot mock reader callback (ignored when live 1.27a memory is active).（调用约定：cdecl）"""
    ...

def mmr_japi_sync_get_stats_json(buf: int, cap: int) -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Query native 0x6B sync TX/RX/CRC/queue telemetry counters as JSON.（调用约定：cdecl）"""
    ...

def mmr_japi_sync_rx_packet_raw(sender_slot: int, cache_name: str, mission_key: str, key: str, val: int) -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Feed raw 0x6B wire fields directly into the C reassembler path (offline/self-test injection).（调用约定：cdecl）"""
    ...

def mmr_japi_sync_send_bytes(key: str, data: int, byte_len: int, priority: int) -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Queue a NUL-safe raw binary payload (up to 65535B) for native 0x6B sync broadcast.（调用约定：cdecl）"""
    ...

def mmr_japi_sync_set_rx_callback(cb: int, user_data: int) -> None:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Register or clear direct zero-copy binary RX callback invoked on 0x6B reassembly completion.（调用约定：cdecl）"""
    ...

def mmr_japi_sync_tick_flush() -> int:
    """[MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Drain queued 0x6B priority TX chunks under <=512B wire-byte tick budget and dual token buckets.（调用约定：cdecl）"""
    ...

# ==================== InlineHook：x86 链式内联钩子与非 LIFO 兼容诊断 ====================
def mmr_inline_hook_get_chained_install_count() -> int:
    """[InlineHook | x86 链式内联钩子与非 LIFO 兼容诊断] Return count of cooperative chained E9/hotpatch inline hook installations.（调用约定：cdecl）"""
    ...

def mmr_inline_hook_get_non_lifo_bypass_count() -> int:
    """[InlineHook | x86 链式内联钩子与非 LIFO 兼容诊断] Return count of Non-LIFO inline hook uninstalls switched to atomic bypass relay.（调用约定：cdecl）"""
    ...

# ==================== EnvCompat：War3 多版本指纹与 KK 对战平台环境探测 ====================
def mmr_env_detect() -> int:
    """[EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Re-probe War3 version fingerprint and host platform; return MMR_ENV_* flags.（调用约定：cdecl）"""
    ...

def mmr_env_get_compat_json(buf: int, cap: int) -> int:
    """[EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Query War3 version fingerprint and KK/YDWE/DzAPI/overlay compatibility as JSON.（调用约定：cdecl）"""
    ...

def mmr_env_get_deep_diag_json(buf: int, cap: int) -> int:
    """[EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Query read-only KK/OBS/RTSS/ReShade/DXVK overlay and 12-anchor deep compatibility diagnostics JSON.（调用约定：cdecl）"""
    ...

def mmr_env_get_flags() -> int:
    """[EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Return cached MMR_ENV_* environment compatibility flags.（调用约定：cdecl）"""
    ...

# ==================== VaVault：2GB 非 LAA 页文件冷备份泄洪池 ====================
def mmr_va_vault_free(vault_handle: int) -> int:
    """[VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Release a VaVault cold blob handle.（调用约定：cdecl）"""
    ...

def mmr_va_vault_get_size(vault_handle: int) -> int:
    """[VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Query byte size of a VaVault generation-tagged handle (0 if invalid/freed).（调用约定：cdecl）"""
    ...

def mmr_va_vault_get_stats_json(buf: int, cap: int) -> int:
    """[VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Query Wait-Free VaVault pagefile commitment and mapped-view telemetry JSON.（调用约定：cdecl）"""
    ...

def mmr_va_vault_put(data: int, byte_size: int, lifetime: int) -> int:
    """[VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Spill cold non-sensitive visual data into anonymous pagefile VaVault with 0 bytes resident VA.（调用约定：cdecl）"""
    ...

def mmr_va_vault_read(vault_handle: int, rel_offset: int, dst: int, byte_len: int) -> int:
    """[VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Read cold payload from VaVault via transient 64 KiB-aligned sliding mapping window.（调用约定：cdecl）"""
    ...

def mmr_va_vault_trim_memory(pressure_level: int) -> int:
    """[VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Apply VA-Guard pressure level (0..3) to VaVault sliding window and reclaim empty chunks.（调用约定：cdecl）"""
    ...

# ==================== VAGuard：32 位 LAA 虚拟地址水位监控与长局压力瘦身 ====================
def mmr_va_guard_alloc_high(size: int) -> int:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Allocate VirtualAlloc memory preferring high 2GB (MEM_TOP_DOWN) when LAA is active.（调用约定：cdecl）"""
    ...

def mmr_va_guard_free_high(ptr: int) -> None:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Free a block previously allocated by mmr_va_guard_alloc_high.（调用约定：cdecl）"""
    ...

def mmr_va_guard_get_level() -> int:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Return current VA pressure level (0=NORMAL, 1=WARN, 2=HIGH, 3=CRITICAL).（调用约定：cdecl）"""
    ...

def mmr_va_guard_get_stats_json(buf: int, cap: int) -> int:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Query VA-Guard LAA status, low-2GB free block, pressure level and trim telemetry as JSON.（调用约定：cdecl）"""
    ...

def mmr_va_guard_init() -> int:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Initialize 32-bit LAA virtual-address pressure monitor and trim callback bus.（调用约定：cdecl）"""
    ...

def mmr_va_guard_is_laa() -> int:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Return 1 when process has 4GB Large-Address-Aware (>2GB) virtual address space.（调用约定：cdecl）"""
    ...

def mmr_va_guard_register_trim_cb(name: str, cb: int, ctx: int) -> int:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Register a named memory-pressure trim callback.（调用约定：cdecl）"""
    ...

def mmr_va_guard_reset_match() -> None:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Reset match-scoped VA pressure state back to L0 NORMAL.（调用约定：cdecl）"""
    ...

def mmr_va_guard_shutdown() -> None:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Shut down VA-Guard pressure monitor and drain active trim callbacks.（调用约定：cdecl）"""
    ...

def mmr_va_guard_tick_fast() -> int:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] 1Hz lock-free throttled VA pressure sample & hysteresis trim dispatcher.（调用约定：cdecl）"""
    ...

def mmr_va_guard_unregister_trim_cb(name: str) -> int:
    """[VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Unregister a named memory-pressure trim callback.（调用约定：cdecl）"""
    ...

# ==================== MdxAlgo：MDX 骨骼蒙皮与批量视锥 LOD 算法 ====================
def mmr_mdx_bake_multi_clip_bone_vat(model: int, clip_indices: int, clip_count: int, frames_per_clip: int, out_mat3x4_frames: int, max_floats: int, out_bone_count: int, out_total_frames: int) -> int:
    """[MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Bake multiple skeletal animation clips into a contiguous row-major 3x4 bone matrix VAT buffer.（调用约定：cdecl）"""
    ...

def mmr_mdx_cull_and_lod_batch(frustum_planes: int, camera_xyz: int, lod_dist_sq: int, max_cull_dist_sq: float, aabbs_6f: int, count: int, out_lod_tier: int) -> int:
    """[MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] 4-wide SSE2 batch frustum culling and exact double squared-distance LOD tiering.（调用约定：cdecl）"""
    ...

def mmr_mdx_destroy(model: int) -> None:
    """[MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Destroy a model handle returned by mmr_mdx_parse_memory.（调用约定：cdecl）"""
    ...

def mmr_mdx_eval_lod_q16_batch(cam_x_q16: int, cam_y_q16: int, cam_z_q16: int, thresholds_sq_q16: int, max_cull_dist_sq_q16: int, positions_xyz_q16: int, count: int, out_lod_tier: int) -> int:
    """[MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Pure-integer Q16.16 4-wide SSE2 deterministic distance-squared LOD tiering.（调用约定：cdecl）"""
    ...

def mmr_mdx_eval_pose_blend(model: int, seq_a: int, time_a_ms: float, seq_b: int, time_b_ms: float, blend_alpha: float, out_mat4x4: int, max_bones: int) -> int:
    """[MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Evaluate shortest-arc SLERP dual-clip bone pose cross-fade with zero per-frame heap alloc.（调用约定：cdecl）"""
    ...

def mmr_mdx_eval_skinned_mesh_blend(model: int, mesh_index: int, seq_a: int, time_a_ms: float, seq_b: int, time_b_ms: float, blend_alpha: float, out_xyz_3f: int, max_verts: int) -> int:
    """[MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Evaluate skinned vertex positions for a dual-clip blended skeletal pose.（调用约定：cdecl）"""
    ...

def mmr_mdx_get_material_textures(model: int, material_index: int, out_diffuse_tex: int, out_normal_tex: int, out_emissive_tex: int, out_base_color: int) -> int:
    """[MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Query diffuse, normal and emissive texture indices plus base color factor for a model material.（调用约定：cdecl）"""
    ...

def mmr_mdx_get_merged_mesh_geometry(model: int, out_pos_norm_uv: int, max_verts: int, out_vert_count: int, out_indices: int, max_indices: int, out_index_count: int, out_primary_tex_index: int) -> int:
    """[MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Merge all model submeshes into a single interleaved vertex/index stream.（调用约定：cdecl）"""
    ...

def mmr_mdx_get_mesh_geometry(model: int, mesh_index: int, out_pos_norm_uv: int, max_verts: int, out_vert_count: int, out_indices: int, max_indices: int, out_index_count: int) -> int:
    """[MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Extract read-only interleaved static mesh vertices (8 floats/vert) and uint32 triangle indices.（调用约定：cdecl）"""
    ...

def mmr_mdx_parse_memory(data: int, byte_len: int, out_model: int) -> int:
    """[MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Parse a .glb or .mdx model from memory with bounded anti-DoS budget.（调用约定：cdecl）"""
    ...

# ==================== VfxSystem：四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk） ====================
def mmr_vfx_beam_set_bezier(beam_id: int, ctrl_x: float, ctrl_y: float, ctrl_z: float, taper_end: float, ghost_fade_sec: float) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Configure quadratic Bezier curve, taper and crossfade ghost duration on an active 3D beam.（调用约定：cdecl）"""
    ...

def mmr_vfx_beam_update_endpoints(beam_id: int, sx: float, sy: float, sz: float, ex: float, ey: float, ez: float) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Update start and end world positions of an active 3D beam or lightning bolt.（调用约定：cdecl）"""
    ...

def mmr_vfx_clear_all() -> None:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Clear all active VFX particles, emitters, ribbons, beams and asset instances.（调用约定：cdecl）"""
    ...

def mmr_vfx_emitter_burst(emitter_id: int, count: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Trigger an immediate particle burst on an active VFX emitter.（调用约定：cdecl）"""
    ...

def mmr_vfx_emitter_set_ext(ext: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Attach 116-byte v2 extension (render mode, shape, Curl Noise, terrain bounce, dissolve, distortion, auto-light, sub-emitter) to an emitter.（调用约定：cdecl）"""
    ...

def mmr_vfx_emitter_set_transform(emitter_id: int, x: float, y: float, z: float, yaw: float) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Update an active VFX emitter world position and yaw orientation.（调用约定：cdecl）"""
    ...

def mmr_vfx_get_stats_json(buf: int, cap: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Query Wait-Free VFX active particle/ribbon/beam/asset counts and step latency JSON.（调用约定：cdecl）"""
    ...

def mmr_vfx_load_asset_memory(tag: str, bytes_ptr: int, byte_len: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Load a composite .mmrfx JSON or Effekseer .efk/.efkefc VFX asset from memory (<=4 MiB).（调用约定：cdecl）"""
    ...

def mmr_vfx_register_texture_memory(tag: str, bytes_ptr: int, byte_len: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Decode and register a custom VFX texture (PNG/WebP/DDS/TGA) from memory.（调用约定：cdecl）"""
    ...

def mmr_vfx_ribbon_create(desc: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Create a 3D blade-arc Catmull-Rom or projectile camera-facing ribbon trail (52-byte desc).（调用约定：cdecl）"""
    ...

def mmr_vfx_ribbon_destroy(ribbon_id: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Destroy a 3D ribbon trail handle.（调用约定：cdecl）"""
    ...

def mmr_vfx_ribbon_push_blade(ribbon_id: int, base_x: float, base_y: float, base_z: float, tip_x: float, tip_y: float, tip_z: float) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Append a dual-anchor sword blade base+tip sample to a 3D ribbon arc.（调用约定：cdecl）"""
    ...

def mmr_vfx_ribbon_push_point(ribbon_id: int, x: float, y: float, z: float, width_override: float) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Append a single camera-facing projectile sample point to a 3D ribbon trail.（调用约定：cdecl）"""
    ...

def mmr_vfx_ribbon_push_sample(ribbon_id: int, ax: float, ay: float, az: float, bx: float, by: float, bz: float, width_override: float) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Append a world-space point or dual-anchor blade sample to a 3D ribbon trail.（调用约定：cdecl）"""
    ...

def mmr_vfx_set_auto_light_enabled(enabled: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Enable or disable automatic dynamic point light submission from bright VFX.（调用约定：cdecl）"""
    ...

def mmr_vfx_set_distortion_enabled(enabled: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Enable or disable screen-space distortion quad submission from VFX.（调用约定：cdecl）"""
    ...

def mmr_vfx_set_terrain_height_enabled(enabled: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Enable or disable terrain height collision bounce for VFX particles.（调用约定：cdecl）"""
    ...

def mmr_vfx_spawn_asset(asset_id: int, x: float, y: float, z: float, yaw: float, scale: float) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a multi-layer composite .mmrfx or .efk VFX instance at a world transform.（调用约定：cdecl）"""
    ...

def mmr_vfx_spawn_beam(desc: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a 3D procedural energy beam or fractal branching lightning bolt (76-byte desc).（调用约定：cdecl）"""
    ...

def mmr_vfx_spawn_chain_lightning(desc: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a 92-byte multi-hop chain lightning bolt (A->B->C->D) with Bezier bend, ghost fade, impact sparks and auto dynamic lights.（调用约定：cdecl）"""
    ...

def mmr_vfx_spawn_emitter(desc: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a GPU soft-flipbook particle emitter (140-byte mmr_vfx_emitter_desc_t).（调用约定：cdecl）"""
    ...

def mmr_vfx_spawn_particles(desc: int, count: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Directly spawn one-shot burst particles from a 140-byte emitter descriptor.（调用约定：cdecl）"""
    ...

def mmr_vfx_spawn_ring(desc: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a true 3D Ring shockwave/magic-circle geometry instance (96-byte desc).（调用约定：cdecl）"""
    ...

def mmr_vfx_stop_asset_instance(instance_id: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop a spawned composite .mmrfx/.efk VFX asset instance by handle.（调用约定：cdecl）"""
    ...

def mmr_vfx_stop_beam(beam_id: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop an active 3D beam or lightning bolt by handle.（调用约定：cdecl）"""
    ...

def mmr_vfx_stop_emitter(emitter_id: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop an active particle emitter by handle.（调用约定：cdecl）"""
    ...

def mmr_vfx_stop_ring(ring_id: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop an active 3D Ring VFX instance by handle.（调用约定：cdecl）"""
    ...

def mmr_vfx_trim_memory(pressure_level: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Apply VA-Guard pressure level (0..3) to trim cold VFX textures and assets (<=12 MiB cap).（调用约定：cdecl）"""
    ...

def mmr_vfx_unload_asset(asset_id: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Unload a previously loaded VFX composite asset.（调用约定：cdecl）"""
    ...

def mmr_vfx_unregister_texture(tex_id: int) -> int:
    """[VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Unregister a custom VFX texture by handle.（调用约定：cdecl）"""
    ...

# ==================== AdvancedLighting：高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾） ====================
def mmr_fx_adv_add_heat_emitter(emitter: int) -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Upsert a localized heat haze screen-space distortion emitter (max 64).（调用约定：cdecl）"""
    ...

def mmr_fx_adv_eval_day_night(time_of_day: float, out_state: int) -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Evaluate continuous 24-hour sun direction, ambient light and atmospheric fog state.（调用约定：cdecl）"""
    ...

def mmr_fx_adv_get_config(out_cfg: int) -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Read current advanced lighting configuration.（调用约定：cdecl）"""
    ...

def mmr_fx_adv_get_stats(out_stats: int) -> None:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Query advanced lighting hardware tier, shader and reset telemetry.（调用约定：cdecl）"""
    ...

def mmr_fx_adv_get_stats_json(buf: int, cap: int) -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Query advanced lighting telemetry counters as JSON.（调用约定：cdecl）"""
    ...

def mmr_fx_adv_init() -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Initialize tiered INTZ/R16F/APPROX DoF, heat haze, directional shadow and day-night fog subsystem.（调用约定：cdecl）"""
    ...

def mmr_fx_adv_probe_depth_tier(device: int, msaa_active: int) -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Probe active D3D9 device for INTZ / MRT R16F / APPROX depth tier with MSAA fallback.（调用约定：cdecl）"""
    ...

def mmr_fx_adv_remove_heat_emitter(id: int) -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Remove an active heat haze emitter by ID.（调用约定：cdecl）"""
    ...

def mmr_fx_adv_remove_point_light(light_id: int) -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Remove a dynamic point light by id (id=0 clears all lights).（调用约定：cdecl）"""
    ...

def mmr_fx_adv_render_d3d9(device: int, dt: float) -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Execute StateBlock-guarded advanced lighting passes on the active D3D9 device.（调用约定：cdecl）"""
    ...

def mmr_fx_adv_reset_match() -> None:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Clear active heat haze emitters and frame counters on match reset.（调用约定：cdecl）"""
    ...

def mmr_fx_adv_set_config(cfg: int) -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Update advanced lighting DoF, heat haze, optional shadow map and day-night configuration.（调用约定：cdecl）"""
    ...

def mmr_fx_adv_set_force_depth_tier(tier: int) -> None:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Override depth tier selection (0=auto, 1=INTZ, 2=R16F, 3=APPROX).（调用约定：cdecl）"""
    ...

def mmr_fx_adv_set_point_light(light: int) -> int:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Upsert a 40-byte dynamic world/screen point light for Plan B Mode 2 lighting (max 64).（调用约定：cdecl）"""
    ...

def mmr_fx_adv_shutdown() -> None:
    """[AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Shut down advanced lighting subsystem and release all D3D9 targets and shaders.（调用约定：cdecl）"""
    ...

# ==================== SyncDiag：联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断 ====================
def mmr_sync_assert_sim_thread(op_name: str) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return 1 on simulation thread; 0 and record RENDER_THREAD_MUTATION when called during render phase.（调用约定：cdecl）"""
    ...

def mmr_sync_beacon_decode(in_buf: int, in_len: int, out_beacon: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Decode an exact 16-byte little-endian sync checkpoint beacon into mmr_sync_beacon_t (returns 1 on success).（调用约定：cdecl）"""
    ...

def mmr_sync_beacon_encode(beacon: int, out_buf: int, out_cap: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Encode a 16-byte deterministic sync checkpoint beacon into little-endian wire bytes (returns 16 on success).（调用约定：cdecl）"""
    ...

def mmr_sync_diag_begin_frame(tick: int, rng_seed: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Start recording a deterministic tick frame with initial RNG seed.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_compare_peer_frame(tick: int, peer_combined_hash64: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Compare buffered tick combined hash against peer digest (1=match, 0=desync latched, -1=evicted).（调用约定：cdecl）"""
    ...

def mmr_sync_diag_compare_peer_frame_ex(tick: int, peer_combined_hash64: int, peer_rng_hash64: int, peer_rng_calls: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Compare peer frame digest and classify RNG_DIVERGENCE vs HASH_MISMATCH.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_end_frame(game_checksum32: int, spatial_checksum64: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Finalize the active frame, store in the 256-frame ring and return combined FNV-1a 64-bit hash.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_export_snapshot_json(buf: int, cap: int, last_n_frames: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Export last N buffered frames and events as JSON for Studio Desync Diff Diagnoser (-1 if cap too small).（调用约定：cdecl）"""
    ...

def mmr_sync_diag_get_divergence_info(out_info: int, struct_size: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query 64-byte latched multi-slot beacon divergence summary with struct_size ABI handshake.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_get_divergence_json(buf: int, cap: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Export latched multi-slot beacon divergence and frozen diagnostic ring report as compact JSON.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_get_local_slot() -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return configured local player slot index (0..11) for desync beacon sentinel.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_get_stats(out_stats: int) -> None:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query sync diagnostic frame count, total events and first diverged tick.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_get_stats_ex(out_stats: int, struct_size: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query 56-byte extended sync diagnostics (fpu_drift_count, render_mutation_violations, root cause).（调用约定：cdecl）"""
    ...

def mmr_sync_diag_get_stats_json(buf: int, cap: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query sync diagnostic telemetry counters as JSON.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_ingest_peer_beacon(sender_slot: int, buf16: int, byte_len: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Ingest a peer 16-byte checkpoint beacon and detect out-of-order frame divergence (2=matched, 1=stored, 0=diverged, -1=err).（调用约定：cdecl）"""
    ...

def mmr_sync_diag_init() -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Initialize 256-frame multiplayer desync diagnostic ring buffer.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_is_enabled() -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return 1 when multiplayer desync recording is enabled.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_record_event(tag: str, arg0: int, arg1: int, arg2: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Record one sanitized sync event (up to 32 per frame) into the active frame.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_record_local_beacon(frame_idx: int, state_hash: int, rng_lo: int, entity_count: int, flags: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Record local player checkpoint beacon into 12-slot x 16-frame sentinel (2=matched, 1=stored, 0=diverged, -1=err).（调用约定：cdecl）"""
    ...

def mmr_sync_diag_record_rng(rng_value: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Fold one sampled random value into the current frame FNV-1a 64-bit RNG stream hash.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_reset_match() -> None:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Clear buffered sync frames, events and divergence latches on match reset.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_root_cause_name(cause_code: int) -> str:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return canonical root-cause identifier (NONE/FPU_CW_DRIFT/RENDER_THREAD_MUTATION/HASH_MISMATCH/RNG_DIVERGENCE).（调用约定：cdecl）"""
    ...

def mmr_sync_diag_set_enabled(enabled: int) -> None:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Enable or disable per-frame desync diagnostic recording (zero-impact when disabled).（调用约定：cdecl）"""
    ...

def mmr_sync_diag_set_local_slot(local_slot: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Configure local player slot index (0..11) for multi-slot desync beacon sentinel.（调用约定：cdecl）"""
    ...

def mmr_sync_diag_shutdown() -> None:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Shut down multiplayer desync diagnostic subsystem.（调用约定：cdecl）"""
    ...

def mmr_sync_enter_det_tick(out_prev: int) -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Lock x87 53-bit RN-even and canonical MXCSR for a deterministic tick; records drift.（调用约定：cdecl）"""
    ...

def mmr_sync_is_render_thread_phase() -> int:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return 1 when the current thread is inside render phase.（调用约定：cdecl）"""
    ...

def mmr_sync_leave_det_tick(prev: int) -> None:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Restore caller x87/MXCSR state saved by mmr_sync_enter_det_tick.（调用约定：cdecl）"""
    ...

def mmr_sync_set_render_thread_phase(in_render: int) -> None:
    """[SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Enter/leave render phase on the current thread (nesting-aware TLS).（调用约定：cdecl）"""
    ...

# ==================== Spatial：C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕 ====================
def mmr_spatial_bulk_sync_units(units: int, count: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Transactionally replace unit positions from a flat array and rebuild the spatial grid.（调用约定：cdecl）"""
    ...

def mmr_spatial_destroy_projectile(id: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Destroy an active zero-Handle projectile by ID.（调用约定：cdecl）"""
    ...

def mmr_spatial_export_render_instances(out_instances: int, max_instances: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Copy strictly read-only render instance snapshot (never mutates simulation).（调用约定：cdecl）"""
    ...

def mmr_spatial_export_render_instances_32b(out_pod32: int, max_count: int, archetype_filter: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Zero-copy 32-byte POD pack of active units (0xFFFFFFFF=ALL, unaligned-safe, wait-free vs sim).（调用约定：cdecl）"""
    ...

def mmr_spatial_export_render_instances_32b_interp(out_pod32: int, max_count: int, archetype_filter: int, alpha: float) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Wait-free unaligned-safe 32-byte POD interpolated render export with archetype filter and teleport snap.（调用约定：cdecl）"""
    ...

def mmr_spatial_export_render_instances_interp(out_instances: int, max_instances: int, alpha: float) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Wait-free read-only logic-render interpolated snapshot export with shortest-arc yaw and teleport anti-streaking.（调用约定：cdecl）"""
    ...

def mmr_spatial_get_api_table() -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Return versioned C function pointer table for Cython PyCapsule zero-ctypes calls.（调用约定：cdecl）"""
    ...

def mmr_spatial_get_hit_event_buffer(out_ptr: int, out_stride: int, out_capacity: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose persistent flat hit-event POD buffer for zero-copy Python memoryview.（调用约定：cdecl）"""
    ...

def mmr_spatial_get_perf_stats(out_stats: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Query 96-byte spatial v2 performance and determinism telemetry struct.（调用约定：cdecl）"""
    ...

def mmr_spatial_get_perf_stats_json(buf: int, cap: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Query spatial v2 throughput, SIMD state and 64-bit state hash as JSON.（调用约定：cdecl）"""
    ...

def mmr_spatial_get_projectile_buffer(out_ptr: int, out_stride: int, out_capacity: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose persistent flat projectile POD buffer for zero-copy Python memoryview.（调用约定：cdecl）"""
    ...

def mmr_spatial_get_render_instance_buffer(out_ptr: int, out_count: int, out_stride: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose zero-copy read-only render instance mailbox buffer.（调用约定：cdecl）"""
    ...

def mmr_spatial_get_simd_mode() -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Return 1 when SSE2 batch path is active.（调用约定：cdecl）"""
    ...

def mmr_spatial_get_stats_json(buf: int, cap: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Query spatial engine telemetry and sync checksum as JSON.（调用约定：cdecl）"""
    ...

def mmr_spatial_get_sync_checksum() -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Return deterministic 64-bit FNV-1a spatial sync checksum (low 32 bits in JASS).（调用约定：cdecl）"""
    ...

def mmr_spatial_get_unit_buffer(out_ptr: int, out_stride: int, out_capacity: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose persistent flat unit POD buffer for zero-copy Python memoryview.（调用约定：cdecl）"""
    ...

def mmr_spatial_init(cfg: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Initialize deterministic 2D spatial grid and zero-Handle projectile engine.（调用约定：cdecl）"""
    ...

def mmr_spatial_mark_unit_teleport(entity_id: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Mark a spatial entity as teleported so next logic-render interpolation snaps cleanly without streaking.（调用约定：cdecl）"""
    ...

def mmr_spatial_pick_nearest_local(x: float, y: float, out_handle: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Local read-only nearest unit pick that never mutates sync state.（调用约定：cdecl）"""
    ...

def mmr_spatial_query_circle_sync(x: float, y: float, radius: float, out_handles: int, cap: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic sync circle query returning ascending HandleID list.（调用约定：cdecl）"""
    ...

def mmr_spatial_query_cone(cx_q16: int, cy_q16: int, radius_q16: int, yaw_q16: int, half_angle_q16: int, team_mask: int, exclude_entity: int, filter_flags: int, out_hits: int, max_hits: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16/int64 circular sector (cone) query sorted by (dist_sq_q16, entity_id).（调用约定：cdecl）"""
    ...

def mmr_spatial_query_cone_sync(x: float, y: float, radius: float, angle: float, arc: float, out_handles: int, cap: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic sync cone query returning ascending HandleID list.（调用约定：cdecl）"""
    ...

def mmr_spatial_query_local_readonly(x: float, y: float, radius: float, out_handles: int, cap: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Local read-only circle query for UI/hover that never mutates sync state.（调用约定：cdecl）"""
    ...

def mmr_spatial_query_obb(cx_q16: int, cy_q16: int, half_len_q16: int, half_wid_q16: int, yaw_q16: int, team_mask: int, exclude_entity: int, filter_flags: int, out_hits: int, max_hits: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16/int64 rotated rectangle (OBB) query sorted by (dist_sq_q16, entity_id).（调用约定：cdecl）"""
    ...

def mmr_spatial_query_radius_batch(queries: int, query_count: int, out_hits: int, max_total_hits: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic batch AoE radius queries emitting (query_idx, entity_id, dist_sq_q16).（调用约定：cdecl）"""
    ...

def mmr_spatial_query_rect_sync(x0: float, y0: float, x1: float, y1: float, out_handles: int, cap: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic sync AABB query returning ascending HandleID list.（调用约定：cdecl）"""
    ...

def mmr_spatial_rebuild_grid() -> None:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Rebuild the uniform 2D spatial grid explicitly.（调用约定：cdecl）"""
    ...

def mmr_spatial_remove_unit(handle_id: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Remove a unit from the spatial index by HandleID.（调用约定：cdecl）"""
    ...

def mmr_spatial_reset_match() -> None:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Clear all spatial units, projectiles, hit rings and sync checksum on match reset.（调用约定：cdecl）"""
    ...

def mmr_spatial_set_simd_mode(enable: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Enable or disable SSE2 batch path (bit-exact with scalar path).（调用约定：cdecl）"""
    ...

def mmr_spatial_shutdown() -> None:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Shut down spatial and projectile engine.（调用约定：cdecl）"""
    ...

def mmr_spatial_spawn_projectile(proj: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Spawn a zero-Handle projectile into the C simulation pool.（调用约定：cdecl）"""
    ...

def mmr_spatial_step_projectiles(dt: float, out_hits: int, max_hits: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Step all projectiles deterministically and emit sorted collision events.（调用约定：cdecl）"""
    ...

def mmr_spatial_step_projectiles_batch(projs: int, proj_count: int, dt_q16: int, out_hits: int, max_hits: int, out_state_hash: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic batch projectile/homing step with grid collision; returns hit count.（调用约定：cdecl）"""
    ...

def mmr_spatial_step_projectiles_ccd(projs: int, proj_count: int, dt_q16: int, out_hits: int, max_hits: int, out_state_hash: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16 swept-capsule CCD projectile step sorted by (t_hit_q16, entity_id, proj_idx) with zero tunneling.（调用约定：cdecl）"""
    ...

def mmr_spatial_step_units_kinematics_batch(units: int, count: int, params: int, out_state_hash: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16 batch unit movement, separation and bounds clamp; returns processed count.（调用约定：cdecl）"""
    ...

def mmr_spatial_sweep_move(mover_entity_id: int, start_x_q16: int, start_y_q16: int, dx_q16: int, dy_q16: int, radius_q16: int, unit_team_mask: int, sweep_flags: int, obstacles: int, obstacle_count: int, terrain_cb: int, terrain_user_data: int, out_result: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16 swept-circle movement against obstacles, units, bounds and optional terrain blocker.（调用约定：cdecl）"""
    ...

def mmr_spatial_upsert_unit(unit: int) -> int:
    """[Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Insert or update a unit in the deterministic spatial index.（调用约定：cdecl）"""
    ...

# ==================== HttpClient：异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞） ====================
def mmr_http_cancel(req_id: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Cancel a pending or in-flight HTTPS request immediately and abort active I/O or retry backoff.（调用约定：cdecl）"""
    ...

def mmr_http_flush(max_wait_ms: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Wait up to max_wait_ms (clamped 0..5000) for current-match HTTPS requests to finish; returns remaining pending count.（调用约定：cdecl）"""
    ...

def mmr_http_get_stats_json(buf: int, cap: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Query async HTTPS pool telemetry counters as compact JSON.（调用约定：cdecl）"""
    ...

def mmr_http_get_status(req_id: int, out_meta: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Query request state (0=not found, 1=pending, 2=completed, 3=cancelled) and fill 48-byte mmr_http_response_meta_t.（调用约定：cdecl）"""
    ...

def mmr_http_init(cfg: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Initialize async WinHTTP TLS worker pool with optional 48-byte mmr_http_config_t (NULL uses safe defaults).（调用约定：cdecl）"""
    ...

def mmr_http_poll_ready(out_req_id: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Pop one completed or cancelled HTTPS request ID without blocking the game main thread.（调用约定：cdecl）"""
    ...

def mmr_http_read_response_body(req_id: int, out_buf: int, out_cap: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Copy completed HTTPS response body bytes into caller buffer (pass NULL to query exact byte length).（调用约定：cdecl）"""
    ...

def mmr_http_read_response_headers(req_id: int, out_buf: int, out_cap: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Copy completed UTF-8 response headers into caller buffer (pass NULL to query byte length excluding NUL).（调用约定：cdecl）"""
    ...

def mmr_http_release(req_id: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Release completed or cancelled HTTPS request slot and free response buffers.（调用约定：cdecl）"""
    ...

def mmr_http_reset_match() -> None:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Cancel match-scoped HTTPS requests, drop pending results, clear host allowlist, and reset rate limiter.（调用约定：cdecl）"""
    ...

def mmr_http_set_allowed_hosts(csv_hosts: str) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Set comma-separated allowed HTTPS hosts (exact or *.domain.com wildcard); NULL or empty clears the allowlist.（调用约定：cdecl）"""
    ...

def mmr_http_set_config(cfg: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Update async HTTPS timeouts, retry limits, token-bucket rate limits, payload caps, and localhost security flags.（调用约定：cdecl）"""
    ...

def mmr_http_shutdown() -> None:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Cancel in-flight HTTPS requests, join worker threads, and unload WinHTTP cleanly.（调用约定：cdecl）"""
    ...

def mmr_http_submit(method: str, url: str, headers_utf8: str, body: int, body_len: int, timeout_ms: int, flags: int) -> int:
    """[HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Submit a non-blocking HTTPS request (GET/POST/PUT/DELETE/PATCH/HEAD) with custom headers and return positive req_id or negative error.（调用约定：cdecl）"""
    ...

# ==================== Audio：独立 5 轨无锁 SPSC 流式音频与 3D 空间音效 ====================
def mmr_audio_bgm_play(path: str, fade_in_ms: int, loop_start_ms: int, loop_end_ms: int) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Crossfade and loop a streaming BGM track with custom loop points.（调用约定：cdecl）"""
    ...

def mmr_audio_bgm_stop(fade_out_ms: int) -> None:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Fade out and stop active BGM tracks.（调用约定：cdecl）"""
    ...

def mmr_audio_get_bus_volume(bus: int) -> float:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Get current linear gain for an audio bus.（调用约定：cdecl）"""
    ...

def mmr_audio_get_diag_json(buf: int, cap: int) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Query lock-free audio backend health and SPSC ring diagnostics as JSON.（调用约定：cdecl）"""
    ...

def mmr_audio_get_stats(out_stats: int) -> None:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Query active audio voice counts, bus gains and VFS streaming counters.（调用约定：cdecl）"""
    ...

def mmr_audio_init(config: int) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Initialize 5-bus miniaudio streaming audio subsystem.（调用约定：cdecl）"""
    ...

def mmr_audio_play_2d(bus: int, path: str, volume: float, pitch_min: float, pitch_max: float, loop: int) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Play a 2D streaming sound with random pitch jitter.（调用约定：cdecl）"""
    ...

def mmr_audio_play_3d(bus: int, path: str, x: float, y: float, z: float, min_dist: float, max_dist: float, volume: float, pitch_min: float, pitch_max: float, enable_distance_lpf: int) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Play a 3D spatialized sound with equal-power panning and distance attenuation/LPF.（调用约定：cdecl）"""
    ...

def mmr_audio_reset_match() -> None:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Stop all active audio voices and clear bus filter state on match teardown.（调用约定：cdecl）"""
    ...

def mmr_audio_set_3d_config(rolloff_model: int, rolloff_factor: float, pan_spread: float) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Configure Render-Only 3D audio distance attenuation model, rolloff factor and stereo pan spread.（调用约定：cdecl）"""
    ...

def mmr_audio_set_bus_lowpass(bus: int, cutoff_hz: float) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Configure single-pole IIR lowpass cutoff frequency in Hz (0 disables).（调用约定：cdecl）"""
    ...

def mmr_audio_set_bus_mute(bus: int, muted: int) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Mute or unmute an audio bus.（调用约定：cdecl）"""
    ...

def mmr_audio_set_bus_volume(bus: int, volume: float) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Set linear gain (0.0..4.0) for one of the 5 audio buses.（调用约定：cdecl）"""
    ...

def mmr_audio_set_listener(x: float, y: float, z: float, fx: float, fy: float, fz: float, ux: float, uy: float, uz: float) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Update 3D audio listener position and orientation vectors.（调用约定：cdecl）"""
    ...

def mmr_audio_set_voice_position(voice_id: int, x: float, y: float, z: float) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Smoothly update world position of an active 3D audio voice (Render-Only).（调用约定：cdecl）"""
    ...

def mmr_audio_shutdown() -> None:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Shut down audio subsystem and release all streaming voices.（调用约定：cdecl）"""
    ...

def mmr_audio_stop_voice(voice_id: int) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Stop and release an active voice by handle.（调用约定：cdecl）"""
    ...

def mmr_audio_trim_memory(pressure_level: int) -> int:
    """[Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Non-blocking audio cache and silent-voice budget trim under VA pressure (32/24/12/4 MiB).（调用约定：cdecl）"""
    ...

# ==================== AssetLoader：高速资源流式解码与多厂商 GPU 纹理格式适配 ====================
def mmr_asset_alpha_bleed_rgba32(pixels: int, width: int, height: int) -> int:
    """[AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Apply in-place SSE2 2-pass RGB alpha-bleed on transparent edges (eliminates bilinear dark halos).（调用约定：cdecl）"""
    ...

def mmr_asset_async_poll_ready(out_result: int) -> int:
    """[AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Poll one decoded Render-Only texture payload from the async ready queue.（调用约定：cdecl）"""
    ...

def mmr_asset_async_release_result(result: int) -> None:
    """[AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Release pixel memory owned by a polled mmr_asset_async_result_t.（调用约定：cdecl）"""
    ...

def mmr_asset_async_submit(req: int) -> int:
    """[AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Submit a Render-Only background async texture/icon/decal pre-decode request.（调用约定：cdecl）"""
    ...

def mmr_asset_get_perf_stats_json(buf: int, cap: int) -> int:
    """[AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Query render-only asset/ZVFS cache telemetry as JSON.（调用约定：cdecl）"""
    ...

def mmr_asset_get_pressure_level() -> int:
    """[AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Return active asset_loader VA pressure level (0..3).（调用约定：cdecl）"""
    ...

def mmr_asset_get_simd_tier() -> int:
    """[AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Return active asset_loader runtime SIMD tier (0=Scalar, 1=SSE2, 2=AVX2).（调用约定：cdecl）"""
    ...

def mmr_asset_select_gpu_format(vendor_id: int, caps_flags: int, src_fmt: int) -> int:
    """[AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Negotiate BCn passthrough or BGRA8 fallback texture format for the GPU vendor/caps.（调用约定：cdecl）"""
    ...

def mmr_asset_trim_memory(pressure_level: int) -> int:
    """[AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Dynamically shrink ZVFS LRU caches (64/16/4/0 MiB) and release idle ZSTD_DCtx pool slots.（调用约定：cdecl）"""
    ...

# ==================== Instancing：D3D9Ex SM3.0 硬件实例化与千怪 VAT ====================
def mmr_inst_bake_vat_from_frames(archetype_id: int, base_pos_norm_uv: int, vert_count: int, indices: int, idx_count: int, baked_frames_xyz: int, frame_count: int, duration_sec: float) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a morph-VAT crowd archetype from pre-baked vertex frames (<=120 frames, <=16 MiB).（调用约定：cdecl）"""
    ...

def mmr_inst_can_short_circuit_native() -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Return 1 only when both shadow and picking consumers are closed and short-circuit is allowed.（调用约定：cdecl）"""
    ...

def mmr_inst_clear_short_circuit_sigs() -> None:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Clear all registered archetype short-circuit DrawCall signatures.（调用约定：cdecl）"""
    ...

def mmr_inst_clear_short_circuit_zones() -> None:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Clear all registered native draw short-circuit zones.（调用约定：cdecl）"""
    ...

def mmr_inst_get_stats_json(buf: int, cap: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Query hardware instancing and VAT telemetry counters as JSON.（调用约定：cdecl）"""
    ...

def mmr_inst_init() -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Initialize D3D9Ex SM 3.0 hardware instancing and VAT subsystem.（调用约定：cdecl）"""
    ...

def mmr_inst_probe_vtf_support(device: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Probe D3D9 device for SM 3.0 A32B32G32R32F Vertex Texture Fetch support.（调用约定：cdecl）"""
    ...

def mmr_inst_register_crowd_archetype(archetype_id: int, desc: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a skinned crowd archetype mesh and VAT bone matrix table.（调用约定：cdecl）"""
    ...

def mmr_inst_register_short_circuit_sig(sig: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a 24-byte precise DrawCall vertex/prim signature for safe archetype-level native short-circuiting.（调用约定：cdecl）"""
    ...

def mmr_inst_register_short_circuit_zone(zone_id: int, x: float, y: float, z: float, radius: float) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a 3D world zone where native War3 unit draws are short-circuited by VAT instancing.（调用约定：cdecl）"""
    ...

def mmr_inst_register_texture_memory(tag: str, bytes_ptr: int, byte_len: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a D3DPOOL_DEFAULT texture in the shared instancing material LRU pool.（调用约定：cdecl）"""
    ...

def mmr_inst_render_crowd_d3d9(device: int, view_proj_4x4: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Render submitted crowd archetypes via Tier A VAT VTF or Tier B legacy fallback.（调用约定：cdecl）"""
    ...

def mmr_inst_render_projectiles_d3d9(device: int, view_proj_4x4: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Render submitted projectiles in a single SetStreamSourceFreq instanced DrawCall.（调用约定：cdecl）"""
    ...

def mmr_inst_reset_match() -> None:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Clear submitted projectile and crowd instance buffers on match reset.（调用约定：cdecl）"""
    ...

def mmr_inst_set_archetype_clips(archetype_id: int, clips: int, clip_count: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register multi-clip animation ranges inside a single VAT atlas for a crowd archetype.（调用约定：cdecl）"""
    ...

def mmr_inst_set_archetype_lod_mesh(archetype_id: int, lod_level: int, verts: int, vcount: int, indices: int, icount: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Attach a simplified LOD 1..3 mesh to a VAT crowd archetype.（调用约定：cdecl）"""
    ...

def mmr_inst_set_archetype_material(desc: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Bind 48-byte PBR-Lite texture/team-mask/lighting material descriptor to a VAT crowd archetype.（调用约定：cdecl）"""
    ...

def mmr_inst_set_cull_lod_config(enable_cull: int, lod1_dist: float, lod2_dist: float, lod3_dist: float, max_cull_dist: float) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Configure render-thread frustum culling and 4-tier distance LOD thresholds for VAT crowds.（调用约定：cdecl）"""
    ...

def mmr_inst_set_force_legacy_fallback(enabled: int) -> None:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Force Tier B legacy shared-pose constant-table fallback mode (<=16 buckets).（调用约定：cdecl）"""
    ...

def mmr_inst_set_projectile_style(style: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Configure 28-byte projectile instancing visual style (texture, Additive/Alpha, billboard, velocity stretch, HDR).（调用约定：cdecl）"""
    ...

def mmr_inst_set_takeover_policy(policy: int) -> None:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Configure native scene takeover safety policy (shadow & picking consumer gate).（调用约定：cdecl）"""
    ...

def mmr_inst_shutdown() -> None:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Shut down D3D9 hardware instancing subsystem and release GPU resources.（调用约定：cdecl）"""
    ...

def mmr_inst_submit_crowd(archetype_id: int, instances: int, count: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 4096 crowd instances for a registered archetype.（调用约定：cdecl）"""
    ...

def mmr_inst_submit_crowd_raw32(archetype_id: int, pod32_ptr: int, count: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 16384 pre-packed 32-byte POD crowd instances directly to VAT instancing.（调用约定：cdecl）"""
    ...

def mmr_inst_submit_projectiles(items: int, count: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 2048 hardware-instanced projectiles/particles for batch draw.（调用约定：cdecl）"""
    ...

def mmr_inst_trim_memory(pressure_level: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Evict idle zero-instance VAT crowd archetypes under VA pressure.（调用约定：cdecl）"""
    ...

def mmr_inst_unregister_crowd_archetype(archetype_id: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Unregister a crowd archetype and release its GPU mesh/VAT resources.（调用约定：cdecl）"""
    ...

def mmr_inst_unregister_texture(tex_id: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Unregister a texture from the instancing material pool.（调用约定：cdecl）"""
    ...

def mmr_skin_chunk_free(result: int) -> None:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Free a mesh chunking result allocated by mmr_skin_chunk_mesh.（调用约定：cdecl）"""
    ...

def mmr_skin_chunk_mesh(verts: int, vcount: int, indices: int, icount: int, max_bones_per_chunk: int, out_result: int) -> int:
    """[Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Partition a skinned mesh into <=72-bone hardware skinning chunks.（调用约定：cdecl）"""
    ...

# ==================== AnimHook：单位骨骼动画接管、视觉插值与对象池原子重置钩子 ====================
def anim_hook_begin_bypass() -> None:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Increment thread-local animation hook bypass depth.（调用约定：cdecl）"""
    ...

def anim_hook_bind_handle_sprite(handle_id: int, sprite_ptr: int) -> None:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Bind a unit handle directly to a sprite pointer.（调用约定：cdecl）"""
    ...

def anim_hook_clear_all() -> None:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Clear all managed unit handles and sprite pointers.（调用约定：cdecl）"""
    ...

def anim_hook_clear_all_visual_interps() -> None:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Clear all active CSprite visual interpolation entries and reset applied counter.（调用约定：cdecl）"""
    ...

def anim_hook_clear_visual_interp(unit_handle: int) -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Clear active visual interpolation state for a single unit handle.（调用约定：cdecl）"""
    ...

def anim_hook_end_bypass() -> None:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Decrement thread-local animation hook bypass depth.（调用约定：cdecl）"""
    ...

def anim_hook_get_blocked_count() -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return number of blocked engine animation calls.（调用约定：cdecl）"""
    ...

def anim_hook_get_game_base() -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return base address of Game.dll if loaded.（调用约定：cdecl）"""
    ...

def anim_hook_get_interp_applied_count() -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return cumulative number of CSprite frames updated by visual interpolation.（调用约定：cdecl）"""
    ...

def anim_hook_get_interp_count() -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return current number of active CSprite visual interpolation entries.（调用约定：cdecl）"""
    ...

def anim_hook_get_passed_count() -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return number of passed engine animation calls.（调用约定：cdecl）"""
    ...

def anim_hook_init() -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Initialize animation hook runtime and TLS state.（调用约定：cdecl）"""
    ...

def anim_hook_install_127a() -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Install verified 1.27a animation suppression hooks.（调用约定：cdecl）"""
    ...

def anim_hook_install_rvas(rva_set_anim_idx: int, rva_set_anim_tag: int, rva_handle_to_unit: int, sprite_offset: int) -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Install animation suppression hooks with explicit RVAs.（调用约定：cdecl）"""
    ...

def anim_hook_is_active() -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return 1 when animation suppression hooks are active.（调用约定：cdecl）"""
    ...

def anim_hook_is_interp_active() -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return 1 when the 1.27a CSprite::AdvanceInterpolators cooperative visual-interp hook is active.（调用约定：cdecl）"""
    ...

def anim_hook_reset_unit_for_pool(handle_id: int) -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Atomically clear managed animation lock, visual interp slot and cached CSprite binding for pooled unit recycle.（调用约定：cdecl）"""
    ...

def anim_hook_reset_units_for_pool_batch(handle_ids: int, count: int) -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Batch-clear animation lock, visual interp and CSprite bindings for recycled pooled unit handles.（调用约定：cdecl）"""
    ...

def anim_hook_set_managed_handle(handle_id: int, managed: int) -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Enable or disable animation suppression for a unit handle.（调用约定：cdecl）"""
    ...

def anim_hook_set_managed_sprite(sprite_ptr: int, managed: int) -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Enable or disable animation suppression for a sprite pointer.（调用约定：cdecl）"""
    ...

def anim_hook_set_visual_interp(unit_handle: int, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, duration_sec: float, use_z: int) -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Set a 144/240Hz Render-Only CSprite visual position interpolation segment for a unit handle.（调用约定：cdecl）"""
    ...

def anim_hook_set_visual_interp_batch(items: int, count: int) -> int:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Batch-submit 48-byte mmr_anim_visual_interp_bin_t quadratic CSprite visual interpolation items.（调用约定：cdecl）"""
    ...

def anim_hook_shutdown() -> None:
    """[AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Uninstall animation hooks and clear managed sprites.（调用约定：cdecl）"""
    ...

# ==================== RenderEngineU3D：U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览） ====================
def mmr_re_animator_set_bool(handle: int, param: str, value: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 更新节点渲染动画控制器的布尔参数。（调用约定：cdecl）"""
    ...

def mmr_re_animator_set_controller_json(handle: int, controller_json: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点加载 JSON 描述的渲染层动画状态机控制器。（调用约定：cdecl）"""
    ...

def mmr_re_animator_set_float(handle: int, param: str, value: float) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 更新节点渲染动画控制器的浮点参数（如移动速率、混合权重）。（调用约定：cdecl）"""
    ...

def mmr_re_animator_trigger(handle: int, name: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 触发节点渲染动画控制器的一次性 Trigger 过渡事件。（调用约定：cdecl）"""
    ...

def mmr_re_camera_create(name: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建独立离屏相机（用于 3D 单位肖像、画中画、过场渲染或小地图渲染）。（调用约定：cdecl）"""
    ...

def mmr_re_camera_set_desc(handle: int, desc_ptr: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 配置相机位姿（eye/target/up）、透视 FOV 或正交尺寸、裁剪面、清屏色、图层掩码与渲染帧间隔。（调用约定：cdecl）"""
    ...

def mmr_re_camera_set_target_rt(handle: int, target_rt: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 将离屏相机的渲染输出绑定到指定 RenderTexture 句柄。（调用约定：cdecl）"""
    ...

def mmr_re_destroy_handle(handle: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 销毁指定渲染资源句柄（Shader / Texture / Material / MPB / Mesh / GameObject / Volume / Feature / RT / Camera）。（调用约定：cdecl）"""
    ...

def mmr_re_exec_json(cmd_json: str, out_buf: int, cap: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 执行渲染与表现层 JSON 指令（配置 P3~P6 气候/草地/镜头脉冲/视觉慢放/后处理冲击/透明折射壳体/GPU 运动体/多轨混音等）。（调用约定：cdecl）"""
    ...

def mmr_re_feature_create(name: str, desc_ptr: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建可编程渲染管线扩展 Pass（RenderFeature，支持全屏 Blit 或按图层绘制，挂载 5 大管线注入点）。（调用约定：cdecl）"""
    ...

def mmr_re_feature_set_desc(handle: int, desc_ptr: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 更新 RenderFeature 的注入点、绘制模式、优先级、图层掩码及材质/MPB。（调用约定：cdecl）"""
    ...

def mmr_re_feature_set_enabled(handle: int, enabled: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 动态开关指定的自定义 RenderFeature 扩展 Pass。（调用约定：cdecl）"""
    ...

def mmr_re_get_abi_version() -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查询 U1~U5 渲染引擎当前支持的 ABI 版本号（v2~v5）。（调用约定：cdecl）"""
    ...

def mmr_re_get_c_api_table(requested_abi: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 按请求的 ABI 版本（2..5）获取渲染引擎 C 函数指针表地址，供高层 SDK 直接分发。（调用约定：cdecl）"""
    ...

def mmr_re_get_stats_json(out_buf: int, cap: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查询渲染引擎实时统计 JSON（DrawCall、可见三角形、20-Pass GPU 耗时与活动对象数）。（调用约定：cdecl）"""
    ...

def mmr_re_go_bind_war3_unit(handle: int, unit_handle: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 将场景节点绑定到 War3 原生单位句柄，自动同步跟随单位世界位姿与骨骼。（调用约定：cdecl）"""
    ...

def mmr_re_go_create(name: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建 U3D 场景树节点（GameObject）并返回句柄。（调用约定：cdecl）"""
    ...

def mmr_re_go_set_active(handle: int, active: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 控制场景节点的启用与可见性（1=激活，0=隐藏停用）。（调用约定：cdecl）"""
    ...

def mmr_re_go_set_layer(handle: int, layer_mask: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置场景节点的 32 位渲染图层掩码，供相机与自定义 RenderFeature 过滤。（调用约定：cdecl）"""
    ...

def mmr_re_init_headless(allow_warp: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 初始化无窗口 DX11 渲染设备用于离线验证或工具链预览（allow_warp=1 允许软件光栅化兜底）。（调用约定：cdecl）"""
    ...

def mmr_re_is_ready() -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查询现代 DX11 渲染引擎是否已初始化就绪（1=就绪，0=未就绪）。（调用约定：cdecl）"""
    ...

def mmr_re_light_remove(handle: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 移除场景节点上的动态光源组件。（调用约定：cdecl）"""
    ...

def mmr_re_light_set(handle: int, light_desc_ptr: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点挂载或更新动态光源（方向光/点光源/聚光灯，含颜色、强度、范围、聚光角与图层掩码）。（调用约定：cdecl）"""
    ...

def mmr_re_load_scene_json(input: str, out_buf: int, cap: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从场景 JSON 字符串或文件路径批量创建节点与资源，返回含 scene_id 与句柄表的清单 JSON。（调用约定：cdecl）"""
    ...

def mmr_re_material_clone(handle: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 深拷贝已有材质（保留全部属性、纹理、关键字与渲染状态）并返回新句柄。（调用约定：cdecl）"""
    ...

def mmr_re_material_create(shader: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 基于指定着色器句柄创建新的材质实例。（调用约定：cdecl）"""
    ...

def mmr_re_material_set_float(handle: int, prop: str, value: float) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置材质浮点属性（如金属度、粗糙度、自发光强度）。（调用约定：cdecl）"""
    ...

def mmr_re_material_set_keyword(handle: int, name: str, enabled: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 启用或关闭材质着色器变体关键字（1=启用，0=关闭）。（调用约定：cdecl）"""
    ...

def mmr_re_material_set_shader(handle: int, shader: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 切换材质当前绑定的着色器句柄。（调用约定：cdecl）"""
    ...

def mmr_re_material_set_state(handle: int, state_ptr: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置材质渲染状态结构体（render_queue、混合模式、背面剔除、深度读写与阴影标志）。（调用约定：cdecl）"""
    ...

def mmr_re_material_set_texture(handle: int, prop: str, tex: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 将纹理句柄绑定到材质的指定采样器属性名。（调用约定：cdecl）"""
    ...

def mmr_re_material_set_vec4(handle: int, prop: str, x: float, y: float, z: float, w: float) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置材质四维向量或 RGBA 颜色属性。（调用约定：cdecl）"""
    ...

def mmr_re_mesh_create_raw(verts_ptr: int, vert_count: int, indices_ptr: int, index_count: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从自定义 40 字节顶点数组与 uint32 索引数组直接创建网格资源。（调用约定：cdecl）"""
    ...

def mmr_re_mesh_find_primitive(name: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查找内置基础几何体网格（如 MMR/Primitive/Cube、Sphere、Plane、Cylinder、Quad）。（调用约定：cdecl）"""
    ...

def mmr_re_mesh_load_glb(path: str, scale: float, yaw_deg: float, y_up_to_z_up: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从 glTF 2.0 (.glb) 文件加载 3D 网格（支持缩放、初始偏航角及 Y-Up 转 War3 Z-Up 坐标系）。（调用约定：cdecl）"""
    ...

def mmr_re_mpb_clear(handle: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 清空材质属性块内的全部逐实例属性覆盖。（调用约定：cdecl）"""
    ...

def mmr_re_mpb_create() -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建材质属性块（MaterialPropertyBlock），用于同材质多对象轻量逐实例参数覆盖。（调用约定：cdecl）"""
    ...

def mmr_re_mpb_set_float(handle: int, prop: str, value: float) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 在材质属性块中覆盖指定浮点属性。（调用约定：cdecl）"""
    ...

def mmr_re_mpb_set_texture(handle: int, prop: str, tex: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 在材质属性块中覆盖指定纹理槽位。（调用约定：cdecl）"""
    ...

def mmr_re_mpb_set_vec4(handle: int, prop: str, x: float, y: float, z: float, w: float) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 在材质属性块中覆盖指定四维向量或 RGBA 颜色属性。（调用约定：cdecl）"""
    ...

def mmr_re_particle_clear(handle: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 立即清空场景节点粒子系统中当前存活的全部粒子。（调用约定：cdecl）"""
    ...

def mmr_re_particle_emit(handle: int, burst_count: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从场景节点的 GPU 粒子系统立即爆发发射指定数量粒子。（调用约定：cdecl）"""
    ...

def mmr_re_particle_set_json(handle: int, desc_json: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点配置 U4 GPU 粒子系统描述 JSON（desc_json 为空时移除组件）。（调用约定：cdecl）"""
    ...

def mmr_re_renderer_set_flags(handle: int, flags: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置渲染器标志位（1=投射阴影，2=接收阴影，4=Alpha 裁剪，8=隐藏原生 War3 模型）。（调用约定：cdecl）"""
    ...

def mmr_re_renderer_set_material(handle: int, slot: int, material: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点的指定材质槽位绑定材质句柄。（调用约定：cdecl）"""
    ...

def mmr_re_renderer_set_mesh(handle: int, mesh: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点挂接要渲染的 3D 网格句柄。（调用约定：cdecl）"""
    ...

def mmr_re_renderer_set_mpb(handle: int, mpb: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点绑定逐实例材质属性块（MaterialPropertyBlock）。（调用约定：cdecl）"""
    ...

def mmr_re_rt_create(width: int, height: int, color_format: int, has_depth: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建离屏渲染目标纹理 RenderTexture（支持 RGBA8 / RGBA16F / R11G11B10F 与可选深度缓冲）。（调用约定：cdecl）"""
    ...

def mmr_re_rt_get_texture(handle: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 借用 RenderTexture 的颜色附件纹理句柄，供其他材质或后处理采样。（调用约定：cdecl）"""
    ...

def mmr_re_rt_get_ui_tex_id(handle: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 获取 RenderTexture 对应的 w3ui ImGui 纹理 ID，直接显示于 3D 头像或自定义面板。（调用约定：cdecl）"""
    ...

def mmr_re_shader_create_from_file(path: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从本地或 VFS 路径加载并编译 HLSL 着色器文件，返回着色器句柄。（调用约定：cdecl）"""
    ...

def mmr_re_shader_create_from_mmrs(name: str, bytes_ptr: int, byte_len: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从离线烘焙的 MMRS02 预编译着色器字节码创建着色器（运行期零 D3DCompile 依赖，发布版推荐）。（调用约定：cdecl）"""
    ...

def mmr_re_shader_create_from_source(name: str, src: str, byte_len: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从 HLSL 源码字符串创建自定义着色器（开发调试用；发布版推荐使用离线 .mmrs）。（调用约定：cdecl）"""
    ...

def mmr_re_shader_find_builtin(name: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 按名称查找内置着色器（如 MMR/Lit、MMR/Unlit、MMR/Particles），返回着色器句柄。（调用约定：cdecl）"""
    ...

def mmr_re_shader_get_last_error(handle: int, out_buf: int, cap: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 读取指定着色器最近一次编译或加载错误日志到 UTF-8 缓冲区，返回写入字节数。（调用约定：cdecl）"""
    ...

def mmr_re_shader_get_reflection_json(handle: int, out_buf: int, cap: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 导出着色器的材质属性与纹理槽位反射 JSON，供脚本和编辑器动态绑定参数。（调用约定：cdecl）"""
    ...

def mmr_re_shader_reload(handle: int, src: str, byte_len: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 运行期热重载已有着色器的 HLSL 源码（src 为空时按原文件路径重载）。（调用约定：cdecl）"""
    ...

def mmr_re_shader_reload_mmrs(handle: int, bytes_ptr: int, byte_len: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 使用新的离线 MMRS02 字节码热重载已有着色器。（调用约定：cdecl）"""
    ...

def mmr_re_shutdown_headless() -> None:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 关闭无头 DX11 渲染会话并释放离线渲染资源。（调用约定：cdecl）"""
    ...

def mmr_re_submit_batch(buf: int, byte_len: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 一次性提交紧凑二进制渲染命令批（变换、材质/MPB、光源、粒子、相机等），降低跨语言 FFI 开销。（调用约定：cdecl）"""
    ...

def mmr_re_terrain_set_layer_json(index: int, desc_json: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 配置指定索引的现代地形 PBR/法线/细节层 JSON（index=0xFFFFFFFF 且 desc_json 为空时重置全部层）。（调用约定：cdecl）"""
    ...

def mmr_re_texture_create_rgba(rgba_ptr: int, width: int, height: int, flags: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从内存 RGBA8 像素缓冲区创建 2D 纹理并返回句柄。（调用约定：cdecl）"""
    ...

def mmr_re_texture_load(path: str, flags: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从磁盘或 VFS 加载纹理（支持 PNG/DDS/BLP/WebP/TGA，flags 控制 sRGB/Mipmap/CubeMap）。（调用约定：cdecl）"""
    ...

def mmr_re_trail_clear(handle: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 清空场景节点拖尾渲染器的历史顶点（单位瞬移或对象池复用时防拉丝）。（调用约定：cdecl）"""
    ...

def mmr_re_trail_set_json(handle: int, desc_json: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点配置 3D 刀光与运动拖尾渲染器 JSON（desc_json 为空时移除组件）。（调用约定：cdecl）"""
    ...

def mmr_re_transform_get_world(handle: int, out_mat3x4: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 读取场景节点当前的 3x4 世界变换矩阵（12 个 float）。（调用约定：cdecl）"""
    ...

def mmr_re_transform_set(handle: int, transform_ptr: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置场景节点的局部变换结构体（pos[3]、rot_quat[4]、scale[3]）。（调用约定：cdecl）"""
    ...

def mmr_re_transform_set_parent(handle: int, parent_handle: int, bone_socket: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置节点父子层级，支持按骨骼挂点名挂接（parent_handle=0 表示解除父子关系）。（调用约定：cdecl）"""
    ...

def mmr_re_unload_scene(scene_id: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 按 scene_id 一键卸载并销毁整套场景创建的全部渲染句柄。（调用约定：cdecl）"""
    ...

def mmr_re_volume_create(name: str, is_global: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建场景氛围与后处理体积 Volume（is_global=1 全局生效，0 为局部区域混合）。（调用约定：cdecl）"""
    ...

def mmr_re_volume_get_resolved_json(pos_ptr: int, out_buf: int, cap: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 根据世界坐标 pos[3] 混合全部生效 Volume 并导出解析后的最终环境参数 JSON。（调用约定：cdecl）"""
    ...

def mmr_re_volume_set_bounds(handle: int, bounds_ptr: int) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置局部 Volume 的几何边界（全局/盒体/球体、中心、半尺寸、过渡距离、优先级与权重）。（调用约定：cdecl）"""
    ...

def mmr_re_volume_set_profile_json(handle: int, profile_json: str) -> int:
    """[RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置 Volume 的光照、雾效、天气、色散、局部阴影、SSCS 与后处理配置 JSON。（调用约定：cdecl）"""
    ...

# ==================== Core：核心引擎与生命周期 ====================
def mmr_engine_bake_glb_vat_archetype(archetype_id: int, glb_bytes: int, glb_len: int, mesh_index: int, seq_index: int, sample_fps: float, max_frames: int) -> int:
    """[Core | 核心引擎与生命周期] One-step .glb skeletal parse, frame bake and VAT crowd archetype registration (<=16 MiB / 120 frames).（调用约定：cdecl）"""
    ...

def mmr_engine_bake_glb_vat_multi_clip(archetype_id: int, glb_bytes: int, glb_size: int, clip_indices: int, clip_count: int, frames_per_clip: int, flags: int) -> int:
    """[Core | 核心引擎与生命周期] One-step multi-submesh .glb merge, embedded PBR texture registration and multi-clip bone VAT baking.（调用约定：cdecl）"""
    ...

def mmr_engine_get_abi_version() -> int:
    """[Core | 核心引擎与生命周期] Return engine ABI version.（调用约定：cdecl）"""
    ...

def mmr_engine_get_capabilities() -> str:
    """[Core | 核心引擎与生命周期] Return comma-separated runtime capabilities.（调用约定：cdecl）"""
    ...

def mmr_engine_get_owner_info(out_owner_kind: int, out_abi_version: int, out_pid: int) -> int:
    """[Core | 核心引擎与生命周期] Query active process owner metadata.（调用约定：cdecl）"""
    ...

def mmr_engine_get_sdk_version() -> str:
    """[Core | 核心引擎与生命周期] Return engine SDK semantic version.（调用约定：cdecl）"""
    ...

def mmr_engine_get_telemetry_json(buf: int, cap: int) -> int:
    """[Core | 核心引擎与生命周期] Query unified Wait-Free mmr.telemetry.v2 snapshot JSON (VA/GPU/PlanB/BGM/Sync).（调用约定：cdecl） v0.6.0 telemetry payload MmrV060Telemetry keys: csm_active (bool, CSM active flag); csm_casters (int, CSM caster count >= 0); pbr_stage1_ready (bool, PBR Stage 1 ready flag); aa_mode (int, AA mode 0..3); grass_instances (int, Grass instance count >= 0)."""
    ...

def mmr_engine_init() -> int:
    """[Core | 核心引擎与生命周期] Claim process ownership and initialize mmr_engine runtime.（调用约定：cdecl）"""
    ...

def mmr_engine_is_initialized() -> int:
    """[Core | 核心引擎与生命周期] Return 1 when mmr_engine holds active ownership.（调用约定：cdecl）"""
    ...

def mmr_engine_reset_match_full() -> int:
    """[Core | 核心引擎与生命周期] Execute 5-step hard match reset across studio_bridge, ImGui overlay, bootstrap, sys.modules/GC and C callback trampolines.（调用约定：cdecl）"""
    ...

def mmr_engine_shutdown() -> None:
    """[Core | 核心引擎与生命周期] Release resources and process ownership.（调用约定：cdecl）"""
    ...

# ==================== ModernFX：现代地表预警、合批飘字与后处理栈 ====================
def mmr_fx_add_decal(desc: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Register or update a terrain-conforming GPU skill warning decal.（调用约定：cdecl）"""
    ...

def mmr_fx_add_text(desc: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Spawn a batched floating combat text entry (up to 1024 concurrent).（调用约定：cdecl）"""
    ...

def mmr_fx_apply_unit_shader_d3d9(device: int, unit: int, time_sec: float) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Apply unit HLSL material shader state to active D3D9 device.（调用约定：cdecl）"""
    ...

def mmr_fx_bind_shader(state: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Bind a full 6-channel unit HLSL material state.（调用约定：cdecl）"""
    ...

def mmr_fx_get_param(key: MmrFxParamKey | str, out_value: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Read a live world post-process tuning parameter.（调用约定：cdecl） v0.6.0 typed render parameter keys: csm_shadow_strength [0.0..1.0], default 0.78; pbr_strength [0.0..1.0], default 0.75; aa_mode [0..3], default 3; aa_strength [0.0..1.0], default 0.75; shadow_quality [0..3], default 2; grass_density [0.0..1.0], default 0.85; volumetric_light [0.0..1.0], default 0.35; water_reflection [0.0..1.0], default 0.45; agx_tonemap [0.0..1.0], default 1.0."""
    ...

def mmr_fx_get_stats_json(buf: int, cap: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Query modern FX telemetry counters as JSON.（调用约定：cdecl） v0.6.0 telemetry payload MmrV060Telemetry keys: csm_active (bool, CSM active flag); csm_casters (int, CSM caster count >= 0); pbr_stage1_ready (bool, PBR Stage 1 ready flag); aa_mode (int, AA mode 0..3); grass_instances (int, Grass instance count >= 0)."""
    ...

def mmr_fx_get_v050_config(out_cfg: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Read current 68-byte mmr_fx_v050_render_config_t snapshot.（调用约定：cdecl）"""
    ...

def mmr_fx_get_v050_stats_json(buf: int, cap: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Query v0.5.0 Plan B sub-pass telemetry JSON (Bloom levels, SSAO, 3D LUT, Distortion, Stage1 variants).（调用约定：cdecl）"""
    ...

def mmr_fx_init(height: int, height_ctx: int, draw: int, draw_ctx: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Initialize terrain decal, combat HUD and post-processing subsystem.（调用约定：cdecl）"""
    ...

def mmr_fx_install_127a() -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Install verified 1.27a world-end post-process and terrain-height hooks.（调用约定：cdecl）"""
    ...

def mmr_fx_load_lut_strip_memory(rgba_256x16: int, byte_len: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Upload a custom 256x16 RGBA8 2D-strip 3D color-grading LUT (16384 bytes).（调用约定：cdecl）"""
    ...

def mmr_fx_register_decal_texture_memory(tag: str, bytes_ptr: int, byte_len: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Register an encoded PNG/WebP/DDS/TGA decal texture from memory.（调用约定：cdecl）"""
    ...

def mmr_fx_remove_bar(unit: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Remove a unit combat bar.（调用约定：cdecl）"""
    ...

def mmr_fx_remove_decal(id: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Remove an active decal by identifier.（调用约定：cdecl）"""
    ...

def mmr_fx_remove_shader(unit: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Remove unit HLSL material effects.（调用约定：cdecl）"""
    ...

def mmr_fx_reset_match() -> None:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Clear all active decals, floating texts, combat bars and unit shader effects.（调用约定：cdecl）"""
    ...

def mmr_fx_restore_unit_shader_d3d9(device: int) -> None:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Restore prior D3D9 pixel shader and constants after unit draw.（调用约定：cdecl）"""
    ...

def mmr_fx_set_active_unit_context(unit_id: int) -> None:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Bind current unit ID for Plan B Stage 1 fused 6-channel unit material FX.（调用约定：cdecl）"""
    ...

def mmr_fx_set_bar(desc: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Upsert a multi-segment HP/delayed-HP/shield/MP combat bar.（调用约定：cdecl）"""
    ...

def mmr_fx_set_decal_style(style: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Configure 32-byte next-gen SDF/texture shader style for terrain decals (soft edge, pulse, rotation, HDR glow).（调用约定：cdecl）"""
    ...

def mmr_fx_set_param(key: MmrFxParamKey | str, value: float) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Set a live world post-process tuning parameter.（调用约定：cdecl） v0.6.0 typed render parameter keys: csm_shadow_strength [0.0..1.0], default 0.78; pbr_strength [0.0..1.0], default 0.75; aa_mode [0..3], default 3; aa_strength [0.0..1.0], default 0.75; shadow_quality [0..3], default 2; grass_density [0.0..1.0], default 0.85; volumetric_light [0.0..1.0], default 0.35; water_reflection [0.0..1.0], default 0.45; agx_tonemap [0.0..1.0], default 1.0."""
    ...

def mmr_fx_set_shader_effect(unit: int, effect: int, intensity: float, duration: float) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Set one unit HLSL material effect channel (hit flash/frost/petrify/dissolve/rim/sheen).（调用约定：cdecl）"""
    ...

def mmr_fx_set_v050_config(cfg: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Apply 68-byte mmr_fx_v050_render_config_t (4-level Dual-Kawase Bloom, SSAO, CAS, 3D LUT, water/terrain2, height fog, distortion).（调用约定：cdecl）"""
    ...

def mmr_fx_shutdown() -> None:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Shut down modern FX subsystem and release all GPU resources.（调用约定：cdecl）"""
    ...

def mmr_fx_step_bars(dt: float, out: int, cap: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Advance delayed-HP combat bars and emit normalized bar ratios.（调用约定：cdecl）"""
    ...

def mmr_fx_step_texts(dt: float, out: int, cap: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Advance batched floating combat text pool and emit active glyph transforms.（调用约定：cdecl）"""
    ...

def mmr_fx_submit_distortion_quad(x: float, y: float, z: float, radius: float, strength: float, dir_x: float, dir_y: float, flags: int) -> int:
    """[ModernFX | 现代地表预警、合批飘字与后处理栈] Submit a world or screen distortion quad into the single-pass half-res RG Distortion Map.（调用约定：cdecl）"""
    ...

# ==================== ImGui：Dear ImGui 现代界面叠加层 ====================
def mmr_w3ui_get_perf_hud_visible() -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Return active Render-Only telemetry HUD mode (0/1/2).（调用约定：cdecl）"""
    ...

def mmr_w3ui_reset_match_state() -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Reset per-match ImGui overlay windows and textures without detaching D3D9 hub.（调用约定：cdecl）"""
    ...

def mmr_w3ui_set_perf_hud_hotkey(vk_code: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Configure toggle virtual-key for built-in telemetry HUD (default VK_F11=0x7A, 0 disables).（调用约定：cdecl）"""
    ...

def mmr_w3ui_set_perf_hud_visible(visible: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Set built-in Render-Only telemetry HUD visibility mode (0=OFF, 1=COMPACT, 2=FULL).（调用约定：cdecl）"""
    ...

def mmr_w3ui_trim_memory(pressure_level: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Queue render-thread dynamic UI texture LRU budget shrink (64/32/16/8 MiB).（调用约定：cdecl）"""
    ...

def w3ui_clear_floating_texts() -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Clear all active 3D world floating combat texts immediately.（调用约定：stdcall）"""
    ...

def w3ui_clear_textures() -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Schedule render-thread release of cached UI textures.（调用约定：stdcall）"""
    ...

def w3ui_clear_world_custom_draw_slot(slot: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Clear a custom 3D world draw slot (slot < 0 clears all slots).（调用约定：stdcall）"""
    ...

def w3ui_clear_world_height_patch() -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Clear the uploaded terrain height patch.（调用约定：stdcall）"""
    ...

def w3ui_clear_world_indicator() -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Clear all 3D world skill indicator slots.（调用约定：stdcall）"""
    ...

def w3ui_clear_world_indicator_slot(slot: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Clear a single 3D world skill indicator slot (0..15).（调用约定：stdcall）"""
    ...

def w3ui_clear_world_pins() -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Clear all active 3D world pins and registered world labels.（调用约定：stdcall）"""
    ...

def w3ui_decode_image_test(path: str, out_w: int, out_h: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Decode an image file to test RGBA support and dimensions.（调用约定：stdcall）"""
    ...

def w3ui_get_backend() -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Return active overlay graphics backend (1=DX9).（调用约定：stdcall）"""
    ...

def w3ui_get_perf_stats(out_buf: int, buf_size: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Query overlay draw-call and vertex telemetry JSON.（调用约定：stdcall）"""
    ...

def w3ui_has_native_unit_reader() -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Return 1 when native 1.27a CUnit reader is attached.（调用约定：stdcall）"""
    ...

def w3ui_init() -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Initialize built-in MIT Dear ImGui D3D9 overlay runtime.（调用约定：stdcall）"""
    ...

def w3ui_is_ready() -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Return 1 when ImGui overlay is initialized.（调用约定：stdcall）"""
    ...

def w3ui_poll_event(out_buf: int, buf_size: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Pop one queued UI action event string.（调用约定：stdcall）"""
    ...

def w3ui_preload_textures(utf8_json_array: str) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Queue a JSON array of UI texture paths for throttled render-thread LRU preloading.（调用约定：stdcall）"""
    ...

def w3ui_register_world_label(label_id: int, utf8_text: str, bg_texture: str, text_col_abgr: int, border_col_abgr: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Register or update a Tier-5 world nameplate label style bound by label_id.（调用约定：stdcall）"""
    ...

def w3ui_remove_window(win_id: str) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Remove a UI window by identifier.（调用约定：stdcall）"""
    ...

def w3ui_remove_world_pin(pin_id: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Remove a single 3D world pin by pin_id.（调用约定：stdcall）"""
    ...

def w3ui_screen_flash(color_abgr: int, duration: float, mode: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Trigger full-screen flash overlay effect.（调用约定：stdcall）"""
    ...

def w3ui_set_blocked_hotkeys(vk_list: int, count: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Configure virtual-key hotkey suppression table (-1=14 War3 defaults, 0=clear, >0=custom list).（调用约定：stdcall）"""
    ...

def w3ui_set_chat_open(is_open: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Notify W3UI whether native War3 chat input is open (suspends hotkey blocking and space focus).（调用约定：stdcall）"""
    ...

def w3ui_set_cursor_json(cursor_json: str) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Update active custom cursor state JSON.（调用约定：stdcall）"""
    ...

def w3ui_set_cursor_pack_json(pack_json: str) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Configure 8-state custom cursor pack JSON.（调用约定：stdcall）"""
    ...

def w3ui_set_floating_text_style(scale_normal: float, scale_crit: float, scale_minor: float, outline_px: float, crit_outline_px: float, gravity: float, rise_speed: float, spread_scale: float, fade_start: float, max_active: int, crowd_threshold: int, crit_glow_u32: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Configure global floating combat text typography, outline, ballistic physics and crowding limits.（调用约定：stdcall）"""
    ...

def w3ui_set_font(font_path: str, base_size: float) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Hot-reload overlay font path and base size.（调用约定：stdcall）"""
    ...

def w3ui_set_input_rects(rects_xywh: int, count: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Register explicit screen hit rectangles.（调用约定：stdcall）"""
    ...

def w3ui_set_minimap_camera(nx: float, ny: float, nw: float, nh: float) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Update normalized camera viewport box on the minimap.（调用约定：stdcall）"""
    ...

def w3ui_set_space_focus_enabled(enabled: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Enable or disable VK_SPACE camera-focus event forwarding (sys:space_focus, default 0 OFF).（调用约定：stdcall）"""
    ...

def w3ui_set_style_rounding(win_rounding: float, frame_rounding: float) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Set ImGui window and frame corner rounding.（调用约定：stdcall）"""
    ...

def w3ui_set_theme_json(theme_json: str) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Apply declarative UI theme color palette JSON.（调用约定：stdcall）"""
    ...

def w3ui_set_tracked_units(units: int, count: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Set tracked unit handle list for native HP/MP bar rendering.（调用约定：stdcall）"""
    ...

def w3ui_set_world_bar_style(hero_w: float, hero_h: float, unit_w: float, unit_h: float, mp_h: float, trail_speed: float, hero_border_abgr: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Configure world-space health and mana bar dimensions and colors.（调用约定：stdcall）"""
    ...

def w3ui_set_world_bar_tiers_json(utf8_json: str) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Configure 8-tier world health/mana/shield bar visual skins and phase tick marks from JSON.（调用约定：stdcall）"""
    ...

def w3ui_set_world_click_capture(mode: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Configure non-UI world click capture bitmask (0=OFF, 1=LMB, 2=RMB, 3=both).（调用约定：stdcall）"""
    ...

def w3ui_set_world_custom_bin_slot(slot: int, cmds: int, cmd_count: int, pts: int, pt_count: int, str_blob: int, str_blob_len: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Submit flat binary POD (92B cmd + 16B pt3 + UTF-8 blob) custom 3D world primitives into slot 0..15.（调用约定：stdcall）"""
    ...

def w3ui_set_world_custom_draw_slot(slot: int, utf8_json: str) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Submit JSON-encoded custom 3D world primitives into slot 0..15.（调用约定：stdcall）"""
    ...

def w3ui_set_world_height_patch(min_x: float, min_y: float, step: float, cols: int, rows: int, heights: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Upload a regular grid terrain height patch for bilinear 3D indicator and custom primitive draping.（调用约定：stdcall）"""
    ...

def w3ui_set_world_indicator(kind: int, ox: float, oy: float, oz: float, tx: float, ty: float, tz: float, radius: float, param: float, color_u32: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Configure primary 3D world skill indicator (slot 0).（调用约定：stdcall）"""
    ...

def w3ui_set_world_indicator_slot(slot: int, kind: int, ox: float, oy: float, oz: float, tx: float, ty: float, tz: float, radius: float, param: float, color_u32: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Configure a terrain-hugging 3D world skill indicator in slot 0..15 (circle/ring/line/cone/box).（调用约定：stdcall）"""
    ...

def w3ui_set_world_pin_style(font_scale: float, pad_x: float, pad_y: float, rounding: float, top_accent_h: float, bg_u32: int, hover_bg_u32: int, hover_border_u32: int, anti_overlap: int, max_overlap_layers: int, default_bg_texture: str) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Configure global 3D world pin typography, hover theme, anti-overlap stacking and default skin.（调用约定：stdcall）"""
    ...

def w3ui_set_world_wheel_capture(enabled: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Enable or disable mouse-wheel capture into sys:cam_wheel events (default 0 OFF).（调用约定：stdcall）"""
    ...

def w3ui_shutdown() -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Shut down ImGui overlay and release GPU textures.（调用约定：stdcall）"""
    ...

def w3ui_spawn_floating_text(wx: float, wy: float, wz: float, text: str, color_abgr: int, duration: float, crit: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Spawn a world-space floating combat text entry.（调用约定：stdcall）"""
    ...

def w3ui_spawn_floating_text_ex(wx: float, wy: float, wz: float, utf8_text: str, color_u32: int, duration_sec: float, flags: int, scale_override: float, vx: float, vy: float, vz: float, gravity_override: float, glow_u32: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Spawn an extended ballistic 3D floating combat text with custom velocity, gravity and crit glow.（调用约定：stdcall）"""
    ...

def w3ui_spawn_ui_particles(x: float, y: float, count: int, color_abgr: int, speed: float, duration: float, style: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Spawn 2D UI particle burst.（调用约定：stdcall）"""
    ...

def w3ui_submit_minimap_dots(dots: int, count: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Submit normalized minimap marker dots.（调用约定：stdcall）"""
    ...

def w3ui_submit_scene(scene_json: str) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Submit complete declarative UI scene JSON.（调用约定：stdcall）"""
    ...

def w3ui_submit_world_bars(bars: int, count: int) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Submit binary world-space health/mana bar array.（调用约定：stdcall）"""
    ...

def w3ui_trigger_shake(win_id: str, amplitude_px: float, duration: float) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Trigger damped screen shake on a UI window.（调用约定：stdcall）"""
    ...

def w3ui_upsert_window(win_id: str, win_json: str) -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Insert or update one declarative UI window.（调用约定：stdcall）"""
    ...

def w3ui_upsert_world_pin(pin_id: int, wx: float, wy: float, wz: float, utf8_text: str, bg_texture: str, text_col_abgr: int, border_col_abgr: int) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Upsert a 3D world pin marker at world coordinates with anti-overlap layout.（调用约定：stdcall）"""
    ...

def w3ui_upsert_world_pin_ex(pin_id: int, wx: float, wy: float, wz: float, utf8_text: str, bg_texture: str, icon_texture: str, action_str: str, text_col_abgr: int, border_col_abgr: int, scale_override: float) -> None:
    """[ImGui | Dear ImGui 现代界面叠加层] Upsert an extended interactive 3D world pin with icon texture, LMB action string and scale override.（调用约定：stdcall）"""
    ...

def w3ui_wants_mouse() -> int:
    """[ImGui | Dear ImGui 现代界面叠加层] Return 1 when overlay captures mouse or modal input.（调用约定：stdcall）"""
    ...

