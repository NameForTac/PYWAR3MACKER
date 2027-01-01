// MMR Engine SDK v0.15.2 (ABI v1) JASS 原生函数声明（中文分组版）
// CAPABILITIES: abi_v1, advanced_lighting_intz_dof, anim_hook, anim_hook_visual_interp, asset_async_simd_bleed, asset_bcn_negotiation, audio_spsc_lockfree, audio_stream_bgm_3d, d3d9_gpu_profile, d3d9_hdr_aces_bloom, d3d9_hub, d3d9_instancing_vat, d3d9_intz_scene_depth, d3d9_planb_world_replace, d3d9_render_takeover, d3d9_split_compare, d3d9_stateguard_mask_opt, d3d9_timestamp_nonblocking, dual_runtime, dx11_host_aot_37, dx11_mode3_300fps_turbo, env_compat_127a, env_compat_deep_diag, hostless_boot, imgui_overlay, jass_vm_bridge, linear_hdr, loading_screen_prewarm, mdx_glb_blend_vat_bake, mmr_dominant_chain_e9, mmr_http_async_tls, mmr_japi_unified, mmr_sync_0x6b, modern_assets_zstd, modern_audio_miniaudio, modern_fx_decal_hud, modern_fx_post_process, mpak_v1, planb_3d_lut_cas, planb_distortion_map, planb_dual_kawase_bloom, planb_ssao_contact, planb_water_terrain2, process_mutex, py_host, py_ro_buffer_view, render_thread_watchdog, spatial_engine_v1, spatial_engine_v2_simd, spatial_zerocopy_pod32, sync_diag_diff, sync_fpu_guard, u3d_gpu_instancing, u3d_live_editor_u5, u3d_render_engine_u1, u3d_render_engine_u2, u3d_render_engine_u25_aot, u3d_render_engine_u3, u3d_render_engine_u4, va_guard_laa_trim, va_vault_pagefile_2gb, vat_pbr_multiclip_lod, vfx_modern_4in1, vfx_v2_nextgen, w3ui_dark_sanctuary_ext, w3ui_hidpi_telemetry_hud

// v0.6.0 typed render parameter keys: csm_shadow_strength, pbr_strength, aa_mode, aa_strength, shadow_quality, grass_density, volumetric_light, water_reflection, agx_tonemap
// v0.6.0 telemetry keys: csm_active, csm_casters, pbr_stage1_ready, aa_mode, grass_instances

