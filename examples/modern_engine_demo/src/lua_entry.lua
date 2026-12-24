-- MMR Engine 官方 5 分钟起步 Demo（Lua 5.5.1 运行时入口）
-- 依赖 tools/runtime_sdk/stubs_zh/mmr_engine.lua 提供 LuaLS 静态智能提示。

---@type mmr_engine
local mmr_engine = _G.mmr_engine or package.loaded["mmr_engine"]
if type(mmr_engine) ~= "table" then
    -- 脱离 32 位 War3 宿主离线单测时的安全兜底桩，参数签名与 abi_manifest.json 100% 对齐
    mmr_engine = {
        mmr_fx_set_param = function(_key, _value) return 1 end,
        mmr_audio_set_bus_volume = function(_bus, _volume) return 0 end,
        mmr_audio_bgm_play = function(_path, _fade_in_ms, _loop_start_ms, _loop_end_ms) return 0 end,
        mmr_sync_diag_set_enabled = function(_enabled) end,
        mmr_spatial_query_circle_sync = function(_x, _y, _radius, _out_handles, _cap) return 0 end,
        mmr_spatial_query_local_readonly = function(_x, _y, _radius, _out_handles, _cap) return 0 end,
        mmr_engine_reset_match_full = function() return 0x1F end,
    }
end

---@return boolean
function init_demo()
    mmr_engine.mmr_fx_set_param("bloom_intensity", 0.75)
    mmr_engine.mmr_audio_set_bus_volume(2, 0.85)
    mmr_engine.mmr_audio_bgm_play("music/demo.ogg", 250, 0, 0)
    mmr_engine.mmr_sync_diag_set_enabled(1)
    return true
end

---@param dt number|nil
---@param out_handles_ptr integer|nil
---@param cap integer|nil
---@return table
function tick_demo(dt, out_handles_ptr, cap)
    dt = dt or 0.01
    out_handles_ptr = out_handles_ptr or 0
    cap = cap or 64
    -- 同步逻辑必须走 *_sync 接口；本地 UI/悬停查询必须走 local_readonly 分道以防联机异步
    return {
        sync = mmr_engine.mmr_spatial_query_circle_sync(0.0, 0.0, 256.0, out_handles_ptr, cap),
        local_readonly = mmr_engine.mmr_spatial_query_local_readonly(0.0, 0.0, 64.0, out_handles_ptr, cap),
        dt = dt,
    }
end

---@return boolean
function on_hot_reload()
    return true
end

---@return integer
function reset_demo()
    return mmr_engine.mmr_engine_reset_match_full()
end

return {
    init_demo = init_demo,
    tick_demo = tick_demo,
    on_hot_reload = on_hot_reload,
    reset_demo = reset_demo,
}
