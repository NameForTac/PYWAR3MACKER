---@meta
-- MMR Engine SDK v0.2.0 (ABI v1) LuaLS 中文类型提示包
---@class mmr_engine
---@field SDK_VERSION string
---@field ABI_VERSION integer
---@field CAPABILITIES string[]
local mmr_engine = {}

--- ==================== D3D9Hub：D3D9 设备中心与资源托管 ====================
--- [D3D9Hub | D3D9 设备中心与资源托管] Return active D3D9 device pointer address.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_d3d9_get_device() end

--- [D3D9Hub | D3D9 设备中心与资源托管] Return 1 when D3D9Ex device mode is active.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_d3d9_is_ex() end

--- [D3D9Hub | D3D9 设备中心与资源托管] Register a D3D9 frame lifecycle observer.（调用约定：cdecl）
---@param event_mask integer
---@param priority integer
---@param cb integer
---@param user_data integer
---@return integer
function mmr_engine.mmr_engine_d3d9_register_observer(event_mask, priority, cb, user_data) end

--- [D3D9Hub | D3D9 设备中心与资源托管] Register a D3DPOOL_DEFAULT resource lifecycle descriptor.（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_engine_d3d9_register_resource(desc) end

--- [D3D9Hub | D3D9 设备中心与资源托管] Unregister a D3D9 frame lifecycle observer.（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_engine_d3d9_unregister_observer(handle) end

--- [D3D9Hub | D3D9 设备中心与资源托管] Unregister a managed D3D9 resource.（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_engine_d3d9_unregister_resource(handle) end

--- ==================== JASS：JASS 虚拟机桥接 ====================
--- [JASS | JASS 虚拟机桥接] Parse a JASS native signature descriptor.（调用约定：cdecl）
---@param sig string
---@param out_info integer
---@return integer
function mmr_engine.mmr_engine_jass_parse_signature(sig, out_info) end

--- [JASS | JASS 虚拟机桥接] Reset match-scoped JASS callback generation.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_engine_jass_reset_match() end

--- ==================== PyHost：嵌入式 Python 3.14 宿主与 MPAK ====================
--- [PyHost | 嵌入式 Python 3.14 宿主与 MPAK] Execute a UTF-8 Python snippet under the GIL.（调用约定：cdecl）
---@param code_utf8 string
---@return integer
function mmr_engine.mmr_engine_py_exec(code_utf8) end

--- [PyHost | 嵌入式 Python 3.14 宿主与 MPAK] Run throttled studio_bridge frame pump (stays alive when paused).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_py_frame_pump() end

--- [PyHost | 嵌入式 Python 3.14 宿主与 MPAK] Return cumulative completed match reset count.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_py_get_reset_count() end

--- [PyHost | 嵌入式 Python 3.14 宿主与 MPAK] Dynamically initialize embedded PSF CPython 3.14 host without static python314.lib linkage.（调用约定：cdecl）
---@param py_dll_path integer
---@param py_home_dir integer
---@param pump_interval_ms integer
---@return integer
function mmr_engine.mmr_engine_py_init(py_dll_path, py_home_dir, pump_interval_ms) end

--- [PyHost | 嵌入式 Python 3.14 宿主与 MPAK] Return 1 when embedded Python host is initialized.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_py_is_ready() end

--- [PyHost | 嵌入式 Python 3.14 宿主与 MPAK] Mount an in-memory MPAK v1 archive into _mmr_importer.（调用约定：cdecl）
---@param tag string
---@param buf integer
---@param size integer
---@return integer
function mmr_engine.mmr_engine_py_mount_mpak(tag, buf, size) end

--- [PyHost | 嵌入式 Python 3.14 宿主与 MPAK] Import and run the map entry module (default war3map).（调用约定：cdecl）
---@param module_name string
---@return integer
function mmr_engine.mmr_engine_py_run_entry(module_name) end

--- [PyHost | 嵌入式 Python 3.14 宿主与 MPAK] Shut down embedded CPython 3.14 host cleanly.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_engine_py_shutdown() end

--- [PyHost | 嵌入式 Python 3.14 宿主与 MPAK] Unmount all mounted MPAK archives.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_engine_py_unmount_all_mpaks() end

--- ==================== MHCompat：1.27a MH 兼容层与二进制 SLK ====================
--- [MHCompat | 1.27a MH 兼容层与二进制 SLK] Return number of supported MH* compatibility APIs.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_mh_api_count() end

--- [MHCompat | 1.27a MH 兼容层与二进制 SLK] Return calibrated MH tick interval in seconds (default 0.01).（调用约定：cdecl）
---@return number
function mmr_engine.mmr_engine_mh_get_tick_interval() end

