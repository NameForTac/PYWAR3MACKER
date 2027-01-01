---@meta

---@class mmr_engine
---@field SDK_VERSION string
---@field ABI_VERSION integer
---@field CAPABILITIES string[]
local mmr_engine = {}

---@return nil
function mmr_engine.anim_hook_begin_bypass() end

---@return nil
---@param handle_id integer
---@param sprite_ptr integer
function mmr_engine.anim_hook_bind_handle_sprite(handle_id, sprite_ptr) end

---@return nil
function mmr_engine.anim_hook_clear_all() end

---@return nil
function mmr_engine.anim_hook_clear_all_visual_interps() end

---@return integer
---@param unit_handle integer
function mmr_engine.anim_hook_clear_visual_interp(unit_handle) end

---@return nil
function mmr_engine.anim_hook_end_bypass() end

---@return integer
function mmr_engine.anim_hook_get_blocked_count() end

---@return integer
function mmr_engine.anim_hook_get_game_base() end

---@return integer
function mmr_engine.anim_hook_get_interp_applied_count() end

---@return integer
function mmr_engine.anim_hook_get_interp_count() end

---@return integer
function mmr_engine.anim_hook_get_passed_count() end

---@return integer
function mmr_engine.anim_hook_init() end

---@return integer
function mmr_engine.anim_hook_install_127a() end

---@return integer
---@param rva_set_anim_idx integer
---@param rva_set_anim_tag integer
---@param rva_handle_to_unit integer
---@param sprite_offset integer
function mmr_engine.anim_hook_install_rvas(rva_set_anim_idx, rva_set_anim_tag, rva_handle_to_unit, sprite_offset) end

---@return integer
function mmr_engine.anim_hook_is_active() end

---@return integer
function mmr_engine.anim_hook_is_interp_active() end

---@return integer
---@param handle_id integer
function mmr_engine.anim_hook_reset_unit_for_pool(handle_id) end

---@return integer
---@param handle_ids integer
---@param count integer
function mmr_engine.anim_hook_reset_units_for_pool_batch(handle_ids, count) end

---@return integer
---@param handle_id integer
---@param managed integer
function mmr_engine.anim_hook_set_managed_handle(handle_id, managed) end

---@return integer
---@param sprite_ptr integer
---@param managed integer
function mmr_engine.anim_hook_set_managed_sprite(sprite_ptr, managed) end

---@return integer
---@param unit_handle integer
---@param x0 number
---@param y0 number
---@param z0 number
---@param x1 number
---@param y1 number
---@param z1 number
---@param duration_sec number
---@param use_z integer
function mmr_engine.anim_hook_set_visual_interp(unit_handle, x0, y0, z0, x1, y1, z1, duration_sec, use_z) end

---@return integer
---@param items integer
---@param count integer
function mmr_engine.anim_hook_set_visual_interp_batch(items, count) end

---@return nil
function mmr_engine.anim_hook_shutdown() end

---@return integer
---@param pixels integer
---@param width integer
---@param height integer
function mmr_engine.mmr_asset_alpha_bleed_rgba32(pixels, width, height) end

---@return integer
---@param out_result integer
function mmr_engine.mmr_asset_async_poll_ready(out_result) end

---@return nil
---@param result integer
function mmr_engine.mmr_asset_async_release_result(result) end

---@return integer
---@param req integer
function mmr_engine.mmr_asset_async_submit(req) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_asset_get_perf_stats_json(buf, cap) end

---@return integer
function mmr_engine.mmr_asset_get_pressure_level() end

---@return integer
function mmr_engine.mmr_asset_get_simd_tier() end

---@return integer
---@param vendor_id integer
---@param caps_flags integer
---@param src_fmt integer
function mmr_engine.mmr_asset_select_gpu_format(vendor_id, caps_flags, src_fmt) end

---@return integer
---@param pressure_level integer
function mmr_engine.mmr_asset_trim_memory(pressure_level) end

---@return integer
---@param path string
---@param fade_in_ms integer
---@param loop_start_ms integer
---@param loop_end_ms integer
function mmr_engine.mmr_audio_bgm_play(path, fade_in_ms, loop_start_ms, loop_end_ms) end

---@return nil
---@param fade_out_ms integer
function mmr_engine.mmr_audio_bgm_stop(fade_out_ms) end

---@return number
---@param bus integer
function mmr_engine.mmr_audio_get_bus_volume(bus) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_audio_get_diag_json(buf, cap) end

---@return nil
---@param out_stats integer
function mmr_engine.mmr_audio_get_stats(out_stats) end

---@return integer
---@param config integer
function mmr_engine.mmr_audio_init(config) end

---@return integer
---@param bus integer
---@param path string
---@param volume number
---@param pitch_min number
---@param pitch_max number
---@param loop integer
function mmr_engine.mmr_audio_play_2d(bus, path, volume, pitch_min, pitch_max, loop) end

---@return integer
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
function mmr_engine.mmr_audio_play_3d(bus, path, x, y, z, min_dist, max_dist, volume, pitch_min, pitch_max, enable_distance_lpf) end

---@return nil
function mmr_engine.mmr_audio_reset_match() end

---@return integer
---@param rolloff_model integer
---@param rolloff_factor number
---@param pan_spread number
function mmr_engine.mmr_audio_set_3d_config(rolloff_model, rolloff_factor, pan_spread) end

---@return integer
---@param bus integer
---@param cutoff_hz number
function mmr_engine.mmr_audio_set_bus_lowpass(bus, cutoff_hz) end

---@return integer
---@param bus integer
---@param muted integer
function mmr_engine.mmr_audio_set_bus_mute(bus, muted) end

---@return integer
---@param bus integer
---@param volume number
function mmr_engine.mmr_audio_set_bus_volume(bus, volume) end

---@return integer
---@param x number
---@param y number
---@param z number
---@param fx number
---@param fy number
---@param fz number
---@param ux number
---@param uy number
---@param uz number
function mmr_engine.mmr_audio_set_listener(x, y, z, fx, fy, fz, ux, uy, uz) end

---@return integer
---@param voice_id integer
---@param x number
---@param y number
---@param z number
function mmr_engine.mmr_audio_set_voice_position(voice_id, x, y, z) end

---@return nil
function mmr_engine.mmr_audio_shutdown() end

---@return integer
---@param voice_id integer
function mmr_engine.mmr_audio_stop_voice(voice_id) end

---@return integer
---@param pressure_level integer
function mmr_engine.mmr_audio_trim_memory(pressure_level) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_d3d9_get_gpu_profile_json(buf, cap) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_d3d9_get_pipeline_stats_json(buf, cap) end

---@return integer
function mmr_engine.mmr_d3d9_get_takeover_mode() end

---@return integer
---@param out_active integer
---@param out_d3dfmt integer
---@param out_w integer
---@param out_h integer
function mmr_engine.mmr_d3d9_hub_get_depth_capture_stats(out_active, out_d3dfmt, out_w, out_h) end

---@return integer
function mmr_engine.mmr_d3d9_hub_get_evict_managed_count() end

---@return integer
---@param out_timing integer
function mmr_engine.mmr_d3d9_hub_get_gpu_timing(out_timing) end

---@return integer
function mmr_engine.mmr_d3d9_hub_get_render_write_violations() end

---@return integer
function mmr_engine.mmr_d3d9_hub_is_in_render_phase() end

---@return integer
---@param snap integer
---@param instances integer
---@param instance_count integer
function mmr_engine.mmr_d3d9_hub_publish_render_snapshot(snap, instances, instance_count) end

---@return integer
---@param cb integer
---@param user_data integer
function mmr_engine.mmr_d3d9_hub_register_trim_handler(cb, user_data) end

---@return integer
---@param pressure_level integer
function mmr_engine.mmr_d3d9_hub_request_memory_trim(pressure_level) end

