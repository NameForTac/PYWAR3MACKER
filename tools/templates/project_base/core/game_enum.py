from dataclasses import dataclass
from enum import IntFlag


# region GameEvent
@dataclass(frozen=True)
class GameEvent:
    """游戏事件"""
    EVENT_GAME_VICTORY                = 0
    """游戏事件 游戏胜利"""
    EVENT_GAME_END_LEVEL              = 1
    """游戏事件 游戏本关结束"""
    EVENT_GAME_VARIABLE_LIMIT         = 2
    """游戏事件 游戏变量变更"""
    EVENT_GAME_STATE_LIMIT            = 3
    """游戏事件 游戏状态变更"""
    EVENT_GAME_TIMER_EXPIRED          = 4
    """游戏事件 游戏超时"""
    EVENT_GAME_ENTER_REGION           = 5
    """游戏事件 进入区域"""
    EVENT_GAME_LEAVE_REGION           = 6
    """游戏事件 离开区域"""
    EVENT_GAME_TRACKABLE_HIT          = 7
    """游戏事件 鼠标点击可追踪物"""
    EVENT_GAME_TRACKABLE_TRACK        = 8
    """游戏事件 鼠标移动到可追踪物"""
    EVENT_GAME_SHOW_SKILL             = 9
    """游戏事件 显示技能"""
    EVENT_GAME_BUILD_SUBMENU          = 10
    """游戏事件 创建子菜单"""
    EVENT_GAME_LOADED                 = 256
    """游戏事件 游戏加装完毕"""
    EVENT_GAME_TOURNAMENT_FINISH_SOON = 257
    """游戏事件 比赛即将完成"""
    EVENT_GAME_TOURNAMENT_FINISH_NOW  = 258
    """游戏事件 比赛完成"""
    EVENT_GAME_SAVE                   = 259
    """游戏事件 存档"""
# endregion

# region PlayerEvent
@dataclass(frozen=True)
class PlayerEvent:
    """玩家事件"""
    EVENT_PLAYER_STATE_LIMIT      = 11
    """玩家事件 玩家状态变更"""
    EVENT_PLAYER_ALLIANCE_CHANGED = 12
    """玩家事件 玩家联盟类型变更"""
    EVENT_PLAYER_DEFEAT           = 13
    """玩家事件 玩家失败"""
    EVENT_PLAYER_VICTORY          = 14
    """玩家事件 玩家胜利"""
    EVENT_PLAYER_LEAVE            = 15
    """玩家事件 玩家离开游戏"""
    EVENT_PLAYER_CHAT             = 16
    """玩家事件 玩家聊天"""
    EVENT_PLAYER_END_CINEMATIC    = 17
    """玩家事件 玩家按下 ESC键"""
    EVENT_PLAYER_ARROW_LEFT_DOWN  = 261
    """玩家事件 按下 左方向键"""
    EVENT_PLAYER_ARROW_LEFT_UP    = 262
    """玩家事件 松开 左方向键"""
    EVENT_PLAYER_ARROW_RIGHT_DOWN = 263
    """玩家事件 按下 右方向键"""
    EVENT_PLAYER_ARROW_RIGHT_UP   = 264
    """玩家事件 松开 右方向键"""
    EVENT_PLAYER_ARROW_DOWN_DOWN  = 265
    """玩家事件 按下 上方向键"""
    EVENT_PLAYER_ARROW_DOWN_UP    = 266
    """玩家事件 松开 上方向键"""
    EVENT_PLAYER_ARROW_UP_DOWN    = 267
    """玩家事件 按下 下方向键"""
    EVENT_PLAYER_ARROW_UP_UP      = 268
    """玩家事件 松开 下方向键"""
# endregion

