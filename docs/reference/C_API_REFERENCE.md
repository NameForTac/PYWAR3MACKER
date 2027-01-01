# 底层引擎 C API 速查表（SDK v0.15.0 / ABI v1）

> 本页为进阶查表文档，由 `tools/runtime_sdk/abi_manifest.json` 自动生成，共收录 **463 个公开 C API**（另含无宿主自举入口 `call` / `get`，合计 PE 导出 **465** 个）。
> 日常写地图推荐先看通俗教程：[地图开发与常用接口指南](../ENGINE_SDK_GUIDE.md) ｜ [5 分钟快速上手](../QUICKSTART_5MIN.md)

## 联机安全标签速读

| 标签 | 一句话含义 |
| :--- | :--- |
| **`Sync-Safe`** | 可在多人联机战斗/触发逻辑中放心调用（所有玩家端按相同顺序执行）。 |
| **`Render-Only`** | 只改画面/音效/界面，绝不改游戏逻辑，联机 100% 不会掉线。 |
| **`Local-Only`** | 只读取本机状态/鼠标悬停/诊断信息，严禁用其返回值影响联机逻辑分支。 |
| **`Async-NonBlocking`** | 后台异步网络 I/O（如 HTTPS），收到结果后需经同步通道广播再改游戏逻辑。 |
| **`Lifecycle`** | 引擎启动与退局清理接口，通常由项目模板自动处理。 |

- **怎么调用**：日常用 Python 写图直接用高层封装（`sdk/mmr_render.py`、`utils/*_client.py`、`core`、`combat`）即可；本表适合用 Lua / JASS 直调或查底层参数时翻阅（`w3ui_*` 为 `stdcall`，其余为 `cdecl`）。

## 按功能分类目录

