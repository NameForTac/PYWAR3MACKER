// MMR Engine SDK v0.3.0 (ABI v1) JASS 原生函数声明（中文分组版）
// CAPABILITIES: advanced_lighting_intz_dof, anim_hook, asset_bcn_negotiation, audio_spsc_lockfree, d3d9_gpu_profile, d3d9_hub, d3d9_instancing_vat, d3d9_render_takeover, dual_runtime, env_compat_127a, hostless_boot, imgui_overlay, jass_vm_bridge, kk_coexist_chain_e9, mh_compat, modern_assets_zstd, modern_audio_miniaudio, modern_fx_decal_hud, modern_fx_post_process, mpak_v1, process_mutex, py_host, render_thread_watchdog, spatial_engine_v1, spatial_engine_v2_simd, sync_diag_diff, sync_fpu_guard, va_guard_laa_trim

// ==================== D3D9Hub：D3D9 设备中心、GPU 画像与渲染接管 ====================
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query D3D9 GPU vendor/caps/depth-ladder/takeover profile as JSON.（调用约定：cdecl）
native mmr_d3d9_get_gpu_profile_json takes integer buf, integer cap returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return current render takeover mode (0/1/2).（调用约定：cdecl）
native mmr_d3d9_get_takeover_mode takes nothing returns integer
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return cumulative D3D9 EvictManagedResources() invocations.（调用约定：cdecl）
native mmr_d3d9_hub_get_evict_managed_count takes nothing returns integer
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
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Configure minimum interval in milliseconds between GPU memory trims (default 5000).（调用约定：cdecl）
native mmr_d3d9_hub_set_trim_throttle_ms takes integer throttle_ms returns nothing
// [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Unregister a render-thread GPU memory trim handler.（调用约定：cdecl）
native mmr_d3d9_hub_unregister_trim_handler takes integer p_handle returns integer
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
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Query CPython 3.14 high-2GB arena allocator and trim telemetry as JSON.（调用约定：cdecl）
native mmr_py_host_get_mem_stats_json takes integer buf, integer cap returns integer
// [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Queue a simulation-safepoint Python GC & cache trim request for pressure_level (0..3).（调用约定：cdecl）
native mmr_py_host_trim_memory takes integer pressure_level returns integer
// ==================== MHCompat：1.27a MH 兼容层、KK 共存与二进制 SLK ====================
// [MHCompat | 1.27a MH 兼容层、KK 共存与二进制 SLK] Return number of supported MH* compatibility APIs.（调用约定：cdecl）
native mmr_engine_mh_api_count takes nothing returns integer
// [MHCompat | 1.27a MH 兼容层、KK 共存与二进制 SLK] Return calibrated MH tick interval in seconds (default 0.01).（调用约定：cdecl）
native mmr_engine_mh_get_tick_interval takes nothing returns real
// [MHCompat | 1.27a MH 兼容层、KK 共存与二进制 SLK] Return 1 when an MH* API name is supported.（调用约定：cdecl）
native mmr_engine_mh_has_api takes string func_name returns integer
// [MHCompat | 1.27a MH 兼容层、KK 共存与二进制 SLK] Install verified 1.27a MH* and match-teardown hooks.（调用约定：cdecl）
native mmr_engine_mh_install_127a takes nothing returns integer
// [MHCompat | 1.27a MH 兼容层、KK 共存与二进制 SLK] Load binary War3 object table (w3u/w3t/w3b/w3d/w3a/w3h/w3q) into global SLK store.（调用约定：cdecl）
native mmr_engine_mh_slk_load_binary takes integer buf, integer size, integer has_level_col returns integer
// [MHCompat | 1.27a MH 兼容层、KK 共存与二进制 SLK] Return KK platform coexistence mode.（调用约定：cdecl）
native mmr_mh_get_kk_compat_mode takes nothing returns integer
// [MHCompat | 1.27a MH 兼容层、KK 共存与二进制 SLK] Return 1 when KK coexistence policy is effective (explicit or auto-detected).（调用约定：cdecl）
native mmr_mh_is_kk_coexist_effective takes nothing returns integer
// [MHCompat | 1.27a MH 兼容层、KK 共存与二进制 SLK] Set KK platform coexistence mode (0=auto, 1=force standalone, 2=KK coexist); 0 ok, -1 invalid.（调用约定：cdecl）
native mmr_mh_set_kk_compat_mode takes integer mode returns integer
// [MHCompat | 1.27a MH 兼容层、KK 共存与二进制 SLK] Return 1 when an MH* API should defer to the KK host native implementation.（调用约定：cdecl）
native mmr_mh_should_defer_to_kk takes string func_name returns integer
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
// [EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Return cached MMR_ENV_* environment compatibility flags.（调用约定：cdecl）
native mmr_env_get_flags takes nothing returns integer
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
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Execute StateBlock-guarded advanced lighting passes on the active D3D9 device.（调用约定：cdecl）
native mmr_fx_adv_render_d3d9 takes integer device, real dt returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Clear active heat haze emitters and frame counters on match reset.（调用约定：cdecl）
native mmr_fx_adv_reset_match takes nothing returns nothing
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Update advanced lighting DoF, heat haze, optional shadow map and day-night configuration.（调用约定：cdecl）
native mmr_fx_adv_set_config takes integer cfg returns integer
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Override depth tier selection (0=auto, 1=INTZ, 2=R16F, 3=APPROX).（调用约定：cdecl）
native mmr_fx_adv_set_force_depth_tier takes integer tier returns nothing
// [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Shut down advanced lighting subsystem and release all D3D9 targets and shaders.（调用约定：cdecl）
native mmr_fx_adv_shutdown takes nothing returns nothing
// ==================== SyncDiag：联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断 ====================
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Return 1 on simulation thread; 0 and record RENDER_THREAD_MUTATION when called during render phase.（调用约定：cdecl）
native mmr_sync_assert_sim_thread takes string op_name returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Start recording a deterministic tick frame with initial RNG seed.（调用约定：cdecl）
native mmr_sync_diag_begin_frame takes integer tick, integer rng_seed returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Compare buffered tick combined hash against peer digest (1=match, 0=desync latched, -1=evicted).（调用约定：cdecl）
native mmr_sync_diag_compare_peer_frame takes integer tick, integer peer_combined_hash64 returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Compare peer frame digest and classify RNG_DIVERGENCE vs HASH_MISMATCH.（调用约定：cdecl）
native mmr_sync_diag_compare_peer_frame_ex takes integer tick, integer peer_combined_hash64, integer peer_rng_hash64, integer peer_rng_calls returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Finalize the active frame, store in the 256-frame ring and return combined FNV-1a 64-bit hash.（调用约定：cdecl）
native mmr_sync_diag_end_frame takes integer game_checksum32, integer spatial_checksum64 returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Export last N buffered frames and events as JSON for Studio Desync Diff Diagnoser (-1 if cap too small).（调用约定：cdecl）
native mmr_sync_diag_export_snapshot_json takes integer buf, integer cap, integer last_n_frames returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Query sync diagnostic frame count, total events and first diverged tick.（调用约定：cdecl）
native mmr_sync_diag_get_stats takes integer out_stats returns nothing
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Query 56-byte extended sync diagnostics (fpu_drift_count, render_mutation_violations, root cause).（调用约定：cdecl）
native mmr_sync_diag_get_stats_ex takes integer out_stats, integer struct_size returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Query sync diagnostic telemetry counters as JSON.（调用约定：cdecl）
native mmr_sync_diag_get_stats_json takes integer buf, integer cap returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Initialize 256-frame multiplayer desync diagnostic ring buffer.（调用约定：cdecl）
native mmr_sync_diag_init takes nothing returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Return 1 when multiplayer desync recording is enabled.（调用约定：cdecl）
native mmr_sync_diag_is_enabled takes nothing returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Record one sanitized sync event (up to 32 per frame) into the active frame.（调用约定：cdecl）
native mmr_sync_diag_record_event takes string tag, integer arg0, integer arg1, integer arg2 returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Fold one sampled random value into the current frame FNV-1a 64-bit RNG stream hash.（调用约定：cdecl）
native mmr_sync_diag_record_rng takes integer rng_value returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Clear buffered sync frames, events and divergence latches on match reset.（调用约定：cdecl）
native mmr_sync_diag_reset_match takes nothing returns nothing
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Return canonical root-cause identifier (NONE/FPU_CW_DRIFT/RENDER_THREAD_MUTATION/HASH_MISMATCH/RNG_DIVERGENCE).（调用约定：cdecl）
native mmr_sync_diag_root_cause_name takes integer cause_code returns string
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Enable or disable per-frame desync diagnostic recording (zero-impact when disabled).（调用约定：cdecl）
native mmr_sync_diag_set_enabled takes integer enabled returns nothing
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Shut down multiplayer desync diagnostic subsystem.（调用约定：cdecl）
native mmr_sync_diag_shutdown takes nothing returns nothing
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Lock x87 53-bit RN-even and canonical MXCSR for a deterministic tick; records drift.（调用约定：cdecl）
native mmr_sync_enter_det_tick takes integer out_prev returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Return 1 when the current thread is inside render phase.（调用约定：cdecl）
native mmr_sync_is_render_thread_phase takes nothing returns integer
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Restore caller x87/MXCSR state saved by mmr_sync_enter_det_tick.（调用约定：cdecl）
native mmr_sync_leave_det_tick takes integer prev returns nothing
// [SyncDiag | 联机零异步 FPU 锁帧、渲染隔离与 Diff 诊断] Enter/leave render phase on the current thread (nesting-aware TLS).（调用约定：cdecl）
native mmr_sync_set_render_thread_phase takes integer in_render returns nothing
// ==================== Spatial：C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕 ====================
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Transactionally replace unit positions from a flat array and rebuild the spatial grid.（调用约定：cdecl）
native mmr_spatial_bulk_sync_units takes integer units, integer count returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Destroy an active zero-Handle projectile by ID.（调用约定：cdecl）
native mmr_spatial_destroy_projectile takes integer id returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Copy strictly read-only render instance snapshot (never mutates simulation).（调用约定：cdecl）
native mmr_spatial_export_render_instances takes integer out_instances, integer max_instances returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Return versioned C function pointer table for Cython PyCapsule zero-ctypes calls.（调用约定：cdecl）
native mmr_spatial_get_api_table takes nothing returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Expose persistent flat hit-event POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
native mmr_spatial_get_hit_event_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Query 96-byte spatial v2 performance and determinism telemetry struct.（调用约定：cdecl）
native mmr_spatial_get_perf_stats takes integer out_stats returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Query spatial v2 throughput, SIMD state and 64-bit state hash as JSON.（调用约定：cdecl）
native mmr_spatial_get_perf_stats_json takes integer buf, integer cap returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Expose persistent flat projectile POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
native mmr_spatial_get_projectile_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Expose zero-copy read-only render instance mailbox buffer.（调用约定：cdecl）
native mmr_spatial_get_render_instance_buffer takes integer out_ptr, integer out_count, integer out_stride returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Return 1 when SSE2 batch path is active.（调用约定：cdecl）
native mmr_spatial_get_simd_mode takes nothing returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Query spatial engine telemetry and sync checksum as JSON.（调用约定：cdecl）
native mmr_spatial_get_stats_json takes integer buf, integer cap returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Return deterministic 64-bit FNV-1a spatial sync checksum (low 32 bits in JASS).（调用约定：cdecl）
native mmr_spatial_get_sync_checksum takes nothing returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Expose persistent flat unit POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
native mmr_spatial_get_unit_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Initialize deterministic 2D spatial grid and zero-Handle projectile engine.（调用约定：cdecl）
native mmr_spatial_init takes integer cfg returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Local read-only nearest unit pick that never mutates sync state.（调用约定：cdecl）
native mmr_spatial_pick_nearest_local takes real x, real y, integer out_handle returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Deterministic sync circle query returning ascending HandleID list.（调用约定：cdecl）
native mmr_spatial_query_circle_sync takes real x, real y, real radius, integer out_handles, integer cap returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Deterministic sync cone query returning ascending HandleID list.（调用约定：cdecl）
native mmr_spatial_query_cone_sync takes real x, real y, real radius, real angle, real arc, integer out_handles, integer cap returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Local read-only circle query for UI/hover that never mutates sync state.（调用约定：cdecl）
native mmr_spatial_query_local_readonly takes real x, real y, real radius, integer out_handles, integer cap returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Deterministic batch AoE radius queries emitting (query_idx, entity_id, dist_sq_q16).（调用约定：cdecl）
native mmr_spatial_query_radius_batch takes integer queries, integer query_count, integer out_hits, integer max_total_hits returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Deterministic sync AABB query returning ascending HandleID list.（调用约定：cdecl）
native mmr_spatial_query_rect_sync takes real x0, real y0, real x1, real y1, integer out_handles, integer cap returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Rebuild the uniform 2D spatial grid explicitly.（调用约定：cdecl）
native mmr_spatial_rebuild_grid takes nothing returns nothing
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Remove a unit from the spatial index by HandleID.（调用约定：cdecl）
native mmr_spatial_remove_unit takes integer handle_id returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Clear all spatial units, projectiles, hit rings and sync checksum on match reset.（调用约定：cdecl）
native mmr_spatial_reset_match takes nothing returns nothing
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Enable or disable SSE2 batch path (bit-exact with scalar path).（调用约定：cdecl）
native mmr_spatial_set_simd_mode takes integer enable returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Shut down spatial and projectile engine.（调用约定：cdecl）
native mmr_spatial_shutdown takes nothing returns nothing
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Spawn a zero-Handle projectile into the C simulation pool.（调用约定：cdecl）
native mmr_spatial_spawn_projectile takes integer proj returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Step all projectiles deterministically and emit sorted collision events.（调用约定：cdecl）
native mmr_spatial_step_projectiles takes real dt, integer out_hits, integer max_hits returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Deterministic batch projectile/homing step with grid collision; returns hit count.（调用约定：cdecl）
native mmr_spatial_step_projectiles_batch takes integer projs, integer proj_count, integer dt_q16, integer out_hits, integer max_hits, integer out_state_hash returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Deterministic Q16.16 batch unit movement, separation and bounds clamp; returns processed count.（调用约定：cdecl）
native mmr_spatial_step_units_kinematics_batch takes integer units, integer count, integer params, integer out_state_hash returns integer
// [Spatial | C/SSE2 万倍确定性空间网格、批处理仿真与零 Handle 弹幕] Insert or update a unit in the deterministic spatial index.（调用约定：cdecl）
native mmr_spatial_upsert_unit takes integer unit returns integer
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
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Configure single-pole IIR lowpass cutoff frequency in Hz (0 disables).（调用约定：cdecl）
native mmr_audio_set_bus_lowpass takes integer bus, real cutoff_hz returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Mute or unmute an audio bus.（调用约定：cdecl）
native mmr_audio_set_bus_mute takes integer bus, integer muted returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Set linear gain (0.0..4.0) for one of the 5 audio buses.（调用约定：cdecl）
native mmr_audio_set_bus_volume takes integer bus, real volume returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Update 3D audio listener position and orientation vectors.（调用约定：cdecl）
native mmr_audio_set_listener takes real x, real y, real z, real fx, real fy, real fz, real ux, real uy, real uz returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Shut down audio subsystem and release all streaming voices.（调用约定：cdecl）
native mmr_audio_shutdown takes nothing returns nothing
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Stop and release an active voice by handle.（调用约定：cdecl）
native mmr_audio_stop_voice takes integer voice_id returns integer
// [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Non-blocking audio cache and silent-voice budget trim under VA pressure (32/24/12/4 MiB).（调用约定：cdecl）
native mmr_audio_trim_memory takes integer pressure_level returns integer
// ==================== AssetLoader：高速资源流式解码与多厂商 GPU 纹理格式适配 ====================
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Query render-only asset/ZVFS cache telemetry as JSON.（调用约定：cdecl）
native mmr_asset_get_perf_stats_json takes integer buf, integer cap returns integer
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Return active asset_loader VA pressure level (0..3).（调用约定：cdecl）
native mmr_asset_get_pressure_level takes nothing returns integer
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Negotiate BCn passthrough or BGRA8 fallback texture format for the GPU vendor/caps.（调用约定：cdecl）
native mmr_asset_select_gpu_format takes integer vendor_id, integer caps_flags, integer src_fmt returns integer
// [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Dynamically shrink ZVFS LRU caches (64/16/4/0 MiB) and release idle ZSTD_DCtx pool slots.（调用约定：cdecl）
native mmr_asset_trim_memory takes integer pressure_level returns integer
// ==================== Instancing：D3D9Ex SM3.0 硬件实例化与千怪 VAT ====================
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Return 1 only when both shadow and picking consumers are closed and short-circuit is allowed.（调用约定：cdecl）
native mmr_inst_can_short_circuit_native takes nothing returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Query hardware instancing and VAT telemetry counters as JSON.（调用约定：cdecl）
native mmr_inst_get_stats_json takes integer buf, integer cap returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Initialize D3D9Ex SM 3.0 hardware instancing and VAT subsystem.（调用约定：cdecl）
native mmr_inst_init takes nothing returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Probe D3D9 device for SM 3.0 A32B32G32R32F Vertex Texture Fetch support.（调用约定：cdecl）
native mmr_inst_probe_vtf_support takes integer device returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a skinned crowd archetype mesh and VAT bone matrix table.（调用约定：cdecl）
native mmr_inst_register_crowd_archetype takes integer archetype_id, integer desc returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Render submitted crowd archetypes via Tier A VAT VTF or Tier B legacy fallback.（调用约定：cdecl）
native mmr_inst_render_crowd_d3d9 takes integer device, integer view_proj_4x4 returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Render submitted projectiles in a single SetStreamSourceFreq instanced DrawCall.（调用约定：cdecl）
native mmr_inst_render_projectiles_d3d9 takes integer device, integer view_proj_4x4 returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Clear submitted projectile and crowd instance buffers on match reset.（调用约定：cdecl）
native mmr_inst_reset_match takes nothing returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Force Tier B legacy shared-pose constant-table fallback mode (<=16 buckets).（调用约定：cdecl）
native mmr_inst_set_force_legacy_fallback takes integer enabled returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Configure native scene takeover safety policy (shadow & picking consumer gate).（调用约定：cdecl）
native mmr_inst_set_takeover_policy takes integer policy returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Shut down D3D9 hardware instancing subsystem and release GPU resources.（调用约定：cdecl）
native mmr_inst_shutdown takes nothing returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 4096 crowd instances for a registered archetype.（调用约定：cdecl）
native mmr_inst_submit_crowd takes integer archetype_id, integer instances, integer count returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 2048 hardware-instanced projectiles/particles for batch draw.（调用约定：cdecl）
native mmr_inst_submit_projectiles takes integer items, integer count returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Evict idle zero-instance VAT crowd archetypes under VA pressure.（调用约定：cdecl）
native mmr_inst_trim_memory takes integer pressure_level returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Unregister a crowd archetype and release its GPU mesh/VAT resources.（调用约定：cdecl）
native mmr_inst_unregister_crowd_archetype takes integer archetype_id returns integer
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Free a mesh chunking result allocated by mmr_skin_chunk_mesh.（调用约定：cdecl）
native mmr_skin_chunk_free takes integer result returns nothing
// [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Partition a skinned mesh into <=72-bone hardware skinning chunks.（调用约定：cdecl）
native mmr_skin_chunk_mesh takes integer verts, integer vcount, integer indices, integer icount, integer max_bones_per_chunk, integer out_result returns integer
// ==================== AnimHook：单位骨骼动画接管钩子 ====================
// [AnimHook | 单位骨骼动画接管钩子] Increment thread-local animation hook bypass depth.（调用约定：cdecl）
native anim_hook_begin_bypass takes nothing returns nothing
// [AnimHook | 单位骨骼动画接管钩子] Bind a unit handle directly to a sprite pointer.（调用约定：cdecl）
native anim_hook_bind_handle_sprite takes integer handle_id, integer sprite_ptr returns nothing
// [AnimHook | 单位骨骼动画接管钩子] Clear all managed unit handles and sprite pointers.（调用约定：cdecl）
native anim_hook_clear_all takes nothing returns nothing
// [AnimHook | 单位骨骼动画接管钩子] Decrement thread-local animation hook bypass depth.（调用约定：cdecl）
native anim_hook_end_bypass takes nothing returns nothing
// [AnimHook | 单位骨骼动画接管钩子] Return number of blocked engine animation calls.（调用约定：cdecl）
native anim_hook_get_blocked_count takes nothing returns integer
// [AnimHook | 单位骨骼动画接管钩子] Return base address of Game.dll if loaded.（调用约定：cdecl）
native anim_hook_get_game_base takes nothing returns integer
// [AnimHook | 单位骨骼动画接管钩子] Return number of passed engine animation calls.（调用约定：cdecl）
native anim_hook_get_passed_count takes nothing returns integer
// [AnimHook | 单位骨骼动画接管钩子] Initialize animation hook runtime and TLS state.（调用约定：cdecl）
native anim_hook_init takes nothing returns integer
// [AnimHook | 单位骨骼动画接管钩子] Install verified 1.27a animation suppression hooks.（调用约定：cdecl）
native anim_hook_install_127a takes nothing returns integer
// [AnimHook | 单位骨骼动画接管钩子] Install animation suppression hooks with explicit RVAs.（调用约定：cdecl）
native anim_hook_install_rvas takes integer rva_set_anim_idx, integer rva_set_anim_tag, integer rva_handle_to_unit, integer sprite_offset returns integer
// [AnimHook | 单位骨骼动画接管钩子] Return 1 when animation suppression hooks are active.（调用约定：cdecl）
native anim_hook_is_active takes nothing returns integer
// [AnimHook | 单位骨骼动画接管钩子] Enable or disable animation suppression for a unit handle.（调用约定：cdecl）
native anim_hook_set_managed_handle takes integer handle_id, integer managed returns integer
// [AnimHook | 单位骨骼动画接管钩子] Enable or disable animation suppression for a sprite pointer.（调用约定：cdecl）
native anim_hook_set_managed_sprite takes integer sprite_ptr, integer managed returns integer
// [AnimHook | 单位骨骼动画接管钩子] Uninstall animation hooks and clear managed sprites.（调用约定：cdecl）
native anim_hook_shutdown takes nothing returns nothing
// ==================== Core：核心引擎与生命周期 ====================
// [Core | 核心引擎与生命周期] Return engine ABI version.（调用约定：cdecl）
native mmr_engine_get_abi_version takes nothing returns integer
// [Core | 核心引擎与生命周期] Return comma-separated runtime capabilities.（调用约定：cdecl）
native mmr_engine_get_capabilities takes nothing returns string
// [Core | 核心引擎与生命周期] Query active process owner metadata.（调用约定：cdecl）
native mmr_engine_get_owner_info takes integer out_owner_kind, integer out_abi_version, integer out_pid returns integer
// [Core | 核心引擎与生命周期] Return engine SDK semantic version.（调用约定：cdecl）
native mmr_engine_get_sdk_version takes nothing returns string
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
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Read a live world post-process tuning parameter.（调用约定：cdecl）
native mmr_fx_get_param takes string key, integer out_value returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Query modern FX telemetry counters as JSON.（调用约定：cdecl）
native mmr_fx_get_stats_json takes integer buf, integer cap returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Initialize terrain decal, combat HUD and post-processing subsystem.（调用约定：cdecl）
native mmr_fx_init takes integer height, integer height_ctx, integer draw, integer draw_ctx returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Install verified 1.27a world-end post-process and terrain-height hooks.（调用约定：cdecl）
native mmr_fx_install_127a takes nothing returns integer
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
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Upsert a multi-segment HP/delayed-HP/shield/MP combat bar.（调用约定：cdecl）
native mmr_fx_set_bar takes integer desc returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Set a live world post-process tuning parameter.（调用约定：cdecl）
native mmr_fx_set_param takes string key, real value returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Set one unit HLSL material effect channel (hit flash/frost/petrify/dissolve/rim/sheen).（调用约定：cdecl）
native mmr_fx_set_shader_effect takes integer unit, integer effect, real intensity, real duration returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Shut down modern FX subsystem and release all GPU resources.（调用约定：cdecl）
native mmr_fx_shutdown takes nothing returns nothing
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Advance delayed-HP combat bars and emit normalized bar ratios.（调用约定：cdecl）
native mmr_fx_step_bars takes real dt, integer out, integer cap returns integer
// [ModernFX | 现代地表预警、合批飘字与后处理栈] Advance batched floating combat text pool and emit active glyph transforms.（调用约定：cdecl）
native mmr_fx_step_texts takes real dt, integer out, integer cap returns integer
// ==================== ImGui：Dear ImGui 现代界面叠加层 ====================
// [ImGui | Dear ImGui 现代界面叠加层] Queue render-thread dynamic UI texture LRU budget shrink (64/32/16/8 MiB).（调用约定：cdecl）
native mmr_w3ui_trim_memory takes integer pressure_level returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Schedule render-thread release of cached UI textures.（调用约定：stdcall）
native w3ui_clear_textures takes nothing returns nothing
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
// [ImGui | Dear ImGui 现代界面叠加层] Remove a UI window by identifier.（调用约定：stdcall）
native w3ui_remove_window takes string win_id returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Trigger full-screen flash overlay effect.（调用约定：stdcall）
native w3ui_screen_flash takes integer color_abgr, real duration, integer mode returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Update active custom cursor state JSON.（调用约定：stdcall）
native w3ui_set_cursor_json takes string cursor_json returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Configure 8-state custom cursor pack JSON.（调用约定：stdcall）
native w3ui_set_cursor_pack_json takes string pack_json returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Hot-reload overlay font path and base size.（调用约定：stdcall）
native w3ui_set_font takes string font_path, real base_size returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Register explicit screen hit rectangles.（调用约定：stdcall）
native w3ui_set_input_rects takes integer rects_xywh, integer count returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Update normalized camera viewport box on the minimap.（调用约定：stdcall）
native w3ui_set_minimap_camera takes real nx, real ny, real nw, real nh returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Set ImGui window and frame corner rounding.（调用约定：stdcall）
native w3ui_set_style_rounding takes real win_rounding, real frame_rounding returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Apply declarative UI theme color palette JSON.（调用约定：stdcall）
native w3ui_set_theme_json takes string theme_json returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Set tracked unit handle list for native HP/MP bar rendering.（调用约定：stdcall）
native w3ui_set_tracked_units takes integer units, integer count returns integer
// [ImGui | Dear ImGui 现代界面叠加层] Configure world-space health and mana bar dimensions and colors.（调用约定：stdcall）
native w3ui_set_world_bar_style takes real hero_w, real hero_h, real unit_w, real unit_h, real mp_h, real trail_speed, integer hero_border_abgr returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Shut down ImGui overlay and release GPU textures.（调用约定：stdcall）
native w3ui_shutdown takes nothing returns nothing
// [ImGui | Dear ImGui 现代界面叠加层] Spawn a world-space floating combat text entry.（调用约定：stdcall）
native w3ui_spawn_floating_text takes real wx, real wy, real wz, string text, integer color_abgr, real duration, integer crit returns integer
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
// [ImGui | Dear ImGui 现代界面叠加层] Return 1 when overlay captures mouse or modal input.（调用约定：stdcall）
native w3ui_wants_mouse takes nothing returns integer
