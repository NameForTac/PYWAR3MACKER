// mmr_engine SDK stub
// SDK_VERSION: 0.15.0
// ABI_VERSION: 1
// CAPABILITIES: abi_v1, advanced_lighting_intz_dof, anim_hook, anim_hook_visual_interp, asset_async_simd_bleed, asset_bcn_negotiation, audio_spsc_lockfree, audio_stream_bgm_3d, d3d9_gpu_profile, d3d9_hdr_aces_bloom, d3d9_hub, d3d9_instancing_vat, d3d9_intz_scene_depth, d3d9_planb_world_replace, d3d9_render_takeover, d3d9_split_compare, d3d9_stateguard_mask_opt, d3d9_timestamp_nonblocking, dual_runtime, dx11_host_aot_37, dx11_mode3_300fps_turbo, env_compat_127a, env_compat_deep_diag, hostless_boot, imgui_overlay, jass_vm_bridge, linear_hdr, loading_screen_prewarm, mdx_glb_blend_vat_bake, mmr_dominant_chain_e9, mmr_http_async_tls, mmr_japi_unified, mmr_sync_0x6b, modern_assets_zstd, modern_audio_miniaudio, modern_fx_decal_hud, modern_fx_post_process, mpak_v1, planb_3d_lut_cas, planb_distortion_map, planb_dual_kawase_bloom, planb_ssao_contact, planb_water_terrain2, process_mutex, py_host, py_ro_buffer_view, render_thread_watchdog, spatial_engine_v1, spatial_engine_v2_simd, spatial_zerocopy_pod32, sync_diag_diff, sync_fpu_guard, u3d_gpu_instancing, u3d_live_editor_u5, u3d_render_engine_u1, u3d_render_engine_u2, u3d_render_engine_u25_aot, u3d_render_engine_u3, u3d_render_engine_u4, va_guard_laa_trim, va_vault_pagefile_2gb, vat_pbr_multiclip_lod, vfx_modern_4in1, vfx_v2_nextgen, w3ui_dark_sanctuary_ext, w3ui_hidpi_telemetry_hud