# region PlayerUnitEvent
@dataclass(frozen=True)
class PlayerUnitEvent:
    """玩家单位事件"""
    EVENT_PLAYER_UNIT_ATTACKED            = 18
    """玩家单位事件 单位被攻击"""
    EVENT_PLAYER_UNIT_RESCUED             = 19
    """玩家单位事件 单位被营救"""
    EVENT_PLAYER_UNIT_DEATH               = 20
    """玩家单位事件 单位死亡"""
    EVENT_PLAYER_UNIT_DECAY               = 21
    """玩家单位事件 单位(尸体)开始腐烂"""
    EVENT_PLAYER_UNIT_DETECTED            = 22
    """玩家单位事件 单位可侦测（可被反隐看到）"""
    EVENT_PLAYER_UNIT_HIDDEN              = 23
    """玩家单位事件 单位被隐藏"""
    EVENT_PLAYER_UNIT_SELECTED            = 24
    """玩家单位事件 选择单位"""
    EVENT_PLAYER_UNIT_DESELECTED          = 25
    """玩家单位事件 取消选择单位"""
    EVENT_PLAYER_UNIT_CONSTRUCT_START     = 26
    """玩家单位事件 开始建造"""
    EVENT_PLAYER_UNIT_CONSTRUCT_CANCEL    = 27
    """玩家单位事件 取消建造"""
    EVENT_PLAYER_UNIT_CONSTRUCT_FINISH    = 28
    """玩家单位事件 建造完成"""
    EVENT_PLAYER_UNIT_UPGRADE_START       = 29
    """玩家单位事件 开始研究科技"""
    EVENT_PLAYER_UNIT_UPGRADE_CANCEL      = 30
    """玩家单位事件 取消研究科技"""
    EVENT_PLAYER_UNIT_UPGRADE_FINISH      = 31
    """玩家单位事件 完成科技研究"""
    EVENT_PLAYER_UNIT_TRAIN_START         = 32
    """玩家单位事件 开始训练单位"""
    EVENT_PLAYER_UNIT_TRAIN_CANCEL        = 33
    """玩家单位事件 取消训练单位"""
    EVENT_PLAYER_UNIT_TRAIN_FINISH        = 34
    """玩家单位事件 完成训练单位"""
    EVENT_PLAYER_UNIT_RESEARCH_START      = 35
    """玩家单位事件 开始研究科技"""
    EVENT_PLAYER_UNIT_RESEARCH_CANCEL     = 36
    """玩家单位事件 取消研究科技"""
    EVENT_PLAYER_UNIT_RESEARCH_FINISH     = 37
    """玩家单位事件 完成研究科技"""
    EVENT_PLAYER_UNIT_ISSUED_ORDER        = 38
    """玩家单位事件 发布命令(无目标)"""
    EVENT_PLAYER_UNIT_ISSUED_POINT_ORDER  = 39
    """玩家单位事件 发布命令(指定点)"""
    EVENT_PLAYER_UNIT_ISSUED_TARGET_ORDER = 40
    """玩家单位事件 发布命令(指定单位)"""
    EVENT_PLAYER_UNIT_ISSUED_UNIT_ORDER   = 40
    """玩家单位事件 发布命令(指定单位)"""
    EVENT_PLAYER_UNIT_SUMMON              = 47
    """玩家单位事件 召唤单位"""
    EVENT_PLAYER_UNIT_DROP_ITEM           = 48
    """玩家单位事件 物品掉落"""
    EVENT_PLAYER_UNIT_PICKUP_ITEM         = 49
    """玩家单位事件 拾取物品"""
    EVENT_PLAYER_UNIT_USE_ITEM            = 50
    """玩家单位事件 使用物品"""
    EVENT_PLAYER_UNIT_LOADED              = 51
    """玩家单位事件 单位被装载 (被飞艇、船、被缠绕的金矿等装载)"""
    EVENT_PLAYER_UNIT_DAMAGED             = 308
    """玩家单位事件 单位被伤害"""
    EVENT_PLAYER_UNIT_DAMAGING            = 315
    """玩家单位事件 单位造成伤害"""
    EVENT_PLAYER_UNIT_SELL                = 269
    """玩家单位事件 出售单位"""
    EVENT_PLAYER_UNIT_CHANGE_OWNER        = 270
    """玩家单位事件 变更所属"""
    EVENT_PLAYER_UNIT_SELL_ITEM           = 271
    """玩家单位事件 出售物品"""
    EVENT_PLAYER_UNIT_SPELL_CHANNEL       = 272
    """玩家单位事件 准备施放技能 (前摇开始)"""
    EVENT_PLAYER_UNIT_SPELL_CAST          = 273
    """玩家单位事件 开始施放技能(前摇结束)"""
    EVENT_PLAYER_UNIT_SPELL_EFFECT        = 274
    """玩家单位事件 发动技能效果(后摇开始)"""
    EVENT_PLAYER_UNIT_SPELL_FINISH        = 275
    """玩家单位事件 释放技能結束 (后摇结束)"""
    EVENT_PLAYER_UNIT_SPELL_ENDCAST       = 276
    """玩家单位事件 停止施放技能"""
    EVENT_PLAYER_UNIT_PAWN_ITEM           = 277
    """玩家单位事件 抵押(卖)物品"""
    EVENT_PLAYER_UNIT_STACK_ITEM          = 319
    """玩家单位事件 堆叠物品"""
# endregion

# region UnitEvent
@dataclass(frozen=True)
class UnitEvent:
    """单位事件"""
    EVENT_UNIT_DAMAGED             = 52
    """单位事件 单位受到伤害"""
    EVENT_UNIT_DEATH               = 53
    """单位事件 单位死亡"""
    EVENT_UNIT_DECAY               = 54
    """单位事件 单位(尸体)开始腐烂"""
    EVENT_UNIT_DETECTED            = 55
    """单位事件 单位可侦测（可被反隐看到）"""
    EVENT_UNIT_HIDDEN              = 56
    """单位事件 单位被隐藏"""
    EVENT_UNIT_SELECTED            = 57
    """单位事件 选择单位"""
    EVENT_UNIT_DESELECTED          = 58
    """单位事件 取消选择单位"""
    EVENT_UNIT_STATE_LIMIT         = 59
    """单位事件 单位状态变更"""
    EVENT_UNIT_ACQUIRED_TARGET     = 60
    """单位事件 单位获取到攻击目标(类似触发单位警戒攻击)"""
    EVENT_UNIT_TARGET_IN_RANGE     = 61
    """单位事件 目标在单位获取范围内(类似警戒范围)"""
    EVENT_UNIT_ATTACKED            = 62
    """单位事件 单位被攻击"""
    EVENT_UNIT_RESCUED             = 63
    """单位事件 单位被营救"""
    EVENT_UNIT_CONSTRUCT_CANCEL    = 64
    """单位事件 取消建造"""
    EVENT_UNIT_CONSTRUCT_FINISH    = 65
    """单位事件 完成建造"""
    EVENT_UNIT_UPGRADE_START       = 66
    """单位事件 开始研究科技"""
    EVENT_UNIT_UPGRADE_CANCEL      = 67
    """单位事件 取消研究科技"""
    EVENT_UNIT_UPGRADE_FINISH      = 68
    """单位事件 完成研究科技"""
    EVENT_UNIT_TRAIN_START         = 69
    """单位事件 开始训练单位"""
    EVENT_UNIT_TRAIN_CANCEL        = 70
    """单位事件 取消训练单位"""
    EVENT_UNIT_TRAIN_FINISH        = 71
    """单位事件 完成训练单位"""
    EVENT_UNIT_RESEARCH_START      = 72
    """单位事件 开始研究科技"""
    EVENT_UNIT_RESEARCH_CANCEL     = 73
    """单位事件 取消研究科技"""
    EVENT_UNIT_RESEARCH_FINISH     = 74
    """单位事件 完成研究科技"""
    EVENT_UNIT_ISSUED_ORDER        = 75
    """单位事件 发布命令(无目标)"""
    EVENT_UNIT_ISSUED_POINT_ORDER  = 76
    """单位事件 发布命令(指定点)"""
    EVENT_UNIT_ISSUED_TARGET_ORDER = 77
    """单位事件 发布命令(指定单位)"""
    EVENT_UNIT_HERO_LEVEL          = 78
    """单位事件 英雄升级"""
    EVENT_UNIT_HERO_SKILL          = 79
    """单位事件 英雄学习技能"""
    EVENT_UNIT_HERO_REVIVABLE      = 80
    """单位事件 英雄可复活/阵亡"""
    EVENT_UNIT_HERO_REVIVE_START   = 81
    """单位事件 英雄开始复活"""
    EVENT_UNIT_HERO_REVIVE_CANCEL  = 82
    """单位事件 英雄取消复活"""
    EVENT_UNIT_HERO_REVIVE_FINISH  = 83
    """单位事件 英雄完成复活"""
    EVENT_UNIT_SUMMON              = 84
    """单位事件 召唤单位"""
    EVENT_UNIT_DROP_ITEM           = 85
    """单位事件 掉落物品"""
    EVENT_UNIT_PICKUP_ITEM         = 86
    """单位事件 拾取物品"""
    EVENT_UNIT_USE_ITEM            = 87
    """单位事件 使用物品"""
    EVENT_UNIT_LOADED              = 88
    """单位事件 单位被装载 被飞艇、船、被缠绕的金矿等装载"""
    EVENT_UNIT_SELL                = 286
    """单位事件 出售单位"""
    EVENT_UNIT_CHANGE_OWNER        = 287
    """单位事件 单位所属变更"""
    EVENT_UNIT_SELL_ITEM           = 288
    """单位事件 出售物品"""
    EVENT_UNIT_SPELL_CHANNEL       = 289
    """单位事件 准备施放技能 (前摇开始)"""
    EVENT_UNIT_SPELL_CAST          = 290
    """单位事件 开始施放技能 (前摇结束)"""
    EVENT_UNIT_SPELL_EFFECT        = 291
    """单位事件 发动技能效果 (后摇开始)"""
    EVENT_UNIT_SPELL_FINISH        = 292
    """单位事件 发动技能结束 (后摇结束)"""
    EVENT_UNIT_SPELL_ENDCAST       = 293
    """单位事件 停止施放技能"""
    EVENT_UNIT_PAWN_ITEM           = 294
    """单位事件 抵押(卖)物品"""
    EVENT_UNIT_STACK_ITEM          = 318
    """单位事件 堆叠物品"""
