# MMR Engine SDK 正式开发者手册（v0.2.0）

本手册面向使用 **War3Py Studio** 与 **MMR Engine (`mmr_engine.dll`)** 开发现代魔兽争霸 III（1.27a）商业地图的作者，涵盖双脚本运行时、现代画质、流式音频、确定性空间弹幕、千怪硬件实例化、glTF 2.0 骨骼导入与联机异步诊断完整工作流。

> 快速跑通 5 分钟起步工程请直接查阅：[5 分钟快速上手指南](QUICKSTART_5MIN.md)

---

## 1. 架构总览与双脚本运行时

`mmr_engine.dll` 为 32 位 PE32（Large Address Aware）全自包含闭源商业运行库，零外部插件依赖、零 LGPL 依赖、零静态网络导入（仅导入系统基础库 `kernel32`/`user32`/`imm32`）：

- **无宿主自举入口**：地图内仅需 `StartCampaignAI(Player(PLAYER_NEUTRAL_AGGRESSIVE), "callback")` 与 `mmr_boot.tga`，即可直接自举并建立进程级互斥保护。
- **双脚本运行时一键切换**：在 `project.toml` 中通过 `script_runtime` 自由选择：
  - `script_runtime = "python314"`：动态挂载嵌入式 PSF CPython 3.14 宿主，从 **Zstd 压缩 `scripts.mpak`** 内存直读脚本与 `.pyd` 扩展；
  - `script_runtime = "lua551"`：兼容 Lua 5.5.1（严格 `gchash=0` 确定性哈希防异步）与 LuaLS `---@meta` 智能提示。
- **单向 5 步对局硬重置**：退局或重启对局调用 `mmr_engine_reset_match_full()`，依次安全清理 `studio_bridge`、`w3ui` 界面、脚本运行时、模块缓存/GC、JASS 回调以及现代特效/音频/空间/实例化/异步诊断状态。

---

## 2. 现代资源与 Zstd VFS 管线

- **高速压缩打包**：使用 `mpak_compression = "zstd"` 构建 `MPAK v1`（`windowLogMax = 24` 防 32 位虚拟地址空间炸弹），显著缩减地图体积与加载耗时。
- **多格式纹理直解**：`w3ui` 与内置资产管线原生支持 `PNG`、`JPEG`、`BMP`、`TGA`、`WebP`、`GIF`（多帧动画）与 `DDS`（RGBA8 / BC1~BC3），并内置 `DISBTN` 自动暗化防绿块兜底。
- **glTF 2.0 骨骼动画与 PBR 材质（M3-01）**：通过 `war3py_studio.core.gltf_importer` 预览、校验并导入 Blender / Tripo 导出的 `.glb` 模型（支持骨骼蒙皮、多段动画轨迹与内嵌贴图，内置 64 MiB 体积上限与路径遍历拦截）。

---

## 3. 现代渲染与 `w3ui` 界面生态

### 3.1 `w3ui` Dear ImGui 叠加层与 4 槽 3D 头像
- 使用 `w3ui_init()`、`w3ui_upsert_window()`、`w3ui_submit_scene()` 与 `w3ui_poll_event()` 构建现代 RPG 界面。
- 原生支持 9-Slice 缩放、折线图 `sparkline`、世界空间血条/小地图标点、粒子/震动/闪屏动效，以及 4 槽 `D3DPOOL_DEFAULT` 离屏 3D 头像（自动托管于 `D3D9ResourceRegistry`，支持 10+ 次 `Reset()` 零泄漏）。

### 3.2 `ModernFxClient`：地表技能预警、合批飘字与世界后处理
```python
from utils.modern_fx_client import ModernFxClient

fx = ModernFxClient(offline=False)  # 32 位 War3 自动绑定 mmr_engine.dll，64 位 Studio 自动切换离线兜底
fx.add_decal(id=1, shape=1, x=0.0, y=0.0, radius=256.0, duration=3.0,
             inner_color=0xFF66CCFF, outer_color=0x883399FF)
fx.add_floating_text(id=1, x=0.0, y=0.0, z=90.0, value=999.0, style=1,
                     color=0xFFFFDD44, lifetime=1.5)
fx.set_unit_bar(unit=1001, hp=80.0, max_hp=100.0, shield_white=25.0, mp=60.0, max_mp=100.0)
fx.set_render_param("bloom_intensity", 0.75)
```
- **5 形态贴坡 Decal**：圆、扇形、矩形、环、箭头按地形高程网格投影，零深度采样依赖，100% 兼容 MSAA。
- **世界后处理锚定 `0x1380A0`**：Bloom / 曝光 / 饱和度 / 色温 / 径向模糊 / 暗角仅作用于 3D 世界层，绝不模糊原生 UI 与 `w3ui`。