native anim_hook_begin_bypass takes nothing returns nothing
native anim_hook_bind_handle_sprite takes integer handle_id, integer sprite_ptr returns nothing
native anim_hook_clear_all takes nothing returns nothing
native anim_hook_clear_all_visual_interps takes nothing returns nothing
native anim_hook_clear_visual_interp takes integer unit_handle returns integer
native anim_hook_end_bypass takes nothing returns nothing
native anim_hook_get_blocked_count takes nothing returns integer
native anim_hook_get_game_base takes nothing returns integer
native anim_hook_get_interp_applied_count takes nothing returns integer
native anim_hook_get_interp_count takes nothing returns integer
native anim_hook_get_passed_count takes nothing returns integer
native anim_hook_init takes nothing returns integer
native anim_hook_install_127a takes nothing returns integer
native anim_hook_install_rvas takes integer rva_set_anim_idx, integer rva_set_anim_tag, integer rva_handle_to_unit, integer sprite_offset returns integer
native anim_hook_is_active takes nothing returns integer
native anim_hook_is_interp_active takes nothing returns integer
native anim_hook_reset_unit_for_pool takes integer handle_id returns integer
native anim_hook_reset_units_for_pool_batch takes integer handle_ids, integer count returns integer
native anim_hook_set_managed_handle takes integer handle_id, integer managed returns integer
native anim_hook_set_managed_sprite takes integer sprite_ptr, integer managed returns integer
native anim_hook_set_visual_interp takes integer unit_handle, real x0, real y0, real z0, real x1, real y1, real z1, real duration_sec, integer use_z returns integer
native anim_hook_set_visual_interp_batch takes integer items, integer count returns integer
native anim_hook_shutdown takes nothing returns nothing
native mmr_asset_alpha_bleed_rgba32 takes integer pixels, integer width, integer height returns integer
native mmr_asset_async_poll_ready takes integer out_result returns integer
native mmr_asset_async_release_result takes integer result returns nothing
native mmr_asset_async_submit takes integer req returns integer
native mmr_asset_get_perf_stats_json takes integer buf, integer cap returns integer
native mmr_asset_get_pressure_level takes nothing returns integer
native mmr_asset_get_simd_tier takes nothing returns integer
native mmr_asset_select_gpu_format takes integer vendor_id, integer caps_flags, integer src_fmt returns integer
native mmr_asset_trim_memory takes integer pressure_level returns integer
native mmr_audio_bgm_play takes string path, integer fade_in_ms, integer loop_start_ms, integer loop_end_ms returns integer
native mmr_audio_bgm_stop takes integer fade_out_ms returns nothing
native mmr_audio_get_bus_volume takes integer bus returns real
native mmr_audio_get_diag_json takes integer buf, integer cap returns integer
native mmr_audio_get_stats takes integer out_stats returns nothing
native mmr_audio_init takes integer config returns integer
native mmr_audio_play_2d takes integer bus, string path, real volume, real pitch_min, real pitch_max, integer loop_ returns integer
native mmr_audio_play_3d takes integer bus, string path, real x, real y, real z, real min_dist, real max_dist, real volume, real pitch_min, real pitch_max, integer enable_distance_lpf returns integer
native mmr_audio_reset_match takes nothing returns nothing
native mmr_audio_set_3d_config takes integer rolloff_model, real rolloff_factor, real pan_spread returns integer
native mmr_audio_set_bus_lowpass takes integer bus, real cutoff_hz returns integer
native mmr_audio_set_bus_mute takes integer bus, integer muted returns integer
native mmr_audio_set_bus_volume takes integer bus, real volume returns integer
native mmr_audio_set_listener takes real x, real y, real z, real fx, real fy, real fz, real ux, real uy, real uz returns integer
native mmr_audio_set_voice_position takes integer voice_id, real x, real y, real z returns integer
native mmr_audio_shutdown takes nothing returns nothing
native mmr_audio_stop_voice takes integer voice_id returns integer
native mmr_audio_trim_memory takes integer pressure_level returns integer
native mmr_d3d9_get_gpu_profile_json takes integer buf, integer cap returns integer
native mmr_d3d9_get_pipeline_stats_json takes integer buf, integer cap returns integer
native mmr_d3d9_get_takeover_mode takes nothing returns integer
native mmr_d3d9_hub_get_depth_capture_stats takes integer out_active, integer out_d3dfmt, integer out_w, integer out_h returns integer
native mmr_d3d9_hub_get_evict_managed_count takes nothing returns integer
native mmr_d3d9_hub_get_gpu_timing takes integer out_timing returns integer
native mmr_d3d9_hub_get_render_write_violations takes nothing returns integer
native mmr_d3d9_hub_is_in_render_phase takes nothing returns integer
native mmr_d3d9_hub_publish_render_snapshot takes integer snap, integer instances, integer instance_count returns integer
native mmr_d3d9_hub_register_trim_handler takes integer cb, integer user_data returns integer
native mmr_d3d9_hub_request_memory_trim takes integer pressure_level returns integer
native mmr_d3d9_hub_reset_match takes nothing returns nothing
native mmr_d3d9_hub_set_depth_capture_enabled takes integer enabled returns integer
native mmr_d3d9_hub_set_trim_throttle_ms takes integer throttle_ms returns nothing
native mmr_d3d9_hub_unregister_trim_handler takes integer handle_ returns integer
native mmr_d3d9_set_split_compare takes real split_x returns integer
native mmr_d3d9_set_takeover_mode takes integer mode returns integer
native mmr_engine_bake_glb_vat_archetype takes integer archetype_id, integer glb_bytes, integer glb_len, integer mesh_index, integer seq_index, real sample_fps, integer max_frames returns integer
native mmr_engine_bake_glb_vat_multi_clip takes integer archetype_id, integer glb_bytes, integer glb_size, integer clip_indices, integer clip_count, integer frames_per_clip, integer flags returns integer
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
native mmr_engine_get_telemetry_json takes integer buf, integer cap returns integer
native mmr_engine_init takes nothing returns integer
native mmr_engine_is_initialized takes nothing returns integer
native mmr_engine_japi_api_count takes nothing returns integer
native mmr_engine_japi_get_tick_interval takes nothing returns real
native mmr_engine_japi_has_api takes string func_name returns integer
native mmr_engine_japi_install_127a takes nothing returns integer
native mmr_engine_japi_slk_load_binary takes integer buf, integer size, integer has_level_col returns integer
native mmr_engine_jass_parse_signature takes string sig, integer out_info returns integer
native mmr_engine_jass_reset_match takes nothing returns nothing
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
native mmr_env_detect takes nothing returns integer
native mmr_env_get_compat_json takes integer buf, integer cap returns integer
native mmr_env_get_deep_diag_json takes integer buf, integer cap returns integer
native mmr_env_get_flags takes nothing returns integer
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
native mmr_fx_adv_remove_point_light takes integer light_id returns integer
native mmr_fx_adv_render_d3d9 takes integer device, real dt returns integer
native mmr_fx_adv_reset_match takes nothing returns nothing
native mmr_fx_adv_set_config takes integer cfg returns integer
native mmr_fx_adv_set_force_depth_tier takes integer tier returns nothing
native mmr_fx_adv_set_point_light takes integer light returns integer
native mmr_fx_adv_shutdown takes nothing returns nothing
native mmr_fx_apply_unit_shader_d3d9 takes integer device, integer unit, real time_sec returns integer
native mmr_fx_bind_shader takes integer state returns integer
native mmr_fx_get_param takes string key, integer out_value returns integer
native mmr_fx_get_stats_json takes integer buf, integer cap returns integer
native mmr_fx_get_v050_config takes integer out_cfg returns integer
native mmr_fx_get_v050_stats_json takes integer buf, integer cap returns integer
native mmr_fx_init takes integer height, integer height_ctx, integer draw, integer draw_ctx returns integer
native mmr_fx_install_127a takes nothing returns integer
native mmr_fx_load_lut_strip_memory takes integer rgba_256x16, integer byte_len returns integer
native mmr_fx_register_decal_texture_memory takes string tag, integer bytes_ptr, integer byte_len returns integer
native mmr_fx_remove_bar takes integer unit returns integer
native mmr_fx_remove_decal takes integer id returns integer
native mmr_fx_remove_shader takes integer unit returns integer
native mmr_fx_reset_match takes nothing returns nothing
native mmr_fx_restore_unit_shader_d3d9 takes integer device returns nothing
native mmr_fx_set_active_unit_context takes integer unit_id returns nothing
native mmr_fx_set_bar takes integer desc returns integer
native mmr_fx_set_decal_style takes integer style returns integer
native mmr_fx_set_param takes string key, real value returns integer
native mmr_fx_set_shader_effect takes integer unit, integer effect, real intensity, real duration returns integer
native mmr_fx_set_v050_config takes integer cfg returns integer
native mmr_fx_shutdown takes nothing returns nothing
native mmr_fx_step_bars takes real dt, integer out, integer cap returns integer
native mmr_fx_step_texts takes real dt, integer out, integer cap returns integer
native mmr_fx_submit_distortion_quad takes real x, real y, real z, real radius, real strength, real dir_x, real dir_y, integer flags returns integer
native mmr_http_cancel takes integer req_id returns integer
native mmr_http_flush takes integer max_wait_ms returns integer
native mmr_http_get_stats_json takes integer buf, integer cap returns integer
native mmr_http_get_status takes integer req_id, integer out_meta returns integer
native mmr_http_init takes integer cfg returns integer
native mmr_http_poll_ready takes integer out_req_id returns integer
native mmr_http_read_response_body takes integer req_id, integer out_buf, integer out_cap returns integer
native mmr_http_read_response_headers takes integer req_id, integer out_buf, integer out_cap returns integer
native mmr_http_release takes integer req_id returns integer
native mmr_http_reset_match takes nothing returns nothing
native mmr_http_set_allowed_hosts takes string csv_hosts returns integer
native mmr_http_set_config takes integer cfg returns integer
native mmr_http_shutdown takes nothing returns nothing
native mmr_http_submit takes string method, string url, string headers_utf8, integer body, integer body_len, integer timeout_ms, integer flags returns integer
native mmr_inline_hook_get_chained_install_count takes nothing returns integer
native mmr_inline_hook_get_non_lifo_bypass_count takes nothing returns integer
native mmr_inst_bake_vat_from_frames takes integer archetype_id, integer base_pos_norm_uv, integer vert_count, integer indices, integer idx_count, integer baked_frames_xyz, integer frame_count, real duration_sec returns integer
native mmr_inst_can_short_circuit_native takes nothing returns integer
native mmr_inst_clear_short_circuit_sigs takes nothing returns nothing
native mmr_inst_clear_short_circuit_zones takes nothing returns nothing
native mmr_inst_get_stats_json takes integer buf, integer cap returns integer
native mmr_inst_init takes nothing returns integer
native mmr_inst_probe_vtf_support takes integer device returns integer
native mmr_inst_register_crowd_archetype takes integer archetype_id, integer desc returns integer
native mmr_inst_register_short_circuit_sig takes integer sig returns integer
native mmr_inst_register_short_circuit_zone takes integer zone_id, real x, real y, real z, real radius returns integer
native mmr_inst_register_texture_memory takes string tag, integer bytes_ptr, integer byte_len returns integer
native mmr_inst_render_crowd_d3d9 takes integer device, integer view_proj_4x4 returns integer
native mmr_inst_render_projectiles_d3d9 takes integer device, integer view_proj_4x4 returns integer
native mmr_inst_reset_match takes nothing returns nothing
native mmr_inst_set_archetype_clips takes integer archetype_id, integer clips, integer clip_count returns integer
native mmr_inst_set_archetype_lod_mesh takes integer archetype_id, integer lod_level, integer verts, integer vcount, integer indices, integer icount returns integer
native mmr_inst_set_archetype_material takes integer desc returns integer
native mmr_inst_set_cull_lod_config takes integer enable_cull, real lod1_dist, real lod2_dist, real lod3_dist, real max_cull_dist returns integer
native mmr_inst_set_force_legacy_fallback takes integer enabled returns nothing
native mmr_inst_set_projectile_style takes integer style returns integer
native mmr_inst_set_takeover_policy takes integer policy returns nothing
native mmr_inst_shutdown takes nothing returns nothing
native mmr_inst_submit_crowd takes integer archetype_id, integer instances, integer count returns integer
native mmr_inst_submit_crowd_raw32 takes integer archetype_id, integer pod32_ptr, integer count returns integer
native mmr_inst_submit_projectiles takes integer items, integer count returns integer
native mmr_inst_trim_memory takes integer pressure_level returns integer
native mmr_inst_unregister_crowd_archetype takes integer archetype_id returns integer
native mmr_inst_unregister_texture takes integer tex_id returns integer
native mmr_japi_get_host_policy takes nothing returns integer
native mmr_japi_is_defer_effective takes nothing returns integer
native mmr_japi_set_host_policy takes integer mode returns integer
native mmr_japi_should_defer_to_host takes string func_name returns integer
native mmr_japi_snapshot_collect_units takes integer handles, integer count, integer out_buf, integer out_cap returns integer
native mmr_japi_snapshot_collect_units_ex takes integer handles, integer count, integer out_buf, integer out_cap, integer out_valid_count returns integer
native mmr_japi_snapshot_is_live_mode takes nothing returns integer
native mmr_japi_snapshot_set_mock_reader takes integer reader, integer user_data returns nothing
native mmr_japi_sync_get_stats_json takes integer buf, integer cap returns integer
native mmr_japi_sync_rx_packet_raw takes integer sender_slot, string cache_name, string mission_key, string key, integer val returns integer
native mmr_japi_sync_send_bytes takes string key, integer data, integer byte_len, integer priority returns integer
native mmr_japi_sync_set_rx_callback takes integer cb, integer user_data returns nothing
native mmr_japi_sync_tick_flush takes nothing returns integer
native mmr_mdx_bake_multi_clip_bone_vat takes integer model, integer clip_indices, integer clip_count, integer frames_per_clip, integer out_mat3x4_frames, integer max_floats, integer out_bone_count, integer out_total_frames returns integer
native mmr_mdx_cull_and_lod_batch takes integer frustum_planes, integer camera_xyz, integer lod_dist_sq, real max_cull_dist_sq, integer aabbs_6f, integer count, integer out_lod_tier returns integer
native mmr_mdx_destroy takes integer model returns nothing
native mmr_mdx_eval_lod_q16_batch takes integer cam_x_q16, integer cam_y_q16, integer cam_z_q16, integer thresholds_sq_q16, integer max_cull_dist_sq_q16, integer positions_xyz_q16, integer count, integer out_lod_tier returns integer
native mmr_mdx_eval_pose_blend takes integer model, integer seq_a, real time_a_ms, integer seq_b, real time_b_ms, real blend_alpha, integer out_mat4x4, integer max_bones returns integer
native mmr_mdx_eval_skinned_mesh_blend takes integer model, integer mesh_index, integer seq_a, real time_a_ms, integer seq_b, real time_b_ms, real blend_alpha, integer out_xyz_3f, integer max_verts returns integer
native mmr_mdx_get_material_textures takes integer model, integer material_index, integer out_diffuse_tex, integer out_normal_tex, integer out_emissive_tex, integer out_base_color returns integer
native mmr_mdx_get_merged_mesh_geometry takes integer model, integer out_pos_norm_uv, integer max_verts, integer out_vert_count, integer out_indices, integer max_indices, integer out_index_count, integer out_primary_tex_index returns integer
native mmr_mdx_get_mesh_geometry takes integer model, integer mesh_index, integer out_pos_norm_uv, integer max_verts, integer out_vert_count, integer out_indices, integer max_indices, integer out_index_count returns integer
native mmr_mdx_parse_memory takes integer data, integer byte_len, integer out_model returns integer
native mmr_py_host_create_ro_buffer_view takes string buf_name, integer ptr, integer byte_size, integer elem_size, integer elem_count, string fmt_code returns integer
native mmr_py_host_get_mem_stats_json takes integer buf, integer cap returns integer
native mmr_py_host_trim_memory takes integer pressure_level returns integer
native mmr_re_animator_set_bool takes nothing returns integer
native mmr_re_animator_set_controller_json takes nothing returns integer
native mmr_re_animator_set_float takes nothing returns integer
native mmr_re_animator_trigger takes nothing returns integer
native mmr_re_camera_create takes nothing returns integer
native mmr_re_camera_set_desc takes nothing returns integer
native mmr_re_camera_set_target_rt takes nothing returns integer
native mmr_re_destroy_handle takes nothing returns integer
native mmr_re_exec_json takes nothing returns integer
native mmr_re_feature_create takes nothing returns integer
native mmr_re_feature_set_desc takes nothing returns integer
native mmr_re_feature_set_enabled takes nothing returns integer
native mmr_re_get_abi_version takes nothing returns integer
native mmr_re_get_c_api_table takes nothing returns integer
native mmr_re_get_stats_json takes nothing returns integer
native mmr_re_go_bind_war3_unit takes nothing returns integer
native mmr_re_go_create takes nothing returns integer
native mmr_re_go_set_active takes nothing returns integer
native mmr_re_go_set_layer takes nothing returns integer
native mmr_re_init_headless takes nothing returns integer
native mmr_re_is_ready takes nothing returns integer
native mmr_re_light_remove takes nothing returns integer
native mmr_re_light_set takes nothing returns integer
native mmr_re_load_scene_json takes nothing returns integer
native mmr_re_material_clone takes nothing returns integer
native mmr_re_material_create takes nothing returns integer
native mmr_re_material_set_float takes nothing returns integer
native mmr_re_material_set_keyword takes nothing returns integer
native mmr_re_material_set_shader takes nothing returns integer
native mmr_re_material_set_state takes nothing returns integer
native mmr_re_material_set_texture takes nothing returns integer
native mmr_re_material_set_vec4 takes nothing returns integer
native mmr_re_mesh_create_raw takes nothing returns integer
native mmr_re_mesh_find_primitive takes nothing returns integer
native mmr_re_mesh_load_glb takes nothing returns integer
native mmr_re_mpb_clear takes nothing returns integer
native mmr_re_mpb_create takes nothing returns integer
native mmr_re_mpb_set_float takes nothing returns integer
native mmr_re_mpb_set_texture takes nothing returns integer
native mmr_re_mpb_set_vec4 takes nothing returns integer
native mmr_re_particle_clear takes nothing returns integer
native mmr_re_particle_emit takes nothing returns integer
native mmr_re_particle_set_json takes nothing returns integer
native mmr_re_renderer_set_flags takes nothing returns integer
native mmr_re_renderer_set_material takes nothing returns integer
native mmr_re_renderer_set_mesh takes nothing returns integer
native mmr_re_renderer_set_mpb takes nothing returns integer
native mmr_re_rt_create takes nothing returns integer
native mmr_re_rt_get_texture takes nothing returns integer
native mmr_re_rt_get_ui_tex_id takes nothing returns integer
native mmr_re_shader_create_from_file takes nothing returns integer
native mmr_re_shader_create_from_mmrs takes nothing returns integer
native mmr_re_shader_create_from_source takes nothing returns integer
native mmr_re_shader_find_builtin takes nothing returns integer
native mmr_re_shader_get_last_error takes nothing returns integer
native mmr_re_shader_get_reflection_json takes nothing returns integer
native mmr_re_shader_reload takes nothing returns integer
native mmr_re_shader_reload_mmrs takes nothing returns integer
native mmr_re_shutdown_headless takes nothing returns integer
native mmr_re_submit_batch takes nothing returns integer
native mmr_re_terrain_set_layer_json takes nothing returns integer
native mmr_re_texture_create_rgba takes nothing returns integer
native mmr_re_texture_load takes nothing returns integer
native mmr_re_trail_clear takes nothing returns integer
native mmr_re_trail_set_json takes nothing returns integer
native mmr_re_transform_get_world takes nothing returns integer
native mmr_re_transform_set takes nothing returns integer
native mmr_re_transform_set_parent takes nothing returns integer
native mmr_re_unload_scene takes nothing returns integer
native mmr_re_volume_create takes nothing returns integer
native mmr_re_volume_get_resolved_json takes nothing returns integer
native mmr_re_volume_set_bounds takes nothing returns integer
native mmr_re_volume_set_profile_json takes nothing returns integer
native mmr_skin_chunk_free takes integer result returns nothing
native mmr_skin_chunk_mesh takes integer verts, integer vcount, integer indices, integer icount, integer max_bones_per_chunk, integer out_result returns integer
native mmr_spatial_bulk_sync_units takes integer units, integer count returns integer
native mmr_spatial_destroy_projectile takes integer id returns integer
native mmr_spatial_export_render_instances takes integer out_instances, integer max_instances returns integer
native mmr_spatial_export_render_instances_32b takes integer out_pod32, integer max_count, integer archetype_filter returns integer
native mmr_spatial_export_render_instances_32b_interp takes integer out_pod32, integer max_count, integer archetype_filter, real alpha returns integer
native mmr_spatial_export_render_instances_interp takes integer out_instances, integer max_instances, real alpha returns integer
native mmr_spatial_get_api_table takes nothing returns integer
native mmr_spatial_get_hit_event_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
native mmr_spatial_get_perf_stats takes integer out_stats returns integer
native mmr_spatial_get_perf_stats_json takes integer buf, integer cap returns integer
native mmr_spatial_get_projectile_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
native mmr_spatial_get_render_instance_buffer takes integer out_ptr, integer out_count, integer out_stride returns integer
native mmr_spatial_get_simd_mode takes nothing returns integer
native mmr_spatial_get_stats_json takes integer buf, integer cap returns integer
native mmr_spatial_get_sync_checksum takes nothing returns integer
native mmr_spatial_get_unit_buffer takes integer out_ptr, integer out_stride, integer out_capacity returns integer
native mmr_spatial_init takes integer cfg returns integer
native mmr_spatial_mark_unit_teleport takes integer entity_id returns integer
native mmr_spatial_pick_nearest_local takes real x, real y, integer out_handle returns integer
native mmr_spatial_query_circle_sync takes real x, real y, real radius, integer out_handles, integer cap returns integer
native mmr_spatial_query_cone takes integer cx_q16, integer cy_q16, integer radius_q16, integer yaw_q16, integer half_angle_q16, integer team_mask, integer exclude_entity, integer filter_flags, integer out_hits, integer max_hits returns integer
native mmr_spatial_query_cone_sync takes real x, real y, real radius, real angle, real arc, integer out_handles, integer cap returns integer
native mmr_spatial_query_local_readonly takes real x, real y, real radius, integer out_handles, integer cap returns integer
native mmr_spatial_query_obb takes integer cx_q16, integer cy_q16, integer half_len_q16, integer half_wid_q16, integer yaw_q16, integer team_mask, integer exclude_entity, integer filter_flags, integer out_hits, integer max_hits returns integer
native mmr_spatial_query_radius_batch takes integer queries, integer query_count, integer out_hits, integer max_total_hits returns integer
native mmr_spatial_query_rect_sync takes real x0, real y0, real x1, real y1, integer out_handles, integer cap returns integer
native mmr_spatial_rebuild_grid takes nothing returns nothing
native mmr_spatial_remove_unit takes integer handle_id returns integer
native mmr_spatial_reset_match takes nothing returns nothing
native mmr_spatial_set_simd_mode takes integer enable returns integer
native mmr_spatial_shutdown takes nothing returns nothing
native mmr_spatial_spawn_projectile takes integer proj returns integer
native mmr_spatial_step_projectiles takes real dt, integer out_hits, integer max_hits returns integer
native mmr_spatial_step_projectiles_batch takes integer projs, integer proj_count, integer dt_q16, integer out_hits, integer max_hits, integer out_state_hash returns integer
native mmr_spatial_step_projectiles_ccd takes integer projs, integer proj_count, integer dt_q16, integer out_hits, integer max_hits, integer out_state_hash returns integer
native mmr_spatial_step_units_kinematics_batch takes integer units, integer count, integer params, integer out_state_hash returns integer
native mmr_spatial_sweep_move takes integer mover_entity_id, integer start_x_q16, integer start_y_q16, integer dx_q16, integer dy_q16, integer radius_q16, integer unit_team_mask, integer sweep_flags, integer obstacles, integer obstacle_count, integer terrain_cb, integer terrain_user_data, integer out_result returns integer
native mmr_spatial_upsert_unit takes integer unit returns integer
native mmr_sync_assert_sim_thread takes string op_name returns integer
native mmr_sync_beacon_decode takes integer in_buf, integer in_len, integer out_beacon returns integer
native mmr_sync_beacon_encode takes integer beacon, integer out_buf, integer out_cap returns integer
native mmr_sync_diag_begin_frame takes integer tick, integer rng_seed returns integer
native mmr_sync_diag_compare_peer_frame takes integer tick, integer peer_combined_hash64 returns integer
native mmr_sync_diag_compare_peer_frame_ex takes integer tick, integer peer_combined_hash64, integer peer_rng_hash64, integer peer_rng_calls returns integer
native mmr_sync_diag_end_frame takes integer game_checksum32, integer spatial_checksum64 returns integer
native mmr_sync_diag_export_snapshot_json takes integer buf, integer cap, integer last_n_frames returns integer
native mmr_sync_diag_get_divergence_info takes integer out_info, integer struct_size returns integer
native mmr_sync_diag_get_divergence_json takes integer buf, integer cap returns integer
native mmr_sync_diag_get_local_slot takes nothing returns integer
native mmr_sync_diag_get_stats takes integer out_stats returns nothing
native mmr_sync_diag_get_stats_ex takes integer out_stats, integer struct_size returns integer
native mmr_sync_diag_get_stats_json takes integer buf, integer cap returns integer
native mmr_sync_diag_ingest_peer_beacon takes integer sender_slot, integer buf16, integer byte_len returns integer
native mmr_sync_diag_init takes nothing returns integer
native mmr_sync_diag_is_enabled takes nothing returns integer
native mmr_sync_diag_record_event takes string tag, integer arg0, integer arg1, integer arg2 returns integer
native mmr_sync_diag_record_local_beacon takes integer frame_idx, integer state_hash, integer rng_lo, integer entity_count, integer flags returns integer
native mmr_sync_diag_record_rng takes integer rng_value returns integer
native mmr_sync_diag_reset_match takes nothing returns nothing
native mmr_sync_diag_root_cause_name takes integer cause_code returns string
native mmr_sync_diag_set_enabled takes integer enabled returns nothing
native mmr_sync_diag_set_local_slot takes integer local_slot returns integer
native mmr_sync_diag_shutdown takes nothing returns nothing
native mmr_sync_enter_det_tick takes integer out_prev returns integer
native mmr_sync_is_render_thread_phase takes nothing returns integer
native mmr_sync_leave_det_tick takes integer prev returns nothing
native mmr_sync_set_render_thread_phase takes integer in_render returns nothing
native mmr_va_guard_alloc_high takes integer size returns integer
native mmr_va_guard_free_high takes integer ptr returns nothing
native mmr_va_guard_get_level takes nothing returns integer
native mmr_va_guard_get_stats_json takes integer buf, integer cap returns integer
native mmr_va_guard_init takes nothing returns integer
native mmr_va_guard_is_laa takes nothing returns integer
native mmr_va_guard_register_trim_cb takes string name, integer cb, integer ctx returns integer
native mmr_va_guard_reset_match takes nothing returns nothing
native mmr_va_guard_shutdown takes nothing returns nothing
native mmr_va_guard_tick_fast takes nothing returns integer
native mmr_va_guard_unregister_trim_cb takes string name returns integer
native mmr_va_vault_free takes integer vault_handle returns integer
native mmr_va_vault_get_size takes integer vault_handle returns integer
native mmr_va_vault_get_stats_json takes integer buf, integer cap returns integer
native mmr_va_vault_put takes integer data, integer byte_size, integer lifetime returns integer
native mmr_va_vault_read takes integer vault_handle, integer rel_offset, integer dst, integer byte_len returns integer
native mmr_va_vault_trim_memory takes integer pressure_level returns integer
native mmr_vfx_beam_set_bezier takes integer beam_id, real ctrl_x, real ctrl_y, real ctrl_z, real taper_end, real ghost_fade_sec returns integer
native mmr_vfx_beam_update_endpoints takes integer beam_id, real sx, real sy, real sz, real ex, real ey, real ez returns integer
native mmr_vfx_clear_all takes nothing returns nothing
native mmr_vfx_emitter_burst takes integer emitter_id, integer count returns integer
native mmr_vfx_emitter_set_ext takes integer ext returns integer
native mmr_vfx_emitter_set_transform takes integer emitter_id, real x, real y, real z, real yaw returns integer
native mmr_vfx_get_stats_json takes integer buf, integer cap returns integer
native mmr_vfx_load_asset_memory takes string tag, integer bytes_ptr, integer byte_len returns integer
native mmr_vfx_register_texture_memory takes string tag, integer bytes_ptr, integer byte_len returns integer
native mmr_vfx_ribbon_create takes integer desc returns integer
native mmr_vfx_ribbon_destroy takes integer ribbon_id returns integer
native mmr_vfx_ribbon_push_blade takes integer ribbon_id, real base_x, real base_y, real base_z, real tip_x, real tip_y, real tip_z returns integer
native mmr_vfx_ribbon_push_point takes integer ribbon_id, real x, real y, real z, real width_override returns integer
native mmr_vfx_ribbon_push_sample takes integer ribbon_id, real ax, real ay, real az, real bx, real by, real bz, real width_override returns integer
native mmr_vfx_set_auto_light_enabled takes integer enabled returns integer
native mmr_vfx_set_distortion_enabled takes integer enabled returns integer
native mmr_vfx_set_terrain_height_enabled takes integer enabled returns integer
native mmr_vfx_spawn_asset takes integer asset_id, real x, real y, real z, real yaw, real scale returns integer
native mmr_vfx_spawn_beam takes integer desc returns integer
native mmr_vfx_spawn_chain_lightning takes integer desc returns integer
native mmr_vfx_spawn_emitter takes integer desc returns integer
native mmr_vfx_spawn_particles takes integer desc, integer count returns integer
native mmr_vfx_spawn_ring takes integer desc returns integer
native mmr_vfx_stop_asset_instance takes integer instance_id returns integer
native mmr_vfx_stop_beam takes integer beam_id returns integer
native mmr_vfx_stop_emitter takes integer emitter_id returns integer
native mmr_vfx_stop_ring takes integer ring_id returns integer
native mmr_vfx_trim_memory takes integer pressure_level returns integer
native mmr_vfx_unload_asset takes integer asset_id returns integer
native mmr_vfx_unregister_texture takes integer tex_id returns integer
native mmr_w3ui_get_perf_hud_visible takes nothing returns integer
native mmr_w3ui_reset_match_state takes nothing returns nothing
native mmr_w3ui_set_perf_hud_hotkey takes integer vk_code returns integer
native mmr_w3ui_set_perf_hud_visible takes integer visible returns integer
native mmr_w3ui_trim_memory takes integer pressure_level returns integer
native w3ui_clear_floating_texts takes nothing returns nothing
native w3ui_clear_textures takes nothing returns nothing
native w3ui_clear_world_custom_draw_slot takes integer slot returns nothing
native w3ui_clear_world_height_patch takes nothing returns nothing
native w3ui_clear_world_indicator takes nothing returns nothing
native w3ui_clear_world_indicator_slot takes integer slot returns nothing
native w3ui_clear_world_pins takes nothing returns nothing
native w3ui_decode_image_test takes string path, integer out_w, integer out_h returns integer
native w3ui_get_backend takes nothing returns integer
native w3ui_get_perf_stats takes integer out_buf, integer buf_size returns integer
native w3ui_has_native_unit_reader takes nothing returns integer
native w3ui_init takes nothing returns integer
native w3ui_is_ready takes nothing returns integer
native w3ui_poll_event takes integer out_buf, integer buf_size returns integer
native w3ui_preload_textures takes string utf8_json_array returns integer
native w3ui_register_world_label takes integer label_id, string utf8_text, string bg_texture, integer text_col_abgr, integer border_col_abgr returns nothing
native w3ui_remove_window takes string win_id returns integer
native w3ui_remove_world_pin takes integer pin_id returns nothing
native w3ui_screen_flash takes integer color_abgr, real duration, integer mode returns integer
native w3ui_set_blocked_hotkeys takes integer vk_list, integer count returns integer
native w3ui_set_chat_open takes integer is_open returns nothing
native w3ui_set_cursor_json takes string cursor_json returns integer
native w3ui_set_cursor_pack_json takes string pack_json returns integer
native w3ui_set_floating_text_style takes real scale_normal, real scale_crit, real scale_minor, real outline_px, real crit_outline_px, real gravity, real rise_speed, real spread_scale, real fade_start, integer max_active, integer crowd_threshold, integer crit_glow_u32 returns nothing
native w3ui_set_font takes string font_path, real base_size returns integer
native w3ui_set_input_rects takes integer rects_xywh, integer count returns integer
native w3ui_set_minimap_camera takes real nx, real ny, real nw, real nh returns nothing
native w3ui_set_space_focus_enabled takes integer enabled returns nothing
native w3ui_set_style_rounding takes real win_rounding, real frame_rounding returns nothing
native w3ui_set_theme_json takes string theme_json returns integer
native w3ui_set_tracked_units takes integer units, integer count returns integer
native w3ui_set_world_bar_style takes real hero_w, real hero_h, real unit_w, real unit_h, real mp_h, real trail_speed, integer hero_border_abgr returns nothing
native w3ui_set_world_bar_tiers_json takes string utf8_json returns integer
native w3ui_set_world_click_capture takes integer mode returns nothing
native w3ui_set_world_custom_bin_slot takes integer slot, integer cmds, integer cmd_count, integer pts, integer pt_count, integer str_blob, integer str_blob_len returns integer
native w3ui_set_world_custom_draw_slot takes integer slot, string utf8_json returns integer
native w3ui_set_world_height_patch takes real min_x, real min_y, real step, integer cols, integer rows, integer heights returns integer
native w3ui_set_world_indicator takes integer kind, real ox, real oy, real oz, real tx, real ty, real tz, real radius, real param, integer color_u32 returns nothing
native w3ui_set_world_indicator_slot takes integer slot, integer kind, real ox, real oy, real oz, real tx, real ty, real tz, real radius, real param, integer color_u32 returns nothing
native w3ui_set_world_pin_style takes real font_scale, real pad_x, real pad_y, real rounding, real top_accent_h, integer bg_u32, integer hover_bg_u32, integer hover_border_u32, integer anti_overlap, integer max_overlap_layers, string default_bg_texture returns nothing
native w3ui_set_world_wheel_capture takes integer enabled returns nothing
native w3ui_shutdown takes nothing returns nothing
native w3ui_spawn_floating_text takes real wx, real wy, real wz, string text, integer color_abgr, real duration, integer crit returns integer
native w3ui_spawn_floating_text_ex takes real wx, real wy, real wz, string utf8_text, integer color_u32, real duration_sec, integer flags, real scale_override, real vx, real vy, real vz, real gravity_override, integer glow_u32 returns integer
native w3ui_spawn_ui_particles takes real x, real y, integer count, integer color_abgr, real speed, real duration, integer style returns integer
native w3ui_submit_minimap_dots takes integer dots, integer count returns integer
native w3ui_submit_scene takes string scene_json returns integer
native w3ui_submit_world_bars takes integer bars, integer count returns integer
native w3ui_trigger_shake takes string win_id, real amplitude_px, real duration returns integer
native w3ui_upsert_window takes string win_id, string win_json returns integer
native w3ui_upsert_world_pin takes integer pin_id, real wx, real wy, real wz, string utf8_text, string bg_texture, integer text_col_abgr, integer border_col_abgr returns nothing
native w3ui_upsert_world_pin_ex takes integer pin_id, real wx, real wy, real wz, string utf8_text, string bg_texture, string icon_texture, string action_str, integer text_col_abgr, integer border_col_abgr, real scale_override returns nothing
native w3ui_wants_mouse takes nothing returns integer
