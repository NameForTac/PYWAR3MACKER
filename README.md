# War3Py Studio — 魔兽3 Python 作图一键化工具箱

基于 Python 标准库（`tkinter` + `ttk` + `tomllib`）打造的零第三方运行依赖桌面/命令行双模工具，用于统一编排魔兽争霸3（1.27a + MemoryHack 内置 Python 3.14.3）的日常作图、转码、调试与 PakCrate 打包发布流程。

---

## 一、快速启动

### 方式 1：双击启动桌面界面（推荐）
- 双击工作区根目录的 **`启动作图工具箱.bat`**
- 或直接运行打包产物：`tools\war3py_studio\dist\War3PyStudio.exe`
- 或在源码目录运行：`python main.py`

### 方式 2：命令行 CLI 模式（支持自动化与 VSCode 终端）
传入任意子命令即自动切换为 CLI 模式（支持 `War3PyStudio.exe <命令>`、`启动作图工具箱.bat <命令>` 或 `python main.py <命令>`）：

```powershell
# 环境、工具链、32位 Python 位数与路径一致性体检
python main.py check

# 扫描 trigger/ 中的 .gg_* 预放置变量（若已解包 Lni 则自动比对缺失项）
python main.py gg-check

# 预览路径同步（不修改任何文件）
python main.py sync --dry-run

# 执行路径同步（更新 pyvenv.cfg、debug.py 动态路径与 war3map.py 开关）
python main.py sync

# 打开 YDWE 路径配置 / 打开当前地图
python main.py config
python main.py edit

# 地图格式转换（w3x2lni）
python main.py lni
python main.py obj
python main.py slk

# 智能启动测试（Lni 有更新时自动先编译 Obj 再启动魔兽）
python main.py run

# PakCrate 完整性校验 / 打包虚拟环境为 resources.dll / 一键发布流水线
python main.py verify-pack
python main.py pack
python main.py release

# 在空目录初始化标准新项目骨架
python main.py init-project D:\war3_py\my_new_map --name my_new_map
```

---

## 二、核心功能一览

1. **统一配置中心（`war3py.toml`）**：集中管理项目目录、工具目录、地图名称、32 位 Python 路径及 `debugpy` / `test.py` / 启动前自动编译开关。
2. **环境与 PE 位数体检**：检测中文/空格路径、三大工具链完整性、读取 `python.exe` PE 头精准识别 32/64 位架构、检查 `debug.py` 与 `war3map.py` 路径一致性。
3. **`.gg_*` 预放置变量检查**：自动扫描 `trigger/` 下所有 `.gg_*` 引用并与 Lni 地图定义比对，提前发现运行时可能为 `None` 的单位/区域。
4. **一键路径同步（支持预览）**：将 `debug.py` 改为基于 `__file__` 动态定位 `.venv-3.14.3`，并同步 `pyvenv.cfg` 与 `war3map.py` 的 `module_dir` 及调试开关。
5. **一键发布流水线**：自动打包 32 位虚拟环境为 `resources.dll`，并在临时 Lni 副本中关闭 `import debug` / `import test` 后编译 SLK 发布图，最终汇总到 `release/<地图名>_<时间戳>/`（不污染你的开发目录）。
6. **高 DPI 深色桌面界面**：耗时任务均在后台线程运行，底部带彩色流式实时日志区。

---

## 三、重新打包独立 `.exe`

在 `tools\war3py_studio\` 目录下双击或运行：

```powershell
.\build_exe.bat
```

打包产物将输出到 `tools\war3py_studio\dist\War3PyStudio.exe`。
