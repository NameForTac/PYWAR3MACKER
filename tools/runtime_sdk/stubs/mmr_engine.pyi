from typing import Any, List

SDK_VERSION: str = '0.15.2'
ABI_VERSION: int = 1
CAPABILITIES: List[str] = ['abi_v1', 'advanced_lighting_intz_dof', 'anim_hook', 'anim_hook_visual_interp', 'asset_async_simd_bleed', 'asset_bcn_negotiation', 'audio_spsc_lockfree', 'audio_stream_bgm_3d', 'd3d9_gpu_profile', 'd3d9_hdr_aces_bloom', 'd3d9_hub', 'd3d9_instancing_vat', 'd3d9_intz_scene_depth', 'd3d9_planb_world_replace', 'd3d9_render_takeover', 'd3d9_split_compare', 'd3d9_stateguard_mask_opt', 'd3d9_timestamp_nonblocking', 'dual_runtime', 'dx11_host_aot_37', 'dx11_mode3_300fps_turbo', 'env_compat_127a', 'env_compat_deep_diag', 'hostless_boot', 'imgui_overlay', 'jass_vm_bridge', 'linear_hdr', 'loading_screen_prewarm', 'mdx_glb_blend_vat_bake', 'mmr_dominant_chain_e9', 'mmr_http_async_tls', 'mmr_japi_unified', 'mmr_sync_0x6b', 'modern_assets_zstd', 'modern_audio_miniaudio', 'modern_fx_decal_hud', 'modern_fx_post_process', 'mpak_v1', 'planb_3d_lut_cas', 'planb_distortion_map', 'planb_dual_kawase_bloom', 'planb_ssao_contact', 'planb_water_terrain2', 'process_mutex', 'py_host', 'py_ro_buffer_view', 'render_thread_watchdog', 'spatial_engine_v1', 'spatial_engine_v2_simd', 'spatial_zerocopy_pod32', 'sync_diag_diff', 'sync_fpu_guard', 'u3d_gpu_instancing', 'u3d_live_editor_u5', 'u3d_render_engine_u1', 'u3d_render_engine_u2', 'u3d_render_engine_u25_aot', 'u3d_render_engine_u3', 'u3d_render_engine_u4', 'va_guard_laa_trim', 'va_vault_pagefile_2gb', 'vat_pbr_multiclip_lod', 'vfx_modern_4in1', 'vfx_v2_nextgen', 'w3ui_dark_sanctuary_ext', 'w3ui_hidpi_telemetry_hud']

def anim_hook_begin_bypass() -> None:
    """Increment thread-local animation hook bypass depth."""
    ...

def anim_hook_bind_handle_sprite(handle_id: int, sprite_ptr: int) -> None:
    """Bind a unit handle directly to a sprite pointer."""
    ...

def anim_hook_clear_all() -> None:
    """Clear all managed unit handles and sprite pointers."""
    ...

def anim_hook_clear_all_visual_interps() -> None:
    """Clear all active CSprite visual interpolation entries and reset applied counter."""
    ...

def anim_hook_clear_visual_interp(unit_handle: int) -> int:
    """Clear active visual interpolation state for a single unit handle."""
    ...

def anim_hook_end_bypass() -> None:
    """Decrement thread-local animation hook bypass depth."""
    ...

def anim_hook_get_blocked_count() -> int:
    """Return number of blocked engine animation calls."""
    ...

def anim_hook_get_game_base() -> int:
    """Return base address of Game.dll if loaded."""
    ...

def anim_hook_get_interp_applied_count() -> int:
    """Return cumulative number of CSprite frames updated by visual interpolation."""
    ...

def anim_hook_get_interp_count() -> int:
    """Return current number of active CSprite visual interpolation entries."""
    ...

def anim_hook_get_passed_count() -> int:
    """Return number of passed engine animation calls."""
    ...

def anim_hook_init() -> int:
    """Initialize animation hook runtime and TLS state."""
    ...

def anim_hook_install_127a() -> int:
    """Install verified 1.27a animation suppression hooks."""
    ...

def anim_hook_install_rvas(rva_set_anim_idx: int, rva_set_anim_tag: int, rva_handle_to_unit: int, sprite_offset: int) -> int:
    """Install animation suppression hooks with explicit RVAs."""
    ...

def anim_hook_is_active() -> int:
    """Return 1 when animation suppression hooks are active."""
    ...

def anim_hook_is_interp_active() -> int:
    """Return 1 when the 1.27a CSprite::AdvanceInterpolators cooperative visual-interp hook is active."""
    ...

def anim_hook_reset_unit_for_pool(handle_id: int) -> int:
    """Atomically clear managed animation lock, visual interp slot and cached CSprite binding for pooled unit recycle."""
    ...

def anim_hook_reset_units_for_pool_batch(handle_ids: int, count: int) -> int:
    """Batch-clear animation lock, visual interp and CSprite bindings for recycled pooled unit handles."""
    ...

def anim_hook_set_managed_handle(handle_id: int, managed: int) -> int:
    """Enable or disable animation suppression for a unit handle."""
    ...

def anim_hook_set_managed_sprite(sprite_ptr: int, managed: int) -> int:
    """Enable or disable animation suppression for a sprite pointer."""
    ...

def anim_hook_set_visual_interp(unit_handle: int, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, duration_sec: float, use_z: int) -> int:
    """Set a 144/240Hz Render-Only CSprite visual position interpolation segment for a unit handle."""
    ...

def anim_hook_set_visual_interp_batch(items: int, count: int) -> int:
    """Batch-submit 48-byte mmr_anim_visual_interp_bin_t quadratic CSprite visual interpolation items."""
    ...

def anim_hook_shutdown() -> None:
    """Uninstall animation hooks and clear managed sprites."""
    ...

def mmr_asset_alpha_bleed_rgba32(pixels: int, width: int, height: int) -> int:
    """Apply in-place SSE2 2-pass RGB alpha-bleed on transparent edges (eliminates bilinear dark halos)."""
    ...

def mmr_asset_async_poll_ready(out_result: int) -> int:
    """Poll one decoded Render-Only texture payload from the async ready queue."""
    ...

def mmr_asset_async_release_result(result: int) -> None:
    """Release pixel memory owned by a polled mmr_asset_async_result_t."""
    ...

def mmr_asset_async_submit(req: int) -> int:
    """Submit a Render-Only background async texture/icon/decal pre-decode request."""
    ...

def mmr_asset_get_perf_stats_json(buf: int, cap: int) -> int:
    """Query render-only asset/ZVFS cache telemetry as JSON."""
    ...

def mmr_asset_get_pressure_level() -> int:
    """Return active asset_loader VA pressure level (0..3)."""
    ...

def mmr_asset_get_simd_tier() -> int:
    """Return active asset_loader runtime SIMD tier (0=Scalar, 1=SSE2, 2=AVX2)."""
    ...

def mmr_asset_select_gpu_format(vendor_id: int, caps_flags: int, src_fmt: int) -> int:
    """Negotiate BCn passthrough or BGRA8 fallback texture format for the GPU vendor/caps."""
    ...

def mmr_asset_trim_memory(pressure_level: int) -> int:
    """Dynamically shrink ZVFS LRU caches (64/16/4/0 MiB) and release idle ZSTD_DCtx pool slots."""
    ...

def mmr_audio_bgm_play(path: str, fade_in_ms: int, loop_start_ms: int, loop_end_ms: int) -> int:
    """Crossfade and loop a streaming BGM track with custom loop points."""
    ...

def mmr_audio_bgm_stop(fade_out_ms: int) -> None:
    """Fade out and stop active BGM tracks."""
    ...

def mmr_audio_get_bus_volume(bus: int) -> float:
    """Get current linear gain for an audio bus."""
    ...

def mmr_audio_get_diag_json(buf: int, cap: int) -> int:
    """Query lock-free audio backend health and SPSC ring diagnostics as JSON."""
    ...

def mmr_audio_get_stats(out_stats: int) -> None:
    """Query active audio voice counts, bus gains and VFS streaming counters."""
    ...

def mmr_audio_init(config: int) -> int:
    """Initialize 5-bus miniaudio streaming audio subsystem."""
    ...

def mmr_audio_play_2d(bus: int, path: str, volume: float, pitch_min: float, pitch_max: float, loop: int) -> int:
    """Play a 2D streaming sound with random pitch jitter."""
    ...

def mmr_audio_play_3d(bus: int, path: str, x: float, y: float, z: float, min_dist: float, max_dist: float, volume: float, pitch_min: float, pitch_max: float, enable_distance_lpf: int) -> int:
    """Play a 3D spatialized sound with equal-power panning and distance attenuation/LPF."""
    ...

def mmr_audio_reset_match() -> None:
    """Stop all active audio voices and clear bus filter state on match teardown."""
    ...

def mmr_audio_set_3d_config(rolloff_model: int, rolloff_factor: float, pan_spread: float) -> int:
    """Configure Render-Only 3D audio distance attenuation model, rolloff factor and stereo pan spread."""
    ...

def mmr_audio_set_bus_lowpass(bus: int, cutoff_hz: float) -> int:
    """Configure single-pole IIR lowpass cutoff frequency in Hz (0 disables)."""
    ...

def mmr_audio_set_bus_mute(bus: int, muted: int) -> int:
    """Mute or unmute an audio bus."""
    ...

def mmr_audio_set_bus_volume(bus: int, volume: float) -> int:
    """Set linear gain (0.0..4.0) for one of the 5 audio buses."""
    ...