--- [MHCompat | 1.27a MH 兼容层与二进制 SLK] Return 1 when an MH* API name is supported.（调用约定：cdecl）
---@param func_name string
---@return integer
function mmr_engine.mmr_engine_mh_has_api(func_name) end

--- [MHCompat | 1.27a MH 兼容层与二进制 SLK] Install verified 1.27a MH* and match-teardown hooks.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_mh_install_127a() end

--- [MHCompat | 1.27a MH 兼容层与二进制 SLK] Load binary War3 object table (w3u/w3t/w3b/w3d/w3a/w3h/w3q) into global SLK store.（调用约定：cdecl）
---@param buf integer
---@param size integer
---@param has_level_col integer
---@return integer
function mmr_engine.mmr_engine_mh_slk_load_binary(buf, size, has_level_col) end

--- ==================== AdvancedLighting：高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾） ====================
--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Upsert a localized heat haze screen-space distortion emitter (max 64).（调用约定：cdecl）
---@param emitter integer
---@return integer
function mmr_engine.mmr_fx_adv_add_heat_emitter(emitter) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Evaluate continuous 24-hour sun direction, ambient light and atmospheric fog state.（调用约定：cdecl）
---@param time_of_day number
---@param out_state integer
---@return integer
function mmr_engine.mmr_fx_adv_eval_day_night(time_of_day, out_state) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Read current advanced lighting configuration.（调用约定：cdecl）
---@param out_cfg integer
---@return integer
function mmr_engine.mmr_fx_adv_get_config(out_cfg) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Query advanced lighting hardware tier, shader and reset telemetry.（调用约定：cdecl）
---@param out_stats integer
---@return nil
function mmr_engine.mmr_fx_adv_get_stats(out_stats) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Query advanced lighting telemetry counters as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_fx_adv_get_stats_json(buf, cap) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Initialize tiered INTZ/R16F/APPROX DoF, heat haze, directional shadow and day-night fog subsystem.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_fx_adv_init() end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Probe active D3D9 device for INTZ / MRT R16F / APPROX depth tier with MSAA fallback.（调用约定：cdecl）
---@param device integer
---@param msaa_active integer
---@return integer
function mmr_engine.mmr_fx_adv_probe_depth_tier(device, msaa_active) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Remove an active heat haze emitter by ID.（调用约定：cdecl）
---@param id integer
---@return integer
function mmr_engine.mmr_fx_adv_remove_heat_emitter(id) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Execute StateBlock-guarded advanced lighting passes on the active D3D9 device.（调用约定：cdecl）
---@param device integer
---@param dt number
---@return integer
function mmr_engine.mmr_fx_adv_render_d3d9(device, dt) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Clear active heat haze emitters and frame counters on match reset.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_fx_adv_reset_match() end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Update advanced lighting DoF, heat haze, optional shadow map and day-night configuration.（调用约定：cdecl）
---@param cfg integer
---@return integer
function mmr_engine.mmr_fx_adv_set_config(cfg) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Override depth tier selection (0=auto, 1=INTZ, 2=R16F, 3=APPROX).（调用约定：cdecl）
---@param tier integer
---@return nil
function mmr_engine.mmr_fx_adv_set_force_depth_tier(tier) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Shut down advanced lighting subsystem and release all D3D9 targets and shaders.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_fx_adv_shutdown() end

