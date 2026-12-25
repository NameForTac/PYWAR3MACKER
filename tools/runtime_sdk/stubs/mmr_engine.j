// mmr_engine SDK stub
// SDK_VERSION: 0.2.0
// ABI_VERSION: 1
// CAPABILITIES: advanced_lighting_intz_dof, anim_hook, d3d9_hub, d3d9_instancing_vat, dual_runtime, hostless_boot, imgui_overlay, jass_vm_bridge, mh_compat, modern_assets_zstd, modern_audio_miniaudio, modern_fx_decal_hud, modern_fx_post_process, mpak_v1, process_mutex, py_host, spatial_engine_v1, sync_diag_diff

native anim_hook_begin_bypass takes nothing returns nothing
native anim_hook_bind_handle_sprite takes integer handle_id, integer sprite_ptr returns nothing
native anim_hook_clear_all takes nothing returns nothing
native anim_hook_end_bypass takes nothing returns nothing
native anim_hook_get_blocked_count takes nothing returns integer
native anim_hook_get_game_base takes nothing returns integer
native anim_hook_get_passed_count takes nothing returns integer
native anim_hook_init takes nothing returns integer
native anim_hook_install_127a takes nothing returns integer
native anim_hook_install_rvas takes integer rva_set_anim_idx, integer rva_set_anim_tag, integer rva_handle_to_unit, integer sprite_offset returns integer
native anim_hook_is_active takes nothing returns integer
native anim_hook_set_managed_handle takes integer handle_id, integer managed returns integer
native anim_hook_set_managed_sprite takes integer sprite_ptr, integer managed returns integer
native anim_hook_shutdown takes nothing returns nothing
native mmr_audio_bgm_play takes string path, integer fade_in_ms, integer loop_start_ms, integer loop_end_ms returns integer
native mmr_audio_bgm_stop takes integer fade_out_ms returns nothing
native mmr_audio_get_bus_volume takes integer bus returns real
native mmr_audio_get_stats takes integer out_stats returns nothing
native mmr_audio_init takes integer config returns integer
native mmr_audio_play_2d takes integer bus, string path, real volume, real pitch_min, real pitch_max, integer loop_ returns integer
native mmr_audio_play_3d takes integer bus, string path, real x, real y, real z, real min_dist, real max_dist, real volume, real pitch_min, real pitch_max, integer enable_distance_lpf returns integer
native mmr_audio_reset_match takes nothing returns nothing
native mmr_audio_set_bus_lowpass takes integer bus, real cutoff_hz returns integer
native mmr_audio_set_bus_mute takes integer bus, integer muted returns integer
native mmr_audio_set_bus_volume takes integer bus, real volume returns integer
native mmr_audio_set_listener takes real x, real y, real z, real fx, real fy, real fz, real ux, real uy, real uz returns integer
native mmr_audio_shutdown takes nothing returns nothing
native mmr_audio_stop_voice takes integer voice_id returns integer
native mmr_engine_d3d9_get_device takes nothing returns integer
native mmr_engine_d3d9_is_ex takes nothing returns integer
native mmr_engine_d3d9_register_observer takes integer event_mask, integer priority, integer cb, integer user_data returns integer
native mmr_engine_d3d9_register_resource takes integer desc returns integer
native mmr_engine_d3d9_unregister_observer takes integer handle_ returns integer
native mmr_engine_d3d9_unregister_resource takes integer handle_ returns integer
native mmr_engine_get_abi_version takes nothing returns integer
native mmr_engine_get_capabilities takes nothing returns string
native mmr_engine_get_owner_info takes integer out_owner_kind, integer out_abi_version, integer out_pid returns integer
native mmr_engine_get_sdk_version takes nothing returns string
native mmr_engine_init takes nothing returns integer
native mmr_engine_is_initialized takes nothing returns integer
native mmr_engine_jass_parse_signature takes string sig, integer out_info returns integer
native mmr_engine_jass_reset_match takes nothing returns nothing
native mmr_engine_mh_api_count takes nothing returns integer
native mmr_engine_mh_get_tick_interval takes nothing returns real
native mmr_engine_mh_has_api takes string func_name returns integer
native mmr_engine_mh_install_127a takes nothing returns integer
native mmr_engine_mh_slk_load_binary takes integer buf, integer size, integer has_level_col returns integer
native mmr_engine_py_exec takes string code_utf8 returns integer
native mmr_engine_py_frame_pump takes nothing returns integer
native mmr_engine_py_get_reset_count takes nothing returns integer
native mmr_engine_py_init takes integer py_dll_path, integer py_home_dir, integer pump_interval_ms returns integer
native mmr_engine_py_is_ready takes nothing returns integer
native mmr_engine_py_mount_mpak takes string tag, integer buf, integer size returns integer
native mmr_engine_py_run_entry takes string module_name returns integer
native mmr_engine_py_shutdown takes nothing returns nothing
native mmr_engine_py_unmount_all_mpaks takes nothing returns nothing
native mmr_engine_reset_match_full takes nothing returns integer
native mmr_engine_shutdown takes nothing returns nothing
native mmr_fx_add_decal takes integer desc returns integer
native mmr_fx_add_text takes integer desc returns integer
native mmr_fx_adv_add_heat_emitter takes integer emitter returns integer
native mmr_fx_adv_eval_day_night takes real time_of_day, integer out_state returns integer
native mmr_fx_adv_get_config takes integer out_cfg returns integer
native mmr_fx_adv_get_stats takes integer out_stats returns nothing
native mmr_fx_adv_get_stats_json takes integer buf, integer cap returns integer
native mmr_fx_adv_init takes nothing returns integer
native mmr_fx_adv_probe_depth_tier takes integer device, integer msaa_active returns integer
native mmr_fx_adv_remove_heat_emitter takes integer id returns integer
native mmr_fx_adv_render_d3d9 takes integer device, real dt returns integer
native mmr_fx_adv_reset_match takes nothing returns nothing
native mmr_fx_adv_set_config takes integer cfg returns integer
native mmr_fx_adv_set_force_depth_tier takes integer tier returns nothing
native mmr_fx_adv_shutdown takes nothing returns nothing
native mmr_fx_apply_unit_shader_d3d9 takes integer device, integer unit, real time_sec returns integer
native mmr_fx_bind_shader takes integer state returns integer
native mmr_fx_get_param takes string key, integer out_value returns integer
native mmr_fx_get_stats_json takes integer buf, integer cap returns integer
native mmr_fx_init takes integer height, integer height_ctx, integer draw, integer draw_ctx returns integer
native mmr_fx_install_127a takes nothing returns integer
native mmr_fx_remove_bar takes integer unit returns integer
native mmr_fx_remove_decal takes integer id returns integer
native mmr_fx_remove_shader takes integer unit returns integer
native mmr_fx_reset_match takes nothing returns nothing
native mmr_fx_restore_unit_shader_d3d9 takes integer device returns nothing
native mmr_fx_set_bar takes integer desc returns integer
native mmr_fx_set_param takes string key, real value returns integer
native mmr_fx_set_shader_effect takes integer unit, integer effect, real intensity, real duration returns integer
native mmr_fx_shutdown takes nothing returns nothing
native mmr_fx_step_bars takes real dt, integer out, integer cap returns integer
native mmr_fx_step_texts takes real dt, integer out, integer cap returns integer
native mmr_inst_can_short_circuit_native takes nothing returns integer
native mmr_inst_get_stats_json takes integer buf, integer cap returns integer
native mmr_inst_init takes nothing returns integer
native mmr_inst_probe_vtf_support takes integer device returns integer
native mmr_inst_register_crowd_archetype takes integer archetype_id, integer desc returns integer
native mmr_inst_render_crowd_d3d9 takes integer device, integer view_proj_4x4 returns integer
native mmr_inst_render_projectiles_d3d9 takes integer device, integer view_proj_4x4 returns integer
native mmr_inst_reset_match takes nothing returns nothing
native mmr_inst_set_force_legacy_fallback takes integer enabled returns nothing
native mmr_inst_set_takeover_policy takes integer policy returns nothing
native mmr_inst_shutdown takes nothing returns nothing
native mmr_inst_submit_crowd takes integer archetype_id, integer instances, integer count returns integer
native mmr_inst_submit_projectiles takes integer items, integer count returns integer
native mmr_skin_chunk_free takes integer result returns nothing
native mmr_skin_chunk_mesh takes integer verts, integer vcount, integer indices, integer icount, integer max_bones_per_chunk, integer out_result returns integer
native mmr_spatial_bulk_sync_units takes integer units, integer count returns integer
native mmr_spatial_destroy_projectile takes integer id returns integer
native mmr_spatial_get_api_table takes nothing returns integer
native mmr_spatial_get_hit_event_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
native mmr_spatial_get_projectile_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
native mmr_spatial_get_stats_json takes integer buf, integer cap returns integer
native mmr_spatial_get_sync_checksum takes nothing returns integer
native mmr_spatial_get_unit_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
native mmr_spatial_init takes integer cfg returns integer
native mmr_spatial_pick_nearest_local takes real x, real y, integer out_handle returns integer
native mmr_spatial_query_circle_sync takes real x, real y, real radius, integer out_handles, integer cap returns integer
native mmr_spatial_query_cone_sync takes real x, real y, real radius, real angle, real arc, integer out_handles, integer cap returns integer
native mmr_spatial_query_local_readonly takes real x, real y, real radius, integer out_handles, integer cap returns integer
native mmr_spatial_query_rect_sync takes real x0, real y0, real x1, real y1, integer out_handles, integer cap returns integer
native mmr_spatial_rebuild_grid takes nothing returns nothing
native mmr_spatial_remove_unit takes integer handle_id returns integer
native mmr_spatial_reset_match takes nothing returns nothing
native mmr_spatial_shutdown takes nothing returns nothing
native mmr_spatial_spawn_projectile takes integer proj returns integer
native mmr_spatial_step_projectiles takes real dt, integer out_hits, integer max_hits returns integer
native mmr_spatial_upsert_unit takes integer unit returns integer
native mmr_sync_diag_begin_frame takes integer tick, integer rng_seed returns integer
native mmr_sync_diag_compare_peer_frame takes integer tick, integer peer_combined_hash64 returns integer
native mmr_sync_diag_end_frame takes integer game_checksum32, integer spatial_checksum64 returns integer
native mmr_sync_diag_export_snapshot_json takes integer buf, integer cap, integer last_n_frames returns integer
native mmr_sync_diag_get_stats takes integer out_stats returns nothing
native mmr_sync_diag_get_stats_json takes integer buf, integer cap returns integer
native mmr_sync_diag_init takes nothing returns integer
native mmr_sync_diag_is_enabled takes nothing returns integer
native mmr_sync_diag_record_event takes string tag, integer arg0, integer arg1, integer arg2 returns integer
native mmr_sync_diag_record_rng takes integer rng_value returns integer
native mmr_sync_diag_reset_match takes nothing returns nothing
native mmr_sync_diag_set_enabled takes integer enabled returns nothing
native mmr_sync_diag_shutdown takes nothing returns nothing
native w3ui_clear_textures takes nothing returns nothing
native w3ui_decode_image_test takes string path, integer out_w, integer out_h returns integer
native w3ui_get_backend takes nothing returns integer
native w3ui_get_perf_stats takes integer out_buf, integer buf_size returns integer
native w3ui_has_native_unit_reader takes nothing returns integer
native w3ui_init takes nothing returns integer
native w3ui_is_ready takes nothing returns integer
native w3ui_poll_event takes integer out_buf, integer buf_size returns integer
native w3ui_remove_window takes string win_id returns integer
native w3ui_screen_flash takes integer color_abgr, real duration, integer mode returns integer
native w3ui_set_cursor_json takes string cursor_json returns integer
native w3ui_set_cursor_pack_json takes string pack_json returns integer
native w3ui_set_font takes string font_path, real base_size returns integer
native w3ui_set_input_rects takes integer rects_xywh, integer count returns integer
native w3ui_set_minimap_camera takes real nx, real ny, real nw, real nh returns nothing
native w3ui_set_style_rounding takes real win_rounding, real frame_rounding returns nothing
native w3ui_set_theme_json takes string theme_json returns integer
native w3ui_set_tracked_units takes integer units, integer count returns integer
native w3ui_set_world_bar_style takes real hero_w, real hero_h, real unit_w, real unit_h, real mp_h, real trail_speed, integer hero_border_abgr returns nothing
native w3ui_shutdown takes nothing returns nothing
native w3ui_spawn_floating_text takes real wx, real wy, real wz, string text, integer color_abgr, real duration, integer crit returns integer
native w3ui_spawn_ui_particles takes real x, real y, integer count, integer color_abgr, real speed, real duration, integer style returns integer
native w3ui_submit_minimap_dots takes integer dots, integer count returns integer
native w3ui_submit_scene takes string scene_json returns integer
native w3ui_submit_world_bars takes integer bars, integer count returns integer
native w3ui_trigger_shake takes string win_id, real amplitude_px, real duration returns integer
native w3ui_upsert_window takes string win_id, string win_json returns integer
native w3ui_wants_mouse takes nothing returns integer