def mmr_audio_set_listener(x: float, y: float, z: float, fx: float, fy: float, fz: float, ux: float, uy: float, uz: float) -> int:
    """Update 3D audio listener position and orientation vectors."""
    ...

def mmr_audio_set_voice_position(voice_id: int, x: float, y: float, z: float) -> int:
    """Smoothly update world position of an active 3D audio voice (Render-Only)."""
    ...

def mmr_audio_shutdown() -> None:
    """Shut down audio subsystem and release all streaming voices."""
    ...

def mmr_audio_stop_voice(voice_id: int) -> int:
    """Stop and release an active voice by handle."""
    ...

def mmr_audio_trim_memory(pressure_level: int) -> int:
    """Non-blocking audio cache and silent-voice budget trim under VA pressure (32/24/12/4 MiB)."""
    ...

def mmr_d3d9_get_gpu_profile_json(buf: int, cap: int) -> int:
    """Query D3D9 GPU vendor/caps/depth-ladder/takeover profile as JSON."""
    ...

def mmr_d3d9_get_pipeline_stats_json(buf: int, cap: int) -> int:
    """Query Plan B mid-layer D3D9 draw interception, HDR RT, split-compare and GPU timing telemetry JSON."""
    ...

def mmr_d3d9_get_takeover_mode() -> int:
    """Return current render takeover mode (0/1/2)."""
    ...

def mmr_d3d9_hub_get_depth_capture_stats(out_active: int, out_d3dfmt: int, out_w: int, out_h: int) -> int:
    """Query active readable main-scene depth capture status, format and dimensions."""
    ...

def mmr_d3d9_hub_get_evict_managed_count() -> int:
    """Return cumulative D3D9 EvictManagedResources() invocations."""
    ...

def mmr_d3d9_hub_get_gpu_timing(out_timing: int) -> int:
    """Query 40-byte non-blocking D3DQUERYTYPE_TIMESTAMP GPU latency and StateGuard reduction stats."""
    ...

def mmr_d3d9_hub_get_render_write_violations() -> int:
    """Return count of rejected snapshot writes attempted during render phase."""
    ...

def mmr_d3d9_hub_is_in_render_phase() -> int:
    """Return 1 when the current thread is inside the D3D9 hub render phase."""
    ...

def mmr_d3d9_hub_publish_render_snapshot(snap: int, instances: int, instance_count: int) -> int:
    """Publish a read-only frame snapshot into the wait-free S3 triple-buffer mailbox (rejected in render phase)."""
    ...

def mmr_d3d9_hub_register_trim_handler(cb: int, user_data: int) -> int:
    """Register a render-thread GPU memory trim handler."""
    ...

def mmr_d3d9_hub_request_memory_trim(pressure_level: int) -> int:
    """Queue render-thread EvictManagedResources() and GPU trim handlers (throttled >=5s)."""
    ...

def mmr_d3d9_hub_reset_match() -> None:
    """Clear match-scoped render snapshots, camera and takeover telemetry."""
    ...

def mmr_d3d9_hub_set_depth_capture_enabled(enabled: int) -> int:
    """Enable or disable Mode 2 readable INTZ/DF24 main-scene depth capture (Render-Only)."""
    ...

def mmr_d3d9_hub_set_trim_throttle_ms(throttle_ms: int) -> None:
    """Configure minimum interval in milliseconds between GPU memory trims (default 5000)."""
    ...

def mmr_d3d9_hub_unregister_trim_handler(handle: int) -> int:
    """Unregister a render-thread GPU memory trim handler."""
    ...

def mmr_d3d9_set_split_compare(split_x: float) -> int:
    """Set Plan B real-time split-screen compare divider (<=0 off, 0..1 left vanilla vs right Plan B)."""
    ...

def mmr_d3d9_set_takeover_mode(mode: int) -> int:
    """Set render takeover mode (0=passthrough, 1=enhanced overlay, 2=full scene); returns 1 on success."""
    ...

def mmr_engine_bake_glb_vat_archetype(archetype_id: int, glb_bytes: int, glb_len: int, mesh_index: int, seq_index: int, sample_fps: float, max_frames: int) -> int:
    """One-step .glb skeletal parse, frame bake and VAT crowd archetype registration (<=16 MiB / 120 frames)."""
    ...

def mmr_engine_bake_glb_vat_multi_clip(archetype_id: int, glb_bytes: int, glb_size: int, clip_indices: int, clip_count: int, frames_per_clip: int, flags: int) -> int:
    """One-step multi-submesh .glb merge, embedded PBR texture registration and multi-clip bone VAT baking."""
    ...

def mmr_engine_d3d9_get_device() -> int:
    """Return active D3D9 device pointer address."""
    ...

def mmr_engine_d3d9_is_ex() -> int:
    """Return 1 when D3D9Ex device mode is active."""
    ...

def mmr_engine_d3d9_register_observer(event_mask: int, priority: int, cb: int, user_data: int) -> int:
    """Register a D3D9 frame lifecycle observer."""
    ...

def mmr_engine_d3d9_register_resource(desc: int) -> int:
    """Register a D3DPOOL_DEFAULT resource lifecycle descriptor."""
    ...

def mmr_engine_d3d9_unregister_observer(handle: int) -> int:
    """Unregister a D3D9 frame lifecycle observer."""
    ...

def mmr_engine_d3d9_unregister_resource(handle: int) -> int:
    """Unregister a managed D3D9 resource."""
    ...

def mmr_engine_get_abi_version() -> int:
    """Return engine ABI version."""
    ...

def mmr_engine_get_capabilities() -> str:
    """Return comma-separated runtime capabilities."""
    ...

def mmr_engine_get_owner_info(out_owner_kind: int, out_abi_version: int, out_pid: int) -> int:
    """Query active process owner metadata."""
    ...

def mmr_engine_get_sdk_version() -> str:
    """Return engine SDK semantic version."""
    ...

def mmr_engine_get_telemetry_json(buf: int, cap: int) -> int:
    """Query unified Wait-Free mmr.telemetry.v2 snapshot JSON (VA/GPU/PlanB/BGM/Sync)."""
    ...

def mmr_engine_init() -> int:
    """Claim process ownership and initialize mmr_engine runtime."""
    ...

def mmr_engine_is_initialized() -> int:
    """Return 1 when mmr_engine holds active ownership."""
    ...

def mmr_engine_japi_api_count() -> int:
    """Return total number of unified pure MMR JAPI functions (838)."""
    ...

def mmr_engine_japi_get_tick_interval() -> float:
    """Return calibrated deterministic game tick interval in seconds (default 0.01)."""
    ...

def mmr_engine_japi_has_api(func_name: str) -> int:
    """Return 1 when a pure MMR JAPI name is supported."""
    ...

def mmr_engine_japi_install_127a() -> int:
    """Install verified 1.27a pure MMR JAPI, 0x6B sync and match-teardown hooks."""
    ...

def mmr_engine_japi_slk_load_binary(buf: int, size: int, has_level_col: int) -> int:
    """Load binary War3 object table (w3u/w3t/w3b/w3d/w3a/w3h/w3q) into global SLK store."""
    ...

def mmr_engine_jass_parse_signature(sig: str, out_info: int) -> int:
    """Parse a JASS native signature descriptor."""
    ...

def mmr_engine_jass_reset_match() -> None:
    """Reset match-scoped JASS callback generation."""
    ...

def mmr_engine_py_exec(code_utf8: str) -> int:
    """Execute a UTF-8 Python snippet under the GIL."""
    ...

def mmr_engine_py_frame_pump() -> int:
    """Run throttled studio_bridge frame pump (stays alive when paused)."""
    ...

def mmr_engine_py_get_reset_count() -> int:
    """Return cumulative completed match reset count."""
    ...

def mmr_engine_py_init(py_dll_path: int, py_home_dir: int, pump_interval_ms: int) -> int:
    """Dynamically initialize embedded PSF CPython 3.14 host without static python314.lib linkage."""
    ...

def mmr_engine_py_is_ready() -> int:
    """Return 1 when embedded Python host is initialized."""
    ...

def mmr_engine_py_mount_mpak(tag: str, buf: int, size: int) -> int:
    """Mount an in-memory MPAK v1 archive into _mmr_importer."""
    ...

def mmr_engine_py_run_entry(module_name: str) -> int:
    """Import and run the map entry module (default war3map)."""
    ...

def mmr_engine_py_shutdown() -> None:
    """Shut down embedded CPython 3.14 host cleanly."""
    ...

def mmr_engine_py_unmount_all_mpaks() -> None:
    """Unmount all mounted MPAK archives."""
    ...

def mmr_engine_reset_match_full() -> int:
    """Execute 5-step hard match reset across studio_bridge, ImGui overlay, bootstrap, sys.modules/GC and C callback trampolines."""
    ...

def mmr_engine_shutdown() -> None:
    """Release resources and process ownership."""
    ...

def mmr_env_detect() -> int:
    """Re-probe War3 version fingerprint and host platform; return MMR_ENV_* flags."""
    ...

def mmr_env_get_compat_json(buf: int, cap: int) -> int:
    """Query War3 version fingerprint and KK/YDWE/DzAPI/overlay compatibility as JSON."""
    ...

def mmr_env_get_deep_diag_json(buf: int, cap: int) -> int:
    """Query read-only KK/OBS/RTSS/ReShade/DXVK overlay and 12-anchor deep compatibility diagnostics JSON."""
    ...

