# 5 分钟快速上手现代引擎 Demo

本指南带你 5 分钟内跑通并热重载 [modern_engine_demo](../examples/modern_engine_demo/README.md) 官方起步工程，完整体验 `mmr_engine` 的 Python 3.14 (`python314`) / Lua 5.5.1 (`lua551`) 双脚本运行时、D3D9Ex 渲染管线、Zstd 压缩 MPAK 资源管线、现代光影音频与 15679 热重载。

> 完整 API 与架构细节请参阅：[MMR Engine SDK 正式开发者手册](ENGINE_SDK_GUIDE.md)

## 1. 打开示例工程与检查 `project.toml`
1. 在 War3Py Studio 中打开目录 `studio/examples/modern_engine_demo`。
2. 打开 [project.toml](../examples/modern_engine_demo/project.toml)，确认核心配置：
   - `script_runtime = "python314"`（可随时切换为 `"lua551"`）
   - `d3d9ex = true` 与 `mpak_compression = "zstd"`（启用 Zstd 高速 VFS 压缩与解码）
   - `hot_reload_port = 15679`（启用 Studio 15679 实时热重载与画质调参面板）
   - `entry_python = "src/war3map.py"`、`entry_lua = "src/lua_entry.lua"`

## 2. Python 入口运行（`src/war3map.py`）
[war3map.py](../examples/modern_engine_demo/src/war3map.py) 演示了 Studio 64 位离线兜底与 32 位 War3 `mmr_engine.dll` 完全同构的现代引擎全栈调用：
- **`ModernFxClient`**：创建贴坡地表法阵 Decal、单位头顶浮动战斗飘字以及多段护盾血条，支持实时 Bloom/暗角调参。
- **`AdvancedLightingClient`**：配置 `INTZ` 分级景深 DoF、热浪发射器与 24 小时动态昼夜光雾。
- **`AudioClient`**：配置 `BUS_SFX` 混音总线并流式播放 BGM 与 2D/3D 空间音效。
- **`SpatialEngineClient`**：注册单位 `1001` 与零 Handle 弹幕，执行同步碰撞 `step_projectiles(dt)`，同时在本地悬停/UI 查询中使用无副作用的 `query_local_readonly(...)`（`local_readonly` 分道防异步）。
- **`CrowdInstancingClient`**：注册集群角色原型（`frame_count=8`）并提交 D3D9Ex SM3 VAT 硬件实例化批次。
- **`SyncDiagClient`**：记录逐帧随机流与同步校验和，支持分叉瞬间导出 JSON 给 Studio 异步 Diff 面板排查。
- **`w3ui` 界面叠加层**：可通过 `mmr_engine.w3ui_init()`、`w3ui_upsert_window()` 与 `w3ui_submit_scene()` 构建 ImGui HUD 与 3D 头像，配合 Zstd MPAK 挂载现代 WebP/GIF/DDS 纹理。

```python
from src.war3map import init_demo, tick_demo, on_hot_reload, reset_demo

state = init_demo()
for _ in range(10):
    hits = tick_demo(state["spatial"], state["crowd"], state["fx"], state["audio"], 0.01)
on_hot_reload()
reset_demo()
```

## 3. 帧步进、Lua 切换与 15679 热重载
1. **直接离线验证**：在项目目录执行 `python src/war3map.py`，即可无依赖验证初始化、10 帧弹幕命中、热重载钩子与完整重置。
2. **一键切换 Lua 运行时**：将 `project.toml` 中的 `script_runtime` 改为 `"lua551"`，引擎将自动加载 [lua_entry.lua](../examples/modern_engine_demo/src/lua_entry.lua)，在 `tick_demo(dt)` 中演示同步查询 `mmr_spatial_query_circle_sync` 与 `local_readonly` 查询 `mmr_spatial_query_local_readonly` 的严格隔离。
3. **15679 端口热重载与对局重置**：通过 Studio 端口 `15679` 下发脚本热重载时将回调 `on_hot_reload()` 保留运行态；退局调用 `reset_demo()` 则统一清理所有 Decal、音频声道、投射物、群集实例、热浪发射器与异步诊断环形缓冲。