# endregion

# region LimitOp
@dataclass(frozen=True)
class LimitOp:
    """变量事件"""
    LESS_THAN          = 0
    """小于"""
    LESS_THAN_OR_EQUAL = 1
    """小于 或 等于"""
    EQUAL              = 2
    """等于"""
    GREATER_THAN_OR_EQ = 3
    """大于 或 等于"""
    GREATER_THAN       = 4
    """大于"""
    NOT_EQUAL          = 5
    """不等于"""
# endregion

# region WidgetEvent
@dataclass(frozen=True)
class WidgetEvent:
    """Widget事件"""
    EVENT_WIDGET_DEATH = 89
    """微件/实体事件 单位/物品/可破坏物死亡"""
# endregion

# region DialogEvent
@dataclass(frozen=True)
class DialogEvent:
    """对话框事件"""
    EVENT_DIALOG_BUTTON_CLICK = 90
    """对话框事件 点击对话框按钮"""
    EVENT_DIALOG_CLICK        = 91
    """对话框事件 点击对话框"""
# endregion

# region AttackType
@dataclass(frozen=True)
class AttackType:
    """攻击类型"""
    ATTACK_TYPE_NORMAL = 0
    """攻击类型 法术"""
    ATTACK_TYPE_MELEE  = 1
    """攻击类型 普通"""
    ATTACK_TYPE_PIERCE = 2
    """攻击类型 穿刺"""
    ATTACK_TYPE_SIEGE  = 3
    """攻击类型 攻城"""
    ATTACK_TYPE_MAGIC  = 4
    """攻击类型 魔法"""
    ATTACK_TYPE_CHAOS  = 5
    """攻击类型 混乱"""
    ATTACK_TYPE_HERO   = 6
    """攻击类型 英雄"""
# endregion

# region DamageType
@dataclass(frozen=True)
class DamageType:
    """伤害类型"""
    DAMAGE_TYPE_UNKNOWN       = 0
    """伤害类型 未知"""
    DAMAGE_TYPE_NORMAL        = 4
    """伤害类型 普通"""
    DAMAGE_TYPE_ENHANCED      = 5
    """伤害类型 强化"""
    DAMAGE_TYPE_FIRE          = 8
    """伤害类型 火焰"""
    DAMAGE_TYPE_COLD          = 9
    """伤害类型 冰冻"""
    DAMAGE_TYPE_LIGHTNING     = 10
    """伤害类型 闪电"""
    DAMAGE_TYPE_POISON        = 11
    """伤害类型 毒药"""
    DAMAGE_TYPE_DISEASE       = 12
    """伤害类型 疾病"""
    DAMAGE_TYPE_DIVINE        = 13
    """伤害类型 神圣"""
    DAMAGE_TYPE_MAGIC         = 14
    """伤害类型 魔法"""
    DAMAGE_TYPE_SONIC         = 15
    """伤害类型 音速"""
    DAMAGE_TYPE_ACID          = 16
    """伤害类型 酸性"""
    DAMAGE_TYPE_FORCE         = 17
    """伤害类型 力量"""
    DAMAGE_TYPE_DEATH         = 18
    """伤害类型 死亡"""
    DAMAGE_TYPE_MIND          = 19
    """伤害类型 精神"""
    DAMAGE_TYPE_PLANT         = 20
    """伤害类型 植物"""
    DAMAGE_TYPE_DEFENSIVE     = 21
    """伤害类型 防御"""
    DAMAGE_TYPE_DEMOLITION    = 22
    """伤害类型 破坏"""
    DAMAGE_TYPE_SLOW_POISON   = 23
    """伤害类型 慢性毒药"""
    DAMAGE_TYPE_SPIRIT_LINK   = 24
    """伤害类型 灵魂锁链"""
    DAMAGE_TYPE_SHADOW_STRIKE = 25
    """伤害类型 暗影突袭"""
    DAMAGE_TYPE_UNIVERSAL     = 26
    """伤害类型 通用"""
