# AGENTS.md — War3Py Studio (`PYWAR3MACKER`) AI 开发导航

> 本文件面向在本仓（`War3Py Studio` / `PY作图小助手`）中工作的 AI 编程助手与开发者。本仓为**开放核心（Open-Core）仓库**，严禁混入任何闭源引擎源码、闭源二进制或个人本机路径。

---

## 1. 项目架构与模块地图

- **技术栈**：Python 3.13（桌面端）/ 内置 32 位 Python 3.14.3（魔兽运行时）+ PySide6 (Qt6) + OpenGL + Rust `w3pack.exe` + 32 位统一引擎契约 `tools/runtime_sdk/`（`mmr_engine.dll` U1~U5 DX11 + MMRFX/MMRS + `w3ui_*` + `anim_hook_*`）。
- **核心入口**：
  - `main.py` → 无参启动 Qt6 桌面端（`war3py_studio/qt_ui/main_window.py`），带参走 CLI（`war3py_studio/cli.py`）。
  - `war3py_studio/__init__.py` → 全局版本号 `__version__` 与封存特性开关（`WAR3PY_ENABLE_BLUEPRINT` / `WAR3PY_ENABLE_AI_TERRAIN`）。
- **子模块职责**：
  - **工程与发版主链**：`config.py`、`project_meta.py`、`checker.py`、`path_sync.py`、`runner.py`、`blank_map.py`、`w3i_binary.py`、`obfuscation_plugin.py`、`app_updater.py`。
  - **核心库 (`war3py_studio/core/`)**：
    - 引擎与打包：`runtime_sdk_manifest.py`、`sdk_stub_enhancer.py`、`mpak_builder.py`、`mmr_importer.py`、`bridge_client.py`、`desync_diagnoser.py`。
    - 渲染与特效：`render_scene_doc.py`、`render_preset_library.py`、`unit_timeline_doc.py`、`mmrfx_composer.py`、`mmrfx_presets.py`、`vfx_engine.py`、`vfx_ultimate_pack.py`、`efk_baker.py`、`tsubunova_baker.py`。
    - 3D 资产与图标：`fbx_importer.py`、`gltf_importer.py`、`disbtn_fallback.py`。
  - **7 大活跃 Qt6 工作台 (`war3py_studio/qt_ui/`)**：
    1. `workbench_page.py`（项目工作台 + `live_console_dialog.py` + `render_profiler_panel.py` + `update_dialog.py` + `settings_dialog.py` + `map_properties_dialog.py`）
    2. `object_page.py` + `object_editor/store.py`（7 大物编编辑器）
    3. `terrain_page.py` + `terrain_gl.py` + `terrain_gl_pipeline.py` + `terrain_editor/ai_bridge.py`（GPU 3D 地形与外部 AI 15680/MCP 桥接）
    4. `scene_editor_page.py` + `studio_viewport_core.py`（U1~U5 场景与渲染工作台）
    5. `unit_timeline_workbench.py` + `vfx_composer_widget.py` + `shader_material_editor.py`（动作、MMRFX 特效、HLSL 材质与 TsubuNova 工作台）
    6. `ui_designer_page.py` + `ui_designer/schema.py` + `ui_designer/live_client.py`（Dear ImGui 可视化设计器 + 15679 实时联调）
    7. `code_structure_page.py` + `code_structure.py`（6 层项目架构与 AST 交叉诊断）
  - **工具链与模板 (`tools/`)**：
    - `tools/runtime_sdk/`：开放契约（`abi_manifest.json`、`sdk/`、`stubs/`、`stubs_zh/`）入 Git；`bin/*`（32 位原生二进制）严格被 `.gitignore` 忽略。
    - `tools/templates/`：`project_base/`（6 层纯 Python 运行时骨架，直连 `mmr_engine.dll`）与 `defense_rpg/`（完整防守 RPG 模板）。
    - `tools/w3pack/`：单向同步的零泄露 `w3pack.exe` 与 1.27a 静态元数据。
  - **脚本 (`scripts/`)**：`scripts/pack_runtime_sdk.py`（32 位 6 产物校验、存根重生成与 SDK 更新 ZIP 打包）。

---

## 2. 硬性红线与架构不变量