// ==================== D3D9Hub：D3D9 设备中心、GPU 画像与渲染接管 ====================
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query D3D9 GPU vendor/caps/depth-ladder/takeover profile as JSON.（调用约定：cdecl）
native mmr_d3d9_get_gpu_profile_json takes integer buf, integer cap returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query Plan B mid-layer D3D9 draw interception, HDR RT, split-compare and GPU timing telemetry JSON.（调用约定：cdecl）
native mmr_d3d9_get_pipeline_stats_json takes integer buf, integer cap returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return current render takeover mode (0/1/2).（调用约定：cdecl）
native mmr_d3d9_get_takeover_mode takes nothing returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query active readable main-scene depth capture status, format and dimensions.（调用约定：cdecl）
native mmr_d3d9_hub_get_depth_capture_stats takes integer out_active, integer out_d3dfmt, integer out_w, integer out_h returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return cumulative D3D9 EvictManagedResources() invocations.（调用约定：cdecl）
native mmr_d3d9_hub_get_evict_managed_count takes nothing returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query 40-byte non-blocking D3DQUERYTYPE_TIMESTAMP GPU latency and StateGuard reduction stats.（调用约定：cdecl）
native mmr_d3d9_hub_get_gpu_timing takes integer out_timing returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return count of rejected snapshot writes attempted during render phase.（调用约定：cdecl）
native mmr_d3d9_hub_get_render_write_violations takes nothing returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return 1 when the current thread is inside the D3D9 hub render phase.（调用约定：cdecl）
native mmr_d3d9_hub_is_in_render_phase takes nothing returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Publish a read-only frame snapshot into the wait-free S3 triple-buffer mailbox (rejected in render phase).（调用约定：cdecl）
native mmr_d3d9_hub_publish_render_snapshot takes integer snap, integer instances, integer instance_count returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Register a render-thread GPU memory trim handler.（调用约定：cdecl）
native mmr_d3d9_hub_register_trim_handler takes integer cb, integer user_data returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Queue render-thread EvictManagedResources() and GPU trim handlers (throttled >=5s).（调用约定：cdecl）
native mmr_d3d9_hub_request_memory_trim takes integer pressure_level returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Clear match-scoped render snapshots, camera and takeover telemetry.（调用约定：cdecl）
native mmr_d3d9_hub_reset_match takes nothing returns nothing
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Enable or disable Mode 2 readable INTZ/DF24 main-scene depth capture (Render-Only).（调用约定：cdecl）
native mmr_d3d9_hub_set_depth_capture_enabled takes integer enabled returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Configure minimum interval in milliseconds between GPU memory trims (default 5000).（调用约定：cdecl）
native mmr_d3d9_hub_set_trim_throttle_ms takes integer throttle_ms returns nothing
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Unregister a render-thread GPU memory trim handler.（调用约定：cdecl）
native mmr_d3d9_hub_unregister_trim_handler takes integer p_handle returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Set Plan B real-time split-screen compare divider (<=0 off, 0..1 left vanilla vs right Plan B).（调用约定：cdecl）
native mmr_d3d9_set_split_compare takes real split_x returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Set render takeover mode (0=passthrough, 1=enhanced overlay, 2=full scene); returns 1 on success.（调用约定：cdecl）
native mmr_d3d9_set_takeover_mode takes integer mode returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return active D3D9 device pointer address.（调用约定：cdecl）
native mmr_engine_d3d9_get_device takes nothing returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return 1 when D3D9Ex device mode is active.（调用约定：cdecl）
native mmr_engine_d3d9_is_ex takes nothing returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Register a D3D9 frame lifecycle observer.（调用约定：cdecl）
native mmr_engine_d3d9_register_observer takes integer event_mask, integer priority, integer cb, integer user_data returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Register a D3DPOOL_DEFAULT resource lifecycle descriptor.（调用约定：cdecl）
native mmr_engine_d3d9_register_resource takes integer desc returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Unregister a D3D9 frame lifecycle observer.（调用约定：cdecl）
native mmr_engine_d3d9_unregister_observer takes integer p_handle returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Unregister a managed D3D9 resource.（调用约定：cdecl）
native mmr_engine_d3d9_unregister_resource takes integer p_handle returns integer
// ==================== JASS：JASS 虚拟机桥接 ====================
// [JASS | JASS 虚拟机桥接] Parse a JASS native signature descriptor.（调用约定：cdecl）
native mmr_engine_jass_parse_signature takes string sig, integer out_info returns integer
// [JASS | JASS 虚拟机桥接] Reset match-scoped JASS callback generation.（调用约定：cdecl）
native mmr_engine_jass_reset_match takes nothing returns nothing
// ==================== PyHost：嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥 ====================
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Execute a UTF-8 Python snippet under the GIL.（调用约定：cdecl）
native mmr_engine_py_exec takes string code_utf8 returns integer
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Run throttled studio_bridge frame pump (stays alive when paused).（调用约定：cdecl）
native mmr_engine_py_frame_pump takes nothing returns integer
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Return cumulative completed match reset count.（调用约定：cdecl）
native mmr_engine_py_get_reset_count takes nothing returns integer
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Dynamically initialize embedded PSF CPython 3.14 host without static python314.lib linkage.（调用约定：cdecl）
native mmr_engine_py_init takes integer py_dll_path, integer py_home_dir, integer pump_interval_ms returns integer
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Return 1 when embedded Python host is initialized.（调用约定：cdecl）
native mmr_engine_py_is_ready takes nothing returns integer
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Mount an in-memory MPAK v1 archive into _mmr_importer.（调用约定：cdecl）
native mmr_engine_py_mount_mpak takes string tag, integer buf, integer size returns integer
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Import and run the map entry module (default war3map).（调用约定：cdecl）
native mmr_engine_py_run_entry takes string module_name returns integer
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Shut down embedded CPython 3.14 host cleanly.（调用约定：cdecl）
native mmr_engine_py_shutdown takes nothing returns nothing
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Unmount all mounted MPAK archives.（调用约定：cdecl）
native mmr_engine_py_unmount_all_mpaks takes nothing returns nothing
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Register a generation-tagged read-only zero-copy SoA memoryview buffer handle for Python.（调用约定：cdecl）
native mmr_py_host_create_ro_buffer_view takes string buf_name, integer ptr, integer byte_size, integer elem_size, integer elem_count, string fmt_code returns integer
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Query CPython 3.14 high-2GB arena allocator and trim telemetry as JSON.（调用约定：cdecl）
native mmr_py_host_get_mem_stats_json takes integer buf, integer cap returns integer
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Queue a simulation-safepoint Python GC & cache trim request for pressure_level (0..3).（调用约定：cdecl）
native mmr_py_host_trim_memory takes integer pressure_level returns integer
// ==================== MmrJapi：1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK ====================
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return total number of unified pure MMR JAPI functions (838).（调用约定：cdecl）
native mmr_engine_japi_api_count takes nothing returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return calibrated deterministic game tick interval in seconds (default 0.01).（调用约定：cdecl）
native mmr_engine_japi_get_tick_interval takes nothing returns real
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 when a pure MMR JAPI name is supported.（调用约定：cdecl）
native mmr_engine_japi_has_api takes string func_name returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Install verified 1.27a pure MMR JAPI, 0x6B sync and match-teardown hooks.（调用约定：cdecl）
native mmr_engine_japi_install_127a takes nothing returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Load binary War3 object table (w3u/w3t/w3b/w3d/w3a/w3h/w3q) into global SLK store.（调用约定：cdecl）
native mmr_engine_japi_slk_load_binary takes integer buf, integer size, integer has_level_col returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return active host sovereignty policy (0=dominant, 1=standalone, 2=defer).（调用约定：cdecl）
native mmr_japi_get_host_policy takes nothing returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 only when explicit conservative host defer policy (mode 2) is active; 0 in default MMR-dominant mode.（调用约定：cdecl）
native mmr_japi_is_defer_effective takes nothing returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Set host sovereignty policy (0=MMR dominant default, 1=force standalone, 2=conservative defer); 0 ok, -1 invalid.（调用约定：cdecl）
native mmr_japi_set_host_policy takes integer mode returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 when an API should defer to the host platform under mode 2.（调用约定：cdecl）
native mmr_japi_should_defer_to_host takes string func_name returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Batch zero-copy read of War3 1.27a CUnit state into 32-byte mmr_unit_snapshot_pod_t array.（调用约定：cdecl）
native mmr_japi_snapshot_collect_units takes integer handles, integer count, integer out_buf, integer out_cap returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Extended batch 32-byte CUnit snapshot collector additionally reporting valid unit count.（调用约定：cdecl）
native mmr_japi_snapshot_collect_units_ex takes integer handles, integer count, integer out_buf, integer out_cap, integer out_valid_count returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 when verified live War3 1.27a CUnit memory snapshot mode is active, 0 otherwise.（调用约定：cdecl）
native mmr_japi_snapshot_is_live_mode takes nothing returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Register or clear offline CUnit snapshot mock reader callback (ignored when live 1.27a memory is active).（调用约定：cdecl）
native mmr_japi_snapshot_set_mock_reader takes integer reader, integer user_data returns nothing
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Query native 0x6B sync TX/RX/CRC/queue telemetry counters as JSON.（调用约定：cdecl）
native mmr_japi_sync_get_stats_json takes integer buf, integer cap returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Feed raw 0x6B wire fields directly into the C reassembler path (offline/self-test injection).（调用约定：cdecl）
native mmr_japi_sync_rx_packet_raw takes integer sender_slot, string cache_name, string mission_key, string key, integer val returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Queue a NUL-safe raw binary payload (up to 65535B) for native 0x6B sync broadcast.（调用约定：cdecl）
native mmr_japi_sync_send_bytes takes string key, integer data, integer byte_len, integer priority returns integer
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Register or clear direct zero-copy binary RX callback invoked on 0x6B reassembly completion.（调用约定：cdecl）
native mmr_japi_sync_set_rx_callback takes integer cb, integer user_data returns nothing
// [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Drain queued 0x6B priority TX chunks under <=512B wire-byte tick budget and dual token buckets.（调用约定：cdecl）
native mmr_japi_sync_tick_flush takes nothing returns integer
// ==================== InlineHook：x86 链式内联钩子与非 LIFO 兼容诊断 ====================
// [InlineHook | x86 链式内联钩子与非 LIFO 兼容诊断] Return count of cooperative chained E9/hotpatch inline hook installations.（调用约定：cdecl）
native mmr_inline_hook_get_chained_install_count takes nothing returns integer
// [InlineHook | x86 链式内联钩子与非 LIFO 兼容诊断] Return count of Non-LIFO inline hook uninstalls switched to atomic bypass relay.（调用约定：cdecl）
native mmr_inline_hook_get_non_lifo_bypass_count takes nothing returns integer
// ==================== EnvCompat：War3 多版本指纹与 KK 对战平台环境探测 ====================
// [EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Re-probe War3 version fingerprint and host platform; return MMR_ENV_* flags.（调用约定：cdecl）
native mmr_env_detect takes nothing returns integer
// [EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Query War3 version fingerprint and KK/YDWE/DzAPI/overlay compatibility as JSON.（调用约定：cdecl）
native mmr_env_get_compat_json takes integer buf, integer cap returns integer
// [EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Query read-only KK/OBS/RTSS/ReShade/DXVK overlay and 12-anchor deep compatibility diagnostics JSON.（调用约定：cdecl）
native mmr_env_get_deep_diag_json takes integer buf, integer cap returns integer
// [EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Return cached MMR_ENV_* environment compatibility flags.（调用约定：cdecl）
native mmr_env_get_flags takes nothing returns integer
// ==================== VaVault：2GB 非 LAA 页文件冷备份泄洪池 ====================
// [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Release a VaVault cold blob handle.（调用约定：cdecl）
native mmr_va_vault_free takes integer vault_handle returns integer
// [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Query byte size of a VaVault generation-tagged handle (0 if invalid/freed).（调用约定：cdecl）
native mmr_va_vault_get_size takes integer vault_handle returns integer
// [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Query Wait-Free VaVault pagefile commitment and mapped-view telemetry JSON.（调用约定：cdecl）
native mmr_va_vault_get_stats_json takes integer buf, integer cap returns integer
// [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Spill cold non-sensitive visual data into anonymous pagefile VaVault with 0 bytes resident VA.（调用约定：cdecl）
native mmr_va_vault_put takes integer data, integer byte_size, integer lifetime returns integer
// [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Read cold payload from VaVault via transient 64 KiB-aligned sliding mapping window.（调用约定：cdecl）
native mmr_va_vault_read takes integer vault_handle, integer rel_offset, integer dst, integer byte_len returns integer
// [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Apply VA-Guard pressure level (0..3) to VaVault sliding window and reclaim empty chunks.（调用约定：cdecl）
native mmr_va_vault_trim_memory takes integer pressure_level returns integer
// ==================== VAGuard：32 位 LAA 虚拟地址水位监控与长局压力瘦身 ====================
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Allocate VirtualAlloc memory preferring high 2GB (MEM_TOP_DOWN) when LAA is active.（调用约定：cdecl）
native mmr_va_guard_alloc_high takes integer size returns integer
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Free a block previously allocated by mmr_va_guard_alloc_high.（调用约定：cdecl）
native mmr_va_guard_free_high takes integer ptr returns nothing
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Return current VA pressure level (0=NORMAL, 1=WARN, 2=HIGH, 3=CRITICAL).（调用约定：cdecl）
native mmr_va_guard_get_level takes nothing returns integer
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Query VA-Guard LAA status, low-2GB free block, pressure level and trim telemetry as JSON.（调用约定：cdecl）
native mmr_va_guard_get_stats_json takes integer buf, integer cap returns integer
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Initialize 32-bit LAA virtual-address pressure monitor and trim callback bus.（调用约定：cdecl）
native mmr_va_guard_init takes nothing returns integer
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Return 1 when process has 4GB Large-Address-Aware (>2GB) virtual address space.（调用约定：cdecl）
native mmr_va_guard_is_laa takes nothing returns integer
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Register a named memory-pressure trim callback.（调用约定：cdecl）
native mmr_va_guard_register_trim_cb takes string name, integer cb, integer ctx returns integer
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Reset match-scoped VA pressure state back to L0 NORMAL.（调用约定：cdecl）
native mmr_va_guard_reset_match takes nothing returns nothing
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Shut down VA-Guard pressure monitor and drain active trim callbacks.（调用约定：cdecl）
native mmr_va_guard_shutdown takes nothing returns nothing
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] 1Hz lock-free throttled VA pressure sample & hysteresis trim dispatcher.（调用约定：cdecl）
native mmr_va_guard_tick_fast takes nothing returns integer
// [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Unregister a named memory-pressure trim callback.（调用约定：cdecl）
native mmr_va_guard_unregister_trim_cb takes string name returns integer
// ==================== MdxAlgo：MDX 骨骼蒙皮与批量视锥 LOD 算法 ====================
// [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Bake multiple skeletal animation clips into a contiguous row-major 3x4 bone matrix VAT buffer.（调用约定：cdecl）
native mmr_mdx_bake_multi_clip_bone_vat takes integer model, integer clip_indices, integer clip_count, integer frames_per_clip, integer out_mat3x4_frames, integer max_floats, integer out_bone_count, integer out_total_frames returns integer
// [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] 4-wide SSE2 batch frustum culling and exact double squared-distance LOD tiering.（调用约定：cdecl）
native mmr_mdx_cull_and_lod_batch takes integer frustum_planes, integer camera_xyz, integer lod_dist_sq, real max_cull_dist_sq, integer aabbs_6f, integer count, integer out_lod_tier returns integer
// [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Destroy a model handle returned by mmr_mdx_parse_memory.（调用约定：cdecl）
native mmr_mdx_destroy takes integer model returns nothing
// [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Pure-integer Q16.16 4-wide SSE2 deterministic distance-squared LOD tiering.（调用约定：cdecl）
native mmr_mdx_eval_lod_q16_batch takes integer cam_x_q16, integer cam_y_q16, integer cam_z_q16, integer thresholds_sq_q16, integer max_cull_dist_sq_q16, integer positions_xyz_q16, integer count, integer out_lod_tier returns integer
// [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Evaluate shortest-arc SLERP dual-clip bone pose cross-fade with zero per-frame heap alloc.（调用约定：cdecl）
native mmr_mdx_eval_pose_blend takes integer model, integer seq_a, real time_a_ms, integer seq_b, real time_b_ms, real blend_alpha, integer out_mat4x4, integer max_bones returns integer
// [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Evaluate skinned vertex positions for a dual-clip blended skeletal pose.（调用约定：cdecl）
native mmr_mdx_eval_skinned_mesh_blend takes integer model, integer mesh_index, integer seq_a, real time_a_ms, integer seq_b, real time_b_ms, real blend_alpha, integer out_xyz_3f, integer max_verts returns integer
// [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Query diffuse, normal and emissive texture indices plus base color factor for a model material.（调用约定：cdecl）
native mmr_mdx_get_material_textures takes integer model, integer material_index, integer out_diffuse_tex, integer out_normal_tex, integer out_emissive_tex, integer out_base_color returns integer
// [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Merge all model submeshes into a single interleaved vertex/index stream.（调用约定：cdecl）
native mmr_mdx_get_merged_mesh_geometry takes integer model, integer out_pos_norm_uv, integer max_verts, integer out_vert_count, integer out_indices, integer max_indices, integer out_index_count, integer out_primary_tex_index returns integer
// [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Extract read-only interleaved static mesh vertices (8 floats/vert) and uint32 triangle indices.（调用约定：cdecl）
native mmr_mdx_get_mesh_geometry takes integer model, integer mesh_index, integer out_pos_norm_uv, integer max_verts, integer out_vert_count, integer out_indices, integer max_indices, integer out_index_count returns integer
// [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Parse a .glb or .mdx model from memory with bounded anti-DoS budget.（调用约定：cdecl）
native mmr_mdx_parse_memory takes integer data, integer byte_len, integer out_model returns integer
// ==================== VfxSystem：四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk） ====================
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Configure quadratic Bezier curve, taper and crossfade ghost duration on an active 3D beam.（调用约定：cdecl）
native mmr_vfx_beam_set_bezier takes integer beam_id, real ctrl_x, real ctrl_y, real ctrl_z, real taper_end, real ghost_fade_sec returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Update start and end world positions of an active 3D beam or lightning bolt.（调用约定：cdecl）
native mmr_vfx_beam_update_endpoints takes integer beam_id, real sx, real sy, real sz, real ex, real ey, real ez returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Clear all active VFX particles, emitters, ribbons, beams and asset instances.（调用约定：cdecl）
native mmr_vfx_clear_all takes nothing returns nothing
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Trigger an immediate particle burst on an active VFX emitter.（调用约定：cdecl）
native mmr_vfx_emitter_burst takes integer emitter_id, integer count returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Attach 116-byte v2 extension (render mode, shape, Curl Noise, terrain bounce, dissolve, distortion, auto-light, sub-emitter) to an emitter.（调用约定：cdecl）
native mmr_vfx_emitter_set_ext takes integer ext returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Update an active VFX emitter world position and yaw orientation.（调用约定：cdecl）
native mmr_vfx_emitter_set_transform takes integer emitter_id, real x, real y, real z, real yaw returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Query Wait-Free VFX active particle/ribbon/beam/asset counts and step latency JSON.（调用约定：cdecl）
native mmr_vfx_get_stats_json takes integer buf, integer cap returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Load a composite .mmrfx JSON or Effekseer .efk/.efkefc VFX asset from memory (<=4 MiB).（调用约定：cdecl）
native mmr_vfx_load_asset_memory takes string tag, integer bytes_ptr, integer byte_len returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Decode and register a custom VFX texture (PNG/WebP/DDS/TGA) from memory.（调用约定：cdecl）
native mmr_vfx_register_texture_memory takes string tag, integer bytes_ptr, integer byte_len returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Create a 3D blade-arc Catmull-Rom or projectile camera-facing ribbon trail (52-byte desc).（调用约定：cdecl）
native mmr_vfx_ribbon_create takes integer desc returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Destroy a 3D ribbon trail handle.（调用约定：cdecl）
native mmr_vfx_ribbon_destroy takes integer ribbon_id returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Append a dual-anchor sword blade base+tip sample to a 3D ribbon arc.（调用约定：cdecl）
native mmr_vfx_ribbon_push_blade takes integer ribbon_id, real base_x, real base_y, real base_z, real tip_x, real tip_y, real tip_z returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Append a single camera-facing projectile sample point to a 3D ribbon trail.（调用约定：cdecl）
native mmr_vfx_ribbon_push_point takes integer ribbon_id, real x, real y, real z, real width_override returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Append a world-space point or dual-anchor blade sample to a 3D ribbon trail.（调用约定：cdecl）
native mmr_vfx_ribbon_push_sample takes integer ribbon_id, real ax, real ay, real az, real bx, real by, real bz, real width_override returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Enable or disable automatic dynamic point light submission from bright VFX.（调用约定：cdecl）
native mmr_vfx_set_auto_light_enabled takes integer enabled returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Enable or disable screen-space distortion quad submission from VFX.（调用约定：cdecl）
native mmr_vfx_set_distortion_enabled takes integer enabled returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Enable or disable terrain height collision bounce for VFX particles.（调用约定：cdecl）
native mmr_vfx_set_terrain_height_enabled takes integer enabled returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a multi-layer composite .mmrfx or .efk VFX instance at a world transform.（调用约定：cdecl）
native mmr_vfx_spawn_asset takes integer asset_id, real x, real y, real z, real yaw, real scale returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a 3D procedural energy beam or fractal branching lightning bolt (76-byte desc).（调用约定：cdecl）
native mmr_vfx_spawn_beam takes integer desc returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a 92-byte multi-hop chain lightning bolt (A->B->C->D) with Bezier bend, ghost fade, impact sparks and auto dynamic lights.（调用约定：cdecl）
native mmr_vfx_spawn_chain_lightning takes integer desc returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a GPU soft-flipbook particle emitter (140-byte mmr_vfx_emitter_desc_t).（调用约定：cdecl）
native mmr_vfx_spawn_emitter takes integer desc returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Directly spawn one-shot burst particles from a 140-byte emitter descriptor.（调用约定：cdecl）
native mmr_vfx_spawn_particles takes integer desc, integer count returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a true 3D Ring shockwave/magic-circle geometry instance (96-byte desc).（调用约定：cdecl）
native mmr_vfx_spawn_ring takes integer desc returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop a spawned composite .mmrfx/.efk VFX asset instance by handle.（调用约定：cdecl）
native mmr_vfx_stop_asset_instance takes integer instance_id returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop an active 3D beam or lightning bolt by handle.（调用约定：cdecl）
native mmr_vfx_stop_beam takes integer beam_id returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop an active particle emitter by handle.（调用约定：cdecl）
native mmr_vfx_stop_emitter takes integer emitter_id returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop an active 3D Ring VFX instance by handle.（调用约定：cdecl）
native mmr_vfx_stop_ring takes integer ring_id returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Apply VA-Guard pressure level (0..3) to trim cold VFX textures and assets (<=12 MiB cap).（调用约定：cdecl）
native mmr_vfx_trim_memory takes integer pressure_level returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Unload a previously loaded VFX composite asset.（调用约定：cdecl）
native mmr_vfx_unload_asset takes integer asset_id returns integer
// [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Unregister a custom VFX texture by handle.（调用约定：cdecl）
native mmr_vfx_unregister_texture takes integer tex_id returns integer
// ==================== AdvancedLighting：高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾） ====================
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Upsert a localized heat haze screen-space distortion emitter (max 64).（调用约定：cdecl）
native mmr_fx_adv_add_heat_emitter takes integer emitter returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Evaluate continuous 24-hour sun direction, ambient light and atmospheric fog state.（调用约定：cdecl）
native mmr_fx_adv_eval_day_night takes real time_of_day, integer out_state returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Read current advanced lighting configuration.（调用约定：cdecl）
native mmr_fx_adv_get_config takes integer out_cfg returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Query advanced lighting hardware tier, shader and reset telemetry.（调用约定：cdecl）
native mmr_fx_adv_get_stats takes integer out_stats returns nothing
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Query advanced lighting telemetry counters as JSON.（调用约定：cdecl）
native mmr_fx_adv_get_stats_json takes integer buf, integer cap returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Initialize tiered INTZ/R16F/APPROX DoF, heat haze, directional shadow and day-night fog subsystem.（调用约定：cdecl）
native mmr_fx_adv_init takes nothing returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Probe active D3D9 device for INTZ / MRT R16F / APPROX depth tier with MSAA fallback.（调用约定：cdecl）
native mmr_fx_adv_probe_depth_tier takes integer device, integer msaa_active returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Remove an active heat haze emitter by ID.（调用约定：cdecl）
native mmr_fx_adv_remove_heat_emitter takes integer id returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Remove a dynamic point light by id (id=0 clears all lights).（调用约定：cdecl）
native mmr_fx_adv_remove_point_light takes integer light_id returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Execute StateBlock-guarded advanced lighting passes on the active D3D9 device.（调用约定：cdecl）
native mmr_fx_adv_render_d3d9 takes integer device, real dt returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Clear active heat haze emitters and frame counters on match reset.（调用约定：cdecl）
native mmr_fx_adv_reset_match takes nothing returns nothing
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Update advanced lighting DoF, heat haze, optional shadow map and day-night configuration.（调用约定：cdecl）
native mmr_fx_adv_set_config takes integer cfg returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Override depth tier selection (0=auto, 1=INTZ, 2=R16F, 3=APPROX).（调用约定：cdecl）
native mmr_fx_adv_set_force_depth_tier takes integer tier returns nothing
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Upsert a 40-byte dynamic world/screen point light for Plan B Mode 2 lighting (max 64).（调用约定：cdecl）
native mmr_fx_adv_set_point_light takes integer light returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Shut down advanced lighting subsystem and release all D3D9 targets and shaders.（调用约定：cdecl）
native mmr_fx_adv_shutdown takes nothing returns nothing
// ==================== SyncDiag：联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断 ====================
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return 1 on simulation thread; 0 and record RENDER_THREAD_MUTATION when called during render phase.（调用约定：cdecl）
native mmr_sync_assert_sim_thread takes string op_name returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Decode an exact 16-byte little-endian sync checkpoint beacon into mmr_sync_beacon_t (returns 1 on success).（调用约定：cdecl）
native mmr_sync_beacon_decode takes integer in_buf, integer in_len, integer out_beacon returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Encode a 16-byte deterministic sync checkpoint beacon into little-endian wire bytes (returns 16 on success).（调用约定：cdecl）
native mmr_sync_beacon_encode takes integer beacon, integer out_buf, integer out_cap returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Start recording a deterministic tick frame with initial RNG seed.（调用约定：cdecl）
native mmr_sync_diag_begin_frame takes integer tick, integer rng_seed returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Compare buffered tick combined hash against peer digest (1=match, 0=desync latched, -1=evicted).（调用约定：cdecl）
native mmr_sync_diag_compare_peer_frame takes integer tick, integer peer_combined_hash64 returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Compare peer frame digest and classify RNG_DIVERGENCE vs HASH_MISMATCH.（调用约定：cdecl）
native mmr_sync_diag_compare_peer_frame_ex takes integer tick, integer peer_combined_hash64, integer peer_rng_hash64, integer peer_rng_calls returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Finalize the active frame, store in the 256-frame ring and return combined FNV-1a 64-bit hash.（调用约定：cdecl）
native mmr_sync_diag_end_frame takes integer game_checksum32, integer spatial_checksum64 returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Export last N buffered frames and events as JSON for Studio Desync Diff Diagnoser (-1 if cap too small).（调用约定：cdecl）
native mmr_sync_diag_export_snapshot_json takes integer buf, integer cap, integer last_n_frames returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query 64-byte latched multi-slot beacon divergence summary with struct_size ABI handshake.（调用约定：cdecl）
native mmr_sync_diag_get_divergence_info takes integer out_info, integer struct_size returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Export latched multi-slot beacon divergence and frozen diagnostic ring report as compact JSON.（调用约定：cdecl）
native mmr_sync_diag_get_divergence_json takes integer buf, integer cap returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return configured local player slot index (0..11) for desync beacon sentinel.（调用约定：cdecl）
native mmr_sync_diag_get_local_slot takes nothing returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query sync diagnostic frame count, total events and first diverged tick.（调用约定：cdecl）
native mmr_sync_diag_get_stats takes integer out_stats returns nothing
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query 56-byte extended sync diagnostics (fpu_drift_count, render_mutation_violations, root cause).（调用约定：cdecl）
native mmr_sync_diag_get_stats_ex takes integer out_stats, integer struct_size returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query sync diagnostic telemetry counters as JSON.（调用约定：cdecl）
native mmr_sync_diag_get_stats_json takes integer buf, integer cap returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Ingest a peer 16-byte checkpoint beacon and detect out-of-order frame divergence (2=matched, 1=stored, 0=diverged, -1=err).（调用约定：cdecl）
native mmr_sync_diag_ingest_peer_beacon takes integer sender_slot, integer buf16, integer byte_len returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Initialize 256-frame multiplayer desync diagnostic ring buffer.（调用约定：cdecl）
native mmr_sync_diag_init takes nothing returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return 1 when multiplayer desync recording is enabled.（调用约定：cdecl）
native mmr_sync_diag_is_enabled takes nothing returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Record one sanitized sync event (up to 32 per frame) into the active frame.（调用约定：cdecl）
native mmr_sync_diag_record_event takes string tag, integer arg0, integer arg1, integer arg2 returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Record local player checkpoint beacon into 12-slot x 16-frame sentinel (2=matched, 1=stored, 0=diverged, -1=err).（调用约定：cdecl）
native mmr_sync_diag_record_local_beacon takes integer frame_idx, integer state_hash, integer rng_lo, integer entity_count, integer flags returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Fold one sampled random value into the current frame FNV-1a 64-bit RNG stream hash.（调用约定：cdecl）
native mmr_sync_diag_record_rng takes integer rng_value returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Clear buffered sync frames, events and divergence latches on match reset.（调用约定：cdecl）
native mmr_sync_diag_reset_match takes nothing returns nothing
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return canonical root-cause identifier (NONE/FPU_CW_DRIFT/RENDER_THREAD_MUTATION/HASH_MISMATCH/RNG_DIVERGENCE).（调用约定：cdecl）
native mmr_sync_diag_root_cause_name takes integer cause_code returns string
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Enable or disable per-frame desync diagnostic recording (zero-impact when disabled).（调用约定：cdecl）
native mmr_sync_diag_set_enabled takes integer enabled returns nothing
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Configure local player slot index (0..11) for multi-slot desync beacon sentinel.（调用约定：cdecl）
native mmr_sync_diag_set_local_slot takes integer local_slot returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Shut down multiplayer desync diagnostic subsystem.（调用约定：cdecl）
native mmr_sync_diag_shutdown takes nothing returns nothing
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Lock x87 53-bit RN-even and canonical MXCSR for a deterministic tick; records drift.（调用约定：cdecl）
native mmr_sync_enter_det_tick takes integer out_prev returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return 1 when the current thread is inside render phase.（调用约定：cdecl）
native mmr_sync_is_render_thread_phase takes nothing returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Restore caller x87/MXCSR state saved by mmr_sync_enter_det_tick.（调用约定：cdecl）
native mmr_sync_leave_det_tick takes integer prev returns nothing
// [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Enter/leave render phase on the current thread (nesting-aware TLS).（调用约定：cdecl）
native mmr_sync_set_render_thread_phase takes integer in_render returns nothing
// ==================== Spatial：C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕 ====================
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Transactionally replace unit positions from a flat array and rebuild the spatial grid.（调用约定：cdecl）
native mmr_spatial_bulk_sync_units takes integer units, integer count returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Destroy an active zero-Handle projectile by ID.（调用约定：cdecl）
native mmr_spatial_destroy_projectile takes integer id returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Copy strictly read-only render instance snapshot (never mutates simulation).（调用约定：cdecl）
native mmr_spatial_export_render_instances takes integer out_instances, integer max_instances returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Zero-copy 32-byte POD pack of active units (0xFFFFFFFF=ALL, unaligned-safe, wait-free vs sim).（调用约定：cdecl）
native mmr_spatial_export_render_instances_32b takes integer out_pod32, integer max_count, integer archetype_filter returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Wait-free unaligned-safe 32-byte POD interpolated render export with archetype filter and teleport snap.（调用约定：cdecl）
native mmr_spatial_export_render_instances_32b_interp takes integer out_pod32, integer max_count, integer archetype_filter, real alpha returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Wait-free read-only logic-render interpolated snapshot export with shortest-arc yaw and teleport anti-streaking.（调用约定：cdecl）
native mmr_spatial_export_render_instances_interp takes integer out_instances, integer max_instances, real alpha returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Return versioned C function pointer table for Cython PyCapsule zero-ctypes calls.（调用约定：cdecl）
native mmr_spatial_get_api_table takes nothing returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose persistent flat hit-event POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
native mmr_spatial_get_hit_event_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Query 96-byte spatial v2 performance and determinism telemetry struct.（调用约定：cdecl）
native mmr_spatial_get_perf_stats takes integer out_stats returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Query spatial v2 throughput, SIMD state and 64-bit state hash as JSON.（调用约定：cdecl）
native mmr_spatial_get_perf_stats_json takes integer buf, integer cap returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose persistent flat projectile POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
native mmr_spatial_get_projectile_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose zero-copy read-only render instance mailbox buffer.（调用约定：cdecl）
native mmr_spatial_get_render_instance_buffer takes integer out_ptr, integer out_count, integer out_stride returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Return 1 when SSE2 batch path is active.（调用约定：cdecl）
native mmr_spatial_get_simd_mode takes nothing returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Query spatial engine telemetry and sync checksum as JSON.（调用约定：cdecl）
native mmr_spatial_get_stats_json takes integer buf, integer cap returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Return deterministic 64-bit FNV-1a spatial sync checksum (low 32 bits in JASS).（调用约定：cdecl）
native mmr_spatial_get_sync_checksum takes nothing returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose persistent flat unit POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
native mmr_spatial_get_unit_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Initialize deterministic 2D spatial grid and zero-Handle projectile engine.（调用约定：cdecl）
native mmr_spatial_init takes integer cfg returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Mark a spatial entity as teleported so next logic-render interpolation snaps cleanly without streaking.（调用约定：cdecl）
native mmr_spatial_mark_unit_teleport takes integer entity_id returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Local read-only nearest unit pick that never mutates sync state.（调用约定：cdecl）
native mmr_spatial_pick_nearest_local takes real x, real y, integer out_handle returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic sync circle query returning ascending HandleID list.（调用约定：cdecl）
native mmr_spatial_query_circle_sync takes real x, real y, real radius, integer out_handles, integer cap returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16/int64 circular sector (cone) query sorted by (dist_sq_q16, entity_id).（调用约定：cdecl）
native mmr_spatial_query_cone takes integer cx_q16, integer cy_q16, integer radius_q16, integer yaw_q16, integer half_angle_q16, integer team_mask, integer exclude_entity, integer filter_flags, integer out_hits, integer max_hits returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic sync cone query returning ascending HandleID list.（调用约定：cdecl）
native mmr_spatial_query_cone_sync takes real x, real y, real radius, real angle, real arc, integer out_handles, integer cap returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Local read-only circle query for UI/hover that never mutates sync state.（调用约定：cdecl）
native mmr_spatial_query_local_readonly takes real x, real y, real radius, integer out_handles, integer cap returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16/int64 rotated rectangle (OBB) query sorted by (dist_sq_q16, entity_id).（调用约定：cdecl）
native mmr_spatial_query_obb takes integer cx_q16, integer cy_q16, integer half_len_q16, integer half_wid_q16, integer yaw_q16, integer team_mask, integer exclude_entity, integer filter_flags, integer out_hits, integer max_hits returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic batch AoE radius queries emitting (query_idx, entity_id, dist_sq_q16).（调用约定：cdecl）
native mmr_spatial_query_radius_batch takes integer queries, integer query_count, integer out_hits, integer max_total_hits returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic sync AABB query returning ascending HandleID list.（调用约定：cdecl）
native mmr_spatial_query_rect_sync takes real x0, real y0, real x1, real y1, integer out_handles, integer cap returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Rebuild the uniform 2D spatial grid explicitly.（调用约定：cdecl）
native mmr_spatial_rebuild_grid takes nothing returns nothing
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Remove a unit from the spatial index by HandleID.（调用约定：cdecl）
native mmr_spatial_remove_unit takes integer handle_id returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Clear all spatial units, projectiles, hit rings and sync checksum on match reset.（调用约定：cdecl）
native mmr_spatial_reset_match takes nothing returns nothing
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Enable or disable SSE2 batch path (bit-exact with scalar path).（调用约定：cdecl）
native mmr_spatial_set_simd_mode takes integer enable returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Shut down spatial and projectile engine.（调用约定：cdecl）
native mmr_spatial_shutdown takes nothing returns nothing
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Spawn a zero-Handle projectile into the C simulation pool.（调用约定：cdecl）
native mmr_spatial_spawn_projectile takes integer proj returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Step all projectiles deterministically and emit sorted collision events.（调用约定：cdecl）
native mmr_spatial_step_projectiles takes real dt, integer out_hits, integer max_hits returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic batch projectile/homing step with grid collision; returns hit count.（调用约定：cdecl）
native mmr_spatial_step_projectiles_batch takes integer projs, integer proj_count, integer dt_q16, integer out_hits, integer max_hits, integer out_state_hash returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16 swept-capsule CCD projectile step sorted by (t_hit_q16, entity_id, proj_idx) with zero tunneling.（调用约定：cdecl）
native mmr_spatial_step_projectiles_ccd takes integer projs, integer proj_count, integer dt_q16, integer out_hits, integer max_hits, integer out_state_hash returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16 batch unit movement, separation and bounds clamp; returns processed count.（调用约定：cdecl）
native mmr_spatial_step_units_kinematics_batch takes integer units, integer count, integer params, integer out_state_hash returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16 swept-circle movement against obstacles, units, bounds and optional terrain blocker.（调用约定：cdecl）
native mmr_spatial_sweep_move takes integer mover_entity_id, integer start_x_q16, integer start_y_q16, integer dx_q16, integer dy_q16, integer radius_q16, integer unit_team_mask, integer sweep_flags, integer obstacles, integer obstacle_count, integer terrain_cb, integer terrain_user_data, integer out_result returns integer
// [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Insert or update a unit in the deterministic spatial index.（调用约定：cdecl）
native mmr_spatial_upsert_unit takes integer unit returns integer
// ==================== HttpClient：异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞） ====================
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Cancel a pending or in-flight HTTPS request immediately and abort active I/O or retry backoff.（调用约定：cdecl）
native mmr_http_cancel takes integer req_id returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Wait up to max_wait_ms (clamped 0..5000) for current-match HTTPS requests to finish; returns remaining pending count.（调用约定：cdecl）
native mmr_http_flush takes integer max_wait_ms returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Query async HTTPS pool telemetry counters as compact JSON.（调用约定：cdecl）
native mmr_http_get_stats_json takes integer buf, integer cap returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Query request state (0=not found, 1=pending, 2=completed, 3=cancelled) and fill 48-byte mmr_http_response_meta_t.（调用约定：cdecl）
native mmr_http_get_status takes integer req_id, integer out_meta returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Initialize async WinHTTP TLS worker pool with optional 48-byte mmr_http_config_t (NULL uses safe defaults).（调用约定：cdecl）
native mmr_http_init takes integer cfg returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Pop one completed or cancelled HTTPS request ID without blocking the game main thread.（调用约定：cdecl）
native mmr_http_poll_ready takes integer out_req_id returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Copy completed HTTPS response body bytes into caller buffer (pass NULL to query exact byte length).（调用约定：cdecl）
native mmr_http_read_response_body takes integer req_id, integer out_buf, integer out_cap returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Copy completed UTF-8 response headers into caller buffer (pass NULL to query byte length excluding NUL).（调用约定：cdecl）
native mmr_http_read_response_headers takes integer req_id, integer out_buf, integer out_cap returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Release completed or cancelled HTTPS request slot and free response buffers.（调用约定：cdecl）
native mmr_http_release takes integer req_id returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Cancel match-scoped HTTPS requests, drop pending results, clear host allowlist, and reset rate limiter.（调用约定：cdecl）
native mmr_http_reset_match takes nothing returns nothing
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Set comma-separated allowed HTTPS hosts (exact or *.domain.com wildcard); NULL or empty clears the allowlist.（调用约定：cdecl）
native mmr_http_set_allowed_hosts takes string csv_hosts returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Update async HTTPS timeouts, retry limits, token-bucket rate limits, payload caps, and localhost security flags.（调用约定：cdecl）
native mmr_http_set_config takes integer cfg returns integer
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Cancel in-flight HTTPS requests, join worker threads, and unload WinHTTP cleanly.（调用约定：cdecl）
native mmr_http_shutdown takes nothing returns nothing
// [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Submit a non-blocking HTTPS request (GET/POST/PUT/DELETE/PATCH/HEAD) with custom headers and return positive req_id or negative error.（调用约定：cdecl）
native mmr_http_submit takes string method, string url, string headers_utf8, integer body, integer body_len, integer timeout_ms, integer flags returns integer
// ==================== Audio：独立 5 轨无锁 SPSC 流式音频与 3D 空间音效 ====================
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Crossfade and loop a streaming BGM track with custom loop points.（调用约定：cdecl）
native mmr_audio_bgm_play takes string path, integer fade_in_ms, integer loop_start_ms, integer loop_end_ms returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Fade out and stop active BGM tracks.（调用约定：cdecl）
native mmr_audio_bgm_stop takes integer fade_out_ms returns nothing
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Get current linear gain for an audio bus.（调用约定：cdecl）
native mmr_audio_get_bus_volume takes integer bus returns real
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Query lock-free audio backend health and SPSC ring diagnostics as JSON.（调用约定：cdecl）
native mmr_audio_get_diag_json takes integer buf, integer cap returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Query active audio voice counts, bus gains and VFS streaming counters.（调用约定：cdecl）
native mmr_audio_get_stats takes integer out_stats returns nothing
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Initialize 5-bus miniaudio streaming audio subsystem.（调用约定：cdecl）
native mmr_audio_init takes integer config returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Play a 2D streaming sound with random pitch jitter.（调用约定：cdecl）
native mmr_audio_play_2d takes integer bus, string path, real volume, real pitch_min, real pitch_max, integer p_loop returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Play a 3D spatialized sound with equal-power panning and distance attenuation/LPF.（调用约定：cdecl）
native mmr_audio_play_3d takes integer bus, string path, real x, real y, real z, real min_dist, real max_dist, real volume, real pitch_min, real pitch_max, integer enable_distance_lpf returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Stop all active audio voices and clear bus filter state on match teardown.（调用约定：cdecl）
native mmr_audio_reset_match takes nothing returns nothing
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Configure Render-Only 3D audio distance attenuation model, rolloff factor and stereo pan spread.（调用约定：cdecl）
native mmr_audio_set_3d_config takes integer rolloff_model, real rolloff_factor, real pan_spread returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Configure single-pole IIR lowpass cutoff frequency in Hz (0 disables).（调用约定：cdecl）
native mmr_audio_set_bus_lowpass takes integer bus, real cutoff_hz returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Mute or unmute an audio bus.（调用约定：cdecl）
native mmr_audio_set_bus_mute takes integer bus, integer muted returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Set linear gain (0.0..4.0) for one of the 5 audio buses.（调用约定：cdecl）
native mmr_audio_set_bus_volume takes integer bus, real volume returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Update 3D audio listener position and orientation vectors.（调用约定：cdecl）
native mmr_audio_set_listener takes real x, real y, real z, real fx, real fy, real fz, real ux, real uy, real uz returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Smoothly update world position of an active 3D audio voice (Render-Only).（调用约定：cdecl）
native mmr_audio_set_voice_position takes integer voice_id, real x, real y, real z returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Shut down audio subsystem and release all streaming voices.（调用约定：cdecl）
native mmr_audio_shutdown takes nothing returns nothing
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Stop and release an active voice by handle.（调用约定：cdecl）
native mmr_audio_stop_voice takes integer voice_id returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Non-blocking audio cache and silent-voice budget trim under VA pressure (32/24/12/4 MiB).（调用约定：cdecl）
native mmr_audio_trim_memory takes integer pressure_level returns integer
// ==================== AssetLoader：高速资源流式解码与多厂商 GPU 纹理格式适配 ====================
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Apply in-place SSE2 2-pass RGB alpha-bleed on transparent edges (eliminates bilinear dark halos).（调用约定：cdecl）
native mmr_asset_alpha_bleed_rgba32 takes integer pixels, integer width, integer height returns integer
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Poll one decoded Render-Only texture payload from the async ready queue.（调用约定：cdecl）
native mmr_asset_async_poll_ready takes integer out_result returns integer
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Release pixel memory owned by a polled mmr_asset_async_result_t.（调用约定：cdecl）
native mmr_asset_async_release_result takes integer result returns nothing
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Submit a Render-Only background async texture/icon/decal pre-decode request.（调用约定：cdecl）
native mmr_asset_async_submit takes integer req returns integer
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Query render-only asset/ZVFS cache telemetry as JSON.（调用约定：cdecl）
native mmr_asset_get_perf_stats_json takes integer buf, integer cap returns integer
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Return active asset_loader VA pressure level (0..3).（调用约定：cdecl）
native mmr_asset_get_pressure_level takes nothing returns integer
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Return active asset_loader runtime SIMD tier (0=Scalar, 1=SSE2, 2=AVX2).（调用约定：cdecl）
native mmr_asset_get_simd_tier takes nothing returns integer
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Negotiate BCn passthrough or BGRA8 fallback texture format for the GPU vendor/caps.（调用约定：cdecl）
native mmr_asset_select_gpu_format takes integer vendor_id, integer caps_flags, integer src_fmt returns integer
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Dynamically shrink ZVFS LRU caches (64/16/4/0 MiB) and release idle ZSTD_DCtx pool slots.（调用约定：cdecl）
native mmr_asset_trim_memory takes integer pressure_level returns integer
// ==================== Instancing：D3D9Ex SM3.0 硬件实例化与千怪 VAT ====================
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a morph-VAT crowd archetype from pre-baked vertex frames (<=120 frames, <=16 MiB).（调用约定：cdecl）
native mmr_inst_bake_vat_from_frames takes integer archetype_id, integer base_pos_norm_uv, integer vert_count, integer indices, integer idx_count, integer baked_frames_xyz, integer frame_count, real duration_sec returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Return 1 only when both shadow and picking consumers are closed and short-circuit is allowed.（调用约定：cdecl）
native mmr_inst_can_short_circuit_native takes nothing returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Clear all registered archetype short-circuit DrawCall signatures.（调用约定：cdecl）
native mmr_inst_clear_short_circuit_sigs takes nothing returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Clear all registered native draw short-circuit zones.（调用约定：cdecl）
native mmr_inst_clear_short_circuit_zones takes nothing returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Query hardware instancing and VAT telemetry counters as JSON.（调用约定：cdecl）
native mmr_inst_get_stats_json takes integer buf, integer cap returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Initialize D3D9Ex SM 3.0 hardware instancing and VAT subsystem.（调用约定：cdecl）
native mmr_inst_init takes nothing returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Probe D3D9 device for SM 3.0 A32B32G32R32F Vertex Texture Fetch support.（调用约定：cdecl）
native mmr_inst_probe_vtf_support takes integer device returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a skinned crowd archetype mesh and VAT bone matrix table.（调用约定：cdecl）
native mmr_inst_register_crowd_archetype takes integer archetype_id, integer desc returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a 24-byte precise DrawCall vertex/prim signature for safe archetype-level native short-circuiting.（调用约定：cdecl）
native mmr_inst_register_short_circuit_sig takes integer sig returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a 3D world zone where native War3 unit draws are short-circuited by VAT instancing.（调用约定：cdecl）
native mmr_inst_register_short_circuit_zone takes integer zone_id, real x, real y, real z, real radius returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a D3DPOOL_DEFAULT texture in the shared instancing material LRU pool.（调用约定：cdecl）
native mmr_inst_register_texture_memory takes string tag, integer bytes_ptr, integer byte_len returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Render submitted crowd archetypes via Tier A VAT VTF or Tier B legacy fallback.（调用约定：cdecl）
native mmr_inst_render_crowd_d3d9 takes integer device, integer view_proj_4x4 returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Render submitted projectiles in a single SetStreamSourceFreq instanced DrawCall.（调用约定：cdecl）
native mmr_inst_render_projectiles_d3d9 takes integer device, integer view_proj_4x4 returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Clear submitted projectile and crowd instance buffers on match reset.（调用约定：cdecl）
native mmr_inst_reset_match takes nothing returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register multi-clip animation ranges inside a single VAT atlas for a crowd archetype.（调用约定：cdecl）
native mmr_inst_set_archetype_clips takes integer archetype_id, integer clips, integer clip_count returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Attach a simplified LOD 1..3 mesh to a VAT crowd archetype.（调用约定：cdecl）
native mmr_inst_set_archetype_lod_mesh takes integer archetype_id, integer lod_level, integer verts, integer vcount, integer indices, integer icount returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Bind 48-byte PBR-Lite texture/team-mask/lighting material descriptor to a VAT crowd archetype.（调用约定：cdecl）
native mmr_inst_set_archetype_material takes integer desc returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Configure render-thread frustum culling and 4-tier distance LOD thresholds for VAT crowds.（调用约定：cdecl）
native mmr_inst_set_cull_lod_config takes integer enable_cull, real lod1_dist, real lod2_dist, real lod3_dist, real max_cull_dist returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Force Tier B legacy shared-pose constant-table fallback mode (<=16 buckets).（调用约定：cdecl）
native mmr_inst_set_force_legacy_fallback takes integer enabled returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Configure 28-byte projectile instancing visual style (texture, Additive/Alpha, billboard, velocity stretch, HDR).（调用约定：cdecl）
native mmr_inst_set_projectile_style takes integer style returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Configure native scene takeover safety policy (shadow & picking consumer gate).（调用约定：cdecl）
native mmr_inst_set_takeover_policy takes integer policy returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Shut down D3D9 hardware instancing subsystem and release GPU resources.（调用约定：cdecl）
native mmr_inst_shutdown takes nothing returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 4096 crowd instances for a registered archetype.（调用约定：cdecl）
native mmr_inst_submit_crowd takes integer archetype_id, integer instances, integer count returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 16384 pre-packed 32-byte POD crowd instances directly to VAT instancing.（调用约定：cdecl）
native mmr_inst_submit_crowd_raw32 takes integer archetype_id, integer pod32_ptr, integer count returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 2048 hardware-instanced projectiles/particles for batch draw.（调用约定：cdecl）
native mmr_inst_submit_projectiles takes integer items, integer count returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Evict idle zero-instance VAT crowd archetypes under VA pressure.（调用约定：cdecl）
native mmr_inst_trim_memory takes integer pressure_level returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Unregister a crowd archetype and release its GPU mesh/VAT resources.（调用约定：cdecl）
native mmr_inst_unregister_crowd_archetype takes integer archetype_id returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Unregister a texture from the instancing material pool.（调用约定：cdecl）
native mmr_inst_unregister_texture takes integer tex_id returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Free a mesh chunking result allocated by mmr_skin_chunk_mesh.（调用约定：cdecl）
native mmr_skin_chunk_free takes integer result returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Partition a skinned mesh into <=72-bone hardware skinning chunks.（调用约定：cdecl）
native mmr_skin_chunk_mesh takes integer verts, integer vcount, integer indices, integer icount, integer max_bones_per_chunk, integer out_result returns integer
// ==================== AnimHook：单位骨骼动画接管、视觉插值与对象池原子重置钩子 ====================
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Increment thread-local animation hook bypass depth.（调用约定：cdecl）
native anim_hook_begin_bypass takes nothing returns nothing
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Bind a unit handle directly to a sprite pointer.（调用约定：cdecl）
native anim_hook_bind_handle_sprite takes integer handle_id, integer sprite_ptr returns nothing
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Clear all managed unit handles and sprite pointers.（调用约定：cdecl）
native anim_hook_clear_all takes nothing returns nothing
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Clear all active CSprite visual interpolation entries and reset applied counter.（调用约定：cdecl）
native anim_hook_clear_all_visual_interps takes nothing returns nothing
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Clear active visual interpolation state for a single unit handle.（调用约定：cdecl）
native anim_hook_clear_visual_interp takes integer unit_handle returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Decrement thread-local animation hook bypass depth.（调用约定：cdecl）
native anim_hook_end_bypass takes nothing returns nothing
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return number of blocked engine animation calls.（调用约定：cdecl）
native anim_hook_get_blocked_count takes nothing returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return base address of Game.dll if loaded.（调用约定：cdecl）
native anim_hook_get_game_base takes nothing returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return cumulative number of CSprite frames updated by visual interpolation.（调用约定：cdecl）
native anim_hook_get_interp_applied_count takes nothing returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return current number of active CSprite visual interpolation entries.（调用约定：cdecl）
native anim_hook_get_interp_count takes nothing returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return number of passed engine animation calls.（调用约定：cdecl）
native anim_hook_get_passed_count takes nothing returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Initialize animation hook runtime and TLS state.（调用约定：cdecl）
native anim_hook_init takes nothing returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Install verified 1.27a animation suppression hooks.（调用约定：cdecl）
native anim_hook_install_127a takes nothing returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Install animation suppression hooks with explicit RVAs.（调用约定：cdecl）
native anim_hook_install_rvas takes integer rva_set_anim_idx, integer rva_set_anim_tag, integer rva_handle_to_unit, integer sprite_offset returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return 1 when animation suppression hooks are active.（调用约定：cdecl）
native anim_hook_is_active takes nothing returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return 1 when the 1.27a CSprite::AdvanceInterpolators cooperative visual-interp hook is active.（调用约定：cdecl）
native anim_hook_is_interp_active takes nothing returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Atomically clear managed animation lock, visual interp slot and cached CSprite binding for pooled unit recycle.（调用约定：cdecl）
native anim_hook_reset_unit_for_pool takes integer handle_id returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Batch-clear animation lock, visual interp and CSprite bindings for recycled pooled unit handles.（调用约定：cdecl）
native anim_hook_reset_units_for_pool_batch takes integer handle_ids, integer count returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Enable or disable animation suppression for a unit handle.（调用约定：cdecl）
native anim_hook_set_managed_handle takes integer handle_id, integer managed returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Enable or disable animation suppression for a sprite pointer.（调用约定：cdecl）
native anim_hook_set_managed_sprite takes integer sprite_ptr, integer managed returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Set a 144/240Hz Render-Only CSprite visual position interpolation segment for a unit handle.（调用约定：cdecl）
native anim_hook_set_visual_interp takes integer unit_handle, real x0, real y0, real z0, real x1, real y1, real z1, real duration_sec, integer use_z returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Batch-submit 48-byte mmr_anim_visual_interp_bin_t quadratic CSprite visual interpolation items.（调用约定：cdecl）
native anim_hook_set_visual_interp_batch takes integer items, integer count returns integer
// [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Uninstall animation hooks and clear managed sprites.（调用约定：cdecl）
native anim_hook_shutdown takes nothing returns nothing
// ==================== RenderEngineU3D：U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览） ====================
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 更新节点渲染动画控制器的布尔参数。（调用约定：cdecl）
native mmr_re_animator_set_bool takes integer p_handle, string param, integer value returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点加载 JSON 描述的渲染层动画状态机控制器。（调用约定：cdecl）
native mmr_re_animator_set_controller_json takes integer p_handle, string controller_json returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 更新节点渲染动画控制器的浮点参数（如移动速率、混合权重）。（调用约定：cdecl）
native mmr_re_animator_set_float takes integer p_handle, string param, real value returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 触发节点渲染动画控制器的一次性 Trigger 过渡事件。（调用约定：cdecl）
native mmr_re_animator_trigger takes integer p_handle, string name returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建独立离屏相机（用于 3D 单位肖像、画中画、过场渲染或小地图渲染）。（调用约定：cdecl）
native mmr_re_camera_create takes string name returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 配置相机位姿（eye/target/up）、透视 FOV 或正交尺寸、裁剪面、清屏色、图层掩码与渲染帧间隔。（调用约定：cdecl）
native mmr_re_camera_set_desc takes integer p_handle, integer desc_ptr returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 将离屏相机的渲染输出绑定到指定 RenderTexture 句柄。（调用约定：cdecl）
native mmr_re_camera_set_target_rt takes integer p_handle, integer target_rt returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 销毁指定渲染资源句柄（Shader / Texture / Material / MPB / Mesh / GameObject / Volume / Feature / RT / Camera）。（调用约定：cdecl）
native mmr_re_destroy_handle takes integer p_handle returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 执行渲染与表现层 JSON 指令（配置 P3~P6 气候/草地/镜头脉冲/视觉慢放/后处理冲击/透明折射壳体/GPU 运动体/多轨混音等）。（调用约定：cdecl）
native mmr_re_exec_json takes string cmd_json, integer out_buf, integer cap returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建可编程渲染管线扩展 Pass（RenderFeature，支持全屏 Blit 或按图层绘制，挂载 5 大管线注入点）。（调用约定：cdecl）
native mmr_re_feature_create takes string name, integer desc_ptr returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 更新 RenderFeature 的注入点、绘制模式、优先级、图层掩码及材质/MPB。（调用约定：cdecl）
native mmr_re_feature_set_desc takes integer p_handle, integer desc_ptr returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 动态开关指定的自定义 RenderFeature 扩展 Pass。（调用约定：cdecl）
native mmr_re_feature_set_enabled takes integer p_handle, integer enabled returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查询 U1~U5 渲染引擎当前支持的 ABI 版本号（v2~v5）。（调用约定：cdecl）
native mmr_re_get_abi_version takes nothing returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 按请求的 ABI 版本（2..5）获取渲染引擎 C 函数指针表地址，供高层 SDK 直接分发。（调用约定：cdecl）
native mmr_re_get_c_api_table takes integer requested_abi returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查询渲染引擎实时统计 JSON（DrawCall、可见三角形、20-Pass GPU 耗时与活动对象数）。（调用约定：cdecl）
native mmr_re_get_stats_json takes integer out_buf, integer cap returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 将场景节点绑定到 War3 原生单位句柄，自动同步跟随单位世界位姿与骨骼。（调用约定：cdecl）
native mmr_re_go_bind_war3_unit takes integer p_handle, integer unit_handle returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建 U3D 场景树节点（GameObject）并返回句柄。（调用约定：cdecl）
native mmr_re_go_create takes string name returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 控制场景节点的启用与可见性（1=激活，0=隐藏停用）。（调用约定：cdecl）
native mmr_re_go_set_active takes integer p_handle, integer active returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置场景节点的 32 位渲染图层掩码，供相机与自定义 RenderFeature 过滤。（调用约定：cdecl）
native mmr_re_go_set_layer takes integer p_handle, integer layer_mask returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 初始化无窗口 DX11 渲染设备用于离线验证或工具链预览（allow_warp=1 允许软件光栅化兜底）。（调用约定：cdecl）
native mmr_re_init_headless takes integer allow_warp returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查询现代 DX11 渲染引擎是否已初始化就绪（1=就绪，0=未就绪）。（调用约定：cdecl）
native mmr_re_is_ready takes nothing returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 移除场景节点上的动态光源组件。（调用约定：cdecl）
native mmr_re_light_remove takes integer p_handle returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点挂载或更新动态光源（方向光/点光源/聚光灯，含颜色、强度、范围、聚光角与图层掩码）。（调用约定：cdecl）
native mmr_re_light_set takes integer p_handle, integer light_desc_ptr returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从场景 JSON 字符串或文件路径批量创建节点与资源，返回含 scene_id 与句柄表的清单 JSON。（调用约定：cdecl）
native mmr_re_load_scene_json takes string input, integer out_buf, integer cap returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 深拷贝已有材质（保留全部属性、纹理、关键字与渲染状态）并返回新句柄。（调用约定：cdecl）
native mmr_re_material_clone takes integer p_handle returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 基于指定着色器句柄创建新的材质实例。（调用约定：cdecl）
native mmr_re_material_create takes integer shader returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置材质浮点属性（如金属度、粗糙度、自发光强度）。（调用约定：cdecl）
native mmr_re_material_set_float takes integer p_handle, string prop, real value returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 启用或关闭材质着色器变体关键字（1=启用，0=关闭）。（调用约定：cdecl）
native mmr_re_material_set_keyword takes integer p_handle, string name, integer enabled returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 切换材质当前绑定的着色器句柄。（调用约定：cdecl）
native mmr_re_material_set_shader takes integer p_handle, integer shader returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置材质渲染状态结构体（render_queue、混合模式、背面剔除、深度读写与阴影标志）。（调用约定：cdecl）
native mmr_re_material_set_state takes integer p_handle, integer state_ptr returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 将纹理句柄绑定到材质的指定采样器属性名。（调用约定：cdecl）
native mmr_re_material_set_texture takes integer p_handle, string prop, integer tex returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置材质四维向量或 RGBA 颜色属性。（调用约定：cdecl）
native mmr_re_material_set_vec4 takes integer p_handle, string prop, real x, real y, real z, real w returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从自定义 40 字节顶点数组与 uint32 索引数组直接创建网格资源。（调用约定：cdecl）
native mmr_re_mesh_create_raw takes integer verts_ptr, integer vert_count, integer indices_ptr, integer index_count returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查找内置基础几何体网格（如 MMR/Primitive/Cube、Sphere、Plane、Cylinder、Quad）。（调用约定：cdecl）
native mmr_re_mesh_find_primitive takes string name returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从 glTF 2.0 (.glb) 文件加载 3D 网格（支持缩放、初始偏航角及 Y-Up 转 War3 Z-Up 坐标系）。（调用约定：cdecl）
native mmr_re_mesh_load_glb takes string path, real scale, real yaw_deg, integer y_up_to_z_up returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 清空材质属性块内的全部逐实例属性覆盖。（调用约定：cdecl）
native mmr_re_mpb_clear takes integer p_handle returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建材质属性块（MaterialPropertyBlock），用于同材质多对象轻量逐实例参数覆盖。（调用约定：cdecl）
native mmr_re_mpb_create takes nothing returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 在材质属性块中覆盖指定浮点属性。（调用约定：cdecl）
native mmr_re_mpb_set_float takes integer p_handle, string prop, real value returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 在材质属性块中覆盖指定纹理槽位。（调用约定：cdecl）
native mmr_re_mpb_set_texture takes integer p_handle, string prop, integer tex returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 在材质属性块中覆盖指定四维向量或 RGBA 颜色属性。（调用约定：cdecl）
native mmr_re_mpb_set_vec4 takes integer p_handle, string prop, real x, real y, real z, real w returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 立即清空场景节点粒子系统中当前存活的全部粒子。（调用约定：cdecl）
native mmr_re_particle_clear takes integer p_handle returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从场景节点的 GPU 粒子系统立即爆发发射指定数量粒子。（调用约定：cdecl）
native mmr_re_particle_emit takes integer p_handle, integer burst_count returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点配置 U4 GPU 粒子系统描述 JSON（desc_json 为空时移除组件）。（调用约定：cdecl）
native mmr_re_particle_set_json takes integer p_handle, string desc_json returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置渲染器标志位（1=投射阴影，2=接收阴影，4=Alpha 裁剪，8=隐藏原生 War3 模型）。（调用约定：cdecl）
native mmr_re_renderer_set_flags takes integer p_handle, integer flags returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点的指定材质槽位绑定材质句柄。（调用约定：cdecl）
native mmr_re_renderer_set_material takes integer p_handle, integer slot, integer material returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点挂接要渲染的 3D 网格句柄。（调用约定：cdecl）
native mmr_re_renderer_set_mesh takes integer p_handle, integer mesh returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点绑定逐实例材质属性块（MaterialPropertyBlock）。（调用约定：cdecl）
native mmr_re_renderer_set_mpb takes integer p_handle, integer mpb returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建离屏渲染目标纹理 RenderTexture（支持 RGBA8 / RGBA16F / R11G11B10F 与可选深度缓冲）。（调用约定：cdecl）
native mmr_re_rt_create takes integer width, integer height, integer color_format, integer has_depth returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 借用 RenderTexture 的颜色附件纹理句柄，供其他材质或后处理采样。（调用约定：cdecl）
native mmr_re_rt_get_texture takes integer p_handle returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 获取 RenderTexture 对应的 w3ui ImGui 纹理 ID，直接显示于 3D 头像或自定义面板。（调用约定：cdecl）
native mmr_re_rt_get_ui_tex_id takes integer p_handle returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从本地或 VFS 路径加载并编译 HLSL 着色器文件，返回着色器句柄。（调用约定：cdecl）
native mmr_re_shader_create_from_file takes string path returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从离线烘焙的 MMRS02 预编译着色器字节码创建着色器（运行期零 D3DCompile 依赖，发布版推荐）。（调用约定：cdecl）
native mmr_re_shader_create_from_mmrs takes string name, integer bytes_ptr, integer byte_len returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从 HLSL 源码字符串创建自定义着色器（开发调试用；发布版推荐使用离线 .mmrs）。（调用约定：cdecl）
native mmr_re_shader_create_from_source takes string name, string src, integer byte_len returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 按名称查找内置着色器（如 MMR/Lit、MMR/Unlit、MMR/Particles），返回着色器句柄。（调用约定：cdecl）
native mmr_re_shader_find_builtin takes string name returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 读取指定着色器最近一次编译或加载错误日志到 UTF-8 缓冲区，返回写入字节数。（调用约定：cdecl）
native mmr_re_shader_get_last_error takes integer p_handle, integer out_buf, integer cap returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 导出着色器的材质属性与纹理槽位反射 JSON，供脚本和编辑器动态绑定参数。（调用约定：cdecl）
native mmr_re_shader_get_reflection_json takes integer p_handle, integer out_buf, integer cap returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 运行期热重载已有着色器的 HLSL 源码（src 为空时按原文件路径重载）。（调用约定：cdecl）
native mmr_re_shader_reload takes integer p_handle, string src, integer byte_len returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 使用新的离线 MMRS02 字节码热重载已有着色器。（调用约定：cdecl）
native mmr_re_shader_reload_mmrs takes integer p_handle, integer bytes_ptr, integer byte_len returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 关闭无头 DX11 渲染会话并释放离线渲染资源。（调用约定：cdecl）
native mmr_re_shutdown_headless takes nothing returns nothing
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 一次性提交紧凑二进制渲染命令批（变换、材质/MPB、光源、粒子、相机等），降低跨语言 FFI 开销。（调用约定：cdecl）
native mmr_re_submit_batch takes integer buf, integer byte_len returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 配置指定索引的现代地形 PBR/法线/细节层 JSON（index=0xFFFFFFFF 且 desc_json 为空时重置全部层）。（调用约定：cdecl）
native mmr_re_terrain_set_layer_json takes integer index, string desc_json returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从内存 RGBA8 像素缓冲区创建 2D 纹理并返回句柄。（调用约定：cdecl）
native mmr_re_texture_create_rgba takes integer rgba_ptr, integer width, integer height, integer flags returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从磁盘或 VFS 加载纹理（支持 PNG/DDS/BLP/WebP/TGA，flags 控制 sRGB/Mipmap/CubeMap）。（调用约定：cdecl）
native mmr_re_texture_load takes string path, integer flags returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 清空场景节点拖尾渲染器的历史顶点（单位瞬移或对象池复用时防拉丝）。（调用约定：cdecl）
native mmr_re_trail_clear takes integer p_handle returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点配置 3D 刀光与运动拖尾渲染器 JSON（desc_json 为空时移除组件）。（调用约定：cdecl）
native mmr_re_trail_set_json takes integer p_handle, string desc_json returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 读取场景节点当前的 3x4 世界变换矩阵（12 个 float）。（调用约定：cdecl）
native mmr_re_transform_get_world takes integer p_handle, integer out_mat3x4 returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置场景节点的局部变换结构体（pos[3]、rot_quat[4]、scale[3]）。（调用约定：cdecl）
native mmr_re_transform_set takes integer p_handle, integer transform_ptr returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置节点父子层级，支持按骨骼挂点名挂接（parent_handle=0 表示解除父子关系）。（调用约定：cdecl）
native mmr_re_transform_set_parent takes integer p_handle, integer parent_handle, string bone_socket returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 按 scene_id 一键卸载并销毁整套场景创建的全部渲染句柄。（调用约定：cdecl）
native mmr_re_unload_scene takes integer scene_id returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建场景氛围与后处理体积 Volume（is_global=1 全局生效，0 为局部区域混合）。（调用约定：cdecl）
native mmr_re_volume_create takes string name, integer is_global returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 根据世界坐标 pos[3] 混合全部生效 Volume 并导出解析后的最终环境参数 JSON。（调用约定：cdecl）
native mmr_re_volume_get_resolved_json takes integer pos_ptr, integer out_buf, integer cap returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置局部 Volume 的几何边界（全局/盒体/球体、中心、半尺寸、过渡距离、优先级与权重）。（调用约定：cdecl）
native mmr_re_volume_set_bounds takes integer p_handle, integer bounds_ptr returns integer
// [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置 Volume 的光照、雾效、天气、色散、局部阴影、SSCS 与后处理配置 JSON。（调用约定：cdecl）
native mmr_re_volume_set_profile_json takes integer p_handle, string profile_json returns integer
// ==================== Core：核心引擎与生命周期 ====================
// [Core | 核心引擎与生命周期] One-step .glb skeletal parse, frame bake and VAT crowd archetype registration (<=16 MiB / 120 frames).（调用约定：cdecl）
native mmr_engine_bake_glb_vat_archetype takes integer archetype_id, integer glb_bytes, integer glb_len, integer mesh_index, integer seq_index, real sample_fps, integer max_frames returns integer
// [Core | 核心引擎与生命周期] One-step multi-submesh .glb merge, embedded PBR texture registration and multi-clip bone VAT baking.（调用约定：cdecl）
native mmr_engine_bake_glb_vat_multi_clip takes integer archetype_id, integer glb_bytes, integer glb_size, integer clip_indices, integer clip_count, integer frames_per_clip, integer flags returns integer
// [Core | 核心引擎与生命周期] Return engine ABI version.（调用约定：cdecl）
native mmr_engine_get_abi_version takes nothing returns integer
// [Core | 核心引擎与生命周期] Return comma-separated runtime capabilities.（调用约定：cdecl）
native mmr_engine_get_capabilities takes nothing returns string
// [Core | 核心引擎与生命周期] Query active process owner metadata.（调用约定：cdecl）
native mmr_engine_get_owner_info takes integer out_owner_kind, integer out_abi_version, integer out_pid returns integer
// [Core | 核心引擎与生命周期] Return engine SDK semantic version.（调用约定：cdecl）
native mmr_engine_get_sdk_version takes nothing returns string
// [Core | 核心引擎与生命周期] Query unified Wait-Free mmr.telemetry.v2 snapshot JSON (VA/GPU/PlanB/BGM/Sync).（调用约定：cdecl） v0.6.0 telemetry payload MmrV060Telemetry keys: csm_active (bool, CSM active flag); csm_casters (int, CSM caster count >= 0); pbr_stage1_ready (bool, PBR Stage 1 ready flag); aa_mode (int, AA mode 0..3); grass_instances (int, Grass instance count >= 0).
native mmr_engine_get_telemetry_json takes integer buf, integer cap returns integer
// [Core | 核心引擎与生命周期] Claim process ownership and initialize mmr_engine runtime.（调用约定：cdecl）
native mmr_engine_init takes nothing returns integer
// [Core | 核心引擎与生命周期] Return 1 when mmr_engine holds active ownership.（调用约定：cdecl）
native mmr_engine_is_initialized takes nothing returns integer
// [Core | 核心引擎与生命周期] Execute 5-step hard match reset across studio_bridge, ImGui overlay, bootstrap, sys.modules/GC and C callback trampolines.（调用约定：cdecl）
native mmr_engine_reset_match_full takes nothing returns integer
// [Core | 核心引擎与生命周期] Release resources and process ownership.（调用约定：cdecl）
native mmr_engine_shutdown takes nothing returns nothing
// ==================== ModernFX：现代地表预警、合批飘字与后处理栈 ====================
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Register or update a terrain-conforming GPU skill warning decal.（调用约定：cdecl）
native mmr_fx_add_decal takes integer desc returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Spawn a batched floating combat text entry (up to 1024 concurrent).（调用约定：cdecl）
native mmr_fx_add_text takes integer desc returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Apply unit HLSL material shader state to active D3D9 device.（调用约定：cdecl）
native mmr_fx_apply_unit_shader_d3d9 takes integer device, integer unit, real time_sec returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Bind a full 6-channel unit HLSL material state.（调用约定：cdecl）
native mmr_fx_bind_shader takes integer state returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Read a live world post-process tuning parameter.（调用约定：cdecl） v0.6.0 typed render parameter keys: csm_shadow_strength [0.0..1.0], default 0.78; pbr_strength [0.0..1.0], default 0.75; aa_mode [0..3], default 3; aa_strength [0.0..1.0], default 0.75; shadow_quality [0..3], default 2; grass_density [0.0..1.0], default 0.85; volumetric_light [0.0..1.0], default 0.35; water_reflection [0.0..1.0], default 0.45; agx_tonemap [0.0..1.0], default 1.0.
native mmr_fx_get_param takes string key, integer out_value returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Query modern FX telemetry counters as JSON.（调用约定：cdecl） v0.6.0 telemetry payload MmrV060Telemetry keys: csm_active (bool, CSM active flag); csm_casters (int, CSM caster count >= 0); pbr_stage1_ready (bool, PBR Stage 1 ready flag); aa_mode (int, AA mode 0..3); grass_instances (int, Grass instance count >= 0).
native mmr_fx_get_stats_json takes integer buf, integer cap returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Read current 68-byte mmr_fx_v050_render_config_t snapshot.（调用约定：cdecl）
native mmr_fx_get_v050_config takes integer out_cfg returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Query v0.5.0 Plan B sub-pass telemetry JSON (Bloom levels, SSAO, 3D LUT, Distortion, Stage1 variants).（调用约定：cdecl）
native mmr_fx_get_v050_stats_json takes integer buf, integer cap returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Initialize terrain decal, combat HUD and post-processing subsystem.（调用约定：cdecl）
native mmr_fx_init takes integer height, integer height_ctx, integer draw, integer draw_ctx returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Install verified 1.27a world-end post-process and terrain-height hooks.（调用约定：cdecl）
native mmr_fx_install_127a takes nothing returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Upload a custom 256x16 RGBA8 2D-strip 3D color-grading LUT (16384 bytes).（调用约定：cdecl）
native mmr_fx_load_lut_strip_memory takes integer rgba_256x16, integer byte_len returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Register an encoded PNG/WebP/DDS/TGA decal texture from memory.（调用约定：cdecl）
native mmr_fx_register_decal_texture_memory takes string tag, integer bytes_ptr, integer byte_len returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Remove a unit combat bar.（调用约定：cdecl）
native mmr_fx_remove_bar takes integer unit returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Remove an active decal by identifier.（调用约定：cdecl）
native mmr_fx_remove_decal takes integer id returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Remove unit HLSL material effects.（调用约定：cdecl）
native mmr_fx_remove_shader takes integer unit returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Clear all active decals, floating texts, combat bars and unit shader effects.（调用约定：cdecl）
native mmr_fx_reset_match takes nothing returns nothing
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Restore prior D3D9 pixel shader and constants after unit draw.（调用约定：cdecl）
native mmr_fx_restore_unit_shader_d3d9 takes integer device returns nothing
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Bind current unit ID for Plan B Stage 1 fused 6-channel unit material FX.（调用约定：cdecl）
native mmr_fx_set_active_unit_context takes integer unit_id returns nothing
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Upsert a multi-segment HP/delayed-HP/shield/MP combat bar.（调用约定：cdecl）
native mmr_fx_set_bar takes integer desc returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Configure 32-byte next-gen SDF/texture shader style for terrain decals (soft edge, pulse, rotation, HDR glow).（调用约定：cdecl）
native mmr_fx_set_decal_style takes integer style returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Set a live world post-process tuning parameter.（调用约定：cdecl） v0.6.0 typed render parameter keys: csm_shadow_strength [0.0..1.0], default 0.78; pbr_strength [0.0..1.0], default 0.75; aa_mode [0..3], default 3; aa_strength [0.0..1.0], default 0.75; shadow_quality [0..3], default 2; grass_density [0.0..1.0], default 0.85; volumetric_light [0.0..1.0], default 0.35; water_reflection [0.0..1.0], default 0.45; agx_tonemap [0.0..1.0], default 1.0.
native mmr_fx_set_param takes string key, real value returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Set one unit HLSL material effect channel (hit flash/frost/petrify/dissolve/rim/sheen).（调用约定：cdecl）
native mmr_fx_set_shader_effect takes integer unit, integer effect, real intensity, real duration returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Apply 68-byte mmr_fx_v050_render_config_t (4-level Dual-Kawase Bloom, SSAO, CAS, 3D LUT, water/terrain2, height fog, distortion).（调用约定：cdecl）
native mmr_fx_set_v050_config takes integer cfg returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Shut down modern FX subsystem and release all GPU resources.（调用约定：cdecl）
native mmr_fx_shutdown takes nothing returns nothing
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Advance delayed-HP combat bars and emit normalized bar ratios.（调用约定：cdecl）
native mmr_fx_step_bars takes real dt, integer out, integer cap returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Advance batched floating combat text pool and emit active glyph transforms.（调用约定：cdecl）
native mmr_fx_step_texts takes real dt, integer out, integer cap returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Submit a world or screen distortion quad into the single-pass half-res RG Distortion Map.（调用约定：cdecl）
native mmr_fx_submit_distortion_quad takes real x, real y, real z, real radius, real strength, real dir_x, real dir_y, integer flags returns integer
// ==================== ImGui：Dear ImGui 现代界面叠加层 ====================
// [ImGui | Dear ImGui 现代界面叠加层] Return active Render-Only telemetry HUD mode (0/1/2).（调用约定：cdecl）
native mmr_w3ui_get_perf_hud_visible takes nothing returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Reset per-match ImGui overlay windows and textures without detaching D3D9 hub.（调用约定：cdecl）
native mmr_w3ui_reset_match_state takes nothing returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Configure toggle virtual-key for built-in telemetry HUD (default VK_F11=0x7A, 0 disables).（调用约定：cdecl）
native mmr_w3ui_set_perf_hud_hotkey takes integer vk_code returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Set built-in Render-Only telemetry HUD visibility mode (0=OFF, 1=COMPACT, 2=FULL).（调用约定：cdecl）
native mmr_w3ui_set_perf_hud_visible takes integer visible returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Queue render-thread dynamic UI texture LRU budget shrink (64/32/16/8 MiB).（调用约定：cdecl）
native mmr_w3ui_trim_memory takes integer pressure_level returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Clear all active 3D world floating combat texts immediately.（调用约定：stdcall）
native w3ui_clear_floating_texts takes nothing returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Schedule render-thread release of cached UI textures.（调用约定：stdcall）
native w3ui_clear_textures takes nothing returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Clear a custom 3D world draw slot (slot < 0 clears all slots).（调用约定：stdcall）
native w3ui_clear_world_custom_draw_slot takes integer slot returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Clear the uploaded terrain height patch.（调用约定：stdcall）
native w3ui_clear_world_height_patch takes nothing returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Clear all 3D world skill indicator slots.（调用约定：stdcall）
native w3ui_clear_world_indicator takes nothing returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Clear a single 3D world skill indicator slot (0..15).（调用约定：stdcall）
native w3ui_clear_world_indicator_slot takes integer slot returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Clear all active 3D world pins and registered world labels.（调用约定：stdcall）
native w3ui_clear_world_pins takes nothing returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Decode an image file to test RGBA support and dimensions.（调用约定：stdcall）
native w3ui_decode_image_test takes string path, integer out_w, integer out_h returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Return active overlay graphics backend (1=DX9).（调用约定：stdcall）
native w3ui_get_backend takes nothing returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Query overlay draw-call and vertex telemetry JSON.（调用约定：stdcall）
native w3ui_get_perf_stats takes integer out_buf, integer buf_size returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Return 1 when native 1.27a CUnit reader is attached.（调用约定：stdcall）
native w3ui_has_native_unit_reader takes nothing returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Initialize built-in MIT Dear ImGui D3D9 overlay runtime.（调用约定：stdcall）
native w3ui_init takes nothing returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Return 1 when ImGui overlay is initialized.（调用约定：stdcall）
native w3ui_is_ready takes nothing returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Pop one queued UI action event string.（调用约定：stdcall）
native w3ui_poll_event takes integer out_buf, integer buf_size returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Queue a JSON array of UI texture paths for throttled render-thread LRU preloading.（调用约定：stdcall）
native w3ui_preload_textures takes string utf8_json_array returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Register or update a Tier-5 world nameplate label style bound by label_id.（调用约定：stdcall）
native w3ui_register_world_label takes integer label_id, string utf8_text, string bg_texture, integer text_col_abgr, integer border_col_abgr returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Remove a UI window by identifier.（调用约定：stdcall）
native w3ui_remove_window takes string win_id returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Remove a single 3D world pin by pin_id.（调用约定：stdcall）
native w3ui_remove_world_pin takes integer pin_id returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Trigger full-screen flash overlay effect.（调用约定：stdcall）
native w3ui_screen_flash takes integer color_abgr, real duration, integer mode returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Configure virtual-key hotkey suppression table (-1=14 War3 defaults, 0=clear, >0=custom list).（调用约定：stdcall）
native w3ui_set_blocked_hotkeys takes integer vk_list, integer count returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Notify W3UI whether native War3 chat input is open (suspends hotkey blocking and space focus).（调用约定：stdcall）
native w3ui_set_chat_open takes integer is_open returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Update active custom cursor state JSON.（调用约定：stdcall）
native w3ui_set_cursor_json takes string cursor_json returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Configure 8-state custom cursor pack JSON.（调用约定：stdcall）
native w3ui_set_cursor_pack_json takes string pack_json returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Configure global floating combat text typography, outline, ballistic physics and crowding limits.（调用约定：stdcall）
native w3ui_set_floating_text_style takes real scale_normal, real scale_crit, real scale_minor, real outline_px, real crit_outline_px, real gravity, real rise_speed, real spread_scale, real fade_start, integer max_active, integer crowd_threshold, integer crit_glow_u32 returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Hot-reload overlay font path and base size.（调用约定：stdcall）
native w3ui_set_font takes string font_path, real base_size returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Register explicit screen hit rectangles.（调用约定：stdcall）
native w3ui_set_input_rects takes integer rects_xywh, integer count returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Update normalized camera viewport box on the minimap.（调用约定：stdcall）
native w3ui_set_minimap_camera takes real nx, real ny, real nw, real nh returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Enable or disable VK_SPACE camera-focus event forwarding (sys:space_focus, default 0 OFF).（调用约定：stdcall）
native w3ui_set_space_focus_enabled takes integer enabled returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Set ImGui window and frame corner rounding.（调用约定：stdcall）
native w3ui_set_style_rounding takes real win_rounding, real frame_rounding returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Apply declarative UI theme color palette JSON.（调用约定：stdcall）
native w3ui_set_theme_json takes string theme_json returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Set tracked unit handle list for native HP/MP bar rendering.（调用约定：stdcall）
native w3ui_set_tracked_units takes integer units, integer count returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Configure world-space health and mana bar dimensions and colors.（调用约定：stdcall）
native w3ui_set_world_bar_style takes real hero_w, real hero_h, real unit_w, real unit_h, real mp_h, real trail_speed, integer hero_border_abgr returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Configure 8-tier world health/mana/shield bar visual skins and phase tick marks from JSON.（调用约定：stdcall）
native w3ui_set_world_bar_tiers_json takes string utf8_json returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Configure non-UI world click capture bitmask (0=OFF, 1=LMB, 2=RMB, 3=both).（调用约定：stdcall）
native w3ui_set_world_click_capture takes integer mode returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Submit flat binary POD (92B cmd + 16B pt3 + UTF-8 blob) custom 3D world primitives into slot 0..15.（调用约定：stdcall）
native w3ui_set_world_custom_bin_slot takes integer slot, integer cmds, integer cmd_count, integer pts, integer pt_count, integer str_blob, integer str_blob_len returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Submit JSON-encoded custom 3D world primitives into slot 0..15.（调用约定：stdcall）
native w3ui_set_world_custom_draw_slot takes integer slot, string utf8_json returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Upload a regular grid terrain height patch for bilinear 3D indicator and custom primitive draping.（调用约定：stdcall）
native w3ui_set_world_height_patch takes real min_x, real min_y, real step, integer cols, integer rows, integer heights returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Configure primary 3D world skill indicator (slot 0).（调用约定：stdcall）
native w3ui_set_world_indicator takes integer kind, real ox, real oy, real oz, real tx, real ty, real tz, real radius, real param, integer color_u32 returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Configure a terrain-hugging 3D world skill indicator in slot 0..15 (circle/ring/line/cone/box).（调用约定：stdcall）
native w3ui_set_world_indicator_slot takes integer slot, integer kind, real ox, real oy, real oz, real tx, real ty, real tz, real radius, real param, integer color_u32 returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Configure global 3D world pin typography, hover theme, anti-overlap stacking and default skin.（调用约定：stdcall）
native w3ui_set_world_pin_style takes real font_scale, real pad_x, real pad_y, real rounding, real top_accent_h, integer bg_u32, integer hover_bg_u32, integer hover_border_u32, integer anti_overlap, integer max_overlap_layers, string default_bg_texture returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Enable or disable mouse-wheel capture into sys:cam_wheel events (default 0 OFF).（调用约定：stdcall）
native w3ui_set_world_wheel_capture takes integer enabled returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Shut down ImGui overlay and release GPU textures.（调用约定：stdcall）
native w3ui_shutdown takes nothing returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Spawn a world-space floating combat text entry.（调用约定：stdcall）
native w3ui_spawn_floating_text takes real wx, real wy, real wz, string text, integer color_abgr, real duration, integer crit returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Spawn an extended ballistic 3D floating combat text with custom velocity, gravity and crit glow.（调用约定：stdcall）
native w3ui_spawn_floating_text_ex takes real wx, real wy, real wz, string utf8_text, integer color_u32, real duration_sec, integer flags, real scale_override, real vx, real vy, real vz, real gravity_override, integer glow_u32 returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Spawn 2D UI particle burst.（调用约定：stdcall）
native w3ui_spawn_ui_particles takes real x, real y, integer count, integer color_abgr, real speed, real duration, integer style returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Submit normalized minimap marker dots.（调用约定：stdcall）
native w3ui_submit_minimap_dots takes integer dots, integer count returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Submit complete declarative UI scene JSON.（调用约定：stdcall）
native w3ui_submit_scene takes string scene_json returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Submit binary world-space health/mana bar array.（调用约定：stdcall）
native w3ui_submit_world_bars takes integer bars, integer count returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Trigger damped screen shake on a UI window.（调用约定：stdcall）
native w3ui_trigger_shake takes string win_id, real amplitude_px, real duration returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Insert or update one declarative UI window.（调用约定：stdcall）
native w3ui_upsert_window takes string win_id, string win_json returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Upsert a 3D world pin marker at world coordinates with anti-overlap layout.（调用约定：stdcall）
native w3ui_upsert_world_pin takes integer pin_id, real wx, real wy, real wz, string utf8_text, string bg_texture, integer text_col_abgr, integer border_col_abgr returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Upsert an extended interactive 3D world pin with icon texture, LMB action string and scale override.（调用约定：stdcall）
native w3ui_upsert_world_pin_ex takes integer pin_id, real wx, real wy, real wz, string utf8_text, string bg_texture, string icon_texture, string action_str, integer text_col_abgr, integer border_col_abgr, real scale_override returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Return 1 when overlay captures mouse or modal input.（调用约定：stdcall）
native w3ui_wants_mouse takes nothing returns integer