def mmr_env_get_flags() -> int:
    """Return cached MMR_ENV_* environment compatibility flags."""
    ...

def mmr_fx_add_decal(desc: int) -> int:
    """Register or update a terrain-conforming GPU skill warning decal."""
    ...

def mmr_fx_add_text(desc: int) -> int:
    """Spawn a batched floating combat text entry (up to 1024 concurrent)."""
    ...

def mmr_fx_adv_add_heat_emitter(emitter: int) -> int:
    """Upsert a localized heat haze screen-space distortion emitter (max 64)."""
    ...

def mmr_fx_adv_eval_day_night(time_of_day: float, out_state: int) -> int:
    """Evaluate continuous 24-hour sun direction, ambient light and atmospheric fog state."""
    ...

def mmr_fx_adv_get_config(out_cfg: int) -> int:
    """Read current advanced lighting configuration."""
    ...

def mmr_fx_adv_get_stats(out_stats: int) -> None:
    """Query advanced lighting hardware tier, shader and reset telemetry."""
    ...

def mmr_fx_adv_get_stats_json(buf: int, cap: int) -> int:
    """Query advanced lighting telemetry counters as JSON."""
    ...

def mmr_fx_adv_init() -> int:
    """Initialize tiered INTZ/R16F/APPROX DoF, heat haze, directional shadow and day-night fog subsystem."""
    ...

def mmr_fx_adv_probe_depth_tier(device: int, msaa_active: int) -> int:
    """Probe active D3D9 device for INTZ / MRT R16F / APPROX depth tier with MSAA fallback."""
    ...

def mmr_fx_adv_remove_heat_emitter(id: int) -> int:
    """Remove an active heat haze emitter by ID."""
    ...

def mmr_fx_adv_remove_point_light(light_id: int) -> int:
    """Remove a dynamic point light by id (id=0 clears all lights)."""
    ...

def mmr_fx_adv_render_d3d9(device: int, dt: float) -> int:
    """Execute StateBlock-guarded advanced lighting passes on the active D3D9 device."""
    ...

def mmr_fx_adv_reset_match() -> None:
    """Clear active heat haze emitters and frame counters on match reset."""
    ...

def mmr_fx_adv_set_config(cfg: int) -> int:
    """Update advanced lighting DoF, heat haze, optional shadow map and day-night configuration."""
    ...

def mmr_fx_adv_set_force_depth_tier(tier: int) -> None:
    """Override depth tier selection (0=auto, 1=INTZ, 2=R16F, 3=APPROX)."""
    ...

def mmr_fx_adv_set_point_light(light: int) -> int:
    """Upsert a 40-byte dynamic world/screen point light for Plan B Mode 2 lighting (max 64)."""
    ...

def mmr_fx_adv_shutdown() -> None:
    """Shut down advanced lighting subsystem and release all D3D9 targets and shaders."""
    ...

def mmr_fx_apply_unit_shader_d3d9(device: int, unit: int, time_sec: float) -> int:
    """Apply unit HLSL material shader state to active D3D9 device."""
    ...

def mmr_fx_bind_shader(state: int) -> int:
    """Bind a full 6-channel unit HLSL material state."""
    ...

def mmr_fx_get_param(key: str, out_value: int) -> int:
    """Read a live world post-process tuning parameter."""
    ...

def mmr_fx_get_stats_json(buf: int, cap: int) -> int:
    """Query modern FX telemetry counters as JSON."""
    ...

def mmr_fx_get_v050_config(out_cfg: int) -> int:
    """Read current 68-byte mmr_fx_v050_render_config_t snapshot."""
    ...

def mmr_fx_get_v050_stats_json(buf: int, cap: int) -> int:
    """Query v0.5.0 Plan B sub-pass telemetry JSON (Bloom levels, SSAO, 3D LUT, Distortion, Stage1 variants)."""
    ...

def mmr_fx_init(height: int, height_ctx: int, draw: int, draw_ctx: int) -> int:
    """Initialize terrain decal, combat HUD and post-processing subsystem."""
    ...

def mmr_fx_install_127a() -> int:
    """Install verified 1.27a world-end post-process and terrain-height hooks."""
    ...

def mmr_fx_load_lut_strip_memory(rgba_256x16: int, byte_len: int) -> int:
    """Upload a custom 256x16 RGBA8 2D-strip 3D color-grading LUT (16384 bytes)."""
    ...

def mmr_fx_register_decal_texture_memory(tag: str, bytes_ptr: int, byte_len: int) -> int:
    """Register an encoded PNG/WebP/DDS/TGA decal texture from memory."""
    ...

def mmr_fx_remove_bar(unit: int) -> int:
    """Remove a unit combat bar."""
    ...

def mmr_fx_remove_decal(id: int) -> int:
    """Remove an active decal by identifier."""
    ...

def mmr_fx_remove_shader(unit: int) -> int:
    """Remove unit HLSL material effects."""
    ...

def mmr_fx_reset_match() -> None:
    """Clear all active decals, floating texts, combat bars and unit shader effects."""
    ...

def mmr_fx_restore_unit_shader_d3d9(device: int) -> None:
    """Restore prior D3D9 pixel shader and constants after unit draw."""
    ...

def mmr_fx_set_active_unit_context(unit_id: int) -> None:
    """Bind current unit ID for Plan B Stage 1 fused 6-channel unit material FX."""
    ...

def mmr_fx_set_bar(desc: int) -> int:
    """Upsert a multi-segment HP/delayed-HP/shield/MP combat bar."""
    ...

def mmr_fx_set_decal_style(style: int) -> int:
    """Configure 32-byte next-gen SDF/texture shader style for terrain decals (soft edge, pulse, rotation, HDR glow)."""
    ...

def mmr_fx_set_param(key: str, value: float) -> int:
    """Set a live world post-process tuning parameter."""
    ...

def mmr_fx_set_shader_effect(unit: int, effect: int, intensity: float, duration: float) -> int:
    """Set one unit HLSL material effect channel (hit flash/frost/petrify/dissolve/rim/sheen)."""
    ...

def mmr_fx_set_v050_config(cfg: int) -> int:
    """Apply 68-byte mmr_fx_v050_render_config_t (4-level Dual-Kawase Bloom, SSAO, CAS, 3D LUT, water/terrain2, height fog, distortion)."""
    ...

def mmr_fx_shutdown() -> None:
    """Shut down modern FX subsystem and release all GPU resources."""
    ...

def mmr_fx_step_bars(dt: float, out: int, cap: int) -> int:
    """Advance delayed-HP combat bars and emit normalized bar ratios."""
    ...

def mmr_fx_step_texts(dt: float, out: int, cap: int) -> int:
    """Advance batched floating combat text pool and emit active glyph transforms."""
    ...

def mmr_fx_submit_distortion_quad(x: float, y: float, z: float, radius: float, strength: float, dir_x: float, dir_y: float, flags: int) -> int:
    """Submit a world or screen distortion quad into the single-pass half-res RG Distortion Map."""
    ...

def mmr_http_cancel(req_id: int) -> int:
    """Cancel a pending or in-flight HTTPS request immediately and abort active I/O or retry backoff."""
    ...

def mmr_http_flush(max_wait_ms: int) -> int:
    """Wait up to max_wait_ms (clamped 0..5000) for current-match HTTPS requests to finish; returns remaining pending count."""
    ...

def mmr_http_get_stats_json(buf: int, cap: int) -> int:
    """Query async HTTPS pool telemetry counters as compact JSON."""
    ...

def mmr_http_get_status(req_id: int, out_meta: int) -> int:
    """Query request state (0=not found, 1=pending, 2=completed, 3=cancelled) and fill 48-byte mmr_http_response_meta_t."""
    ...

def mmr_http_init(cfg: int) -> int:
    """Initialize async WinHTTP TLS worker pool with optional 48-byte mmr_http_config_t (NULL uses safe defaults)."""
    ...

def mmr_http_poll_ready(out_req_id: int) -> int:
    """Pop one completed or cancelled HTTPS request ID without blocking the game main thread."""
    ...

def mmr_http_read_response_body(req_id: int, out_buf: int, out_cap: int) -> int:
    """Copy completed HTTPS response body bytes into caller buffer (pass NULL to query exact byte length)."""
    ...

def mmr_http_read_response_headers(req_id: int, out_buf: int, out_cap: int) -> int:
    """Copy completed UTF-8 response headers into caller buffer (pass NULL to query byte length excluding NUL)."""
    ...

def mmr_http_release(req_id: int) -> int:
    """Release completed or cancelled HTTPS request slot and free response buffers."""
    ...

def mmr_http_reset_match() -> None:
    """Cancel match-scoped HTTPS requests, drop pending results, clear host allowlist, and reset rate limiter."""
    ...

def mmr_http_set_allowed_hosts(csv_hosts: str) -> int:
    """Set comma-separated allowed HTTPS hosts (exact or *.domain.com wildcard); NULL or empty clears the allowlist."""
    ...

def mmr_http_set_config(cfg: int) -> int:
    """Update async HTTPS timeouts, retry limits, token-bucket rate limits, payload caps, and localhost security flags."""
    ...

def mmr_http_shutdown() -> None:
    """Cancel in-flight HTTPS requests, join worker threads, and unload WinHTTP cleanly."""
    ...

def mmr_http_submit(method: str, url: str, headers_utf8: str, body: int, body_len: int, timeout_ms: int, flags: int) -> int:
    """Submit a non-blocking HTTPS request (GET/POST/PUT/DELETE/PATCH/HEAD) with custom headers and return positive req_id or negative error."""
    ...