1. **已永久移除模块（切勿回流）**：YDWE 编辑器与 `edit`/`config` 子命令、旧 `w3x2lni`、64 位 `x64_renderer/`、LUT 编辑器、`PBR 贴图烘焙器`、LookDev/AssetOverride、新模板 `war3_imgui.dll` & `war3_anim_hook.dll`。
2. **开放核心防泄密**：严禁向本仓提交 `tools/runtime_sdk/bin/*`、`tools/python314-32/`、`saver/`、`release_app/`、`dist/`、`build/`、任何 `.pdb`/`.c`/`.cpp`/`.rs` 源码或本机用户名/绝对路径。
3. **发布卫生闸门不变量**：
   - `tools/runtime_sdk/bin/mmr_boot.tga` 必须与 `mmr_engine.dll` 字节完全一致（`pack_runtime_sdk.py` 自动强制对齐），以确保 `standalone_127a` 发布跳过重复 `mmr_engine.dll` 通过 `w3pack --mode release`。
   - `target_platform == "kk_platform"` 发布时必须剔除 `callback`、`mmr_boot.tga`、`mmr_engine.dll` 与 `src/native/*.dll`（零 RWX / 零 PE 合规包）。
4. **`WAR3PY_RUNTIME_SDK_DIR` 严格 Fail-Closed**：当显式设置该环境变量但目标路径无效时，禁止静默回退到默认 `tools/runtime_sdk`。
5. **PyInstaller 打包红线**：`PY作图小助手.spec` 必须保持 `upx=False`（规避杀软误报）、保持 `ai_terrain`/`blueprint` 与 `QtVirtualKeyboard`/`QtQuick`/`QtQml`/`QtPdf` 在 `excludes` 中；便携 ZIP 内 `saver/` 必须保持为空。

---

## 3. 常用开发、测试与构建命令（PowerShell 5.1）

```powershell
# 1. 运行全量 43 套 / 359 项自动化测试（无头模式）
$env:QT_QPA_PLATFORM = "offscreen"
python -m unittest discover -s tests

# 2. 仅运行引擎 SDK 更新与双平台/双运行时核心测试
python -m unittest discover -s tests -p "test_unified_sdk_update_e2e.py" -v
python -m unittest discover -s tests -p "test_p2_06_purity_and_dual_runtime.py" -v
python -m unittest discover -s tests -p "test_m1_07_transactional_updater.py" -v

# 3. 刷新 32 位 6 产物 abi_manifest.json、中英文存根与离线更新 ZIP
python scripts\pack_runtime_sdk.py --regen-stubs --out-dist ..\outputs\sdk_releases

# 4. 构建单文件 EXE 与完整绿色便携包（含 SHA-256 与 Windows Defender 0 威胁门禁）
powershell -NoProfile -ExecutionPolicy Bypass -File build_portable.ps1
```

## 4. Phase P4 / P5 / P6 与 war3py-studio-mcp

入口 `python -m war3py_studio.mcp_server` 或桌面程序 `--mcp`，沿用客户端键 `war3py-studio`。stdio JSON-RPC 的 `tools/list` 按 `nextCursor` 续传 `params.cursor`，共 54 项，分页 30 / 10 / 6 / 4 / 4（游标 p3、p4、p5、p6）。下表各名称统一加 `studio_` 前缀。调用前检查 inputSchema，返回时检查 isError。

- P6 页使用以下完整工具名。工作台 Ctrl+Shift+R 或 `studio_hot_reload_modules` 接收 src 下点分模块名 modules，call_hook 默认 true。检查 hot_reload_ack 的 reloaded、skipped、errors、elapsed_ms。实机工具仅连接回环地址，默认 15679。
- 工作台一键发布向导与 `studio_release_wizard` 共用流水线。传 project_dir，默认执行体检、SDK SHA-256 校验和 release 打包。pack_map=false 仅检查，run_audit 和 verify_sdk 分别控制检查。bc_replace_source 默认开启且仅 release 生效。output_path 限项目内 .w3x，多地图时用文件名选择同名 LNI 目录。检查 ok、stages 和 markdown_summary。
- `scene_p6_primitives` 将 params 展开为 re_exec_json 参数，action 可选 set_p6_config、camera_impulse、visual_time_dilation、post_pulse、upsert_refract_shells、clear_refract_shells、spawn_gpu_movers、clear_gpu_movers。
- `audio_layer_control` 的 layer_id 为 0..3，action 为 play、fade 或 stop，按 audio_layer_<action> 发送。play 需 path，可传 loop、gain（0..1）、fade_sec（秒）。

- 设置 `WAR3PY_VERIFY_AUTHENTICODE=1` 可在 SDK 哈希通过后检查 mmr_engine.dll 的 Windows 签名，非 Valid 状态记入警告。默认不检查签名。

