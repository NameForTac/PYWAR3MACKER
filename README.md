# PY作图小助手 (War3Py Studio) v2.1.1

面向 **魔兽争霸 III 1.27a（独立纯净 / KK 平台双兼容）+ Python 作图** 的一站式现代桌面开发工作站。  
基于 **PySide6 (Qt6) + OpenGL 硬件加速 + 自研 Rust 高速打包内核 `w3pack` + 唯一 32 位统一引擎 `mmr_engine.dll`（U1~U5 DX11 + MMRFX/MMRS）** 构建，彻底淘汰老旧 YDWE 与 `w3x2lni`，开箱即用。

> **开发与 AI 导航**：本仓为独立开放核心仓库（`PYWAR3MACKER`），开发与 AI 协作请优先阅读 [**`AGENTS.md`**](AGENTS.md)；桌面与命令行操作手册见 [`使用说明.txt`](使用说明.txt) 与 [`CLI使用说明.txt`](CLI使用说明.txt)。

---

## 🗂 源码组织结构（Open-Core）

```text
studio/
├── main.py                      # GUI / CLI 统一入口
├── AGENTS.md                    # 本仓 AI 开发导航、硬性红线与验证命令
├── PY作图小助手.spec / build_exe.py  # PyInstaller 规格（upx=False，零 GPLv3 VirtualKeyboard）
├── build_portable.ps1           # 绿色便携包构建（SDK 哈希门禁 + 零黑盒 + Windows Defender 扫描）
├── version.json                 # 版本号与 PY作图小助手.exe SHA-256 校验锚点
├── scripts/
│   └── pack_runtime_sdk.py      # 32 位 6 产物清单校验、mmr_boot.tga 对齐、存根生成与 ZIP 打包器
├── war3py_studio/               # 核心源码
│   ├── config.py / project_meta.py / checker.py / cli.py / runner.py / app_updater.py
│   ├── core/                    # Runtime SDK 清单、MPAK v1、MMRFX/TsubuNova、FBX/glTF、异步诊断
│   ├── qt_ui/                   # 7 大活跃 Qt6 工作台、精简实时调试终端与原子更新弹窗
│   ├── object_editor/           # 7 类物编读写引擎与 1.27a 原版基表
│   ├── terrain_editor/          # GPU 3D 地形与外部 AI 联动桥接（15680 / MCP）
│   └── ui_designer/             # Dear ImGui 1920×1080 可视化设计器与 15679 实时联调
├── tests/                       # 43 套 / 359 项自动化回归与端到端测试
└── tools/
    ├── runtime_sdk/             # 开放契约（abi_manifest.json / sdk / stubs / stubs_zh；bin/* 不入 Git）
    ├── templates/               # project_base（6 层框架）+ defense_rpg（完整防守 RPG 模板）
    └── w3pack/                  # 零泄露单向同步的 w3pack.exe + 1.27a 静态元数据
```

---

## ✨ 核心特性

### 1. 唯一 32 位统一引擎主线与四跳库更新链路
- **唯一核心引擎 `mmr_engine.dll`（x86 32-bit）**：内置 U1~U5 DX11 场景与渲染、MMRFX v2/v3 粒子特效、MMRS HLSL 着色器（`mmr_shader_cook.exe`）、Dear ImGui UI 引擎（`w3ui_*`）、骨骼动画钩子（`anim_hook_*`）、Python/Lua 宿主桥接、3D 空间与同步诊断，不再依赖已退役的 64 位独立渲染器或拆分式第三方 DLL。
- **引擎库四跳更新闭环**：
  1. 引擎侧一键发布与打包：`scripts/publish_sdk_to_studio.ps1` / `studio/scripts/pack_runtime_sdk.py`（强制校验 32 位 PE、`mmr_boot.tga == mmr_engine.dll` 字节一致与全部 6 项核心产物 SHA-256）；
  2. Studio 原子级在线/离线 ZIP 升级（`系统设置 → 检查更新` 支持远端索引与本地 `runtime_sdk_vX.Y.Z.zip` / `sdk_packages.json` 离线安装，内置 ZipSlip 防护、声明白名单与失败自动回滚）；
  3. 工作台「🔄 同步引擎库到当前项目」一键同步 `mmr_engine.pyi`（EN/ZH 存根）、`mmr_render.py`、`mmr_boot.tga` / `callback` 并在 `project.toml` 烙印版本与哈希；
  4. `mmrfx_mcp` 与 `tsubunova` 自动对齐最新 32 位引擎库与 364 套特效配方。