---@return nil
function mmr_engine.mmr_d3d9_hub_reset_match() end

---@return integer
---@param enabled integer
function mmr_engine.mmr_d3d9_hub_set_depth_capture_enabled(enabled) end

---@return nil
---@param throttle_ms integer
function mmr_engine.mmr_d3d9_hub_set_trim_throttle_ms(throttle_ms) end

---@return integer
---@param handle integer
function mmr_engine.mmr_d3d9_hub_unregister_trim_handler(handle) end

---@return integer
---@param split_x number
function mmr_engine.mmr_d3d9_set_split_compare(split_x) end

---@return integer
---@param mode integer
function mmr_engine.mmr_d3d9_set_takeover_mode(mode) end

---@return integer
---@param archetype_id integer
---@param glb_bytes integer
---@param glb_len integer
---@param mesh_index integer
---@param seq_index integer
---@param sample_fps number
---@param max_frames integer
function mmr_engine.mmr_engine_bake_glb_vat_archetype(archetype_id, glb_bytes, glb_len, mesh_index, seq_index, sample_fps, max_frames) end

---@return integer
---@param archetype_id integer
---@param glb_bytes integer
---@param glb_size integer
---@param clip_indices integer
---@param clip_count integer
---@param frames_per_clip integer
---@param flags integer
function mmr_engine.mmr_engine_bake_glb_vat_multi_clip(archetype_id, glb_bytes, glb_size, clip_indices, clip_count, frames_per_clip, flags) end

---@return integer
function mmr_engine.mmr_engine_d3d9_get_device() end

---@return integer
function mmr_engine.mmr_engine_d3d9_is_ex() end

---@return integer
---@param event_mask integer
---@param priority integer
---@param cb integer
---@param user_data integer
function mmr_engine.mmr_engine_d3d9_register_observer(event_mask, priority, cb, user_data) end

---@return integer
---@param desc integer
function mmr_engine.mmr_engine_d3d9_register_resource(desc) end

---@return integer
---@param handle integer
function mmr_engine.mmr_engine_d3d9_unregister_observer(handle) end

---@return integer
---@param handle integer
function mmr_engine.mmr_engine_d3d9_unregister_resource(handle) end

---@return integer
function mmr_engine.mmr_engine_get_abi_version() end

---@return string
function mmr_engine.mmr_engine_get_capabilities() end

---@return integer
---@param out_owner_kind integer
---@param out_abi_version integer
---@param out_pid integer
function mmr_engine.mmr_engine_get_owner_info(out_owner_kind, out_abi_version, out_pid) end

---@return string
function mmr_engine.mmr_engine_get_sdk_version() end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_engine_get_telemetry_json(buf, cap) end

---@return integer
function mmr_engine.mmr_engine_init() end

---@return integer
function mmr_engine.mmr_engine_is_initialized() end

---@return integer
function mmr_engine.mmr_engine_japi_api_count() end

---@return number
function mmr_engine.mmr_engine_japi_get_tick_interval() end

---@return integer
---@param func_name string
function mmr_engine.mmr_engine_japi_has_api(func_name) end

---@return integer
function mmr_engine.mmr_engine_japi_install_127a() end

---@return integer
---@param buf integer
---@param size integer
---@param has_level_col integer
function mmr_engine.mmr_engine_japi_slk_load_binary(buf, size, has_level_col) end

---@return integer
---@param sig string
---@param out_info integer
function mmr_engine.mmr_engine_jass_parse_signature(sig, out_info) end

---@return nil
function mmr_engine.mmr_engine_jass_reset_match() end

---@return integer
---@param code_utf8 string
function mmr_engine.mmr_engine_py_exec(code_utf8) end

---@return integer
function mmr_engine.mmr_engine_py_frame_pump() end

---@return integer
function mmr_engine.mmr_engine_py_get_reset_count() end

---@return integer
---@param py_dll_path integer
---@param py_home_dir integer
---@param pump_interval_ms integer
function mmr_engine.mmr_engine_py_init(py_dll_path, py_home_dir, pump_interval_ms) end

---@return integer
function mmr_engine.mmr_engine_py_is_ready() end

---@return integer
---@param tag string
---@param buf integer
---@param size integer
function mmr_engine.mmr_engine_py_mount_mpak(tag, buf, size) end

---@return integer
---@param module_name string
function mmr_engine.mmr_engine_py_run_entry(module_name) end

---@return nil
function mmr_engine.mmr_engine_py_shutdown() end

---@return nil
function mmr_engine.mmr_engine_py_unmount_all_mpaks() end

---@return integer
function mmr_engine.mmr_engine_reset_match_full() end

---@return nil
function mmr_engine.mmr_engine_shutdown() end

---@return integer
function mmr_engine.mmr_env_detect() end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_env_get_compat_json(buf, cap) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_env_get_deep_diag_json(buf, cap) end

---@return integer
function mmr_engine.mmr_env_get_flags() end

---@return integer
---@param desc integer
function mmr_engine.mmr_fx_add_decal(desc) end

---@return integer
---@param desc integer
function mmr_engine.mmr_fx_add_text(desc) end

---@return integer
---@param emitter integer
function mmr_engine.mmr_fx_adv_add_heat_emitter(emitter) end

---@return integer
---@param time_of_day number
---@param out_state integer
function mmr_engine.mmr_fx_adv_eval_day_night(time_of_day, out_state) end

---@return integer
---@param out_cfg integer
function mmr_engine.mmr_fx_adv_get_config(out_cfg) end

---@return nil
---@param out_stats integer
function mmr_engine.mmr_fx_adv_get_stats(out_stats) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_fx_adv_get_stats_json(buf, cap) end

---@return integer
function mmr_engine.mmr_fx_adv_init() end

---@return integer
---@param device integer
---@param msaa_active integer
function mmr_engine.mmr_fx_adv_probe_depth_tier(device, msaa_active) end

---@return integer
---@param id integer
function mmr_engine.mmr_fx_adv_remove_heat_emitter(id) end

---@return integer
---@param light_id integer
function mmr_engine.mmr_fx_adv_remove_point_light(light_id) end

---@return integer
---@param device integer
---@param dt number
function mmr_engine.mmr_fx_adv_render_d3d9(device, dt) end

---@return nil
function mmr_engine.mmr_fx_adv_reset_match() end

---@return integer
---@param cfg integer
function mmr_engine.mmr_fx_adv_set_config(cfg) end

---@return nil
---@param tier integer
function mmr_engine.mmr_fx_adv_set_force_depth_tier(tier) end

---@return integer
---@param light integer
function mmr_engine.mmr_fx_adv_set_point_light(light) end

---@return nil
function mmr_engine.mmr_fx_adv_shutdown() end

---@return integer
---@param device integer
---@param unit integer
---@param time_sec number
function mmr_engine.mmr_fx_apply_unit_shader_d3d9(device, unit, time_sec) end

---@return integer
---@param state integer
function mmr_engine.mmr_fx_bind_shader(state) end

---@return integer
---@param key string
---@param out_value integer
function mmr_engine.mmr_fx_get_param(key, out_value) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_fx_get_stats_json(buf, cap) end

---@return integer
---@param out_cfg integer
function mmr_engine.mmr_fx_get_v050_config(out_cfg) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_fx_get_v050_stats_json(buf, cap) end

---@return integer
---@param height integer
---@param height_ctx integer
---@param draw integer
---@param draw_ctx integer
function mmr_engine.mmr_fx_init(height, height_ctx, draw, draw_ctx) end

---@return integer
function mmr_engine.mmr_fx_install_127a() end

---@return integer
---@param rgba_256x16 integer
---@param byte_len integer
function mmr_engine.mmr_fx_load_lut_strip_memory(rgba_256x16, byte_len) end

---@return integer
---@param tag string
---@param bytes_ptr integer
---@param byte_len integer
function mmr_engine.mmr_fx_register_decal_texture_memory(tag, bytes_ptr, byte_len) end