# endregion

# region WeaponType
@dataclass(frozen=True)
class WeaponType:
    """武器类型"""
    WEAPON_TYPE_WHOKNOWS           = 0
    """武器声音 无"""
    WEAPON_TYPE_METAL_LIGHT_CHOP   = 1
    """武器声音 金属轻砍"""
    WEAPON_TYPE_METAL_MEDIUM_CHOP  = 2
    """武器声音 金属中砍"""
    WEAPON_TYPE_METAL_HEAVY_CHOP   = 3
    """武器声音 金属重砍"""
    WEAPON_TYPE_METAL_LIGHT_SLICE  = 4
    """武器声音 金属轻切"""
    WEAPON_TYPE_METAL_MEDIUM_SLICE = 5
    """武器声音 金属中切"""
    WEAPON_TYPE_METAL_HEAVY_SLICE  = 6
    """武器声音 金属重切"""
    WEAPON_TYPE_METAL_MEDIUM_BASH  = 7
    """武器声音 金属中击"""
    WEAPON_TYPE_METAL_HEAVY_BASH   = 8
    """武器声音 金属重击"""
    WEAPON_TYPE_METAL_MEDIUM_STAB  = 9
    """武器声音 金属中刺"""
    WEAPON_TYPE_METAL_HEAVY_STAB   = 10
    """武器声音 金属重刺"""
    WEAPON_TYPE_WOOD_LIGHT_SLICE   = 11
    """武器声音 木头轻切"""
    WEAPON_TYPE_WOOD_MEDIUM_SLICE  = 12
    """武器声音 木头中切"""
    WEAPON_TYPE_WOOD_HEAVY_SLICE   = 13
    """武器声音 木头重切"""
    WEAPON_TYPE_WOOD_LIGHT_BASH    = 14
    """武器声音 木头轻击"""
    WEAPON_TYPE_WOOD_MEDIUM_BASH   = 15
    """武器声音 木头中击"""
    WEAPON_TYPE_WOOD_HEAVY_BASH    = 16
    """武器声音 木头重击"""
    WEAPON_TYPE_WOOD_LIGHT_STAB    = 17
    """武器声音 木头轻刺"""
    WEAPON_TYPE_WOOD_MEDIUM_STAB   = 18
    """武器声音 木头中刺"""
    WEAPON_TYPE_CLAW_LIGHT_SLICE   = 19
    """武器声音 利爪轻切"""
    WEAPON_TYPE_CLAW_MEDIUM_SLICE  = 20
    """武器声音 利爪中切"""
    WEAPON_TYPE_CLAW_HEAVY_SLICE   = 21
    """武器声音 利爪重切"""
    WEAPON_TYPE_AXE_MEDIUM_CHOP    = 22
    """武器声音 斧头中砍"""
    WEAPON_TYPE_ROCK_HEAVY_BASH    = 23
    """武器声音 岩石重击"""
# endregion

# region PlayerColor
@dataclass(frozen=True)
class PlayerColor:
    """玩家颜色"""
    PLAYER_COLOR_RED        = 0
    """玩家颜色 红色 代码：|cFFFF0000|r RGB: 255 3 3"""
    PLAYER_COLOR_BLUE       = 1
    """玩家颜色 蓝色 代码：|cFF0064FF|r RGB: 0 66 255"""
    PLAYER_COLOR_CYAN       = 2
    """玩家颜色 青色 代码：|cFF1BE7BA|r RGB: 28 230 185"""
    PLAYER_COLOR_PURPLE     = 3
    """玩家颜色 紫色 代码：|cFF550081|r RGB: 84 0 129"""
    PLAYER_COLOR_YELLOW     = 4
    """玩家颜色 黄色 代码：|cFFFFFC00|r RGB: 255 252 0"""
    PLAYER_COLOR_ORANGE     = 5
    """玩家颜色 橙色 代码：|cFFFF8A0D|r RGB: 254 138 14"""
    PLAYER_COLOR_GREEN      = 6
    """玩家颜色 绿色 代码：|cFF21BF00|r RGB: 32 192 0"""
    PLAYER_COLOR_PINK       = 7
    """玩家颜色 粉色 代码：|cFFE45CAF|r RGB: 229 91 176"""
    PLAYER_COLOR_LIGHT_GRAY = 8
    """玩家颜色 深灰色 代码：|cFF949696|r RGB: 149 150 151"""
    PLAYER_COLOR_LIGHT_BLUE = 9
    """玩家颜色 深蓝色 代码：|cFF7EBFF1|r RGB: 126 191 241"""
    PLAYER_COLOR_AQUA       = 10
    """玩家颜色 浅绿色 代码：|cFF106247|r RGB: 16 98 70"""
    PLAYER_COLOR_BROWN      = 11
    """玩家颜色 棕色 代码：|cFF4F2B05|r RGB: 78 42 3"""
# endregion

# region Race
@dataclass(frozen=True)
class Race:
    """种族"""
    RACE_HUMAN    = 1
    """种族 人类"""
    RACE_ORC      = 2
    """种族 兽人"""
    RACE_UNDEAD   = 3
    """种族 天灾亡灵/不死"""
    RACE_NIGHTELF = 4
    """种族 暗夜精灵"""
    RACE_DEMON    = 5
    """种族 恶魔族"""
    RACE_OTHER    = 7
    """种族 其他"""
# endregion

# region PlayerGameResult
@dataclass(frozen=True)
class PlayerGameResult:
    """游戏结果"""
    PLAYER_GAME_RESULT_VICTORY = 0
    """玩家游戏结果 胜利"""
    PLAYER_GAME_RESULT_DEFEAT  = 1
    """玩家游戏结果 失败"""
    PLAYER_GAME_RESULT_TIE     = 2
    """玩家游戏结果 平局"""
    PLAYER_GAME_RESULT_NEUTRAL = 3
    """玩家游戏结果 不确定"""
