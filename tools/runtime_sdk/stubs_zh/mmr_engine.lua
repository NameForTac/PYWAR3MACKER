---@meta
---@alias MmrFxParamKey
---| "csm_shadow_strength"
---| "pbr_strength"
---| "aa_mode"
---| "aa_strength"
---| "shadow_quality"
---| "grass_density"
---| "volumetric_light"
---| "water_reflection"
---| "agx_tonemap"
---@class MmrV060Telemetry
---@field csm_active boolean CSM active flag
---@field csm_casters integer CSM caster count >= 0
---@field pbr_stage1_ready boolean PBR Stage 1 ready flag
---@field aa_mode integer AA mode 0..3
---@field grass_instances integer Grass instance count >= 0

-- MMR Engine SDK v0.15.2 (ABI v1) LuaLS 中文类型提示包
---@class mmr_engine
---@field SDK_VERSION string
---@field ABI_VERSION integer
---@field CAPABILITIES string[]
local mmr_engine = {}

--- ==================== D3D9Hub：D3D9 设备中心、GPU 画像与渲染接管 ====================
--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query D3D9 GPU vendor/caps/depth-ladder/takeover profile as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_d3d9_get_gpu_profile_json(buf, cap) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query Plan B mid-layer D3D9 draw interception, HDR RT, split-compare and GPU timing telemetry JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_d3d9_get_pipeline_stats_json(buf, cap) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return current render takeover mode (0/1/2).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_d3d9_get_takeover_mode() end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query active readable main-scene depth capture status, format and dimensions.（调用约定：cdecl）
---@param out_active integer
---@param out_d3dfmt integer
---@param out_w integer
---@param out_h integer
---@return integer
function mmr_engine.mmr_d3d9_hub_get_depth_capture_stats(out_active, out_d3dfmt, out_w, out_h) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return cumulative D3D9 EvictManagedResources() invocations.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_d3d9_hub_get_evict_managed_count() end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Query 40-byte non-blocking D3DQUERYTYPE_TIMESTAMP GPU latency and StateGuard reduction stats.（调用约定：cdecl）
---@param out_timing integer
---@return integer
function mmr_engine.mmr_d3d9_hub_get_gpu_timing(out_timing) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return count of rejected snapshot writes attempted during render phase.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_d3d9_hub_get_render_write_violations() end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return 1 when the current thread is inside the D3D9 hub render phase.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_d3d9_hub_is_in_render_phase() end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Publish a read-only frame snapshot into the wait-free S3 triple-buffer mailbox (rejected in render phase).（调用约定：cdecl）
---@param snap integer
---@param instances integer
---@param instance_count integer
---@return integer
function mmr_engine.mmr_d3d9_hub_publish_render_snapshot(snap, instances, instance_count) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Register a render-thread GPU memory trim handler.（调用约定：cdecl）
---@param cb integer
---@param user_data integer
---@return integer
function mmr_engine.mmr_d3d9_hub_register_trim_handler(cb, user_data) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Queue render-thread EvictManagedResources() and GPU trim handlers (throttled >=5s).（调用约定：cdecl）
---@param pressure_level integer
---@return integer
function mmr_engine.mmr_d3d9_hub_request_memory_trim(pressure_level) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Clear match-scoped render snapshots, camera and takeover telemetry.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_d3d9_hub_reset_match() end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Enable or disable Mode 2 readable INTZ/DF24 main-scene depth capture (Render-Only).（调用约定：cdecl）
---@param enabled integer
---@return integer
function mmr_engine.mmr_d3d9_hub_set_depth_capture_enabled(enabled) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Configure minimum interval in milliseconds between GPU memory trims (default 5000).（调用约定：cdecl）
---@param throttle_ms integer
---@return nil
function mmr_engine.mmr_d3d9_hub_set_trim_throttle_ms(throttle_ms) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Unregister a render-thread GPU memory trim handler.（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_d3d9_hub_unregister_trim_handler(handle) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Set Plan B real-time split-screen compare divider (<=0 off, 0..1 left vanilla vs right Plan B).（调用约定：cdecl）
---@param split_x number
---@return integer
function mmr_engine.mmr_d3d9_set_split_compare(split_x) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Set render takeover mode (0=passthrough, 1=enhanced overlay, 2=full scene); returns 1 on success.（调用约定：cdecl）
---@param mode integer
---@return integer
function mmr_engine.mmr_d3d9_set_takeover_mode(mode) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return active D3D9 device pointer address.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_d3d9_get_device() end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Return 1 when D3D9Ex device mode is active.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_d3d9_is_ex() end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Register a D3D9 frame lifecycle observer.（调用约定：cdecl）
---@param event_mask integer
---@param priority integer
---@param cb integer
---@param user_data integer
---@return integer
function mmr_engine.mmr_engine_d3d9_register_observer(event_mask, priority, cb, user_data) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Register a D3DPOOL_DEFAULT resource lifecycle descriptor.（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_engine_d3d9_register_resource(desc) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Unregister a D3D9 frame lifecycle observer.（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_engine_d3d9_unregister_observer(handle) end

--- [D3D9Hub | D3D9 设备中心、GPU 画像与渲染接管] Unregister a managed D3D9 resource.（调用约定：cdecl）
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

--- ==================== PyHost：嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥 ====================
--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Execute a UTF-8 Python snippet under the GIL.（调用约定：cdecl）
---@param code_utf8 string
---@return integer
function mmr_engine.mmr_engine_py_exec(code_utf8) end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Run throttled studio_bridge frame pump (stays alive when paused).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_py_frame_pump() end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Return cumulative completed match reset count.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_py_get_reset_count() end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Dynamically initialize embedded PSF CPython 3.14 host without static python314.lib linkage.（调用约定：cdecl）
---@param py_dll_path integer
---@param py_home_dir integer
---@param pump_interval_ms integer
---@return integer
function mmr_engine.mmr_engine_py_init(py_dll_path, py_home_dir, pump_interval_ms) end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Return 1 when embedded Python host is initialized.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_py_is_ready() end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Mount an in-memory MPAK v1 archive into _mmr_importer.（调用约定：cdecl）
---@param tag string
---@param buf integer
---@param size integer
---@return integer
function mmr_engine.mmr_engine_py_mount_mpak(tag, buf, size) end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Import and run the map entry module (default war3map).（调用约定：cdecl）
---@param module_name string
---@return integer
function mmr_engine.mmr_engine_py_run_entry(module_name) end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Shut down embedded CPython 3.14 host cleanly.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_engine_py_shutdown() end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Unmount all mounted MPAK archives.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_engine_py_unmount_all_mpaks() end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Register a generation-tagged read-only zero-copy SoA memoryview buffer handle for Python.（调用约定：cdecl）
---@param buf_name string
---@param ptr integer
---@param byte_size integer
---@param elem_size integer
---@param elem_count integer
---@param fmt_code string
---@return integer
function mmr_engine.mmr_py_host_create_ro_buffer_view(buf_name, ptr, byte_size, elem_size, elem_count, fmt_code) end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Query CPython 3.14 high-2GB arena allocator and trim telemetry as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_py_host_get_mem_stats_json(buf, cap) end

--- [PyHost | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥] Queue a simulation-safepoint Python GC & cache trim request for pressure_level (0..3).（调用约定：cdecl）
---@param pressure_level integer
---@return integer
function mmr_engine.mmr_py_host_trim_memory(pressure_level) end

--- ==================== MmrJapi：1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK ====================
--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return total number of unified pure MMR JAPI functions (838).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_japi_api_count() end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return calibrated deterministic game tick interval in seconds (default 0.01).（调用约定：cdecl）
---@return number
function mmr_engine.mmr_engine_japi_get_tick_interval() end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 when a pure MMR JAPI name is supported.（调用约定：cdecl）
---@param func_name string
---@return integer
function mmr_engine.mmr_engine_japi_has_api(func_name) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Install verified 1.27a pure MMR JAPI, 0x6B sync and match-teardown hooks.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_engine_japi_install_127a() end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Load binary War3 object table (w3u/w3t/w3b/w3d/w3a/w3h/w3q) into global SLK store.（调用约定：cdecl）
---@param buf integer
---@param size integer
---@param has_level_col integer
---@return integer
function mmr_engine.mmr_engine_japi_slk_load_binary(buf, size, has_level_col) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return active host sovereignty policy (0=dominant, 1=standalone, 2=defer).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_japi_get_host_policy() end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 only when explicit conservative host defer policy (mode 2) is active; 0 in default MMR-dominant mode.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_japi_is_defer_effective() end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Set host sovereignty policy (0=MMR dominant default, 1=force standalone, 2=conservative defer); 0 ok, -1 invalid.（调用约定：cdecl）
---@param mode integer
---@return integer
function mmr_engine.mmr_japi_set_host_policy(mode) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 when an API should defer to the host platform under mode 2.（调用约定：cdecl）
---@param func_name string
---@return integer
function mmr_engine.mmr_japi_should_defer_to_host(func_name) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Batch zero-copy read of War3 1.27a CUnit state into 32-byte mmr_unit_snapshot_pod_t array.（调用约定：cdecl）
---@param handles integer
---@param count integer
---@param out_buf integer
---@param out_cap integer
---@return integer
function mmr_engine.mmr_japi_snapshot_collect_units(handles, count, out_buf, out_cap) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Extended batch 32-byte CUnit snapshot collector additionally reporting valid unit count.（调用约定：cdecl）
---@param handles integer
---@param count integer
---@param out_buf integer
---@param out_cap integer
---@param out_valid_count integer
---@return integer
function mmr_engine.mmr_japi_snapshot_collect_units_ex(handles, count, out_buf, out_cap, out_valid_count) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Return 1 when verified live War3 1.27a CUnit memory snapshot mode is active, 0 otherwise.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_japi_snapshot_is_live_mode() end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Register or clear offline CUnit snapshot mock reader callback (ignored when live 1.27a memory is active).（调用约定：cdecl）
---@param reader integer
---@param user_data integer
---@return nil
function mmr_engine.mmr_japi_snapshot_set_mock_reader(reader, user_data) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Query native 0x6B sync TX/RX/CRC/queue telemetry counters as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_japi_sync_get_stats_json(buf, cap) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Feed raw 0x6B wire fields directly into the C reassembler path (offline/self-test injection).（调用约定：cdecl）
---@param sender_slot integer
---@param cache_name string
---@param mission_key string
---@param key string
---@param val integer
---@return integer
function mmr_engine.mmr_japi_sync_rx_packet_raw(sender_slot, cache_name, mission_key, key, val) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Queue a NUL-safe raw binary payload (up to 65535B) for native 0x6B sync broadcast.（调用约定：cdecl）
---@param key string
---@param data integer
---@param byte_len integer
---@param priority integer
---@return integer
function mmr_engine.mmr_japi_sync_send_bytes(key, data, byte_len, priority) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Register or clear direct zero-copy binary RX callback invoked on 0x6B reassembly completion.（调用约定：cdecl）
---@param cb integer
---@param user_data integer
---@return nil
function mmr_engine.mmr_japi_sync_set_rx_callback(cb, user_data) end

--- [MmrJapi | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK] Drain queued 0x6B priority TX chunks under <=512B wire-byte tick budget and dual token buckets.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_japi_sync_tick_flush() end

--- ==================== InlineHook：x86 链式内联钩子与非 LIFO 兼容诊断 ====================
--- [InlineHook | x86 链式内联钩子与非 LIFO 兼容诊断] Return count of cooperative chained E9/hotpatch inline hook installations.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_inline_hook_get_chained_install_count() end

--- [InlineHook | x86 链式内联钩子与非 LIFO 兼容诊断] Return count of Non-LIFO inline hook uninstalls switched to atomic bypass relay.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_inline_hook_get_non_lifo_bypass_count() end