--- ==================== SyncDiag：联机异步 Diff 诊断环形缓冲 ====================
--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Start recording a deterministic tick frame with initial RNG seed.（调用约定：cdecl）
---@param tick integer
---@param rng_seed integer
---@return integer
function mmr_engine.mmr_sync_diag_begin_frame(tick, rng_seed) end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Compare buffered tick combined hash against peer digest (1=match, 0=desync latched, -1=evicted).（调用约定：cdecl）
---@param tick integer
---@param peer_combined_hash64 integer
---@return integer
function mmr_engine.mmr_sync_diag_compare_peer_frame(tick, peer_combined_hash64) end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Finalize the active frame, store in the 256-frame ring and return combined FNV-1a 64-bit hash.（调用约定：cdecl）
---@param game_checksum32 integer
---@param spatial_checksum64 integer
---@return integer
function mmr_engine.mmr_sync_diag_end_frame(game_checksum32, spatial_checksum64) end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Export last N buffered frames and events as JSON for Studio Desync Diff Diagnoser (-1 if cap too small).（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@param last_n_frames integer
---@return integer
function mmr_engine.mmr_sync_diag_export_snapshot_json(buf, cap, last_n_frames) end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Query sync diagnostic frame count, total events and first diverged tick.（调用约定：cdecl）
---@param out_stats integer
---@return nil
function mmr_engine.mmr_sync_diag_get_stats(out_stats) end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Query sync diagnostic telemetry counters as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_sync_diag_get_stats_json(buf, cap) end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Initialize 256-frame multiplayer desync diagnostic ring buffer.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_sync_diag_init() end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Return 1 when multiplayer desync recording is enabled.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_sync_diag_is_enabled() end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Record one sanitized sync event (up to 32 per frame) into the active frame.（调用约定：cdecl）
---@param tag string
---@param arg0 integer
---@param arg1 integer
---@param arg2 integer
---@return integer
function mmr_engine.mmr_sync_diag_record_event(tag, arg0, arg1, arg2) end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Fold one sampled random value into the current frame FNV-1a 64-bit RNG stream hash.（调用约定：cdecl）
---@param rng_value integer
---@return integer
function mmr_engine.mmr_sync_diag_record_rng(rng_value) end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Clear buffered sync frames, events and divergence latches on match reset.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_sync_diag_reset_match() end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Enable or disable per-frame desync diagnostic recording (zero-impact when disabled).（调用约定：cdecl）
---@param enabled integer
---@return nil
function mmr_engine.mmr_sync_diag_set_enabled(enabled) end

--- [SyncDiag | 联机异步 Diff 诊断环形缓冲] Shut down multiplayer desync diagnostic subsystem.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_sync_diag_shutdown() end

--- ==================== Spatial：C 层确定性空间网格与零 Handle 弹幕 ====================
--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Transactionally replace unit positions from a flat array and rebuild the spatial grid.（调用约定：cdecl）
---@param units integer
---@param count integer
---@return integer
function mmr_engine.mmr_spatial_bulk_sync_units(units, count) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Destroy an active zero-Handle projectile by ID.（调用约定：cdecl）
---@param id integer
---@return integer
function mmr_engine.mmr_spatial_destroy_projectile(id) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Return versioned C function pointer table for Cython PyCapsule zero-ctypes calls.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_spatial_get_api_table() end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Expose persistent flat hit-event POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
---@param out_ptr integer
---@param out_stride integer
---@param out_capacity integer
---@return integer
function mmr_engine.mmr_spatial_get_hit_event_buffer(out_ptr, out_stride, out_capacity) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Expose persistent flat projectile POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
---@param out_ptr integer
---@param out_stride integer
---@param out_capacity integer
---@return integer
function mmr_engine.mmr_spatial_get_projectile_buffer(out_ptr, out_stride, out_capacity) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Query spatial engine telemetry and sync checksum as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_get_stats_json(buf, cap) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Return deterministic 64-bit FNV-1a spatial sync checksum (low 32 bits in JASS).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_spatial_get_sync_checksum() end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Expose persistent flat unit POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
---@param out_ptr integer
---@param out_stride integer
---@param out_capacity integer
---@return integer
function mmr_engine.mmr_spatial_get_unit_buffer(out_ptr, out_stride, out_capacity) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Initialize deterministic 2D spatial grid and zero-Handle projectile engine.（调用约定：cdecl）
---@param cfg integer
---@return integer
function mmr_engine.mmr_spatial_init(cfg) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Local read-only nearest unit pick that never mutates sync state.（调用约定：cdecl）
---@param x number
---@param y number
---@param out_handle integer
---@return integer
function mmr_engine.mmr_spatial_pick_nearest_local(x, y, out_handle) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Deterministic sync circle query returning ascending HandleID list.（调用约定：cdecl）
---@param x number
---@param y number
---@param radius number
---@param out_handles integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_query_circle_sync(x, y, radius, out_handles, cap) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Deterministic sync cone query returning ascending HandleID list.（调用约定：cdecl）
---@param x number
---@param y number
---@param radius number
---@param angle number
---@param arc number
---@param out_handles integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_query_cone_sync(x, y, radius, angle, arc, out_handles, cap) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Local read-only circle query for UI/hover that never mutates sync state.（调用约定：cdecl）
---@param x number
---@param y number
---@param radius number
---@param out_handles integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_query_local_readonly(x, y, radius, out_handles, cap) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Deterministic sync AABB query returning ascending HandleID list.（调用约定：cdecl）
---@param x0 number
---@param y0 number
---@param x1 number
---@param y1 number
---@param out_handles integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_query_rect_sync(x0, y0, x1, y1, out_handles, cap) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Rebuild the uniform 2D spatial grid explicitly.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_spatial_rebuild_grid() end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Remove a unit from the spatial index by HandleID.（调用约定：cdecl）
---@param handle_id integer
---@return integer
function mmr_engine.mmr_spatial_remove_unit(handle_id) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Clear all spatial units, projectiles, hit rings and sync checksum on match reset.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_spatial_reset_match() end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Shut down spatial and projectile engine.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_spatial_shutdown() end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Spawn a zero-Handle projectile into the C simulation pool.（调用约定：cdecl）
---@param proj integer
---@return integer
function mmr_engine.mmr_spatial_spawn_projectile(proj) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Step all projectiles deterministically and emit sorted collision events.（调用约定：cdecl）
---@param dt number
---@param out_hits integer
---@param max_hits integer
---@return integer
function mmr_engine.mmr_spatial_step_projectiles(dt, out_hits, max_hits) end

