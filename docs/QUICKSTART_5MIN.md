# 5 分钟快速上手

这篇教程带你用 5 分钟跑通内置示例工程 [modern_engine_demo](../examples/modern_engine_demo/README.md)，快速体验写脚本、进图测试、切换 Python/Lua 和局内热重载。

> 查具体功能怎么写（UI、特效、自定义 Shader、战斗、联网 HTTPS 等），直接看：[地图开发与常用接口指南](ENGINE_SDK_GUIDE.md)

---

## 第 1 步：打开示例工程

1. 启动 `PY作图小助手.exe`，点击「📂 选择目录」，选中 `studio/examples/modern_engine_demo`。
2. 打开 [project.toml](../examples/modern_engine_demo/project.toml)，你会看到最常用的 4 个开关：
   - `script_runtime = "python314"` —— 写 Python 脚本（随时可改成 `"lua551"` 切 Lua）
   - `mpak_compression = "zstd"` —— 启用 Zstd 高速压缩打包，地图更小、加载更快
   - `hot_reload_port = 15679` —— 开启与小助手的实时联调和局内热重载端口
   - `entry_python = "src/war3map.py"` / `entry_lua = "src/lua_entry.lua"` —— 地图脚本入口

---

## 第 2 步：不启动魔兽也能先跑一遍脚本

在 `modern_engine_demo` 目录运行：

```powershell
python src/war3map.py
```

[war3map.py](../examples/modern_engine_demo/src/war3map.py) 里的所有客户端封装在 64 位电脑上会自动启用离线模拟，你可以直接验证逻辑是否报错，然后再按 `F5` 进魔兽看真实画面：

- **特效与界面**：`ModernFxClient`（地表预警圈、飘字、血条）、`AdvancedLightingClient`（景深、热浪、昼夜光雾）、`w3ui`（现代 UI 界面）
- **声音**：`AudioClient`（背景音乐与 3D 音效）
- **千怪与弹道**：`SpatialEngineClient`（范围找怪和弹道碰撞；鼠标悬停用 `local_readonly` 不影响联机同步）、`CrowdInstancingClient`（大批小怪同屏加速）
- **联机排查**：`SyncDiagClient`（记录每帧随机流和校验和，掉线分叉可一键定位原因）

```python
from src.war3map import init_demo, tick_demo, on_hot_reload, reset_demo

state = init_demo()
for _ in range(10):
    hits = tick_demo(state["spatial"], state["crowd"], state["fx"], state["audio"], 0.01)
on_hot_reload()
reset_demo()
```

---

## 第 3 步：进魔兽测试、热重载与切换 Lua

1. **一键测试**：在小助手工作台按 **`F5`**，工具会自动打包并拉起魔兽 1.27a；多人本机联机按 **`Shift+F5`**。
2. **不重启改代码**：魔兽运行中改完脚本，按 **`Ctrl+Shift+R`** 通过 15679 端口秒级热重载（会触发 `on_hot_reload()`，改错语法会自动回滚，不会把游戏崩掉）。
3. **切换到 Lua**：把 `project.toml` 里的 `script_runtime` 改为 `"lua551"`，地图就会改为加载 [lua_entry.lua](../examples/modern_engine_demo/src/lua_entry.lua)。
4. **一键打包发布**：测试满意后点击工作台「打包发布地图」，小助手会自动压缩（Zstd）、清理无用物编、加密 `.w3x` 并按目标平台输出正式版地图。