---@return integer
---@param unit integer
function mmr_engine.mmr_fx_remove_bar(unit) end

---@return integer
---@param id integer
function mmr_engine.mmr_fx_remove_decal(id) end

---@return integer
---@param unit integer
function mmr_engine.mmr_fx_remove_shader(unit) end

---@return nil
function mmr_engine.mmr_fx_reset_match() end

---@return nil
---@param device integer
function mmr_engine.mmr_fx_restore_unit_shader_d3d9(device) end

---@return nil
---@param unit_id integer
function mmr_engine.mmr_fx_set_active_unit_context(unit_id) end

---@return integer
---@param desc integer
function mmr_engine.mmr_fx_set_bar(desc) end

---@return integer
---@param style integer
function mmr_engine.mmr_fx_set_decal_style(style) end

---@return integer
---@param key string
---@param value number
function mmr_engine.mmr_fx_set_param(key, value) end

---@return integer
---@param unit integer
---@param effect integer
---@param intensity number
---@param duration number
function mmr_engine.mmr_fx_set_shader_effect(unit, effect, intensity, duration) end

---@return integer
---@param cfg integer
function mmr_engine.mmr_fx_set_v050_config(cfg) end

---@return nil
function mmr_engine.mmr_fx_shutdown() end

---@return integer
---@param dt number
---@param out integer
---@param cap integer
function mmr_engine.mmr_fx_step_bars(dt, out, cap) end

---@return integer
---@param dt number
---@param out integer
---@param cap integer
function mmr_engine.mmr_fx_step_texts(dt, out, cap) end

---@return integer
---@param x number
---@param y number
---@param z number
---@param radius number
---@param strength number
---@param dir_x number
---@param dir_y number
---@param flags integer
function mmr_engine.mmr_fx_submit_distortion_quad(x, y, z, radius, strength, dir_x, dir_y, flags) end

---@return integer
---@param req_id integer
function mmr_engine.mmr_http_cancel(req_id) end

---@return integer
---@param max_wait_ms integer
function mmr_engine.mmr_http_flush(max_wait_ms) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_http_get_stats_json(buf, cap) end

---@return integer
---@param req_id integer
---@param out_meta integer
function mmr_engine.mmr_http_get_status(req_id, out_meta) end

---@return integer
---@param cfg integer
function mmr_engine.mmr_http_init(cfg) end

---@return integer
---@param out_req_id integer
function mmr_engine.mmr_http_poll_ready(out_req_id) end

---@return integer
---@param req_id integer
---@param out_buf integer
---@param out_cap integer
function mmr_engine.mmr_http_read_response_body(req_id, out_buf, out_cap) end

---@return integer
---@param req_id integer
---@param out_buf integer
---@param out_cap integer
function mmr_engine.mmr_http_read_response_headers(req_id, out_buf, out_cap) end

---@return integer
---@param req_id integer
function mmr_engine.mmr_http_release(req_id) end

---@return nil
function mmr_engine.mmr_http_reset_match() end

---@return integer
---@param csv_hosts string
function mmr_engine.mmr_http_set_allowed_hosts(csv_hosts) end

---@return integer
---@param cfg integer
function mmr_engine.mmr_http_set_config(cfg) end

---@return nil
function mmr_engine.mmr_http_shutdown() end

---@return integer
---@param method string
---@param url string
---@param headers_utf8 string
---@param body integer
---@param body_len integer
---@param timeout_ms integer
---@param flags integer
function mmr_engine.mmr_http_submit(method, url, headers_utf8, body, body_len, timeout_ms, flags) end

---@return integer
function mmr_engine.mmr_inline_hook_get_chained_install_count() end

---@return integer
function mmr_engine.mmr_inline_hook_get_non_lifo_bypass_count() end

---@return integer
---@param archetype_id integer
---@param base_pos_norm_uv integer
---@param vert_count integer
---@param indices integer
---@param idx_count integer
---@param baked_frames_xyz integer
---@param frame_count integer
---@param duration_sec number
function mmr_engine.mmr_inst_bake_vat_from_frames(archetype_id, base_pos_norm_uv, vert_count, indices, idx_count, baked_frames_xyz, frame_count, duration_sec) end

---@return integer
function mmr_engine.mmr_inst_can_short_circuit_native() end

---@return nil
function mmr_engine.mmr_inst_clear_short_circuit_sigs() end

---@return nil
function mmr_engine.mmr_inst_clear_short_circuit_zones() end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_inst_get_stats_json(buf, cap) end

---@return integer
function mmr_engine.mmr_inst_init() end

---@return integer
---@param device integer
function mmr_engine.mmr_inst_probe_vtf_support(device) end

---@return integer
---@param archetype_id integer
---@param desc integer
function mmr_engine.mmr_inst_register_crowd_archetype(archetype_id, desc) end

---@return integer
---@param sig integer
function mmr_engine.mmr_inst_register_short_circuit_sig(sig) end

---@return integer
---@param zone_id integer
---@param x number
---@param y number
---@param z number
---@param radius number
function mmr_engine.mmr_inst_register_short_circuit_zone(zone_id, x, y, z, radius) end

---@return integer
---@param tag string
---@param bytes_ptr integer
---@param byte_len integer
function mmr_engine.mmr_inst_register_texture_memory(tag, bytes_ptr, byte_len) end

---@return integer
---@param device integer
---@param view_proj_4x4 integer
function mmr_engine.mmr_inst_render_crowd_d3d9(device, view_proj_4x4) end

---@return integer
---@param device integer
---@param view_proj_4x4 integer
function mmr_engine.mmr_inst_render_projectiles_d3d9(device, view_proj_4x4) end

---@return nil
function mmr_engine.mmr_inst_reset_match() end

---@return integer
---@param archetype_id integer
---@param clips integer
---@param clip_count integer
function mmr_engine.mmr_inst_set_archetype_clips(archetype_id, clips, clip_count) end

---@return integer
---@param archetype_id integer
---@param lod_level integer
---@param verts integer
---@param vcount integer
---@param indices integer
---@param icount integer
function mmr_engine.mmr_inst_set_archetype_lod_mesh(archetype_id, lod_level, verts, vcount, indices, icount) end

---@return integer
---@param desc integer
function mmr_engine.mmr_inst_set_archetype_material(desc) end

---@return integer
---@param enable_cull integer
---@param lod1_dist number
---@param lod2_dist number
---@param lod3_dist number
---@param max_cull_dist number
function mmr_engine.mmr_inst_set_cull_lod_config(enable_cull, lod1_dist, lod2_dist, lod3_dist, max_cull_dist) end

---@return nil
---@param enabled integer
function mmr_engine.mmr_inst_set_force_legacy_fallback(enabled) end

---@return integer
---@param style integer
function mmr_engine.mmr_inst_set_projectile_style(style) end

---@return nil
---@param policy integer
function mmr_engine.mmr_inst_set_takeover_policy(policy) end

---@return nil
function mmr_engine.mmr_inst_shutdown() end

---@return integer
---@param archetype_id integer
---@param instances integer
---@param count integer
function mmr_engine.mmr_inst_submit_crowd(archetype_id, instances, count) end

---@return integer
---@param archetype_id integer
---@param pod32_ptr integer
---@param count integer
function mmr_engine.mmr_inst_submit_crowd_raw32(archetype_id, pod32_ptr, count) end

---@return integer
---@param items integer
---@param count integer
function mmr_engine.mmr_inst_submit_projectiles(items, count) end

---@return integer
---@param pressure_level integer
function mmr_engine.mmr_inst_trim_memory(pressure_level) end

---@return integer
---@param archetype_id integer
function mmr_engine.mmr_inst_unregister_crowd_archetype(archetype_id) end

---@return integer
---@param tex_id integer
function mmr_engine.mmr_inst_unregister_texture(tex_id) end