--- [Spatial | C 层确定性空间网格与零 Handle 弹幕] Insert or update a unit in the deterministic spatial index.（调用约定：cdecl）
---@param unit integer
---@return integer
function mmr_engine.mmr_spatial_upsert_unit(unit) end

--- ==================== Audio：独立 5 轨流式音频与 3D 空间音效 ====================
--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Crossfade and loop a streaming BGM track with custom loop points.（调用约定：cdecl）
---@param path string
---@param fade_in_ms integer
---@param loop_start_ms integer
---@param loop_end_ms integer
---@return integer
function mmr_engine.mmr_audio_bgm_play(path, fade_in_ms, loop_start_ms, loop_end_ms) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Fade out and stop active BGM tracks.（调用约定：cdecl）
---@param fade_out_ms integer
---@return nil
function mmr_engine.mmr_audio_bgm_stop(fade_out_ms) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Get current linear gain for an audio bus.（调用约定：cdecl）
---@param bus integer
---@return number
function mmr_engine.mmr_audio_get_bus_volume(bus) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Query active audio voice counts, bus gains and VFS streaming counters.（调用约定：cdecl）
---@param out_stats integer
---@return nil
function mmr_engine.mmr_audio_get_stats(out_stats) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Initialize 5-bus miniaudio streaming audio subsystem.（调用约定：cdecl）
---@param config integer
---@return integer
function mmr_engine.mmr_audio_init(config) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Play a 2D streaming sound with random pitch jitter.（调用约定：cdecl）
---@param bus integer
---@param path string
---@param volume number
---@param pitch_min number
---@param pitch_max number
---@param loop integer
---@return integer
function mmr_engine.mmr_audio_play_2d(bus, path, volume, pitch_min, pitch_max, loop) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Play a 3D spatialized sound with equal-power panning and distance attenuation/LPF.（调用约定：cdecl）
---@param bus integer
---@param path string
---@param x number
---@param y number
---@param z number
---@param min_dist number
---@param max_dist number
---@param volume number
---@param pitch_min number
---@param pitch_max number
---@param enable_distance_lpf integer
---@return integer
function mmr_engine.mmr_audio_play_3d(bus, path, x, y, z, min_dist, max_dist, volume, pitch_min, pitch_max, enable_distance_lpf) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Stop all active audio voices and clear bus filter state on match teardown.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_audio_reset_match() end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Configure single-pole IIR lowpass cutoff frequency in Hz (0 disables).（调用约定：cdecl）
---@param bus integer
---@param cutoff_hz number
---@return integer
function mmr_engine.mmr_audio_set_bus_lowpass(bus, cutoff_hz) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Mute or unmute an audio bus.（调用约定：cdecl）
---@param bus integer
---@param muted integer
---@return integer
function mmr_engine.mmr_audio_set_bus_mute(bus, muted) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Set linear gain (0.0..4.0) for one of the 5 audio buses.（调用约定：cdecl）
---@param bus integer
---@param volume number
---@return integer
function mmr_engine.mmr_audio_set_bus_volume(bus, volume) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Update 3D audio listener position and orientation vectors.（调用约定：cdecl）
---@param x number
---@param y number
---@param z number
---@param fx number
---@param fy number
---@param fz number
---@param ux number
---@param uy number
---@param uz number
---@return integer
function mmr_engine.mmr_audio_set_listener(x, y, z, fx, fy, fz, ux, uy, uz) end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Shut down audio subsystem and release all streaming voices.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_audio_shutdown() end

--- [Audio | 独立 5 轨流式音频与 3D 空间音效] Stop and release an active voice by handle.（调用约定：cdecl）
---@param voice_id integer
---@return integer
function mmr_engine.mmr_audio_stop_voice(voice_id) end