def mmr_inline_hook_get_chained_install_count() -> int:
    """Return count of cooperative chained E9/hotpatch inline hook installations."""
    ...

def mmr_inline_hook_get_non_lifo_bypass_count() -> int:
    """Return count of Non-LIFO inline hook uninstalls switched to atomic bypass relay."""
    ...

def mmr_inst_bake_vat_from_frames(archetype_id: int, base_pos_norm_uv: int, vert_count: int, indices: int, idx_count: int, baked_frames_xyz: int, frame_count: int, duration_sec: float) -> int:
    """Register a morph-VAT crowd archetype from pre-baked vertex frames (<=120 frames, <=16 MiB)."""
    ...

def mmr_inst_can_short_circuit_native() -> int:
    """Return 1 only when both shadow and picking consumers are closed and short-circuit is allowed."""
    ...

def mmr_inst_clear_short_circuit_sigs() -> None:
    """Clear all registered archetype short-circuit DrawCall signatures."""
    ...

def mmr_inst_clear_short_circuit_zones() -> None:
    """Clear all registered native draw short-circuit zones."""
    ...

def mmr_inst_get_stats_json(buf: int, cap: int) -> int:
    """Query hardware instancing and VAT telemetry counters as JSON."""
    ...

def mmr_inst_init() -> int:
    """Initialize D3D9Ex SM 3.0 hardware instancing and VAT subsystem."""
    ...

def mmr_inst_probe_vtf_support(device: int) -> int:
    """Probe D3D9 device for SM 3.0 A32B32G32R32F Vertex Texture Fetch support."""
    ...

def mmr_inst_register_crowd_archetype(archetype_id: int, desc: int) -> int:
    """Register a skinned crowd archetype mesh and VAT bone matrix table."""
    ...

def mmr_inst_register_short_circuit_sig(sig: int) -> int:
    """Register a 24-byte precise DrawCall vertex/prim signature for safe archetype-level native short-circuiting."""
    ...

def mmr_inst_register_short_circuit_zone(zone_id: int, x: float, y: float, z: float, radius: float) -> int:
    """Register a 3D world zone where native War3 unit draws are short-circuited by VAT instancing."""
    ...

def mmr_inst_register_texture_memory(tag: str, bytes_ptr: int, byte_len: int) -> int:
    """Register a D3DPOOL_DEFAULT texture in the shared instancing material LRU pool."""
    ...

def mmr_inst_render_crowd_d3d9(device: int, view_proj_4x4: int) -> int:
    """Render submitted crowd archetypes via Tier A VAT VTF or Tier B legacy fallback."""
    ...

def mmr_inst_render_projectiles_d3d9(device: int, view_proj_4x4: int) -> int:
    """Render submitted projectiles in a single SetStreamSourceFreq instanced DrawCall."""
    ...

def mmr_inst_reset_match() -> None:
    """Clear submitted projectile and crowd instance buffers on match reset."""
    ...

def mmr_inst_set_archetype_clips(archetype_id: int, clips: int, clip_count: int) -> int:
    """Register multi-clip animation ranges inside a single VAT atlas for a crowd archetype."""
    ...

def mmr_inst_set_archetype_lod_mesh(archetype_id: int, lod_level: int, verts: int, vcount: int, indices: int, icount: int) -> int:
    """Attach a simplified LOD 1..3 mesh to a VAT crowd archetype."""
    ...

def mmr_inst_set_archetype_material(desc: int) -> int:
    """Bind 48-byte PBR-Lite texture/team-mask/lighting material descriptor to a VAT crowd archetype."""
    ...

def mmr_inst_set_cull_lod_config(enable_cull: int, lod1_dist: float, lod2_dist: float, lod3_dist: float, max_cull_dist: float) -> int:
    """Configure render-thread frustum culling and 4-tier distance LOD thresholds for VAT crowds."""
    ...

def mmr_inst_set_force_legacy_fallback(enabled: int) -> None:
    """Force Tier B legacy shared-pose constant-table fallback mode (<=16 buckets)."""
    ...

def mmr_inst_set_projectile_style(style: int) -> int:
    """Configure 28-byte projectile instancing visual style (texture, Additive/Alpha, billboard, velocity stretch, HDR)."""
    ...

def mmr_inst_set_takeover_policy(policy: int) -> None:
    """Configure native scene takeover safety policy (shadow & picking consumer gate)."""
    ...

def mmr_inst_shutdown() -> None:
    """Shut down D3D9 hardware instancing subsystem and release GPU resources."""
    ...

def mmr_inst_submit_crowd(archetype_id: int, instances: int, count: int) -> int:
    """Submit up to 4096 crowd instances for a registered archetype."""
    ...

def mmr_inst_submit_crowd_raw32(archetype_id: int, pod32_ptr: int, count: int) -> int:
    """Submit up to 16384 pre-packed 32-byte POD crowd instances directly to VAT instancing."""
    ...

def mmr_inst_submit_projectiles(items: int, count: int) -> int:
    """Submit up to 2048 hardware-instanced projectiles/particles for batch draw."""
    ...

def mmr_inst_trim_memory(pressure_level: int) -> int:
    """Evict idle zero-instance VAT crowd archetypes under VA pressure."""
    ...

def mmr_inst_unregister_crowd_archetype(archetype_id: int) -> int:
    """Unregister a crowd archetype and release its GPU mesh/VAT resources."""
    ...

def mmr_inst_unregister_texture(tex_id: int) -> int:
    """Unregister a texture from the instancing material pool."""
    ...

def mmr_japi_get_host_policy() -> int:
    """Return active host sovereignty policy (0=dominant, 1=standalone, 2=defer)."""
    ...

def mmr_japi_is_defer_effective() -> int:
    """Return 1 only when explicit conservative host defer policy (mode 2) is active; 0 in default MMR-dominant mode."""
    ...

def mmr_japi_set_host_policy(mode: int) -> int:
    """Set host sovereignty policy (0=MMR dominant default, 1=force standalone, 2=conservative defer); 0 ok, -1 invalid."""
    ...

def mmr_japi_should_defer_to_host(func_name: str) -> int:
    """Return 1 when an API should defer to the host platform under mode 2."""
    ...

def mmr_japi_snapshot_collect_units(handles: int, count: int, out_buf: int, out_cap: int) -> int:
    """Batch zero-copy read of War3 1.27a CUnit state into 32-byte mmr_unit_snapshot_pod_t array."""
    ...

def mmr_japi_snapshot_collect_units_ex(handles: int, count: int, out_buf: int, out_cap: int, out_valid_count: int) -> int:
    """Extended batch 32-byte CUnit snapshot collector additionally reporting valid unit count."""
    ...

def mmr_japi_snapshot_is_live_mode() -> int:
    """Return 1 when verified live War3 1.27a CUnit memory snapshot mode is active, 0 otherwise."""
    ...

def mmr_japi_snapshot_set_mock_reader(reader: int, user_data: int) -> None:
    """Register or clear offline CUnit snapshot mock reader callback (ignored when live 1.27a memory is active)."""
    ...

def mmr_japi_sync_get_stats_json(buf: int, cap: int) -> int:
    """Query native 0x6B sync TX/RX/CRC/queue telemetry counters as JSON."""
    ...

def mmr_japi_sync_rx_packet_raw(sender_slot: int, cache_name: str, mission_key: str, key: str, val: int) -> int:
    """Feed raw 0x6B wire fields directly into the C reassembler path (offline/self-test injection)."""
    ...

def mmr_japi_sync_send_bytes(key: str, data: int, byte_len: int, priority: int) -> int:
    """Queue a NUL-safe raw binary payload (up to 65535B) for native 0x6B sync broadcast."""
    ...

def mmr_japi_sync_set_rx_callback(cb: int, user_data: int) -> None:
    """Register or clear direct zero-copy binary RX callback invoked on 0x6B reassembly completion."""
    ...

def mmr_japi_sync_tick_flush() -> int:
    """Drain queued 0x6B priority TX chunks under <=512B wire-byte tick budget and dual token buckets."""
    ...

def mmr_mdx_bake_multi_clip_bone_vat(model: int, clip_indices: int, clip_count: int, frames_per_clip: int, out_mat3x4_frames: int, max_floats: int, out_bone_count: int, out_total_frames: int) -> int:
    """Bake multiple skeletal animation clips into a contiguous row-major 3x4 bone matrix VAT buffer."""
    ...

def mmr_mdx_cull_and_lod_batch(frustum_planes: int, camera_xyz: int, lod_dist_sq: int, max_cull_dist_sq: float, aabbs_6f: int, count: int, out_lod_tier: int) -> int:
    """4-wide SSE2 batch frustum culling and exact double squared-distance LOD tiering."""
    ...

def mmr_mdx_destroy(model: int) -> None:
    """Destroy a model handle returned by mmr_mdx_parse_memory."""
    ...

def mmr_mdx_eval_lod_q16_batch(cam_x_q16: int, cam_y_q16: int, cam_z_q16: int, thresholds_sq_q16: int, max_cull_dist_sq_q16: int, positions_xyz_q16: int, count: int, out_lod_tier: int) -> int:
    """Pure-integer Q16.16 4-wide SSE2 deterministic distance-squared LOD tiering."""
    ...