| 子系统 | 说明 | 导出数 | 默认联机属性 |
| :--- | :--- | :---: | :--- |
| [`D3D9Hub`](#d3d9hub) | D3D9 设备中心、GPU 画像与渲染接管 | 23 | `Render-Only` |
| [`JASS`](#jass) | JASS 虚拟机桥接 | 2 | `Sync-Safe` |
| [`PyHost`](#pyhost) | 嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥 | 12 | `Lifecycle` |
| [`MmrJapi`](#mmrjapi) | 1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK | 18 | `Sync-Safe` |
| [`InlineHook`](#inlinehook) | x86 链式内联钩子与非 LIFO 兼容诊断 | 2 | `Local-Only` |
| [`EnvCompat`](#envcompat) | War3 多版本指纹与 KK 对战平台环境探测 | 4 | `Local-Only` |
| [`VaVault`](#vavault) | 2GB 非 LAA 页文件冷备份泄洪池 | 6 | `Local-Only` |
| [`VAGuard`](#vaguard) | 32 位 LAA 虚拟地址水位监控与长局压力瘦身 | 11 | `Local-Only` |
| [`MdxAlgo`](#mdxalgo) | MDX 骨骼蒙皮与批量视锥 LOD 算法 | 10 | `Render-Only` |
| [`VfxSystem`](#vfxsystem) | 四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk） | 30 | `Render-Only` |
| [`AdvancedLighting`](#advancedlighting) | 高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾） | 15 | `Render-Only` |
| [`SyncDiag`](#syncdiag) | 联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断 | 29 | `Sync-Safe` |
| [`Spatial`](#spatial) | C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕 | 38 | `Sync-Safe` |
| [`HttpClient`](#httpclient) | 异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞） | 14 | `Async-NonBlocking` |
| [`Audio`](#audio) | 独立 5 轨无锁 SPSC 流式音频与 3D 空间音效 | 18 | `Render-Only` |
| [`AssetLoader`](#assetloader) | 高速资源流式解码与多厂商 GPU 纹理格式适配 | 9 | `Render-Only` |
| [`Instancing`](#instancing) | D3D9Ex SM3.0 硬件实例化与千怪 VAT | 30 | `Render-Only` |
| [`AnimHook`](#animhook) | 单位骨骼动画接管、视觉插值与对象池原子重置钩子 | 23 | `Render-Only` |
| [`RenderEngineU3D`](#renderengineu3d) | U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览） | 73 | `Render-Only` |
| [`Core`](#core) | 核心引擎与生命周期 | 11 | `Lifecycle` |
| [`ModernFX`](#modernfx) | 现代地表预警、合批飘字与后处理栈 | 27 | `Render-Only` |
| [`ImGui`](#imgui) | Dear ImGui 现代界面叠加层 | 58 | `Render-Only` |

## D3D9Hub

**D3D9 设备中心、GPU 画像与渲染接管**（共 **23** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_d3d9_get_gpu_profile_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query D3D9 GPU vendor/caps/depth-ladder/takeover profile as JSON. |
| `mmr_d3d9_get_pipeline_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query Plan B mid-layer D3D9 draw interception, HDR RT, split-compare and GPU timing telemetry JSON. |
| `mmr_d3d9_get_takeover_mode()` | `int32` | `Render-Only` | Return current render takeover mode (0/1/2). |
| `mmr_d3d9_hub_get_depth_capture_stats(out_active: uint32, out_d3dfmt: uint32, out_w: uint32, out_h: uint32)` | `int32` | `Local-Only` | Query active readable main-scene depth capture status, format and dimensions. |
| `mmr_d3d9_hub_get_evict_managed_count()` | `uint32` | `Render-Only` | Return cumulative D3D9 EvictManagedResources() invocations. |
| `mmr_d3d9_hub_get_gpu_timing(out_timing: uint32)` | `int32` | `Render-Only` | Query 40-byte non-blocking D3DQUERYTYPE_TIMESTAMP GPU latency and StateGuard reduction stats. |
| `mmr_d3d9_hub_get_render_write_violations()` | `uint32` | `Render-Only` | Return count of rejected snapshot writes attempted during render phase. |
| `mmr_d3d9_hub_is_in_render_phase()` | `int32` | `Render-Only` | Return 1 when the current thread is inside the D3D9 hub render phase. |
| `mmr_d3d9_hub_publish_render_snapshot(snap: uint32, instances: uint32, instance_count: uint32)` | `int32` | `Render-Only` | Publish a read-only frame snapshot into the wait-free S3 triple-buffer mailbox (rejected in render phase). |
| `mmr_d3d9_hub_register_trim_handler(cb: uint32, user_data: uint32)` | `uint32` | `Render-Only` | Register a render-thread GPU memory trim handler. |
| `mmr_d3d9_hub_request_memory_trim(pressure_level: int32)` | `int32` | `Render-Only` | Queue render-thread EvictManagedResources() and GPU trim handlers (throttled >=5s). |
| `mmr_d3d9_hub_reset_match()` | `void` | `Render-Only` | Clear match-scoped render snapshots, camera and takeover telemetry. |
| `mmr_d3d9_hub_set_depth_capture_enabled(enabled: int32)` | `int32` | `Render-Only` | Enable or disable Mode 2 readable INTZ/DF24 main-scene depth capture (Render-Only). |
| `mmr_d3d9_hub_set_trim_throttle_ms(throttle_ms: uint32)` | `void` | `Render-Only` | Configure minimum interval in milliseconds between GPU memory trims (default 5000). |
| `mmr_d3d9_hub_unregister_trim_handler(handle: uint32)` | `int32` | `Render-Only` | Unregister a render-thread GPU memory trim handler. |
| `mmr_d3d9_set_split_compare(split_x: float)` | `int32` | `Render-Only` | Set Plan B real-time split-screen compare divider (<=0 off, 0..1 left vanilla vs right Plan B). |
| `mmr_d3d9_set_takeover_mode(mode: int32)` | `int32` | `Render-Only` | Set render takeover mode (0=passthrough, 1=enhanced overlay, 2=full scene); returns 1 on success. |
| `mmr_engine_d3d9_get_device()` | `uint32` | `Render-Only` | Return active D3D9 device pointer address. |
| `mmr_engine_d3d9_is_ex()` | `int32` | `Render-Only` | Return 1 when D3D9Ex device mode is active. |
| `mmr_engine_d3d9_register_observer(event_mask: uint32, priority: int32, cb: uint32, user_data: uint32)` | `uint32` | `Render-Only` | Register a D3D9 frame lifecycle observer. |
| `mmr_engine_d3d9_register_resource(desc: uint32)` | `uint32` | `Render-Only` | Register a D3DPOOL_DEFAULT resource lifecycle descriptor. |
| `mmr_engine_d3d9_unregister_observer(handle: uint32)` | `int32` | `Render-Only` | Unregister a D3D9 frame lifecycle observer. |
| `mmr_engine_d3d9_unregister_resource(handle: uint32)` | `int32` | `Render-Only` | Unregister a managed D3D9 resource. |

## JASS

**JASS 虚拟机桥接**（共 **2** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_engine_jass_parse_signature(sig: string, out_info: uint32)` | `int32` | `Sync-Safe` | Parse a JASS native signature descriptor. |
| `mmr_engine_jass_reset_match()` | `void` | `Sync-Safe` | Reset match-scoped JASS callback generation. |

## PyHost

**嵌入式 Python 3.14 宿主、高 2GB Arena 与零拷贝批处理桥**（共 **12** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_engine_py_exec(code_utf8: string)` | `int32` | `Lifecycle` | Execute a UTF-8 Python snippet under the GIL. |
| `mmr_engine_py_frame_pump()` | `int32` | `Lifecycle` | Run throttled studio_bridge frame pump (stays alive when paused). |
| `mmr_engine_py_get_reset_count()` | `uint32` | `Lifecycle` | Return cumulative completed match reset count. |
| `mmr_engine_py_init(py_dll_path: uint32, py_home_dir: uint32, pump_interval_ms: uint32)` | `int32` | `Lifecycle` | Dynamically initialize embedded PSF CPython 3.14 host without static python314.lib linkage. |
| `mmr_engine_py_is_ready()` | `int32` | `Lifecycle` | Return 1 when embedded Python host is initialized. |
| `mmr_engine_py_mount_mpak(tag: string, buf: uint32, size: uint32)` | `int32` | `Lifecycle` | Mount an in-memory MPAK v1 archive into _mmr_importer. |
| `mmr_engine_py_run_entry(module_name: string)` | `int32` | `Lifecycle` | Import and run the map entry module (default war3map). |
| `mmr_engine_py_shutdown()` | `void` | `Lifecycle` | Shut down embedded CPython 3.14 host cleanly. |
| `mmr_engine_py_unmount_all_mpaks()` | `void` | `Lifecycle` | Unmount all mounted MPAK archives. |
| `mmr_py_host_create_ro_buffer_view(buf_name: string, ptr: uint32, byte_size: uint32, elem_size: uint32, elem_count: uint32, fmt_code: string)` | `uint32` | `Lifecycle` | Register a generation-tagged read-only zero-copy SoA memoryview buffer handle for Python. |
| `mmr_py_host_get_mem_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query CPython 3.14 high-2GB arena allocator and trim telemetry as JSON. |
| `mmr_py_host_trim_memory(pressure_level: int32)` | `int32` | `Lifecycle` | Queue a simulation-safepoint Python GC & cache trim request for pressure_level (0..3). |

## MmrJapi

**1.27a 纯净 MMR JAPI、原生 0x6B 二进制同步、CUnit 批量快照与二进制 SLK**（共 **18** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_engine_japi_api_count()` | `uint32` | `Sync-Safe` | Return total number of unified pure MMR JAPI functions (838). |
| `mmr_engine_japi_get_tick_interval()` | `float` | `Sync-Safe` | Return calibrated deterministic game tick interval in seconds (default 0.01). |
| `mmr_engine_japi_has_api(func_name: string)` | `int32` | `Sync-Safe` | Return 1 when a pure MMR JAPI name is supported. |
| `mmr_engine_japi_install_127a()` | `int32` | `Local-Only` | Install verified 1.27a pure MMR JAPI, 0x6B sync and match-teardown hooks. |
| `mmr_engine_japi_slk_load_binary(buf: uint32, size: uint32, has_level_col: int32)` | `int32` | `Sync-Safe` | Load binary War3 object table (w3u/w3t/w3b/w3d/w3a/w3h/w3q) into global SLK store. |
| `mmr_japi_get_host_policy()` | `int32` | `Local-Only` | Return active host sovereignty policy (0=dominant, 1=standalone, 2=defer). |
| `mmr_japi_is_defer_effective()` | `int32` | `Local-Only` | Return 1 only when explicit conservative host defer policy (mode 2) is active; 0 in default MMR-dominant mode. |
| `mmr_japi_set_host_policy(mode: int32)` | `int32` | `Local-Only` | Set host sovereignty policy (0=MMR dominant default, 1=force standalone, 2=conservative defer); 0 ok, -1 invalid. |
| `mmr_japi_should_defer_to_host(func_name: string)` | `int32` | `Local-Only` | Return 1 when an API should defer to the host platform under mode 2. |
| `mmr_japi_snapshot_collect_units(handles: uint32, count: uint32, out_buf: uint32, out_cap: uint32)` | `uint32` | `Sync-Safe` | Batch zero-copy read of War3 1.27a CUnit state into 32-byte mmr_unit_snapshot_pod_t array. |
| `mmr_japi_snapshot_collect_units_ex(handles: uint32, count: uint32, out_buf: uint32, out_cap: uint32, out_valid_count: uint32)` | `uint32` | `Sync-Safe` | Extended batch 32-byte CUnit snapshot collector additionally reporting valid unit count. |
| `mmr_japi_snapshot_is_live_mode()` | `int32` | `Local-Only` | Return 1 when verified live War3 1.27a CUnit memory snapshot mode is active, 0 otherwise. |
| `mmr_japi_snapshot_set_mock_reader(reader: uint32, user_data: uint32)` | `void` | `Local-Only` | Register or clear offline CUnit snapshot mock reader callback (ignored when live 1.27a memory is active). |
| `mmr_japi_sync_get_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query native 0x6B sync TX/RX/CRC/queue telemetry counters as JSON. |
| `mmr_japi_sync_rx_packet_raw(sender_slot: uint32, cache_name: string, mission_key: string, key: string, val: int32)` | `int32` | `Sync-Safe` | Feed raw 0x6B wire fields directly into the C reassembler path (offline/self-test injection). |
| `mmr_japi_sync_send_bytes(key: string, data: uint32, byte_len: uint32, priority: int32)` | `int32` | `Sync-Safe` | Queue a NUL-safe raw binary payload (up to 65535B) for native 0x6B sync broadcast. |
| `mmr_japi_sync_set_rx_callback(cb: uint32, user_data: uint32)` | `void` | `Sync-Safe` | Register or clear direct zero-copy binary RX callback invoked on 0x6B reassembly completion. |
| `mmr_japi_sync_tick_flush()` | `uint32` | `Sync-Safe` | Drain queued 0x6B priority TX chunks under <=512B wire-byte tick budget and dual token buckets. |

## InlineHook

**x86 链式内联钩子与非 LIFO 兼容诊断**（共 **2** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_inline_hook_get_chained_install_count()` | `uint32` | `Local-Only` | Return count of cooperative chained E9/hotpatch inline hook installations. |
| `mmr_inline_hook_get_non_lifo_bypass_count()` | `uint32` | `Local-Only` | Return count of Non-LIFO inline hook uninstalls switched to atomic bypass relay. |

## EnvCompat

**War3 多版本指纹与 KK 对战平台环境探测**（共 **4** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_env_detect()` | `uint32` | `Local-Only` | Re-probe War3 version fingerprint and host platform; return MMR_ENV_* flags. |
| `mmr_env_get_compat_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query War3 version fingerprint and KK/YDWE/DzAPI/overlay compatibility as JSON. |
| `mmr_env_get_deep_diag_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query read-only KK/OBS/RTSS/ReShade/DXVK overlay and 12-anchor deep compatibility diagnostics JSON. |
| `mmr_env_get_flags()` | `uint32` | `Local-Only` | Return cached MMR_ENV_* environment compatibility flags. |

## VaVault

**2GB 非 LAA 页文件冷备份泄洪池**（共 **6** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_va_vault_free(vault_handle: uint64)` | `int32` | `Local-Only` | Release a VaVault cold blob handle. |
| `mmr_va_vault_get_size(vault_handle: uint64)` | `uint32` | `Local-Only` | Query byte size of a VaVault generation-tagged handle (0 if invalid/freed). |
| `mmr_va_vault_get_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query Wait-Free VaVault pagefile commitment and mapped-view telemetry JSON. |
| `mmr_va_vault_put(data: uint32, byte_size: uint32, lifetime: int32)` | `uint64` | `Local-Only` | Spill cold non-sensitive visual data into anonymous pagefile VaVault with 0 bytes resident VA. |
| `mmr_va_vault_read(vault_handle: uint64, rel_offset: uint32, dst: uint32, byte_len: uint32)` | `uint32` | `Local-Only` | Read cold payload from VaVault via transient 64 KiB-aligned sliding mapping window. |
| `mmr_va_vault_trim_memory(pressure_level: int32)` | `int32` | `Local-Only` | Apply VA-Guard pressure level (0..3) to VaVault sliding window and reclaim empty chunks. |

## VAGuard

**32 位 LAA 虚拟地址水位监控与长局压力瘦身**（共 **11** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_va_guard_alloc_high(size: uint32)` | `uint32` | `Local-Only` | Allocate VirtualAlloc memory preferring high 2GB (MEM_TOP_DOWN) when LAA is active. |
| `mmr_va_guard_free_high(ptr: uint32)` | `void` | `Local-Only` | Free a block previously allocated by mmr_va_guard_alloc_high. |
| `mmr_va_guard_get_level()` | `int32` | `Local-Only` | Return current VA pressure level (0=NORMAL, 1=WARN, 2=HIGH, 3=CRITICAL). |
| `mmr_va_guard_get_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query VA-Guard LAA status, low-2GB free block, pressure level and trim telemetry as JSON. |
| `mmr_va_guard_init()` | `int32` | `Local-Only` | Initialize 32-bit LAA virtual-address pressure monitor and trim callback bus. |
| `mmr_va_guard_is_laa()` | `int32` | `Local-Only` | Return 1 when process has 4GB Large-Address-Aware (>2GB) virtual address space. |
| `mmr_va_guard_register_trim_cb(name: string, cb: uint32, ctx: uint32)` | `int32` | `Local-Only` | Register a named memory-pressure trim callback. |
| `mmr_va_guard_reset_match()` | `void` | `Local-Only` | Reset match-scoped VA pressure state back to L0 NORMAL. |
| `mmr_va_guard_shutdown()` | `void` | `Local-Only` | Shut down VA-Guard pressure monitor and drain active trim callbacks. |
| `mmr_va_guard_tick_fast()` | `int32` | `Local-Only` | 1Hz lock-free throttled VA pressure sample & hysteresis trim dispatcher. |
| `mmr_va_guard_unregister_trim_cb(name: string)` | `int32` | `Local-Only` | Unregister a named memory-pressure trim callback. |

## MdxAlgo

**MDX 骨骼蒙皮与批量视锥 LOD 算法**（共 **10** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_mdx_bake_multi_clip_bone_vat(model: uint32, clip_indices: uint32, clip_count: uint32, frames_per_clip: uint32, out_mat3x4_frames: uint32, max_floats: uint32, out_bone_count: uint32, out_total_frames: uint32)` | `int32` | `Render-Only` | Bake multiple skeletal animation clips into a contiguous row-major 3x4 bone matrix VAT buffer. |
| `mmr_mdx_cull_and_lod_batch(frustum_planes: uint32, camera_xyz: uint32, lod_dist_sq: uint32, max_cull_dist_sq: float, aabbs_6f: uint32, count: uint32, out_lod_tier: uint32)` | `uint32` | `Render-Only` | 4-wide SSE2 batch frustum culling and exact double squared-distance LOD tiering. |
| `mmr_mdx_destroy(model: uint32)` | `void` | `Render-Only` | Destroy a model handle returned by mmr_mdx_parse_memory. |
| `mmr_mdx_eval_lod_q16_batch(cam_x_q16: int32, cam_y_q16: int32, cam_z_q16: int32, thresholds_sq_q16: uint32, max_cull_dist_sq_q16: uint64, positions_xyz_q16: uint32, count: uint32, out_lod_tier: uint32)` | `uint32` | `Render-Only` | Pure-integer Q16.16 4-wide SSE2 deterministic distance-squared LOD tiering. |
| `mmr_mdx_eval_pose_blend(model: uint32, seq_a: uint32, time_a_ms: float, seq_b: uint32, time_b_ms: float, blend_alpha: float, out_mat4x4: uint32, max_bones: uint32)` | `uint32` | `Render-Only` | Evaluate shortest-arc SLERP dual-clip bone pose cross-fade with zero per-frame heap alloc. |
| `mmr_mdx_eval_skinned_mesh_blend(model: uint32, mesh_index: uint32, seq_a: uint32, time_a_ms: float, seq_b: uint32, time_b_ms: float, blend_alpha: float, out_xyz_3f: uint32, max_verts: uint32)` | `int32` | `Render-Only` | Evaluate skinned vertex positions for a dual-clip blended skeletal pose. |
| `mmr_mdx_get_material_textures(model: uint32, material_index: uint32, out_diffuse_tex: uint32, out_normal_tex: uint32, out_emissive_tex: uint32, out_base_color: uint32)` | `int32` | `Render-Only` | Query diffuse, normal and emissive texture indices plus base color factor for a model material. |
| `mmr_mdx_get_merged_mesh_geometry(model: uint32, out_pos_norm_uv: uint32, max_verts: uint32, out_vert_count: uint32, out_indices: uint32, max_indices: uint32, out_index_count: uint32, out_primary_tex_index: uint32)` | `int32` | `Render-Only` | Merge all model submeshes into a single interleaved vertex/index stream. |
| `mmr_mdx_get_mesh_geometry(model: uint32, mesh_index: uint32, out_pos_norm_uv: uint32, max_verts: uint32, out_vert_count: uint32, out_indices: uint32, max_indices: uint32, out_index_count: uint32)` | `int32` | `Render-Only` | Extract read-only interleaved static mesh vertices (8 floats/vert) and uint32 triangle indices. |
| `mmr_mdx_parse_memory(data: uint32, byte_len: uint32, out_model: uint32)` | `int32` | `Render-Only` | Parse a .glb or .mdx model from memory with bounded anti-DoS budget. |

## VfxSystem

**四合一现代化 GPU 特效系统（软粒子 / 3D 刀光丝带 / 闪电链 / .mmrfx & .efk）**（共 **30** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_vfx_beam_set_bezier(beam_id: uint32, ctrl_x: float, ctrl_y: float, ctrl_z: float, taper_end: float, ghost_fade_sec: float)` | `int32` | `Render-Only` | Configure quadratic Bezier curve, taper and crossfade ghost duration on an active 3D beam. |
| `mmr_vfx_beam_update_endpoints(beam_id: uint32, sx: float, sy: float, sz: float, ex: float, ey: float, ez: float)` | `int32` | `Render-Only` | Update start and end world positions of an active 3D beam or lightning bolt. |
| `mmr_vfx_clear_all()` | `void` | `Render-Only` | Clear all active VFX particles, emitters, ribbons, beams and asset instances. |
| `mmr_vfx_emitter_burst(emitter_id: uint32, count: uint32)` | `int32` | `Render-Only` | Trigger an immediate particle burst on an active VFX emitter. |
| `mmr_vfx_emitter_set_ext(ext: uint32)` | `int32` | `Render-Only` | Attach 116-byte v2 extension (render mode, shape, Curl Noise, terrain bounce, dissolve, distortion, auto-light, sub-emitter) to an emitter. |
| `mmr_vfx_emitter_set_transform(emitter_id: uint32, x: float, y: float, z: float, yaw: float)` | `int32` | `Render-Only` | Update an active VFX emitter world position and yaw orientation. |
| `mmr_vfx_get_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query Wait-Free VFX active particle/ribbon/beam/asset counts and step latency JSON. |
| `mmr_vfx_load_asset_memory(tag: string, bytes_ptr: uint32, byte_len: uint32)` | `uint32` | `Render-Only` | Load a composite .mmrfx JSON or Effekseer .efk/.efkefc VFX asset from memory (<=4 MiB). |
| `mmr_vfx_register_texture_memory(tag: string, bytes_ptr: uint32, byte_len: uint32)` | `uint32` | `Render-Only` | Decode and register a custom VFX texture (PNG/WebP/DDS/TGA) from memory. |
| `mmr_vfx_ribbon_create(desc: uint32)` | `uint32` | `Render-Only` | Create a 3D blade-arc Catmull-Rom or projectile camera-facing ribbon trail (52-byte desc). |
| `mmr_vfx_ribbon_destroy(ribbon_id: uint32)` | `int32` | `Render-Only` | Destroy a 3D ribbon trail handle. |
| `mmr_vfx_ribbon_push_blade(ribbon_id: uint32, base_x: float, base_y: float, base_z: float, tip_x: float, tip_y: float, tip_z: float)` | `int32` | `Render-Only` | Append a dual-anchor sword blade base+tip sample to a 3D ribbon arc. |
| `mmr_vfx_ribbon_push_point(ribbon_id: uint32, x: float, y: float, z: float, width_override: float)` | `int32` | `Render-Only` | Append a single camera-facing projectile sample point to a 3D ribbon trail. |
| `mmr_vfx_ribbon_push_sample(ribbon_id: uint32, ax: float, ay: float, az: float, bx: float, by: float, bz: float, width_override: float)` | `int32` | `Render-Only` | Append a world-space point or dual-anchor blade sample to a 3D ribbon trail. |
| `mmr_vfx_set_auto_light_enabled(enabled: int32)` | `int32` | `Render-Only` | Enable or disable automatic dynamic point light submission from bright VFX. |
| `mmr_vfx_set_distortion_enabled(enabled: int32)` | `int32` | `Render-Only` | Enable or disable screen-space distortion quad submission from VFX. |
| `mmr_vfx_set_terrain_height_enabled(enabled: int32)` | `int32` | `Render-Only` | Enable or disable terrain height collision bounce for VFX particles. |
| `mmr_vfx_spawn_asset(asset_id: uint32, x: float, y: float, z: float, yaw: float, scale: float)` | `uint32` | `Render-Only` | Spawn a multi-layer composite .mmrfx or .efk VFX instance at a world transform. |
| `mmr_vfx_spawn_beam(desc: uint32)` | `uint32` | `Render-Only` | Spawn a 3D procedural energy beam or fractal branching lightning bolt (76-byte desc). |
| `mmr_vfx_spawn_chain_lightning(desc: uint32)` | `uint32` | `Render-Only` | Spawn a 92-byte multi-hop chain lightning bolt (A->B->C->D) with Bezier bend, ghost fade, impact sparks and auto dynamic lights. |
| `mmr_vfx_spawn_emitter(desc: uint32)` | `uint32` | `Render-Only` | Spawn a GPU soft-flipbook particle emitter (140-byte mmr_vfx_emitter_desc_t). |
| `mmr_vfx_spawn_particles(desc: uint32, count: uint32)` | `int32` | `Render-Only` | Directly spawn one-shot burst particles from a 140-byte emitter descriptor. |
| `mmr_vfx_spawn_ring(desc: uint32)` | `uint32` | `Render-Only` | Spawn a true 3D Ring shockwave/magic-circle geometry instance (96-byte desc). |
| `mmr_vfx_stop_asset_instance(instance_id: uint32)` | `int32` | `Render-Only` | Stop a spawned composite .mmrfx/.efk VFX asset instance by handle. |
| `mmr_vfx_stop_beam(beam_id: uint32)` | `int32` | `Render-Only` | Stop an active 3D beam or lightning bolt by handle. |
| `mmr_vfx_stop_emitter(emitter_id: uint32)` | `int32` | `Render-Only` | Stop an active particle emitter by handle. |
| `mmr_vfx_stop_ring(ring_id: uint32)` | `int32` | `Render-Only` | Stop an active 3D Ring VFX instance by handle. |
| `mmr_vfx_trim_memory(pressure_level: int32)` | `int32` | `Render-Only` | Apply VA-Guard pressure level (0..3) to trim cold VFX textures and assets (<=12 MiB cap). |
| `mmr_vfx_unload_asset(asset_id: uint32)` | `int32` | `Render-Only` | Unload a previously loaded VFX composite asset. |
| `mmr_vfx_unregister_texture(tex_id: uint32)` | `int32` | `Render-Only` | Unregister a custom VFX texture by handle. |

## AdvancedLighting

**高级光影（INTZ 分级景深 / 热浪 / 阴影 / 昼夜光雾）**（共 **15** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_fx_adv_add_heat_emitter(emitter: uint32)` | `int32` | `Render-Only` | Upsert a localized heat haze screen-space distortion emitter (max 64). |
| `mmr_fx_adv_eval_day_night(time_of_day: float, out_state: uint32)` | `int32` | `Render-Only` | Evaluate continuous 24-hour sun direction, ambient light and atmospheric fog state. |
| `mmr_fx_adv_get_config(out_cfg: uint32)` | `int32` | `Render-Only` | Read current advanced lighting configuration. |
| `mmr_fx_adv_get_stats(out_stats: uint32)` | `void` | `Local-Only` | Query advanced lighting hardware tier, shader and reset telemetry. |
| `mmr_fx_adv_get_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query advanced lighting telemetry counters as JSON. |
| `mmr_fx_adv_init()` | `int32` | `Render-Only` | Initialize tiered INTZ/R16F/APPROX DoF, heat haze, directional shadow and day-night fog subsystem. |
| `mmr_fx_adv_probe_depth_tier(device: uint32, msaa_active: int32)` | `int32` | `Render-Only` | Probe active D3D9 device for INTZ / MRT R16F / APPROX depth tier with MSAA fallback. |
| `mmr_fx_adv_remove_heat_emitter(id: uint32)` | `int32` | `Render-Only` | Remove an active heat haze emitter by ID. |
| `mmr_fx_adv_remove_point_light(light_id: uint32)` | `int32` | `Render-Only` | Remove a dynamic point light by id (id=0 clears all lights). |
| `mmr_fx_adv_render_d3d9(device: uint32, dt: float)` | `int32` | `Render-Only` | Execute StateBlock-guarded advanced lighting passes on the active D3D9 device. |
| `mmr_fx_adv_reset_match()` | `void` | `Render-Only` | Clear active heat haze emitters and frame counters on match reset. |
| `mmr_fx_adv_set_config(cfg: uint32)` | `int32` | `Render-Only` | Update advanced lighting DoF, heat haze, optional shadow map and day-night configuration. |
| `mmr_fx_adv_set_force_depth_tier(tier: int32)` | `void` | `Render-Only` | Override depth tier selection (0=auto, 1=INTZ, 2=R16F, 3=APPROX). |
| `mmr_fx_adv_set_point_light(light: uint32)` | `int32` | `Render-Only` | Upsert a 40-byte dynamic world/screen point light for Plan B Mode 2 lighting (max 64). |
| `mmr_fx_adv_shutdown()` | `void` | `Render-Only` | Shut down advanced lighting subsystem and release all D3D9 targets and shaders. |

## SyncDiag

**联机零异步 FPU 锁帧、50 帧信标哨兵、渲染隔离与 Diff 诊断**（共 **29** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_sync_assert_sim_thread(op_name: string)` | `int32` | `Sync-Safe` | Return 1 on simulation thread; 0 and record RENDER_THREAD_MUTATION when called during render phase. |
| `mmr_sync_beacon_decode(in_buf: uint32, in_len: uint32, out_beacon: uint32)` | `int32` | `Sync-Safe` | Decode an exact 16-byte little-endian sync checkpoint beacon into mmr_sync_beacon_t (returns 1 on success). |
| `mmr_sync_beacon_encode(beacon: uint32, out_buf: uint32, out_cap: uint32)` | `int32` | `Sync-Safe` | Encode a 16-byte deterministic sync checkpoint beacon into little-endian wire bytes (returns 16 on success). |
| `mmr_sync_diag_begin_frame(tick: uint32, rng_seed: uint32)` | `int32` | `Sync-Safe` | Start recording a deterministic tick frame with initial RNG seed. |
| `mmr_sync_diag_compare_peer_frame(tick: uint32, peer_combined_hash64: uint64)` | `int32` | `Sync-Safe` | Compare buffered tick combined hash against peer digest (1=match, 0=desync latched, -1=evicted). |
| `mmr_sync_diag_compare_peer_frame_ex(tick: uint32, peer_combined_hash64: uint64, peer_rng_hash64: uint64, peer_rng_calls: uint32)` | `int32` | `Sync-Safe` | Compare peer frame digest and classify RNG_DIVERGENCE vs HASH_MISMATCH. |
| `mmr_sync_diag_end_frame(game_checksum32: uint32, spatial_checksum64: uint64)` | `uint64` | `Sync-Safe` | Finalize the active frame, store in the 256-frame ring and return combined FNV-1a 64-bit hash. |
| `mmr_sync_diag_export_snapshot_json(buf: uint32, cap: int32, last_n_frames: uint32)` | `int32` | `Sync-Safe` | Export last N buffered frames and events as JSON for Studio Desync Diff Diagnoser (-1 if cap too small). |
| `mmr_sync_diag_get_divergence_info(out_info: uint32, struct_size: uint32)` | `int32` | `Sync-Safe` | Query 64-byte latched multi-slot beacon divergence summary with struct_size ABI handshake. |
| `mmr_sync_diag_get_divergence_json(buf: uint32, cap: int32)` | `int32` | `Sync-Safe` | Export latched multi-slot beacon divergence and frozen diagnostic ring report as compact JSON. |
| `mmr_sync_diag_get_local_slot()` | `uint32` | `Sync-Safe` | Return configured local player slot index (0..11) for desync beacon sentinel. |
| `mmr_sync_diag_get_stats(out_stats: uint32)` | `void` | `Local-Only` | Query sync diagnostic frame count, total events and first diverged tick. |
| `mmr_sync_diag_get_stats_ex(out_stats: uint32, struct_size: uint32)` | `int32` | `Local-Only` | Query 56-byte extended sync diagnostics (fpu_drift_count, render_mutation_violations, root cause). |
| `mmr_sync_diag_get_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query sync diagnostic telemetry counters as JSON. |
| `mmr_sync_diag_ingest_peer_beacon(sender_slot: uint32, buf16: uint32, byte_len: uint32)` | `int32` | `Sync-Safe` | Ingest a peer 16-byte checkpoint beacon and detect out-of-order frame divergence (2=matched, 1=stored, 0=diverged, -1=err). |
| `mmr_sync_diag_init()` | `int32` | `Sync-Safe` | Initialize 256-frame multiplayer desync diagnostic ring buffer. |
| `mmr_sync_diag_is_enabled()` | `int32` | `Sync-Safe` | Return 1 when multiplayer desync recording is enabled. |
| `mmr_sync_diag_record_event(tag: string, arg0: uint32, arg1: uint32, arg2: uint32)` | `int32` | `Sync-Safe` | Record one sanitized sync event (up to 32 per frame) into the active frame. |
| `mmr_sync_diag_record_local_beacon(frame_idx: uint32, state_hash: uint32, rng_lo: uint32, entity_count: uint32, flags: uint32)` | `int32` | `Sync-Safe` | Record local player checkpoint beacon into 12-slot x 16-frame sentinel (2=matched, 1=stored, 0=diverged, -1=err). |
| `mmr_sync_diag_record_rng(rng_value: uint32)` | `int32` | `Sync-Safe` | Fold one sampled random value into the current frame FNV-1a 64-bit RNG stream hash. |
| `mmr_sync_diag_reset_match()` | `void` | `Sync-Safe` | Clear buffered sync frames, events and divergence latches on match reset. |
| `mmr_sync_diag_root_cause_name(cause_code: uint32)` | `string` | `Sync-Safe` | Return canonical root-cause identifier (NONE/FPU_CW_DRIFT/RENDER_THREAD_MUTATION/HASH_MISMATCH/RNG_DIVERGENCE). |
| `mmr_sync_diag_set_enabled(enabled: int32)` | `void` | `Sync-Safe` | Enable or disable per-frame desync diagnostic recording (zero-impact when disabled). |
| `mmr_sync_diag_set_local_slot(local_slot: uint32)` | `int32` | `Sync-Safe` | Configure local player slot index (0..11) for multi-slot desync beacon sentinel. |
| `mmr_sync_diag_shutdown()` | `void` | `Sync-Safe` | Shut down multiplayer desync diagnostic subsystem. |
| `mmr_sync_enter_det_tick(out_prev: uint32)` | `int32` | `Sync-Safe` | Lock x87 53-bit RN-even and canonical MXCSR for a deterministic tick; records drift. |
| `mmr_sync_is_render_thread_phase()` | `int32` | `Sync-Safe` | Return 1 when the current thread is inside render phase. |
| `mmr_sync_leave_det_tick(prev: uint32)` | `void` | `Sync-Safe` | Restore caller x87/MXCSR state saved by mmr_sync_enter_det_tick. |
| `mmr_sync_set_render_thread_phase(in_render: int32)` | `void` | `Sync-Safe` | Enter/leave render phase on the current thread (nesting-aware TLS). |

## Spatial

**C/SSE2 确定性空间网格、v2.5 CCD/OBB/Cone/双缓冲插值与零 Handle 弹幕**（共 **38** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_spatial_bulk_sync_units(units: uint32, count: uint32)` | `int32` | `Sync-Safe` | Transactionally replace unit positions from a flat array and rebuild the spatial grid. |
| `mmr_spatial_destroy_projectile(id: uint32)` | `int32` | `Sync-Safe` | Destroy an active zero-Handle projectile by ID. |
| `mmr_spatial_export_render_instances(out_instances: uint32, max_instances: uint32)` | `uint32` | `Render-Only` | Copy strictly read-only render instance snapshot (never mutates simulation). |
| `mmr_spatial_export_render_instances_32b(out_pod32: uint32, max_count: uint32, archetype_filter: uint32)` | `uint32` | `Render-Only` | Zero-copy 32-byte POD pack of active units (0xFFFFFFFF=ALL, unaligned-safe, wait-free vs sim). |
| `mmr_spatial_export_render_instances_32b_interp(out_pod32: uint32, max_count: uint32, archetype_filter: uint32, alpha: float)` | `uint32` | `Render-Only` | Wait-free unaligned-safe 32-byte POD interpolated render export with archetype filter and teleport snap. |
| `mmr_spatial_export_render_instances_interp(out_instances: uint32, max_instances: uint32, alpha: float)` | `uint32` | `Render-Only` | Wait-free read-only logic-render interpolated snapshot export with shortest-arc yaw and teleport anti-streaking. |
| `mmr_spatial_get_api_table()` | `uint32` | `Sync-Safe` | Return versioned C function pointer table for Cython PyCapsule zero-ctypes calls. |
| `mmr_spatial_get_hit_event_buffer(out_ptr: uint32, out_stride: uint32, out_capacity: uint32)` | `int32` | `Sync-Safe` | Expose persistent flat hit-event POD buffer for zero-copy Python memoryview. |
| `mmr_spatial_get_perf_stats(out_stats: uint32)` | `int32` | `Local-Only` | Query 96-byte spatial v2 performance and determinism telemetry struct. |
| `mmr_spatial_get_perf_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query spatial v2 throughput, SIMD state and 64-bit state hash as JSON. |
| `mmr_spatial_get_projectile_buffer(out_ptr: uint32, out_stride: uint32, out_capacity: uint32)` | `int32` | `Sync-Safe` | Expose persistent flat projectile POD buffer for zero-copy Python memoryview. |
| `mmr_spatial_get_render_instance_buffer(out_ptr: uint32, out_count: uint32, out_stride: uint32)` | `int32` | `Render-Only` | Expose zero-copy read-only render instance mailbox buffer. |
| `mmr_spatial_get_simd_mode()` | `int32` | `Sync-Safe` | Return 1 when SSE2 batch path is active. |
| `mmr_spatial_get_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query spatial engine telemetry and sync checksum as JSON. |
| `mmr_spatial_get_sync_checksum()` | `uint64` | `Sync-Safe` | Return deterministic 64-bit FNV-1a spatial sync checksum (low 32 bits in JASS). |
| `mmr_spatial_get_unit_buffer(out_ptr: uint32, out_stride: uint32, out_capacity: uint32)` | `int32` | `Sync-Safe` | Expose persistent flat unit POD buffer for zero-copy Python memoryview. |
| `mmr_spatial_init(cfg: uint32)` | `int32` | `Sync-Safe` | Initialize deterministic 2D spatial grid and zero-Handle projectile engine. |
| `mmr_spatial_mark_unit_teleport(entity_id: uint32)` | `int32` | `Render-Only` | Mark a spatial entity as teleported so next logic-render interpolation snaps cleanly without streaking. |
| `mmr_spatial_pick_nearest_local(x: float, y: float, out_handle: uint32)` | `uint32` | `Local-Only` | Local read-only nearest unit pick that never mutates sync state. |
| `mmr_spatial_query_circle_sync(x: float, y: float, radius: float, out_handles: uint32, cap: uint32)` | `uint32` | `Sync-Safe` | Deterministic sync circle query returning ascending HandleID list. |
| `mmr_spatial_query_cone(cx_q16: int32, cy_q16: int32, radius_q16: int32, yaw_q16: int32, half_angle_q16: int32, team_mask: uint32, exclude_entity: uint32, filter_flags: uint32, out_hits: uint32, max_hits: uint32)` | `uint32` | `Sync-Safe` | Deterministic Q16.16/int64 circular sector (cone) query sorted by (dist_sq_q16, entity_id). |
| `mmr_spatial_query_cone_sync(x: float, y: float, radius: float, angle: float, arc: float, out_handles: uint32, cap: uint32)` | `uint32` | `Sync-Safe` | Deterministic sync cone query returning ascending HandleID list. |
| `mmr_spatial_query_local_readonly(x: float, y: float, radius: float, out_handles: uint32, cap: uint32)` | `uint32` | `Local-Only` | Local read-only circle query for UI/hover that never mutates sync state. |
| `mmr_spatial_query_obb(cx_q16: int32, cy_q16: int32, half_len_q16: int32, half_wid_q16: int32, yaw_q16: int32, team_mask: uint32, exclude_entity: uint32, filter_flags: uint32, out_hits: uint32, max_hits: uint32)` | `uint32` | `Sync-Safe` | Deterministic Q16.16/int64 rotated rectangle (OBB) query sorted by (dist_sq_q16, entity_id). |
| `mmr_spatial_query_radius_batch(queries: uint32, query_count: uint32, out_hits: uint32, max_total_hits: uint32)` | `uint32` | `Sync-Safe` | Deterministic batch AoE radius queries emitting (query_idx, entity_id, dist_sq_q16). |
| `mmr_spatial_query_rect_sync(x0: float, y0: float, x1: float, y1: float, out_handles: uint32, cap: uint32)` | `uint32` | `Sync-Safe` | Deterministic sync AABB query returning ascending HandleID list. |
| `mmr_spatial_rebuild_grid()` | `void` | `Sync-Safe` | Rebuild the uniform 2D spatial grid explicitly. |
| `mmr_spatial_remove_unit(handle_id: uint32)` | `int32` | `Sync-Safe` | Remove a unit from the spatial index by HandleID. |
| `mmr_spatial_reset_match()` | `void` | `Sync-Safe` | Clear all spatial units, projectiles, hit rings and sync checksum on match reset. |
| `mmr_spatial_set_simd_mode(enable: int32)` | `int32` | `Sync-Safe` | Enable or disable SSE2 batch path (bit-exact with scalar path). |
| `mmr_spatial_shutdown()` | `void` | `Sync-Safe` | Shut down spatial and projectile engine. |
| `mmr_spatial_spawn_projectile(proj: uint32)` | `int32` | `Sync-Safe` | Spawn a zero-Handle projectile into the C simulation pool. |
| `mmr_spatial_step_projectiles(dt: float, out_hits: uint32, max_hits: uint32)` | `uint32` | `Sync-Safe` | Step all projectiles deterministically and emit sorted collision events. |
| `mmr_spatial_step_projectiles_batch(projs: uint32, proj_count: uint32, dt_q16: int32, out_hits: uint32, max_hits: uint32, out_state_hash: uint32)` | `uint32` | `Sync-Safe` | Deterministic batch projectile/homing step with grid collision; returns hit count. |
| `mmr_spatial_step_projectiles_ccd(projs: uint32, proj_count: uint32, dt_q16: int32, out_hits: uint32, max_hits: uint32, out_state_hash: uint32)` | `uint32` | `Sync-Safe` | Deterministic Q16.16 swept-capsule CCD projectile step sorted by (t_hit_q16, entity_id, proj_idx) with zero tunneling. |
| `mmr_spatial_step_units_kinematics_batch(units: uint32, count: uint32, params: uint32, out_state_hash: uint32)` | `uint32` | `Sync-Safe` | Deterministic Q16.16 batch unit movement, separation and bounds clamp; returns processed count. |
| `mmr_spatial_sweep_move(mover_entity_id: uint32, start_x_q16: int32, start_y_q16: int32, dx_q16: int32, dy_q16: int32, radius_q16: int32, unit_team_mask: uint32, sweep_flags: uint32, obstacles: uint32, obstacle_count: uint32, terrain_cb: uint32, terrain_user_data: uint32, out_result: uint32)` | `int32` | `Sync-Safe` | Deterministic Q16.16 swept-circle movement against obstacles, units, bounds and optional terrain blocker. |
| `mmr_spatial_upsert_unit(unit: uint32)` | `int32` | `Sync-Safe` | Insert or update a unit in the deterministic spatial index. |

## HttpClient

**异步 HTTPS 网络客户端（WinHTTP TLS / 轻量鉴权 / 限流重试 / 零主线程阻塞）**（共 **14** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_http_cancel(req_id: uint32)` | `int32` | `Async-NonBlocking` | Cancel a pending or in-flight HTTPS request immediately and abort active I/O or retry backoff. |
| `mmr_http_flush(max_wait_ms: uint32)` | `int32` | `Async-NonBlocking` | Wait up to max_wait_ms (clamped 0..5000) for current-match HTTPS requests to finish; returns remaining pending count. |
| `mmr_http_get_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query async HTTPS pool telemetry counters as compact JSON. |
| `mmr_http_get_status(req_id: uint32, out_meta: uint32)` | `int32` | `Async-NonBlocking` | Query request state (0=not found, 1=pending, 2=completed, 3=cancelled) and fill 48-byte mmr_http_response_meta_t. |
| `mmr_http_init(cfg: uint32)` | `int32` | `Async-NonBlocking` | Initialize async WinHTTP TLS worker pool with optional 48-byte mmr_http_config_t (NULL uses safe defaults). |
| `mmr_http_poll_ready(out_req_id: uint32)` | `int32` | `Async-NonBlocking` | Pop one completed or cancelled HTTPS request ID without blocking the game main thread. |
| `mmr_http_read_response_body(req_id: uint32, out_buf: uint32, out_cap: uint32)` | `int32` | `Async-NonBlocking` | Copy completed HTTPS response body bytes into caller buffer (pass NULL to query exact byte length). |
| `mmr_http_read_response_headers(req_id: uint32, out_buf: uint32, out_cap: uint32)` | `int32` | `Async-NonBlocking` | Copy completed UTF-8 response headers into caller buffer (pass NULL to query byte length excluding NUL). |
| `mmr_http_release(req_id: uint32)` | `int32` | `Async-NonBlocking` | Release completed or cancelled HTTPS request slot and free response buffers. |
| `mmr_http_reset_match()` | `void` | `Async-NonBlocking` | Cancel match-scoped HTTPS requests, drop pending results, clear host allowlist, and reset rate limiter. |
| `mmr_http_set_allowed_hosts(csv_hosts: string)` | `int32` | `Async-NonBlocking` | Set comma-separated allowed HTTPS hosts (exact or *.domain.com wildcard); NULL or empty clears the allowlist. |
| `mmr_http_set_config(cfg: uint32)` | `int32` | `Async-NonBlocking` | Update async HTTPS timeouts, retry limits, token-bucket rate limits, payload caps, and localhost security flags. |
| `mmr_http_shutdown()` | `void` | `Async-NonBlocking` | Cancel in-flight HTTPS requests, join worker threads, and unload WinHTTP cleanly. |
| `mmr_http_submit(method: string, url: string, headers_utf8: string, body: uint32, body_len: uint32, timeout_ms: uint32, flags: uint32)` | `int32` | `Async-NonBlocking` | Submit a non-blocking HTTPS request (GET/POST/PUT/DELETE/PATCH/HEAD) with custom headers and return positive req_id or negative error. |

## Audio

**独立 5 轨无锁 SPSC 流式音频与 3D 空间音效**（共 **18** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_audio_bgm_play(path: string, fade_in_ms: uint32, loop_start_ms: uint32, loop_end_ms: uint32)` | `int32` | `Render-Only` | Crossfade and loop a streaming BGM track with custom loop points. |
| `mmr_audio_bgm_stop(fade_out_ms: uint32)` | `void` | `Render-Only` | Fade out and stop active BGM tracks. |
| `mmr_audio_get_bus_volume(bus: int32)` | `float` | `Render-Only` | Get current linear gain for an audio bus. |
| `mmr_audio_get_diag_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query lock-free audio backend health and SPSC ring diagnostics as JSON. |
| `mmr_audio_get_stats(out_stats: uint32)` | `void` | `Local-Only` | Query active audio voice counts, bus gains and VFS streaming counters. |
| `mmr_audio_init(config: uint32)` | `int32` | `Render-Only` | Initialize 5-bus miniaudio streaming audio subsystem. |
| `mmr_audio_play_2d(bus: int32, path: string, volume: float, pitch_min: float, pitch_max: float, loop: int32)` | `uint32` | `Render-Only` | Play a 2D streaming sound with random pitch jitter. |
| `mmr_audio_play_3d(bus: int32, path: string, x: float, y: float, z: float, min_dist: float, max_dist: float, volume: float, pitch_min: float, pitch_max: float, enable_distance_lpf: int32)` | `uint32` | `Render-Only` | Play a 3D spatialized sound with equal-power panning and distance attenuation/LPF. |
| `mmr_audio_reset_match()` | `void` | `Render-Only` | Stop all active audio voices and clear bus filter state on match teardown. |
| `mmr_audio_set_3d_config(rolloff_model: int32, rolloff_factor: float, pan_spread: float)` | `int32` | `Render-Only` | Configure Render-Only 3D audio distance attenuation model, rolloff factor and stereo pan spread. |
| `mmr_audio_set_bus_lowpass(bus: int32, cutoff_hz: float)` | `int32` | `Render-Only` | Configure single-pole IIR lowpass cutoff frequency in Hz (0 disables). |
| `mmr_audio_set_bus_mute(bus: int32, muted: int32)` | `int32` | `Render-Only` | Mute or unmute an audio bus. |
| `mmr_audio_set_bus_volume(bus: int32, volume: float)` | `int32` | `Render-Only` | Set linear gain (0.0..4.0) for one of the 5 audio buses. |
| `mmr_audio_set_listener(x: float, y: float, z: float, fx: float, fy: float, fz: float, ux: float, uy: float, uz: float)` | `int32` | `Render-Only` | Update 3D audio listener position and orientation vectors. |
| `mmr_audio_set_voice_position(voice_id: uint32, x: float, y: float, z: float)` | `int32` | `Render-Only` | Smoothly update world position of an active 3D audio voice (Render-Only). |
| `mmr_audio_shutdown()` | `void` | `Render-Only` | Shut down audio subsystem and release all streaming voices. |
| `mmr_audio_stop_voice(voice_id: uint32)` | `int32` | `Render-Only` | Stop and release an active voice by handle. |
| `mmr_audio_trim_memory(pressure_level: int32)` | `int32` | `Render-Only` | Non-blocking audio cache and silent-voice budget trim under VA pressure (32/24/12/4 MiB). |

## AssetLoader

**高速资源流式解码与多厂商 GPU 纹理格式适配**（共 **9** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_asset_alpha_bleed_rgba32(pixels: uint32, width: uint32, height: uint32)` | `int32` | `Render-Only` | Apply in-place SSE2 2-pass RGB alpha-bleed on transparent edges (eliminates bilinear dark halos). |
| `mmr_asset_async_poll_ready(out_result: uint32)` | `int32` | `Render-Only` | Poll one decoded Render-Only texture payload from the async ready queue. |
| `mmr_asset_async_release_result(result: uint32)` | `void` | `Render-Only` | Release pixel memory owned by a polled mmr_asset_async_result_t. |
| `mmr_asset_async_submit(req: uint32)` | `int32` | `Render-Only` | Submit a Render-Only background async texture/icon/decal pre-decode request. |
| `mmr_asset_get_perf_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query render-only asset/ZVFS cache telemetry as JSON. |
| `mmr_asset_get_pressure_level()` | `int32` | `Render-Only` | Return active asset_loader VA pressure level (0..3). |
| `mmr_asset_get_simd_tier()` | `int32` | `Render-Only` | Return active asset_loader runtime SIMD tier (0=Scalar, 1=SSE2, 2=AVX2). |
| `mmr_asset_select_gpu_format(vendor_id: uint32, caps_flags: uint32, src_fmt: uint32)` | `uint32` | `Render-Only` | Negotiate BCn passthrough or BGRA8 fallback texture format for the GPU vendor/caps. |
| `mmr_asset_trim_memory(pressure_level: int32)` | `int32` | `Render-Only` | Dynamically shrink ZVFS LRU caches (64/16/4/0 MiB) and release idle ZSTD_DCtx pool slots. |

## Instancing

**D3D9Ex SM3.0 硬件实例化与千怪 VAT**（共 **30** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_inst_bake_vat_from_frames(archetype_id: uint32, base_pos_norm_uv: uint32, vert_count: uint32, indices: uint32, idx_count: uint32, baked_frames_xyz: uint32, frame_count: uint32, duration_sec: float)` | `int32` | `Render-Only` | Register a morph-VAT crowd archetype from pre-baked vertex frames (<=120 frames, <=16 MiB). |
| `mmr_inst_can_short_circuit_native()` | `int32` | `Render-Only` | Return 1 only when both shadow and picking consumers are closed and short-circuit is allowed. |
| `mmr_inst_clear_short_circuit_sigs()` | `void` | `Render-Only` | Clear all registered archetype short-circuit DrawCall signatures. |
| `mmr_inst_clear_short_circuit_zones()` | `void` | `Render-Only` | Clear all registered native draw short-circuit zones. |
| `mmr_inst_get_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query hardware instancing and VAT telemetry counters as JSON. |
| `mmr_inst_init()` | `int32` | `Render-Only` | Initialize D3D9Ex SM 3.0 hardware instancing and VAT subsystem. |
| `mmr_inst_probe_vtf_support(device: uint32)` | `int32` | `Render-Only` | Probe D3D9 device for SM 3.0 A32B32G32R32F Vertex Texture Fetch support. |
| `mmr_inst_register_crowd_archetype(archetype_id: uint32, desc: uint32)` | `int32` | `Render-Only` | Register a skinned crowd archetype mesh and VAT bone matrix table. |
| `mmr_inst_register_short_circuit_sig(sig: uint32)` | `int32` | `Render-Only` | Register a 24-byte precise DrawCall vertex/prim signature for safe archetype-level native short-circuiting. |
| `mmr_inst_register_short_circuit_zone(zone_id: uint32, x: float, y: float, z: float, radius: float)` | `int32` | `Render-Only` | Register a 3D world zone where native War3 unit draws are short-circuited by VAT instancing. |
| `mmr_inst_register_texture_memory(tag: string, bytes_ptr: uint32, byte_len: uint32)` | `uint32` | `Render-Only` | Register a D3DPOOL_DEFAULT texture in the shared instancing material LRU pool. |
| `mmr_inst_render_crowd_d3d9(device: uint32, view_proj_4x4: uint32)` | `int32` | `Render-Only` | Render submitted crowd archetypes via Tier A VAT VTF or Tier B legacy fallback. |
| `mmr_inst_render_projectiles_d3d9(device: uint32, view_proj_4x4: uint32)` | `int32` | `Render-Only` | Render submitted projectiles in a single SetStreamSourceFreq instanced DrawCall. |
| `mmr_inst_reset_match()` | `void` | `Render-Only` | Clear submitted projectile and crowd instance buffers on match reset. |
| `mmr_inst_set_archetype_clips(archetype_id: uint32, clips: uint32, clip_count: uint32)` | `int32` | `Render-Only` | Register multi-clip animation ranges inside a single VAT atlas for a crowd archetype. |
| `mmr_inst_set_archetype_lod_mesh(archetype_id: uint32, lod_level: uint32, verts: uint32, vcount: uint32, indices: uint32, icount: uint32)` | `int32` | `Render-Only` | Attach a simplified LOD 1..3 mesh to a VAT crowd archetype. |
| `mmr_inst_set_archetype_material(desc: uint32)` | `int32` | `Render-Only` | Bind 48-byte PBR-Lite texture/team-mask/lighting material descriptor to a VAT crowd archetype. |
| `mmr_inst_set_cull_lod_config(enable_cull: int32, lod1_dist: float, lod2_dist: float, lod3_dist: float, max_cull_dist: float)` | `int32` | `Render-Only` | Configure render-thread frustum culling and 4-tier distance LOD thresholds for VAT crowds. |
| `mmr_inst_set_force_legacy_fallback(enabled: int32)` | `void` | `Render-Only` | Force Tier B legacy shared-pose constant-table fallback mode (<=16 buckets). |
| `mmr_inst_set_projectile_style(style: uint32)` | `int32` | `Render-Only` | Configure 28-byte projectile instancing visual style (texture, Additive/Alpha, billboard, velocity stretch, HDR). |
| `mmr_inst_set_takeover_policy(policy: uint32)` | `void` | `Render-Only` | Configure native scene takeover safety policy (shadow & picking consumer gate). |
| `mmr_inst_shutdown()` | `void` | `Render-Only` | Shut down D3D9 hardware instancing subsystem and release GPU resources. |
| `mmr_inst_submit_crowd(archetype_id: uint32, instances: uint32, count: uint32)` | `int32` | `Render-Only` | Submit up to 4096 crowd instances for a registered archetype. |
| `mmr_inst_submit_crowd_raw32(archetype_id: uint32, pod32_ptr: uint32, count: uint32)` | `int32` | `Render-Only` | Submit up to 16384 pre-packed 32-byte POD crowd instances directly to VAT instancing. |
| `mmr_inst_submit_projectiles(items: uint32, count: uint32)` | `int32` | `Render-Only` | Submit up to 2048 hardware-instanced projectiles/particles for batch draw. |
| `mmr_inst_trim_memory(pressure_level: int32)` | `int32` | `Render-Only` | Evict idle zero-instance VAT crowd archetypes under VA pressure. |
| `mmr_inst_unregister_crowd_archetype(archetype_id: uint32)` | `int32` | `Render-Only` | Unregister a crowd archetype and release its GPU mesh/VAT resources. |
| `mmr_inst_unregister_texture(tex_id: uint32)` | `int32` | `Render-Only` | Unregister a texture from the instancing material pool. |
| `mmr_skin_chunk_free(result: uint32)` | `void` | `Render-Only` | Free a mesh chunking result allocated by mmr_skin_chunk_mesh. |
| `mmr_skin_chunk_mesh(verts: uint32, vcount: uint32, indices: uint32, icount: uint32, max_bones_per_chunk: uint32, out_result: uint32)` | `int32` | `Render-Only` | Partition a skinned mesh into <=72-bone hardware skinning chunks. |

## AnimHook

**单位骨骼动画接管、视觉插值与对象池原子重置钩子**（共 **23** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `anim_hook_begin_bypass()` | `void` | `Render-Only` | Increment thread-local animation hook bypass depth. |
| `anim_hook_bind_handle_sprite(handle_id: uint32, sprite_ptr: uint32)` | `void` | `Render-Only` | Bind a unit handle directly to a sprite pointer. |
| `anim_hook_clear_all()` | `void` | `Render-Only` | Clear all managed unit handles and sprite pointers. |
| `anim_hook_clear_all_visual_interps()` | `void` | `Render-Only` | Clear all active CSprite visual interpolation entries and reset applied counter. |
| `anim_hook_clear_visual_interp(unit_handle: uint32)` | `int32` | `Render-Only` | Clear active visual interpolation state for a single unit handle. |
| `anim_hook_end_bypass()` | `void` | `Render-Only` | Decrement thread-local animation hook bypass depth. |
| `anim_hook_get_blocked_count()` | `uint32` | `Sync-Safe` | Return number of blocked engine animation calls. |
| `anim_hook_get_game_base()` | `uint32` | `Render-Only` | Return base address of Game.dll if loaded. |
| `anim_hook_get_interp_applied_count()` | `uint32` | `Render-Only` | Return cumulative number of CSprite frames updated by visual interpolation. |
| `anim_hook_get_interp_count()` | `int32` | `Render-Only` | Return current number of active CSprite visual interpolation entries. |
| `anim_hook_get_passed_count()` | `uint32` | `Render-Only` | Return number of passed engine animation calls. |
| `anim_hook_init()` | `int32` | `Render-Only` | Initialize animation hook runtime and TLS state. |
| `anim_hook_install_127a()` | `int32` | `Render-Only` | Install verified 1.27a animation suppression hooks. |
| `anim_hook_install_rvas(rva_set_anim_idx: uint32, rva_set_anim_tag: uint32, rva_handle_to_unit: uint32, sprite_offset: uint32)` | `int32` | `Render-Only` | Install animation suppression hooks with explicit RVAs. |
| `anim_hook_is_active()` | `int32` | `Render-Only` | Return 1 when animation suppression hooks are active. |
| `anim_hook_is_interp_active()` | `int32` | `Render-Only` | Return 1 when the 1.27a CSprite::AdvanceInterpolators cooperative visual-interp hook is active. |
| `anim_hook_reset_unit_for_pool(handle_id: uint32)` | `int32` | `Sync-Safe` | Atomically clear managed animation lock, visual interp slot and cached CSprite binding for pooled unit recycle. |
| `anim_hook_reset_units_for_pool_batch(handle_ids: uint32, count: uint32)` | `uint32` | `Sync-Safe` | Batch-clear animation lock, visual interp and CSprite bindings for recycled pooled unit handles. |
| `anim_hook_set_managed_handle(handle_id: uint32, managed: int32)` | `int32` | `Render-Only` | Enable or disable animation suppression for a unit handle. |
| `anim_hook_set_managed_sprite(sprite_ptr: uint32, managed: int32)` | `int32` | `Render-Only` | Enable or disable animation suppression for a sprite pointer. |
| `anim_hook_set_visual_interp(unit_handle: uint32, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, duration_sec: float, use_z: int32)` | `int32` | `Render-Only` | Set a 144/240Hz Render-Only CSprite visual position interpolation segment for a unit handle. |
| `anim_hook_set_visual_interp_batch(items: uint32, count: int32)` | `int32` | `Render-Only` | Batch-submit 48-byte mmr_anim_visual_interp_bin_t quadratic CSprite visual interpolation items. |
| `anim_hook_shutdown()` | `void` | `Render-Only` | Uninstall animation hooks and clear managed sprites. |

## RenderEngineU3D

**U1~U5 DX11 现代渲染引擎（场景 / 材质 / 管线 / 粒子 / 实时预览）**（共 **73** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_re_animator_set_bool(handle: uint32, param: string, value: int32)` | `int32` | `Render-Only` | 更新节点渲染动画控制器的布尔参数。 |
| `mmr_re_animator_set_controller_json(handle: uint32, controller_json: string)` | `int32` | `Render-Only` | 为场景节点加载 JSON 描述的渲染层动画状态机控制器。 |
| `mmr_re_animator_set_float(handle: uint32, param: string, value: float)` | `int32` | `Render-Only` | 更新节点渲染动画控制器的浮点参数（如移动速率、混合权重）。 |
| `mmr_re_animator_trigger(handle: uint32, name: string)` | `int32` | `Render-Only` | 触发节点渲染动画控制器的一次性 Trigger 过渡事件。 |
| `mmr_re_camera_create(name: string)` | `uint32` | `Render-Only` | 创建独立离屏相机（用于 3D 单位肖像、画中画、过场渲染或小地图渲染）。 |
| `mmr_re_camera_set_desc(handle: uint32, desc_ptr: uint32)` | `int32` | `Render-Only` | 配置相机位姿（eye/target/up）、透视 FOV 或正交尺寸、裁剪面、清屏色、图层掩码与渲染帧间隔。 |
| `mmr_re_camera_set_target_rt(handle: uint32, target_rt: uint32)` | `int32` | `Render-Only` | 将离屏相机的渲染输出绑定到指定 RenderTexture 句柄。 |
| `mmr_re_destroy_handle(handle: uint32)` | `int32` | `Render-Only` | 销毁指定渲染资源句柄（Shader / Texture / Material / MPB / Mesh / GameObject / Volume / Feature / RT / Camera）。 |
| `mmr_re_exec_json(cmd_json: string, out_buf: uint32, cap: uint32)` | `int32` | `Render-Only` | 执行渲染与表现层 JSON 指令（配置 P3~P6 气候/草地/镜头脉冲/视觉慢放/后处理冲击/透明折射壳体/GPU 运动体/多轨混音等）。 |
| `mmr_re_feature_create(name: string, desc_ptr: uint32)` | `uint32` | `Render-Only` | 创建可编程渲染管线扩展 Pass（RenderFeature，支持全屏 Blit 或按图层绘制，挂载 5 大管线注入点）。 |
| `mmr_re_feature_set_desc(handle: uint32, desc_ptr: uint32)` | `int32` | `Render-Only` | 更新 RenderFeature 的注入点、绘制模式、优先级、图层掩码及材质/MPB。 |
| `mmr_re_feature_set_enabled(handle: uint32, enabled: int32)` | `int32` | `Render-Only` | 动态开关指定的自定义 RenderFeature 扩展 Pass。 |
| `mmr_re_get_abi_version()` | `uint32` | `Render-Only` | 查询 U1~U5 渲染引擎当前支持的 ABI 版本号（v2~v5）。 |
| `mmr_re_get_c_api_table(requested_abi: uint32)` | `uint32` | `Render-Only` | 按请求的 ABI 版本（2..5）获取渲染引擎 C 函数指针表地址，供高层 SDK 直接分发。 |
| `mmr_re_get_stats_json(out_buf: uint32, cap: uint32)` | `uint32` | `Local-Only` | 查询渲染引擎实时统计 JSON（DrawCall、可见三角形、20-Pass GPU 耗时与活动对象数）。 |
| `mmr_re_go_bind_war3_unit(handle: uint32, unit_handle: uint32)` | `int32` | `Render-Only` | 将场景节点绑定到 War3 原生单位句柄，自动同步跟随单位世界位姿与骨骼。 |
| `mmr_re_go_create(name: string)` | `uint32` | `Render-Only` | 创建 U3D 场景树节点（GameObject）并返回句柄。 |
| `mmr_re_go_set_active(handle: uint32, active: int32)` | `int32` | `Render-Only` | 控制场景节点的启用与可见性（1=激活，0=隐藏停用）。 |
| `mmr_re_go_set_layer(handle: uint32, layer_mask: uint32)` | `int32` | `Render-Only` | 设置场景节点的 32 位渲染图层掩码，供相机与自定义 RenderFeature 过滤。 |
| `mmr_re_init_headless(allow_warp: int32)` | `int32` | `Render-Only` | 初始化无窗口 DX11 渲染设备用于离线验证或工具链预览（allow_warp=1 允许软件光栅化兜底）。 |
| `mmr_re_is_ready()` | `int32` | `Render-Only` | 查询现代 DX11 渲染引擎是否已初始化就绪（1=就绪，0=未就绪）。 |
| `mmr_re_light_remove(handle: uint32)` | `int32` | `Render-Only` | 移除场景节点上的动态光源组件。 |
| `mmr_re_light_set(handle: uint32, light_desc_ptr: uint32)` | `int32` | `Render-Only` | 为场景节点挂载或更新动态光源（方向光/点光源/聚光灯，含颜色、强度、范围、聚光角与图层掩码）。 |
| `mmr_re_load_scene_json(input: string, out_buf: uint32, cap: uint32)` | `uint32` | `Render-Only` | 从场景 JSON 字符串或文件路径批量创建节点与资源，返回含 scene_id 与句柄表的清单 JSON。 |
| `mmr_re_material_clone(handle: uint32)` | `uint32` | `Render-Only` | 深拷贝已有材质（保留全部属性、纹理、关键字与渲染状态）并返回新句柄。 |
| `mmr_re_material_create(shader: uint32)` | `uint32` | `Render-Only` | 基于指定着色器句柄创建新的材质实例。 |
| `mmr_re_material_set_float(handle: uint32, prop: string, value: float)` | `int32` | `Render-Only` | 设置材质浮点属性（如金属度、粗糙度、自发光强度）。 |
| `mmr_re_material_set_keyword(handle: uint32, name: string, enabled: int32)` | `int32` | `Render-Only` | 启用或关闭材质着色器变体关键字（1=启用，0=关闭）。 |
| `mmr_re_material_set_shader(handle: uint32, shader: uint32)` | `int32` | `Render-Only` | 切换材质当前绑定的着色器句柄。 |
| `mmr_re_material_set_state(handle: uint32, state_ptr: uint32)` | `int32` | `Render-Only` | 设置材质渲染状态结构体（render_queue、混合模式、背面剔除、深度读写与阴影标志）。 |
| `mmr_re_material_set_texture(handle: uint32, prop: string, tex: uint32)` | `int32` | `Render-Only` | 将纹理句柄绑定到材质的指定采样器属性名。 |
| `mmr_re_material_set_vec4(handle: uint32, prop: string, x: float, y: float, z: float, w: float)` | `int32` | `Render-Only` | 设置材质四维向量或 RGBA 颜色属性。 |
| `mmr_re_mesh_create_raw(verts_ptr: uint32, vert_count: uint32, indices_ptr: uint32, index_count: uint32)` | `uint32` | `Render-Only` | 从自定义 40 字节顶点数组与 uint32 索引数组直接创建网格资源。 |
| `mmr_re_mesh_find_primitive(name: string)` | `uint32` | `Render-Only` | 查找内置基础几何体网格（如 MMR/Primitive/Cube、Sphere、Plane、Cylinder、Quad）。 |
| `mmr_re_mesh_load_glb(path: string, scale: float, yaw_deg: float, y_up_to_z_up: int32)` | `uint32` | `Render-Only` | 从 glTF 2.0 (.glb) 文件加载 3D 网格（支持缩放、初始偏航角及 Y-Up 转 War3 Z-Up 坐标系）。 |
| `mmr_re_mpb_clear(handle: uint32)` | `int32` | `Render-Only` | 清空材质属性块内的全部逐实例属性覆盖。 |
| `mmr_re_mpb_create()` | `uint32` | `Render-Only` | 创建材质属性块（MaterialPropertyBlock），用于同材质多对象轻量逐实例参数覆盖。 |
| `mmr_re_mpb_set_float(handle: uint32, prop: string, value: float)` | `int32` | `Render-Only` | 在材质属性块中覆盖指定浮点属性。 |
| `mmr_re_mpb_set_texture(handle: uint32, prop: string, tex: uint32)` | `int32` | `Render-Only` | 在材质属性块中覆盖指定纹理槽位。 |
| `mmr_re_mpb_set_vec4(handle: uint32, prop: string, x: float, y: float, z: float, w: float)` | `int32` | `Render-Only` | 在材质属性块中覆盖指定四维向量或 RGBA 颜色属性。 |
| `mmr_re_particle_clear(handle: uint32)` | `int32` | `Render-Only` | 立即清空场景节点粒子系统中当前存活的全部粒子。 |
| `mmr_re_particle_emit(handle: uint32, burst_count: uint32)` | `int32` | `Render-Only` | 从场景节点的 GPU 粒子系统立即爆发发射指定数量粒子。 |
| `mmr_re_particle_set_json(handle: uint32, desc_json: string)` | `int32` | `Render-Only` | 为场景节点配置 U4 GPU 粒子系统描述 JSON（desc_json 为空时移除组件）。 |
| `mmr_re_renderer_set_flags(handle: uint32, flags: uint32)` | `int32` | `Render-Only` | 设置渲染器标志位（1=投射阴影，2=接收阴影，4=Alpha 裁剪，8=隐藏原生 War3 模型）。 |
| `mmr_re_renderer_set_material(handle: uint32, slot: uint32, material: uint32)` | `int32` | `Render-Only` | 为场景节点的指定材质槽位绑定材质句柄。 |
| `mmr_re_renderer_set_mesh(handle: uint32, mesh: uint32)` | `int32` | `Render-Only` | 为场景节点挂接要渲染的 3D 网格句柄。 |
| `mmr_re_renderer_set_mpb(handle: uint32, mpb: uint32)` | `int32` | `Render-Only` | 为场景节点绑定逐实例材质属性块（MaterialPropertyBlock）。 |
| `mmr_re_rt_create(width: uint32, height: uint32, color_format: uint32, has_depth: int32)` | `uint32` | `Render-Only` | 创建离屏渲染目标纹理 RenderTexture（支持 RGBA8 / RGBA16F / R11G11B10F 与可选深度缓冲）。 |
| `mmr_re_rt_get_texture(handle: uint32)` | `uint32` | `Render-Only` | 借用 RenderTexture 的颜色附件纹理句柄，供其他材质或后处理采样。 |
| `mmr_re_rt_get_ui_tex_id(handle: uint32)` | `uint32` | `Render-Only` | 获取 RenderTexture 对应的 w3ui ImGui 纹理 ID，直接显示于 3D 头像或自定义面板。 |
| `mmr_re_shader_create_from_file(path: string)` | `uint32` | `Render-Only` | 从本地或 VFS 路径加载并编译 HLSL 着色器文件，返回着色器句柄。 |
| `mmr_re_shader_create_from_mmrs(name: string, bytes_ptr: uint32, byte_len: uint32)` | `uint32` | `Render-Only` | 从离线烘焙的 MMRS02 预编译着色器字节码创建着色器（运行期零 D3DCompile 依赖，发布版推荐）。 |
| `mmr_re_shader_create_from_source(name: string, src: string, byte_len: uint32)` | `uint32` | `Render-Only` | 从 HLSL 源码字符串创建自定义着色器（开发调试用；发布版推荐使用离线 .mmrs）。 |
| `mmr_re_shader_find_builtin(name: string)` | `uint32` | `Render-Only` | 按名称查找内置着色器（如 MMR/Lit、MMR/Unlit、MMR/Particles），返回着色器句柄。 |
| `mmr_re_shader_get_last_error(handle: uint32, out_buf: uint32, cap: uint32)` | `uint32` | `Render-Only` | 读取指定着色器最近一次编译或加载错误日志到 UTF-8 缓冲区，返回写入字节数。 |
| `mmr_re_shader_get_reflection_json(handle: uint32, out_buf: uint32, cap: uint32)` | `uint32` | `Render-Only` | 导出着色器的材质属性与纹理槽位反射 JSON，供脚本和编辑器动态绑定参数。 |
| `mmr_re_shader_reload(handle: uint32, src: string, byte_len: uint32)` | `int32` | `Render-Only` | 运行期热重载已有着色器的 HLSL 源码（src 为空时按原文件路径重载）。 |
| `mmr_re_shader_reload_mmrs(handle: uint32, bytes_ptr: uint32, byte_len: uint32)` | `int32` | `Render-Only` | 使用新的离线 MMRS02 字节码热重载已有着色器。 |
| `mmr_re_shutdown_headless()` | `void` | `Render-Only` | 关闭无头 DX11 渲染会话并释放离线渲染资源。 |
| `mmr_re_submit_batch(buf: uint32, byte_len: uint32)` | `int32` | `Render-Only` | 一次性提交紧凑二进制渲染命令批（变换、材质/MPB、光源、粒子、相机等），降低跨语言 FFI 开销。 |
| `mmr_re_terrain_set_layer_json(index: uint32, desc_json: string)` | `int32` | `Render-Only` | 配置指定索引的现代地形 PBR/法线/细节层 JSON（index=0xFFFFFFFF 且 desc_json 为空时重置全部层）。 |
| `mmr_re_texture_create_rgba(rgba_ptr: uint32, width: uint32, height: uint32, flags: uint32)` | `uint32` | `Render-Only` | 从内存 RGBA8 像素缓冲区创建 2D 纹理并返回句柄。 |
| `mmr_re_texture_load(path: string, flags: uint32)` | `uint32` | `Render-Only` | 从磁盘或 VFS 加载纹理（支持 PNG/DDS/BLP/WebP/TGA，flags 控制 sRGB/Mipmap/CubeMap）。 |
| `mmr_re_trail_clear(handle: uint32)` | `int32` | `Render-Only` | 清空场景节点拖尾渲染器的历史顶点（单位瞬移或对象池复用时防拉丝）。 |
| `mmr_re_trail_set_json(handle: uint32, desc_json: string)` | `int32` | `Render-Only` | 为场景节点配置 3D 刀光与运动拖尾渲染器 JSON（desc_json 为空时移除组件）。 |
| `mmr_re_transform_get_world(handle: uint32, out_mat3x4: uint32)` | `int32` | `Render-Only` | 读取场景节点当前的 3x4 世界变换矩阵（12 个 float）。 |
| `mmr_re_transform_set(handle: uint32, transform_ptr: uint32)` | `int32` | `Render-Only` | 设置场景节点的局部变换结构体（pos[3]、rot_quat[4]、scale[3]）。 |
| `mmr_re_transform_set_parent(handle: uint32, parent_handle: uint32, bone_socket: string)` | `int32` | `Render-Only` | 设置节点父子层级，支持按骨骼挂点名挂接（parent_handle=0 表示解除父子关系）。 |
| `mmr_re_unload_scene(scene_id: uint32)` | `int32` | `Render-Only` | 按 scene_id 一键卸载并销毁整套场景创建的全部渲染句柄。 |
| `mmr_re_volume_create(name: string, is_global: int32)` | `uint32` | `Render-Only` | 创建场景氛围与后处理体积 Volume（is_global=1 全局生效，0 为局部区域混合）。 |
| `mmr_re_volume_get_resolved_json(pos_ptr: uint32, out_buf: uint32, cap: uint32)` | `uint32` | `Render-Only` | 根据世界坐标 pos[3] 混合全部生效 Volume 并导出解析后的最终环境参数 JSON。 |
| `mmr_re_volume_set_bounds(handle: uint32, bounds_ptr: uint32)` | `int32` | `Render-Only` | 设置局部 Volume 的几何边界（全局/盒体/球体、中心、半尺寸、过渡距离、优先级与权重）。 |
| `mmr_re_volume_set_profile_json(handle: uint32, profile_json: string)` | `int32` | `Local-Only` | 设置 Volume 的光照、雾效、天气、色散、局部阴影、SSCS 与后处理配置 JSON。 |

## Core

**核心引擎与生命周期**（共 **11** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_engine_bake_glb_vat_archetype(archetype_id: uint32, glb_bytes: uint32, glb_len: uint32, mesh_index: uint32, seq_index: uint32, sample_fps: float, max_frames: uint32)` | `int32` | `Lifecycle` | One-step .glb skeletal parse, frame bake and VAT crowd archetype registration (<=16 MiB / 120 frames). |
| `mmr_engine_bake_glb_vat_multi_clip(archetype_id: uint32, glb_bytes: uint32, glb_size: uint32, clip_indices: uint32, clip_count: uint32, frames_per_clip: uint32, flags: uint32)` | `int32` | `Lifecycle` | One-step multi-submesh .glb merge, embedded PBR texture registration and multi-clip bone VAT baking. |
| `mmr_engine_get_abi_version()` | `uint32` | `Lifecycle` | Return engine ABI version. |
| `mmr_engine_get_capabilities()` | `string` | `Lifecycle` | Return comma-separated runtime capabilities. |
| `mmr_engine_get_owner_info(out_owner_kind: uint32, out_abi_version: uint32, out_pid: uint32)` | `int32` | `Lifecycle` | Query active process owner metadata. |
| `mmr_engine_get_sdk_version()` | `string` | `Lifecycle` | Return engine SDK semantic version. |
| `mmr_engine_get_telemetry_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query unified Wait-Free mmr.telemetry.v2 snapshot JSON (VA/GPU/PlanB/BGM/Sync). |
| `mmr_engine_init()` | `int32` | `Lifecycle` | Claim process ownership and initialize mmr_engine runtime. |
| `mmr_engine_is_initialized()` | `int32` | `Lifecycle` | Return 1 when mmr_engine holds active ownership. |
| `mmr_engine_reset_match_full()` | `uint32` | `Lifecycle` | Execute 5-step hard match reset across studio_bridge, ImGui overlay, bootstrap, sys.modules/GC and C callback trampolines. |
| `mmr_engine_shutdown()` | `void` | `Lifecycle` | Release resources and process ownership. |

## ModernFX

**现代地表预警、合批飘字与后处理栈**（共 **27** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_fx_add_decal(desc: uint32)` | `int32` | `Render-Only` | Register or update a terrain-conforming GPU skill warning decal. |
| `mmr_fx_add_text(desc: uint32)` | `int32` | `Render-Only` | Spawn a batched floating combat text entry (up to 1024 concurrent). |
| `mmr_fx_apply_unit_shader_d3d9(device: uint32, unit: uint32, time_sec: float)` | `int32` | `Render-Only` | Apply unit HLSL material shader state to active D3D9 device. |
| `mmr_fx_bind_shader(state: uint32)` | `int32` | `Render-Only` | Bind a full 6-channel unit HLSL material state. |
| `mmr_fx_get_param(key: string, out_value: uint32)` | `int32` | `Render-Only` | Read a live world post-process tuning parameter. |
| `mmr_fx_get_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query modern FX telemetry counters as JSON. |
| `mmr_fx_get_v050_config(out_cfg: uint32)` | `int32` | `Render-Only` | Read current 68-byte mmr_fx_v050_render_config_t snapshot. |
| `mmr_fx_get_v050_stats_json(buf: uint32, cap: int32)` | `int32` | `Local-Only` | Query v0.5.0 Plan B sub-pass telemetry JSON (Bloom levels, SSAO, 3D LUT, Distortion, Stage1 variants). |
| `mmr_fx_init(height: uint32, height_ctx: uint32, draw: uint32, draw_ctx: uint32)` | `int32` | `Render-Only` | Initialize terrain decal, combat HUD and post-processing subsystem. |
| `mmr_fx_install_127a()` | `int32` | `Render-Only` | Install verified 1.27a world-end post-process and terrain-height hooks. |
| `mmr_fx_load_lut_strip_memory(rgba_256x16: uint32, byte_len: uint32)` | `int32` | `Render-Only` | Upload a custom 256x16 RGBA8 2D-strip 3D color-grading LUT (16384 bytes). |
| `mmr_fx_register_decal_texture_memory(tag: string, bytes_ptr: uint32, byte_len: uint32)` | `uint32` | `Render-Only` | Register an encoded PNG/WebP/DDS/TGA decal texture from memory. |
| `mmr_fx_remove_bar(unit: uint32)` | `int32` | `Render-Only` | Remove a unit combat bar. |
| `mmr_fx_remove_decal(id: uint32)` | `int32` | `Render-Only` | Remove an active decal by identifier. |
| `mmr_fx_remove_shader(unit: uint32)` | `int32` | `Render-Only` | Remove unit HLSL material effects. |
| `mmr_fx_reset_match()` | `void` | `Render-Only` | Clear all active decals, floating texts, combat bars and unit shader effects. |
| `mmr_fx_restore_unit_shader_d3d9(device: uint32)` | `void` | `Render-Only` | Restore prior D3D9 pixel shader and constants after unit draw. |
| `mmr_fx_set_active_unit_context(unit_id: uint32)` | `void` | `Render-Only` | Bind current unit ID for Plan B Stage 1 fused 6-channel unit material FX. |
| `mmr_fx_set_bar(desc: uint32)` | `int32` | `Render-Only` | Upsert a multi-segment HP/delayed-HP/shield/MP combat bar. |
| `mmr_fx_set_decal_style(style: uint32)` | `int32` | `Render-Only` | Configure 32-byte next-gen SDF/texture shader style for terrain decals (soft edge, pulse, rotation, HDR glow). |
| `mmr_fx_set_param(key: string, value: float)` | `int32` | `Render-Only` | Set a live world post-process tuning parameter. |
| `mmr_fx_set_shader_effect(unit: uint32, effect: int32, intensity: float, duration: float)` | `int32` | `Render-Only` | Set one unit HLSL material effect channel (hit flash/frost/petrify/dissolve/rim/sheen). |
| `mmr_fx_set_v050_config(cfg: uint32)` | `int32` | `Render-Only` | Apply 68-byte mmr_fx_v050_render_config_t (4-level Dual-Kawase Bloom, SSAO, CAS, 3D LUT, water/terrain2, height fog, distortion). |
| `mmr_fx_shutdown()` | `void` | `Render-Only` | Shut down modern FX subsystem and release all GPU resources. |
| `mmr_fx_step_bars(dt: float, out: uint32, cap: uint32)` | `uint32` | `Render-Only` | Advance delayed-HP combat bars and emit normalized bar ratios. |
| `mmr_fx_step_texts(dt: float, out: uint32, cap: uint32)` | `uint32` | `Render-Only` | Advance batched floating combat text pool and emit active glyph transforms. |
| `mmr_fx_submit_distortion_quad(x: float, y: float, z: float, radius: float, strength: float, dir_x: float, dir_y: float, flags: uint32)` | `int32` | `Render-Only` | Submit a world or screen distortion quad into the single-pass half-res RG Distortion Map. |

## ImGui

**Dear ImGui 现代界面叠加层**（共 **58** 个函数）

| 函数与参数签名 | 返回值 | 联机安全 | 用途说明 |
| :--- | :--- | :---: | :--- |
| `mmr_w3ui_get_perf_hud_visible()` | `int32` | `Render-Only` | Return active Render-Only telemetry HUD mode (0/1/2). |
| `mmr_w3ui_reset_match_state()` | `void` | `Render-Only` | Reset per-match ImGui overlay windows and textures without detaching D3D9 hub. |
| `mmr_w3ui_set_perf_hud_hotkey(vk_code: uint32)` | `int32` | `Render-Only` | Configure toggle virtual-key for built-in telemetry HUD (default VK_F11=0x7A, 0 disables). |
| `mmr_w3ui_set_perf_hud_visible(visible: int32)` | `int32` | `Render-Only` | Set built-in Render-Only telemetry HUD visibility mode (0=OFF, 1=COMPACT, 2=FULL). |
| `mmr_w3ui_trim_memory(pressure_level: int32)` | `int32` | `Render-Only` | Queue render-thread dynamic UI texture LRU budget shrink (64/32/16/8 MiB). |
| `w3ui_clear_floating_texts()` | `void` | `Render-Only` | Clear all active 3D world floating combat texts immediately.（`stdcall`） |
| `w3ui_clear_textures()` | `void` | `Render-Only` | Schedule render-thread release of cached UI textures.（`stdcall`） |
| `w3ui_clear_world_custom_draw_slot(slot: int32)` | `void` | `Render-Only` | Clear a custom 3D world draw slot (slot < 0 clears all slots).（`stdcall`） |
| `w3ui_clear_world_height_patch()` | `void` | `Render-Only` | Clear the uploaded terrain height patch.（`stdcall`） |
| `w3ui_clear_world_indicator()` | `void` | `Render-Only` | Clear all 3D world skill indicator slots.（`stdcall`） |
| `w3ui_clear_world_indicator_slot(slot: int32)` | `void` | `Render-Only` | Clear a single 3D world skill indicator slot (0..15).（`stdcall`） |
| `w3ui_clear_world_pins()` | `void` | `Render-Only` | Clear all active 3D world pins and registered world labels.（`stdcall`） |
| `w3ui_decode_image_test(path: string, out_w: uint32, out_h: uint32)` | `int32` | `Render-Only` | Decode an image file to test RGBA support and dimensions.（`stdcall`） |
| `w3ui_get_backend()` | `int32` | `Render-Only` | Return active overlay graphics backend (1=DX9).（`stdcall`） |
| `w3ui_get_perf_stats(out_buf: uint32, buf_size: int32)` | `int32` | `Local-Only` | Query overlay draw-call and vertex telemetry JSON.（`stdcall`） |
| `w3ui_has_native_unit_reader()` | `int32` | `Render-Only` | Return 1 when native 1.27a CUnit reader is attached.（`stdcall`） |
| `w3ui_init()` | `int32` | `Render-Only` | Initialize built-in MIT Dear ImGui D3D9 overlay runtime.（`stdcall`） |
| `w3ui_is_ready()` | `int32` | `Render-Only` | Return 1 when ImGui overlay is initialized.（`stdcall`） |
| `w3ui_poll_event(out_buf: uint32, buf_size: int32)` | `int32` | `Render-Only` | Pop one queued UI action event string.（`stdcall`） |
| `w3ui_preload_textures(utf8_json_array: string)` | `int32` | `Render-Only` | Queue a JSON array of UI texture paths for throttled render-thread LRU preloading.（`stdcall`） |
| `w3ui_register_world_label(label_id: uint32, utf8_text: string, bg_texture: string, text_col_abgr: uint32, border_col_abgr: uint32)` | `void` | `Render-Only` | Register or update a Tier-5 world nameplate label style bound by label_id.（`stdcall`） |
| `w3ui_remove_window(win_id: string)` | `int32` | `Render-Only` | Remove a UI window by identifier.（`stdcall`） |
| `w3ui_remove_world_pin(pin_id: uint32)` | `void` | `Render-Only` | Remove a single 3D world pin by pin_id.（`stdcall`） |
| `w3ui_screen_flash(color_abgr: uint32, duration: float, mode: int32)` | `int32` | `Render-Only` | Trigger full-screen flash overlay effect.（`stdcall`） |
| `w3ui_set_blocked_hotkeys(vk_list: uint32, count: int32)` | `int32` | `Render-Only` | Configure virtual-key hotkey suppression table (-1=14 War3 defaults, 0=clear, >0=custom list).（`stdcall`） |
| `w3ui_set_chat_open(is_open: int32)` | `void` | `Render-Only` | Notify W3UI whether native War3 chat input is open (suspends hotkey blocking and space focus).（`stdcall`） |
| `w3ui_set_cursor_json(cursor_json: string)` | `int32` | `Render-Only` | Update active custom cursor state JSON.（`stdcall`） |
| `w3ui_set_cursor_pack_json(pack_json: string)` | `int32` | `Render-Only` | Configure 8-state custom cursor pack JSON.（`stdcall`） |
| `w3ui_set_floating_text_style(scale_normal: float, scale_crit: float, scale_minor: float, outline_px: float, crit_outline_px: float, gravity: float, rise_speed: float, spread_scale: float, fade_start: float, max_active: uint32, crowd_threshold: uint32, crit_glow_u32: uint32)` | `void` | `Render-Only` | Configure global floating combat text typography, outline, ballistic physics and crowding limits.（`stdcall`） |
| `w3ui_set_font(font_path: string, base_size: float)` | `int32` | `Render-Only` | Hot-reload overlay font path and base size.（`stdcall`） |
| `w3ui_set_input_rects(rects_xywh: uint32, count: int32)` | `int32` | `Render-Only` | Register explicit screen hit rectangles.（`stdcall`） |
| `w3ui_set_minimap_camera(nx: float, ny: float, nw: float, nh: float)` | `void` | `Render-Only` | Update normalized camera viewport box on the minimap.（`stdcall`） |
| `w3ui_set_space_focus_enabled(enabled: int32)` | `void` | `Render-Only` | Enable or disable VK_SPACE camera-focus event forwarding (sys:space_focus, default 0 OFF).（`stdcall`） |
| `w3ui_set_style_rounding(win_rounding: float, frame_rounding: float)` | `void` | `Render-Only` | Set ImGui window and frame corner rounding.（`stdcall`） |
| `w3ui_set_theme_json(theme_json: string)` | `int32` | `Render-Only` | Apply declarative UI theme color palette JSON.（`stdcall`） |
| `w3ui_set_tracked_units(units: uint32, count: int32)` | `int32` | `Render-Only` | Set tracked unit handle list for native HP/MP bar rendering.（`stdcall`） |
| `w3ui_set_world_bar_style(hero_w: float, hero_h: float, unit_w: float, unit_h: float, mp_h: float, trail_speed: float, hero_border_abgr: uint32)` | `void` | `Render-Only` | Configure world-space health and mana bar dimensions and colors.（`stdcall`） |
| `w3ui_set_world_bar_tiers_json(utf8_json: string)` | `int32` | `Render-Only` | Configure 8-tier world health/mana/shield bar visual skins and phase tick marks from JSON.（`stdcall`） |
| `w3ui_set_world_click_capture(mode: int32)` | `void` | `Render-Only` | Configure non-UI world click capture bitmask (0=OFF, 1=LMB, 2=RMB, 3=both).（`stdcall`） |
| `w3ui_set_world_custom_bin_slot(slot: int32, cmds: uint32, cmd_count: int32, pts: uint32, pt_count: int32, str_blob: uint32, str_blob_len: int32)` | `int32` | `Render-Only` | Submit flat binary POD (92B cmd + 16B pt3 + UTF-8 blob) custom 3D world primitives into slot 0..15.（`stdcall`） |
| `w3ui_set_world_custom_draw_slot(slot: int32, utf8_json: string)` | `int32` | `Render-Only` | Submit JSON-encoded custom 3D world primitives into slot 0..15.（`stdcall`） |
| `w3ui_set_world_height_patch(min_x: float, min_y: float, step: float, cols: int32, rows: int32, heights: uint32)` | `int32` | `Render-Only` | Upload a regular grid terrain height patch for bilinear 3D indicator and custom primitive draping.（`stdcall`） |
| `w3ui_set_world_indicator(kind: int32, ox: float, oy: float, oz: float, tx: float, ty: float, tz: float, radius: float, param: float, color_u32: uint32)` | `void` | `Render-Only` | Configure primary 3D world skill indicator (slot 0).（`stdcall`） |
| `w3ui_set_world_indicator_slot(slot: int32, kind: int32, ox: float, oy: float, oz: float, tx: float, ty: float, tz: float, radius: float, param: float, color_u32: uint32)` | `void` | `Render-Only` | Configure a terrain-hugging 3D world skill indicator in slot 0..15 (circle/ring/line/cone/box).（`stdcall`） |
| `w3ui_set_world_pin_style(font_scale: float, pad_x: float, pad_y: float, rounding: float, top_accent_h: float, bg_u32: uint32, hover_bg_u32: uint32, hover_border_u32: uint32, anti_overlap: int32, max_overlap_layers: int32, default_bg_texture: string)` | `void` | `Render-Only` | Configure global 3D world pin typography, hover theme, anti-overlap stacking and default skin.（`stdcall`） |
| `w3ui_set_world_wheel_capture(enabled: int32)` | `void` | `Render-Only` | Enable or disable mouse-wheel capture into sys:cam_wheel events (default 0 OFF).（`stdcall`） |
| `w3ui_shutdown()` | `void` | `Render-Only` | Shut down ImGui overlay and release GPU textures.（`stdcall`） |
| `w3ui_spawn_floating_text(wx: float, wy: float, wz: float, text: string, color_abgr: uint32, duration: float, crit: int32)` | `int32` | `Render-Only` | Spawn a world-space floating combat text entry.（`stdcall`） |
| `w3ui_spawn_floating_text_ex(wx: float, wy: float, wz: float, utf8_text: string, color_u32: uint32, duration_sec: float, flags: int32, scale_override: float, vx: float, vy: float, vz: float, gravity_override: float, glow_u32: uint32)` | `int32` | `Render-Only` | Spawn an extended ballistic 3D floating combat text with custom velocity, gravity and crit glow.（`stdcall`） |
| `w3ui_spawn_ui_particles(x: float, y: float, count: int32, color_abgr: uint32, speed: float, duration: float, style: int32)` | `int32` | `Render-Only` | Spawn 2D UI particle burst.（`stdcall`） |
| `w3ui_submit_minimap_dots(dots: uint32, count: int32)` | `int32` | `Render-Only` | Submit normalized minimap marker dots.（`stdcall`） |
| `w3ui_submit_scene(scene_json: string)` | `int32` | `Render-Only` | Submit complete declarative UI scene JSON.（`stdcall`） |
| `w3ui_submit_world_bars(bars: uint32, count: int32)` | `int32` | `Render-Only` | Submit binary world-space health/mana bar array.（`stdcall`） |
| `w3ui_trigger_shake(win_id: string, amplitude_px: float, duration: float)` | `int32` | `Render-Only` | Trigger damped screen shake on a UI window.（`stdcall`） |
| `w3ui_upsert_window(win_id: string, win_json: string)` | `int32` | `Render-Only` | Insert or update one declarative UI window.（`stdcall`） |
| `w3ui_upsert_world_pin(pin_id: uint32, wx: float, wy: float, wz: float, utf8_text: string, bg_texture: string, text_col_abgr: uint32, border_col_abgr: uint32)` | `void` | `Render-Only` | Upsert a 3D world pin marker at world coordinates with anti-overlap layout.（`stdcall`） |
| `w3ui_upsert_world_pin_ex(pin_id: uint32, wx: float, wy: float, wz: float, utf8_text: string, bg_texture: string, icon_texture: string, action_str: string, text_col_abgr: uint32, border_col_abgr: uint32, scale_override: float)` | `void` | `Render-Only` | Upsert an extended interactive 3D world pin with icon texture, LMB action string and scale override.（`stdcall`） |
| `w3ui_wants_mouse()` | `int32` | `Render-Only` | Return 1 when overlay captures mouse or modal input.（`stdcall`） |

---

## 自动同步校验命令

```powershell
python -m war3py_studio.core.sdk_api_metadata --manifest tools/runtime_sdk/abi_manifest.json --out docs/reference/C_API_REFERENCE.md --check
```