--- ==================== Instancing：D3D9Ex SM3.0 硬件实例化与千怪 VAT ====================
--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Return 1 only when both shadow and picking consumers are closed and short-circuit is allowed.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_inst_can_short_circuit_native() end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Query hardware instancing and VAT telemetry counters as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_inst_get_stats_json(buf, cap) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Initialize D3D9Ex SM 3.0 hardware instancing and VAT subsystem.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_inst_init() end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Probe D3D9 device for SM 3.0 A32B32G32R32F Vertex Texture Fetch support.（调用约定：cdecl）
---@param device integer
---@return integer
function mmr_engine.mmr_inst_probe_vtf_support(device) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a skinned crowd archetype mesh and VAT bone matrix table.（调用约定：cdecl）
---@param archetype_id integer
---@param desc integer
---@return integer
function mmr_engine.mmr_inst_register_crowd_archetype(archetype_id, desc) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Render submitted crowd archetypes via Tier A VAT VTF or Tier B legacy fallback.（调用约定：cdecl）
---@param device integer
---@param view_proj_4x4 integer
---@return integer
function mmr_engine.mmr_inst_render_crowd_d3d9(device, view_proj_4x4) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Render submitted projectiles in a single SetStreamSourceFreq instanced DrawCall.（调用约定：cdecl）
---@param device integer
---@param view_proj_4x4 integer
---@return integer
function mmr_engine.mmr_inst_render_projectiles_d3d9(device, view_proj_4x4) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Clear submitted projectile and crowd instance buffers on match reset.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_inst_reset_match() end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Force Tier B legacy shared-pose constant-table fallback mode (<=16 buckets).（调用约定：cdecl）
---@param enabled integer
---@return nil
function mmr_engine.mmr_inst_set_force_legacy_fallback(enabled) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Configure native scene takeover safety policy (shadow & picking consumer gate).（调用约定：cdecl）
---@param policy integer
---@return nil
function mmr_engine.mmr_inst_set_takeover_policy(policy) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Shut down D3D9 hardware instancing subsystem and release GPU resources.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_inst_shutdown() end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 4096 crowd instances for a registered archetype.（调用约定：cdecl）
---@param archetype_id integer
---@param instances integer
---@param count integer
---@return integer
function mmr_engine.mmr_inst_submit_crowd(archetype_id, instances, count) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 2048 hardware-instanced projectiles/particles for batch draw.（调用约定：cdecl）
---@param items integer
---@param count integer
---@return integer
function mmr_engine.mmr_inst_submit_projectiles(items, count) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Free a mesh chunking result allocated by mmr_skin_chunk_mesh.（调用约定：cdecl）
---@param result integer
---@return nil
function mmr_engine.mmr_skin_chunk_free(result) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Partition a skinned mesh into <=72-bone hardware skinning chunks.（调用约定：cdecl）
---@param verts integer
---@param vcount integer
---@param indices integer
---@param icount integer
---@param max_bones_per_chunk integer
---@param out_result integer
---@return integer
function mmr_engine.mmr_skin_chunk_mesh(verts, vcount, indices, icount, max_bones_per_chunk, out_result) end

--- ==================== AnimHook：单位骨骼动画接管钩子 ====================
--- [AnimHook | 单位骨骼动画接管钩子] Increment thread-local animation hook bypass depth.（调用约定：cdecl）
---@return nil
function mmr_engine.anim_hook_begin_bypass() end

--- [AnimHook | 单位骨骼动画接管钩子] Bind a unit handle directly to a sprite pointer.（调用约定：cdecl）
---@param handle_id integer
---@param sprite_ptr integer
---@return nil
function mmr_engine.anim_hook_bind_handle_sprite(handle_id, sprite_ptr) end

--- [AnimHook | 单位骨骼动画接管钩子] Clear all managed unit handles and sprite pointers.（调用约定：cdecl）
---@return nil
function mmr_engine.anim_hook_clear_all() end

--- [AnimHook | 单位骨骼动画接管钩子] Decrement thread-local animation hook bypass depth.（调用约定：cdecl）
---@return nil
function mmr_engine.anim_hook_end_bypass() end

--- [AnimHook | 单位骨骼动画接管钩子] Return number of blocked engine animation calls.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_get_blocked_count() end

--- [AnimHook | 单位骨骼动画接管钩子] Return base address of Game.dll if loaded.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_get_game_base() end

--- [AnimHook | 单位骨骼动画接管钩子] Return number of passed engine animation calls.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_get_passed_count() end

--- [AnimHook | 单位骨骼动画接管钩子] Initialize animation hook runtime and TLS state.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_init() end

