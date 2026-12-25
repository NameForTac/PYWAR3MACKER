# PY作图小助手 (War3Py Studio)

面向 **魔兽争霸 III 1.27a（KK 平台）+ Python 作图** 的一站式现代桌面开发工作站。  
基于 **PySide6 (Qt6) + OpenGL 硬件加速 + 自研 Rust 高速打包内核 `w3pack`** 构建，彻底摆脱老旧 `w3x2lni` 依赖，开箱即用。

---

## ✨ 核心特性

### 1. 自研 Rust 高速 1.27a 打包内核 `w3pack`
- **毫秒级增量打包**：纯 Rust 实现 `HM3W` + MPQ v1 读写、多线程 zlib 压缩与 **BLAKE3 已压缩分块缓存**；50MB 级地图增量打包仅需 **~100 ms**，零碎片输出。
- **原生中文路径支持**：底层全链路 UTF-16/UTF-8 路径处理，无 StormLib 中文静默失败隐患。
- **现代 JSON 物编格式**：7 大物编（单位 / 物品 / 技能 / 魔法效果 / 科技 / 可破坏物 / 装饰物）统一以 `objects/*.json` 存储，兼容旧版 `table/*.ini` 自动无损迁移。
- **1.27a 二进制 `war3map.w3i` 直读直写**：完全脱钩 `w3i.ini`，修改地图名、版本号、玩家/队伍实时写入二进制。
- **Python/配表感知未引用物编清理**：发布模式（`--mode release --prune-objects`）自动扫描 `src/`、`tables/`、`war3map.j` 与地形 `doo` 并做引用传递闭包，安全剔除僵尸自定义物编。
- **发布期一级防逆向保护（零运行时副作用）**：
  - `w3pack --mode release` 自动启用 1.27a 原生标准 MPQ 文件级加密（`MPQ_FILE_ENCRYPTED | MPQ_FILE_FIX_KEY`），并剔除 `(listfile)`、`(attributes)` 及 `.wtg/.wct/.imp` 编辑器元数据，阻断常规解包工具直接拆图且 100% 兼容魔兽 1.27a 引擎。
  - 发布打包 staging 阶段自动执行 Python AST 零副作用脱敏（剥离全部 `#` 注释与模块/类/函数 docstring，保留运行语义）并压缩 `src/` 下的配置 `.json`，不改动本地开发源码。
  - **支持项目私有混淆插件（千图千面）**：在本地项目根目录放置不公开的 `obfuscate_plugin.py`（或在 `project.toml` 的 `[release.obfuscation]` 指定 `plugin` / `seed`），即可按需挂接 `transform_python`、`transform_json`、`transform_jass`、`on_post_stage`、`on_pre_pack_map` 钩子；插件仅在发布临时目录执行，绝不打进地图，且内置 `compile()` 语法校验失败自动回退。
- **100% 兼容 YDWE / KKWE**：开发模式自动保留 `(listfile)` 与 `war3map.imp`，支持一键打开 YDWE 编辑。

### 2. 五大可视化工作台（PySide6 + OpenGL）
- **📁 项目工作台**：
  - 一键单人启动测试（`F5`）与本机多人联机测试（`Shift+F5`，2~12 人）。
  - **一键打包发布并自动验货**：解析表格 → 打包 `scripts.mpak`（零 LGPL 自研 MPAK v1 + Zstd 纯内存挂载）→ 打包 `src_assets.zip`（ImGui 皮肤与光标）→ 高压缩精简 `.w3x` → 自动滚动版本号 → 自动拉起 KKWE 或独立 1.27a 进魔兽验收。
  - **🗺 地图属性 4 分页弹窗**：可视化编辑地图名称/版本号、载入画面、迷雾与气候环境、12 玩家槽位与队伍结盟。
  - 实时流式执行日志 + 独立游戏内 Python 实时调试终端（支持模块热重载与配表热更新）。