### 2. 自研 Rust 高速 1.27a 打包内核 `w3pack`
- **毫秒级增量打包**：纯 Rust 实现 `HM3W` + MPQ v1 读写、多线程 zlib 压缩与 **BLAKE3 已压缩分块缓存**；50MB 级地图增量打包仅需 **~100 ms**，零碎片输出。
- **原生中文路径支持**：底层全链路 UTF-16/UTF-8 路径处理，彻底规避 StormLib 中文静默失败隐患。
- **现代 JSON 物编格式**：7 大物编（单位 / 物品 / 技能 / 魔法效果 / 科技 / 可破坏物 / 装饰物）统一以 `objects/*.json` 存储，兼容旧版 `table/*.ini` 自动无损迁移。
- **1.27a 二进制 `war3map.w3i` 直读直写**：修改地图名、版本号、玩家/队伍实时写入二进制。
- **Python/配表感知未引用物编清理与卫生闸门**：
  - 发布模式（`--mode release --prune-objects`）自动扫描 `src/`、`tables/`、`war3map.j` 与地形 `doo` 安全剔除僵尸自定义物编；
  - 自动启用 1.27a 原生标准 MPQ 文件级加密（`MPQ_FILE_ENCRYPTED | MPQ_FILE_FIX_KEY`），剔除 `(listfile)`、`(attributes)` 及 `.wtg/.wct/.imp` 编辑器元数据；
  - `standalone_127a` 自动复用常驻 `mmr_boot.tga`（零重复 PE），`kk_platform` 严格零 RWX / 零 PE 合规发布；
  - 发布打包 staging 阶段自动执行 Python AST 零副作用脱敏（剥离 `#` 注释与 docstring、压缩 JSON），并支持项目根目录私密 `obfuscate_plugin.py`（千图千面）。

### 3. 七大可视化工作台（PySide6 + OpenGL）
- **📁 项目工作台**：一键单人测试（`F5`，KKWE 优先 / 独立 1.27a 自动回退）、本机多人联机测试（`Shift+F5`，2~12 人）、一键打包发布并自动验货、地图属性 4 分页弹窗、一键同步引擎库到当前项目，以及精简实时调试终端（Python REPL + `mmr_engine` 遥测图表）。
- **⚙️ 物编编辑器**：覆盖 7 大物编分类，内置 1.27a 原版基表与 360 种技能 `DataA~DataI` 官方中文词典；支持 `Ctrl+P` 全局秒搜、批量表格编辑、SLK 安全 ID 校验、自定义文件夹与外部变更热刷新。
- **🗺️ GPU 3D 地形与单位编辑器**：硬件加速加载高清 BLP1 地表/悬崖贴图、MDX 模型、动态水波与 32×32 原生 WPM 通行画笔；支持标准 MCP stdio 与本地 HTTP 15680 外部 AI 实时联动。
- **🌅 场景与渲染 (U1~U5)**：面向 32 位 `mmr_engine.dll` U1~U5 DX11 管线的光照、氛围、天气、后处理与环境光预设管理，实时生成同步脚本与参数配置。
- **✨ 动作与特效工作台 (MMRFX + TsubuNova)**：结合单位骨骼动作时间轴、MMRFX v2/v3 粒子编排、MMRS HLSL 着色器烘焙（`mmr_shader_cook.exe`）与内置 TsubuNova 364 套特效库 + 88 套 64 帧 Flipbook 序列帧导出。
- **🎨 可视化 UI 设计器（Dear ImGui + 15679 双向联调）**：1920×1080 九宫格画布、19 种原生 `mmr_engine.dll` (`w3ui`) 控件 + 7 套 RPG 预制件、叠层参考、越界/碰撞红框检测、`.w3ui.zip` 整套导入导出与 15679 局内原地双向联调。
- **🗂 代码结构管理器**：总览 6 层纯 Python / Lua 5.5.1 项目架构、AST 符号大纲、蓝图节点与物编交叉引用诊断。

