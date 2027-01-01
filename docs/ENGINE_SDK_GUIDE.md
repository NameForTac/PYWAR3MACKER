# 地图开发与常用接口指南

这本指南写给真正要做图的作者，**按“你想实现什么功能”分成 8 个章节**。你不需要记底层引擎结构，需要什么功能直接翻对应章节抄代码即可。

> - 新手第一次跑工程：[5 分钟快速上手](QUICKSTART_5MIN.md)
> - 查全部底层 C / Lua / JASS 原始函数：[底层引擎函数速查表](reference/C_API_REFERENCE.md)
> - 地形贴图与地标美术制作：[地形与美术制作指南](WAR3_TERRAIN_CRAFT_GUIDE.md)

### 目录
1. [界面、血条与飘字](#1-界面血条与飘字)
2. [特效、光影与打击感](#2-特效光影与打击感)
3. [自定义 Shader 与渲染管线](#3-自定义-shader-与渲染管线)
4. [背景音乐与 3D 音效](#4-背景音乐与-3d-音效)
5. [战斗、技能、状态控制与流畅动画](#5-战斗技能状态控制与流畅动画)
6. [千怪同屏优化与防穿墙弹道](#6-千怪同屏优化与防穿墙弹道)
7. [多人联机同步、双平台兼容与掉线排查](#7-多人联机同步双平台兼容与掉线排查)
8. [联网 HTTPS（云存档 / 排行榜 / 断网不丢单结算）](#8-联网-https云存档--排行榜--断网不丢单结算)

---

## 1. 界面、血条与飘字

### 1.1 加载 UI 设计器画好的界面（`w3ui`）
在小助手的「🎨 UI 设计器」里拖好界面并保存到 `src/ui_layouts/*.ui.json`，局内只需几行就能加载，并且**开发时改完布局会自动热刷新，不用重启魔兽**：

```python
from ui import load_all_ui_layouts

ui_suite = load_all_ui_layouts(auto_watch=True)
ui_suite.show("hud_top")

# 绑定按钮点击事件 & 刷新界面文字/进度条
ui_suite.on("shop:buy:sword", lambda event_id, payload: buy_sword(payload))
ui_suite.set_data("hud_top", hp_ratio=0.85, gold=1280, boss_name="霜狱领主")
```

图片原生支持 `PNG / JPG / WebP / GIF / TGA / DDS`，打包时配合 **Zstd** 压缩显著减小体积。

### 1.2 地表技能预警、头顶护盾血条与战斗飘字（`ModernFxClient`）
```python
from utils.modern_fx_client import ModernFxClient

fx = ModernFxClient(offline=False)  # 魔兽内走硬件加速，桌面测试自动离线模拟

# 地表红色圆形预警圈（shape: 1圆 / 2扇形 / 3矩形 / 4圆环 / 5箭头）
fx.add_decal(id=1, shape=1, x=0.0, y=0.0, radius=256.0, duration=2.5,
             inner_color=0xFF66CCFF, outer_color=0x883399FF)

# 暴击飘字 & 带白色护盾条的头顶血条
fx.add_floating_text(id=1, x=0.0, y=0.0, z=90.0, value=999.0, style=1,
                     color=0xFFFFDD44, lifetime=1.2)
fx.set_unit_bar(unit=1001, hp=80.0, max_hp=100.0, shield_white=25.0, mp=60.0, max_mp=100.0)
fx.set_render_param("bloom_intensity", 0.75)  # 仅作用于 3D 世界，不会把 UI 弄模糊
```

---

## 2. 特效、光影与打击感

### 2.1 粒子、3D 刀光、闪电链与 `.mmrfx` 特效（`VfxSystemClient`）
```python
from utils.vfx_system_client import VfxSystemClient, make_beam_desc

vfx = VfxSystemClient(offline=False)
vfx.load_asset_file("assets/vfx/fireball_explosion.mmrfx", x=0.0, y=0.0, z=30.0)
vfx.spawn_beam(make_beam_desc((0.0, 0.0, 60.0), (400.0, 0.0, 60.0)))
```

### 2.2 景深、热浪、点光源与昼夜光雾（`AdvancedLightingClient`）
```python
from utils.advanced_lighting_client import AdvancedLightingClient, set_day_night

lighting = AdvancedLightingClient(offline=False)
set_day_night(enabled=True, time_of_day=18.5, fog_density=0.35)  # 黄昏氛围
lighting.add_heat_emitter(emitter_id=1, x=120.0, y=80.0, z=20.0, radius=180.0, strength=0.6)
```

### 2.3 镜头震动、大招慢放、透明护盾壳与屏幕冲击
通过 `sdk.mmr_render.RenderEngine.exec_json(...)` 可直接触发纯视觉特效（**只影响画面，绝不改游戏逻辑，联机零异步**）：
- **镜头冲击**：`camera_impulse`（受击/大招阻尼震屏）
- **视觉慢放**：`visual_time_dilation`（只放慢动画与特效，不拖慢逻辑帧）
- **闪屏/径向模糊/色差**：`post_pulse`
- **透明折射护盾壳**：`upsert_refract_shells`（六边形能量球、晶面护盾、光柱）
- **大量纯视觉弹幕/拖尾光球**：`spawn_gpu_movers`

---

## 3. 自定义 Shader 与渲染管线

> 提示：本章所有接口都只改画面、不改游戏逻辑，联机 100% 安全，玩家端按显卡性能开关也不会掉线。

### 3.1 直接用自带的 6 种材质（不用写 HLSL）
项目同步 SDK 后，直接从 `sdk.mmr_render` 引入即可创建 3D 物件、换材质、挂到 War3 单位身上：

| 自带着色器名 | 用来做什么 | 常用参数名 |
| :--- | :--- | :--- |
| `MMR/Lit` | 标准金属/粗糙/清漆 PBR 写实材质 | `_BaseColor`, `_Metallic`, `_Roughness`, `_Clearcoat`, `_BaseMap`, `_BumpMap` |
| `MMR/SimpleLit` | 轻量光照材质（小怪多时更省显卡） | `_BaseColor`, `_Smoothness`, `_SpecColor`, `_BaseMap` |
| `MMR/ToonLit` | 二次元 / 国风三渲二卡通材质 | `_BaseColor`, `_ShadeColor`, `_RimColor`, `_ToonStep`, `_RimPower` |
| `MMR/Unlit` | 不受光照影响的自发光法阵 / 特效 | `_BaseColor`, `_EmissionColor`, `_BaseMap` |
| `MMR/Particles/Unlit` | 粒子公告板 | `_BaseColor`, `_EmissionColor`, `_BaseMap` |
| `MMR/Post/Blit` | 全屏滤镜 / 描边后处理 | `_TintColor`, `_EdgeStrength`, `_Intensity` |

```python
from sdk.mmr_render import BatchBuilder, GameObject, Material, Mesh, RenderEngine, Shader

if RenderEngine.is_ready():
    mat = Material(Shader.builtin("MMR/ToonLit"))
    mat.set_color("_BaseColor", 0.9, 0.85, 1.0, 1.0)
    mat.set_color("_RimColor", 0.4, 0.8, 1.0, 1.0)

    go = GameObject("HeroShield")
    go.set_mesh(Mesh.primitive("Sphere"))   # 支持 Sphere/Cube/Plane/Cylinder/Cone/Torus 或 Mesh.load_glb(...)
    go.set_material(mat)
    go.bind_war3_unit(war3_unit_handle)     # 自动跟随单位移动
    BatchBuilder().transform_pos(go, 0.0, 0.0, 80.0).flush()
```

### 3.2 自己写一个自定义 HLSL 着色器并编译成 `.mmrs`
把材质参数写在 `cbuffer MMR_MaterialCB : register(b4)`，贴图从 `register(t8)` 开始写，引擎会自动识别全部变量名供 Python 按名字赋值。支持 3 种写法：

- **写表面材质（最简单）**：文件头加 `// @mmr_surface lighting=pbr`（或 `lighting=toon`），只填颜色、粗糙度、自发光，光照阴影引擎自动算：
  ```hlsl
  // @mmr_surface lighting=pbr
  cbuffer MMR_MaterialCB : register(b4) { float4 _BaseColor; float _Metallic; float _Roughness; float2 _Pad; };
  Texture2D _BaseMap : register(t8);

  void MmrSurface(MmrSurfaceInput IN, inout MmrSurfaceData OUT) {
      float4 tex = _BaseMap.Sample(sampler_LinearWrap, IN.uv);
      OUT.albedo = tex.rgb * _BaseColor.rgb;
      OUT.metallic = saturate(_Metallic);
      OUT.roughness = saturate(_Roughness);
      OUT.alpha = tex.a * _BaseColor.a;
  }
  ```
- **写全屏滤镜 / 描边后处理**：加上 `#include "MMR/Core.hlsl"` 就能直接采样当前画面 `_CameraColorTexture` 和深度 `_CameraDepthTexture`：
  ```hlsl
  // @mmr_vs VSMain
  // @mmr_ps PSMain
  #include "MMR/Core.hlsl"
  cbuffer MMR_MaterialCB : register(b4) { float4 _TintColor; float _EdgeStrength; float3 _Pad; };
  struct V { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
  V VSMain(uint id : SV_VertexID) { V v; v.uv = float2((id<<1)&2, id&2); v.pos = float4(v.uv*float2(2,-2)+float2(-1,1), 0, 1); return v; }
  float4 PSMain(V v) : SV_Target {
      float4 c = _CameraColorTexture.SampleLevel(sampler_LinearClamp, v.uv, 0);
      float d = _CameraDepthTexture.SampleLevel(sampler_PointClamp, v.uv, 0).r;
      float edge = saturate(64.0 * (abs(ddx(d)) + abs(ddy(d))));
      return float4(c.rgb * _TintColor.rgb * (1.0 - saturate(_EdgeStrength) * edge), c.a);
  }
  ```

**离线编译成 `.mmrs`（发布地图必须离线编译，进图秒开零卡顿）**：
- 在小助手「动作与特效工作台 → Shader 编辑器」点「⚡ 离线编译为 .mmrs」，或运行命令：
  ```powershell
  tools\runtime_sdk\bin\mmr_shader_cook.exe --cook assets\shaders\edge_post.hlsl assets\shaders\edge_post.mmrs --force
  ```

### 3.3 把自定义效果插入渲染管线（`RenderFeature` + 离屏 `Camera`）
你可以把自定义 Shader 插入渲染画面的 **5 个时机**：
`INJECT_BEFORE_OPAQUES`（不透明前）→ `INJECT_AFTER_OPAQUES`（不透明后）→ `INJECT_BEFORE_TRANSPARENTS`（半透明前）→ `INJECT_BEFORE_POST_PROCESS`（全局后处理前）→ `INJECT_AFTER_POST_PROCESS`（后处理后、UI 前）。

支持两种模式：`FEATURE_FULLSCREEN_BLIT`（全屏后处理滤镜）和 `FEATURE_DRAW_OBJECTS`（按 `layer_mask` 重绘指定图层物体，例如遮挡 X 光透视或角色描边）：

```python
from pathlib import Path
from sdk.mmr_render import (
    Camera, CameraDesc, FEATURE_FULLSCREEN_BLIT, FeatureDesc,
    INJECT_BEFORE_POST_PROCESS, Material, RT_RGBA8, RenderFeature, RenderTexture, Shader,
)

# 1. 挂载一个自定义全屏描边后处理
post_shader = Shader.from_mmrs("EdgePost", Path("assets/shaders/edge_post.mmrs").read_bytes())
post_mat = Material(post_shader)
post_mat.set_float("_EdgeStrength", 0.6)
edge_pass = RenderFeature("ComicEdge", FeatureDesc(
    injection=INJECT_BEFORE_POST_PROCESS, mode=FEATURE_FULLSCREEN_BLIT, material=post_mat,
))

# 2. 建一个离屏 3D 头像相机，直接拿到纹理 ID 贴到 w3ui 界面里
rt = RenderTexture(256, 256, color_format=RT_RGBA8, has_depth=True)
cam = Camera("PortraitCam")
cam.set_target_rt(rt)
cam.set_desc(CameraDesc(eye=(0, -220, 120), target=(0, 0, 90), culling_mask=1 << 5, render_every_n_frames=2))
imgui_tex_id = rt.ui_tex_id()
```

> 同一个材质给很多单位用、只想微调单个单位颜色时，用 `MaterialPropertyBlock` 覆盖参数，不要反复复制材质；退局记得调用 `.destroy()` 或 `scene.unload()` 释放资源。

---

## 4. 背景音乐与 3D 音效

`AudioClient` 直接播 `OGG / MP3 / FLAC / WAV`，自带 5 个独立音量分组（总音量 / BGM / 音效 / 语音 / 环境音）和淡入淡出：

```python
from utils.audio_client import get_audio_client

audio = get_audio_client()
audio.play_bgm("assets/sound/boss_theme.ogg", loop=True, fade_in_sec=1.5)
audio.play_3d("assets/sound/slash.wav", x=200.0, y=100.0, z=50.0)
audio.set_bus_volume(bus_id=1, volume=0.7)
```

---

## 5. 战斗、技能、状态控制与流畅动画

模板工程 `core/` 和 `combat/` 已经帮你写好了可复用的战斗、状态和动画框架，全部支持**在 64 位电脑上不开魔兽直接快速跑测试**：

### 5.1 开箱即用的战斗内核（`combat.c21_l2_combat_kernel` + `core.m25_engine_ports`）
如果你不想把技能、伤害、护盾、击退、暴击写得和 War3 底层强耦合，可以直接用模板自带的确定性战斗内核：
- 自带：9 步伤害结算（暴击伪随机、护甲魔抗、多层护盾按类型/过期时间扣减、反伤、吸血、击杀与 10 秒助攻记录）、强制位移/冲锋冲突裁决、150ms 按键预输入。
- 同一套战斗代码可无缝切换 3 种运行方式：
  - `HeadlessSimAdapter`：不开魔兽，在电脑上秒跑几千帧验证多人会不会异步；
  - `War3MmrAdapter`：独立 1.27a 下自动调用 `mmr_engine.dll` 加速；
  - `War3KkAdapter`：发到 KK 平台时自动切纯 JASS/DzAPI 合规模式，不加载任何外部 DLL。

```python
from core import HeadlessSimAdapter
from combat import L2CombatKernel, L2SkillSpec

sim = HeadlessSimAdapter()
kernel = L2CombatKernel(sim, seed=0x51A7C0DE)
hero = kernel.spawn_unit(entity_id=1, owner_slot=0, team=1, x=0.0, y=0.0, max_hp=1200.0, attack_damage=85.0)
kernel.register_skill(L2SkillSpec(skill_id=101, name="Q_Dash", cooldown_ms=4000, startup_ms=120))
```

### 5.2 不再卡死单位的状态控制（`combat.c12_state` & `combat.c02_buff`）
- **眩晕不再用 `PauseUnit`**（避免吞 Buff 计时和技能冷却），改为禁止移动 + 打断施法 + 解控技照常放行 + 末尾 150ms 预输入。
- **韧性减控**：`apply_tenacity_duration(state, duration_ms, tenacity)` 自动保底 300ms（击飞和压制不受韧性缩短）。
- **Buff 管理**：`get_buffs(unit)` 管理叠加、驱散和剩余时间，通过 `set_default_feedback_port(...)` 刷新图标。

### 5.3 10ms 动画状态机与顺滑走 A（`core.m23_animator`）
- 用 `create_hybrid_graph()`（平时交给原版动画，攻击/施法接管）或 `create_full_action_graph()` 驱动单位动作。
- 攻击后摇可取消阶段自动平滑交还控制权，支持 40ms 打击顿帧冻结/恢复；单位回收到对象池时调用 `animator_manager.reset_for_pool(target)` 一键清干净，防止复用残影。

---

## 6. 千怪同屏优化与防穿墙弹道

大量小怪或弹幕时，用 `SpatialEngineClient`（C 层空间网格与防穿墙连续碰撞）+ `CrowdInstancingClient`（大批同模型怪硬件合批渲染），性能比纯脚本高一个数量级：

```python
from utils.spatial_engine_client import SpatialEngineClient

spatial = SpatialEngineClient(offline=False)
spatial.upsert_unit(unit_id=1001, x=120.0, y=0.0, radius=32.0, team=2)

# ✅ 联机逻辑（伤害、找目标）：必须用 *_sync，所有玩家结果 100% 一致
targets = spatial.query_circle_sync(x=100.0, y=0.0, radius=200.0)

# ✅ 鼠标悬停、UI 高亮、本地提示：必须用 local_readonly，绝不污染同步状态
hovered = spatial.query_local_readonly(x=120.0, y=0.0, radius=64.0)
```

> **防掉线提醒**：绝对不要把 `local_readonly` 的结果拿去做扣血、刷怪等联机逻辑；也不要把只有本地才触发的点击直接改成同步状态。

---

## 7. 多人联机同步、双平台兼容与掉线排查

### 7.1 同步消息通道（`core.m07_sync`）
把玩家本地的 UI 点击、自定义按键发给全场所有玩家时，直接用 `sync`，它会自动根据发布平台选择传输方式（独立 1.27a 走高速原生二进制通道，KK 平台自动走合规的 `DzSyncDataImmediately`，单包上限 976 字节）：

```python
from core import sync

sync.on("buy_item", lambda player_slot, payload: handle_buy(player_slot, payload))
sync.send("buy_item", "sword_01")  # 本地发消息，所有玩家同步触发上面的回调
```

### 7.2 联机异步（掉线）排查与 15679 实时热重载
- **异步排查（`SyncDiagClient`）**：每帧自动记录随机流和校验和，并支持 50 帧多端信标比对。一旦测试联机出现分叉，导出两端的诊断 JSON 丢进小助手「联机异步 Diff 诊断仪」，直接告诉你第几帧、因为什么原因分叉。
- **15679 实时热重载**：在 `project.toml` 打开 `hot_reload_port = 15679`，局内按 `Ctrl+Shift+R` 即可秒级重载改动过的 Python 模块并触发 `on_hot_reload()`，改出语法错误自动回滚。

---

## 8. 联网 HTTPS（云存档 / 排行榜 / 断网不丢单结算）

内置的 `utils.http_client` 在后台线程里发 HTTPS 请求，**完全不会卡顿游戏画面**，并且自带两层用法：
- **`HttpClient`**：适合普通拉取配置、查排行榜、实时接口请求；
- **`DurableOutbox`（持久化发件箱）**：适合**战局结算、充值/发奖、重要云存档写入**——就算玩家断网、服务器临时报错或直接强退魔兽，数据也会安全留在本地队列，下次重登自动用新 Token 补发，不丢单。

---

### 8.1 上手前必读的 4 条规则

1. **必须先配域名白名单**：`allowed_hosts` 为空时会拒绝全部请求。支持精确域名（`api.example.org`）和通配子域名（`*.example.org` 只匹配 `a.example.org` / `a.b.example.org`，不匹配裸域名 `example.org`）。
2. **默认只允许 `https://`**：生产环境强制 HTTPS 证书校验；只有本机联调时才可通过 `MmrHttpConfig(security_flags=MMR_HTTP_SEC_ALLOW_HTTP_LOCALHOST)` 放开 `http://localhost` / `127.0.0.1` / `::1`。
3. **主循环每帧调一次 `pump()`**：结果在后台完成后，靠主循环调用 `http.pump()`（使用发件箱时直接调 `outbox.pump()`）派发回调；回调里只做轻量处理，不要写耗时代码。
4. **多人联机防掉线铁律**：
   - **开局拉取云端数据（GET）**：严禁在 `on_done` 回调里直接加血、发装备或改随机流！应由指定玩家拉取成功后，通过 `sync.send_bytes(...)` 广播给所有人，**所有客户端收到同一份同步广播并校验后再一起生效**；
   - **写操作防重复（POST / PUT）**：结算或发奖务必传固定的 `idempotency_key`（如本局唯一 ID），后端按 `Idempotency-Key` 去重，避免网络重试导致重复发奖。

---

### 8.2 普通请求 + 退局保底发送（`HttpClient`）

```python
from utils.http_client import (
    HttpClient,
    HttpResponse,
    MMR_HTTP_FLAG_RETRY_UNSAFE,
    MmrHttpConfig,
)

# 1. 初始化并设置域名白名单与登录令牌
http = HttpClient(
    config=MmrHttpConfig(
        default_timeout_ms=8000,   # 单次超时 8 秒（默认 10 秒）
        max_retries=2,             # 瞬态网络错自动重试 2 次
        rate_limit_rps_x100=500,   # 限流 5.0 次/秒（默认 10.0 次/秒）
        rate_limit_burst=10,       # 突发上限 10 次
    ),
    allowed_hosts=["api.example.org", "*.cdn.example.org"],
)
http.set_bearer_token("player_session_token")  # 走 Authorization: Bearer，绝不要把令牌拼在 URL 里
http.set_api_key("map_public_key")             # 如后端需要 X-API-Key（可自定义头名）
http.set_default_headers({"X-Map-Version": "3.0.0"})

# 2. 开局异步 GET 拉取云端数据 -> 成功后走同步通道广播
def on_profile(resp: HttpResponse) -> None:
    if resp.ok:
        # sync.send_bytes("cloud_profile", resp.body)
        print("拉取成功:", resp.json())
    else:
        print(f"拉取失败: status={resp.http_status}, err={resp.err_code}")

req_id = http.get("https://api.example.org/v1/profile", on_done=on_profile)
# 不需要结果时可随时中止：http.cancel(req_id)

# 3. 关键请求可加 critical=True，退局前调 flush() 保底发完（最多等 0~5000ms，默认 1500ms）
http.post(
    "https://api.example.org/v1/matches/settle",
    json_body={"match_id": "m-001", "winner": 1},
    idempotency_key="m-001",
    flags=MMR_HTTP_FLAG_RETRY_UNSAFE,  # 允许 POST 重试时必须传非空 idempotency_key
    critical=True,
    on_done=lambda r: print("结算回报:", r.ok, r.http_status),
)

# 4. 每帧轮询结果；退局前先 flush 等关键请求发完，再 reset_match 清理
def on_frame() -> None:
    http.pump(max_events=16)

def on_match_end() -> None:
    http.flush(1500)
    http.pump()
    http.reset_match()
```

---

### 8.3 断网 / 强退不丢单：持久化发件箱（`DurableOutbox`）

对于**绝不能丢的战局结算或存档写入**，推荐使用 `DurableOutbox`：
- **落盘即安全**：调用 `enqueue()` 时会以原子文件写入到本地队列文件（如 `saver/http_outbox.json`），自动分配并永久沿用同一个 `Idempotency-Key`；
- **绝不把令牌明文存硬盘**：落盘前会自动剥离 `Authorization`、`X-API-Key`、`Cookie`、`Proxy-Authorization` 等凭据头；玩家下次进游戏重新登录后调用 `http.set_bearer_token(新Token)`，发件箱会自动用新令牌补发上次没发出去的记录；
- **自动指数退避重试**：遇到断网、超时、`401 / 408 / 429 / 5xx` 按 `1s → 2s → 4s …（上限 30s）` 自动重试；收到 `2xx` 清除记录，收到 `409`（后端幂等已受理）不计入失败，其他 `4xx` 或达到 `max_attempts`（默认 6 次）移出队列并计入 `dead_letter_count`。

```python
from utils.http_client import DurableOutbox, HttpClient

http = HttpClient(allowed_hosts=["api.example.org"])
http.set_bearer_token("fresh_session_token")  # 务必先配好最新登录令牌，再开始 pump

outbox = DurableOutbox(http, "saver/http_outbox.json", max_entries=64)

# 提交一条防丢结算记录（返回持久化 idempotency_key；输入非法或队列满返回 None）
key = outbox.enqueue(
    "POST",
    "https://api.example.org/v1/matches/settle",
    json_body={"match_id": "m-001", "score": 9800},
    idempotency_key="m-001",
    on_delivered=lambda k, resp: print("结算送达:", k, resp.ok, resp.http_status),
)

# 主循环每帧只需调 outbox.pump()（内部会自动调用 http.pump() 并驱动补发）
outbox.pump()

# 退局前保底冲刷，返回仍未送达的条数（未送达的留在磁盘，下次开局继续发）
left = outbox.flush(1500)
```

> **安全提醒**：`DurableOutbox` 里的正文只做 Base64 编码存储（不是加密），所以**不要把密码、密钥或私有令牌塞进 URL、JSON 正文或 `idempotency_key` 里**，凭据一律交给 `set_bearer_token` / `set_api_key`。

---

### 8.4 常用错误码与 64 位离线单测

| 返回值 / `err_code` | 常见原因与排查 |
| :---: | :--- |
| `0` | 成功 |
| `-1` | 参数非法（URL 格式错、同时传了 `body` 和 `json_body`、或 `POST/PATCH` 开重试却没传 `idempotency_key`） |
| `-2` | 协议被拒（不是 `https://`，且未显式允许本机 `http://localhost`） |
| `-3` | 域名不在 `allowed_hosts` 白名单里（注意 `*.example.org` 不包含裸域名 `example.org`） |
| `-4` | 请求头名或值含非法字符（换行/控制字符）或空的 `Idempotency-Key` |
| `-5` | 触发限流，稍后重试或调大 `rate_limit_rps_x100` / `rate_limit_burst` |
| `-6` | 队列满，检查主循环有没有每帧调用 `pump()` |
| `-7` / `-13` | 请求体超上限（默认 512 KiB） / 响应体超上限被截断（默认 1 MiB，`resp.truncated=True`） |
| `-8` | 客户端已 `shutdown()`，或离线模式未配置 `set_mock_handler` |
| `-9` / `-10` / `-11` | 超时 / 网络或 DNS 异常 / TLS 证书校验失败（可结合 `resp.win32_error` 排查） |
| `-12` | 请求已被 `cancel()` 或 `reset_match()` 取消 |

在 64 位桌面端不连真服务器直接测试完整流程：

```python
from utils.http_client import HttpClient

client = HttpClient(offline=True, allowed_hosts=["api.example.org"])
client.set_mock_handler(lambda method, url, headers, body: (200, {"Content-Type": "application/json"}, '{"ok":true}'))
got = []
client.get("https://api.example.org/v1/ping", on_done=lambda r: got.append(r.json()))
client.pump()
assert got == [{"ok": True}]
```

---

## 附：存根与底层接口速查表同步命令

当你升级了引擎 SDK，运行下面这条命令即可一键更新 VSCode 中文代码补全提示和底层接口速查表：

```powershell
python -m war3py_studio.core.sdk_stub_enhancer `
  --manifest tools/runtime_sdk/abi_manifest.json `
  --out-dir tools/runtime_sdk/stubs_zh `
  --doc-out docs/reference/C_API_REFERENCE.md
```
