---@meta

---@class mmr_engine
---@field SDK_VERSION string
---@field ABI_VERSION integer
---@field CAPABILITIES string[]
local mmr_engine = {}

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

---@return nil
function mmr_engine.mmr_engine_shutdown() end

return mmr_engine