def mmr_mdx_eval_pose_blend(model: int, seq_a: int, time_a_ms: float, seq_b: int, time_b_ms: float, blend_alpha: float, out_mat4x4: int, max_bones: int) -> int:
    """Evaluate shortest-arc SLERP dual-clip bone pose cross-fade with zero per-frame heap alloc."""
    ...

def mmr_mdx_eval_skinned_mesh_blend(model: int, mesh_index: int, seq_a: int, time_a_ms: float, seq_b: int, time_b_ms: float, blend_alpha: float, out_xyz_3f: int, max_verts: int) -> int:
    """Evaluate skinned vertex positions for a dual-clip blended skeletal pose."""
    ...

def mmr_mdx_get_material_textures(model: int, material_index: int, out_diffuse_tex: int, out_normal_tex: int, out_emissive_tex: int, out_base_color: int) -> int:
    """Query diffuse, normal and emissive texture indices plus base color factor for a model material."""
    ...

def mmr_mdx_get_merged_mesh_geometry(model: int, out_pos_norm_uv: int, max_verts: int, out_vert_count: int, out_indices: int, max_indices: int, out_index_count: int, out_primary_tex_index: int) -> int:
    """Merge all model submeshes into a single interleaved vertex/index stream."""
    ...

def mmr_mdx_get_mesh_geometry(model: int, mesh_index: int, out_pos_norm_uv: int, max_verts: int, out_vert_count: int, out_indices: int, max_indices: int, out_index_count: int) -> int:
    """Extract read-only interleaved static mesh vertices (8 floats/vert) and uint32 triangle indices."""
    ...

def mmr_mdx_parse_memory(data: int, byte_len: int, out_model: int) -> int:
    """Parse a .glb or .mdx model from memory with bounded anti-DoS budget."""
    ...

def mmr_py_host_create_ro_buffer_view(buf_name: str, ptr: int, byte_size: int, elem_size: int, elem_count: int, fmt_code: str) -> int:
    """Register a generation-tagged read-only zero-copy SoA memoryview buffer handle for Python."""
    ...

def mmr_py_host_get_mem_stats_json(buf: int, cap: int) -> int:
    """Query CPython 3.14 high-2GB arena allocator and trim telemetry as JSON."""
    ...

def mmr_py_host_trim_memory(pressure_level: int) -> int:
    """Queue a simulation-safepoint Python GC & cache trim request for pressure_level (0..3)."""
    ...

def mmr_re_animator_set_bool() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_animator_set_controller_json() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_animator_set_float() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_animator_trigger() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_camera_create() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_camera_set_desc() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_camera_set_target_rt() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_destroy_handle() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_exec_json() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_feature_create() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_feature_set_desc() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_feature_set_enabled() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_get_abi_version() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_get_c_api_table() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_get_stats_json() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_go_bind_war3_unit() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_go_create() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_go_set_active() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_go_set_layer() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_init_headless() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_is_ready() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_light_remove() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_light_set() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_load_scene_json() -> int:
    """MMR U3D-Core Render Engine U4 VFX/TerrainLayer/SceneLoader C-ABI."""
    ...

def mmr_re_material_clone() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_material_create() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_material_set_float() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_material_set_keyword() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_material_set_shader() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_material_set_state() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_material_set_texture() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_material_set_vec4() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_mesh_create_raw() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_mesh_find_primitive() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_mesh_load_glb() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_mpb_clear() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_mpb_create() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_mpb_set_float() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_mpb_set_texture() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_mpb_set_vec4() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_particle_clear() -> int:
    """MMR U3D-Core Render Engine U4 VFX/TerrainLayer/SceneLoader C-ABI."""
    ...

def mmr_re_particle_emit() -> int:
    """MMR U3D-Core Render Engine U4 VFX/TerrainLayer/SceneLoader C-ABI."""
    ...

def mmr_re_particle_set_json() -> int:
    """MMR U3D-Core Render Engine U4 VFX/TerrainLayer/SceneLoader C-ABI."""
    ...

def mmr_re_renderer_set_flags() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_renderer_set_material() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_renderer_set_mesh() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_renderer_set_mpb() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_rt_create() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_rt_get_texture() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_rt_get_ui_tex_id() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_shader_create_from_file() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_shader_create_from_mmrs() -> int:
    """MMR U3D-Core Render Engine U2.5 AOT MMRS02 C-ABI."""
    ...

def mmr_re_shader_create_from_source() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_shader_find_builtin() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_shader_get_last_error() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_shader_get_reflection_json() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_shader_reload() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_shader_reload_mmrs() -> int:
    """MMR U3D-Core Render Engine U2.5 AOT MMRS02 C-ABI."""
    ...

def mmr_re_shutdown_headless() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_submit_batch() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_terrain_set_layer_json() -> int:
    """MMR U3D-Core Render Engine U4 VFX/TerrainLayer/SceneLoader C-ABI."""
    ...

def mmr_re_texture_create_rgba() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_texture_load() -> int:
    """MMR U3D-Core Render Engine U1 C-ABI."""
    ...

def mmr_re_trail_clear() -> int:
    """MMR U3D-Core Render Engine U4 VFX/TerrainLayer/SceneLoader C-ABI."""
    ...

def mmr_re_trail_set_json() -> int:
    """MMR U3D-Core Render Engine U4 VFX/TerrainLayer/SceneLoader C-ABI."""
    ...

def mmr_re_transform_get_world() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_transform_set() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_transform_set_parent() -> int:
    """MMR U3D-Core Render Engine U2 C-ABI."""
    ...

def mmr_re_unload_scene() -> int:
    """MMR U3D-Core Render Engine U4 VFX/TerrainLayer/SceneLoader C-ABI."""
    ...

def mmr_re_volume_create() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_volume_get_resolved_json() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_volume_set_bounds() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_re_volume_set_profile_json() -> int:
    """MMR U3D-Core Render Engine U3 Volume/RenderFeature/Camera/RT C-ABI."""
    ...

def mmr_skin_chunk_free(result: int) -> None:
    """Free a mesh chunking result allocated by mmr_skin_chunk_mesh."""
    ...

def mmr_skin_chunk_mesh(verts: int, vcount: int, indices: int, icount: int, max_bones_per_chunk: int, out_result: int) -> int:
    """Partition a skinned mesh into <=72-bone hardware skinning chunks."""
    ...

def mmr_spatial_bulk_sync_units(units: int, count: int) -> int:
    """Transactionally replace unit positions from a flat array and rebuild the spatial grid."""
    ...

def mmr_spatial_destroy_projectile(id: int) -> int:
    """Destroy an active zero-Handle projectile by ID."""
    ...

def mmr_spatial_export_render_instances(out_instances: int, max_instances: int) -> int:
    """Copy strictly read-only render instance snapshot (never mutates simulation)."""
    ...

def mmr_spatial_export_render_instances_32b(out_pod32: int, max_count: int, archetype_filter: int) -> int:
    """Zero-copy 32-byte POD pack of active units (0xFFFFFFFF=ALL, unaligned-safe, wait-free vs sim)."""
    ...

def mmr_spatial_export_render_instances_32b_interp(out_pod32: int, max_count: int, archetype_filter: int, alpha: float) -> int:
    """Wait-free unaligned-safe 32-byte POD interpolated render export with archetype filter and teleport snap."""
    ...

def mmr_spatial_export_render_instances_interp(out_instances: int, max_instances: int, alpha: float) -> int:
    """Wait-free read-only logic-render interpolated snapshot export with shortest-arc yaw and teleport anti-streaking."""
    ...

def mmr_spatial_get_api_table() -> int:
    """Return versioned C function pointer table for Cython PyCapsule zero-ctypes calls."""
    ...

def mmr_spatial_get_hit_event_buffer(out_ptr: int, out_stride: int, out_capacity: int) -> int:
    """Expose persistent flat hit-event POD buffer for zero-copy Python memoryview."""
    ...

def mmr_spatial_get_perf_stats(out_stats: int) -> int:
    """Query 96-byte spatial v2 performance and determinism telemetry struct."""
    ...

def mmr_spatial_get_perf_stats_json(buf: int, cap: int) -> int:
    """Query spatial v2 throughput, SIMD state and 64-bit state hash as JSON."""
    ...

def mmr_spatial_get_projectile_buffer(out_ptr: int, out_stride: int, out_capacity: int) -> int:
    """Expose persistent flat projectile POD buffer for zero-copy Python memoryview."""
    ...

def mmr_spatial_get_render_instance_buffer(out_ptr: int, out_count: int, out_stride: int) -> int:
    """Expose zero-copy read-only render instance mailbox buffer."""
    ...

def mmr_spatial_get_simd_mode() -> int:
    """Return 1 when SSE2 batch path is active."""
    ...

def mmr_spatial_get_stats_json(buf: int, cap: int) -> int:
    """Query spatial engine telemetry and sync checksum as JSON."""
    ...

def mmr_spatial_get_sync_checksum() -> int:
    """Return deterministic 64-bit FNV-1a spatial sync checksum (low 32 bits in JASS)."""
    ...

def mmr_spatial_get_unit_buffer(out_ptr: int, out_stride: int, out_capacity: int) -> int:
    """Expose persistent flat unit POD buffer for zero-copy Python memoryview."""
    ...

def mmr_spatial_init(cfg: int) -> int:
    """Initialize deterministic 2D spatial grid and zero-Handle projectile engine."""
    ...

def mmr_spatial_mark_unit_teleport(entity_id: int) -> int:
    """Mark a spatial entity as teleported so next logic-render interpolation snaps cleanly without streaking."""
    ...