---@return integer
function mmr_engine.mmr_japi_get_host_policy() end

---@return integer
function mmr_engine.mmr_japi_is_defer_effective() end

---@return integer
---@param mode integer
function mmr_engine.mmr_japi_set_host_policy(mode) end

---@return integer
---@param func_name string
function mmr_engine.mmr_japi_should_defer_to_host(func_name) end

---@return integer
---@param handles integer
---@param count integer
---@param out_buf integer
---@param out_cap integer
function mmr_engine.mmr_japi_snapshot_collect_units(handles, count, out_buf, out_cap) end

---@return integer
---@param handles integer
---@param count integer
---@param out_buf integer
---@param out_cap integer
---@param out_valid_count integer
function mmr_engine.mmr_japi_snapshot_collect_units_ex(handles, count, out_buf, out_cap, out_valid_count) end

---@return integer
function mmr_engine.mmr_japi_snapshot_is_live_mode() end

---@return nil
---@param reader integer
---@param user_data integer
function mmr_engine.mmr_japi_snapshot_set_mock_reader(reader, user_data) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_japi_sync_get_stats_json(buf, cap) end

---@return integer
---@param sender_slot integer
---@param cache_name string
---@param mission_key string
---@param key string
---@param val integer
function mmr_engine.mmr_japi_sync_rx_packet_raw(sender_slot, cache_name, mission_key, key, val) end

---@return integer
---@param key string
---@param data integer
---@param byte_len integer
---@param priority integer
function mmr_engine.mmr_japi_sync_send_bytes(key, data, byte_len, priority) end

---@return nil
---@param cb integer
---@param user_data integer
function mmr_engine.mmr_japi_sync_set_rx_callback(cb, user_data) end

---@return integer
function mmr_engine.mmr_japi_sync_tick_flush() end

---@return integer
---@param model integer
---@param clip_indices integer
---@param clip_count integer
---@param frames_per_clip integer
---@param out_mat3x4_frames integer
---@param max_floats integer
---@param out_bone_count integer
---@param out_total_frames integer
function mmr_engine.mmr_mdx_bake_multi_clip_bone_vat(model, clip_indices, clip_count, frames_per_clip, out_mat3x4_frames, max_floats, out_bone_count, out_total_frames) end

---@return integer
---@param frustum_planes integer
---@param camera_xyz integer
---@param lod_dist_sq integer
---@param max_cull_dist_sq number
---@param aabbs_6f integer
---@param count integer
---@param out_lod_tier integer
function mmr_engine.mmr_mdx_cull_and_lod_batch(frustum_planes, camera_xyz, lod_dist_sq, max_cull_dist_sq, aabbs_6f, count, out_lod_tier) end

---@return nil
---@param model integer
function mmr_engine.mmr_mdx_destroy(model) end

---@return integer
---@param cam_x_q16 integer
---@param cam_y_q16 integer
---@param cam_z_q16 integer
---@param thresholds_sq_q16 integer
---@param max_cull_dist_sq_q16 integer
---@param positions_xyz_q16 integer
---@param count integer
---@param out_lod_tier integer
function mmr_engine.mmr_mdx_eval_lod_q16_batch(cam_x_q16, cam_y_q16, cam_z_q16, thresholds_sq_q16, max_cull_dist_sq_q16, positions_xyz_q16, count, out_lod_tier) end

---@return integer
---@param model integer
---@param seq_a integer
---@param time_a_ms number
---@param seq_b integer
---@param time_b_ms number
---@param blend_alpha number
---@param out_mat4x4 integer
---@param max_bones integer
function mmr_engine.mmr_mdx_eval_pose_blend(model, seq_a, time_a_ms, seq_b, time_b_ms, blend_alpha, out_mat4x4, max_bones) end

---@return integer
---@param model integer
---@param mesh_index integer
---@param seq_a integer
---@param time_a_ms number
---@param seq_b integer
---@param time_b_ms number
---@param blend_alpha number
---@param out_xyz_3f integer
---@param max_verts integer
function mmr_engine.mmr_mdx_eval_skinned_mesh_blend(model, mesh_index, seq_a, time_a_ms, seq_b, time_b_ms, blend_alpha, out_xyz_3f, max_verts) end

---@return integer
---@param model integer
---@param material_index integer
---@param out_diffuse_tex integer
---@param out_normal_tex integer
---@param out_emissive_tex integer
---@param out_base_color integer
function mmr_engine.mmr_mdx_get_material_textures(model, material_index, out_diffuse_tex, out_normal_tex, out_emissive_tex, out_base_color) end

---@return integer
---@param model integer
---@param out_pos_norm_uv integer
---@param max_verts integer
---@param out_vert_count integer
---@param out_indices integer
---@param max_indices integer
---@param out_index_count integer
---@param out_primary_tex_index integer
function mmr_engine.mmr_mdx_get_merged_mesh_geometry(model, out_pos_norm_uv, max_verts, out_vert_count, out_indices, max_indices, out_index_count, out_primary_tex_index) end

---@return integer
---@param model integer
---@param mesh_index integer
---@param out_pos_norm_uv integer
---@param max_verts integer
---@param out_vert_count integer
---@param out_indices integer
---@param max_indices integer
---@param out_index_count integer
function mmr_engine.mmr_mdx_get_mesh_geometry(model, mesh_index, out_pos_norm_uv, max_verts, out_vert_count, out_indices, max_indices, out_index_count) end

---@return integer
---@param data integer
---@param byte_len integer
---@param out_model integer
function mmr_engine.mmr_mdx_parse_memory(data, byte_len, out_model) end

---@return integer
---@param buf_name string
---@param ptr integer
---@param byte_size integer
---@param elem_size integer
---@param elem_count integer
---@param fmt_code string
function mmr_engine.mmr_py_host_create_ro_buffer_view(buf_name, ptr, byte_size, elem_size, elem_count, fmt_code) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_py_host_get_mem_stats_json(buf, cap) end

---@return integer
---@param pressure_level integer
function mmr_engine.mmr_py_host_trim_memory(pressure_level) end

---@return integer
function mmr_engine.mmr_re_animator_set_bool() end

---@return integer
function mmr_engine.mmr_re_animator_set_controller_json() end

---@return integer
function mmr_engine.mmr_re_animator_set_float() end

---@return integer
function mmr_engine.mmr_re_animator_trigger() end

---@return integer
function mmr_engine.mmr_re_camera_create() end

---@return integer
function mmr_engine.mmr_re_camera_set_desc() end

---@return integer
function mmr_engine.mmr_re_camera_set_target_rt() end

---@return integer
function mmr_engine.mmr_re_destroy_handle() end

---@return integer
function mmr_engine.mmr_re_exec_json() end

---@return integer
function mmr_engine.mmr_re_feature_create() end

---@return integer
function mmr_engine.mmr_re_feature_set_desc() end

---@return integer
function mmr_engine.mmr_re_feature_set_enabled() end

---@return integer
function mmr_engine.mmr_re_get_abi_version() end

---@return integer
function mmr_engine.mmr_re_get_c_api_table() end

---@return integer
function mmr_engine.mmr_re_get_stats_json() end

---@return integer
function mmr_engine.mmr_re_go_bind_war3_unit() end

---@return integer
function mmr_engine.mmr_re_go_create() end

---@return integer
function mmr_engine.mmr_re_go_set_active() end

---@return integer
function mmr_engine.mmr_re_go_set_layer() end

---@return integer
function mmr_engine.mmr_re_init_headless() end

---@return integer
function mmr_engine.mmr_re_is_ready() end

---@return integer
function mmr_engine.mmr_re_light_remove() end

---@return integer
function mmr_engine.mmr_re_light_set() end

---@return integer
function mmr_engine.mmr_re_load_scene_json() end

---@return integer
function mmr_engine.mmr_re_material_clone() end

---@return integer
function mmr_engine.mmr_re_material_create() end