### 3.3 `AdvancedLightingClient`：高级光影（M3-02）
- **分级景深 DoF**：自动探测显卡能力，按 `Tier 1 INTZ -> Tier 2 MRT R16F -> Tier 3 APPROX` 优雅降级；检测到 MSAA 激活时自动绕过 `INTZ` 防画面破损。
- **热浪空间扭曲**：支持最多 64 个带生命周期的局部热浪发射器（熔岩、火柱、爆炸气浪）。
- **可选方向光 Shadow Map**：默认关闭，按需开启 512/1024 软阴影 2×2 PCF。
- **24 小时动态昼夜光雾**：连续平滑插值太阳方向、太阳光色、环境光与大气雾效。

---

## 4. `AudioClient`：独立 5 轨现代音频系统

- 基于纯 C `miniaudio` + `stb_vorbis` 静态编入，零 `winmm`/`dsound` 静态依赖，直接从 MPQ / 本地 UTF-8 路径流式解码 OGG / MP3 / FLAC / WAV。
- 提供 `BUS_MASTER` / `BUS_BGM` / `BUS_SFX` / `BUS_VOICE` / `BUS_AMBIENT` 5 轨独立音量、静音与低通滤波（LPF）。
- 支持 BGM 平滑淡入淡出交叉切换、自定义循环点、打击随机 Pitch 抖动与 3D 空间等功率声像衰减。

---

## 5. `SpatialEngineClient` 与 `CrowdInstancingClient`：千怪同屏底座

### 5.1 C 层确定性空间网格与零 Handle 弹幕（M2-01）
- **联机绝对同步红线**：
  - 所有改变游戏逻辑状态的范围检索与弹幕碰撞必须走同步接口（`query_circle_sync` / `query_rect_sync` / `query_cone_sync` / `step_projectiles`），严格按 **HandleID 升序** 确定性输出；
  - 鼠标悬停、UI 高亮、本地镜头筛选等非同步读取必须走 **`local_readonly`** 接口（`query_local_readonly` / `pick_nearest_local`），严禁污染任何同步状态或校验和。
- 支持持久化 `memoryview` 零拷贝访问与 Cython `PyCapsule` 直调，1000 单位 + 500 弹幕全 C 步进较纯脚本提速超 10 倍。

### 5.2 D3D9Ex SM 3.0 硬件实例化与千怪 VAT（M2-03 / M2-04）
- `CrowdInstancingClient` 自动探测 SM 3.0 `A32B32G32R32F` 顶点纹理（VTF）：
  - **Tier A（VAT 硬件实例化）**：500 弹幕 + 1000 集群小怪仅需 **2 次 DrawCall**；
  - **Tier B（老卡自动降级）**：64 帧均匀量化共享骨骼常量表，≤16 桶平稳回退。
- **原生场景接管红线**：未闭合阴影与拾取消费者前，严禁开启原生场景短路标志。

---

## 6. 联机异步 Diff 诊断仪与 15679 实时热重载

- **Studio 15679 端口热重载与画质调参**：在 `project.toml` 启用 `hot_reload_port = 15679`，即可在 Studio 实时修改后处理参数、观测 VA / DrawCall / 帧时仪表盘并触发脚本热重载（`on_hot_reload()`）。
- **联机异步 Diff 诊断仪（M3-03）**：
  - 运行时通过 `SyncDiagClient` 在 256 帧环形缓冲区记录每帧 `rng_seed`、`rng_hash64`、同步事件、空间校验和与 `combined_hash64`；
  - 一旦发生分叉，导出主机/客机 JSON 快照并载入 Studio **联机异步 Diff 诊断仪（`QtDesyncDiffDialog`）**，秒级定位首个分叉 Tick 与精确根因（本地随机流偏离 / 本地事件分叉 / 空间网格分叉 / 游戏校验和分叉）。

---

## 7. 中文三端存根自动生成（`.pyi` / `---@meta` / `.j`）

使用 `sdk_stub_enhancer.py` 可基于最新 `abi_manifest.json` 一键生成全中文分组的 Python / Lua / JASS 智能提示包，并在 `PYWAR3MACKER` 仓库根目录通过 `--check` 校验严格字节级零漂移：

```bash
python -m war3py_studio.core.sdk_stub_enhancer \
  --manifest tools/runtime_sdk/abi_manifest.json \
  --out-dir tools/runtime_sdk/stubs_zh \
  --check
```