def mmr_spatial_pick_nearest_local(x: float, y: float, out_handle: int) -> int:
    """Local read-only nearest unit pick that never mutates sync state."""
    ...

def mmr_spatial_query_circle_sync(x: float, y: float, radius: float, out_handles: int, cap: int) -> int:
    """Deterministic sync circle query returning ascending HandleID list."""
    ...

def mmr_spatial_query_cone(cx_q16: int, cy_q16: int, radius_q16: int, yaw_q16: int, half_angle_q16: int, team_mask: int, exclude_entity: int, filter_flags: int, out_hits: int, max_hits: int) -> int:
    """Deterministic Q16.16/int64 circular sector (cone) query sorted by (dist_sq_q16, entity_id)."""
    ...

def mmr_spatial_query_cone_sync(x: float, y: float, radius: float, angle: float, arc: float, out_handles: int, cap: int) -> int:
    """Deterministic sync cone query returning ascending HandleID list."""
    ...

def mmr_spatial_query_local_readonly(x: float, y: float, radius: float, out_handles: int, cap: int) -> int:
    """Local read-only circle query for UI/hover that never mutates sync state."""
    ...

def mmr_spatial_query_obb(cx_q16: int, cy_q16: int, half_len_q16: int, half_wid_q16: int, yaw_q16: int, team_mask: int, exclude_entity: int, filter_flags: int, out_hits: int, max_hits: int) -> int:
    """Deterministic Q16.16/int64 rotated rectangle (OBB) query sorted by (dist_sq_q16, entity_id)."""
    ...

def mmr_spatial_query_radius_batch(queries: int, query_count: int, out_hits: int, max_total_hits: int) -> int:
    """Deterministic batch AoE radius queries emitting (query_idx, entity_id, dist_sq_q16)."""
    ...

def mmr_spatial_query_rect_sync(x0: float, y0: float, x1: float, y1: float, out_handles: int, cap: int) -> int:
    """Deterministic sync AABB query returning ascending HandleID list."""
    ...

def mmr_spatial_rebuild_grid() -> None:
    """Rebuild the uniform 2D spatial grid explicitly."""
    ...

def mmr_spatial_remove_unit(handle_id: int) -> int:
    """Remove a unit from the spatial index by HandleID."""
    ...

def mmr_spatial_reset_match() -> None:
    """Clear all spatial units, projectiles, hit rings and sync checksum on match reset."""
    ...

def mmr_spatial_set_simd_mode(enable: int) -> int:
    """Enable or disable SSE2 batch path (bit-exact with scalar path)."""
    ...

def mmr_spatial_shutdown() -> None:
    """Shut down spatial and projectile engine."""
    ...

def mmr_spatial_spawn_projectile(proj: int) -> int:
    """Spawn a zero-Handle projectile into the C simulation pool."""
    ...

def mmr_spatial_step_projectiles(dt: float, out_hits: int, max_hits: int) -> int:
    """Step all projectiles deterministically and emit sorted collision events."""
    ...

def mmr_spatial_step_projectiles_batch(projs: int, proj_count: int, dt_q16: int, out_hits: int, max_hits: int, out_state_hash: int) -> int:
    """Deterministic batch projectile/homing step with grid collision; returns hit count."""
    ...

def mmr_spatial_step_projectiles_ccd(projs: int, proj_count: int, dt_q16: int, out_hits: int, max_hits: int, out_state_hash: int) -> int:
    """Deterministic Q16.16 swept-capsule CCD projectile step sorted by (t_hit_q16, entity_id, proj_idx) with zero tunneling."""
    ...

def mmr_spatial_step_units_kinematics_batch(units: int, count: int, params: int, out_state_hash: int) -> int:
    """Deterministic Q16.16 batch unit movement, separation and bounds clamp; returns processed count."""
    ...

def mmr_spatial_sweep_move(mover_entity_id: int, start_x_q16: int, start_y_q16: int, dx_q16: int, dy_q16: int, radius_q16: int, unit_team_mask: int, sweep_flags: int, obstacles: int, obstacle_count: int, terrain_cb: int, terrain_user_data: int, out_result: int) -> int:
    """Deterministic Q16.16 swept-circle movement against obstacles, units, bounds and optional terrain blocker."""
    ...

def mmr_spatial_upsert_unit(unit: int) -> int:
    """Insert or update a unit in the deterministic spatial index."""
    ...

def mmr_sync_assert_sim_thread(op_name: str) -> int:
    """Return 1 on simulation thread; 0 and record RENDER_THREAD_MUTATION when called during render phase."""
    ...

def mmr_sync_beacon_decode(in_buf: int, in_len: int, out_beacon: int) -> int:
    """Decode an exact 16-byte little-endian sync checkpoint beacon into mmr_sync_beacon_t (returns 1 on success)."""
    ...

def mmr_sync_beacon_encode(beacon: int, out_buf: int, out_cap: int) -> int:
    """Encode a 16-byte deterministic sync checkpoint beacon into little-endian wire bytes (returns 16 on success)."""
    ...

def mmr_sync_diag_begin_frame(tick: int, rng_seed: int) -> int:
    """Start recording a deterministic tick frame with initial RNG seed."""
    ...

def mmr_sync_diag_compare_peer_frame(tick: int, peer_combined_hash64: int) -> int:
    """Compare buffered tick combined hash against peer digest (1=match, 0=desync latched, -1=evicted)."""
    ...

def mmr_sync_diag_compare_peer_frame_ex(tick: int, peer_combined_hash64: int, peer_rng_hash64: int, peer_rng_calls: int) -> int:
    """Compare peer frame digest and classify RNG_DIVERGENCE vs HASH_MISMATCH."""
    ...

def mmr_sync_diag_end_frame(game_checksum32: int, spatial_checksum64: int) -> int:
    """Finalize the active frame, store in the 256-frame ring and return combined FNV-1a 64-bit hash."""
    ...

def mmr_sync_diag_export_snapshot_json(buf: int, cap: int, last_n_frames: int) -> int:
    """Export last N buffered frames and events as JSON for Studio Desync Diff Diagnoser (-1 if cap too small)."""
    ...

def mmr_sync_diag_get_divergence_info(out_info: int, struct_size: int) -> int:
    """Query 64-byte latched multi-slot beacon divergence summary with struct_size ABI handshake."""
    ...

def mmr_sync_diag_get_divergence_json(buf: int, cap: int) -> int:
    """Export latched multi-slot beacon divergence and frozen diagnostic ring report as compact JSON."""
    ...

def mmr_sync_diag_get_local_slot() -> int:
    """Return configured local player slot index (0..11) for desync beacon sentinel."""
    ...

def mmr_sync_diag_get_stats(out_stats: int) -> None:
    """Query sync diagnostic frame count, total events and first diverged tick."""
    ...

def mmr_sync_diag_get_stats_ex(out_stats: int, struct_size: int) -> int:
    """Query 56-byte extended sync diagnostics (fpu_drift_count, render_mutation_violations, root cause)."""
    ...

def mmr_sync_diag_get_stats_json(buf: int, cap: int) -> int:
    """Query sync diagnostic telemetry counters as JSON."""
    ...

def mmr_sync_diag_ingest_peer_beacon(sender_slot: int, buf16: int, byte_len: int) -> int:
    """Ingest a peer 16-byte checkpoint beacon and detect out-of-order frame divergence (2=matched, 1=stored, 0=diverged, -1=err)."""
    ...

def mmr_sync_diag_init() -> int:
    """Initialize 256-frame multiplayer desync diagnostic ring buffer."""
    ...

def mmr_sync_diag_is_enabled() -> int:
    """Return 1 when multiplayer desync recording is enabled."""
    ...

def mmr_sync_diag_record_event(tag: str, arg0: int, arg1: int, arg2: int) -> int:
    """Record one sanitized sync event (up to 32 per frame) into the active frame."""
    ...

def mmr_sync_diag_record_local_beacon(frame_idx: int, state_hash: int, rng_lo: int, entity_count: int, flags: int) -> int:
    """Record local player checkpoint beacon into 12-slot x 16-frame sentinel (2=matched, 1=stored, 0=diverged, -1=err)."""
    ...

def mmr_sync_diag_record_rng(rng_value: int) -> int:
    """Fold one sampled random value into the current frame FNV-1a 64-bit RNG stream hash."""
    ...

def mmr_sync_diag_reset_match() -> None:
    """Clear buffered sync frames, events and divergence latches on match reset."""
    ...

def mmr_sync_diag_root_cause_name(cause_code: int) -> str:
    """Return canonical root-cause identifier (NONE/FPU_CW_DRIFT/RENDER_THREAD_MUTATION/HASH_MISMATCH/RNG_DIVERGENCE)."""
    ...

def mmr_sync_diag_set_enabled(enabled: int) -> None:
    """Enable or disable per-frame desync diagnostic recording (zero-impact when disabled)."""
    ...

def mmr_sync_diag_set_local_slot(local_slot: int) -> int:
    """Configure local player slot index (0..11) for multi-slot desync beacon sentinel."""
    ...

def mmr_sync_diag_shutdown() -> None:
    """Shut down multiplayer desync diagnostic subsystem."""
    ...

def mmr_sync_enter_det_tick(out_prev: int) -> int:
    """Lock x87 53-bit RN-even and canonical MXCSR for a deterministic tick; records drift."""
    ...

def mmr_sync_is_render_thread_phase() -> int:
    """Return 1 when the current thread is inside render phase."""
    ...

