# 魔兽3 Python 作图工作区与工具链说明

> 本文件说明整理后的目录结构、三大核心工具的职责、VSCode 任务面板用法及常用操作流程。
> 魔兽 1.27a 精品地形、成套写实材质、Tripo 半透明地标与逐寸自查规范，请直接查阅同目录 [WAR3_TERRAIN_CRAFT_GUIDE.md](./WAR3_TERRAIN_CRAFT_GUIDE.md)（已同步沉淀为全局 Skill `war3-terrain-craft`）。

---

## 一、整理后的工作区目录结构

```text
<War3PyStudio_Workspace>\
├── MyWar3Map\               # 主开发工程（日常用 PY作图小助手 / VSCode 打开此目录）
│   ├── .vscode\             # 任务配置(tasks.json)、调试配置(launch.json)、快捷脚本
│   ├── .venv-3.14.3\        # 32位 Python 3.14.3 虚拟环境（含 jass .pyi 存根与 debugpy）
│   ├── ac\                  # 事件系统、帧轮盘定时器、全局游戏总线
│   ├── core\                # 单位/玩家对象、统一属性系统、两阶段伤害管线
│   ├── trigger\             # 触发器逻辑入口
│   ├── utils\               # ID 转换工具、伤害模块热重载
│   ├── war3\ & jass\        # JASS 常量枚举与类型存根
│   ├── dist\                # 地图文件 (maps/pyprawn.w3x) 与 war3map.py
│   └── map.md               # 新图《刀刀神墓》策划文档
│
├── tools\                   # 独立工具链目录（与代码彻底解耦，所有项目共用）
│   ├── ydwe\                # YDWE 1.32.13-MemoryHack 地图编辑器与魔兽启动器
│   ├── w3pack\              # 自研 Rust 1.27a MPQ / MPAK / Lni 高速打包内核
│   ├── runtime_sdk\         # 签名自研原生运行库（mmr_engine.dll / abi_manifest.json / 三端存根）
│   └── python314-32\        # 内置 32 位 Python 3.14.3 解释器（含 stdlib compression.zstd）
│
├── archive\                 # 归档目录（只读参考，不参与构建）
│   └── demo_pyprawn\        # 原版官方《保卫大虾》演示图源码（已清理重复 .venv 与缓存）
│
└── TOOLS_GUIDE.md           # 本说明文档
```

> **提示**：后续若迁移到纯英文路径（例如 `D:\war3_py\`），只需把整个根目录直接移动过去，工具相对路径（`../tools/`）会自动继续生效。

---

## 二、三大工具职责速查

| 工具目录 | 核心程序 | 干什么用 |
| :--- | :--- | :--- |
| `tools/ydwe/` | `YDWE.exe`、`bin/YDWEConfig.exe` | 编辑 `.w3x` 地图、配置魔兽 1.27a 路径、注入 MemoryHack + Python 运行时启动测试地图 |
| `tools/w3pack/` | `w3pack.exe` | 高速打包/解包 1.27a `.w3x` 地图、JSON 物编与零 LGPL MPAK v1（支持 Zstd） |
| `tools/runtime_sdk/` | `bin/mmr_engine.dll`、`abi_manifest.json` | 统一自研原生运行库与签名 ABI 清单，内置零 LGPL 内存挂载、D3D9 渲染接管、确定性批处理与异步诊断 |

---

## 三、VSCode 任务面板按钮说明

用 VSCode 打开 **`Python作图6.26`** 目录后（建议安装 `Tasks` 扩展 `actboy168.tasks`），底部状态栏或 `Ctrl+Shift+P -> 运行任务` 可直接使用以下 9 个任务：

| 任务名 | 功能说明 | 对应工具 |
| :--- | :--- | :--- |
| **`Run Map`** | 直接启动魔兽 1.27a 并加载 `dist/maps/pyprawn.w3x` | `tools/ydwe` |
| **`YDWE [Map]`** | 用 YDWE 打开 `dist/maps/pyprawn.w3x` 编辑地形/物编/触发器 | `tools/ydwe` |
| **`YDWE`** | 打开空的 YDWE 编辑器 | `tools/ydwe` |
| **`YDWE Config`** | 打开 YDWE 配置窗口（首次使用需在此设置魔兽 1.27a 路径） | `tools/ydwe` |
| **`Map: Obj`** | 将 `dist/maps/pyprawn`（Lni）编译打包为 `dist/maps/pyprawn.w3x` | `tools/w3x2lni` |
| **`Map: Lni`** | 将 `dist/maps/pyprawn.w3x` 解包为 `dist/maps/pyprawn`（⚠️ 会覆盖现有 Lni） | `tools/w3x2lni` |
| **`Map: Slk`** | 将 Lni 优化编译为发布版 `dist/maps/pyprawn_slk.w3x` | `tools/w3x2lni` |
| **`Pack: MPAK`** | 将项目脚本与 `.venv-3.14.3` 打包为零 LGPL `scripts.mpak` / `resources.mpak` | `war3py_studio` / `w3pack` |
| **`Pack: Verify MPAK`** | 运行 MPAK v1 + Zstd + Runtime SDK ABI 清单完整性自检 | `war3py_studio` |

---

## 四、端到端作图工作流（5 阶段闭环）

```mermaid
flowchart TD
    S1["阶段 1：首次环境初始化\n1. YDWE Config 配魔兽 1.27a 路径\n2. 核对 pyvenv.cfg / debug.py / war3map.py 路径"] --> S2

    S2["阶段 2：地图物编与地形编辑\n点 YDWE [Map] 编辑 .w3x\n(可选：点 Map: Lni 解包文本以便 Git 管理)"] --> S3

    S3["阶段 3：Python 逻辑开发与调试\n改 ac/ core/ trigger/\n点 Run Map 启动魔兽 -> F5 附加 debugpy:5679"] --> S4

    S4["阶段 4：局内快速热更\n改 core/damage.py 或 dam_state.py\n游戏内聊天输入 -reload 秒级生效"] --> S3

    S3 --> S5["阶段 5：打包与发布\n1. Pack: MPAK 生成 scripts.mpak / resources.mpak\n2. w3pack --mode release 输出优化版 .w3x\n3. 自动剥离 debug.py / test.py / studio_bridge.py"]