--- [AnimHook | 单位骨骼动画接管钩子] Install verified 1.27a animation suppression hooks.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_install_127a() end

--- [AnimHook | 单位骨骼动画接管钩子] Install animation suppression hooks with explicit RVAs.（调用约定：cdecl）
---@param rva_set_anim_idx integer
---@param rva_set_anim_tag integer
---@param rva_handle_to_unit integer
---@param sprite_offset integer
---@return integer
function mmr_engine.anim_hook_install_rvas(rva_set_anim_idx, rva_set_anim_tag, rva_handle_to_unit, sprite_offset) end

--- [AnimHook | 单位骨骼动画接管钩子] Return 1 when animation suppression hooks are active.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_is_active() end

--- [AnimHook | 单位骨骼动画接管钩子] Enable or disable animation suppression for a unit handle.（调用约定：cdecl）
---@param handle_id integer
---@param managed integer
---@return integer
function mmr_engine.anim_hook_set_managed_handle(handle_id, managed) end

--- [AnimHook | 单位骨骼动画接管钩子] Enable or disable animation suppression for a sprite pointer.（调用约定：cdecl）
---@param sprite_ptr integer
---@param managed integer
---@return integer
function mmr_engine.anim_hook_set_managed_sprite(sprite_ptr, managed) end

--- [AnimHook | 单位骨骼动画接管钩子] Uninstall animation hooks and clear managed sprites.（调用约定：cdecl）
---@return nil
function mmr_engine.anim_hook_shutdown() end

--- ==================== Core：核心引擎与生命周期 ====================
--- [Core | 核心引擎与生命周期] Return engine ABI version.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_get_abi_version() end

--- [Core | 核心引擎与生命周期] Return comma-separated runtime capabilities.（调用约定：cdecl）
---@return string
function mmr_engine.mmr_engine_get_capabilities() end

--- [Core | 核心引擎与生命周期] Query active process owner metadata.（调用约定：cdecl）
---@param out_owner_kind integer
---@param out_abi_version integer
---@param out_pid integer
---@return integer
function mmr_engine.mmr_engine_get_owner_info(out_owner_kind, out_abi_version, out_pid) end

--- [Core | 核心引擎与生命周期] Return engine SDK semantic version.（调用约定：cdecl）
---@return string
function mmr_engine.mmr_engine_get_sdk_version() end

--- [Core | 核心引擎与生命周期] Claim process ownership and initialize mmr_engine runtime.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_init() end

--- [Core | 核心引擎与生命周期] Return 1 when mmr_engine holds active ownership.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_is_initialized() end

--- [Core | 核心引擎与生命周期] Execute 5-step hard match reset across studio_bridge, ImGui overlay, bootstrap, sys.modules/GC and C callback trampolines.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_reset_match_full() end

--- [Core | 核心引擎与生命周期] Release resources and process ownership.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_engine_shutdown() end

--- ==================== ModernFX：现代地表预警、合批飘字与后处理栈 ====================
--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Register or update a terrain-conforming GPU skill warning decal.（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_fx_add_decal(desc) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Spawn a batched floating combat text entry (up to 1024 concurrent).（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_fx_add_text(desc) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Apply unit HLSL material shader state to active D3D9 device.（调用约定：cdecl）
---@param device integer
---@param unit integer
---@param time_sec number
---@return integer
function mmr_engine.mmr_fx_apply_unit_shader_d3d9(device, unit, time_sec) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Bind a full 6-channel unit HLSL material state.（调用约定：cdecl）
---@param state integer
---@return integer
function mmr_engine.mmr_fx_bind_shader(state) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Read a live world post-process tuning parameter.（调用约定：cdecl）
---@param key string
---@param out_value integer
---@return integer
function mmr_engine.mmr_fx_get_param(key, out_value) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Query modern FX telemetry counters as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_fx_get_stats_json(buf, cap) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Initialize terrain decal, combat HUD and post-processing subsystem.（调用约定：cdecl）
---@param height integer
---@param height_ctx integer
---@param draw integer
---@param draw_ctx integer
---@return integer
function mmr_engine.mmr_fx_init(height, height_ctx, draw, draw_ctx) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Install verified 1.27a world-end post-process and terrain-height hooks.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_fx_install_127a() end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Remove a unit combat bar.（调用约定：cdecl）
---@param unit integer
---@return integer
function mmr_engine.mmr_fx_remove_bar(unit) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Remove an active decal by identifier.（调用约定：cdecl）
---@param id integer
---@return integer
function mmr_engine.mmr_fx_remove_decal(id) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Remove unit HLSL material effects.（调用约定：cdecl）
---@param unit integer
---@return integer
function mmr_engine.mmr_fx_remove_shader(unit) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Clear all active decals, floating texts, combat bars and unit shader effects.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_fx_reset_match() end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Restore prior D3D9 pixel shader and constants after unit draw.（调用约定：cdecl）
---@param device integer
---@return nil
function mmr_engine.mmr_fx_restore_unit_shader_d3d9(device) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Upsert a multi-segment HP/delayed-HP/shield/MP combat bar.（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_fx_set_bar(desc) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Set a live world post-process tuning parameter.（调用约定：cdecl）
---@param key string
---@param value number
---@return integer
function mmr_engine.mmr_fx_set_param(key, value) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Set one unit HLSL material effect channel (hit flash/frost/petrify/dissolve/rim/sheen).（调用约定：cdecl）
---@param unit integer
---@param effect integer
---@param intensity number
---@param duration number
---@return integer
function mmr_engine.mmr_fx_set_shader_effect(unit, effect, intensity, duration) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Shut down modern FX subsystem and release all GPU resources.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_fx_shutdown() end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Advance delayed-HP combat bars and emit normalized bar ratios.（调用约定：cdecl）
---@param dt number
---@param out integer
---@param cap integer
---@return integer
function mmr_engine.mmr_fx_step_bars(dt, out, cap) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Advance batched floating combat text pool and emit active glyph transforms.（调用约定：cdecl）
---@param dt number
---@param out integer
---@param cap integer
---@return integer
function mmr_engine.mmr_fx_step_texts(dt, out, cap) end