### 4. 主题颜值与原子自动更新
- 内置 5 套深浅主题（午夜深邃 / 星光紫韵 / 晴空冰蓝 / 樱花初雪 / 抹茶清风），全局 `QPalette` 隔离系统配色与半透明毛玻璃卡片。
- 内置应用与引擎库双通道原子更新（SHA-256 校验 + 离线 ZIP 安装 + 失败自动回滚），**绝不覆盖 `saver/` 用户配置**。

---

## 🚀 快速开始

### 方式一：直接使用完整绿色便携版（推荐）
1. 前往 [GitHub Releases](https://github.com/NameForTac/PYWAR3MACKER/releases) 下载最新 `War3PyStudio_v2.1.1_Setup.exe` 或 `War3PyStudio_v2.1.1_Portable.zip`。
2. 解压到本地纯英文无空格目录（如 `D:\War3PyStudio\`），内置 **`w3pack`、32 位签名 `runtime_sdk` (`mmr_engine.dll` + `mmr_shader_cook.exe`)、项目模板与 32 位 Python 3.14.3**（已彻底移除 YDWE 与 `w3x2lni`）。
3. 双击 **`PY作图小助手.exe`** 启动，按需点击「✨ 新建项目」或「📂 选择目录」。
4. 首次打开若未自动识别魔兽 1.27a 目录，在「系统设置」中指定包含 `war3.exe` 的目录即可。

### 方式二：源码运行与二次开发
```powershell
cd <War3PyStudio 源码目录>
python main.py                    # 启动桌面 GUI
python main.py --help             # 查看 CLI 子命令
python -m unittest discover -s tests -v   # 运行全量自动化回归测试
```

### 打包引擎 SDK 与绿色便携包
```powershell
python scripts\pack_runtime_sdk.py --regen-stubs --out-dist ..\outputs\sdk_releases
powershell -NoProfile -ExecutionPolicy Bypass -File build_portable.ps1
```

---

## 📁 标准项目目录结构

```text
MyWar3Map/
├── project.toml          # 地图元数据（名称/版本号/平台/玩家/队伍/已同步引擎 SDK 版本与哈希）
├── design/               # 策划区（系统设计、数值文档）
├── tables/               # 表格区（.xlsx / .csv 数值配表）
├── assets/               # 美术区（按魔兽导入路径摆放的模型/贴图/音效，UI 拖入贴图自动归档至 assets/ui/）
├── src/                  # 代码区（6 层纯 Python 引擎 + 业务逻辑 + stubs/mmr_engine.pyi + mmr_render.py）
│   ├── ui_layouts/       # 🎨 可视化 UI 设计器产出的 *.ui.json 布局文件（随图打包，支持开发期热重载）
│   └── gameplay/ui/      # 一键生成的单页视图 view_*.py 与整套 UI 管理器 ui_bundle.py
├── dist/
│   └── maps/
│       ├── MyWar3Map.w3x # 开发版地图
│       └── MyWar3Map/    # w3pack JSON 地图工程（map/ + objects/*.json + resource/）
├── release/              # 每次「打包发布地图」生成的带版本号发布产物
└── .w3pack_cache/        # BLAKE3 已压缩分块增量缓存（可随时安全清理）
```

---

## 🎨 可视化 UI 设计器局内接入示例

在「🎨 UI 设计器」中设计并保存 `src/ui_layouts/*.ui.json` 后，局内只需一行即可接管整套 UI（开发期默认 `auto_watch=True`，每 500ms 自动监听 `.ui.json` 改动并**保留实时数据与回调热重载**）：

```python
from ui import load_all_ui_layouts

# 一键加载 src/ui_layouts/ 下全部 *.ui.json（支持修改后局内实时热更新）
ui_suite = load_all_ui_layouts(auto_watch=True)
ui_suite.show("hud_top")  # 或 ui_suite.show_all()

# 绑定业务事件与动态数据（支持 {{key}} 文本插值、进度条 bind_key 与显隐 visible_key）
ui_suite.on("shop:buy:sword", lambda event_id, payload: buy_sword(payload))
ui_suite.set_data("hud_top", hp_ratio=0.85, gold=1280, boss_name="霜狱领主")
```

---

## ⌨️ 常用快捷键（可在系统设置中自定义）

| 快捷键 | 功能 |
| :--- | :--- |
| `F5` | 单人启动测试（KKWE 优先 / 独立 1.27a 自动回退） |
| `Shift+F5` | 本机多人联机测试（2~12 人，需 KKWE） |
| `Ctrl+S` | 保存当前物编 / 地形 / UI 设计器改动 |
| `Ctrl+Z` / `Ctrl+Y` | 撤销 / 重做 |
| `Ctrl+P` | 物编跨 7 大分类全局秒搜 |
| `Ctrl+L` | 清空工作台执行日志 |
| `Ctrl+,` | 打开系统设置 |
| `Ctrl+C` / `Ctrl+V` / `Ctrl+D` | UI 设计器复制 / 粘贴 / 快速克隆选中控件（含整组子控件） |
| `空格 + 左键` / `中键` | UI 设计器拖动画布平移（`滚轮`缩放、`双击控件`原地改字） |
| `方向键` / `Shift+方向键` | UI 设计器微调控件位置（1px / 10px） |
| `Delete` | 删除地形画布中选中的单位/装饰物，或 UI 画布中选中的控件 |

---

## 🔒 项目私有混淆插件示例（千图千面）

在地图项目根目录放置本地私密脚本 **`obfuscate_plugin.py`**（不会被打进 `.w3x` 或 `scripts.mpak`，也不会改动本地源码），即可在「打包发布地图」时按需挂载自定义混淆钩子：

```python
# <项目根目录>/obfuscate_plugin.py（全部钩子均为可选）
from pathlib import Path

def transform_python(rel_path: str, source: str, ctx: dict) -> str:
    """变换发布临时目录中的 .py 源码；内置 compile() 校验，语法异常自动回退。"""
    seed = ctx["seed"]  # 每次发布随机生成，或在 project.toml 中固定
    return source

def transform_json(rel_path: str, text: str, ctx: dict) -> str:
    """变换发布临时目录中的 .json 文本。"""
    return text

def transform_jass(jass_text: str, ctx: dict) -> str:
    """变换发布版 war3map.j。"""
    return jass_text

def on_post_stage(stage_dir: Path, ctx: dict) -> None:
    """全部代码整理完毕、打包 scripts.mpak 前触发（可注入本图专属解码模块）。"""
    pass

def on_pre_pack_map(temp_map_dir: Path, ctx: dict) -> None:
    """w3pack 打包 .w3x 前触发（可处理临时地图目录中的任意文件）。"""
    pass
```

如需自定义插件路径、固定随机种子或临时开关，可在 `project.toml` 中配置（可选）：

```toml
[release.obfuscation]
enabled = true
plugin = "obfuscate_plugin.py"   # 支持相对项目路径或本机绝对路径
seed = "auto"                    # auto = 每次发布自动随机；也可填自定义随机串
```