# endregion

# region AllianceType
@dataclass(frozen=True)
class AllianceType:
    """联盟类型"""
    ALLIANCE_PASSIVE                 = 0
    """联盟类型 被动联盟(联盟不侵犯)"""
    ALLIANCE_HELP_REQUEST            = 1
    """联盟类型 救援请求"""
    ALLIANCE_HELP_RESPONSE           = 2
    """联盟类型 响应救援请求（救援回应）"""
    ALLIANCE_SHARED_XP               = 3
    """联盟类型 共享经验值"""
    ALLIANCE_SHARED_SPELLS           = 4
    """联盟类型 盟友魔法锁定"""
    ALLIANCE_SHARED_VISION           = 5
    """联盟类型 共享视野"""
    ALLIANCE_SHARED_CONTROL          = 6
    """联盟类型 共享单位（控制）"""
    ALLIANCE_SHARED_ADVANCED_CONTROL = 7
    """联盟类型 完全共享单位控制"""
    ALLIANCE_RESCUABLE               = 8
    """联盟类型 可营救"""
    ALLIANCE_SHARED_VISION_FORCED    = 9
    """联盟类型 强制共享视野"""
# endregion

# region Version
@dataclass(frozen=True)
class Version:
    """游戏版本"""
    VERSION_REIGN_OF_CHAOS = 0
    """游戏版本 混乱之治"""
    VERSION_FROZEN_THRONE  = 1
    """游戏版本 冰封王座"""
# endregion

# region PathingType
@dataclass(frozen=True)
class PathingType:
    """路径类型"""
    PATHING_TYPE_ANY                = 0
    """路径类型 任何"""
    PATHING_TYPE_WALKABILITY        = 1
    """路径类型 可通行地面"""
    PATHING_TYPE_FLYABILITY         = 2
    """路径类型 空中单位可通行"""
    PATHING_TYPE_BUILDABILITY       = 3
    """路径类型 可建造地面"""
    PATHING_TYPE_PEONHARVESTPATHING = 4
    """路径类型 任何采集工人可通行"""
    PATHING_TYPE_BLIGHTPATHING      = 5
    """路径类型 荒芜地表"""
    PATHING_TYPE_FLOATABILITY       = 6
    """路径类型 可通行海面"""
    PATHING_TYPE_AMPHIBIOUSPATHING  = 7
    """路径类型 两栖单位可通行"""
# endregion

# region RacepreFerence
class RacepreFerence(IntFlag):
    """预设种族"""
    RACE_PREF_HUMAN           = 1 << 0
    """预设玩家种族 人类"""
    RACE_PREF_ORC             = 1 << 1
    """预设玩家种族 兽人"""
    RACE_PREF_NIGHTELF        = 1 << 2
    """预设玩家种族 暗夜精灵"""
    RACE_PREF_UNDEAD          = 1 << 3
    """预设玩家种族 天灾亡灵/不死"""
    RACE_PREF_DEMON           = 1 << 4
    """预设玩家种族 恶魔"""
    RACE_PREF_RANDOM          = 1 << 5
    """预设玩家种族 随机"""
    RACE_PREF_USER_SELECTABLE = 1 << 7
    """预设玩家种族 用户可选择"""
# endregion

# region MapControl
@dataclass(frozen=True)
class MapControl:
    """玩家控制者类型"""
    MAP_CONTROL_USER      = 0
    """玩家控制者类型 用户 默认值在情节-玩家设置编辑，游戏初始化时会按房间的玩家使用情况(槽位是否有打开/无玩家，玩家是电脑还是用户)再次设置"""
    MAP_CONTROL_COMPUTER  = 1
    """玩家控制者类型 电脑 默认值在情节-玩家设置编辑，游戏初始化时会按房间的玩家使用情况(槽位是否有打开/无玩家，玩家是电脑还是用户)再次设置"""
    MAP_CONTROL_RESCUABLE = 2
    """玩家控制者类型 中立可营救 默认值写死，随版本12/24人自动变化，即在1.29或以上版本运行低版本编辑器制作的地图时，该值仍会自动适配"""
    MAP_CONTROL_NEUTRAL   = 3
    """玩家控制者类型 中立被动 默认值写死，随版本12/24人自动变化，即在1.29或以上版本运行低版本编辑器制作的地图时，该值仍会自动适配"""
    MAP_CONTROL_CREEP     = 4
    """玩家控制者类型 中立敌对 默认值写死，随版本12/24人自动变化，即在1.29或以上版本运行低版本编辑器制作的地图时，该值仍会自动适配"""
    MAP_CONTROL_NONE      = 5
    """玩家控制者类型 没有玩家 默认值在情节-玩家设置编辑，游戏初始化时会按房间的玩家使用情况(槽位是否有打开/无玩家，玩家是电脑还是用户)再次设置"""
# endregion

# region GameDifficulty
@dataclass(frozen=True)
class GameDifficulty:
    """游戏难度"""
    MAP_DIFFICULTY_EASY   = 0
    """游戏难度 简单"""
    MAP_DIFFICULTY_NORMAL = 1
    """游戏难度 普通"""
    MAP_DIFFICULTY_HARD   = 2
    """游戏难度 困难"""
    MAP_DIFFICULTY_INSANE = 3
    """游戏难度 疯狂"""
# endregion