--- ==================== ImGui：Dear ImGui 现代界面叠加层 ====================
--- [ImGui | Dear ImGui 现代界面叠加层] Schedule render-thread release of cached UI textures.（调用约定：stdcall）
---@return nil
function mmr_engine.w3ui_clear_textures() end

--- [ImGui | Dear ImGui 现代界面叠加层] Decode an image file to test RGBA support and dimensions.（调用约定：stdcall）
---@param path string
---@param out_w integer
---@param out_h integer
---@return integer
function mmr_engine.w3ui_decode_image_test(path, out_w, out_h) end

--- [ImGui | Dear ImGui 现代界面叠加层] Return active overlay graphics backend (1=DX9).（调用约定：stdcall）
---@return integer
function mmr_engine.w3ui_get_backend() end

--- [ImGui | Dear ImGui 现代界面叠加层] Query overlay draw-call and vertex telemetry JSON.（调用约定：stdcall）
---@param out_buf integer
---@param buf_size integer
---@return integer
function mmr_engine.w3ui_get_perf_stats(out_buf, buf_size) end

--- [ImGui | Dear ImGui 现代界面叠加层] Return 1 when native 1.27a CUnit reader is attached.（调用约定：stdcall）
---@return integer
function mmr_engine.w3ui_has_native_unit_reader() end

--- [ImGui | Dear ImGui 现代界面叠加层] Initialize built-in MIT Dear ImGui D3D9 overlay runtime.（调用约定：stdcall）
---@return integer
function mmr_engine.w3ui_init() end

--- [ImGui | Dear ImGui 现代界面叠加层] Return 1 when ImGui overlay is initialized.（调用约定：stdcall）
---@return integer
function mmr_engine.w3ui_is_ready() end

--- [ImGui | Dear ImGui 现代界面叠加层] Pop one queued UI action event string.（调用约定：stdcall）
---@param out_buf integer
---@param buf_size integer
---@return integer
function mmr_engine.w3ui_poll_event(out_buf, buf_size) end

--- [ImGui | Dear ImGui 现代界面叠加层] Remove a UI window by identifier.（调用约定：stdcall）
---@param win_id string
---@return integer
function mmr_engine.w3ui_remove_window(win_id) end

--- [ImGui | Dear ImGui 现代界面叠加层] Trigger full-screen flash overlay effect.（调用约定：stdcall）
---@param color_abgr integer
---@param duration number
---@param mode integer
---@return integer
function mmr_engine.w3ui_screen_flash(color_abgr, duration, mode) end

--- [ImGui | Dear ImGui 现代界面叠加层] Update active custom cursor state JSON.（调用约定：stdcall）
---@param cursor_json string
---@return integer
function mmr_engine.w3ui_set_cursor_json(cursor_json) end

--- [ImGui | Dear ImGui 现代界面叠加层] Configure 8-state custom cursor pack JSON.（调用约定：stdcall）
---@param pack_json string
---@return integer
function mmr_engine.w3ui_set_cursor_pack_json(pack_json) end