---@return integer
function mmr_engine.mmr_re_material_set_float() end

---@return integer
function mmr_engine.mmr_re_material_set_keyword() end

---@return integer
function mmr_engine.mmr_re_material_set_shader() end

---@return integer
function mmr_engine.mmr_re_material_set_state() end

---@return integer
function mmr_engine.mmr_re_material_set_texture() end

---@return integer
function mmr_engine.mmr_re_material_set_vec4() end

---@return integer
function mmr_engine.mmr_re_mesh_create_raw() end

---@return integer
function mmr_engine.mmr_re_mesh_find_primitive() end

---@return integer
function mmr_engine.mmr_re_mesh_load_glb() end

---@return integer
function mmr_engine.mmr_re_mpb_clear() end

---@return integer
function mmr_engine.mmr_re_mpb_create() end

---@return integer
function mmr_engine.mmr_re_mpb_set_float() end

---@return integer
function mmr_engine.mmr_re_mpb_set_texture() end

---@return integer
function mmr_engine.mmr_re_mpb_set_vec4() end

---@return integer
function mmr_engine.mmr_re_particle_clear() end

---@return integer
function mmr_engine.mmr_re_particle_emit() end

---@return integer
function mmr_engine.mmr_re_particle_set_json() end

---@return integer
function mmr_engine.mmr_re_renderer_set_flags() end

---@return integer
function mmr_engine.mmr_re_renderer_set_material() end

---@return integer
function mmr_engine.mmr_re_renderer_set_mesh() end

---@return integer
function mmr_engine.mmr_re_renderer_set_mpb() end

---@return integer
function mmr_engine.mmr_re_rt_create() end

---@return integer
function mmr_engine.mmr_re_rt_get_texture() end

---@return integer
function mmr_engine.mmr_re_rt_get_ui_tex_id() end

---@return integer
function mmr_engine.mmr_re_shader_create_from_file() end

---@return integer
function mmr_engine.mmr_re_shader_create_from_mmrs() end

---@return integer
function mmr_engine.mmr_re_shader_create_from_source() end

---@return integer
function mmr_engine.mmr_re_shader_find_builtin() end

---@return integer
function mmr_engine.mmr_re_shader_get_last_error() end

---@return integer
function mmr_engine.mmr_re_shader_get_reflection_json() end

---@return integer
function mmr_engine.mmr_re_shader_reload() end

---@return integer
function mmr_engine.mmr_re_shader_reload_mmrs() end

---@return integer
function mmr_engine.mmr_re_shutdown_headless() end

---@return integer
function mmr_engine.mmr_re_submit_batch() end

---@return integer
function mmr_engine.mmr_re_terrain_set_layer_json() end

---@return integer
function mmr_engine.mmr_re_texture_create_rgba() end

---@return integer
function mmr_engine.mmr_re_texture_load() end

---@return integer
function mmr_engine.mmr_re_trail_clear() end

---@return integer
function mmr_engine.mmr_re_trail_set_json() end

---@return integer
function mmr_engine.mmr_re_transform_get_world() end

---@return integer
function mmr_engine.mmr_re_transform_set() end

---@return integer
function mmr_engine.mmr_re_transform_set_parent() end

---@return integer
function mmr_engine.mmr_re_unload_scene() end

---@return integer
function mmr_engine.mmr_re_volume_create() end

---@return integer
function mmr_engine.mmr_re_volume_get_resolved_json() end

---@return integer
function mmr_engine.mmr_re_volume_set_bounds() end

---@return integer
function mmr_engine.mmr_re_volume_set_profile_json() end

---@return nil
---@param result integer
function mmr_engine.mmr_skin_chunk_free(result) end

---@return integer
---@param verts integer
---@param vcount integer
---@param indices integer
---@param icount integer
---@param max_bones_per_chunk integer
---@param out_result integer
function mmr_engine.mmr_skin_chunk_mesh(verts, vcount, indices, icount, max_bones_per_chunk, out_result) end

---@return integer
---@param units integer
---@param count integer
function mmr_engine.mmr_spatial_bulk_sync_units(units, count) end

---@return integer
---@param id integer
function mmr_engine.mmr_spatial_destroy_projectile(id) end

---@return integer
---@param out_instances integer
---@param max_instances integer
function mmr_engine.mmr_spatial_export_render_instances(out_instances, max_instances) end

---@return integer
---@param out_pod32 integer
---@param max_count integer
---@param archetype_filter integer
function mmr_engine.mmr_spatial_export_render_instances_32b(out_pod32, max_count, archetype_filter) end

---@return integer
---@param out_pod32 integer
---@param max_count integer
---@param archetype_filter integer
---@param alpha number
function mmr_engine.mmr_spatial_export_render_instances_32b_interp(out_pod32, max_count, archetype_filter, alpha) end

---@return integer
---@param out_instances integer
---@param max_instances integer
---@param alpha number
function mmr_engine.mmr_spatial_export_render_instances_interp(out_instances, max_instances, alpha) end

---@return integer
function mmr_engine.mmr_spatial_get_api_table() end

---@return integer
---@param out_ptr integer
---@param out_stride integer
---@param out_capacity integer
function mmr_engine.mmr_spatial_get_hit_event_buffer(out_ptr, out_stride, out_capacity) end

---@return integer
---@param out_stats integer
function mmr_engine.mmr_spatial_get_perf_stats(out_stats) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_spatial_get_perf_stats_json(buf, cap) end

---@return integer
---@param out_ptr integer
---@param out_stride integer
---@param out_capacity integer
function mmr_engine.mmr_spatial_get_projectile_buffer(out_ptr, out_stride, out_capacity) end

---@return integer
---@param out_ptr integer
---@param out_count integer
---@param out_stride integer
function mmr_engine.mmr_spatial_get_render_instance_buffer(out_ptr, out_count, out_stride) end

---@return integer
function mmr_engine.mmr_spatial_get_simd_mode() end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_spatial_get_stats_json(buf, cap) end

---@return integer
function mmr_engine.mmr_spatial_get_sync_checksum() end

---@return integer
---@param out_ptr integer
---@param out_stride integer
---@param out_capacity integer
function mmr_engine.mmr_spatial_get_unit_buffer(out_ptr, out_stride, out_capacity) end

---@return integer
---@param cfg integer
function mmr_engine.mmr_spatial_init(cfg) end

---@return integer
---@param entity_id integer
function mmr_engine.mmr_spatial_mark_unit_teleport(entity_id) end

---@return integer
---@param x number
---@param y number
---@param out_handle integer
function mmr_engine.mmr_spatial_pick_nearest_local(x, y, out_handle) end

---@return integer
---@param x number
---@param y number
---@param radius number
---@param out_handles integer
---@param cap integer
function mmr_engine.mmr_spatial_query_circle_sync(x, y, radius, out_handles, cap) end

---@return integer
---@param cx_q16 integer
---@param cy_q16 integer
---@param radius_q16 integer
---@param yaw_q16 integer
---@param half_angle_q16 integer
---@param team_mask integer
---@param exclude_entity integer
---@param filter_flags integer
---@param out_hits integer
---@param max_hits integer
function mmr_engine.mmr_spatial_query_cone(cx_q16, cy_q16, radius_q16, yaw_q16, half_angle_q16, team_mask, exclude_entity, filter_flags, out_hits, max_hits) end

---@return integer
---@param x number
---@param y number
---@param radius number
---@param angle number
---@param arc number
---@param out_handles integer
---@param cap integer
function mmr_engine.mmr_spatial_query_cone_sync(x, y, radius, angle, arc, out_handles, cap) end

---@return integer
---@param x number
---@param y number
---@param radius number
---@param out_handles integer
---@param cap integer
function mmr_engine.mmr_spatial_query_local_readonly(x, y, radius, out_handles, cap) end