# region MapFlag
class MapFlag(IntFlag):
    """地图参数"""
    MAP_FOG_HIDE_TERRAIN             = 1 << 0
    """地图参数 - 隐藏地形"""
    MAP_FOG_MAP_EXPLORED             = 1 << 1
    """地图参数 - 已探索地图/可见地形"""
    MAP_FOG_ALWAYS_VISIBLE           = 1 << 2
    """地图参数 - 始终可见"""
    MAP_USE_HANDICAPS                = 1 << 3
    """地图参数 - 使用生命障碍"""
    MAP_OBSERVERS                    = 1 << 4
    """地图参数 - 裁判/观战者"""
    MAP_OBSERVERS_ON_DEATH           = 1 << 5
    """地图参数 - 战败后成为观战者"""
    MAP_FIXED_COLORS                 = 1 << 7
    """地图参数 - 固定玩家颜色"""
    MAP_LOCK_RESOURCE_TRADING        = 1 << 8
    """地图参数 - 锁定交易资源（禁止交易）"""
    MAP_RESOURCE_TRADING_ALLIES_ONLY = 1 << 9
    """地图参数 - 限制盟友资源交易"""
    MAP_LOCK_ALLIANCE_CHANGES        = 1 << 10
    """地图参数 - 锁定联盟设置（禁止更改）"""
    MAP_ALLIANCE_CHANGES_HIDDEN      = 1 << 11
    """地图参数 - 隐藏联盟类型变更"""
    MAP_CHEATS                       = 1 << 12
    """地图参数 - 作弊码"""
    MAP_CHEATS_HIDDEN                = 1 << 13
    """地图参数 - 隐藏作弊码"""
    MAP_LOCK_SPEED                   = 1 << 14
    """地图参数 - 锁定游戏速度"""
    MAP_LOCK_RANDOM_SEED             = 1 << 15
    """地图参数 - 禁止随机游戏速度"""
    MAP_SHARED_ADVANCED_CONTROL      = 1 << 16
    """地图参数 - 共享高级控制"""
    MAP_RANDOM_HERO                  = 1 << 17
    """地图参数 - 使用随机英雄"""
    MAP_RANDOM_RACES                 = 1 << 18
    """地图参数 - 使用随机种族"""
    MAP_RELOADED                     = 1 << 19
    """地图参数 - 地图转换（加载新地图）"""
# endregion

# region GameSpeed
@dataclass(frozen=True)
class GameSpeed:
    """游戏速度"""
    MAP_SPEED_SLOWEST = 0
    """游戏速度 最慢速"""
    MAP_SPEED_SLOW    = 1
    """游戏速度 慢速"""
    MAP_SPEED_NORMAL  = 2
    """游戏速度 正常"""
    MAP_SPEED_FAST    = 3
    """游戏速度 快速"""
    MAP_SPEED_FASTEST = 4
    """游戏速度 最快速"""
# endregion

# region PlayerSlotState
@dataclass(frozen=True)
class PlayerSlotState:
    """玩家槽状态"""
    PLAYER_SLOT_STATE_EMPTY   = 0
    """玩家槽状态 没有玩家使用"""
    PLAYER_SLOT_STATE_PLAYING = 1
    """玩家槽状态 玩家正在游戏"""
    PLAYER_SLOT_STATE_LEFT    = 2
    """玩家槽状态 玩家已离开游戏"""
# endregion

# region VolumeGroup
@dataclass(frozen=True)
class VolumeGroup:
    """声音频道"""
    SOUND_VOLUMEGROUP_UNITMOVEMENT  = 0
    """声音频道 单位移动声音"""
    SOUND_VOLUMEGROUP_UNITSOUNDS    = 1
    """声音频道 单位回应声音"""
    SOUND_VOLUMEGROUP_COMBAT        = 2
    """声音频道 战斗声音"""
    SOUND_VOLUMEGROUP_SPELLS        = 3
    """声音频道 动画和法术声音"""
    SOUND_VOLUMEGROUP_UI            = 4
    """声音频道 用户界面(UI)声音"""
    SOUND_VOLUMEGROUP_MUSIC         = 5
    """声音频道 音乐"""
    SOUND_VOLUMEGROUP_AMBIENTSOUNDS = 6
    """声音频道 场景配音"""
    SOUND_VOLUMEGROUP_FIRE          = 7
    """声音频道 火焰声音"""
# endregion

# region PlayerState
@dataclass(frozen=True)
class PlayerState:
    """玩家属性"""
    PLAYER_STATE_RESOURCE_GOLD        = 1
    """玩家状态 - 现有黄金量"""
    PLAYER_STATE_RESOURCE_LUMBER      = 2
    """玩家状态 - 现有木材量"""
    PLAYER_STATE_RESOURCE_HERO_TOKENS = 3
    """玩家状态 - 剩余可用英雄数"""
    PLAYER_STATE_RESOURCE_FOOD_CAP    = 4
    """玩家状态 - 可用人口数(默认为人口建筑提供的数量)"""
    PLAYER_STATE_RESOURCE_FOOD_USED   = 5
    """玩家状态 - 已使用人口数"""
    PLAYER_STATE_FOOD_CAP_CEILING     = 6
    """玩家状态 - 最大人口上限(平衡常数或触发限制的最大数量)，默认为100"""
    PLAYER_STATE_GIVES_BOUNTY         = 7
    """玩家状态 - 给予奖励"""
    PLAYER_STATE_ALLIED_VICTORY       = 8
    """玩家状态 - 联盟胜利"""
    PLAYER_STATE_PLACED               = 9
    """玩家状态 - 放置"""
    PLAYER_STATE_OBSERVER_ON_DEATH    = 10
    """玩家状态 - 战败后成为观战者"""
    PLAYER_STATE_OBSERVER             = 11
    """玩家状态 - 裁判或观战者"""
    PLAYER_STATE_UNFOLLOWABLE         = 12
    """玩家状态 - 不可跟随"""
    PLAYER_STATE_GOLD_UPKEEP_RATE     = 13
    """玩家状态 - 黄金维修费率"""
    PLAYER_STATE_LUMBER_UPKEEP_RATE   = 14
    """玩家状态 - 木材维修费率"""
    PLAYER_STATE_GOLD_GATHERED        = 15
    """玩家状态 - 总金钱采集量"""
    PLAYER_STATE_LUMBER_GATHERED      = 16
    """玩家状态 - 总木材采集量"""
    PLAYER_STATE_NO_CREEP_SLEEP       = 25
    """玩家状态 - 中立敌对玩家单位睡眠"""