--- ==================== EnvCompat：War3 多版本指纹与 KK 对战平台环境探测 ====================
--- [EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Re-probe War3 version fingerprint and host platform; return MMR_ENV_* flags.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_env_detect() end

--- [EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Query War3 version fingerprint and KK/YDWE/DzAPI/overlay compatibility as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_env_get_compat_json(buf, cap) end

--- [EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Query read-only KK/OBS/RTSS/ReShade/DXVK overlay and 12-anchor deep compatibility diagnostics JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_env_get_deep_diag_json(buf, cap) end

--- [EnvCompat | War3 多版本指纹与 KK 对战平台环境探测] Return cached MMR_ENV_* environment compatibility flags.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_env_get_flags() end

--- ==================== VaVault：2GB 非 LAA 页文件冷备份泄洪池 ====================
--- [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Release a VaVault cold blob handle.（调用约定：cdecl）
---@param vault_handle integer
---@return integer
function mmr_engine.mmr_va_vault_free(vault_handle) end

--- [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Query byte size of a VaVault generation-tagged handle (0 if invalid/freed).（调用约定：cdecl）
---@param vault_handle integer
---@return integer
function mmr_engine.mmr_va_vault_get_size(vault_handle) end

--- [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Query Wait-Free VaVault pagefile commitment and mapped-view telemetry JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_va_vault_get_stats_json(buf, cap) end

--- [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Spill cold non-sensitive visual data into anonymous pagefile VaVault with 0 bytes resident VA.（调用约定：cdecl）
---@param data integer
---@param byte_size integer
---@param lifetime integer
---@return integer
function mmr_engine.mmr_va_vault_put(data, byte_size, lifetime) end

--- [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Read cold payload from VaVault via transient 64 KiB-aligned sliding mapping window.（调用约定：cdecl）
---@param vault_handle integer
---@param rel_offset integer
---@param dst integer
---@param byte_len integer
---@return integer
function mmr_engine.mmr_va_vault_read(vault_handle, rel_offset, dst, byte_len) end

--- [VaVault | 2GB 非 LAA 页文件冷备份泄洪池] Apply VA-Guard pressure level (0..3) to VaVault sliding window and reclaim empty chunks.（调用约定：cdecl）
---@param pressure_level integer
---@return integer
function mmr_engine.mmr_va_vault_trim_memory(pressure_level) end

--- ==================== VAGuard：32 位 LAA 虚拟地址水位监控与长局压力瘦身 ====================
--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Allocate VirtualAlloc memory preferring high 2GB (MEM_TOP_DOWN) when LAA is active.（调用约定：cdecl）
---@param size integer
---@return integer
function mmr_engine.mmr_va_guard_alloc_high(size) end

--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Free a block previously allocated by mmr_va_guard_alloc_high.（调用约定：cdecl）
---@param ptr integer
---@return nil
function mmr_engine.mmr_va_guard_free_high(ptr) end

--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Return current VA pressure level (0=NORMAL, 1=WARN, 2=HIGH, 3=CRITICAL).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_va_guard_get_level() end

--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Query VA-Guard LAA status, low-2GB free block, pressure level and trim telemetry as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_va_guard_get_stats_json(buf, cap) end

--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Initialize 32-bit LAA virtual-address pressure monitor and trim callback bus.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_va_guard_init() end

--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Return 1 when process has 4GB Large-Address-Aware (>2GB) virtual address space.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_va_guard_is_laa() end

--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Register a named memory-pressure trim callback.（调用约定：cdecl）
---@param name string
---@param cb integer
---@param ctx integer
---@return integer
function mmr_engine.mmr_va_guard_register_trim_cb(name, cb, ctx) end

--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Reset match-scoped VA pressure state back to L0 NORMAL.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_va_guard_reset_match() end

--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Shut down VA-Guard pressure monitor and drain active trim callbacks.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_va_guard_shutdown() end

--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] 1Hz lock-free throttled VA pressure sample & hysteresis trim dispatcher.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_va_guard_tick_fast() end

--- [VAGuard | 32 位 LAA 虚拟地址水位监控与长局压力瘦身] Unregister a named memory-pressure trim callback.（调用约定：cdecl）
---@param name string
---@return integer
function mmr_engine.mmr_va_guard_unregister_trim_cb(name) end

--- ==================== MdxAlgo：MDX 骨骼蒙皮与批量视锥 LOD 算法 ====================
--- [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Bake multiple skeletal animation clips into a contiguous row-major 3x4 bone matrix VAT buffer.（调用约定：cdecl）
---@param model integer
---@param clip_indices integer
---@param clip_count integer
---@param frames_per_clip integer
---@param out_mat3x4_frames integer
---@param max_floats integer
---@param out_bone_count integer
---@param out_total_frames integer
---@return integer
function mmr_engine.mmr_mdx_bake_multi_clip_bone_vat(model, clip_indices, clip_count, frames_per_clip, out_mat3x4_frames, max_floats, out_bone_count, out_total_frames) end

--- [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] 4-wide SSE2 batch frustum culling and exact double squared-distance LOD tiering.（调用约定：cdecl）
---@param frustum_planes integer
---@param camera_xyz integer
---@param lod_dist_sq integer
---@param max_cull_dist_sq number
---@param aabbs_6f integer
---@param count integer
---@param out_lod_tier integer
---@return integer
function mmr_engine.mmr_mdx_cull_and_lod_batch(frustum_planes, camera_xyz, lod_dist_sq, max_cull_dist_sq, aabbs_6f, count, out_lod_tier) end

--- [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Destroy a model handle returned by mmr_mdx_parse_memory.（调用约定：cdecl）
---@param model integer
---@return nil
function mmr_engine.mmr_mdx_destroy(model) end

--- [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Pure-integer Q16.16 4-wide SSE2 deterministic distance-squared LOD tiering.（调用约定：cdecl）
---@param cam_x_q16 integer
---@param cam_y_q16 integer
---@param cam_z_q16 integer
---@param thresholds_sq_q16 integer
---@param max_cull_dist_sq_q16 integer
---@param positions_xyz_q16 integer
---@param count integer
---@param out_lod_tier integer
---@return integer
function mmr_engine.mmr_mdx_eval_lod_q16_batch(cam_x_q16, cam_y_q16, cam_z_q16, thresholds_sq_q16, max_cull_dist_sq_q16, positions_xyz_q16, count, out_lod_tier) end

--- [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Evaluate shortest-arc SLERP dual-clip bone pose cross-fade with zero per-frame heap alloc.（调用约定：cdecl）
---@param model integer
---@param seq_a integer
---@param time_a_ms number
---@param seq_b integer
---@param time_b_ms number
---@param blend_alpha number
---@param out_mat4x4 integer
---@param max_bones integer
---@return integer
function mmr_engine.mmr_mdx_eval_pose_blend(model, seq_a, time_a_ms, seq_b, time_b_ms, blend_alpha, out_mat4x4, max_bones) end

--- [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Evaluate skinned vertex positions for a dual-clip blended skeletal pose.（调用约定：cdecl）
---@param model integer
---@param mesh_index integer
---@param seq_a integer
---@param time_a_ms number
---@param seq_b integer
---@param time_b_ms number
---@param blend_alpha number
---@param out_xyz_3f integer
---@param max_verts integer
---@return integer
function mmr_engine.mmr_mdx_eval_skinned_mesh_blend(model, mesh_index, seq_a, time_a_ms, seq_b, time_b_ms, blend_alpha, out_xyz_3f, max_verts) end

--- [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Query diffuse, normal and emissive texture indices plus base color factor for a model material.（调用约定：cdecl）
---@param model integer
---@param material_index integer
---@param out_diffuse_tex integer
---@param out_normal_tex integer
---@param out_emissive_tex integer
---@param out_base_color integer
---@return integer
function mmr_engine.mmr_mdx_get_material_textures(model, material_index, out_diffuse_tex, out_normal_tex, out_emissive_tex, out_base_color) end

--- [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Merge all model submeshes into a single interleaved vertex/index stream.（调用约定：cdecl）
---@param model integer
---@param out_pos_norm_uv integer
---@param max_verts integer
---@param out_vert_count integer
---@param out_indices integer
---@param max_indices integer
---@param out_index_count integer
---@param out_primary_tex_index integer
---@return integer
function mmr_engine.mmr_mdx_get_merged_mesh_geometry(model, out_pos_norm_uv, max_verts, out_vert_count, out_indices, max_indices, out_index_count, out_primary_tex_index) end

--- [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Extract read-only interleaved static mesh vertices (8 floats/vert) and uint32 triangle indices.（调用约定：cdecl）
---@param model integer
---@param mesh_index integer
---@param out_pos_norm_uv integer
---@param max_verts integer
---@param out_vert_count integer
---@param out_indices integer
---@param max_indices integer
---@param out_index_count integer
---@return integer
function mmr_engine.mmr_mdx_get_mesh_geometry(model, mesh_index, out_pos_norm_uv, max_verts, out_vert_count, out_indices, max_indices, out_index_count) end

--- [MdxAlgo | MDX 骨骼蒙皮与批量视锥 LOD 算法] Parse a .glb or .mdx model from memory with bounded anti-DoS budget.（调用约定：cdecl）
---@param data integer
---@param byte_len integer
---@param out_model integer
---@return integer
function mmr_engine.mmr_mdx_parse_memory(data, byte_len, out_model) end

--- ==================== VfxSystem：四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk） ====================
--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Configure quadratic Bezier curve, taper and crossfade ghost duration on an active 3D beam.（调用约定：cdecl）
---@param beam_id integer
---@param ctrl_x number
---@param ctrl_y number
---@param ctrl_z number
---@param taper_end number
---@param ghost_fade_sec number
---@return integer
function mmr_engine.mmr_vfx_beam_set_bezier(beam_id, ctrl_x, ctrl_y, ctrl_z, taper_end, ghost_fade_sec) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Update start and end world positions of an active 3D beam or lightning bolt.（调用约定：cdecl）
---@param beam_id integer
---@param sx number
---@param sy number
---@param sz number
---@param ex number
---@param ey number
---@param ez number
---@return integer
function mmr_engine.mmr_vfx_beam_update_endpoints(beam_id, sx, sy, sz, ex, ey, ez) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Clear all active VFX particles, emitters, ribbons, beams and asset instances.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_vfx_clear_all() end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Trigger an immediate particle burst on an active VFX emitter.（调用约定：cdecl）
---@param emitter_id integer
---@param count integer
---@return integer
function mmr_engine.mmr_vfx_emitter_burst(emitter_id, count) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Attach 116-byte v2 extension (render mode, shape, Curl Noise, terrain bounce, dissolve, distortion, auto-light, sub-emitter) to an emitter.（调用约定：cdecl）
---@param ext integer
---@return integer
function mmr_engine.mmr_vfx_emitter_set_ext(ext) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Update an active VFX emitter world position and yaw orientation.（调用约定：cdecl）
---@param emitter_id integer
---@param x number
---@param y number
---@param z number
---@param yaw number
---@return integer
function mmr_engine.mmr_vfx_emitter_set_transform(emitter_id, x, y, z, yaw) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Query Wait-Free VFX active particle/ribbon/beam/asset counts and step latency JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_vfx_get_stats_json(buf, cap) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Load a composite .mmrfx JSON or Effekseer .efk/.efkefc VFX asset from memory (<=4 MiB).（调用约定：cdecl）
---@param tag string
---@param bytes_ptr integer
---@param byte_len integer
---@return integer
function mmr_engine.mmr_vfx_load_asset_memory(tag, bytes_ptr, byte_len) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Decode and register a custom VFX texture (PNG/WebP/DDS/TGA) from memory.（调用约定：cdecl）
---@param tag string
---@param bytes_ptr integer
---@param byte_len integer
---@return integer
function mmr_engine.mmr_vfx_register_texture_memory(tag, bytes_ptr, byte_len) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Create a 3D blade-arc Catmull-Rom or projectile camera-facing ribbon trail (52-byte desc).（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_vfx_ribbon_create(desc) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Destroy a 3D ribbon trail handle.（调用约定：cdecl）
---@param ribbon_id integer
---@return integer
function mmr_engine.mmr_vfx_ribbon_destroy(ribbon_id) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Append a dual-anchor sword blade base+tip sample to a 3D ribbon arc.（调用约定：cdecl）
---@param ribbon_id integer
---@param base_x number
---@param base_y number
---@param base_z number
---@param tip_x number
---@param tip_y number
---@param tip_z number
---@return integer
function mmr_engine.mmr_vfx_ribbon_push_blade(ribbon_id, base_x, base_y, base_z, tip_x, tip_y, tip_z) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Append a single camera-facing projectile sample point to a 3D ribbon trail.（调用约定：cdecl）
---@param ribbon_id integer
---@param x number
---@param y number
---@param z number
---@param width_override number
---@return integer
function mmr_engine.mmr_vfx_ribbon_push_point(ribbon_id, x, y, z, width_override) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Append a world-space point or dual-anchor blade sample to a 3D ribbon trail.（调用约定：cdecl）
---@param ribbon_id integer
---@param ax number
---@param ay number
---@param az number
---@param bx number
---@param by number
---@param bz number
---@param width_override number
---@return integer
function mmr_engine.mmr_vfx_ribbon_push_sample(ribbon_id, ax, ay, az, bx, by, bz, width_override) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Enable or disable automatic dynamic point light submission from bright VFX.（调用约定：cdecl）
---@param enabled integer
---@return integer
function mmr_engine.mmr_vfx_set_auto_light_enabled(enabled) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Enable or disable screen-space distortion quad submission from VFX.（调用约定：cdecl）
---@param enabled integer
---@return integer
function mmr_engine.mmr_vfx_set_distortion_enabled(enabled) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Enable or disable terrain height collision bounce for VFX particles.（调用约定：cdecl）
---@param enabled integer
---@return integer
function mmr_engine.mmr_vfx_set_terrain_height_enabled(enabled) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a multi-layer composite .mmrfx or .efk VFX instance at a world transform.（调用约定：cdecl）
---@param asset_id integer
---@param x number
---@param y number
---@param z number
---@param yaw number
---@param scale number
---@return integer
function mmr_engine.mmr_vfx_spawn_asset(asset_id, x, y, z, yaw, scale) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a 3D procedural energy beam or fractal branching lightning bolt (76-byte desc).（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_vfx_spawn_beam(desc) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a 92-byte multi-hop chain lightning bolt (A->B->C->D) with Bezier bend, ghost fade, impact sparks and auto dynamic lights.（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_vfx_spawn_chain_lightning(desc) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a GPU soft-flipbook particle emitter (140-byte mmr_vfx_emitter_desc_t).（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_vfx_spawn_emitter(desc) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Directly spawn one-shot burst particles from a 140-byte emitter descriptor.（调用约定：cdecl）
---@param desc integer
---@param count integer
---@return integer
function mmr_engine.mmr_vfx_spawn_particles(desc, count) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Spawn a true 3D Ring shockwave/magic-circle geometry instance (96-byte desc).（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_vfx_spawn_ring(desc) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop a spawned composite .mmrfx/.efk VFX asset instance by handle.（调用约定：cdecl）
---@param instance_id integer
---@return integer
function mmr_engine.mmr_vfx_stop_asset_instance(instance_id) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop an active 3D beam or lightning bolt by handle.（调用约定：cdecl）
---@param beam_id integer
---@return integer
function mmr_engine.mmr_vfx_stop_beam(beam_id) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop an active particle emitter by handle.（调用约定：cdecl）
---@param emitter_id integer
---@return integer
function mmr_engine.mmr_vfx_stop_emitter(emitter_id) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Stop an active 3D Ring VFX instance by handle.（调用约定：cdecl）
---@param ring_id integer
---@return integer
function mmr_engine.mmr_vfx_stop_ring(ring_id) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Apply VA-Guard pressure level (0..3) to trim cold VFX textures and assets (<=12 MiB cap).（调用约定：cdecl）
---@param pressure_level integer
---@return integer
function mmr_engine.mmr_vfx_trim_memory(pressure_level) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Unload a previously loaded VFX composite asset.（调用约定：cdecl）
---@param asset_id integer
---@return integer
function mmr_engine.mmr_vfx_unload_asset(asset_id) end

--- [VfxSystem | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）] Unregister a custom VFX texture by handle.（调用约定：cdecl）
---@param tex_id integer
---@return integer
function mmr_engine.mmr_vfx_unregister_texture(tex_id) end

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

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Remove a dynamic point light by id (id=0 clears all lights).（调用约定：cdecl）
---@param light_id integer
---@return integer
function mmr_engine.mmr_fx_adv_remove_point_light(light_id) end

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

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Upsert a 40-byte dynamic world/screen point light for Plan B Mode 2 lighting (max 64).（调用约定：cdecl）
---@param light integer
---@return integer
function mmr_engine.mmr_fx_adv_set_point_light(light) end

--- [AdvancedLighting | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）] Shut down advanced lighting subsystem and release all D3D9 targets and shaders.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_fx_adv_shutdown() end

--- ==================== SyncDiag：联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断 ====================
--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return 1 on simulation thread; 0 and record RENDER_THREAD_MUTATION when called during render phase.（调用约定：cdecl）
---@param op_name string
---@return integer
function mmr_engine.mmr_sync_assert_sim_thread(op_name) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Decode an exact 16-byte little-endian sync checkpoint beacon into mmr_sync_beacon_t (returns 1 on success).（调用约定：cdecl）
---@param in_buf integer
---@param in_len integer
---@param out_beacon integer
---@return integer
function mmr_engine.mmr_sync_beacon_decode(in_buf, in_len, out_beacon) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Encode a 16-byte deterministic sync checkpoint beacon into little-endian wire bytes (returns 16 on success).（调用约定：cdecl）
---@param beacon integer
---@param out_buf integer
---@param out_cap integer
---@return integer
function mmr_engine.mmr_sync_beacon_encode(beacon, out_buf, out_cap) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Start recording a deterministic tick frame with initial RNG seed.（调用约定：cdecl）
---@param tick integer
---@param rng_seed integer
---@return integer
function mmr_engine.mmr_sync_diag_begin_frame(tick, rng_seed) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Compare buffered tick combined hash against peer digest (1=match, 0=desync latched, -1=evicted).（调用约定：cdecl）
---@param tick integer
---@param peer_combined_hash64 integer
---@return integer
function mmr_engine.mmr_sync_diag_compare_peer_frame(tick, peer_combined_hash64) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Compare peer frame digest and classify RNG_DIVERGENCE vs HASH_MISMATCH.（调用约定：cdecl）
---@param tick integer
---@param peer_combined_hash64 integer
---@param peer_rng_hash64 integer
---@param peer_rng_calls integer
---@return integer
function mmr_engine.mmr_sync_diag_compare_peer_frame_ex(tick, peer_combined_hash64, peer_rng_hash64, peer_rng_calls) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Finalize the active frame, store in the 256-frame ring and return combined FNV-1a 64-bit hash.（调用约定：cdecl）
---@param game_checksum32 integer
---@param spatial_checksum64 integer
---@return integer
function mmr_engine.mmr_sync_diag_end_frame(game_checksum32, spatial_checksum64) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Export last N buffered frames and events as JSON for Studio Desync Diff Diagnoser (-1 if cap too small).（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@param last_n_frames integer
---@return integer
function mmr_engine.mmr_sync_diag_export_snapshot_json(buf, cap, last_n_frames) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query 64-byte latched multi-slot beacon divergence summary with struct_size ABI handshake.（调用约定：cdecl）
---@param out_info integer
---@param struct_size integer
---@return integer
function mmr_engine.mmr_sync_diag_get_divergence_info(out_info, struct_size) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Export latched multi-slot beacon divergence and frozen diagnostic ring report as compact JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_sync_diag_get_divergence_json(buf, cap) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return configured local player slot index (0..11) for desync beacon sentinel.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_sync_diag_get_local_slot() end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query sync diagnostic frame count, total events and first diverged tick.（调用约定：cdecl）
---@param out_stats integer
---@return nil
function mmr_engine.mmr_sync_diag_get_stats(out_stats) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query 56-byte extended sync diagnostics (fpu_drift_count, render_mutation_violations, root cause).（调用约定：cdecl）
---@param out_stats integer
---@param struct_size integer
---@return integer
function mmr_engine.mmr_sync_diag_get_stats_ex(out_stats, struct_size) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Query sync diagnostic telemetry counters as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_sync_diag_get_stats_json(buf, cap) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Ingest a peer 16-byte checkpoint beacon and detect out-of-order frame divergence (2=matched, 1=stored, 0=diverged, -1=err).（调用约定：cdecl）
---@param sender_slot integer
---@param buf16 integer
---@param byte_len integer
---@return integer
function mmr_engine.mmr_sync_diag_ingest_peer_beacon(sender_slot, buf16, byte_len) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Initialize 256-frame multiplayer desync diagnostic ring buffer.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_sync_diag_init() end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return 1 when multiplayer desync recording is enabled.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_sync_diag_is_enabled() end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Record one sanitized sync event (up to 32 per frame) into the active frame.（调用约定：cdecl）
---@param tag string
---@param arg0 integer
---@param arg1 integer
---@param arg2 integer
---@return integer
function mmr_engine.mmr_sync_diag_record_event(tag, arg0, arg1, arg2) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Record local player checkpoint beacon into 12-slot x 16-frame sentinel (2=matched, 1=stored, 0=diverged, -1=err).（调用约定：cdecl）
---@param frame_idx integer
---@param state_hash integer
---@param rng_lo integer
---@param entity_count integer
---@param flags integer
---@return integer
function mmr_engine.mmr_sync_diag_record_local_beacon(frame_idx, state_hash, rng_lo, entity_count, flags) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Fold one sampled random value into the current frame FNV-1a 64-bit RNG stream hash.（调用约定：cdecl）
---@param rng_value integer
---@return integer
function mmr_engine.mmr_sync_diag_record_rng(rng_value) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Clear buffered sync frames, events and divergence latches on match reset.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_sync_diag_reset_match() end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return canonical root-cause identifier (NONE/FPU_CW_DRIFT/RENDER_THREAD_MUTATION/HASH_MISMATCH/RNG_DIVERGENCE).（调用约定：cdecl）
---@param cause_code integer
---@return string
function mmr_engine.mmr_sync_diag_root_cause_name(cause_code) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Enable or disable per-frame desync diagnostic recording (zero-impact when disabled).（调用约定：cdecl）
---@param enabled integer
---@return nil
function mmr_engine.mmr_sync_diag_set_enabled(enabled) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Configure local player slot index (0..11) for multi-slot desync beacon sentinel.（调用约定：cdecl）
---@param local_slot integer
---@return integer
function mmr_engine.mmr_sync_diag_set_local_slot(local_slot) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Shut down multiplayer desync diagnostic subsystem.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_sync_diag_shutdown() end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Lock x87 53-bit RN-even and canonical MXCSR for a deterministic tick; records drift.（调用约定：cdecl）
---@param out_prev integer
---@return integer
function mmr_engine.mmr_sync_enter_det_tick(out_prev) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Return 1 when the current thread is inside render phase.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_sync_is_render_thread_phase() end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Restore caller x87/MXCSR state saved by mmr_sync_enter_det_tick.（调用约定：cdecl）
---@param prev integer
---@return nil
function mmr_engine.mmr_sync_leave_det_tick(prev) end

--- [SyncDiag | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断] Enter/leave render phase on the current thread (nesting-aware TLS).（调用约定：cdecl）
---@param in_render integer
---@return nil
function mmr_engine.mmr_sync_set_render_thread_phase(in_render) end

--- ==================== Spatial：C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕 ====================
--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Transactionally replace unit positions from a flat array and rebuild the spatial grid.（调用约定：cdecl）
---@param units integer
---@param count integer
---@return integer
function mmr_engine.mmr_spatial_bulk_sync_units(units, count) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Destroy an active zero-Handle projectile by ID.（调用约定：cdecl）
---@param id integer
---@return integer
function mmr_engine.mmr_spatial_destroy_projectile(id) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Copy strictly read-only render instance snapshot (never mutates simulation).（调用约定：cdecl）
---@param out_instances integer
---@param max_instances integer
---@return integer
function mmr_engine.mmr_spatial_export_render_instances(out_instances, max_instances) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Zero-copy 32-byte POD pack of active units (0xFFFFFFFF=ALL, unaligned-safe, wait-free vs sim).（调用约定：cdecl）
---@param out_pod32 integer
---@param max_count integer
---@param archetype_filter integer
---@return integer
function mmr_engine.mmr_spatial_export_render_instances_32b(out_pod32, max_count, archetype_filter) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Wait-free unaligned-safe 32-byte POD interpolated render export with archetype filter and teleport snap.（调用约定：cdecl）
---@param out_pod32 integer
---@param max_count integer
---@param archetype_filter integer
---@param alpha number
---@return integer
function mmr_engine.mmr_spatial_export_render_instances_32b_interp(out_pod32, max_count, archetype_filter, alpha) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Wait-free read-only logic-render interpolated snapshot export with shortest-arc yaw and teleport anti-streaking.（调用约定：cdecl）
---@param out_instances integer
---@param max_instances integer
---@param alpha number
---@return integer
function mmr_engine.mmr_spatial_export_render_instances_interp(out_instances, max_instances, alpha) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Return versioned C function pointer table for Cython PyCapsule zero-ctypes calls.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_spatial_get_api_table() end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose persistent flat hit-event POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
---@param out_ptr integer
---@param out_stride integer
---@param out_capacity integer
---@return integer
function mmr_engine.mmr_spatial_get_hit_event_buffer(out_ptr, out_stride, out_capacity) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Query 96-byte spatial v2 performance and determinism telemetry struct.（调用约定：cdecl）
---@param out_stats integer
---@return integer
function mmr_engine.mmr_spatial_get_perf_stats(out_stats) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Query spatial v2 throughput, SIMD state and 64-bit state hash as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_get_perf_stats_json(buf, cap) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose persistent flat projectile POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
---@param out_ptr integer
---@param out_stride integer
---@param out_capacity integer
---@return integer
function mmr_engine.mmr_spatial_get_projectile_buffer(out_ptr, out_stride, out_capacity) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose zero-copy read-only render instance mailbox buffer.（调用约定：cdecl）
---@param out_ptr integer
---@param out_count integer
---@param out_stride integer
---@return integer
function mmr_engine.mmr_spatial_get_render_instance_buffer(out_ptr, out_count, out_stride) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Return 1 when SSE2 batch path is active.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_spatial_get_simd_mode() end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Query spatial engine telemetry and sync checksum as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_get_stats_json(buf, cap) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Return deterministic 64-bit FNV-1a spatial sync checksum (low 32 bits in JASS).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_spatial_get_sync_checksum() end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Expose persistent flat unit POD buffer for zero-copy Python memoryview.（调用约定：cdecl）
---@param out_ptr integer
---@param out_stride integer
---@param out_capacity integer
---@return integer
function mmr_engine.mmr_spatial_get_unit_buffer(out_ptr, out_stride, out_capacity) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Initialize deterministic 2D spatial grid and zero-Handle projectile engine.（调用约定：cdecl）
---@param cfg integer
---@return integer
function mmr_engine.mmr_spatial_init(cfg) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Mark a spatial entity as teleported so next logic-render interpolation snaps cleanly without streaking.（调用约定：cdecl）
---@param entity_id integer
---@return integer
function mmr_engine.mmr_spatial_mark_unit_teleport(entity_id) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Local read-only nearest unit pick that never mutates sync state.（调用约定：cdecl）
---@param x number
---@param y number
---@param out_handle integer
---@return integer
function mmr_engine.mmr_spatial_pick_nearest_local(x, y, out_handle) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic sync circle query returning ascending HandleID list.（调用约定：cdecl）
---@param x number
---@param y number
---@param radius number
---@param out_handles integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_query_circle_sync(x, y, radius, out_handles, cap) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16/int64 circular sector (cone) query sorted by (dist_sq_q16, entity_id).（调用约定：cdecl）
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
---@return integer
function mmr_engine.mmr_spatial_query_cone(cx_q16, cy_q16, radius_q16, yaw_q16, half_angle_q16, team_mask, exclude_entity, filter_flags, out_hits, max_hits) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic sync cone query returning ascending HandleID list.（调用约定：cdecl）
---@param x number
---@param y number
---@param radius number
---@param angle number
---@param arc number
---@param out_handles integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_query_cone_sync(x, y, radius, angle, arc, out_handles, cap) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Local read-only circle query for UI/hover that never mutates sync state.（调用约定：cdecl）
---@param x number
---@param y number
---@param radius number
---@param out_handles integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_query_local_readonly(x, y, radius, out_handles, cap) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16/int64 rotated rectangle (OBB) query sorted by (dist_sq_q16, entity_id).（调用约定：cdecl）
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
---@return integer
function mmr_engine.mmr_spatial_query_obb(cx_q16, cy_q16, half_len_q16, half_wid_q16, yaw_q16, team_mask, exclude_entity, filter_flags, out_hits, max_hits) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic batch AoE radius queries emitting (query_idx, entity_id, dist_sq_q16).（调用约定：cdecl）
---@param queries integer
---@param query_count integer
---@param out_hits integer
---@param max_total_hits integer
---@return integer
function mmr_engine.mmr_spatial_query_radius_batch(queries, query_count, out_hits, max_total_hits) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic sync AABB query returning ascending HandleID list.（调用约定：cdecl）
---@param x0 number
---@param y0 number
---@param x1 number
---@param y1 number
---@param out_handles integer
---@param cap integer
---@return integer
function mmr_engine.mmr_spatial_query_rect_sync(x0, y0, x1, y1, out_handles, cap) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Rebuild the uniform 2D spatial grid explicitly.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_spatial_rebuild_grid() end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Remove a unit from the spatial index by HandleID.（调用约定：cdecl）
---@param handle_id integer
---@return integer
function mmr_engine.mmr_spatial_remove_unit(handle_id) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Clear all spatial units, projectiles, hit rings and sync checksum on match reset.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_spatial_reset_match() end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Enable or disable SSE2 batch path (bit-exact with scalar path).（调用约定：cdecl）
---@param enable integer
---@return integer
function mmr_engine.mmr_spatial_set_simd_mode(enable) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Shut down spatial and projectile engine.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_spatial_shutdown() end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Spawn a zero-Handle projectile into the C simulation pool.（调用约定：cdecl）
---@param proj integer
---@return integer
function mmr_engine.mmr_spatial_spawn_projectile(proj) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Step all projectiles deterministically and emit sorted collision events.（调用约定：cdecl）
---@param dt number
---@param out_hits integer
---@param max_hits integer
---@return integer
function mmr_engine.mmr_spatial_step_projectiles(dt, out_hits, max_hits) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic batch projectile/homing step with grid collision; returns hit count.（调用约定：cdecl）
---@param projs integer
---@param proj_count integer
---@param dt_q16 integer
---@param out_hits integer
---@param max_hits integer
---@param out_state_hash integer
---@return integer
function mmr_engine.mmr_spatial_step_projectiles_batch(projs, proj_count, dt_q16, out_hits, max_hits, out_state_hash) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16 swept-capsule CCD projectile step sorted by (t_hit_q16, entity_id, proj_idx) with zero tunneling.（调用约定：cdecl）
---@param projs integer
---@param proj_count integer
---@param dt_q16 integer
---@param out_hits integer
---@param max_hits integer
---@param out_state_hash integer
---@return integer
function mmr_engine.mmr_spatial_step_projectiles_ccd(projs, proj_count, dt_q16, out_hits, max_hits, out_state_hash) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16 batch unit movement, separation and bounds clamp; returns processed count.（调用约定：cdecl）
---@param units integer
---@param count integer
---@param params integer
---@param out_state_hash integer
---@return integer
function mmr_engine.mmr_spatial_step_units_kinematics_batch(units, count, params, out_state_hash) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Deterministic Q16.16 swept-circle movement against obstacles, units, bounds and optional terrain blocker.（调用约定：cdecl）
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
---@return integer
function mmr_engine.mmr_spatial_sweep_move(mover_entity_id, start_x_q16, start_y_q16, dx_q16, dy_q16, radius_q16, unit_team_mask, sweep_flags, obstacles, obstacle_count, terrain_cb, terrain_user_data, out_result) end

--- [Spatial | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕] Insert or update a unit in the deterministic spatial index.（调用约定：cdecl）
---@param unit integer
---@return integer
function mmr_engine.mmr_spatial_upsert_unit(unit) end

--- ==================== HttpClient：异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞） ====================
--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Cancel a pending or in-flight HTTPS request immediately and abort active I/O or retry backoff.（调用约定：cdecl）
---@param req_id integer
---@return integer
function mmr_engine.mmr_http_cancel(req_id) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Wait up to max_wait_ms (clamped 0..5000) for current-match HTTPS requests to finish; returns remaining pending count.（调用约定：cdecl）
---@param max_wait_ms integer
---@return integer
function mmr_engine.mmr_http_flush(max_wait_ms) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Query async HTTPS pool telemetry counters as compact JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_http_get_stats_json(buf, cap) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Query request state (0=not found, 1=pending, 2=completed, 3=cancelled) and fill 48-byte mmr_http_response_meta_t.（调用约定：cdecl）
---@param req_id integer
---@param out_meta integer
---@return integer
function mmr_engine.mmr_http_get_status(req_id, out_meta) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Initialize async WinHTTP TLS worker pool with optional 48-byte mmr_http_config_t (NULL uses safe defaults).（调用约定：cdecl）
---@param cfg integer
---@return integer
function mmr_engine.mmr_http_init(cfg) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Pop one completed or cancelled HTTPS request ID without blocking the game main thread.（调用约定：cdecl）
---@param out_req_id integer
---@return integer
function mmr_engine.mmr_http_poll_ready(out_req_id) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Copy completed HTTPS response body bytes into caller buffer (pass NULL to query exact byte length).（调用约定：cdecl）
---@param req_id integer
---@param out_buf integer
---@param out_cap integer
---@return integer
function mmr_engine.mmr_http_read_response_body(req_id, out_buf, out_cap) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Copy completed UTF-8 response headers into caller buffer (pass NULL to query byte length excluding NUL).（调用约定：cdecl）
---@param req_id integer
---@param out_buf integer
---@param out_cap integer
---@return integer
function mmr_engine.mmr_http_read_response_headers(req_id, out_buf, out_cap) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Release completed or cancelled HTTPS request slot and free response buffers.（调用约定：cdecl）
---@param req_id integer
---@return integer
function mmr_engine.mmr_http_release(req_id) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Cancel match-scoped HTTPS requests, drop pending results, clear host allowlist, and reset rate limiter.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_http_reset_match() end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Set comma-separated allowed HTTPS hosts (exact or *.domain.com wildcard); NULL or empty clears the allowlist.（调用约定：cdecl）
---@param csv_hosts string
---@return integer
function mmr_engine.mmr_http_set_allowed_hosts(csv_hosts) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Update async HTTPS timeouts, retry limits, token-bucket rate limits, payload caps, and localhost security flags.（调用约定：cdecl）
---@param cfg integer
---@return integer
function mmr_engine.mmr_http_set_config(cfg) end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Cancel in-flight HTTPS requests, join worker threads, and unload WinHTTP cleanly.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_http_shutdown() end

--- [HttpClient | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）] Submit a non-blocking HTTPS request (GET/POST/PUT/DELETE/PATCH/HEAD) with custom headers and return positive req_id or negative error.（调用约定：cdecl）
---@param method string
---@param url string
---@param headers_utf8 string
---@param body integer
---@param body_len integer
---@param timeout_ms integer
---@param flags integer
---@return integer
function mmr_engine.mmr_http_submit(method, url, headers_utf8, body, body_len, timeout_ms, flags) end

--- ==================== Audio：独立 5 轨无锁 SPSC 流式音频与 3D 空间音效 ====================
--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Crossfade and loop a streaming BGM track with custom loop points.（调用约定：cdecl）
---@param path string
---@param fade_in_ms integer
---@param loop_start_ms integer
---@param loop_end_ms integer
---@return integer
function mmr_engine.mmr_audio_bgm_play(path, fade_in_ms, loop_start_ms, loop_end_ms) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Fade out and stop active BGM tracks.（调用约定：cdecl）
---@param fade_out_ms integer
---@return nil
function mmr_engine.mmr_audio_bgm_stop(fade_out_ms) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Get current linear gain for an audio bus.（调用约定：cdecl）
---@param bus integer
---@return number
function mmr_engine.mmr_audio_get_bus_volume(bus) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Query lock-free audio backend health and SPSC ring diagnostics as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_audio_get_diag_json(buf, cap) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Query active audio voice counts, bus gains and VFS streaming counters.（调用约定：cdecl）
---@param out_stats integer
---@return nil
function mmr_engine.mmr_audio_get_stats(out_stats) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Initialize 5-bus miniaudio streaming audio subsystem.（调用约定：cdecl）
---@param config integer
---@return integer
function mmr_engine.mmr_audio_init(config) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Play a 2D streaming sound with random pitch jitter.（调用约定：cdecl）
---@param bus integer
---@param path string
---@param volume number
---@param pitch_min number
---@param pitch_max number
---@param loop integer
---@return integer
function mmr_engine.mmr_audio_play_2d(bus, path, volume, pitch_min, pitch_max, loop) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Play a 3D spatialized sound with equal-power panning and distance attenuation/LPF.（调用约定：cdecl）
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

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Stop all active audio voices and clear bus filter state on match teardown.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_audio_reset_match() end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Configure Render-Only 3D audio distance attenuation model, rolloff factor and stereo pan spread.（调用约定：cdecl）
---@param rolloff_model integer
---@param rolloff_factor number
---@param pan_spread number
---@return integer
function mmr_engine.mmr_audio_set_3d_config(rolloff_model, rolloff_factor, pan_spread) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Configure single-pole IIR lowpass cutoff frequency in Hz (0 disables).（调用约定：cdecl）
---@param bus integer
---@param cutoff_hz number
---@return integer
function mmr_engine.mmr_audio_set_bus_lowpass(bus, cutoff_hz) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Mute or unmute an audio bus.（调用约定：cdecl）
---@param bus integer
---@param muted integer
---@return integer
function mmr_engine.mmr_audio_set_bus_mute(bus, muted) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Set linear gain (0.0..4.0) for one of the 5 audio buses.（调用约定：cdecl）
---@param bus integer
---@param volume number
---@return integer
function mmr_engine.mmr_audio_set_bus_volume(bus, volume) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Update 3D audio listener position and orientation vectors.（调用约定：cdecl）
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

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Smoothly update world position of an active 3D audio voice (Render-Only).（调用约定：cdecl）
---@param voice_id integer
---@param x number
---@param y number
---@param z number
---@return integer
function mmr_engine.mmr_audio_set_voice_position(voice_id, x, y, z) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Shut down audio subsystem and release all streaming voices.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_audio_shutdown() end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Stop and release an active voice by handle.（调用约定：cdecl）
---@param voice_id integer
---@return integer
function mmr_engine.mmr_audio_stop_voice(voice_id) end

--- [Audio | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效] Non-blocking audio cache and silent-voice budget trim under VA pressure (32/24/12/4 MiB).（调用约定：cdecl）
---@param pressure_level integer
---@return integer
function mmr_engine.mmr_audio_trim_memory(pressure_level) end

--- ==================== AssetLoader：高速资源流式解码与多厂商 GPU 纹理格式适配 ====================
--- [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Apply in-place SSE2 2-pass RGB alpha-bleed on transparent edges (eliminates bilinear dark halos).（调用约定：cdecl）
---@param pixels integer
---@param width integer
---@param height integer
---@return integer
function mmr_engine.mmr_asset_alpha_bleed_rgba32(pixels, width, height) end

--- [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Poll one decoded Render-Only texture payload from the async ready queue.（调用约定：cdecl）
---@param out_result integer
---@return integer
function mmr_engine.mmr_asset_async_poll_ready(out_result) end

--- [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Release pixel memory owned by a polled mmr_asset_async_result_t.（调用约定：cdecl）
---@param result integer
---@return nil
function mmr_engine.mmr_asset_async_release_result(result) end

--- [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Submit a Render-Only background async texture/icon/decal pre-decode request.（调用约定：cdecl）
---@param req integer
---@return integer
function mmr_engine.mmr_asset_async_submit(req) end

--- [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Query render-only asset/ZVFS cache telemetry as JSON.（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_asset_get_perf_stats_json(buf, cap) end

--- [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Return active asset_loader VA pressure level (0..3).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_asset_get_pressure_level() end

--- [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Return active asset_loader runtime SIMD tier (0=Scalar, 1=SSE2, 2=AVX2).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_asset_get_simd_tier() end

--- [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Negotiate BCn passthrough or BGRA8 fallback texture format for the GPU vendor/caps.（调用约定：cdecl）
---@param vendor_id integer
---@param caps_flags integer
---@param src_fmt integer
---@return integer
function mmr_engine.mmr_asset_select_gpu_format(vendor_id, caps_flags, src_fmt) end

--- [AssetLoader | 高速资源流式解码与多厂商 GPU 纹理格式适配] Dynamically shrink ZVFS LRU caches (64/16/4/0 MiB) and release idle ZSTD_DCtx pool slots.（调用约定：cdecl）
---@param pressure_level integer
---@return integer
function mmr_engine.mmr_asset_trim_memory(pressure_level) end

--- ==================== Instancing：D3D9Ex SM3.0 硬件实例化与千怪 VAT ====================
--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a morph-VAT crowd archetype from pre-baked vertex frames (<=120 frames, <=16 MiB).（调用约定：cdecl）
---@param archetype_id integer
---@param base_pos_norm_uv integer
---@param vert_count integer
---@param indices integer
---@param idx_count integer
---@param baked_frames_xyz integer
---@param frame_count integer
---@param duration_sec number
---@return integer
function mmr_engine.mmr_inst_bake_vat_from_frames(archetype_id, base_pos_norm_uv, vert_count, indices, idx_count, baked_frames_xyz, frame_count, duration_sec) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Return 1 only when both shadow and picking consumers are closed and short-circuit is allowed.（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_inst_can_short_circuit_native() end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Clear all registered archetype short-circuit DrawCall signatures.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_inst_clear_short_circuit_sigs() end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Clear all registered native draw short-circuit zones.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_inst_clear_short_circuit_zones() end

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

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a 24-byte precise DrawCall vertex/prim signature for safe archetype-level native short-circuiting.（调用约定：cdecl）
---@param sig integer
---@return integer
function mmr_engine.mmr_inst_register_short_circuit_sig(sig) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a 3D world zone where native War3 unit draws are short-circuited by VAT instancing.（调用约定：cdecl）
---@param zone_id integer
---@param x number
---@param y number
---@param z number
---@param radius number
---@return integer
function mmr_engine.mmr_inst_register_short_circuit_zone(zone_id, x, y, z, radius) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register a D3DPOOL_DEFAULT texture in the shared instancing material LRU pool.（调用约定：cdecl）
---@param tag string
---@param bytes_ptr integer
---@param byte_len integer
---@return integer
function mmr_engine.mmr_inst_register_texture_memory(tag, bytes_ptr, byte_len) end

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

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Register multi-clip animation ranges inside a single VAT atlas for a crowd archetype.（调用约定：cdecl）
---@param archetype_id integer
---@param clips integer
---@param clip_count integer
---@return integer
function mmr_engine.mmr_inst_set_archetype_clips(archetype_id, clips, clip_count) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Attach a simplified LOD 1..3 mesh to a VAT crowd archetype.（调用约定：cdecl）
---@param archetype_id integer
---@param lod_level integer
---@param verts integer
---@param vcount integer
---@param indices integer
---@param icount integer
---@return integer
function mmr_engine.mmr_inst_set_archetype_lod_mesh(archetype_id, lod_level, verts, vcount, indices, icount) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Bind 48-byte PBR-Lite texture/team-mask/lighting material descriptor to a VAT crowd archetype.（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_inst_set_archetype_material(desc) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Configure render-thread frustum culling and 4-tier distance LOD thresholds for VAT crowds.（调用约定：cdecl）
---@param enable_cull integer
---@param lod1_dist number
---@param lod2_dist number
---@param lod3_dist number
---@param max_cull_dist number
---@return integer
function mmr_engine.mmr_inst_set_cull_lod_config(enable_cull, lod1_dist, lod2_dist, lod3_dist, max_cull_dist) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Force Tier B legacy shared-pose constant-table fallback mode (<=16 buckets).（调用约定：cdecl）
---@param enabled integer
---@return nil
function mmr_engine.mmr_inst_set_force_legacy_fallback(enabled) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Configure 28-byte projectile instancing visual style (texture, Additive/Alpha, billboard, velocity stretch, HDR).（调用约定：cdecl）
---@param style integer
---@return integer
function mmr_engine.mmr_inst_set_projectile_style(style) end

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

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 16384 pre-packed 32-byte POD crowd instances directly to VAT instancing.（调用约定：cdecl）
---@param archetype_id integer
---@param pod32_ptr integer
---@param count integer
---@return integer
function mmr_engine.mmr_inst_submit_crowd_raw32(archetype_id, pod32_ptr, count) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Submit up to 2048 hardware-instanced projectiles/particles for batch draw.（调用约定：cdecl）
---@param items integer
---@param count integer
---@return integer
function mmr_engine.mmr_inst_submit_projectiles(items, count) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Evict idle zero-instance VAT crowd archetypes under VA pressure.（调用约定：cdecl）
---@param pressure_level integer
---@return integer
function mmr_engine.mmr_inst_trim_memory(pressure_level) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Unregister a crowd archetype and release its GPU mesh/VAT resources.（调用约定：cdecl）
---@param archetype_id integer
---@return integer
function mmr_engine.mmr_inst_unregister_crowd_archetype(archetype_id) end

--- [Instancing | D3D9Ex SM3.0 硬件实例化与千怪 VAT] Unregister a texture from the instancing material pool.（调用约定：cdecl）
---@param tex_id integer
---@return integer
function mmr_engine.mmr_inst_unregister_texture(tex_id) end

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

--- ==================== AnimHook：单位骨骼动画接管、视觉插值与对象池原子重置钩子 ====================
--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Increment thread-local animation hook bypass depth.（调用约定：cdecl）
---@return nil
function mmr_engine.anim_hook_begin_bypass() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Bind a unit handle directly to a sprite pointer.（调用约定：cdecl）
---@param handle_id integer
---@param sprite_ptr integer
---@return nil
function mmr_engine.anim_hook_bind_handle_sprite(handle_id, sprite_ptr) end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Clear all managed unit handles and sprite pointers.（调用约定：cdecl）
---@return nil
function mmr_engine.anim_hook_clear_all() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Clear all active CSprite visual interpolation entries and reset applied counter.（调用约定：cdecl）
---@return nil
function mmr_engine.anim_hook_clear_all_visual_interps() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Clear active visual interpolation state for a single unit handle.（调用约定：cdecl）
---@param unit_handle integer
---@return integer
function mmr_engine.anim_hook_clear_visual_interp(unit_handle) end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Decrement thread-local animation hook bypass depth.（调用约定：cdecl）
---@return nil
function mmr_engine.anim_hook_end_bypass() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return number of blocked engine animation calls.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_get_blocked_count() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return base address of Game.dll if loaded.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_get_game_base() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return cumulative number of CSprite frames updated by visual interpolation.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_get_interp_applied_count() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return current number of active CSprite visual interpolation entries.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_get_interp_count() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return number of passed engine animation calls.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_get_passed_count() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Initialize animation hook runtime and TLS state.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_init() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Install verified 1.27a animation suppression hooks.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_install_127a() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Install animation suppression hooks with explicit RVAs.（调用约定：cdecl）
---@param rva_set_anim_idx integer
---@param rva_set_anim_tag integer
---@param rva_handle_to_unit integer
---@param sprite_offset integer
---@return integer
function mmr_engine.anim_hook_install_rvas(rva_set_anim_idx, rva_set_anim_tag, rva_handle_to_unit, sprite_offset) end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return 1 when animation suppression hooks are active.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_is_active() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Return 1 when the 1.27a CSprite::AdvanceInterpolators cooperative visual-interp hook is active.（调用约定：cdecl）
---@return integer
function mmr_engine.anim_hook_is_interp_active() end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Atomically clear managed animation lock, visual interp slot and cached CSprite binding for pooled unit recycle.（调用约定：cdecl）
---@param handle_id integer
---@return integer
function mmr_engine.anim_hook_reset_unit_for_pool(handle_id) end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Batch-clear animation lock, visual interp and CSprite bindings for recycled pooled unit handles.（调用约定：cdecl）
---@param handle_ids integer
---@param count integer
---@return integer
function mmr_engine.anim_hook_reset_units_for_pool_batch(handle_ids, count) end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Enable or disable animation suppression for a unit handle.（调用约定：cdecl）
---@param handle_id integer
---@param managed integer
---@return integer
function mmr_engine.anim_hook_set_managed_handle(handle_id, managed) end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Enable or disable animation suppression for a sprite pointer.（调用约定：cdecl）
---@param sprite_ptr integer
---@param managed integer
---@return integer
function mmr_engine.anim_hook_set_managed_sprite(sprite_ptr, managed) end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Set a 144/240Hz Render-Only CSprite visual position interpolation segment for a unit handle.（调用约定：cdecl）
---@param unit_handle integer
---@param x0 number
---@param y0 number
---@param z0 number
---@param x1 number
---@param y1 number
---@param z1 number
---@param duration_sec number
---@param use_z integer
---@return integer
function mmr_engine.anim_hook_set_visual_interp(unit_handle, x0, y0, z0, x1, y1, z1, duration_sec, use_z) end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Batch-submit 48-byte mmr_anim_visual_interp_bin_t quadratic CSprite visual interpolation items.（调用约定：cdecl）
---@param items integer
---@param count integer
---@return integer
function mmr_engine.anim_hook_set_visual_interp_batch(items, count) end

--- [AnimHook | 单位骨骼动画接管、视觉插值与对象池原子重置钩子] Uninstall animation hooks and clear managed sprites.（调用约定：cdecl）
---@return nil
function mmr_engine.anim_hook_shutdown() end

--- ==================== RenderEngineU3D：U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览） ====================
--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 更新节点渲染动画控制器的布尔参数。（调用约定：cdecl）
---@param handle integer
---@param param string
---@param value integer
---@return integer
function mmr_engine.mmr_re_animator_set_bool(handle, param, value) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点加载 JSON 描述的渲染层动画状态机控制器。（调用约定：cdecl）
---@param handle integer
---@param controller_json string
---@return integer
function mmr_engine.mmr_re_animator_set_controller_json(handle, controller_json) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 更新节点渲染动画控制器的浮点参数（如移动速率、混合权重）。（调用约定：cdecl）
---@param handle integer
---@param param string
---@param value number
---@return integer
function mmr_engine.mmr_re_animator_set_float(handle, param, value) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 触发节点渲染动画控制器的一次性 Trigger 过渡事件。（调用约定：cdecl）
---@param handle integer
---@param name string
---@return integer
function mmr_engine.mmr_re_animator_trigger(handle, name) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建独立离屏相机（用于 3D 单位肖像、画中画、过场渲染或小地图渲染）。（调用约定：cdecl）
---@param name string
---@return integer
function mmr_engine.mmr_re_camera_create(name) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 配置相机位姿（eye/target/up）、透视 FOV 或正交尺寸、裁剪面、清屏色、图层掩码与渲染帧间隔。（调用约定：cdecl）
---@param handle integer
---@param desc_ptr integer
---@return integer
function mmr_engine.mmr_re_camera_set_desc(handle, desc_ptr) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 将离屏相机的渲染输出绑定到指定 RenderTexture 句柄。（调用约定：cdecl）
---@param handle integer
---@param target_rt integer
---@return integer
function mmr_engine.mmr_re_camera_set_target_rt(handle, target_rt) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 销毁指定渲染资源句柄（Shader / Texture / Material / MPB / Mesh / GameObject / Volume / Feature / RT / Camera）。（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_re_destroy_handle(handle) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 执行渲染与表现层 JSON 指令（配置 P3~P6 气候/草地/镜头脉冲/视觉慢放/后处理冲击/透明折射壳体/GPU 运动体/多轨混音等）。（调用约定：cdecl）
---@param cmd_json string
---@param out_buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_re_exec_json(cmd_json, out_buf, cap) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建可编程渲染管线扩展 Pass（RenderFeature，支持全屏 Blit 或按图层绘制，挂载 5 大管线注入点）。（调用约定：cdecl）
---@param name string
---@param desc_ptr integer
---@return integer
function mmr_engine.mmr_re_feature_create(name, desc_ptr) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 更新 RenderFeature 的注入点、绘制模式、优先级、图层掩码及材质/MPB。（调用约定：cdecl）
---@param handle integer
---@param desc_ptr integer
---@return integer
function mmr_engine.mmr_re_feature_set_desc(handle, desc_ptr) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 动态开关指定的自定义 RenderFeature 扩展 Pass。（调用约定：cdecl）
---@param handle integer
---@param enabled integer
---@return integer
function mmr_engine.mmr_re_feature_set_enabled(handle, enabled) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查询 U1~U5 渲染引擎当前支持的 ABI 版本号（v2~v5）。（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_re_get_abi_version() end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 按请求的 ABI 版本（2..5）获取渲染引擎 C 函数指针表地址，供高层 SDK 直接分发。（调用约定：cdecl）
---@param requested_abi integer
---@return integer
function mmr_engine.mmr_re_get_c_api_table(requested_abi) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查询渲染引擎实时统计 JSON（DrawCall、可见三角形、20-Pass GPU 耗时与活动对象数）。（调用约定：cdecl）
---@param out_buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_re_get_stats_json(out_buf, cap) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 将场景节点绑定到 War3 原生单位句柄，自动同步跟随单位世界位姿与骨骼。（调用约定：cdecl）
---@param handle integer
---@param unit_handle integer
---@return integer
function mmr_engine.mmr_re_go_bind_war3_unit(handle, unit_handle) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建 U3D 场景树节点（GameObject）并返回句柄。（调用约定：cdecl）
---@param name string
---@return integer
function mmr_engine.mmr_re_go_create(name) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 控制场景节点的启用与可见性（1=激活，0=隐藏停用）。（调用约定：cdecl）
---@param handle integer
---@param active integer
---@return integer
function mmr_engine.mmr_re_go_set_active(handle, active) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置场景节点的 32 位渲染图层掩码，供相机与自定义 RenderFeature 过滤。（调用约定：cdecl）
---@param handle integer
---@param layer_mask integer
---@return integer
function mmr_engine.mmr_re_go_set_layer(handle, layer_mask) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 初始化无窗口 DX11 渲染设备用于离线验证或工具链预览（allow_warp=1 允许软件光栅化兜底）。（调用约定：cdecl）
---@param allow_warp integer
---@return integer
function mmr_engine.mmr_re_init_headless(allow_warp) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查询现代 DX11 渲染引擎是否已初始化就绪（1=就绪，0=未就绪）。（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_re_is_ready() end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 移除场景节点上的动态光源组件。（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_re_light_remove(handle) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点挂载或更新动态光源（方向光/点光源/聚光灯，含颜色、强度、范围、聚光角与图层掩码）。（调用约定：cdecl）
---@param handle integer
---@param light_desc_ptr integer
---@return integer
function mmr_engine.mmr_re_light_set(handle, light_desc_ptr) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从场景 JSON 字符串或文件路径批量创建节点与资源，返回含 scene_id 与句柄表的清单 JSON。（调用约定：cdecl）
---@param input string
---@param out_buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_re_load_scene_json(input, out_buf, cap) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 深拷贝已有材质（保留全部属性、纹理、关键字与渲染状态）并返回新句柄。（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_re_material_clone(handle) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 基于指定着色器句柄创建新的材质实例。（调用约定：cdecl）
---@param shader integer
---@return integer
function mmr_engine.mmr_re_material_create(shader) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置材质浮点属性（如金属度、粗糙度、自发光强度）。（调用约定：cdecl）
---@param handle integer
---@param prop string
---@param value number
---@return integer
function mmr_engine.mmr_re_material_set_float(handle, prop, value) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 启用或关闭材质着色器变体关键字（1=启用，0=关闭）。（调用约定：cdecl）
---@param handle integer
---@param name string
---@param enabled integer
---@return integer
function mmr_engine.mmr_re_material_set_keyword(handle, name, enabled) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 切换材质当前绑定的着色器句柄。（调用约定：cdecl）
---@param handle integer
---@param shader integer
---@return integer
function mmr_engine.mmr_re_material_set_shader(handle, shader) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置材质渲染状态结构体（render_queue、混合模式、背面剔除、深度读写与阴影标志）。（调用约定：cdecl）
---@param handle integer
---@param state_ptr integer
---@return integer
function mmr_engine.mmr_re_material_set_state(handle, state_ptr) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 将纹理句柄绑定到材质的指定采样器属性名。（调用约定：cdecl）
---@param handle integer
---@param prop string
---@param tex integer
---@return integer
function mmr_engine.mmr_re_material_set_texture(handle, prop, tex) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置材质四维向量或 RGBA 颜色属性。（调用约定：cdecl）
---@param handle integer
---@param prop string
---@param x number
---@param y number
---@param z number
---@param w number
---@return integer
function mmr_engine.mmr_re_material_set_vec4(handle, prop, x, y, z, w) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从自定义 40 字节顶点数组与 uint32 索引数组直接创建网格资源。（调用约定：cdecl）
---@param verts_ptr integer
---@param vert_count integer
---@param indices_ptr integer
---@param index_count integer
---@return integer
function mmr_engine.mmr_re_mesh_create_raw(verts_ptr, vert_count, indices_ptr, index_count) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 查找内置基础几何体网格（如 MMR/Primitive/Cube、Sphere、Plane、Cylinder、Quad）。（调用约定：cdecl）
---@param name string
---@return integer
function mmr_engine.mmr_re_mesh_find_primitive(name) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从 glTF 2.0 (.glb) 文件加载 3D 网格（支持缩放、初始偏航角及 Y-Up 转 War3 Z-Up 坐标系）。（调用约定：cdecl）
---@param path string
---@param scale number
---@param yaw_deg number
---@param y_up_to_z_up integer
---@return integer
function mmr_engine.mmr_re_mesh_load_glb(path, scale, yaw_deg, y_up_to_z_up) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 清空材质属性块内的全部逐实例属性覆盖。（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_re_mpb_clear(handle) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建材质属性块（MaterialPropertyBlock），用于同材质多对象轻量逐实例参数覆盖。（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_re_mpb_create() end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 在材质属性块中覆盖指定浮点属性。（调用约定：cdecl）
---@param handle integer
---@param prop string
---@param value number
---@return integer
function mmr_engine.mmr_re_mpb_set_float(handle, prop, value) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 在材质属性块中覆盖指定纹理槽位。（调用约定：cdecl）
---@param handle integer
---@param prop string
---@param tex integer
---@return integer
function mmr_engine.mmr_re_mpb_set_texture(handle, prop, tex) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 在材质属性块中覆盖指定四维向量或 RGBA 颜色属性。（调用约定：cdecl）
---@param handle integer
---@param prop string
---@param x number
---@param y number
---@param z number
---@param w number
---@return integer
function mmr_engine.mmr_re_mpb_set_vec4(handle, prop, x, y, z, w) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 立即清空场景节点粒子系统中当前存活的全部粒子。（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_re_particle_clear(handle) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从场景节点的 GPU 粒子系统立即爆发发射指定数量粒子。（调用约定：cdecl）
---@param handle integer
---@param burst_count integer
---@return integer
function mmr_engine.mmr_re_particle_emit(handle, burst_count) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点配置 U4 GPU 粒子系统描述 JSON（desc_json 为空时移除组件）。（调用约定：cdecl）
---@param handle integer
---@param desc_json string
---@return integer
function mmr_engine.mmr_re_particle_set_json(handle, desc_json) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置渲染器标志位（1=投射阴影，2=接收阴影，4=Alpha 裁剪，8=隐藏原生 War3 模型）。（调用约定：cdecl）
---@param handle integer
---@param flags integer
---@return integer
function mmr_engine.mmr_re_renderer_set_flags(handle, flags) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点的指定材质槽位绑定材质句柄。（调用约定：cdecl）
---@param handle integer
---@param slot integer
---@param material integer
---@return integer
function mmr_engine.mmr_re_renderer_set_material(handle, slot, material) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点挂接要渲染的 3D 网格句柄。（调用约定：cdecl）
---@param handle integer
---@param mesh integer
---@return integer
function mmr_engine.mmr_re_renderer_set_mesh(handle, mesh) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点绑定逐实例材质属性块（MaterialPropertyBlock）。（调用约定：cdecl）
---@param handle integer
---@param mpb integer
---@return integer
function mmr_engine.mmr_re_renderer_set_mpb(handle, mpb) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建离屏渲染目标纹理 RenderTexture（支持 RGBA8 / RGBA16F / R11G11B10F 与可选深度缓冲）。（调用约定：cdecl）
---@param width integer
---@param height integer
---@param color_format integer
---@param has_depth integer
---@return integer
function mmr_engine.mmr_re_rt_create(width, height, color_format, has_depth) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 借用 RenderTexture 的颜色附件纹理句柄，供其他材质或后处理采样。（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_re_rt_get_texture(handle) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 获取 RenderTexture 对应的 w3ui ImGui 纹理 ID，直接显示于 3D 头像或自定义面板。（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_re_rt_get_ui_tex_id(handle) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从本地或 VFS 路径加载并编译 HLSL 着色器文件，返回着色器句柄。（调用约定：cdecl）
---@param path string
---@return integer
function mmr_engine.mmr_re_shader_create_from_file(path) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从离线烘焙的 MMRS02 预编译着色器字节码创建着色器（运行期零 D3DCompile 依赖，发布版推荐）。（调用约定：cdecl）
---@param name string
---@param bytes_ptr integer
---@param byte_len integer
---@return integer
function mmr_engine.mmr_re_shader_create_from_mmrs(name, bytes_ptr, byte_len) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从 HLSL 源码字符串创建自定义着色器（开发调试用；发布版推荐使用离线 .mmrs）。（调用约定：cdecl）
---@param name string
---@param src string
---@param byte_len integer
---@return integer
function mmr_engine.mmr_re_shader_create_from_source(name, src, byte_len) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 按名称查找内置着色器（如 MMR/Lit、MMR/Unlit、MMR/Particles），返回着色器句柄。（调用约定：cdecl）
---@param name string
---@return integer
function mmr_engine.mmr_re_shader_find_builtin(name) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 读取指定着色器最近一次编译或加载错误日志到 UTF-8 缓冲区，返回写入字节数。（调用约定：cdecl）
---@param handle integer
---@param out_buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_re_shader_get_last_error(handle, out_buf, cap) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 导出着色器的材质属性与纹理槽位反射 JSON，供脚本和编辑器动态绑定参数。（调用约定：cdecl）
---@param handle integer
---@param out_buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_re_shader_get_reflection_json(handle, out_buf, cap) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 运行期热重载已有着色器的 HLSL 源码（src 为空时按原文件路径重载）。（调用约定：cdecl）
---@param handle integer
---@param src string
---@param byte_len integer
---@return integer
function mmr_engine.mmr_re_shader_reload(handle, src, byte_len) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 使用新的离线 MMRS02 字节码热重载已有着色器。（调用约定：cdecl）
---@param handle integer
---@param bytes_ptr integer
---@param byte_len integer
---@return integer
function mmr_engine.mmr_re_shader_reload_mmrs(handle, bytes_ptr, byte_len) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 关闭无头 DX11 渲染会话并释放离线渲染资源。（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_re_shutdown_headless() end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 一次性提交紧凑二进制渲染命令批（变换、材质/MPB、光源、粒子、相机等），降低跨语言 FFI 开销。（调用约定：cdecl）
---@param buf integer
---@param byte_len integer
---@return integer
function mmr_engine.mmr_re_submit_batch(buf, byte_len) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 配置指定索引的现代地形 PBR/法线/细节层 JSON（index=0xFFFFFFFF 且 desc_json 为空时重置全部层）。（调用约定：cdecl）
---@param index integer
---@param desc_json string
---@return integer
function mmr_engine.mmr_re_terrain_set_layer_json(index, desc_json) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从内存 RGBA8 像素缓冲区创建 2D 纹理并返回句柄。（调用约定：cdecl）
---@param rgba_ptr integer
---@param width integer
---@param height integer
---@param flags integer
---@return integer
function mmr_engine.mmr_re_texture_create_rgba(rgba_ptr, width, height, flags) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 从磁盘或 VFS 加载纹理（支持 PNG/DDS/BLP/WebP/TGA，flags 控制 sRGB/Mipmap/CubeMap）。（调用约定：cdecl）
---@param path string
---@param flags integer
---@return integer
function mmr_engine.mmr_re_texture_load(path, flags) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 清空场景节点拖尾渲染器的历史顶点（单位瞬移或对象池复用时防拉丝）。（调用约定：cdecl）
---@param handle integer
---@return integer
function mmr_engine.mmr_re_trail_clear(handle) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 为场景节点配置 3D 刀光与运动拖尾渲染器 JSON（desc_json 为空时移除组件）。（调用约定：cdecl）
---@param handle integer
---@param desc_json string
---@return integer
function mmr_engine.mmr_re_trail_set_json(handle, desc_json) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 读取场景节点当前的 3x4 世界变换矩阵（12 个 float）。（调用约定：cdecl）
---@param handle integer
---@param out_mat3x4 integer
---@return integer
function mmr_engine.mmr_re_transform_get_world(handle, out_mat3x4) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置场景节点的局部变换结构体（pos[3]、rot_quat[4]、scale[3]）。（调用约定：cdecl）
---@param handle integer
---@param transform_ptr integer
---@return integer
function mmr_engine.mmr_re_transform_set(handle, transform_ptr) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置节点父子层级，支持按骨骼挂点名挂接（parent_handle=0 表示解除父子关系）。（调用约定：cdecl）
---@param handle integer
---@param parent_handle integer
---@param bone_socket string
---@return integer
function mmr_engine.mmr_re_transform_set_parent(handle, parent_handle, bone_socket) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 按 scene_id 一键卸载并销毁整套场景创建的全部渲染句柄。（调用约定：cdecl）
---@param scene_id integer
---@return integer
function mmr_engine.mmr_re_unload_scene(scene_id) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 创建场景氛围与后处理体积 Volume（is_global=1 全局生效，0 为局部区域混合）。（调用约定：cdecl）
---@param name string
---@param is_global integer
---@return integer
function mmr_engine.mmr_re_volume_create(name, is_global) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 根据世界坐标 pos[3] 混合全部生效 Volume 并导出解析后的最终环境参数 JSON。（调用约定：cdecl）
---@param pos_ptr integer
---@param out_buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_re_volume_get_resolved_json(pos_ptr, out_buf, cap) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置局部 Volume 的几何边界（全局/盒体/球体、中心、半尺寸、过渡距离、优先级与权重）。（调用约定：cdecl）
---@param handle integer
---@param bounds_ptr integer
---@return integer
function mmr_engine.mmr_re_volume_set_bounds(handle, bounds_ptr) end

--- [RenderEngineU3D | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）] 设置 Volume 的光照、雾效、天气、色散、局部阴影、SSCS 与后处理配置 JSON。（调用约定：cdecl）
---@param handle integer
---@param profile_json string
---@return integer
function mmr_engine.mmr_re_volume_set_profile_json(handle, profile_json) end

--- ==================== Core：核心引擎与生命周期 ====================
--- [Core | 核心引擎与生命周期] One-step .glb skeletal parse, frame bake and VAT crowd archetype registration (<=16 MiB / 120 frames).（调用约定：cdecl）
---@param archetype_id integer
---@param glb_bytes integer
---@param glb_len integer
---@param mesh_index integer
---@param seq_index integer
---@param sample_fps number
---@param max_frames integer
---@return integer
function mmr_engine.mmr_engine_bake_glb_vat_archetype(archetype_id, glb_bytes, glb_len, mesh_index, seq_index, sample_fps, max_frames) end

--- [Core | 核心引擎与生命周期] One-step multi-submesh .glb merge, embedded PBR texture registration and multi-clip bone VAT baking.（调用约定：cdecl）
---@param archetype_id integer
---@param glb_bytes integer
---@param glb_size integer
---@param clip_indices integer
---@param clip_count integer
---@param frames_per_clip integer
---@param flags integer
---@return integer
function mmr_engine.mmr_engine_bake_glb_vat_multi_clip(archetype_id, glb_bytes, glb_size, clip_indices, clip_count, frames_per_clip, flags) end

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

--- [Core | 核心引擎与生命周期] Query unified Wait-Free mmr.telemetry.v2 snapshot JSON (VA/GPU/PlanB/BGM/Sync).（调用约定：cdecl） v0.6.0 telemetry payload MmrV060Telemetry keys: csm_active (bool, CSM active flag); csm_casters (int, CSM caster count >= 0); pbr_stage1_ready (bool, PBR Stage 1 ready flag); aa_mode (int, AA mode 0..3); grass_instances (int, Grass instance count >= 0).
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_engine_get_telemetry_json(buf, cap) end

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

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Read a live world post-process tuning parameter.（调用约定：cdecl） v0.6.0 typed render parameter keys: csm_shadow_strength [0.0..1.0], default 0.78; pbr_strength [0.0..1.0], default 0.75; aa_mode [0..3], default 3; aa_strength [0.0..1.0], default 0.75; shadow_quality [0..3], default 2; grass_density [0.0..1.0], default 0.85; volumetric_light [0.0..1.0], default 0.35; water_reflection [0.0..1.0], default 0.45; agx_tonemap [0.0..1.0], default 1.0.
---@param key MmrFxParamKey|string
---@param out_value integer
---@return integer
function mmr_engine.mmr_fx_get_param(key, out_value) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Query modern FX telemetry counters as JSON.（调用约定：cdecl） v0.6.0 telemetry payload MmrV060Telemetry keys: csm_active (bool, CSM active flag); csm_casters (int, CSM caster count >= 0); pbr_stage1_ready (bool, PBR Stage 1 ready flag); aa_mode (int, AA mode 0..3); grass_instances (int, Grass instance count >= 0).
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_fx_get_stats_json(buf, cap) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Read current 68-byte mmr_fx_v050_render_config_t snapshot.（调用约定：cdecl）
---@param out_cfg integer
---@return integer
function mmr_engine.mmr_fx_get_v050_config(out_cfg) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Query v0.5.0 Plan B sub-pass telemetry JSON (Bloom levels, SSAO, 3D LUT, Distortion, Stage1 variants).（调用约定：cdecl）
---@param buf integer
---@param cap integer
---@return integer
function mmr_engine.mmr_fx_get_v050_stats_json(buf, cap) end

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

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Upload a custom 256x16 RGBA8 2D-strip 3D color-grading LUT (16384 bytes).（调用约定：cdecl）
---@param rgba_256x16 integer
---@param byte_len integer
---@return integer
function mmr_engine.mmr_fx_load_lut_strip_memory(rgba_256x16, byte_len) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Register an encoded PNG/WebP/DDS/TGA decal texture from memory.（调用约定：cdecl）
---@param tag string
---@param bytes_ptr integer
---@param byte_len integer
---@return integer
function mmr_engine.mmr_fx_register_decal_texture_memory(tag, bytes_ptr, byte_len) end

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

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Bind current unit ID for Plan B Stage 1 fused 6-channel unit material FX.（调用约定：cdecl）
---@param unit_id integer
---@return nil
function mmr_engine.mmr_fx_set_active_unit_context(unit_id) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Upsert a multi-segment HP/delayed-HP/shield/MP combat bar.（调用约定：cdecl）
---@param desc integer
---@return integer
function mmr_engine.mmr_fx_set_bar(desc) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Configure 32-byte next-gen SDF/texture shader style for terrain decals (soft edge, pulse, rotation, HDR glow).（调用约定：cdecl）
---@param style integer
---@return integer
function mmr_engine.mmr_fx_set_decal_style(style) end

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Set a live world post-process tuning parameter.（调用约定：cdecl） v0.6.0 typed render parameter keys: csm_shadow_strength [0.0..1.0], default 0.78; pbr_strength [0.0..1.0], default 0.75; aa_mode [0..3], default 3; aa_strength [0.0..1.0], default 0.75; shadow_quality [0..3], default 2; grass_density [0.0..1.0], default 0.85; volumetric_light [0.0..1.0], default 0.35; water_reflection [0.0..1.0], default 0.45; agx_tonemap [0.0..1.0], default 1.0.
---@param key MmrFxParamKey|string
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

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Apply 68-byte mmr_fx_v050_render_config_t (4-level Dual-Kawase Bloom, SSAO, CAS, 3D LUT, water/terrain2, height fog, distortion).（调用约定：cdecl）
---@param cfg integer
---@return integer
function mmr_engine.mmr_fx_set_v050_config(cfg) end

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

--- [ModernFX | 现代地表预警、合批飘字与后处理栈] Submit a world or screen distortion quad into the single-pass half-res RG Distortion Map.（调用约定：cdecl）
---@param x number
---@param y number
---@param z number
---@param radius number
---@param strength number
---@param dir_x number
---@param dir_y number
---@param flags integer
---@return integer
function mmr_engine.mmr_fx_submit_distortion_quad(x, y, z, radius, strength, dir_x, dir_y, flags) end

--- ==================== ImGui：Dear ImGui 现代界面叠加层 ====================
--- [ImGui | Dear ImGui 现代界面叠加层] Return active Render-Only telemetry HUD mode (0/1/2).（调用约定：cdecl）
---@return integer
function mmr_engine.mmr_w3ui_get_perf_hud_visible() end

--- [ImGui | Dear ImGui 现代界面叠加层] Reset per-match ImGui overlay windows and textures without detaching D3D9 hub.（调用约定：cdecl）
---@return nil
function mmr_engine.mmr_w3ui_reset_match_state() end

--- [ImGui | Dear ImGui 现代界面叠加层] Configure toggle virtual-key for built-in telemetry HUD (default VK_F11=0x7A, 0 disables).（调用约定：cdecl）
---@param vk_code integer
---@return integer
function mmr_engine.mmr_w3ui_set_perf_hud_hotkey(vk_code) end

--- [ImGui | Dear ImGui 现代界面叠加层] Set built-in Render-Only telemetry HUD visibility mode (0=OFF, 1=COMPACT, 2=FULL).（调用约定：cdecl）
---@param visible integer
---@return integer
function mmr_engine.mmr_w3ui_set_perf_hud_visible(visible) end

--- [ImGui | Dear ImGui 现代界面叠加层] Queue render-thread dynamic UI texture LRU budget shrink (64/32/16/8 MiB).（调用约定：cdecl）
---@param pressure_level integer
---@return integer
function mmr_engine.mmr_w3ui_trim_memory(pressure_level) end

--- [ImGui | Dear ImGui 现代界面叠加层] Clear all active 3D world floating combat texts immediately.（调用约定：stdcall）
---@return nil
function mmr_engine.w3ui_clear_floating_texts() end

--- [ImGui | Dear ImGui 现代界面叠加层] Schedule render-thread release of cached UI textures.（调用约定：stdcall）
---@return nil
function mmr_engine.w3ui_clear_textures() end

--- [ImGui | Dear ImGui 现代界面叠加层] Clear a custom 3D world draw slot (slot < 0 clears all slots).（调用约定：stdcall）
---@param slot integer
---@return nil
function mmr_engine.w3ui_clear_world_custom_draw_slot(slot) end

--- [ImGui | Dear ImGui 现代界面叠加层] Clear the uploaded terrain height patch.（调用约定：stdcall）
---@return nil
function mmr_engine.w3ui_clear_world_height_patch() end

--- [ImGui | Dear ImGui 现代界面叠加层] Clear all 3D world skill indicator slots.（调用约定：stdcall）
---@return nil
function mmr_engine.w3ui_clear_world_indicator() end

--- [ImGui | Dear ImGui 现代界面叠加层] Clear a single 3D world skill indicator slot (0..15).（调用约定：stdcall）
---@param slot integer
---@return nil
function mmr_engine.w3ui_clear_world_indicator_slot(slot) end

--- [ImGui | Dear ImGui 现代界面叠加层] Clear all active 3D world pins and registered world labels.（调用约定：stdcall）
---@return nil
function mmr_engine.w3ui_clear_world_pins() end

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

--- [ImGui | Dear ImGui 现代界面叠加层] Queue a JSON array of UI texture paths for throttled render-thread LRU preloading.（调用约定：stdcall）
---@param utf8_json_array string
---@return integer
function mmr_engine.w3ui_preload_textures(utf8_json_array) end

--- [ImGui | Dear ImGui 现代界面叠加层] Register or update a Tier-5 world nameplate label style bound by label_id.（调用约定：stdcall）
---@param label_id integer
---@param utf8_text string
---@param bg_texture string
---@param text_col_abgr integer
---@param border_col_abgr integer
---@return nil
function mmr_engine.w3ui_register_world_label(label_id, utf8_text, bg_texture, text_col_abgr, border_col_abgr) end

--- [ImGui | Dear ImGui 现代界面叠加层] Remove a UI window by identifier.（调用约定：stdcall）
---@param win_id string
---@return integer
function mmr_engine.w3ui_remove_window(win_id) end

--- [ImGui | Dear ImGui 现代界面叠加层] Remove a single 3D world pin by pin_id.（调用约定：stdcall）
---@param pin_id integer
---@return nil
function mmr_engine.w3ui_remove_world_pin(pin_id) end

--- [ImGui | Dear ImGui 现代界面叠加层] Trigger full-screen flash overlay effect.（调用约定：stdcall）
---@param color_abgr integer
---@param duration number
---@param mode integer
---@return integer
function mmr_engine.w3ui_screen_flash(color_abgr, duration, mode) end

--- [ImGui | Dear ImGui 现代界面叠加层] Configure virtual-key hotkey suppression table (-1=14 War3 defaults, 0=clear, >0=custom list).（调用约定：stdcall）
---@param vk_list integer
---@param count integer
---@return integer
function mmr_engine.w3ui_set_blocked_hotkeys(vk_list, count) end

--- [ImGui | Dear ImGui 现代界面叠加层] Notify W3UI whether native War3 chat input is open (suspends hotkey blocking and space focus).（调用约定：stdcall）
---@param is_open integer
---@return nil
function mmr_engine.w3ui_set_chat_open(is_open) end

--- [ImGui | Dear ImGui 现代界面叠加层] Update active custom cursor state JSON.（调用约定：stdcall）
---@param cursor_json string
---@return integer
function mmr_engine.w3ui_set_cursor_json(cursor_json) end

--- [ImGui | Dear ImGui 现代界面叠加层] Configure 8-state custom cursor pack JSON.（调用约定：stdcall）
---@param pack_json string
---@return integer
function mmr_engine.w3ui_set_cursor_pack_json(pack_json) end

--- [ImGui | Dear ImGui 现代界面叠加层] Configure global floating combat text typography, outline, ballistic physics and crowding limits.（调用约定：stdcall）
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
---@return nil
function mmr_engine.w3ui_set_floating_text_style(scale_normal, scale_crit, scale_minor, outline_px, crit_outline_px, gravity, rise_speed, spread_scale, fade_start, max_active, crowd_threshold, crit_glow_u32) end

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

--- [ImGui | Dear ImGui 现代界面叠加层] Enable or disable VK_SPACE camera-focus event forwarding (sys:space_focus, default 0 OFF).（调用约定：stdcall）
---@param enabled integer
---@return nil
function mmr_engine.w3ui_set_space_focus_enabled(enabled) end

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

--- [ImGui | Dear ImGui 现代界面叠加层] Configure 8-tier world health/mana/shield bar visual skins and phase tick marks from JSON.（调用约定：stdcall）
---@param utf8_json string
---@return integer
function mmr_engine.w3ui_set_world_bar_tiers_json(utf8_json) end

--- [ImGui | Dear ImGui 现代界面叠加层] Configure non-UI world click capture bitmask (0=OFF, 1=LMB, 2=RMB, 3=both).（调用约定：stdcall）
---@param mode integer
---@return nil
function mmr_engine.w3ui_set_world_click_capture(mode) end

--- [ImGui | Dear ImGui 现代界面叠加层] Submit flat binary POD (92B cmd + 16B pt3 + UTF-8 blob) custom 3D world primitives into slot 0..15.（调用约定：stdcall）
---@param slot integer
---@param cmds integer
---@param cmd_count integer
---@param pts integer
---@param pt_count integer
---@param str_blob integer
---@param str_blob_len integer
---@return integer
function mmr_engine.w3ui_set_world_custom_bin_slot(slot, cmds, cmd_count, pts, pt_count, str_blob, str_blob_len) end

--- [ImGui | Dear ImGui 现代界面叠加层] Submit JSON-encoded custom 3D world primitives into slot 0..15.（调用约定：stdcall）
---@param slot integer
---@param utf8_json string
---@return integer
function mmr_engine.w3ui_set_world_custom_draw_slot(slot, utf8_json) end

--- [ImGui | Dear ImGui 现代界面叠加层] Upload a regular grid terrain height patch for bilinear 3D indicator and custom primitive draping.（调用约定：stdcall）
---@param min_x number
---@param min_y number
---@param step number
---@param cols integer
---@param rows integer
---@param heights integer
---@return integer
function mmr_engine.w3ui_set_world_height_patch(min_x, min_y, step, cols, rows, heights) end

--- [ImGui | Dear ImGui 现代界面叠加层] Configure primary 3D world skill indicator (slot 0).（调用约定：stdcall）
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
---@return nil
function mmr_engine.w3ui_set_world_indicator(kind, ox, oy, oz, tx, ty, tz, radius, param, color_u32) end

--- [ImGui | Dear ImGui 现代界面叠加层] Configure a terrain-hugging 3D world skill indicator in slot 0..15 (circle/ring/line/cone/box).（调用约定：stdcall）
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
---@return nil
function mmr_engine.w3ui_set_world_indicator_slot(slot, kind, ox, oy, oz, tx, ty, tz, radius, param, color_u32) end

--- [ImGui | Dear ImGui 现代界面叠加层] Configure global 3D world pin typography, hover theme, anti-overlap stacking and default skin.（调用约定：stdcall）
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
---@return nil
function mmr_engine.w3ui_set_world_pin_style(font_scale, pad_x, pad_y, rounding, top_accent_h, bg_u32, hover_bg_u32, hover_border_u32, anti_overlap, max_overlap_layers, default_bg_texture) end

--- [ImGui | Dear ImGui 现代界面叠加层] Enable or disable mouse-wheel capture into sys:cam_wheel events (default 0 OFF).（调用约定：stdcall）
---@param enabled integer
---@return nil
function mmr_engine.w3ui_set_world_wheel_capture(enabled) end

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

--- [ImGui | Dear ImGui 现代界面叠加层] Spawn an extended ballistic 3D floating combat text with custom velocity, gravity and crit glow.（调用约定：stdcall）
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
---@return integer
function mmr_engine.w3ui_spawn_floating_text_ex(wx, wy, wz, utf8_text, color_u32, duration_sec, flags, scale_override, vx, vy, vz, gravity_override, glow_u32) end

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

--- [ImGui | Dear ImGui 现代界面叠加层] Upsert a 3D world pin marker at world coordinates with anti-overlap layout.（调用约定：stdcall）
---@param pin_id integer
---@param wx number
---@param wy number
---@param wz number
---@param utf8_text string
---@param bg_texture string
---@param text_col_abgr integer
---@param border_col_abgr integer
---@return nil
function mmr_engine.w3ui_upsert_world_pin(pin_id, wx, wy, wz, utf8_text, bg_texture, text_col_abgr, border_col_abgr) end

--- [ImGui | Dear ImGui 现代界面叠加层] Upsert an extended interactive 3D world pin with icon texture, LMB action string and scale override.（调用约定：stdcall）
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
---@return nil
function mmr_engine.w3ui_upsert_world_pin_ex(pin_id, wx, wy, wz, utf8_text, bg_texture, icon_texture, action_str, text_col_abgr, border_col_abgr, scale_override) end

--- [ImGui | Dear ImGui 现代界面叠加层] Return 1 when overlay captures mouse or modal input.（调用约定：stdcall）
---@return integer
function mmr_engine.w3ui_wants_mouse() end

return mmr_engine