---@return integer
---@param cx_q16 integer
---@param cy_q16 integer
---@param half_len_q16 integer
---@param half_wid_q16 integer
---@param yaw_q16 integer
---@param team_mask integer
---@param exclude_entity integer
---@param filter_flags integer
---@param out_hits integer
---@param max_hits integer
function mmr_engine.mmr_spatial_query_obb(cx_q16, cy_q16, half_len_q16, half_wid_q16, yaw_q16, team_mask, exclude_entity, filter_flags, out_hits, max_hits) end

---@return integer
---@param queries integer
---@param query_count integer
---@param out_hits integer
---@param max_total_hits integer
function mmr_engine.mmr_spatial_query_radius_batch(queries, query_count, out_hits, max_total_hits) end

---@return integer
---@param x0 number
---@param y0 number
---@param x1 number
---@param y1 number
---@param out_handles integer
---@param cap integer
function mmr_engine.mmr_spatial_query_rect_sync(x0, y0, x1, y1, out_handles, cap) end

---@return nil
function mmr_engine.mmr_spatial_rebuild_grid() end

---@return integer
---@param handle_id integer
function mmr_engine.mmr_spatial_remove_unit(handle_id) end

---@return nil
function mmr_engine.mmr_spatial_reset_match() end

---@return integer
---@param enable integer
function mmr_engine.mmr_spatial_set_simd_mode(enable) end

---@return nil
function mmr_engine.mmr_spatial_shutdown() end

---@return integer
---@param proj integer
function mmr_engine.mmr_spatial_spawn_projectile(proj) end

---@return integer
---@param dt number
---@param out_hits integer
---@param max_hits integer
function mmr_engine.mmr_spatial_step_projectiles(dt, out_hits, max_hits) end

---@return integer
---@param projs integer
---@param proj_count integer
---@param dt_q16 integer
---@param out_hits integer
---@param max_hits integer
---@param out_state_hash integer
function mmr_engine.mmr_spatial_step_projectiles_batch(projs, proj_count, dt_q16, out_hits, max_hits, out_state_hash) end

---@return integer
---@param projs integer
---@param proj_count integer
---@param dt_q16 integer
---@param out_hits integer
---@param max_hits integer
---@param out_state_hash integer
function mmr_engine.mmr_spatial_step_projectiles_ccd(projs, proj_count, dt_q16, out_hits, max_hits, out_state_hash) end

---@return integer
---@param units integer
---@param count integer
---@param params integer
---@param out_state_hash integer
function mmr_engine.mmr_spatial_step_units_kinematics_batch(units, count, params, out_state_hash) end

---@return integer
---@param mover_entity_id integer
---@param start_x_q16 integer
---@param start_y_q16 integer
---@param dx_q16 integer
---@param dy_q16 integer
---@param radius_q16 integer
---@param unit_team_mask integer
---@param sweep_flags integer
---@param obstacles integer
---@param obstacle_count integer
---@param terrain_cb integer
---@param terrain_user_data integer
---@param out_result integer
function mmr_engine.mmr_spatial_sweep_move(mover_entity_id, start_x_q16, start_y_q16, dx_q16, dy_q16, radius_q16, unit_team_mask, sweep_flags, obstacles, obstacle_count, terrain_cb, terrain_user_data, out_result) end

---@return integer
---@param unit integer
function mmr_engine.mmr_spatial_upsert_unit(unit) end

---@return integer
---@param op_name string
function mmr_engine.mmr_sync_assert_sim_thread(op_name) end

---@return integer
---@param in_buf integer
---@param in_len integer
---@param out_beacon integer
function mmr_engine.mmr_sync_beacon_decode(in_buf, in_len, out_beacon) end

---@return integer
---@param beacon integer
---@param out_buf integer
---@param out_cap integer
function mmr_engine.mmr_sync_beacon_encode(beacon, out_buf, out_cap) end

---@return integer
---@param tick integer
---@param rng_seed integer
function mmr_engine.mmr_sync_diag_begin_frame(tick, rng_seed) end

---@return integer
---@param tick integer
---@param peer_combined_hash64 integer
function mmr_engine.mmr_sync_diag_compare_peer_frame(tick, peer_combined_hash64) end

---@return integer
---@param tick integer
---@param peer_combined_hash64 integer
---@param peer_rng_hash64 integer
---@param peer_rng_calls integer
function mmr_engine.mmr_sync_diag_compare_peer_frame_ex(tick, peer_combined_hash64, peer_rng_hash64, peer_rng_calls) end

---@return integer
---@param game_checksum32 integer
---@param spatial_checksum64 integer
function mmr_engine.mmr_sync_diag_end_frame(game_checksum32, spatial_checksum64) end

---@return integer
---@param buf integer
---@param cap integer
---@param last_n_frames integer
function mmr_engine.mmr_sync_diag_export_snapshot_json(buf, cap, last_n_frames) end

---@return integer
---@param out_info integer
---@param struct_size integer
function mmr_engine.mmr_sync_diag_get_divergence_info(out_info, struct_size) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_sync_diag_get_divergence_json(buf, cap) end

---@return integer
function mmr_engine.mmr_sync_diag_get_local_slot() end

---@return nil
---@param out_stats integer
function mmr_engine.mmr_sync_diag_get_stats(out_stats) end

---@return integer
---@param out_stats integer
---@param struct_size integer
function mmr_engine.mmr_sync_diag_get_stats_ex(out_stats, struct_size) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_sync_diag_get_stats_json(buf, cap) end

---@return integer
---@param sender_slot integer
---@param buf16 integer
---@param byte_len integer
function mmr_engine.mmr_sync_diag_ingest_peer_beacon(sender_slot, buf16, byte_len) end

---@return integer
function mmr_engine.mmr_sync_diag_init() end

---@return integer
function mmr_engine.mmr_sync_diag_is_enabled() end

---@return integer
---@param tag string
---@param arg0 integer
---@param arg1 integer
---@param arg2 integer
function mmr_engine.mmr_sync_diag_record_event(tag, arg0, arg1, arg2) end

---@return integer
---@param frame_idx integer
---@param state_hash integer
---@param rng_lo integer
---@param entity_count integer
---@param flags integer
function mmr_engine.mmr_sync_diag_record_local_beacon(frame_idx, state_hash, rng_lo, entity_count, flags) end

---@return integer
---@param rng_value integer
function mmr_engine.mmr_sync_diag_record_rng(rng_value) end

---@return nil
function mmr_engine.mmr_sync_diag_reset_match() end

---@return string
---@param cause_code integer
function mmr_engine.mmr_sync_diag_root_cause_name(cause_code) end

---@return nil
---@param enabled integer
function mmr_engine.mmr_sync_diag_set_enabled(enabled) end

---@return integer
---@param local_slot integer
function mmr_engine.mmr_sync_diag_set_local_slot(local_slot) end

---@return nil
function mmr_engine.mmr_sync_diag_shutdown() end

---@return integer
---@param out_prev integer
function mmr_engine.mmr_sync_enter_det_tick(out_prev) end

---@return integer
function mmr_engine.mmr_sync_is_render_thread_phase() end

---@return nil
---@param prev integer
function mmr_engine.mmr_sync_leave_det_tick(prev) end

---@return nil
---@param in_render integer
function mmr_engine.mmr_sync_set_render_thread_phase(in_render) end

---@return integer
---@param size integer
function mmr_engine.mmr_va_guard_alloc_high(size) end

---@return nil
---@param ptr integer
function mmr_engine.mmr_va_guard_free_high(ptr) end

---@return integer
function mmr_engine.mmr_va_guard_get_level() end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_va_guard_get_stats_json(buf, cap) end

---@return integer
function mmr_engine.mmr_va_guard_init() end

---@return integer
function mmr_engine.mmr_va_guard_is_laa() end

---@return integer
---@param name string
---@param cb integer
---@param ctx integer
function mmr_engine.mmr_va_guard_register_trim_cb(name, cb, ctx) end

