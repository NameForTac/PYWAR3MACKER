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

### 2. 三大可视化工作台（PySide6 + OpenGL）
- **项目工作台**：
  - 一键单人启动测试（`F5`）与本机多人联机测试（`Shift+F5`，2~12 人）。
  - **一键打包发布并自动验货**：解析表格 → 打包 `scripts.dll`（PakCrate 字节码纯内存挂载）→ 打包 `src_assets.zip`（ImGui 皮肤与光标）→ 高压缩精简 `.w3x` → 自动滚动版本号 → 自动拉起 KKWE 进魔兽验收。
  - **🗺 地图属性 4 分页弹窗**：可视化编辑地图名称/版本号、载入画面、迷雾与气候环境、12 玩家槽位与队伍结盟。
  - 实时流式执行日志 + 独立游戏内 Python 实时调试终端（支持模块热重载与配表热更新）。
- **物编编辑器**：
  - 覆盖 7 大物编分类，内置 1.27a 原版基表与 360 种技能 `DataA~DataI` 官方中文字段词典。
  - 支持全局秒搜（`Ctrl+P`）、批量表格编辑、SLK 安全 4 字符 ID 自动生成与防冲突校验、自定义文件夹分组、撤销/重做。
- **GPU 3D 地形与单位编辑器**：
  - 真实加载魔兽 MPQ 地表/悬崖 BLP1 纹理、MDX 单位/装饰物模型、45 帧动态水波与边界黑幕渐变。
  - 支持地表、悬崖、高度起伏、水面、坡道、**32×32 原生 WPM 通行路径画笔**（全图 NumPy 向量化渲染 + 防穿模）、区域、单位与装饰物群组镜像/旋转变换。

### 3. 颜值与在线自动更新
- 内置 5 套深浅主题（午夜深邃 / 星光紫韵 / 晴空冰蓝 / 樱花初雪 / 抹茶清风），全局 `QPalette` 隔离系统配色，内嵌 3 张高清壁纸与半透明毛玻璃卡片。
- 内置在线自动更新（Git + SHA-256 完整性校验 + 独立后台热替换重启），**自动同步主程序、`tools/w3pack/` 与 `tools/templates/`，绝不触碰 `saver/` 用户配置**。

---

## 🚀 快速开始

### 方式一：直接使用完整绿色便携版（推荐）
1. 前往 [GitHub Releases](https://github.com/NameForTac/PYWAR3MACKER/releases) 下载最新 `War3PyStudio_vX.X.XXX_Portable.zip`。
2. 解压到本地目录（推荐纯英文路径如 `D:\War3PyStudio\`），内置 **YDWE (MemoryHack)、`w3pack`、PakCrate、项目模板与 32 位 Python 3.14.3**。
3. 双击 **`PY作图小助手.exe`** 启动，按需点击「✨ 新建项目」或「📂 选择目录」。
4. 首次打开若未自动识别魔兽 1.27a 目录，在「系统设置」中指定一次即可。

### 方式二：源码运行与二次开发
```powershell
cd d:\魔兽Python作图\tools\war3py_studio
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
├── assets/               # 美术区（按魔兽导入路径摆放的模型/贴图/音效）
├── src/                  # 代码区（6 层纯 Python 引擎 + 业务逻辑 + assets/ui_skin）
├── dist/
│   └── maps/
│       ├── MyWar3Map.w3x # 开发版地图
│       └── MyWar3Map/    # w3pack JSON 地图工程（map/ + objects/*.json + resource/）
├── release/              # 每次「打包发布地图」生成的带版本号发布产物
└── .w3pack_cache/        # BLAKE3 已压缩分块增量缓存（可随时安全清理）
```

---

## ⌨️ 常用快捷键（可在系统设置中自定义）

| 快捷键 | 功能 |
| :--- | :--- |
| `F5` | 单人启动测试（KKWE） |
| `Shift+F5` | 本机多人联机测试（2~12 人） |
| `Ctrl+S` | 保存当前物编页或地形页改动 |
| `Ctrl+Z` / `Ctrl+Y` | 撤销 / 重做 |
| `Ctrl+P` | 物编跨 7 大分类全局秒搜 |
| `Ctrl+L` | 清空工作台执行日志 |
| `Ctrl+,` | 打开系统设置 |
| `Delete` | 删除地形画布中选中的单位/装饰物 |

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