- **⚙️ 物编编辑器**：
  - 覆盖 7 大物编分类，内置 1.27a 原版基表与 360 种技能 `DataA~DataI` 官方中文字段词典。
  - 支持全局秒搜（`Ctrl+P`）、批量表格编辑、SLK 安全 4 字符 ID 自动生成与防冲突校验、自定义文件夹分组、撤销/重做，以及**外部文件变更自动监听热刷新**（兼容外部 AI/脚本直接编辑 `objects/*.json`）。
- **🗺️ GPU 3D 地形与单位编辑器**：
  - 真实加载地图内优先索引与魔兽 MPQ 地表/悬崖高清 BLP1 纹理（支持 2×/4× 高清图集与自然随机变体）、MDX 单位/装饰物模型、45 帧动态水波与边界黑幕渐变。
  - 支持地表、悬崖、高度起伏、水面、坡道、**32×32 原生 WPM 通行路径画笔**（全图 NumPy 向量化渲染与 **12× 提速保存**）、区域、单位与装饰物群组镜像/旋转变换。
  - **单位摆放与物编实时联动**：摆放树自动跟随物编自定义文件夹收纳；支持外部新增/移动单位及地图扩缩容实时无感刷新。
- **🎨 可视化 UI 设计器（Dear ImGui + 15679 双向实时联调）**：
  - **1920×1080 高保真可视化画布**：支持九宫格（`bg_slice` / `bg_slice_px`）抗变形贴图渲染、16:9 / 4:3 / 21:9 比例预览、动态像素标尺、Figma 级智能吸附对齐线、多选等距分布/等宽等高、双击原地改字、`Ctrl+D` 递归克隆、右键快捷菜单（编组为面板 / 存为我的预制件 / 层级置顶置底）、**多布局叠层参考（垫底/置顶主 HUD 审工坊/弹窗）** 与 **一键碰撞重叠/越界红框检测**。
  - **19 种原生 `mmr_engine.dll` (Dear ImGui) 控件 + 7 套 RPG 预制组件**：基础控件含可多层嵌套的**面板容器与裁切滚动框（`clip_box`）**、标题横幅、文本标签、按钮、**复选框（`checkbox`）、数值滑块（`slider`）、文本输入框（`input_text`）**、进度/血条、双层槽框图标槽位、无框图片、**3D 模型（MDX）**、属性行、分隔线、折线图、按钮组、分页签、多列网格、小地图视口；所有子控件均支持真实皮肤贴图渲染；内置 7 套 RPG 预制件并支持自定义预制体（`saver/ui_prefabs/`）。
  - **双目录选图、物编联动与单窗口编译**：选图器与打包器同时兼容 `assets/` 与 `src/assets/`，支持本地 PNG/BLP 拖入自动归档；`free` 布局编译为**单 ImGui 窗口内绝对坐标定位（`pos: [x, y]`）**，消除微窗口性能开销；内置发布前 UI 资产预检（检出 `.ui.json` 缺图与 `src/assets/` 疑似孤儿贴图）及发布版 `WAR3PY_UI_LAYOUTS_DIR` + `importlib.resources` 双保险 `.ui.json` 读取。
  - **零代码局内接入 + 15679 原地双向实时联调**：布局保存于 `src/ui_layouts/*.ui.json`，支持 `.w3ui.zip` 整套导出/导入与 `ui_bundle.py` 一键生成；局内支持 `load_all_ui_layouts(auto_watch=True)` 与 `bind_window_layout()` 原地布局绑定+磁盘热重载；15679 实时联调支持 **`📥 抓局内`（`ui_pull_live_scene` 直接把魔兽当前 `imgui_overlay._windows` 抓回画布）**、命中真实窗口时**原地更新无 `uil_live_*` 重影**、局内点击回显高亮以及一键抓取当前魔兽英雄真实血蓝/资源数据。