---@return nil
function mmr_engine.mmr_va_guard_reset_match() end

---@return nil
function mmr_engine.mmr_va_guard_shutdown() end

---@return integer
function mmr_engine.mmr_va_guard_tick_fast() end

---@return integer
---@param name string
function mmr_engine.mmr_va_guard_unregister_trim_cb(name) end

---@return integer
---@param vault_handle integer
function mmr_engine.mmr_va_vault_free(vault_handle) end

---@return integer
---@param vault_handle integer
function mmr_engine.mmr_va_vault_get_size(vault_handle) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_va_vault_get_stats_json(buf, cap) end

---@return integer
---@param data integer
---@param byte_size integer
---@param lifetime integer
function mmr_engine.mmr_va_vault_put(data, byte_size, lifetime) end

---@return integer
---@param vault_handle integer
---@param rel_offset integer
---@param dst integer
---@param byte_len integer
function mmr_engine.mmr_va_vault_read(vault_handle, rel_offset, dst, byte_len) end

---@return integer
---@param pressure_level integer
function mmr_engine.mmr_va_vault_trim_memory(pressure_level) end

---@return integer
---@param beam_id integer
---@param ctrl_x number
---@param ctrl_y number
---@param ctrl_z number
---@param taper_end number
---@param ghost_fade_sec number
function mmr_engine.mmr_vfx_beam_set_bezier(beam_id, ctrl_x, ctrl_y, ctrl_z, taper_end, ghost_fade_sec) end

---@return integer
---@param beam_id integer
---@param sx number
---@param sy number
---@param sz number
---@param ex number
---@param ey number
---@param ez number
function mmr_engine.mmr_vfx_beam_update_endpoints(beam_id, sx, sy, sz, ex, ey, ez) end

---@return nil
function mmr_engine.mmr_vfx_clear_all() end

---@return integer
---@param emitter_id integer
---@param count integer
function mmr_engine.mmr_vfx_emitter_burst(emitter_id, count) end

---@return integer
---@param ext integer
function mmr_engine.mmr_vfx_emitter_set_ext(ext) end

---@return integer
---@param emitter_id integer
---@param x number
---@param y number
---@param z number
---@param yaw number
function mmr_engine.mmr_vfx_emitter_set_transform(emitter_id, x, y, z, yaw) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_vfx_get_stats_json(buf, cap) end

---@return integer
---@param tag string
---@param bytes_ptr integer
---@param byte_len integer
function mmr_engine.mmr_vfx_load_asset_memory(tag, bytes_ptr, byte_len) end

---@return integer
---@param tag string
---@param bytes_ptr integer
---@param byte_len integer
function mmr_engine.mmr_vfx_register_texture_memory(tag, bytes_ptr, byte_len) end

---@return integer
---@param desc integer
function mmr_engine.mmr_vfx_ribbon_create(desc) end

---@return integer
---@param ribbon_id integer
function mmr_engine.mmr_vfx_ribbon_destroy(ribbon_id) end

---@return integer
---@param ribbon_id integer
---@param base_x number
---@param base_y number
---@param base_z number
---@param tip_x number
---@param tip_y number
---@param tip_z number
function mmr_engine.mmr_vfx_ribbon_push_blade(ribbon_id, base_x, base_y, base_z, tip_x, tip_y, tip_z) end

---@return integer
---@param ribbon_id integer
---@param x number
---@param y number
---@param z number
---@param width_override number
function mmr_engine.mmr_vfx_ribbon_push_point(ribbon_id, x, y, z, width_override) end

---@return integer
---@param ribbon_id integer
---@param ax number
---@param ay number
---@param az number
---@param bx number
---@param by number
---@param bz number
---@param width_override number
function mmr_engine.mmr_vfx_ribbon_push_sample(ribbon_id, ax, ay, az, bx, by, bz, width_override) end

---@return integer
---@param enabled integer
function mmr_engine.mmr_vfx_set_auto_light_enabled(enabled) end

---@return integer
---@param enabled integer
function mmr_engine.mmr_vfx_set_distortion_enabled(enabled) end

---@return integer
---@param enabled integer
function mmr_engine.mmr_vfx_set_terrain_height_enabled(enabled) end

---@return integer
---@param asset_id integer
---@param x number
---@param y number
---@param z number
---@param yaw number
---@param scale number
function mmr_engine.mmr_vfx_spawn_asset(asset_id, x, y, z, yaw, scale) end

---@return integer
---@param desc integer
function mmr_engine.mmr_vfx_spawn_beam(desc) end

---@return integer
---@param desc integer
function mmr_engine.mmr_vfx_spawn_chain_lightning(desc) end

---@return integer
---@param desc integer
function mmr_engine.mmr_vfx_spawn_emitter(desc) end

---@return integer
---@param desc integer
---@param count integer
function mmr_engine.mmr_vfx_spawn_particles(desc, count) end

---@return integer
---@param desc integer
function mmr_engine.mmr_vfx_spawn_ring(desc) end

---@return integer
---@param instance_id integer
function mmr_engine.mmr_vfx_stop_asset_instance(instance_id) end

---@return integer
---@param beam_id integer
function mmr_engine.mmr_vfx_stop_beam(beam_id) end

---@return integer
---@param emitter_id integer
function mmr_engine.mmr_vfx_stop_emitter(emitter_id) end

---@return integer
---@param ring_id integer
function mmr_engine.mmr_vfx_stop_ring(ring_id) end

---@return integer
---@param pressure_level integer
function mmr_engine.mmr_vfx_trim_memory(pressure_level) end

---@return integer
---@param asset_id integer
function mmr_engine.mmr_vfx_unload_asset(asset_id) end

---@return integer
---@param tex_id integer
function mmr_engine.mmr_vfx_unregister_texture(tex_id) end

---@return integer
function mmr_engine.mmr_w3ui_get_perf_hud_visible() end

---@return nil
function mmr_engine.mmr_w3ui_reset_match_state() end

---@return integer
---@param vk_code integer
function mmr_engine.mmr_w3ui_set_perf_hud_hotkey(vk_code) end

---@return integer
---@param visible integer
function mmr_engine.mmr_w3ui_set_perf_hud_visible(visible) end

---@return integer
---@param pressure_level integer
function mmr_engine.mmr_w3ui_trim_memory(pressure_level) end

---@return nil
function mmr_engine.w3ui_clear_floating_texts() end

---@return nil
function mmr_engine.w3ui_clear_textures() end

---@return nil
---@param slot integer
function mmr_engine.w3ui_clear_world_custom_draw_slot(slot) end

---@return nil
function mmr_engine.w3ui_clear_world_height_patch() end

---@return nil
function mmr_engine.w3ui_clear_world_indicator() end

---@return nil
---@param slot integer
function mmr_engine.w3ui_clear_world_indicator_slot(slot) end

---@return nil
function mmr_engine.w3ui_clear_world_pins() end

---@return integer
---@param path string
---@param out_w integer
---@param out_h integer
function mmr_engine.w3ui_decode_image_test(path, out_w, out_h) end

---@return integer
function mmr_engine.w3ui_get_backend() end

---@return integer
---@param out_buf integer
---@param buf_size integer
function mmr_engine.w3ui_get_perf_stats(out_buf, buf_size) end

---@return integer
function mmr_engine.w3ui_has_native_unit_reader() end

---@return integer
function mmr_engine.w3ui_init() end

---@return integer
function mmr_engine.w3ui_is_ready() end

---@return integer
---@param out_buf integer
---@param buf_size integer
function mmr_engine.w3ui_poll_event(out_buf, buf_size) end

---@return integer
---@param utf8_json_array string
function mmr_engine.w3ui_preload_textures(utf8_json_array) end