# endregion

# region UnitState
@dataclass(frozen=True)
class UnitState:
    """单位属性"""
    UNIT_STATE_LIFE     = 0
    """单位状态 单位当前生命值"""
    UNIT_STATE_MAX_LIFE = 1
    """单位状态 单位最大生命值"""
    UNIT_STATE_MANA     = 2
    """单位状态 单位当前法力值"""
    UNIT_STATE_MAX_MANA = 3
    """单位状态 单位最大法力值"""
# endregion

# region AiDifficulty
@dataclass(frozen=True)
class AiDifficulty:
    """AI难度"""
    AI_DIFFICULTY_NEWBIE = 0
    """AI难度 - 简单"""
    AI_DIFFICULTY_NORMAL = 1
    """AI难度 - 普通"""
    AI_DIFFICULTY_INSANE = 2
    """AI难度 - 困难"""
# endregion

# region PlayerScore
@dataclass(frozen=True)
class PlayerScore:
    """玩家得分"""
    PLAYER_SCORE_UNITS_TRAINED      = 0
    """玩家得分 - 训练单位数量 player score values"""
    PLAYER_SCORE_UNITS_KILLED       = 1
    """玩家得分 - 消灭单位数量"""
    PLAYER_SCORE_STRUCT_BUILT       = 2
    """玩家得分 - 已建造建筑数量"""
    PLAYER_SCORE_STRUCT_RAZED       = 3
    """玩家得分 - 被毁建筑数量"""
    PLAYER_SCORE_TECH_PERCENT       = 4
    """玩家得分 - 科技百分比"""
    PLAYER_SCORE_FOOD_MAXPROD       = 5
    """玩家得分 - 最大可用人口数量"""
    PLAYER_SCORE_FOOD_MAXUSED       = 6
    """玩家得分 - 最大使用人口数量"""
    PLAYER_SCORE_HEROES_KILLED      = 7
    """玩家得分 - 杀死英雄数量"""
    PLAYER_SCORE_ITEMS_GAINED       = 8
    """玩家得分 - 获得物品数量"""
    PLAYER_SCORE_MERCS_HIRED        = 9
    """玩家得分 - 购买雇佣兵数量"""
    PLAYER_SCORE_GOLD_MINED_TOTAL   = 10
    """玩家得分 - 采集到的黄金数量(全部)"""
    PLAYER_SCORE_GOLD_MINED_UPKEEP  = 11
    """玩家得分 - 采集到的黄金数量(维修费生效期间采集的)"""
    PLAYER_SCORE_GOLD_LOST_UPKEEP   = 12
    """玩家得分 - 由于维修费而损失的黄金数量"""
    PLAYER_SCORE_GOLD_LOST_TAX      = 13
    """玩家得分 - 由于纳税损失的黄金数量"""
    PLAYER_SCORE_GOLD_GIVEN         = 14
    """玩家得分 - 给予盟友的黄金数量"""
    PLAYER_SCORE_GOLD_RECEIVED      = 15
    """玩家得分 - 从盟友那收到的黄金数量"""
    PLAYER_SCORE_LUMBER_TOTAL       = 16
    """玩家得分 - 采集到的木材数量"""
    PLAYER_SCORE_LUMBER_LOST_UPKEEP = 17
    """玩家得分 - 由于维修费而损失的木材数量"""
    PLAYER_SCORE_LUMBER_LOST_TAX    = 18
    """玩家得分 - 由于纳税损失的木材数量"""
    PLAYER_SCORE_LUMBER_GIVEN       = 19
    """玩家得分 - 给予盟友的木材数量"""
    PLAYER_SCORE_LUMBER_RECEIVED    = 20
    """玩家得分 - 从盟友那收到的木材数量"""
    PLAYER_SCORE_UNIT_TOTAL         = 21
    """玩家得分 - 总的单位得分"""
    PLAYER_SCORE_HERO_TOTAL         = 22
    """玩家得分 - 总的英雄得分"""
    PLAYER_SCORE_RESOURCE_TOTAL     = 23
    """玩家得分 - 总的资源得分"""
    PLAYER_SCORE_TOTAL              = 24
    """玩家得分 - 总的整体得分"""
# endregion

# region UnitType
@dataclass(frozen=True)
class UnitType:
    """单位类型"""
    UNIT_TYPE_HERO            = 0
    """单位类型 英雄"""
    UNIT_TYPE_DEAD            = 1
    """单位类型 已死亡"""
    UNIT_TYPE_STRUCTURE       = 2
    """单位类型 建筑"""
    UNIT_TYPE_FLYING          = 3
    """单位类型 飞行单位"""
    UNIT_TYPE_GROUND          = 4
    """单位类型 地面单位"""
    UNIT_TYPE_ATTACKS_FLYING  = 5
    """单位类型 可以攻击飞行单位"""
    UNIT_TYPE_ATTACKS_GROUND  = 6
    """单位类型 可以攻击地面单位"""
    UNIT_TYPE_MELEE_ATTACKER  = 7
    """单位类型 近战攻击单位"""
    UNIT_TYPE_RANGED_ATTACKER = 8
    """单位类型 远程攻击单位"""
    UNIT_TYPE_GIANT           = 9
    """单位类型 泰坦"""
    UNIT_TYPE_SUMMONED        = 10
    """单位类型 召唤物"""
    UNIT_TYPE_STUNNED         = 11
    """单位类型 被击晕的"""
    UNIT_TYPE_PLAGUED         = 12
    """单位类型 受折磨的"""
    UNIT_TYPE_SNARED          = 13
    """单位类型 被诱捕(被网住)"""
    UNIT_TYPE_UNDEAD          = 14
    """单位类型 不死族"""
    UNIT_TYPE_MECHANICAL      = 15
    """单位类型 机械"""
    UNIT_TYPE_PEON            = 16
    """单位类型 工人"""
    UNIT_TYPE_SAPPER          = 17
    """单位类型 自爆工兵"""
    UNIT_TYPE_TOWNHALL        = 18
    """单位类型 城镇"""
    UNIT_TYPE_ANCIENT         = 19
    """单位类型 古树"""
    UNIT_TYPE_TAUREN          = 20
    """单位类型 牛头人"""
    UNIT_TYPE_POISONED        = 21
    """单位类型 已中毒"""
    UNIT_TYPE_POLYMORPHED     = 22
    """单位类型 被变形"""
    UNIT_TYPE_SLEEPING        = 23
    """单位类型 被催眠，夜晚睡觉也属于被催眠"""
    UNIT_TYPE_RESISTANT       = 24
    """单位类型 有抗性皮肤"""
    UNIT_TYPE_ETHEREAL        = 25
    """单位类型 处于虚无状态"""
    UNIT_TYPE_MAGIC_IMMUNE    = 26
    """单位类型 免疫魔法"""
