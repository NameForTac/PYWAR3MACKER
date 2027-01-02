# PY作图小助手 (War3Py Studio) v3.0.3

面向 **魔兽争霸 III 1.27a** 的现代桌面作图工具箱，支持用 **Python** 或 **Lua** 写地图，同时兼容 **独立 1.27a** 与 **KK 对战平台**，开箱即用，不再需要老旧的 YDWE 或 `w3x2lni`。

---

## 快速开始（3 步跑起来）

1. 前往 [GitHub Releases](https://github.com/NameForTac/PYWAR3MACKER/releases) 下载 `War3PyStudio_v3.0.3_Setup.exe`（安装包）或 `War3PyStudio_v3.0.3_Portable.zip`（免安装绿色版）。
2. 安装或解压到纯英文路径（例如 `D:\War3PyStudio\`），双击 **`PY作图小助手.exe`**。
3. 在左侧「系统设置」确认魔兽 1.27a 目录后，点击「✨ 新建项目」，按 **`F5`** 即可直接启动魔兽测试。

> 源码运行：`python main.py`（界面）｜`python main.py --help`（命令行）

---

## 软件里有什么功能？

- **项目工作台**：`F5` 单人测试、`Shift+F5` 多人测试、一键打包加密发布、局内改代码热重载（`Ctrl+Shift+R`）、实时性能监控。
- **物编编辑器**：7 大类物编 JSON 读写、中文属性提示、`Ctrl+P` 全局秒搜、批量改表。
- **3D 地形与单位编辑器**：硬件加速预览高清地表/悬崖/水面/模型、通行画笔、支持外部 AI 联动。
- **场景与画质编辑器**：光照、雾效、天气、局部阴影与后处理可视化调参。
- **动作、特效与 Shader 编辑器**：单位动作时间轴、粒子/刀光特效、HLSL 自定义着色器一键离线编译（`.mmrs`）。
- **可视化 UI 设计器**：1920×1080 拖拽拼界面，支持 3D 头像和局内实时改 UI。
- **代码结构管理器**：项目目录大纲、物编引用检查与联机异步诊断。

---

## 文档导航（按需要看这 4 份就够了）

| 文档 | 适合谁看 / 解决什么问题 |
| :--- | :--- |
| [**5 分钟上手教程**](docs/QUICKSTART_5MIN.md) | 第一次使用：跑通示例地图、改代码热重载、切换 Python/Lua |
| [**地图开发与常用接口指南**](docs/ENGINE_SDK_GUIDE.md) | **主力必看**：大白话讲清 UI、特效、自定义 Shader 管线、音效、战斗技能与动画、千怪优化、联机同步、联网 HTTPS 怎么写 |
| [**地形与美术制作指南**](docs/WAR3_TERRAIN_CRAFT_GUIDE.md) | 做场景美术：高清地表/悬崖贴图与地标模型制作规范 |
| [**底层引擎函数速查表**](docs/reference/C_API_REFERENCE.md) | 进阶查表：自动同步的全部底层 C/Lua/JASS 函数签名与联机安全标记 |

> 其他说明：桌面操作详见 [使用说明.txt](使用说明.txt)，命令行详见 [CLI使用说明.txt](CLI使用说明.txt)，项目开发与 AI 协作规范见 [AGENTS.md](AGENTS.md)。

---

## 地图项目常见目录

```text
MyWar3Map/
├── project.toml      # 地图信息（地图名、版本号、目标平台、Python/Lua 选择）
├── tables/           # 数值表格（.xlsx / .csv）
├── assets/           # 模型、贴图、音效、特效、自定义着色器（.hlsl / .mmrs）
├── src/              # 地图脚本（core / combat / ui / utils / gameplay）
│   └── ui_layouts/   # UI 设计器保存的界面布局（*.ui.json）
├── dist/maps/        # 开发测试地图（.w3x 与 JSON 工程目录）
└── release/          # 一键发布的正式加密成品地图
```