def mmr_sync_leave_det_tick(prev: int) -> None:
    """Restore caller x87/MXCSR state saved by mmr_sync_enter_det_tick."""
    ...

def mmr_sync_set_render_thread_phase(in_render: int) -> None:
    """Enter/leave render phase on the current thread (nesting-aware TLS)."""
    ...

def mmr_va_guard_alloc_high(size: int) -> int:
    """Allocate VirtualAlloc memory preferring high 2GB (MEM_TOP_DOWN) when LAA is active."""
    ...

def mmr_va_guard_free_high(ptr: int) -> None:
    """Free a block previously allocated by mmr_va_guard_alloc_high."""
    ...

def mmr_va_guard_get_level() -> int:
    """Return current VA pressure level (0=NORMAL, 1=WARN, 2=HIGH, 3=CRITICAL)."""
    ...

def mmr_va_guard_get_stats_json(buf: int, cap: int) -> int:
    """Query VA-Guard LAA status, low-2GB free block, pressure level and trim telemetry as JSON."""
    ...

def mmr_va_guard_init() -> int:
    """Initialize 32-bit LAA virtual-address pressure monitor and trim callback bus."""
    ...

def mmr_va_guard_is_laa() -> int:
    """Return 1 when process has 4GB Large-Address-Aware (>2GB) virtual address space."""
    ...

def mmr_va_guard_register_trim_cb(name: str, cb: int, ctx: int) -> int:
    """Register a named memory-pressure trim callback."""
    ...

def mmr_va_guard_reset_match() -> None:
    """Reset match-scoped VA pressure state back to L0 NORMAL."""
    ...

def mmr_va_guard_shutdown() -> None:
    """Shut down VA-Guard pressure monitor and drain active trim callbacks."""
    ...

def mmr_va_guard_tick_fast() -> int:
    """1Hz lock-free throttled VA pressure sample & hysteresis trim dispatcher."""
    ...

def mmr_va_guard_unregister_trim_cb(name: str) -> int:
    """Unregister a named memory-pressure trim callback."""
    ...

def mmr_va_vault_free(vault_handle: int) -> int:
    """Release a VaVault cold blob handle."""
    ...

def mmr_va_vault_get_size(vault_handle: int) -> int:
    """Query byte size of a VaVault generation-tagged handle (0 if invalid/freed)."""
    ...

def mmr_va_vault_get_stats_json(buf: int, cap: int) -> int:
    """Query Wait-Free VaVault pagefile commitment and mapped-view telemetry JSON."""
    ...

def mmr_va_vault_put(data: int, byte_size: int, lifetime: int) -> int:
    """Spill cold non-sensitive visual data into anonymous pagefile VaVault with 0 bytes resident VA."""
    ...

def mmr_va_vault_read(vault_handle: int, rel_offset: int, dst: int, byte_len: int) -> int:
    """Read cold payload from VaVault via transient 64 KiB-aligned sliding mapping window."""
    ...

def mmr_va_vault_trim_memory(pressure_level: int) -> int:
    """Apply VA-Guard pressure level (0..3) to VaVault sliding window and reclaim empty chunks."""
    ...

def mmr_vfx_beam_set_bezier(beam_id: int, ctrl_x: float, ctrl_y: float, ctrl_z: float, taper_end: float, ghost_fade_sec: float) -> int:
    """Configure quadratic Bezier curve, taper and crossfade ghost duration on an active 3D beam."""
    ...

def mmr_vfx_beam_update_endpoints(beam_id: int, sx: float, sy: float, sz: float, ex: float, ey: float, ez: float) -> int:
    """Update start and end world positions of an active 3D beam or lightning bolt."""
    ...

def mmr_vfx_clear_all() -> None:
    """Clear all active VFX particles, emitters, ribbons, beams and asset instances."""
    ...

def mmr_vfx_emitter_burst(emitter_id: int, count: int) -> int:
    """Trigger an immediate particle burst on an active VFX emitter."""
    ...

def mmr_vfx_emitter_set_ext(ext: int) -> int:
    """Attach 116-byte v2 extension (render mode, shape, Curl Noise, terrain bounce, dissolve, distortion, auto-light, sub-emitter) to an emitter."""
    ...

def mmr_vfx_emitter_set_transform(emitter_id: int, x: float, y: float, z: float, yaw: float) -> int:
    """Update an active VFX emitter world position and yaw orientation."""
    ...

def mmr_vfx_get_stats_json(buf: int, cap: int) -> int:
    """Query Wait-Free VFX active particle/ribbon/beam/asset counts and step latency JSON."""
    ...

def mmr_vfx_load_asset_memory(tag: str, bytes_ptr: int, byte_len: int) -> int:
    """Load a composite .mmrfx JSON or Effekseer .efk/.efkefc VFX asset from memory (<=4 MiB)."""
    ...

def mmr_vfx_register_texture_memory(tag: str, bytes_ptr: int, byte_len: int) -> int:
    """Decode and register a custom VFX texture (PNG/WebP/DDS/TGA) from memory."""
    ...

def mmr_vfx_ribbon_create(desc: int) -> int:
    """Create a 3D blade-arc Catmull-Rom or projectile camera-facing ribbon trail (52-byte desc)."""
    ...

def mmr_vfx_ribbon_destroy(ribbon_id: int) -> int:
    """Destroy a 3D ribbon trail handle."""
    ...

def mmr_vfx_ribbon_push_blade(ribbon_id: int, base_x: float, base_y: float, base_z: float, tip_x: float, tip_y: float, tip_z: float) -> int:
    """Append a dual-anchor sword blade base+tip sample to a 3D ribbon arc."""
    ...

def mmr_vfx_ribbon_push_point(ribbon_id: int, x: float, y: float, z: float, width_override: float) -> int:
    """Append a single camera-facing projectile sample point to a 3D ribbon trail."""
    ...

def mmr_vfx_ribbon_push_sample(ribbon_id: int, ax: float, ay: float, az: float, bx: float, by: float, bz: float, width_override: float) -> int:
    """Append a world-space point or dual-anchor blade sample to a 3D ribbon trail."""
    ...

def mmr_vfx_set_auto_light_enabled(enabled: int) -> int:
    """Enable or disable automatic dynamic point light submission from bright VFX."""
    ...

def mmr_vfx_set_distortion_enabled(enabled: int) -> int:
    """Enable or disable screen-space distortion quad submission from VFX."""
    ...

def mmr_vfx_set_terrain_height_enabled(enabled: int) -> int:
    """Enable or disable terrain height collision bounce for VFX particles."""
    ...

def mmr_vfx_spawn_asset(asset_id: int, x: float, y: float, z: float, yaw: float, scale: float) -> int:
    """Spawn a multi-layer composite .mmrfx or .efk VFX instance at a world transform."""
    ...

def mmr_vfx_spawn_beam(desc: int) -> int:
    """Spawn a 3D procedural energy beam or fractal branching lightning bolt (76-byte desc)."""
    ...

def mmr_vfx_spawn_chain_lightning(desc: int) -> int:
    """Spawn a 92-byte multi-hop chain lightning bolt (A->B->C->D) with Bezier bend, ghost fade, impact sparks and auto dynamic lights."""
    ...

def mmr_vfx_spawn_emitter(desc: int) -> int:
    """Spawn a GPU soft-flipbook particle emitter (140-byte mmr_vfx_emitter_desc_t)."""
    ...

def mmr_vfx_spawn_particles(desc: int, count: int) -> int:
    """Directly spawn one-shot burst particles from a 140-byte emitter descriptor."""
    ...

def mmr_vfx_spawn_ring(desc: int) -> int:
    """Spawn a true 3D Ring shockwave/magic-circle geometry instance (96-byte desc)."""
    ...

def mmr_vfx_stop_asset_instance(instance_id: int) -> int:
    """Stop a spawned composite .mmrfx/.efk VFX asset instance by handle."""
    ...

def mmr_vfx_stop_beam(beam_id: int) -> int:
    """Stop an active 3D beam or lightning bolt by handle."""
    ...

def mmr_vfx_stop_emitter(emitter_id: int) -> int:
    """Stop an active particle emitter by handle."""
    ...

def mmr_vfx_stop_ring(ring_id: int) -> int:
    """Stop an active 3D Ring VFX instance by handle."""
    ...

def mmr_vfx_trim_memory(pressure_level: int) -> int:
    """Apply VA-Guard pressure level (0..3) to trim cold VFX textures and assets (<=12 MiB cap)."""
    ...

def mmr_vfx_unload_asset(asset_id: int) -> int:
    """Unload a previously loaded VFX composite asset."""
    ...

def mmr_vfx_unregister_texture(tex_id: int) -> int:
    """Unregister a custom VFX texture by handle."""
    ...

def mmr_w3ui_get_perf_hud_visible() -> int:
    """Return active Render-Only telemetry HUD mode (0/1/2)."""
    ...

def mmr_w3ui_reset_match_state() -> None:
    """Reset per-match ImGui overlay windows and textures without detaching D3D9 hub."""
    ...

def mmr_w3ui_set_perf_hud_hotkey(vk_code: int) -> int:
    """Configure toggle virtual-key for built-in telemetry HUD (default VK_F11=0x7A, 0 disables)."""
    ...

def mmr_w3ui_set_perf_hud_visible(visible: int) -> int:
    """Set built-in Render-Only telemetry HUD visibility mode (0=OFF, 1=COMPACT, 2=FULL)."""
    ...