# endregion

# region ItemType
@dataclass(frozen=True)
class ItemType:
    """物品分类"""
    ITEM_TYPE_PERMANENT     = 0
    """物品分类 永久"""
    ITEM_TYPE_CHARGED       = 1
    """物品分类 可充"""
    ITEM_TYPE_POWERUP       = 2
    """物品分类 力量提升"""
    ITEM_TYPE_ARTIFACT      = 3
    """物品分类 人造"""
    ITEM_TYPE_PURCHASABLE   = 4
    """物品分类 可购买"""
    ITEM_TYPE_CAMPAIGN      = 5
    """物品分类 战役"""
    ITEM_TYPE_MISCELLANEOUS = 6
    """物品分类 混杂(假)"""
    ITEM_TYPE_UNKNOWN       = 7
    """物品分类 未知"""
    ITEM_TYPE_ANY           = 8
    """物品分类 任何"""
# endregion

# region CameraField
@dataclass(frozen=True)
class CameraField:
    """镜头属性"""
    CAMERA_FIELD_TARGET_DISTANCE = 0
    """镜头属性 镜头距离(距离到目标)"""
    CAMERA_FIELD_FARZ            = 1
    """镜头属性 远景截断距离(远景裁剪)"""
    CAMERA_FIELD_ANGLE_OF_ATTACK = 2
    """镜头属性 X 轴旋转角度(水平/攻击角度)"""
    CAMERA_FIELD_FIELD_OF_VIEW   = 3
    """镜头属性 镜头区域(观察区域)"""
    CAMERA_FIELD_ROLL            = 4
    """镜头属性 Y 轴旋转角度(滚动)"""
    CAMERA_FIELD_ROTATION        = 5
    """镜头属性 Z 轴旋转角度(旋转)"""
    CAMERA_FIELD_ZOFFSET         = 6
    """镜头属性 Z 轴偏移(高度位移)"""
    CAMERA_FIELD_NEARZ           = 7
    """镜头属性 近景截断距离(近景裁剪)"""
    CAMERA_FIELD_LOCAL_PITCH     = 8
    """镜头属性 局部纵摇(Z 轴)"""
    CAMERA_FIELD_LOCAL_YAW       = 9
    """镜头属性 局部横摇(X 轴)"""
    CAMERA_FIELD_LOCAL_ROLL      = 10
    """镜头属性 局部滚摇(Y 轴)"""
# endregion

# region BlendMode
@dataclass(frozen=True)
class BlendMode:
    """混合模式"""
    BLEND_MODE_NONE        = 0
    """混合方式 无混合物，有两个无混合"""
    BLEND_MODE_DONT_CARE   = 0
    """混合方式 无视混合物"""
    BLEND_MODE_KEYALPHA    = 1
    """混合方式 关键的alpha混合物"""
    BLEND_MODE_BLEND       = 2
    """混合方式 普通混合物"""
    BLEND_MODE_ADDITIVE    = 3
    """混合方式 附加的混合物"""
    BLEND_MODE_MODULATE    = 4
    """混合方式 调整的混合物"""
    BLEND_MODE_MODULATE_2X = 5
    """混合方式 调整的2倍混合物"""
# endregion

# region TexmapFlags
@dataclass(frozen=True)
class TexmapFlags:
    """纹理贴图标志"""
    TEXMAP_FLAG_NONE    = 0
    """纹理贴图标志 无"""
    TEXMAP_FLAG_WRAP_U  = 1
    """纹理贴图标志 重叠(U)"""
    TEXMAP_FLAG_WRAP_V  = 2
    """纹理贴图标志 重叠(V)"""
    TEXMAP_FLAG_WRAP_UV = 3
    """纹理贴图标志 重叠(UV)"""
# endregion

# region FogState
@dataclass(frozen=True)
class FogState:
    """迷雾状态"""
    FOG_OF_WAR_MASKED  = 1 << 0
    """迷雾状态 黑色阴影"""
    FOG_OF_WAR_FOGGED  = 1 << 1
    """迷雾状态 战争迷雾"""
    FOG_OF_WAR_VISIBLE = 1 << 2
    """迷雾状态 可见"""
# endregion

# region PathingFlag
class PathingFlag(IntFlag):
    """放置要求"""
    PATHING_FLAG_UNWALKABLE     = 1 << 0
    """放置要求 地面可通行"""
    PATHING_FLAG_UNFLYABLE      = 1 << 1
    """放置要求 空中单位可通行"""
    PATHING_FLAG_UNBUILDABLE    = 1 << 2
    """放置要求 可建造地面"""
    PATHING_FLAG_UNPEONHARVEST  = 1 << 3
    """放置要求 工人可采集"""
    PATHING_FLAG_BLIGHTED       = 1 << 4
    """放置要求 不是荒芜地表"""
    PATHING_FLAG_UNFLOATABLE    = 1 << 5
    """放置要求 海面可通行"""
    PATHING_FLAG_UNAMPHIBIOUS   = 1 << 7
    """放置要求 两栖单位可通行"""
    PATHING_FLAG_UNITEMPLACABLE = 1 << 8
    """放置要求 物品可通行"""
# endregion