- **🗂 代码结构管理器**：
  - 可视化总览项目 6 层架构、AST 符号导航、代码与物编交叉引用诊断，支持一键跳转物编编辑器或外部 IDE。

### 3. 颜值与在线自动更新
- 内置 5 套深浅主题（午夜深邃 / 星光紫韵 / 晴空冰蓝 / 樱花初雪 / 抹茶清风），全局 `QPalette` 隔离系统配色，内嵌 3 张高清壁纸与半透明毛玻璃卡片。
- 内置在线自动更新（Git + SHA-256 完整性校验 + 独立后台热替换重启），**自动同步主程序、`tools/w3pack/` 与 `tools/templates/`，绝不触碰 `saver/` 用户配置**。

---

## 🚀 快速开始

### 方式一：直接使用完整绿色便携版（推荐）
1. 前往 [GitHub Releases](https://github.com/NameForTac/PYWAR3MACKER/releases) 下载最新 `War3PyStudio_vX.X.XXX_Portable.zip`。
2. 解压到本地目录（推荐纯英文路径如 `D:\War3PyStudio\`），内置 **YDWE (MemoryHack)、`w3pack`、签名 `runtime_sdk` (`mmr_engine.dll`)、项目模板与 32 位 Python 3.14.3**。
3. 双击 **`PY作图小助手.exe`** 启动，按需点击「✨ 新建项目」或「📂 选择目录」。
4. 首次打开若未自动识别魔兽 1.27a 目录，在「系统设置」中指定一次即可。

### 方式二：源码运行与二次开发
```powershell
cd <War3PyStudio 源码目录>
python main.py                    # 启动桌面 GUI
python main.py --help             # 查看 CLI 子命令
python -m unittest discover -s tests -v   # 运行全量自动化回归测试
```

### 打包发布新版绿色便携包
```powershell
python build_exe.py
powershell -NoProfile -ExecutionPolicy Bypass -File build_portable.ps1
```

---

## 📁 标准项目目录结构

```text
MyWar3Map/
├── project.toml          # 地图元数据（名称/版本号/玩家/队伍/环境）
├── design/               # 策划区（系统设计、数值文档）
├── tables/               # 表格区（.xlsx / .csv 数值配表）
├── assets/               # 美术区（按魔兽导入路径摆放的模型/贴图/音效，UI 拖入贴图自动归档至 assets/ui/）
├── src/                  # 代码区（6 层纯 Python 引擎 + 业务逻辑 + assets/ui_skin）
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

也可在 UI 设计器顶部点击「📦 整体操作 ▾ → 导出整套 UI 代码」自动生成带全部事件桩的 `src/gameplay/ui/ui_bundle.py`，或使用「导出/导入整套 UI 包 (`.w3ui.zip`)」在多个项目间一键迁移全部布局与关联图片。

---

## ⌨️ 常用快捷键（可在系统设置中自定义）

| 快捷键 | 功能 |
| :--- | :--- |
| `F5` | 单人启动测试（KKWE） |
| `Shift+F5` | 本机多人联机测试（2~12 人） |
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

在地图项目根目录放置本地私密脚本 **`obfuscate_plugin.py`**（不会被打进 `.w3x` 或 `scripts.dll`，也不会改动本地源码），即可在「打包发布地图」时按需挂载自定义混淆钩子：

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
    """全部代码整理完毕、打包 scripts.dll 前触发（可注入本图专属解码模块）。"""
    pass

def on_pre_pack_map(temp_map_dir: Path, ctx: dict) -> None:
    """w3pack 打包 .w3x 前触发（可处理临时地图目录中的任意文件）。"""
    pass
```

如需自定义插件路径、固定随机种子或临时开关，可在 `project.toml` 中添加（可选）：

```toml
[release.obfuscation]
enabled = true
plugin = "obfuscate_plugin.py"   # 支持相对项目路径或本机绝对路径
seed = "auto"                    # auto = 每次发布自动随机；也可填自定义随机串
```
