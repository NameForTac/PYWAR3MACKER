# modern_engine_demo

官方 5 分钟起步演示工程，默认启用 **Python 3.14 (`python314`)**、**D3D9Ex**、**Zstd MPAK** 与 **15679 端口实时热重载**。

- [src/war3map.py](src/war3map.py)：支持 64 位 Studio 离线验证与 32 位 War3 `mmr_engine.dll` 同构运行，涵盖 `ModernFxClient`（地表法阵 Decal / 战斗飘字 / 护盾血条）、`AdvancedLightingClient`（分级景深 / 热浪 / 昼夜光雾）、`AudioClient`（5 轨总线 / BGM / 音效）、`SpatialEngineClient`（确定性弹幕与 `local_readonly` 分道查询）、`CrowdInstancingClient`（千怪 VAT 实例化）与 `SyncDiagClient`（联机异步诊断）。
- [src/lua_entry.lua](src/lua_entry.lua)：将 [project.toml](project.toml) 中 `script_runtime` 切换为 `"lua551"` 后启用，配合 [../../tools/runtime_sdk/stubs_zh/mmr_engine.lua](../../tools/runtime_sdk/stubs_zh/mmr_engine.lua) 提供完整 LuaLS 智能提示与 `local_readonly` 防异步示范。
- [../../docs/QUICKSTART_5MIN.md](../../docs/QUICKSTART_5MIN.md)：5 分钟快速上手步骤。