--- [ImGui | Dear ImGui 现代界面叠加层] Hot-reload overlay font path and base size.（调用约定：stdcall）
---@param font_path string
---@param base_size number
---@return integer
function mmr_engine.w3ui_set_font(font_path, base_size) end

--- [ImGui | Dear ImGui 现代界面叠加层] Register explicit screen hit rectangles.（调用约定：stdcall）
---@param rects_xywh integer
---@param count integer
---@return integer
function mmr_engine.w3ui_set_input_rects(rects_xywh, count) end

--- [ImGui | Dear ImGui 现代界面叠加层] Update normalized camera viewport box on the minimap.（调用约定：stdcall）
---@param nx number
---@param ny number
---@param nw number
---@param nh number
---@return nil
function mmr_engine.w3ui_set_minimap_camera(nx, ny, nw, nh) end

--- [ImGui | Dear ImGui 现代界面叠加层] Set ImGui window and frame corner rounding.（调用约定：stdcall）
---@param win_rounding number
---@param frame_rounding number
---@return nil
function mmr_engine.w3ui_set_style_rounding(win_rounding, frame_rounding) end

--- [ImGui | Dear ImGui 现代界面叠加层] Apply declarative UI theme color palette JSON.（调用约定：stdcall）
---@param theme_json string
---@return integer
function mmr_engine.w3ui_set_theme_json(theme_json) end

--- [ImGui | Dear ImGui 现代界面叠加层] Set tracked unit handle list for native HP/MP bar rendering.（调用约定：stdcall）
---@param units integer
---@param count integer
---@return integer
function mmr_engine.w3ui_set_tracked_units(units, count) end

--- [ImGui | Dear ImGui 现代界面叠加层] Configure world-space health and mana bar dimensions and colors.（调用约定：stdcall）
---@param hero_w number
---@param hero_h number
---@param unit_w number
---@param unit_h number
---@param mp_h number
---@param trail_speed number
---@param hero_border_abgr integer
---@return nil
function mmr_engine.w3ui_set_world_bar_style(hero_w, hero_h, unit_w, unit_h, mp_h, trail_speed, hero_border_abgr) end

--- [ImGui | Dear ImGui 现代界面叠加层] Shut down ImGui overlay and release GPU textures.（调用约定：stdcall）
---@return nil
function mmr_engine.w3ui_shutdown() end

--- [ImGui | Dear ImGui 现代界面叠加层] Spawn a world-space floating combat text entry.（调用约定：stdcall）
---@param wx number
---@param wy number
---@param wz number
---@param text string
---@param color_abgr integer
---@param duration number
---@param crit integer
---@return integer
function mmr_engine.w3ui_spawn_floating_text(wx, wy, wz, text, color_abgr, duration, crit) end

--- [ImGui | Dear ImGui 现代界面叠加层] Spawn 2D UI particle burst.（调用约定：stdcall）
---@param x number
---@param y number
---@param count integer
---@param color_abgr integer
---@param speed number
---@param duration number
---@param style integer
---@return integer
function mmr_engine.w3ui_spawn_ui_particles(x, y, count, color_abgr, speed, duration, style) end

--- [ImGui | Dear ImGui 现代界面叠加层] Submit normalized minimap marker dots.（调用约定：stdcall）
---@param dots integer
---@param count integer
---@return integer
function mmr_engine.w3ui_submit_minimap_dots(dots, count) end

--- [ImGui | Dear ImGui 现代界面叠加层] Submit complete declarative UI scene JSON.（调用约定：stdcall）
---@param scene_json string
---@return integer
function mmr_engine.w3ui_submit_scene(scene_json) end

--- [ImGui | Dear ImGui 现代界面叠加层] Submit binary world-space health/mana bar array.（调用约定：stdcall）
---@param bars integer
---@param count integer
---@return integer
function mmr_engine.w3ui_submit_world_bars(bars, count) end

--- [ImGui | Dear ImGui 现代界面叠加层] Trigger damped screen shake on a UI window.（调用约定：stdcall）
---@param win_id string
---@param amplitude_px number
---@param duration number
---@return integer
function mmr_engine.w3ui_trigger_shake(win_id, amplitude_px, duration) end

--- [ImGui | Dear ImGui 现代界面叠加层] Insert or update one declarative UI window.（调用约定：stdcall）
---@param win_id string
---@param win_json string
---@return integer
function mmr_engine.w3ui_upsert_window(win_id, win_json) end

--- [ImGui | Dear ImGui 现代界面叠加层] Return 1 when overlay captures mouse or modal input.（调用约定：stdcall）
---@return integer
function mmr_engine.w3ui_wants_mouse() end

return mmr_engine
