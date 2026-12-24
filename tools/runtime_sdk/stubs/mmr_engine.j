// mmr_engine SDK stub
// SDK_VERSION: 0.1.0
// ABI_VERSION: 1
// CAPABILITIES: anim_hook, d3d9_hub, jass_vm_bridge, process_mutex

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
native mmr_engine_d3d9_get_device takes nothing returns integer
native mmr_engine_d3d9_is_ex takes nothing returns integer
native mmr_engine_d3d9_register_observer takes integer event_mask, integer priority, integer cb, integer user_data returns integer
native mmr_engine_d3d9_register_resource takes integer desc returns integer
native mmr_engine_d3d9_unregister_observer takes integer handle returns integer
native mmr_engine_d3d9_unregister_resource takes integer handle returns integer
native mmr_engine_get_abi_version takes nothing returns integer
native mmr_engine_get_capabilities takes nothing returns string
native mmr_engine_get_owner_info takes integer out_owner_kind, integer out_abi_version, integer out_pid returns integer
native mmr_engine_get_sdk_version takes nothing returns string
native mmr_engine_init takes nothing returns integer
native mmr_engine_is_initialized takes nothing returns integer
native mmr_engine_jass_parse_signature takes string sig, integer out_info returns integer
native mmr_engine_jass_reset_match takes nothing returns nothing
native mmr_engine_shutdown takes nothing returns nothing