```

### 阶段 1：首次环境初始化（只需做一次 / 换目录时重做）
1. 用 VSCode 打开 `Python作图6.26` 目录。
2. 运行任务 **`YDWE Config`** → 在 **系统关联 → 魔兽路径** 中指向本机魔兽 1.27a。
3. 核对 3 处路径指向当前工程目录（建议最终放到纯英文无空格路径）：
   - `Python作图6.26/.venv-3.14.3/pyvenv.cfg`（指向本机 32 位 Python 3.14.3）
   - `Python作图6.26/debug.py`（指向当前 `.venv-3.14.3`）
   - 地图内触发器 `war3map.py`（及 `dist/war3map.py`）中的 `module_dir`

### 阶段 2：编辑地图（地形 / 物编 / 预放置单位）
- **常规可视化编辑**：运行任务 **`YDWE [Map]`** 直接编辑 `dist/maps/pyprawn.w3x`，保存后即可测试。
- **文本化/Git 管理编辑**：
  1. 首次先运行 **`Map: Lni`** 将 `pyprawn.w3x` 解包为 `dist/maps/pyprawn/`（⚠️ 当前目录尚未解包，使用 `Map: Obj` / `Map: Slk` 前务必先跑一次 `Map: Lni`）。
  2. 修改 Lni 文本后，运行 **`Map: Obj`** 重新合成为 `dist/maps/pyprawn.w3x`。
- **注意**：地图上预放置的单位/区域（`.gg_*`）必须先在 YDWE 触发器里被引用一次，Python 里才不会拿到 `None`。

### 阶段 3：写代码与断点调试
1. 在 `Python作图6.26` 中修改 `ac/`、`core/`、`trigger/` 下的 Python 代码（运行时直接读取本地目录，无需重新打包 `.w3x`）。
2. 运行任务 **`Run Map`** 启动魔兽加载 `dist/maps/pyprawn.w3x`。
3. 如启用了 `import debug`，魔兽启动后会暂停等待调试器；在 VSCode 左侧 **运行和调试** 选择 **`Python Debug with debugpy`** 按 `F5` 连接（端口 `127.0.0.1:5679`）。

### 阶段 4：局内热更新循环（零重启调数值/伤害公式）
- 修改 `core/dam_state.py` 或 `core/damage.py` 后，**不需要关魔兽**，直接在游戏内聊天输入 **`-reload`**，即可通过 `utils/hot_update.py` 热重载伤害管线。
- 提示：为保证热重载生效，调用方应保持 `import core.damage as damage_mod` 的模块级引用写法。

### 阶段 5：发布打包（脱离本地环境）
1. **打包脚本与依赖**：运行 **`PY作图小助手.exe release`**（或 `verify-pack` 自检），自动以 32 位 Python 3.14 编译并打包零 LGPL `scripts.mpak` / `resources.mpak`（支持 Zstd）。
2. **清理调试入口**：发布流水线自动排除 `debug.py`、`test.py` 与 `studio_bridge.py`。
3. **优化地图文件**：经 `w3pack --mode release` 输出正式版 `.w3x`（`kk_platform` 目标自动剥离无宿主 `callback`/`mmr_boot.tga`）。
4. **验证架构**：嵌入式 Python 3.14 与 `mmr_engine.dll` 均为 **32-bit (Win32 / i686)**，所有 `.pyd`/`.dll` 必须为 32 位版本。