def mmr_w3ui_trim_memory(pressure_level: int) -> int:
    """Queue render-thread dynamic UI texture LRU budget shrink (64/32/16/8 MiB)."""
    ...

def w3ui_clear_floating_texts() -> None:
    """Clear all active 3D world floating combat texts immediately."""
    ...

def w3ui_clear_textures() -> None:
    """Schedule render-thread release of cached UI textures."""
    ...

def w3ui_clear_world_custom_draw_slot(slot: int) -> None:
    """Clear a custom 3D world draw slot (slot < 0 clears all slots)."""
    ...

def w3ui_clear_world_height_patch() -> None:
    """Clear the uploaded terrain height patch."""
    ...

def w3ui_clear_world_indicator() -> None:
    """Clear all 3D world skill indicator slots."""
    ...

def w3ui_clear_world_indicator_slot(slot: int) -> None:
    """Clear a single 3D world skill indicator slot (0..15)."""
    ...

def w3ui_clear_world_pins() -> None:
    """Clear all active 3D world pins and registered world labels."""
    ...

def w3ui_decode_image_test(path: str, out_w: int, out_h: int) -> int:
    """Decode an image file to test RGBA support and dimensions."""
    ...

def w3ui_get_backend() -> int:
    """Return active overlay graphics backend (1=DX9)."""
    ...

def w3ui_get_perf_stats(out_buf: int, buf_size: int) -> int:
    """Query overlay draw-call and vertex telemetry JSON."""
    ...

def w3ui_has_native_unit_reader() -> int:
    """Return 1 when native 1.27a CUnit reader is attached."""
    ...

def w3ui_init() -> int:
    """Initialize built-in MIT Dear ImGui D3D9 overlay runtime."""
    ...

def w3ui_is_ready() -> int:
    """Return 1 when ImGui overlay is initialized."""
    ...

def w3ui_poll_event(out_buf: int, buf_size: int) -> int:
    """Pop one queued UI action event string."""
    ...

def w3ui_preload_textures(utf8_json_array: str) -> int:
    """Queue a JSON array of UI texture paths for throttled render-thread LRU preloading."""
    ...

def w3ui_register_world_label(label_id: int, utf8_text: str, bg_texture: str, text_col_abgr: int, border_col_abgr: int) -> None:
    """Register or update a Tier-5 world nameplate label style bound by label_id."""
    ...

def w3ui_remove_window(win_id: str) -> int:
    """Remove a UI window by identifier."""
    ...

def w3ui_remove_world_pin(pin_id: int) -> None:
    """Remove a single 3D world pin by pin_id."""
    ...

def w3ui_screen_flash(color_abgr: int, duration: float, mode: int) -> int:
    """Trigger full-screen flash overlay effect."""
    ...

def w3ui_set_blocked_hotkeys(vk_list: int, count: int) -> int:
    """Configure virtual-key hotkey suppression table (-1=14 War3 defaults, 0=clear, >0=custom list)."""
    ...

def w3ui_set_chat_open(is_open: int) -> None:
    """Notify W3UI whether native War3 chat input is open (suspends hotkey blocking and space focus)."""
    ...

def w3ui_set_cursor_json(cursor_json: str) -> int:
    """Update active custom cursor state JSON."""
    ...

def w3ui_set_cursor_pack_json(pack_json: str) -> int:
    """Configure 8-state custom cursor pack JSON."""
    ...

def w3ui_set_floating_text_style(scale_normal: float, scale_crit: float, scale_minor: float, outline_px: float, crit_outline_px: float, gravity: float, rise_speed: float, spread_scale: float, fade_start: float, max_active: int, crowd_threshold: int, crit_glow_u32: int) -> None:
    """Configure global floating combat text typography, outline, ballistic physics and crowding limits."""
    ...

def w3ui_set_font(font_path: str, base_size: float) -> int:
    """Hot-reload overlay font path and base size."""
    ...

def w3ui_set_input_rects(rects_xywh: int, count: int) -> int:
    """Register explicit screen hit rectangles."""
    ...

def w3ui_set_minimap_camera(nx: float, ny: float, nw: float, nh: float) -> None:
    """Update normalized camera viewport box on the minimap."""
    ...

def w3ui_set_space_focus_enabled(enabled: int) -> None:
    """Enable or disable VK_SPACE camera-focus event forwarding (sys:space_focus, default 0 OFF)."""
    ...

def w3ui_set_style_rounding(win_rounding: float, frame_rounding: float) -> None:
    """Set ImGui window and frame corner rounding."""
    ...

def w3ui_set_theme_json(theme_json: str) -> int:
    """Apply declarative UI theme color palette JSON."""
    ...

def w3ui_set_tracked_units(units: int, count: int) -> int:
    """Set tracked unit handle list for native HP/MP bar rendering."""
    ...

def w3ui_set_world_bar_style(hero_w: float, hero_h: float, unit_w: float, unit_h: float, mp_h: float, trail_speed: float, hero_border_abgr: int) -> None:
    """Configure world-space health and mana bar dimensions and colors."""
    ...

def w3ui_set_world_bar_tiers_json(utf8_json: str) -> int:
    """Configure 8-tier world health/mana/shield bar visual skins and phase tick marks from JSON."""
    ...

def w3ui_set_world_click_capture(mode: int) -> None:
    """Configure non-UI world click capture bitmask (0=OFF, 1=LMB, 2=RMB, 3=both)."""
    ...

def w3ui_set_world_custom_bin_slot(slot: int, cmds: int, cmd_count: int, pts: int, pt_count: int, str_blob: int, str_blob_len: int) -> int:
    """Submit flat binary POD (92B cmd + 16B pt3 + UTF-8 blob) custom 3D world primitives into slot 0..15."""
    ...

def w3ui_set_world_custom_draw_slot(slot: int, utf8_json: str) -> int:
    """Submit JSON-encoded custom 3D world primitives into slot 0..15."""
    ...

def w3ui_set_world_height_patch(min_x: float, min_y: float, step: float, cols: int, rows: int, heights: int) -> int:
    """Upload a regular grid terrain height patch for bilinear 3D indicator and custom primitive draping."""
    ...

def w3ui_set_world_indicator(kind: int, ox: float, oy: float, oz: float, tx: float, ty: float, tz: float, radius: float, param: float, color_u32: int) -> None:
    """Configure primary 3D world skill indicator (slot 0)."""
    ...

def w3ui_set_world_indicator_slot(slot: int, kind: int, ox: float, oy: float, oz: float, tx: float, ty: float, tz: float, radius: float, param: float, color_u32: int) -> None:
    """Configure a terrain-hugging 3D world skill indicator in slot 0..15 (circle/ring/line/cone/box)."""
    ...

def w3ui_set_world_pin_style(font_scale: float, pad_x: float, pad_y: float, rounding: float, top_accent_h: float, bg_u32: int, hover_bg_u32: int, hover_border_u32: int, anti_overlap: int, max_overlap_layers: int, default_bg_texture: str) -> None:
    """Configure global 3D world pin typography, hover theme, anti-overlap stacking and default skin."""
    ...

def w3ui_set_world_wheel_capture(enabled: int) -> None:
    """Enable or disable mouse-wheel capture into sys:cam_wheel events (default 0 OFF)."""
    ...

def w3ui_shutdown() -> None:
    """Shut down ImGui overlay and release GPU textures."""
    ...

def w3ui_spawn_floating_text(wx: float, wy: float, wz: float, text: str, color_abgr: int, duration: float, crit: int) -> int:
    """Spawn a world-space floating combat text entry."""
    ...

def w3ui_spawn_floating_text_ex(wx: float, wy: float, wz: float, utf8_text: str, color_u32: int, duration_sec: float, flags: int, scale_override: float, vx: float, vy: float, vz: float, gravity_override: float, glow_u32: int) -> int:
    """Spawn an extended ballistic 3D floating combat text with custom velocity, gravity and crit glow."""
    ...

def w3ui_spawn_ui_particles(x: float, y: float, count: int, color_abgr: int, speed: float, duration: float, style: int) -> int:
    """Spawn 2D UI particle burst."""
    ...

def w3ui_submit_minimap_dots(dots: int, count: int) -> int:
    """Submit normalized minimap marker dots."""
    ...

def w3ui_submit_scene(scene_json: str) -> int:
    """Submit complete declarative UI scene JSON."""
    ...

def w3ui_submit_world_bars(bars: int, count: int) -> int:
    """Submit binary world-space health/mana bar array."""
    ...

def w3ui_trigger_shake(win_id: str, amplitude_px: float, duration: float) -> int:
    """Trigger damped screen shake on a UI window."""
    ...

def w3ui_upsert_window(win_id: str, win_json: str) -> int:
    """Insert or update one declarative UI window."""
    ...

def w3ui_upsert_world_pin(pin_id: int, wx: float, wy: float, wz: float, utf8_text: str, bg_texture: str, text_col_abgr: int, border_col_abgr: int) -> None:
    """Upsert a 3D world pin marker at world coordinates with anti-overlap layout."""
    ...

def w3ui_upsert_world_pin_ex(pin_id: int, wx: float, wy: float, wz: float, utf8_text: str, bg_texture: str, icon_texture: str, action_str: str, text_col_abgr: int, border_col_abgr: int, scale_override: float) -> None:
    """Upsert an extended interactive 3D world pin with icon texture, LMB action string and scale override."""
    ...

def w3ui_wants_mouse() -> int:
    """Return 1 when overlay captures mouse or modal input."""
    ...
