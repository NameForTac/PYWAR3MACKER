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
function mmr_engine.anim_hook_end_bypass() end

---@return integer
function mmr_engine.anim_hook_get_blocked_count() end

---@return integer
function mmr_engine.anim_hook_get_game_base() end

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
---@param handle_id integer
---@param managed integer
function mmr_engine.anim_hook_set_managed_handle(handle_id, managed) end

---@return integer
---@param sprite_ptr integer
---@param managed integer
function mmr_engine.anim_hook_set_managed_sprite(sprite_ptr, managed) end

---@return nil
function mmr_engine.anim_hook_shutdown() end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_asset_get_perf_stats_json(buf, cap) end

---@return integer
function mmr_engine.mmr_asset_get_pressure_level() end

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
function mmr_engine.mmr_d3d9_get_takeover_mode() end

---@return integer
function mmr_engine.mmr_d3d9_hub_get_evict_managed_count() end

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

---@return nil
---@param throttle_ms integer
function mmr_engine.mmr_d3d9_hub_set_trim_throttle_ms(throttle_ms) end

---@return integer
---@param handle integer
function mmr_engine.mmr_d3d9_hub_unregister_trim_handler(handle) end

---@return integer
---@param mode integer
function mmr_engine.mmr_d3d9_set_takeover_mode(mode) end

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
function mmr_engine.mmr_engine_init() end

---@return integer
function mmr_engine.mmr_engine_is_initialized() end

---@return integer
---@param sig string
---@param out_info integer
function mmr_engine.mmr_engine_jass_parse_signature(sig, out_info) end

---@return nil
function mmr_engine.mmr_engine_jass_reset_match() end

---@return integer
function mmr_engine.mmr_engine_mh_api_count() end

---@return number
function mmr_engine.mmr_engine_mh_get_tick_interval() end

---@return integer
---@param func_name string
function mmr_engine.mmr_engine_mh_has_api(func_name) end

---@return integer
function mmr_engine.mmr_engine_mh_install_127a() end

---@return integer
---@param buf integer
---@param size integer
---@param has_level_col integer
function mmr_engine.mmr_engine_mh_slk_load_binary(buf, size, has_level_col) end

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
---@param height integer
---@param height_ctx integer
---@param draw integer
---@param draw_ctx integer
function mmr_engine.mmr_fx_init(height, height_ctx, draw, draw_ctx) end

---@return integer
function mmr_engine.mmr_fx_install_127a() end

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

---@return integer
---@param desc integer
function mmr_engine.mmr_fx_set_bar(desc) end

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
function mmr_engine.mmr_inline_hook_get_chained_install_count() end

---@return integer
function mmr_engine.mmr_inline_hook_get_non_lifo_bypass_count() end

---@return integer
function mmr_engine.mmr_inst_can_short_circuit_native() end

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
---@param device integer
---@param view_proj_4x4 integer
function mmr_engine.mmr_inst_render_crowd_d3d9(device, view_proj_4x4) end

---@return integer
---@param device integer
---@param view_proj_4x4 integer
function mmr_engine.mmr_inst_render_projectiles_d3d9(device, view_proj_4x4) end

---@return nil
function mmr_engine.mmr_inst_reset_match() end

---@return nil
---@param enabled integer
function mmr_engine.mmr_inst_set_force_legacy_fallback(enabled) end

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
function mmr_engine.mmr_mh_get_kk_compat_mode() end

---@return integer
function mmr_engine.mmr_mh_is_kk_coexist_effective() end

---@return integer
---@param mode integer
function mmr_engine.mmr_mh_set_kk_compat_mode(mode) end

---@return integer
---@param func_name string
function mmr_engine.mmr_mh_should_defer_to_kk(func_name) end

---@return integer
---@param buf integer
---@param cap integer
function mmr_engine.mmr_py_host_get_mem_stats_json(buf, cap) end

---@return integer
---@param pressure_level integer
function mmr_engine.mmr_py_host_trim_memory(pressure_level) end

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
---@param units integer
---@param count integer
---@param params integer
---@param out_state_hash integer
function mmr_engine.mmr_spatial_step_units_kinematics_batch(units, count, params, out_state_hash) end

---@return integer
---@param unit integer
function mmr_engine.mmr_spatial_upsert_unit(unit) end

---@return integer
---@param op_name string
function mmr_engine.mmr_sync_assert_sim_thread(op_name) end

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
---@param pressure_level integer
function mmr_engine.mmr_w3ui_trim_memory(pressure_level) end

---@return nil
function mmr_engine.w3ui_clear_textures() end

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
---@param win_id string
function mmr_engine.w3ui_remove_window(win_id) end

---@return integer
---@param color_abgr integer
---@param duration number
---@param mode integer
function mmr_engine.w3ui_screen_flash(color_abgr, duration, mode) end

---@return integer
---@param cursor_json string
function mmr_engine.w3ui_set_cursor_json(cursor_json) end

---@return integer
---@param pack_json string
function mmr_engine.w3ui_set_cursor_pack_json(pack_json) end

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

---@return integer
function mmr_engine.w3ui_wants_mouse() end

return mmr_engine