- P5 四项均默认预演。`studio_grass_brush` 离线编辑 assets/d4_pbr/d4_grass_patches.json，显式 push 才热推。`studio_p5_environment` 与 `studio_p5_combat_fx` 经 15679 设置环境与战斗特效。Profiler 识别 float_text 和 distortion，共 17–19 Pass。
- `studio_bg_live_capture` 支持 health / capture。实跑需设置 WAR3PY_WAR3_EXE 为本机 War3.exe 绝对路径并传 dry_run=false。`core/bg_war3_runner.py` 必须无激活启动、持续置底、失焦时恢复原前台，仅向子窗口发送 WM_ACTIVATEAPP，使用 PrintWindow 抓取客户区。退出只终止本次子进程，禁止按进程名清理。

- **`studio_ai_director_stage`** 用 climate_preset 选择气候，可覆盖草地、SSR、P4 字段，lights 传含 id、position、color、intensity 等属性的对象数组，camera_track 传 keyframes 文档。默认预演，dry_run=false 时顺序热推，可用 capture_live 和 profile_live 自审。status=degraded 时先查 results，已执行步骤不会自动回滚。
- **`studio_map_health_audit`** 由 `core/map_health_auditor.py` 提供，工作台「更多工具 → 地图发布体检台」打开 `qt_ui/map_health_dialog.py`。静态检查结果需结合实机 Desync 对比复核。PBR 资产浏览入口为 `qt_ui/asset_pbr_browser_widget.py`。
- ReVolume 新增 `local_shadow_enabled`、`local_shadow_strength`、`rain_puddle_strength`、`snow_cover_strength`、`footprint_decals`、`sscs_strength`、`reverb_preset`（none / open_field / cathedral / cavern / forest 依次为 0..4）、`reverb_wet`（0..0.65）。环境和混响写入须传 dry_run=false。15679 的 re_exec_json 新增 set_p4_config、sample_surface_material、audio_reverb_set。

| 工作流 | 工具名（省略前缀） |
|---|---|
| 项目、SDK、构建、调试 | workspace_info、sync_sdk、pack_map、live_exec |
| 物编与配表 | objects_query、objects_edit、tables_parse |
| 地形与俯视图 | terrain_inspect、terrain_edit、terrain_audit、terrain_render_topdown |
| 场景、Volume、HLSL | scene_inspect、scene_edit、scene_push、shader_cook |
| P3 草地、SSR、深度贴花与相机 | p3_environment、depth_decal、camera_sync |
| 动作时间轴 | timeline_inspect、timeline_edit |
| MMRFX 与 TsubuNova | vfx_catalog、vfx_author、vfx_import_tsubunova、vfx_render_sheet、vfx_live_push、vfx_capture_dx11、vfx_install_project |
| UI 设计器 | ui_inspect、ui_edit、ui_audit |
| 模型与资产 | assets_list、assets_inspect、assets_import |
| BC7/BC5/BC4 | bc7_bake、bc7_inspect |
| 过场 Sequencer | sequencer_inspect、sequencer_edit、sequencer_live |
| DX11 与 17-Pass GPU Profiler（新增 local_shadow、combat_hud） | live_capture、live_profiler |
| P4 导演与环境音效 | ai_director_stage、p4_set_environment、p4_sample_surface、p4_set_reverb |
| P4 体检与资产 | map_health_audit、p4_asset_catalog |

- 烘焙由 `core/bc_texture_baker.py` 调度，subdir 相对 assets。按 mip 链 RGBA8 字节数减 DDS 文件大小估算显存节省。检查 DDS 后仅 release 可用 `bc_replace_source=true` 启用 `w3pack --bc-replace-source`。
- 60Hz 双向实机视口由 Studio 维护。MCP 仅经回环 15679 NDJSON 请求快照或控制状态。camera_sync 支持 get/set/release。p3_environment 的 config 透传草地、风力、冲击波、SSR、Froxel、Forward+、贴花、GPU 粒子和 FL10 字段。
- `assets/cinematics/*.cinematic.json` 的 keyframes 按 time 秒递增，编辑时排序并拒绝重复。FOV 1..179°、Roll ±180°、Exposure 0..64。load 传 path 或 document，再 play/pause/seek/stop/status。
- live_profiler 取 1..5 次快照，gpu_pass_ms 为各项均值（含 grass），VA-Guard、可见三角形和相机取末次，群体命中率按总命中数除以总 LOD 单位数估算。live_capture 默认内联 PNG，保存仅限 `captures/` 或 `assets/captures/`。