---@return nil
---@param label_id integer
---@param utf8_text string
---@param bg_texture string
---@param text_col_abgr integer
---@param border_col_abgr integer
function mmr_engine.w3ui_register_world_label(label_id, utf8_text, bg_texture, text_col_abgr, border_col_abgr) end

---@return integer
---@param win_id string
function mmr_engine.w3ui_remove_window(win_id) end

---@return nil
---@param pin_id integer
function mmr_engine.w3ui_remove_world_pin(pin_id) end

---@return integer
---@param color_abgr integer
---@param duration number
---@param mode integer
function mmr_engine.w3ui_screen_flash(color_abgr, duration, mode) end

---@return integer
---@param vk_list integer
---@param count integer
function mmr_engine.w3ui_set_blocked_hotkeys(vk_list, count) end

---@return nil
---@param is_open integer
function mmr_engine.w3ui_set_chat_open(is_open) end

---@return integer
---@param cursor_json string
function mmr_engine.w3ui_set_cursor_json(cursor_json) end

---@return integer
---@param pack_json string
function mmr_engine.w3ui_set_cursor_pack_json(pack_json) end

---@return nil
---@param scale_normal number
---@param scale_crit number
---@param scale_minor number
---@param outline_px number
---@param crit_outline_px number
---@param gravity number
---@param rise_speed number
---@param spread_scale number
---@param fade_start number
---@param max_active integer
---@param crowd_threshold integer
---@param crit_glow_u32 integer
function mmr_engine.w3ui_set_floating_text_style(scale_normal, scale_crit, scale_minor, outline_px, crit_outline_px, gravity, rise_speed, spread_scale, fade_start, max_active, crowd_threshold, crit_glow_u32) end

---@return integer
---@param font_path string
---@param base_size number
function mmr_engine.w3ui_set_font(font_path, base_size) end

---@return integer
---@param rects_xywh integer
---@param count integer
function mmr_engine.w3ui_set_input_rects(rects_xywh, count) end

---@return nil
---@param nx number
---@param ny number
---@param nw number
---@param nh number
function mmr_engine.w3ui_set_minimap_camera(nx, ny, nw, nh) end

---@return nil
---@param enabled integer
function mmr_engine.w3ui_set_space_focus_enabled(enabled) end

---@return nil
---@param win_rounding number
---@param frame_rounding number
function mmr_engine.w3ui_set_style_rounding(win_rounding, frame_rounding) end

---@return integer
---@param theme_json string
function mmr_engine.w3ui_set_theme_json(theme_json) end

---@return integer
---@param units integer
---@param count integer
function mmr_engine.w3ui_set_tracked_units(units, count) end

---@return nil
---@param hero_w number
---@param hero_h number
---@param unit_w number
---@param unit_h number
---@param mp_h number
---@param trail_speed number
---@param hero_border_abgr integer
function mmr_engine.w3ui_set_world_bar_style(hero_w, hero_h, unit_w, unit_h, mp_h, trail_speed, hero_border_abgr) end

---@return integer
---@param utf8_json string
function mmr_engine.w3ui_set_world_bar_tiers_json(utf8_json) end

---@return nil
---@param mode integer
function mmr_engine.w3ui_set_world_click_capture(mode) end

---@return integer
---@param slot integer
---@param cmds integer
---@param cmd_count integer
---@param pts integer
---@param pt_count integer
---@param str_blob integer
---@param str_blob_len integer
function mmr_engine.w3ui_set_world_custom_bin_slot(slot, cmds, cmd_count, pts, pt_count, str_blob, str_blob_len) end

---@return integer
---@param slot integer
---@param utf8_json string
function mmr_engine.w3ui_set_world_custom_draw_slot(slot, utf8_json) end

---@return integer
---@param min_x number
---@param min_y number
---@param step number
---@param cols integer
---@param rows integer
---@param heights integer
function mmr_engine.w3ui_set_world_height_patch(min_x, min_y, step, cols, rows, heights) end

---@return nil
---@param kind integer
---@param ox number
---@param oy number
---@param oz number
---@param tx number
---@param ty number
---@param tz number
---@param radius number
---@param param number
---@param color_u32 integer
function mmr_engine.w3ui_set_world_indicator(kind, ox, oy, oz, tx, ty, tz, radius, param, color_u32) end

---@return nil
---@param slot integer
---@param kind integer
---@param ox number
---@param oy number
---@param oz number
---@param tx number
---@param ty number
---@param tz number
---@param radius number
---@param param number
---@param color_u32 integer
function mmr_engine.w3ui_set_world_indicator_slot(slot, kind, ox, oy, oz, tx, ty, tz, radius, param, color_u32) end

---@return nil
---@param font_scale number
---@param pad_x number
---@param pad_y number
---@param rounding number
---@param top_accent_h number
---@param bg_u32 integer
---@param hover_bg_u32 integer
---@param hover_border_u32 integer
---@param anti_overlap integer
---@param max_overlap_layers integer
---@param default_bg_texture string
function mmr_engine.w3ui_set_world_pin_style(font_scale, pad_x, pad_y, rounding, top_accent_h, bg_u32, hover_bg_u32, hover_border_u32, anti_overlap, max_overlap_layers, default_bg_texture) end

---@return nil
---@param enabled integer
function mmr_engine.w3ui_set_world_wheel_capture(enabled) end

---@return nil
function mmr_engine.w3ui_shutdown() end

---@return integer
---@param wx number
---@param wy number
---@param wz number
---@param text string
---@param color_abgr integer
---@param duration number
---@param crit integer
function mmr_engine.w3ui_spawn_floating_text(wx, wy, wz, text, color_abgr, duration, crit) end

---@return integer
---@param wx number
---@param wy number
---@param wz number
---@param utf8_text string
---@param color_u32 integer
---@param duration_sec number
---@param flags integer
---@param scale_override number
---@param vx number
---@param vy number
---@param vz number
---@param gravity_override number
---@param glow_u32 integer
function mmr_engine.w3ui_spawn_floating_text_ex(wx, wy, wz, utf8_text, color_u32, duration_sec, flags, scale_override, vx, vy, vz, gravity_override, glow_u32) end

---@return integer
---@param x number
---@param y number
---@param count integer
---@param color_abgr integer
---@param speed number
---@param duration number
---@param style integer
function mmr_engine.w3ui_spawn_ui_particles(x, y, count, color_abgr, speed, duration, style) end

---@return integer
---@param dots integer
---@param count integer
function mmr_engine.w3ui_submit_minimap_dots(dots, count) end

---@return integer
---@param scene_json string
function mmr_engine.w3ui_submit_scene(scene_json) end

---@return integer
---@param bars integer
---@param count integer
function mmr_engine.w3ui_submit_world_bars(bars, count) end

---@return integer
---@param win_id string
---@param amplitude_px number
---@param duration number
function mmr_engine.w3ui_trigger_shake(win_id, amplitude_px, duration) end

---@return integer
---@param win_id string
---@param win_json string
function mmr_engine.w3ui_upsert_window(win_id, win_json) end

---@return nil
---@param pin_id integer
---@param wx number
---@param wy number
---@param wz number
---@param utf8_text string
---@param bg_texture string
---@param text_col_abgr integer
---@param border_col_abgr integer
function mmr_engine.w3ui_upsert_world_pin(pin_id, wx, wy, wz, utf8_text, bg_texture, text_col_abgr, border_col_abgr) end

---@return nil
---@param pin_id integer
---@param wx number
---@param wy number
---@param wz number
---@param utf8_text string
---@param bg_texture string
---@param icon_texture string
---@param action_str string
---@param text_col_abgr integer
---@param border_col_abgr integer
---@param scale_override number
function mmr_engine.w3ui_upsert_world_pin_ex(pin_id, wx, wy, wz, utf8_text, bg_texture, icon_texture, action_str, text_col_abgr, border_col_abgr, scale_override) end

---@return integer
function mmr_engine.w3ui_wants_mouse() end

return mmr_engine