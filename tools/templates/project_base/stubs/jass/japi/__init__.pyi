# __init__.pyi
from typing import Callable
from jass_type import *


"""
#define MHAbilityAddEvent_GetUnit()                                          MHEvent_GetUnit()
#define MHAbilityAddEvent_GetAbility()                                       MHEvent_GetAbility()
#define MHAbilityRemoveEvent_GetUnit()                                       MHEvent_GetUnit()
#define MHAbilityRemoveEvent_GetAbility()                                    MHEvent_GetAbility()
#define MHAbilityStartCooldownEvent_GetUnit()                                MHEvent_GetUnit()
#define MHAbilityStartCooldownEvent_GetAbility()                             MHEvent_GetAbility()
#define MHAbilityEndCooldownEvent_GetUnit()                                  MHEvent_GetUnit()
#define MHAbilityEndCooldownEvent_GetAbility()                               MHEvent_GetAbility()
#define MHAbilityRefreshAuraEvent_GetSource()                                MHEvent_GetUnit()
#define MHAbilityRefreshAuraEvent_GetAbility()                               MHEvent_GetAbility()
#define MHBuff_GetLevelInt(u,bid)                                            MHBuff_GetLevel(u,bid)
#define MHBuff_GetBaseIDInt(u,bid)                                           MHBuff_GetBaseID(u,bid)
#define MHBuff_GetRemainInt(u,bid)                                           MHBuff_GetRemain(u,bid)
#define MHBuff_IsPolarityInt(u,bid,p)                                        MHBuff_IsPolarity(u,bid,p)
#define MHDamage_DamageUnit(u,target,dmg,atk_type,dmg_type,is_physical,flag) MHDamage_DamageTarget(u,target,dmg,atk_type,dmg_type,is_physical,flag)
#define MHDamagingEvent_GetTarget()                                          MHEvent_GetUnit()
#define MHDamagingEvent_SetTarget(t)                                         MHEvent_SetUnit(t)
#define MHUIHPBarEvent_GetHPBar()                                            MHEvent_GetFrame()
#define MHUIHPBarEvent_GetUnit()                                             MHEvent_GetUnit()
#define MHUIData_GetBuffIndicatorBuffInt(index)                              MHUIData_GetBuffIndicatorBuff(index)
#define MHMsgKeyUpEvent_GetKey()                                             MHEvent_GetKey()
#define MHMsgKeyUpEvent_SetKey(key)                                          MHEvent_SetKey(key)
#define MHMsgKeyDownEvent_GetKey()                                           MHEvent_GetKey()
#define MHMsgKeyDownEvent_SetKey(key)                                        MHEvent_SetKey(key)
#define MHMsgKeyHoldEvent_GetKey()                                           MHEvent_GetKey()
#define MHMsgKeyHoldEvent_SetKey(key)                                        MHEvent_SetKey(key)
#define MHMsgMouseUpEvent_GetKey()                                           MHEvent_GetKey()
#define MHMsgMouseUpEvent_SetKey(key)                                        MHEvent_SetKey(key)
#define MHMsgMouseDownEvent_GetKey()                                         MHEvent_GetKey()
#define MHMsgMouseDownEvent_SetKey(key)                                      MHEvent_SetKey(key)
#define MHMsgIndicatorEvent_GetKey()                                         MHEvent_GetKey()
#define MHMsgIndicatorEvent_SetKey(key)                                      MHEvent_SetKey(key)
#define MHMsgIndicatorEvent_GetOrder()                                       MHEvent_GetOrder()
#define MHMsgSelectorEvent_GetKey()                                          MHEvent_GetKey()
#define MHMsgSelectorEvent_SetKey(key)                                       MHEvent_SetKey(key)
#define MHMsgSelectorEvent_GetOrder()                                        MHEvent_GetOrder()
#define MHMsgCallTargetModeEvent_GetOrder()                                  MHEvent_GetOrder()
#define MHMsgCallBuildModeEvent_GetOrder()                                   MHEvent_GetOrder()
#define MHMsgClickButtonEvent_GetButton()                                    MHEvent_GetFrame()
#define MHMsgClickButtonEvent_GetAbility()                                   MHEvent_GetAbility()
#define MHMsgClickButtonEvent_GetKey()                                       MHEvent_GetKey()
#define MHMsgClickButtonEvent_SetKey(key)                                    MHEvent_SetKey(key)
#define MHMsgLocalOrderEvent_GetOrder()                                      MHEvent_GetOrder()
#define MHMsgLocalOrderEvent_SetOrder(oid)                                   MHEvent_SetOrder(oid)
#define MHMissileLaunchEvent_GetMissile()                                    MHEvent_GetMissile()
#define MHMissileHitEvent_GetMissile()                                       MHEvent_GetMissile()
#define MHPlayer_CheckUnitAvailable(p, id)                                   MHPlayer_CheckAvailable(p, id)
#define MHPlayer_CheckAbilAvailable(p, id)                                   MHPlayer_CheckAvailable(p, id)
#define MHPlayer_CheckItemAvailable(p, id)                                   MHPlayer_CheckAvailable(p, id)
#define MHPlayer_CheckTechAvailable(p, id)                                   MHPlayer_CheckAvailable(p, id)
#define MHPlayerGoldChangeEvent_GetPlayer()                                  MHEvent_GetPlayer()
#define MHPlayerGoldChangeEvent_SetPlayer(p)                                 MHEvent_SetPlayer(p)
#define MHPlayerLumberChangeEvent_GetPlayer()                                MHEvent_GetPlayer()
#define MHPlayerLumberChangeEvent_SetPlayer(p)                               MHEvent_SetPlayer(p)
#define MHSyncEvent_GetPlayer()                                              MHEvent_GetPlayer()
#define MHUnitCreateEvent_GetUnit()                                          MHEvent_GetUnit()
#define MHUnitRemoveEvent_GetUnit()                                          MHEvent_GetUnit()
#define MHUnitAttackLaunchEvent_GetSource()                                  MHEvent_GetUnit()
#define MHUnitRestoreLifeEvent_GetUnit()                                     MHEvent_GetUnit()
#define MHUnitRestoreManaEvent_GetUnit()                                     MHEvent_GetUnit()
#define MHUnitDispelEvent_GetTarget()                                        MHEvent_GetUnit()
#define MHUnitHarvestEvent_GetUnit()                                         MHEvent_GetUnit()
#define MHUnitSearchTargetEvent_GetSource()                                  MHEvent_GetUnit()
"""

def MHPython_RunScript(path: str) -> int:
    """执行Python脚本
    支持.py文件和.pyc字节码文件
    参数:
    * path: 脚本文件路径 (mpq中的路径)"""
    ...
def MHAbility_GetDefDataInt(aid: int, flag: int) -> int:
    """获取物编数据 (整数)
    参数:
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_SetDefDataInt(aid: int, flag: int, value: int) -> None:
    """设置物编数据 (整数)
    参数:
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_GetDefDataReal(aid: int, flag: int) -> float:
    """获取物编数据 (实数)
    参数:
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_SetDefDataReal(aid: int, flag: int, value: float) -> None:
    """设置物编数据 (实数)
    参数:
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_GetDefDataBool(aid: int, flag: int) -> bool:
    """获取物编数据 (布尔值)
    参数:
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_SetDefDataBool(aid: int, flag: int, value: bool) -> None:
    """设置物编数据 (布尔值)
    参数:
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_GetDefDataStr(aid: int, flag: int) -> str:
    """获取物编数据 (字符串)
    参数:
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_SetDefDataStr(aid: int, flag: int, value: str) -> None:
    """设置物编数据 (字符串)
    参数:
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_GetLevelDefDataInt(aid: int, level: int, flag: int) -> int:
    """获取物编等级数据 (整数)
    参数:
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]"""
    ...
def MHAbility_SetLevelDefDataInt(aid: int, level: int, flag: int, value: int) -> None:
    """设置物编等级数据 (整数)
    参数:
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_GetLevelDefDataReal(aid: int, level: int, flag: int) -> float:
    """获取物编等级数据 (实数)
    参数:
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]"""
    ...
def MHAbility_SetLevelDefDataReal(aid: int, level: int, flag: int, value: float) -> None:
    """设置物编等级数据 (实数)
    参数:
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_GetLevelDefDataStr(aid: int, level: int, flag: int) -> str:
    """获取物编等级数据 (字符串)
    参数:
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]"""
    ...
def MHAbility_SetLevelDefDataStr(aid: int, level: int, flag: int, value: str) -> None:
    """设置物编等级数据 (字符串)
    参数:
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_GetAll(u: unit, ht: hashtable) -> int: ...
def MHAbility_GetHeroAll(u: unit, ht: hashtable) -> int:
    """遍历英雄技能
    返回值为技能数量
    参数:
    * u: 单位
    * ht: 哈希表"""
    ...
def MHAbility_GetBaseId(u: unit, aid: int) -> int:
    """获取基础ID
    主要用于检查继承 (MHGame_CheckInherit)
    技能实例的基础ID与物编中的父级ID可能不同
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_Cast(source: unit, target: widget, target_x: float, target_y: float, aid: int) -> bool:
    """释放技能
    跳过魔耗、冷却和目标允许等判定强制释放
    并且不会消耗魔法和进入冷却, 不会触发相关事件. 内部会自动判定释放类型
    参数:
    * source: 施法者
    * target: 目标单位/物品/可破坏物
    * target_x: 目标点X
    * target_y: 目标点Y
    * aid: 技能ID"""
    ...
def MHAbility_CastEx(source: unit, target: widget, target_x: float, target_y: float, aid: int) -> bool:
    """释放技能Ex
    跳过魔耗、冷却和目标允许等判定强制释放
    并且不会消耗魔法和进入冷却. 会触发发动技能效果事件. 内部会自动判定释放类型
    参数:
    * source: 施法者
    * target: 目标单位/物品/可破坏物
    * target_x: 目标点X
    * target_y: 目标点Y
    * aid: 技能ID"""
    ...
def MHAbility_GetOrder(u: unit, aid: int, order_flag: int) -> int:
    """获取技能命令
    参数:
    * u: 单位
    * aid: 技能ID
    * order_flag: 命令类型 [参考 MemHack::ABILITY_ORDEF_FLAG]"""
    ...
def MHAbility_GetOrderCast(u: unit, aid: int) -> int:
    """获取技能施法命令
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_GetOrderOn(u: unit, aid: int) -> int:
    """获取技能开启命令
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_GetOrderOff(u: unit, aid: int) -> int:
    """获取技能关闭命令
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_GetCastType(u: unit, aid: int) -> int:
    """获取释放类型
    参数:
    * u: 单位
    * aid: 技能ID
    返回值:
    * integer [参考 MemHack::ABILITY_CAST_TYPE]"""
    ...
def MHAbility_GetTargetAllow(u: unit, aid: int) -> int:
    """获取目标允许
    参数:
    * u: 单位
    * aid: 技能ID
    返回值:
    * integer [参考 MemHack::TARGET_ALLOW]"""
    ...
def MHAbility_SetTargetAllow(u: unit, aid: int, flag: int) -> None:
    """设置目标允许
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 目标允许 [参考 MemHack::TARGET_ALLOW]"""
    ...
def MHAbility_GetFlag(u: unit, aid: int) -> int:
    """获取技能标志 (整数)
    参数:
    * u: 单位
    * aid: 技能ID
    返回值:
    * integer [参考 MemHack::ABILITY_FLAG1]"""
    ...
def MHAbility_SetFlag(u: unit, aid: int, flag: int) -> None:
    """设置技能标志 (整数)
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 标志 [参考 MemHack::ABILITY_FLAG1]"""
    ...
def MHAbility_IsFlag(u: unit, aid: int, flag: int) -> bool:
    """判定技能标志
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 技能标志 [参考 MemHack::ABILITY_FLAG1]"""
    ...
def MHAbility_FlagOperator(u: unit, aid: int, op: int, flag: int) -> None:
    """操作技能标志
    参数:
    * u: 单位
    * aid: 技能ID
    * op: 操作
    * flag: 技能标志 [参考 MemHack::ABILITY_FLAG1]"""
    ...
def MHAbility_IsPassive(u: unit, aid: int) -> bool:
    """是被动技能
    操纵死尸和重生不是被动技能, 而是释放类型为0的主动技能
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_IsOnCooldown(u: unit, aid: int) -> bool:
    """在冷却中
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_GetCooldown(u: unit, aid: int) -> float:
    """获取冷却时间
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetCooldown(u: unit, aid: int, dur: float) -> None:
    """设置冷却时间
    参数:
    * u: 单位
    * aid: 技能ID
    * dur: 冷却时间"""
    ...
def MHAbility_GetAbilityCooldown(abil: ability) -> float:
    """获取冷却时间
    参数:
    * abil: 技能实例"""
    ...
def MHAbility_SetAbilityCooldown(abil: ability, dur: float) -> None:
    """设置冷却时间
    参数:
    * abil: 技能实例
    * dur: 冷却时间"""
    ...
def MHAbility_GetSpellRemain(u: unit, aid: int) -> float:
    """获取持续时间
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetSpellRemain(u: unit, aid: int, dur: float) -> None:
    """设置持续时间
    参数:
    * u: 单位
    * aid: 技能ID
    * dur: 持续时间"""
    ...
def MHAbility_GetTargetUnit(u: unit, aid: int) -> unit:
    """获取当前目标单位
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_GetTargetItem(u: unit, aid: int) -> item:
    """获取当前目标物品
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_GetTargetDest(u: unit, aid: int) -> destructable:
    """获取当前目标可破坏物
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetTarget(u: unit, aid: int, target: widget) -> None:
    """设置当前目标
    可在 发动技能效果 事件中修改技能目标
    参数:
    * u: 单位
    * aid: 技能ID
    * target: 目标单位/物品/可破坏物"""
    ...
def MHAbility_GetTargetX(u: unit, aid: int) -> float:
    """获取当前目标点X
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetTargetX(u: unit, aid: int, x: float) -> None:
    """设置当前目标点X
    可在 发动技能效果 事件中修改技能目标点X
    参数:
    * u: 单位
    * aid: 技能ID
    * x: 目标点X"""
    ...
def MHAbility_GetTargetY(u: unit, aid: int) -> float:
    """获取当前目标点Y
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetTargetY(u: unit, aid: int, x: float) -> None:
    """设置当前目标点Y
    可在 发动技能效果 事件中修改技能目标点Y
    参数:
    * u: 单位
    * aid: 技能ID
    * x: 目标点Y"""
    ...
def MHAbility_Hide(u: unit, aid: int, is_hide: bool) -> None:
    """隐藏
    计数器
    效果相当于设置按钮坐标 (0, -11)
    参数:
    * u: 单位
    * aid: 技能ID
    * is_hide: 隐藏"""
    ...
def MHAbility_GetHideCount(u: unit, aid: int) -> int:
    """获取隐藏计数
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_Disable(u: unit, aid: int, is_disable: bool, is_hide: bool) -> None:
    """禁用
    计数器
    禁用实际效果, 不显示冷却, 对大部分光环无效
    正在施法中的技能会因为此禁用而中断
    参数:
    * u: 单位
    * aid: 技能ID
    * is_disable: 禁用
    * is_hide: 隐藏"""
    ...
def MHAbility_GetDisableCount(u: unit, aid: int) -> int:
    """获取禁用计数
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_DisableEx(u: unit, aid: int, is_disable: bool) -> None:
    """禁用Ex
    计数器
    相当于闪电之球的关联技能
    不禁用实际效果, 不能点击, 仍然能显示冷却, 禁用时不会中断正在施法的技能
    参数:
    * u: 单位
    * aid: 技能ID
    * is_disable: 禁用"""
    ...
def MHAbility_GetDisableExCount(u: unit, aid: int) -> int:
    """获取禁用计数 (Ex)
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_IsPolarity(u: unit, aid: int, polarity: int) -> bool:
    """极性判定
    参数:
    * u: 单位
    * aid: 技能ID
    * polarity: 技能极性 [参考 MemHack::ABILITY_POLARITY]"""
    ...
def MHAbility_GetCastpoint(u: unit, aid: int) -> float:
    """获取技能前摇
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetCastpoint(u: unit, aid: int, value: float) -> None:
    """设置前摇
    部分无目标技能前摇和后摇都为0时会恢复动作, 类似刀阵旋风.
    参数:
    * u: 单位
    * aid: 技能ID
    * value: 前摇"""
    ...
def MHAbility_GetBackswing(u: unit, aid: int) -> float:
    """获取技能后摇
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetBackswing(u: unit, aid: int, value: float) -> None:
    """设置后摇
    部分无目标技能前摇和后摇都为0时会恢复动作, 类似刀阵旋风.
    参数:
    * u: 单位
    * aid: 技能ID
    * value: 后摇"""
    ...
def MHAbility_GetSourceItem(u: unit, aid: int) -> item:
    """获取来源物品
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_GetAbilitySourceItem(abil: ability) -> item:
    """获取来源物品
    参数:
    * abil: 技能实例"""
    ...
def MHAbility_SetHookOrder(aid: int, oid: int) -> None:
    """设置命令ID
    命令ID可自定义
    设置后可以让同模板技能互不冲突
    必须在技能实例被添加到单位身上之前设置, 否则需要重新删除添加一次技能
    参数:
    * aid: 技能ID
    * oid: 命令ID"""
    ...
def MHAbility_GetHookOrder(aid: int) -> int:
    """获取已设置的命令ID
    获取到的是 设置命令ID 动作设置的命令ID
    参数:
    * aid: 技能ID"""
    ...
def MHAbility_RestoreHookOrder(aid: int) -> None:
    """恢复命令ID
    将技能的命令ID恢复为原本的数值
    参数:
    * aid: 技能ID"""
    ...
def MHAbility_SetChargeCount(u: unit, aid: int, value: int) -> None:
    """设置下标数值
    设置光环技能的下标会导致游戏崩溃
    参数:
    * u: 单位
    * aid: 技能ID
    * value: 下标数值"""
    ...
def MHAbility_GetChargeCount(u: unit, aid: int) -> int:
    """获取下标数值
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetChargeState(u: unit, aid: int, flag: bool) -> None:
    """设置下标状态
    设置光环技能的下标会导致游戏崩溃
    参数:
    * u: 单位
    * aid: 技能ID
    * is_enable: 下标状态"""
    ...
def MHAbility_GetChargeState(u: unit, aid: int) -> bool:
    """获取下标状态
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetChargeText(u: unit, aid: int, text: str) -> None:
    """设置下标文本
    设置光环技能的下标会导致游戏崩溃
    优先级高于下标数值
    参数:
    * u: 单位
    * aid: 技能ID
    * text: 下标文本"""
    ...
def MHAbility_GetChargeText(u: unit, aid: int) -> str:
    """获取下标文本
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetCastType(u: unit, aid: int, cast_type: int) -> bool:
    """设置释放类型
    bitset
    优先级比MHAbility_SetCastTypeEx高
    参数:
    * u: 单位
    * aid: 技能ID
    * cast_type: 释放类型 [参考 MemHack::ABILITY_CAST_TYPE]"""
    ...
def MHAbility_RestoreCastType(u: unit, aid: int) -> bool:
    """恢复释放类型
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_SetCastTypeEx(aid: int, cast_type: int) -> bool:
    """设置释放类型Ex
    bitset
    优先级比MHAbility_SetCastType低
    参数:
    * aid: 技能ID
    * cast_type: 释放类型 [参考 MemHack::ABILITY_CAST_TYPE]"""
    ...
def MHAbility_RestoreCastTypeEx(aid: int) -> bool:
    """恢复释放类型Ex
    参数:
    * aid: 技能ID"""
    ...
def MHAbility_HideEx(u: unit, aid: int, is_hide: bool) -> None:
    """隐藏Ex
    该函数隐藏的技能可被发布本地命令和按下指示器
    参数:
    * u: 单位
    * aid: 技能ID
    * is_hide: 隐藏Ex"""
    ...
def MHAbility_IsHideEx(u: unit, aid: int) -> bool:
    """被隐藏Ex
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHDrawCooldown_GetText(index: int) -> int: ...
def MHDrawCooldown_SetDivide(divide: float) -> None: ...
def MHDrawCooldown_Initialize() -> None: ...
def MHAbility_GetCustomDataInt(u: unit, aid: int, flag: int) -> int:
    """获取自定义物编数据 (整数)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_GetCustomDataReal(u: unit, aid: int, flag: int) -> float:
    """获取自定义物编数据 (实数)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_GetCustomDataBool(u: unit, aid: int, flag: int) -> bool:
    """获取自定义物编数据 (布尔值)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_GetCustomDataStr(u: unit, aid: int, flag: int) -> str:
    """获取自定义物编数据 (字符串)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_SetCustomDataInt(u: unit, aid: int, flag: int, value: int) -> None:
    """设置自定义物编数据 (整数)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_SetCustomDataReal(u: unit, aid: int, flag: int, value: float) -> None:
    """设置自定义物编数据 (实数)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_SetCustomDataBool(u: unit, aid: int, flag: int, value: bool) -> None:
    """设置自定义物编数据 (布尔值)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_SetCustomDataStr(u: unit, aid: int, flag: int, value: str) -> None:
    """设置自定义物编数据 (字符串)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_GetCustomLevelDataInt(u: unit, aid: int, level: int, flag: int) -> int:
    """获取自定义物编等级数据 (整数)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]"""
    ...
def MHAbility_GetCustomLevelDataReal(u: unit, aid: int, level: int, flag: int) -> float:
    """获取自定义物编等级数据 (实数)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]"""
    ...
def MHAbility_GetCustomLevelDataBool(u: unit, aid: int, level: int, flag: int) -> bool: ...
def MHAbility_GetCustomLevelDataStr(u: unit, aid: int, level: int, flag: int) -> str:
    """获取自定义物编等级数据 (字符串)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]"""
    ...
def MHAbility_SetCustomLevelDataInt(u: unit, aid: int, level: int, flag: int, value: int) -> None:
    """设置自定义物编等级数据 (整数)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_SetCustomLevelDataReal(u: unit, aid: int, level: int, flag: int, value: float) -> None:
    """设置自定义物编等级数据 (实数)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_SetCustomLevelDataBool(u: unit, aid: int, level: int, flag: int, value: bool) -> None: ...
def MHAbility_SetCustomLevelDataStr(u: unit, aid: int, level: int, flag: int, value: str) -> None:
    """设置自定义物编等级数据 (字符串)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * u: 单位
    * aid: 技能ID
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_ResetCustomData(u: unit, aid: int) -> None:
    """重置自定义物编数据
    参数:
    * u: 单位
    * aid: 技能ID"""
    ...
def MHAbility_GetAbilityCustomDataInt(abil: ability, flag: int) -> int:
    """获取自定义物编数据 (整数)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_GetAbilityCustomDataReal(abil: ability, flag: int) -> float:
    """获取自定义物编数据 (实数)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_GetAbilityCustomDataBool(abil: ability, flag: int) -> bool:
    """获取自定义物编数据 (布尔值)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_GetAbilityCustomDataStr(abil: ability, flag: int) -> str:
    """获取自定义物编数据 (字符串)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]"""
    ...
def MHAbility_SetAbilityCustomDataInt(abil: ability, flag: int, value: int) -> None:
    """设置自定义物编数据 (整数)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_SetAbilityCustomDataReal(abil: ability, flag: int, value: float) -> None:
    """设置自定义物编数据 (实数)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_SetAbilityCustomDataBool(abil: ability, flag: int, value: bool) -> None:
    """设置自定义物编数据 (布尔值)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_SetAbilityCustomDataStr(abil: ability, flag: int, value: str) -> None:
    """设置自定义物编数据 (字符串)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * flag: 物编数据 [参考 MemHack::ABILITY_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_GetAbilityCustomLevelDataInt(abil: ability, level: int, flag: int) -> int:
    """获取自定义物编等级数据 (整数)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]"""
    ...
def MHAbility_GetAbilityCustomLevelDataReal(abil: ability, level: int, flag: int) -> float:
    """获取自定义物编等级数据 (实数)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]"""
    ...
def MHAbility_GetAbilityCustomLevelDataBool(abil: ability, level: int, flag: int) -> bool: ...
def MHAbility_GetAbilityCustomLevelDataStr(abil: ability, level: int, flag: int) -> str:
    """获取自定义物编等级数据 (字符串)
    该函数获取的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]"""
    ...
def MHAbility_SetAbilityCustomLevelDataInt(abil: ability, level: int, flag: int, value: int) -> None:
    """设置自定义物编等级数据 (整数)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_SetAbilityCustomLevelDataReal(abil: ability, level: int, flag: int, value: float) -> None:
    """设置自定义物编等级数据 (实数)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_SetAbilityCustomLevelDataBool(abil: ability, level: int, flag: int, value: bool) -> None: ...
def MHAbility_SetAbilityCustomLevelDataStr(abil: ability, level: int, flag: int, value: str) -> None:
    """设置自定义物编等级数据 (字符串)
    该函数修改的是实例数据, 不同单位的同ID技能数据允许不同
    参数:
    * abil: 技能
    * level: 等级
    * flag: 物编等级数据 [参考 MemHack::ABILITY_LEVEL_DEF_DATA]
    * value: 新值"""
    ...
def MHAbility_ResetAbilityCustomData(abil: ability) -> None:
    """重置自定义物编数据
    参数:
    * abil: 技能"""
    ...
def MHAbilityAddEvent_Register(trig: trigger) -> None:
    """注册 任意技能被添加 事件
    该事件不可注销
    包括添加技能和魔法效果
    参数:
    * trig: 触发器"""
    ...
def MHAbilityRemoveEvent_Register(trig: trigger) -> None:
    """注册 任意技能被删除 事件
    该事件不可注销
    包括删除技能和魔法效果
    参数:
    * trig: 触发器"""
    ...
def MHAbilityStartCooldownEvent_Register(trig: trigger) -> None:
    """注册 任意技能进入冷却 事件
    该事件不可注销
    参数:
    * trig: 触发器"""
    ...
def MHAbilityEndCooldownEvent_Register(trig: trigger) -> None:
    """注册 任意技能结束冷却 事件
    该事件不可注销
    参数:
    * trig: 触发器"""
    ...
def MHAbilityRefreshAuraEvent_Register(trig: trigger) -> None:
    """注册 任意光环技能刷新 事件
    该事件不可注销
    参数:
    * trig: 触发器"""
    ...
def MHAbilityRefreshAuraEvent_GetTarget() -> unit:
    """获取光环刷新的目标
    响应 任意光环技能刷新 事件"""
    ...
def MHAbilityRefreshAuraEvent_GetBuff() -> int:
    """获取光环刷新的Buff
    响应 任意光环技能刷新 事件"""
    ...
def MHBuff_Create(u: unit, bid: int, template: int, dur: float) -> buff:
    """添加Buff
    参数:
    * u: 单位
    * bid: 魔法效果ID
    * template_buff: 模板 [参考 MemHack::BUFF_TEMPLATE]
    * dur: 持续时间
    返回值:
    * buff"""
    ...
def MHBuff_GetLevel(u: unit, bid: int) -> int:
    """获取等级
    参数:
    * u: 单位
    * bid: 魔法效果ID"""
    ...
def MHBuff_SetLevel(u: unit, bid: int, level: int) -> None:
    """设置等级
    光环的魔法效果等级会被刷新
    参数:
    * u: 单位
    * bid: 魔法效果ID
    * level: 魔法效果等级"""
    ...
def MHBuff_GetBaseID(u: unit, bid: int) -> int:
    """获取基础ID
    主要用于检查继承 (MHGame_CheckInherit)
    技能实例的基础ID与物编中的父级ID可能不同
    参数:
    * u: 单位
    * bid: 魔法效果ID"""
    ...
def MHBuff_GetRemain(u: unit, bid: int) -> float:
    """获取剩余持续时间
    参数:
    * u: 单位
    * bid: 魔法效果ID"""
    ...
def MHBuff_SetRemain(u: unit, bid: int, value: float) -> None:
    """设置剩余持续时间
    参数:
    * u: 单位
    * bid: 魔法效果ID
    * value: 剩余持续时间"""
    ...
def MHBuff_IsPolarity(u: unit, bid: int, polarity: int) -> bool:
    """极性判定
    参数:
    * u: 单位
    * bid: 魔法效果ID
    * polarity: 魔法效果极性 [参考 MemHack::BUFF_POLARITY]"""
    ...
def MHBuff_SetOverlay(buff_template: int, is_enable: bool) -> None:
    """设置叠加
    解除同模板buff不叠加的限制
    暂不支持投射物技能buff的叠加
    参数:
    * buff_template: 模板 [参考 MemHack::BUFF_TEMPLATE]
    * is_enable: 允许叠加"""
    ...
def MHBuff_SetPolarity(u: unit, bid: int, polarity: int, is_polarity: bool) -> bool:
    """设置极性
    参数:
    * u: 单位
    * bid: 魔法效果ID
    * polarity: 魔法效果极性 [参考 MemHack::BUFF_POLARITY]
    * is_true: 是否为该极性"""
    ...
def MHBuff_RestorePolarity(u: unit, bid: int, polarity: int) -> bool:
    """恢复极性
    参数:
    * u: 单位
    * bid: 魔法效果ID
    * polarity: 魔法效果极性 [参考 MemHack::BUFF_POLARITY]"""
    ...
def MHConst_SetMaxArraySize(limit: int) -> int:
    """设置最大数组长度
    无符号整数. 默认限制为8192
    只能增加不能减少
    参数:
    * limit: 最大数组长度
    返回值:
    * integer (旧长度限制)"""
    ...
def MHConst_UnlockBlpSizeLimit(is_unlock: bool) -> int:
    """解除Blp大小限制
    解除后blp大小最大为32768x32768
    参数:
    * is_unlock: 是否解除"""
    ...
def MHConst_SetMaxMoveSpeed(limit: float) -> float:
    """设置最大移动速度
    可突破522的移速上限. 不推荐超过1000
    参数:
    * limit: 最大移速上限
    返回值:
    * real (旧的上限)"""
    ...
def MHConst_SetMaxAttackSpeed(limit: float) -> float:
    """设置最大攻击速度
    可突破每秒46次的上限. 默认为5 (即500%攻速加成)
    参数:
    * limit: 最大攻速倍率上限
    返回值:
    * real (旧的上限)"""
    ...
def MHConst_SetMaxDuration(limit: float) -> float:
    """设置最大持续时间
    可突破300s的最大持续时间和冷却时间的限制
    参数:
    * limit: 最大持续时间
    返回值:
    * real (旧的上限)"""
    ...
def MHConst_SetMaxSight(limit: float) -> float:
    """设置最大视野
    可突破1800的最大视野限制
    不能设置太大的值否则会崩溃
    参数:
    * limit: 最大视野
    返回值:
    * real (旧的上限)"""
    ...
def MHConst_SetMaxFood(limit: int) -> int:
    """设置最大人口
    可突破300的最大人口限制
    参数:
    * limit: 最大人口
    返回值:
    * integer (旧的上限)"""
    ...
def MHConst_UnlockFontHeight(is_unlock: bool) -> None:
    """解除字体大小限制
    默认限制为19.2/当前窗口高度
    解除后仍然有一定限制, 超出某个数值后不会渲染
    参数:
    * is_unlock: 解除字体大小限制"""
    ...
def MHConst_SetOPLimit(limit: int) -> int:
    """设置字节码限制
    有符号整数, 默认为30w, 在魔兽版本1.29或更高版本是300w
    参数:
    * limit: 字节码限制
    返回值:
    * integer (旧限制)"""
    ...
def MHConst_GetOPLimit() -> int:
    """获取字节码限制
    默认为30w, 在魔兽版本1.29或更高版本是300w"""
    ...
def MHDamage_DamageTarget(u: unit, target: widget, dmg: float, atk_type: attacktype, dmg_type: damagetype, is_physical: bool, flag: int) -> float:
    """伤害目标
    等同于 单位-伤害目标 函数, 只是开放了设置物理伤害和伤害标志的接口
    参数:
    * u: 单位
    * target: 目标单位/物品/可破坏物
    * dmg: 伤害
    * atk_type: 攻击类型 [参考 common::attacktype]
    * dmg_type: 伤害类型 [参考 common::damagetype]
    * is_physical: 是物理伤害
    * flag: 伤害标志 [参考 MemHack::DAMAGE_FLAG]
    返回值:
    * real (实际造成的伤害值)"""
    ...
def MHDamageEvent_SetDamage(value: float) -> None:
    """设置伤害值 (后伤害事件)
    响应 任意单位接受伤害 事件
    参数:
    * value: 伤害值"""
    ...
def MHDamageEvent_IsPhysical() -> bool:
    """是物理伤害 (后伤害事件)
    响应 任意单位接受伤害 事件。用于判定普攻"""
    ...
def MHDamageEvent_GetAtkType() -> attacktype:
    """获取攻击类型 (后伤害事件)
    响应 任意单位接受伤害 事件
    返回值:
    * attacktype [参考 common::attacktype]"""
    ...
def MHDamageEvent_GetDmgType() -> damagetype:
    """获取伤害类型 (后伤害事件)
    响应 任意单位接受伤害 事件
    返回值:
    * damagetype [参考 common::damagetype]"""
    ...
def MHDamageEvent_GetWeapType() -> weapontype:
    """获取武器类型 (后伤害事件)
    响应 任意单位接受伤害 事件
    返回值:
    * weapontype [参考 common::weapontype]"""
    ...
def MHDamageEvent_GetAtkTypeInt() -> int:
    """获取攻击类型 (整数) (后伤害事件)
    响应 任意单位接受伤害 事件
    返回值:
    * integer [参考 common::attacktype]"""
    ...
def MHDamageEvent_GetDmgTypeInt() -> int:
    """获取伤害类型 (整数) (后伤害事件)
    响应 任意单位接受伤害 事件
    返回值:
    * integer [参考 common::damagetype]"""
    ...
def MHDamageEvent_GetWeapTypeInt() -> int:
    """获取武器类型 (整数) (后伤害事件)
    响应 任意单位接受伤害 事件
    返回值:
    * integer [参考 common::weapontype]"""
    ...
def MHDamageEvent_GetFlag() -> int:
    """获取伤害标志 (后伤害事件)
    响应 任意单位接受伤害 事件
    返回值:
    * integer [参考 MemHack::DAMAGE_FLAG]"""
    ...
def MHDamagingEvent_Register(trig: trigger) -> None:
    """任意单位即将受伤
    该事件不可注销
    前伤害事件, 事件触发时伤害还未结算为最终伤害, 此时可以修改攻击/伤害类型和伤害来源/受伤单位
    参数:
    * trig: 触发器"""
    ...
def MHDamagingEvent_IsPhysical() -> bool:
    """是物理伤害 (前伤害事件)
    响应 任意单位即将受伤 事件. 用于判定普攻"""
    ...
def MHDamagingEvent_GetDamage() -> float:
    """获取伤害值 (前伤害事件)
    响应 任意单位即将受伤 事件. 此时伤害还未结算为最终伤害"""
    ...
def MHDamagingEvent_SetDamage(value: float) -> None:
    """设置伤害值 (前伤害事件)
    响应 任意单位即将受伤 事件
    参数:
    * value: 伤害值"""
    ...
def MHDamagingEvent_GetSource() -> unit:
    """获取伤害来源 (前伤害事件)
    响应 任意单位即将受伤 事件"""
    ...
def MHDamagingEvent_SetSource(u: unit) -> None:
    """设置伤害来源 (前伤害事件)
    响应 任意单位即将受伤 事件
    参数:
    * u: 伤害来源"""
    ...
def MHDamagingEvent_GetFlag() -> int:
    """获取伤害标志 (前伤害事件)
    响应 任意单位即将受伤 事件
    返回值:
    * integer [参考 MemHack::DAMAGE_FLAG]"""
    ...
def MHDamagingEvent_SetFlag(value: int) -> None:
    """设置伤害标志 (前伤害事件)
    响应 任意单位即将受伤 事件
    参数:
    * value: 伤害标志 [参考 MemHack::DAMAGE_FLAG]"""
    ...
def MHDamagingEvent_GetAtkType() -> attacktype:
    """获取攻击类型 (前伤害事件)
    响应 任意单位即将受伤 事件
    返回值:
    * attacktype [参考 common::attacktype]"""
    ...
def MHDamagingEvent_GetAtkTypeInt() -> int:
    """获取攻击类型 (整数) (前伤害事件)
    响应 任意单位即将受伤 事件
    返回值:
    * integer [参考 common::attacktype]"""
    ...
def MHDamagingEvent_SetAtkType(atk_type: attacktype) -> None:
    """设置攻击类型 (前伤害事件)
    响应 任意单位即将受伤 事件
    参数:
    * atk_type: 攻击类型 [参考 common::attacktype]"""
    ...
def MHDamagingEvent_GetDmgType() -> damagetype:
    """获取伤害类型 (前伤害事件)
    响应 任意单位即将受伤 事件
    返回值:
    * damagetype [参考 common::damagetype]"""
    ...
def MHDamagingEvent_GetDmgTypeInt() -> int:
    """获取伤害类型 (整数) (前伤害事件)
    响应 任意单位即将受伤 事件"""
    ...
def MHDamagingEvent_SetDmgType(dmg_type: damagetype) -> None:
    """设置伤害类型 (前伤害事件)
    响应 任意单位即将受伤 事件
    参数:
    * dmg_type: 伤害类型 [参考 common::damagetype]"""
    ...
def MHDamagingEvent_GetWeapType() -> weapontype:
    """获取武器类型 (前伤害事件)
    响应 任意单位即将受伤 事件
    返回值:
    * weapontype [参考 common::weapontype]"""
    ...
def MHDamagingEvent_GetWeapTypeInt() -> int:
    """获取武器类型 (前伤害事件)
    响应 任意单位即将受伤 事件
    返回值:
    * integer [参考 common::weapontype]"""
    ...
def MHDamagingEvent_SetWeapType(weap_type: weapontype) -> None:
    """设置武器类型 (前伤害事件)
    响应 任意单位即将受伤 事件
    参数:
    * weap_type: 武器类型 [参考 common::weapontype]"""
    ...
def MHDebug_EnableConsole(is_enable: bool) -> None:
    """打开控制台
    参数:
    * is_enable: 是否打开"""
    ...
def MHDebug_GetHandleCount() -> int:
    """获取句柄数量
    当前存在的句柄数量"""
    ...
def MHDebug_GetHandleMaxCount() -> int:
    """获取最大句柄数量
    历史最大存在的句柄数量"""
    ...
def MHDebug_SendLeakMessage() -> None: ...
def MHDebug_SetJassLogLevel(level: int) -> None: ...
def MHDebug_EnableCrashReport() -> None: ...
def MHDebug_EnableRunningTrace(is_enable: bool) -> None: ...
def MHDebug_EnableDesyncCheck() -> None:
    """允许异步检测
    启动后无法关闭
    会在玩家掉线时生成日志"""
    ...
def MHDebug_EnableLogAllDesync(is_all: bool) -> None: ...
def MHDebug_DesyncExcludeFunc(func: str) -> None: ...
def MHDebug_EnablePerformanceAnalysis() -> None: ...
def MHDebug_DumpPerformanceAnalysisReport() -> None: ...
def MHEffect_GetX(eff: effect) -> float:
    """获取X坐标
    参数:
    * eff: 特效"""
    ...
def MHEffect_GetY(eff: effect) -> float:
    """获取Y坐标
    参数:
    * eff: 特效"""
    ...
def MHEffect_GetZ(eff: effect) -> float:
    """获取Z坐标
    参数:
    * eff: 特效"""
    ...
def MHEffect_SetX(eff: effect, value: float) -> None:
    """设置X坐标
    参数:
    * eff: 特效
    * value: X坐标"""
    ...
def MHEffect_SetY(eff: effect, value: float) -> None:
    """设置Y坐标
    参数:
    * eff: 特效
    * value: Y坐标"""
    ...
def MHEffect_SetZ(eff: effect, value: float) -> None:
    """设置Z坐标
    参数:
    * eff: 特效
    * value: Z坐标"""
    ...
def MHEffect_SetPosition(eff: effect, x: float, y: float, z: float) -> None:
    """设置三轴坐标
    参数:
    * eff: 特效
    * x: 三轴坐标
    * y: y
    * z: z"""
    ...
def MHEffect_SetRoll(eff: effect, deg: float) -> None:
    """设置绕X轴转角
    多次调用会累加
    参数:
    * eff: 特效
    * deg: 绕X轴转角"""
    ...
def MHEffect_SetPitch(eff: effect, deg: float) -> None:
    """设置绕Y轴转角
    多次调用会累加
    参数:
    * eff: 特效
    * deg: 绕Y轴转角"""
    ...
def MHEffect_SetYaw(eff: effect, deg: float) -> None:
    """设置绕Z轴转角
    多次调用会累加
    参数:
    * eff: 特效
    * deg: 绕Z轴转角"""
    ...
def MHEffect_Rotate(eff: effect, deg: float) -> None:
    """设置自转角
    多次调用会累加. 右手螺旋定则
    参数:
    * eff: 特效
    * deg: 自转角"""
    ...
def MHEffect_Rotation(eff: effect) -> float:
    """获取自转角
    参数:
    * eff: 特效"""
    ...
def MHEffect_SetVector(eff: effect, xv: float, yv: float, zv: float) -> None:
    """设置方向向量
    向量形式
    (1, 0, 0)表示初始朝向 (正东)
    不需要归一化
    参数:
    * eff: 特效
    * xv: 方向向量
    * yv: yv
    * zv: zv"""
    ...
def MHEffect_GetVectorX(eff: effect) -> float:
    """获取方向向量X坐标
    向量形式. (1, 0, 0) 表示初始方向 (正东)
    已归一化
    参数:
    * eff: 特效"""
    ...
def MHEffect_GetVectorY(eff: effect) -> float:
    """获取方向向量Y坐标
    向量形式. (1, 0, 0) 表示初始方向 (正东)
    已归一化
    参数:
    * eff: 特效"""
    ...
def MHEffect_GetVectorZ(eff: effect) -> float:
    """获取方向向量Z坐标
    向量形式. (1, 0, 0) 表示初始方向 (正东)
    已归一化
    参数:
    * eff: 特效"""
    ...
def MHEffect_SetMirror(eff: effect, axis: int) -> None:
    """镜像操作
    参数:
    * eff: 特效
    * axis: 镜像轴 [参考 MemHack::MIRROR_AXIS]"""
    ...
def MHEffect_SetScale(eff: effect, scale: float) -> None:
    """设置缩放
    参数:
    * eff: 特效
    * scale: 缩放"""
    ...
def MHEffect_SetScaleEx(eff: effect, x: float, y: float, z: float) -> None:
    """设置三轴缩放
    参数:
    * eff: 特效
    * x: x轴缩放
    * y: y轴缩放
    * z: z轴缩放"""
    ...
def MHEffect_SetParticleScale(eff: effect, scale: float) -> None:
    """设置粒子缩放
    多次设置会乘算叠加
    参数:
    * eff: 特效
    * scale: 粒子缩放"""
    ...
def MHEffect_ResetMatrix(eff: effect) -> None:
    """重置变换
    方向和大小重置到初始状态
    参数:
    * eff: 特效"""
    ...
def MHEffect_SetModel(eff: effect, model_path: str, flag: bool) -> None:
    """设置模型
    参数:
    * eff: 特效
    * model_path: 模型
    * flag: 参数 (作用未知)"""
    ...
def MHEffect_SetTeamColor(eff: effect, color: playercolor) -> None:
    """设置队伍颜色
    参数:
    * eff: 特效
    * color: 队伍颜色 [参考 commom::playercolor]"""
    ...
def MHEffect_SetTeamGlow(eff: effect, glow: playercolor) -> None:
    """设置队伍光晕
    参数:
    * eff: 特效
    * glow: 队伍光晕 [参考 commom::playercolor]"""
    ...
def MHEffect_Hide(eff: effect, is_hide: bool) -> None:
    """隐藏
    参数:
    * eff: 特效
    * is_hide: 是否隐藏"""
    ...
def MHEffect_IsHidden(eff: effect) -> bool:
    """被隐藏
    参数:
    * eff: 特效"""
    ...
def MHEffect_SetAlpha(eff: effect, alpha: int) -> None:
    """设置透明度
    取值范围0~255
    参数:
    * eff: 特效
    * alpha: 透明度"""
    ...
def MHEffect_SetColor(eff: effect, color: int) -> None:
    """设置颜色
    参数:
    * eff: 特效
    * color: 颜色 (ARGB16进制颜色代码)"""
    ...
def MHEffect_SetColorEx(eff: effect, alpha: int, red: int, green: int, blue: int) -> None:
    """设置颜色 (ARGB)
    颜色值的取值范围与物编中相同
    参数:
    * eff: 特效
    * alpha: 透明度
    * red: 红色值
    * green: 绿色值
    * blue: 蓝色值"""
    ...
def MHEffect_SetAnimation(eff: effect, index: int, rarity: int) -> None:
    """播放动画
    参数:
    * eff: 特效
    * index: 动画
    * rarity: 概率 (0: 普通概率, 1: 罕见概率)"""
    ...
def MHEffect_SetAnimationByName(eff: effect, name: str, attachment: str) -> None:
    """播放动画 (按名字)
    参数:
    * eff: 特效
    * name: 动画
    * attachment: 附加链接动画名"""
    ...
def MHEffect_SetAnimationByType(eff: effect, anim_type: int, looping: bool) -> None:
    """播放动画 (按类型)
    参数:
    * eff: 特效
    * anim_type: 动画类型 [参考 MemHack::ANIM_TYPE]
    * looping: 是否循环"""
    ...
def MHEffect_GetAnimationProgress(eff: effect) -> float:
    """获取动画进度
    参数:
    * eff: 特效
    返回值:
    * real (0~1)"""
    ...
def MHEffect_SetAnimationProgress(eff: effect, progress: float) -> None:
    """设置动画进度
    取值范围0~1
    参数:
    * eff: 特效
    * progress: 动画进度"""
    ...
def MHEffect_SetTimeScale(eff: effect, scale: float) -> None:
    """设置动画速度
    取值范围0~1
    参数:
    * eff: 特效
    * scale: 动画速度"""
    ...
def MHEffect_BindToWidget(eff: effect, target: widget, attach_name: str) -> None:
    """绑定到单位
    参数:
    * eff: 特效
    * target: 目标单位/物品/可破坏物
    * attach_name: 附加点"""
    ...
def MHEffect_BindToEffect(eff: effect, target: effect, attach_name: str) -> None:
    """绑定到特效
    参数:
    * eff: 特效
    * target: 目标特效
    * attach_name: 附加点"""
    ...
def MHEffect_BindToFrame(eff: effect, frame: int, attach_name: str) -> None:
    """绑定到Frame
    仅支持CSpriteFrame和CPortraitButton
    参数:
    * eff: 特效
    * frame: 目标Frame
    * attach_name: 附加点"""
    ...
def MHEffect_Unbind(eff: effect) -> None:
    """从物体上解绑
    参数:
    * eff: 解绑"""
    ...
def MHEffect_EnumInRange(x: float, y: float, range: float, callback: code) -> None:
    """选取特效做动作
    参数:
    * x: 圆心x
    * y: 圆心y
    * range: 选取半径
    * callback: 回调函数"""
    ...
def MHEffect_EnumInRangeEx(x: float, y: float, range: float, func_name: str) -> None:
    """选取特效做动作
    参数:
    * x: 圆心x
    * y: 圆心y
    * range: 选取半径
    * callback: 回调函数名"""
    ...
def MHEffect_GetEnumEffect() -> effect:
    """获取选取的特效
    在选取特效做动作中, 指代被选取的特效"""
    ...
def MHEffect_ForceRender(eff: effect, is_force: bool) -> None:
    """强制渲染
    可以强制渲染大模型特效, 即使特效中心不在屏幕内也能渲染
    仅支持没有绑定到物体的特效
    参数:
    * eff: 特效
    * is_force: 是否强制渲染"""
    ...
def MHEffect_SwitchRender(is_render: bool) -> None:
    """开关特效渲染
    填false即可停止渲染所有非绑定的特效
    参数:
    * is_render: 是否渲染"""
    ...
def MHEffect_SwitchExclude(eff: effect, is_exclude: bool) -> None:
    """除外特效渲染
    指 开关特效渲染 关闭后仍然渲染的特效
    参数:
    * eff: 继续渲染的特效
    * is_exclude: 是否渲染"""
    ...
def MHEvent_GetId() -> int:
    """事件ID
    仅支持MH的事件"""
    ...
def MHEvent_GetUnit() -> unit:
    """事件单位
    仅支持MH的事件"""
    ...
def MHEvent_SetUnit(u: unit) -> None:
    """设置事件单位
    仅支持MH的部分事件
    参数:
    * u: 事件单位"""
    ...
def MHEvent_GetAbility() -> int:
    """事件技能
    仅支持MH的事件"""
    ...
def MHEvent_SetAbility(aid: int) -> None:
    """设置事件技能
    仅支持MH的部分事件
    参数:
    * aid: 事件技能"""
    ...
def MHEvent_GetItem() -> item:
    """事件物品
    仅支持MH的事件"""
    ...
def MHEvent_SetItem(it: item) -> None:
    """设置事件物品
    仅支持MH的部分事件
    参数:
    * it: 事件物品"""
    ...
def MHEvent_GetPlayer() -> player:
    """事件玩家
    仅支持MH的事件"""
    ...
def MHEvent_SetPlayer(p: player) -> None:
    """设置事件玩家
    仅支持MH的部分事件
    参数:
    * p: 事件玩家"""
    ...
def MHEvent_GetMissile() -> int:
    """事件投射物
    仅支持MH的事件"""
    ...
def MHEvent_SetMissile(order: int) -> None:
    """设置事件投射物
    仅支持MH的部分事件
    参数:
    * order: 事件投射物"""
    ...
def MHEvent_GetOrder() -> int:
    """事件命令
    仅支持MH的事件"""
    ...
def MHEvent_SetOrder(order: int) -> None:
    """设置事件命令
    仅支持MH的部分事件
    参数:
    * order: 事件命令"""
    ...
def MHEvent_GetKey() -> int:
    """事件按键
    仅支持MH的事件"""
    ...
def MHEvent_SetKey(key: int) -> None:
    """设置事件按键
    仅支持MH的部分事件
    参数:
    * key: 事件按键"""
    ...
def MHEvent_GetFrame() -> int:
    """事件Frame
    仅支持MH的事件"""
    ...
def MHEvent_SetFrame(frame: int) -> None:
    """设置事件Frame
    仅支持MH的部分事件
    参数:
    * frame: 事件Frame"""
    ...
def MHFrame_Create(base_frame: str, parent_frame: int, priority: int, id: int) -> int:
    """创建Frame
    模板填fdf文件中的模板名称
    参数:
    * base_frame: 模板
    * parent_frame: 父级
    * priority: 优先级
    * id: ID"""
    ...
def MHFrame_CreateEx(type_name: str, name: str, base_frame: str, parent_frame: int, priority: int, id: int) -> int:
    """创建Frame (按类型)
    类型填fdf关键字中的类型名. 名字可自定义. 模板可空
    参数:
    * type_name: frame类型
    * name: 名称
    * base_frame: 模板
    * parent_frame: 父级
    * priority: 优先级
    * id: ID"""
    ...
def MHFrame_CreateSimple(base_frame: str, parent_frame: int, id: int) -> int:
    """创建SimpleFrame
    模板填fdf文件中的模板名称
    参数:
    * base_frame: 模板
    * parent_frame: 父级
    * id: ID"""
    ...
def MHFrame_CreatePortrait(parent_frame: int) -> int:
    """创建PortraitButton
    原生大头像, 可用来显示模型
    参数:
    * parent_frame: 父级"""
    ...
def MHFrame_CreateSimpleTexture(parent_frame: int) -> int:
    """创建SimpleTexture
    该类型的Frame不能有子级
    参数:
    * parent_frame: 父级"""
    ...
def MHFrame_CreateSimpleFontString(parent_frame: int) -> int:
    """创建SimpleFontString
    该类型的Frame不能有子级
    参数:
    * parent_frame: 父级"""
    ...
def MHFrame_GetByName(name: str, id: int) -> int:
    """按名字查找Frame
    只能搜索fdf文件中的frame
    参数:
    * name: 名字
    * id: id"""
    ...
def MHFrame_GetUnderCursor() -> int:
    """获取鼠标指向的Frame"""
    ...
def MHFrame_LoadTOC(file_path: str) -> None:
    """加载TOC文件
    参数:
    * file_path: 文件路径"""
    ...
def MHFrame_Destroy(frame: int) -> None:
    """删除Frame
    参数:
    * frame: frame"""
    ...
def MHFrame_Update(frame: int) -> None: ...
def MHFrame_Click(frame: int) -> None:
    """点击Frame
    参数:
    * frame: frame"""
    ...
def MHFrame_GetParent(frame: int) -> int:
    """获取父级
    参数:
    * frame: frame"""
    ...
def MHFrame_SetParent(frame: int, parent_frame: int) -> None:
    """设置父级
    参数:
    * frame: frame
    * parent_frame: 父级"""
    ...
def MHFrame_GetChildCount(frame: int) -> int:
    """获取子级数量
    参数:
    * frame: frame"""
    ...
def MHFrame_GetChild(frame: int, index: int) -> int:
    """获取子级
    序号从1开始
    参数:
    * frame: frame
    * index: 序号"""
    ...
def MHFrame_GetName(frame: int) -> str:
    """获取名字
    参数:
    * frame: frame"""
    ...
def MHFrame_Hide(frame: int, is_hide: bool) -> None:
    """隐藏
    参数:
    * frame: frame
    * is_hide: 是否隐藏"""
    ...
def MHFrame_IsHidden(frame: int) -> bool:
    """被隐藏
    参数:
    * frame: frame"""
    ...
def MHFrame_Disable(frame: int, is_disable: bool) -> None:
    """禁用
    参数:
    * frame: frame
    * is_disable: 是否禁用"""
    ...
def MHFrame_GetLayerStyle(frame: int) -> int:
    """获取Layer样式
    参数:
    * frame: frame
    返回值:
    * integer [参考 MemHack::LAYER_STYLE]"""
    ...
def MHFrame_SetLayerStyle(frame: int, style: int) -> None:
    """设置Layer样式
    参数:
    * frame: frame
    * style: 样式 [参考 MemHack::LAYER_STYLE]"""
    ...
def MHFrame_SetPriority(frame: int, priority: int) -> None:
    """设置优先级
    参数:
    * frame: frame
    * priority: 优先级"""
    ...
def MHFrame_SetAlpha(frame: int, alpha: int) -> None:
    """设置透明度
    参数:
    * frame: frame
    * alpha: 透明度"""
    ...
def MHFrame_GetPointType(frame: int, point: int) -> int:
    """获取锚点类型
    参数:
    * frame: frame
    * point: 锚点 [参考 MemHack::ANCHOR]
    返回值:
    * integer [参考 MemHack::FRAME_POINT]"""
    ...
def MHFrame_SetAbsolutePoint(frame: int, point: int, x: float, y: float) -> None:
    """设置绝对锚点
    xy为屏幕坐标, 左下角为坐标原点
    参数:
    * frame: frame
    * point: anchor [参考 MemHack::ANCHOR]
    * x: x坐标
    * y: y坐标"""
    ...
def MHFrame_GetAbsolutePointX(frame: int, point: int) -> float: ...
def MHFrame_GetAbsolutePointY(frame: int, point: int) -> float: ...
def MHFrame_SetRelativePoint(frame: int, point: int, relative_frame: int, relative_point: int, x: float, y: float) -> None:
    """设置相对锚点
    xy为屏幕坐标, 左下角为坐标原点
    参数:
    * frame: frame
    * point: 锚点 [参考 MemHack::ANCHOR]
    * relative_frame: 相对frame
    * relative_point: 相对锚点 [参考 MemHack::ANCHOR]
    * x: x坐标
    * y: y坐标"""
    ...
def MHFrame_GetRelativeFrame(frame: int, point: int) -> int:
    """获取相对锚点的Frame
    参数:
    * frame: frame
    * point: anchor"""
    ...
def MHFrame_GetRelativePoint(frame: int, point: int) -> int:
    """获取相对锚点
    参数:
    * frame: frame
    * point: anchor
    返回值:
    * integer [参考 MemHack::ANCHOR]"""
    ...
def MHFrame_GetRelativePointX(frame: int, point: int) -> float: ...
def MHFrame_GetRelativePointY(frame: int, point: int) -> float: ...
def MHFrame_SetAllPoints(frame: int, relative_frame: int) -> None:
    """设置所有锚点
    参数:
    * frame: frame
    * relative_frame: 相对frame"""
    ...
def MHFrame_ClearAllPoints(frame: int) -> None:
    """清除所有锚点
    参数:
    * frame: frame"""
    ...
def MHFrame_InFrame(x: float, y: float, frame: int) -> bool:
    """点在frame内
    xy为屏幕坐标
    参数:
    * x: 点的x坐标
    * y: 点的y坐标
    * frame: frame"""
    ...
def MHFrame_GetBorderBottom(frame: int) -> float:
    """获取下边界坐标
    参数:
    * frame: frame"""
    ...
def MHFrame_GetBorderLeft(frame: int) -> float:
    """获取左边界坐标
    参数:
    * frame: frame"""
    ...
def MHFrame_GetBorderTop(frame: int) -> float:
    """获取上边界坐标
    参数:
    * frame: frame"""
    ...
def MHFrame_GetBorderRight(frame: int) -> float:
    """获取右边界坐标
    参数:
    * frame: frame"""
    ...
def MHFrame_SetWidth(frame: int, width: float) -> None:
    """设置宽度
    参数:
    * frame: frame
    * width: 宽度"""
    ...
def MHFrame_GetWidth(frame: int) -> float:
    """获取宽度
    参数:
    * frame: frame"""
    ...
def MHFrame_SetHeight(frame: int, height: float) -> None:
    """设置高度
    参数:
    * frame: frame
    * height: 高度"""
    ...
def MHFrame_GetHeight(frame: int) -> float:
    """获取高度
    参数:
    * frame: frame"""
    ...
def MHFrame_SetSize(frame: int, width: float, height: float) -> None:
    """设置尺寸
    参数:
    * frame: frame
    * width: 宽度
    * height: 高度"""
    ...
def MHFrame_SetScale(frame: int, scale: float) -> None:
    """设置缩放
    参数:
    * frame: frame
    * scale: 缩放大小"""
    ...
def MHFrame_SetColor(frame: int, color: int) -> None:
    """设置颜色 (Hex)
    仅支持CSimpleFontString, CSimpleTexture和CTextFrame
    参数:
    * frame: frame
    * color: 颜色 (ARGB16进制颜色代码)"""
    ...
def MHFrame_SetColorEx(frame: int, alpha: int, red: int, green: int, blue: int) -> None:
    """设置颜色 (ARGB)
    仅支持CSimpleFontString, CSimpleTexture和CTextFrame
    参数:
    * frame: frame
    * alpha: 颜色
    * red: 红色值
    * green: 绿色值
    * blue: 蓝色值"""
    ...
def MHFrame_SetTexture(frame: int, texture_path: str, is_tile: bool) -> None:
    """设置贴图
    仅支持CBackdropFrame, CSimpleTexture, CCommandButton和CSimpleStatusBar
    参数:
    * frame: frame
    * texture_path: 贴图文件路径
    * is_tile: 是否平铺"""
    ...
def MHFrame_SetModel(frame: int, model_path: str, model_type: int, flag: int) -> None:
    """设置模型
    仅支持CModelFrame, CSpriteFrame和CStatBar
    参数:
    * frame: frame
    * model_path: 贴图文件路径
    * model_type: 模型类型 (作用未知)
    * flag: 参数 (作用未知)"""
    ...
def MHFrame_SetFont(frame: int, font_path: str, height: float, flag: int) -> None:
    """设置字体
    仅支持CTextFrame, CEditBox, CSimpleFontString和CSimpleMessageFrame
    参数:
    * frame: frame
    * font_path: 字体文件路径
    * height: 字体大小
    * text_type: 文本类型 [参考 MemHack::TEXT_TYPE]"""
    ...
def MHFrame_SetFontHeight(frame: int, height: float) -> None:
    """设置字体大小
    需要先设置字体才行
    仅支持CTextFrame和CSimpleFontString
    参数:
    * frame: frame
    * height: 字体大小"""
    ...
def MHFrame_SetText(frame: int, text: str) -> None:
    """设置文本
    仅支持CEditBox, CSlashChatBox, CGlueEditBoxWar3, CSimpleFontString, CTextArea, CTextFrame, CTextButtonFrame, CTimerTextFrame和CGlueTextButtonWar3
    参数:
    * frame: frame
    * text: 文本"""
    ...
def MHFrame_GetText(frame: int) -> str:
    """获取文本
    仅支持CEditBox, CSimpleFontString, CTextArea和CTextFrame
    参数:
    * frame: frame"""
    ...
def MHFrame_SetTextLimit(frame: int, length: int) -> None:
    """设置文本限制
    仅支持CEditBox和CSimpleFontString
    参数:
    * frame: frame
    * limit: 字数限制"""
    ...
def MHFrame_GetTextLimit(frame: int) -> int:
    """获取文本限制
    仅支持CEditBox和CSimpleFontString
    参数:
    * frame: frame
    返回值:
    * integer (字数限制)"""
    ...
def MHFrame_SetTextAlign(frame: int, vertex_align: int, horizon_align: int) -> None:
    """设置文本对齐
    仅支持CSimpleFontString, CTextFrame和CSimpleMessageFrame
    参数:
    * frame: frame
    * vertex_align: 垂直对齐 [参考 MemHack::TEXT_VERTEX_ALIGN]
    * horizon_align: 水平对齐 [参考 MemHack::TEXT_HORIZON_ALIGN]"""
    ...
def MHFrame_SetValue(frame: int, value: float) -> None:
    """设置数值
    进度条之类的数值, 取值范围0~1
    仅支持CSlider, CSimpleStatusBar和CStatBar
    参数:
    * frame: frame
    * value: 数值"""
    ...
def MHFrame_GetValue(frame: int) -> float:
    """获取数值
    进度条之类的数值, 取值范围0~1
    仅支持CSlider, CSimpleStatusBar和CStatBar
    参数:
    * frame: frame"""
    ...
def MHFrame_SetLimit(frame: int, max_limit: float, min_limit: float) -> None:
    """设置数值限制
    进度条之类的数值
    仅支持CSlider, CSimpleStatusBar和CStatBar
    参数:
    * frame: frame
    * max_limit: 最大数值
    * min_limit: 最小数值"""
    ...
def MHFrame_CageMouse(frame: int, flag: bool) -> None:
    """限制鼠标
    参数:
    * frame: frame
    * is_lock: 是否限制"""
    ...
def MHFrame_GetSimpleButtonTexture(button_frame: int, state: int) -> int:
    """获取贴图 (CSimpleButton)
    返回一个CSimpleTexture
    参数:
    * button_frame: 贴图
    * state: 状态 [参考 MemHack::SIMPLE_BUTTON_STATE]"""
    ...
def MHFrame_GetSimpleButtonAdditiveFrame(button_frame: int) -> int:
    """获取附加显示物 (CSimpleButton)
    指鼠标指向按钮时附加显示的frame, 例如鼠标指向顶部按钮时会显示其高光贴图
    参数:
    * button_frame: frame"""
    ...
def MHFrame_SetSimpleButtonState(button_frame: int, state: int) -> None:
    """设置状态 (CSimpleButton)
    仅支持CSimpleButton
    参数:
    * button_frame: frame
    * state: 状态 [参考 MemHack::SIMPLE_BUTTON_STATE]"""
    ...
def MHFrame_GetSimpleTextureBlendMode(texture_frame: int) -> blendmode:
    """获取混合模式 (CSimpleTexture)
    参数:
    * texture_frame: 混合模式
    返回值:
    * blendmode [参考 common::blendmode]"""
    ...
def MHFrame_GetSimpleTextureBlendModeInt(texture_frame: int) -> int:
    """获取混合模式 (整数) (CSimpleTexture)
    参数:
    * texture_frame: 混合模式
    返回值:
    * integer [参考 common::blendmode]"""
    ...
def MHFrame_SetSimpleTextureBlendMode(texture_frame: int, blend_mode: blendmode) -> None:
    """设置混合模式 (CSimpleTexture)
    仅支持CSimpleButton
    参数:
    * texture_frame: 设置
    * blend_mode: 混合模式 [参考 common::blendmode]"""
    ...
def MHFrame_AddTextAreaText(text_area: int, text: str) -> None:
    """添加文本 (CTextArea)
    仅支持CTextArea
    参数:
    * text_area: frame
    * text: 文本"""
    ...
def MHFrame_GetSpriteX(frame: int) -> float:
    """获取模型X坐标
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame"""
    ...
def MHFrame_GetSpriteY(frame: int) -> float:
    """获取模型Y坐标
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame"""
    ...
def MHFrame_GetSpriteZ(frame: int) -> float:
    """获取模型Z坐标
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame"""
    ...
def MHFrame_SetSpriteX(frame: int, x: float) -> None:
    """设置模型X坐标
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * x: x坐标"""
    ...
def MHFrame_SetSpriteY(frame: int, y: float) -> None:
    """设置模型Y坐标
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * y: y坐标"""
    ...
def MHFrame_SetSpriteZ(frame: int, z: float) -> None:
    """设置模型Z坐标
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * z: z坐标"""
    ...
def MHFrame_SetSpritePosition(frame: int, x: float, y: float, z: float) -> None:
    """设置模型三轴坐标
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * x: x坐标
    * y: y坐标
    * z: z坐标"""
    ...
def MHFrame_SetSpriteRoll(frame: int, roll: float) -> None:
    """设置模型横滚角
    绕X轴转角
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * roll: 横滚角 (角度)"""
    ...
def MHFrame_SetSpritePitch(frame: int, pitch: float) -> None:
    """设置模型俯仰角
    绕Y轴转角
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * pitch: 俯仰角 (角度)"""
    ...
def MHFrame_SetSpriteYaw(frame: int, yaw: float) -> None:
    """设置模型偏航角
    绕Z轴转角
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * yaw: 偏航角"""
    ...
def MHFrame_SetSpriteScale(sprite_frame: int, scale: float) -> None:
    """设置模型缩放
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * sprite_frame: frame
    * scale: 缩放大小"""
    ...
def MHFrame_SetSpriteScaleEx(sprite_frame: int, x_scale: float, y_scale: float, z_scale: float) -> None:
    """设置模型三轴缩放
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * sprite_frame: frame
    * x_scale: x轴缩放
    * y_scale: y轴缩放
    * z_scale: z轴缩放"""
    ...
def MHFrame_SetSpriteColor(frame: int, color: float) -> None:
    """设置模型颜色
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * color: 颜色 (ARGB16进制颜色代码)"""
    ...
def MHFrame_SetSpriteAnimation(frame: int, anim: str, attach: str) -> None:
    """设置模型动画
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * anim: 动画
    * attach: 附加动画名"""
    ...
def MHFrame_SetSpriteAnimationProgress(frame: int, progress: float) -> None:
    """设置模型动画进度
    取值范围0~1
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * progress: 进度"""
    ...
def MHFrame_SetSpriteTexture(frame: int, texture: str, id: int) -> None:
    """设置模型贴图
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    * texture: 贴图路径
    * id: 可替换贴图ID"""
    ...
def MHFrame_GetSpriteAnimationProgress(frame: int) -> float:
    """获取模型动画进度
    仅对CSpriteFrame和CPortraitButton有效
    参数:
    * frame: frame
    返回值:
    * real (0~1)"""
    ...
def MHFrame_SetPortraitModel(frame: int, model: str, color: playercolor) -> None:
    """设置肖像模型
    仅对CPortraitButton有效
    参数:
    * frame: frame
    * model: 模型路径
    * color: 队伍颜色 [参考 commom::playercolor]"""
    ...
def MHFrame_SetPortraitCameraPosition(frame: int, x: float, y: float, z: float) -> None:
    """设置肖像镜头位置
    仅对CPortraitButton有效
    参数:
    * frame: frame
    * x: 镜头x坐标
    * y: 镜头y坐标
    * z: 镜头z坐标"""
    ...
def MHFrame_SetPortraitCameraFocus(frame: int, x: float, y: float, z: float) -> None:
    """设置肖像镜头焦点
    仅对CPortraitButton有效
    参数:
    * frame: frame
    * x: 焦点x坐标
    * y: 焦点y坐标
    * z: 焦点z坐标"""
    ...
def MHFrame_SetScreenLimit(is_limit: bool) -> bool:
    """设置Frame屏幕限制
    参数:
    * is_limit: 是否限制在屏幕内"""
    ...
def MHFrameEvent_Register(trig: trigger, frame: int, event_id: int) -> None:
    """注册 本地Frame 事件
    同一个frame的同一事件只能注册一次
    该事件不可注销, 异步事件仅支持逆天触发器!
    参数:
    * trig: 触发器
    * frame: frame
    * event_id: 事件ID [参考 MemHack::EVENT_ID]"""
    ...
def MHFrameEvent_Remove(trig: trigger, frame: int, event_id: int) -> bool: ...
def MHFrameEvent_RemoveAll(frame: int) -> bool: ...
def MHFrame_BindToUnit(frame: int, u: unit) -> bool:
    """绑定到单位头顶
    参数:
    * frame: frame
    * u: 目标单位"""
    ...
def MHFrame_UnbindFrame(frame: int) -> bool:
    """取消绑定
    参数:
    * frame: 已绑定的frame"""
    ...
def MHFrame_UnbindUnit(u: unit) -> bool:
    """取消绑定
    参数:
    * u: 被绑定的单位"""
    ...
def MHGame_GetMemoryUsage() -> int:
    """获取当前内存使用量
    返回值:
    * integer (bytes)"""
    ...
def MHGame_GetMemoryMaxUsage() -> int:
    """获取最大内存使用量
    返回值:
    * integer (bytes)"""
    ...
def MHGame_GetGameVersion() -> str:
    """获取游戏版本"""
    ...
def MHGame_GetPluginVersion() -> str:
    """获取插件版本"""
    ...
def MHGame_GetMapName() -> str:
    """获取地图名字"""
    ...
def MHGame_GetMapDescription() -> str:
    """获取地图描述"""
    ...
def MHGame_GetMapPath() -> str:
    """获取地图路径
    返回值:
    * string (相对路径)"""
    ...
def MHGame_GetCheatFlag() -> int:
    """获取作弊标志
    返回值:
    * integer (Bitset) [参考 MemHack::CHEAT_FLAG]"""
    ...
def MHGame_SetCheatFlag(flag: int) -> None:
    """设置作弊标志
    局域网下依然有效
    参数:
    * flag: 作弊标志 (Bitset) [参考 MemHack::CHEAT_FLAG]"""
    ...
def MHGame_IsCheatFlag(flag: int) -> bool:
    """判定作弊标志
    参数:
    * flag: 作弊标志 (Bitset) [参考 MemHack::CHEAT_FLAG]"""
    ...
def MHGame_CheckInherit(child_id: int, parent_id: int) -> bool:
    """检查继承关系
    例如 '+w3u'(单位) 继承自 '+w3w'(Widget)
    所有的被动技能都继承自 'APas'
    参数:
    * child_id: 子ID
    * parent_id: 父ID"""
    ...
def MHGame_GetCode(func_name: str) -> code:
    """获取code
    参数:
    * func_name: 函数名"""
    ...
def MHGame_ExecuteCode(c: code) -> int:
    """执行函数
    执行一个jass函数, 可异步
    参数:
    * c: 函数 (不可有参数)"""
    ...
def MHGame_ExecuteCodeEx(c: int) -> int:
    """执行函数
    执行一个jass函数, 可异步
    参数:
    * c: 函数 (不可有参数, C2I后的整数)"""
    ...
def MHGame_ExecuteFunc(func_name: str) -> int:
    """执行函数
    执行一个jass函数, 可异步
    参数:
    * func_name: 函数名 (不可有参数)"""
    ...
def MHGame_RemoveModelCache(model_path: str) -> None:
    """删除模型缓存
    参数:
    * model_path: 模型路径"""
    ...
def MHGame_GetAxisZ(x: float, y: float) -> float:
    """获取Z轴坐标
    注意可通行可破坏物会因为当前播放的动画改变所在点Z轴高度, 不同客户端之间可破坏物动画不同步
    参数:
    * x: 坐标x
    * y: 坐标y"""
    ...
def MHGame_IsLan() -> bool:
    """是局域网游戏"""
    ...
def MHGame_IsReplay() -> bool:
    """是录像模式
    不能判定网易的录像"""
    ...
def MHGameStartEvent_Register(trig: trigger) -> None:
    """注册 游戏开始 事件
    该事件不可注销
    指所有玩家加载完毕进入地图的一瞬间
    参数:
    * trig: 触发器"""
    ...
def MHGameTickEvent_Register(trig: trigger) -> None:
    """注册 游戏Tick 事件
    该事件不可注销
    魔兽的同步帧
    参数:
    * trig: 触发器"""
    ...
def MHGameTickEvent_GetStamp() -> int:
    """获取同步帧经过的时间戳
    响应 游戏Tick 事件"""
    ...
def MHGameStopEvent_Register(trig: trigger) -> None:
    """注册 游戏停止 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHGameExitEvent_Register(trig: trigger) -> None:
    """注册 游戏退出 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHGameDesyncEvent_Register(trig: trigger) -> None: ...
def MHUI_GetGameUI() -> int:
    """获取游戏UI"""
    ...
def MHUI_GetConsoleUI() -> int:
    """获取控制台UI"""
    ...
def MHUI_GetConsoleTexture(index: int) -> int:
    """获取控制台贴图
    参数:
    * index: 序号 (1~9)
    返回值:
    * integer (CSimpleTexture)"""
    ...
def MHUI_GetResourceBarTexture(index: int) -> int:
    """获取资源栏贴图
    参数:
    * index: 序号 (1~3)
    返回值:
    * integer (CSimpleTexture)"""
    ...
def MHUI_GetUberToolTip() -> int:
    """获取提示工具
    该Frame的右下锚点跟随控制台的右下锚点偏移 (0, 0.1625)"""
    ...
def MHUI_GetUberToolTipTarget() -> int:
    """获取提示工具对应的Frame
    指代提示工具对应的Frame
    年代久远我也忘了这玩意儿干嘛的了"""
    ...
def MHUI_GetUberToolTipIcon(index: int) -> int:
    """获取提示工具图标
    指代提示工具对应的按钮
    年代久远我也忘了这玩意儿干嘛的了
    参数:
    * index: 序号"""
    ...
def MHUI_GetUnitTip() -> int:
    """获取物体头顶提示
    该Frame的底部锚点跟随单位血条的顶部锚点偏移 (0, 0.002)"""
    ...
def MHUI_GetWorldFrameWar3() -> int:
    """获取GWorldFrameWar3"""
    ...
def MHUI_GetBuildFrame() -> int:
    """获取建造指示器"""
    ...
def MHUI_GetTimeIndicator() -> int:
    """获取时钟
    返回值:
    * integer (CSpriteFrame)"""
    ...
def MHUI_GetInventoryText() -> int:
    """获取物品栏文本
    物品栏那三个字
    返回值:
    * integer (CSimpleFontString)"""
    ...
def MHUI_GetInventoryCover() -> int:
    """获取物品栏遮罩
    对于没有物品栏的单位就会显示遮罩而非物品栏
    返回值:
    * integer (CSimpleFrame)"""
    ...
def MHUI_GetInventoryTexture() -> int:
    """获取物品栏遮罩贴图
    返回值:
    * integer (CSimpleTexture)"""
    ...
def MHUI_GetBuffBar() -> int:
    """获取状态栏
    该Frame的8个子级即为魔法效果图标"""
    ...
def MHUI_GetBuffBarText() -> int:
    """获取状态栏文本
    状态那俩个字加一个冒号
    返回值:
    * integer (CSimpleFontString)"""
    ...
def MHUI_GetBuffIndicator(index: int) -> int:
    """获取状态栏指示器
    魔法效果图标
    参数:
    * index: 序号 (1~8)"""
    ...
def MHUI_GetUpperButtonBar() -> int:
    """获取顶部按钮栏
    该Frame的4个子级即为4个顶部按钮"""
    ...
def MHUI_GetMiniMap() -> int:
    """获取小地图"""
    ...
def MHUI_UpdateMiniMap(min_x: float, min_y: float, max_x: float, max_y: float) -> bool:
    """刷新小地图
    可刷新小地图的贴图和点击框, 坐标为屏幕坐标
    参数:
    * min_x: 左下角x坐标
    * min_y: 左下角y坐标
    * max_x: 右上角x坐标
    * max_y: 右上角y坐标"""
    ...
def MHUI_GetMiniMapSignalButton() -> int:
    """获取小地图信号按钮
    返回值:
    * integer (CSimpleButton)"""
    ...
def MHUI_GetMiniMapTerrainButton() -> int:
    """获取小地图地形按钮
    返回值:
    * integer (CSimpleButton)"""
    ...
def MHUI_GetMiniMapColorButton() -> int:
    """获取小地图队伍颜色按钮
    返回值:
    * integer (CSimpleButton)"""
    ...
def MHUI_GetMiniMapCreepButton() -> int:
    """获取小地图生物营地按钮
    返回值:
    * integer (CSimpleButton)"""
    ...
def MHUI_GetMiniMapFormationButton() -> int:
    """获取小地图队形按钮
    返回值:
    * integer (CSimpleButton)"""
    ...
def MHUI_GetCommandBar() -> int:
    """获取命令按钮栏
    包括物品栏和技能栏"""
    ...
def MHUI_GetSkillBarButton(index: int) -> int:
    """获取技能栏按钮
    参数:
    * index: 序号 (1~12)
    返回值:
    * integer (CCommandButton)"""
    ...
def MHUI_GetSkillBarButtonEx(x: int, y: int) -> int:
    """获取技能栏按钮Ex
    坐标取值范围与物编一致
    参数:
    * x: x坐标
    * y: y坐标
    返回值:
    * integer (CCommandButton)"""
    ...
def MHUI_GetItemBarButton(index: int) -> int:
    """获取物品栏的按钮
    参数:
    * index: 序号 (1~6)
    返回值:
    * integer (CCommandButton)"""
    ...
def MHUI_GetHeroBar() -> int:
    """获取英雄按钮栏"""
    ...
def MHUI_GetHeroBarButton(index: int) -> int:
    """获取英雄按钮栏按钮
    参数:
    * index: 序号 (1~7)
    返回值:
    * integer (CCommandButton)"""
    ...
def MHUI_GetHeroButtonHPBar(hero_button: int) -> int:
    """获取英雄按钮血条
    参数:
    * hero_button: 英雄按钮
    返回值:
    * integer (CStatBar)"""
    ...
def MHUI_GetHeroButtonMPBar(hero_button: int) -> int:
    """获取英雄按钮蓝条
    参数:
    * hero_button: 英雄按钮
    返回值:
    * integer (CStatBar)"""
    ...
def MHUI_GetHeroButtonSubscriptFrame(hero_button: int) -> int:
    """获取英雄按钮下标方框
    参数:
    * hero_button: 英雄按钮
    返回值:
    * integer (CSimpleFrame)"""
    ...
def MHUI_GetHeroButtonSubscriptText(hero_button: int) -> int:
    """获取英雄按钮下标文本
    参数:
    * hero_button: 英雄按钮
    返回值:
    * integer (CSimpleFontString)"""
    ...
def MHUI_GetHeroButtonStreamer(hero_button: int) -> int:
    """获取英雄按钮流光模型
    参数:
    * hero_button: 英雄按钮
    返回值:
    * integer (CSpriteFrame)"""
    ...
def MHUI_GetPeonBar() -> int:
    """获取闲置农民按钮栏"""
    ...
def MHUI_GetPeonBarButton() -> int:
    """获取闲置农民按钮栏按钮
    返回值:
    * integer (CCommandButton)"""
    ...
def MHUI_GetPortraitButton() -> int:
    """获取肖像
    返回值:
    * integer (CPortraitButton)"""
    ...
def MHUI_GetPortraitButtonUnit() -> unit:
    """获取肖像单位
    即当前选择的单位"""
    ...
def MHUI_GetPortraitButtonHPText() -> int:
    """获取肖像的血量文本
    返回值:
    * integer (CSimpleFontString)"""
    ...
def MHUI_GetPortraitButtonMPText() -> int:
    """获取肖像的蓝量文本
    返回值:
    * integer (CSimpleFontString)"""
    ...
def MHUI_GetCursorFrame() -> int:
    """获取鼠标Frame
    返回值:
    * integer (CSpriteFrame)"""
    ...
def MHUI_SetCursorModel(model_path: str) -> None:
    """设置鼠标模型
    参数:
    * model_path: 模型路径"""
    ...
def MHUI_SetCursorItemIcon(texture_path: str) -> None:
    """设置鼠标物品贴图
    会直接改变鼠标动画变成拿起物品的状态
    参数:
    * texture_path: 贴图路径"""
    ...
def MHUI_GetChatEditBar() -> int:
    """获取聊天栏
    返回值:
    * integer (CChatEditBar)"""
    ...
def MHUI_IsChatEditBarOn() -> bool:
    """聊天栏打开"""
    ...
def MHUI_SendPlayerChat(p: player, msg: str, dur: float, channel: int) -> None:
    """模拟玩家聊天
    参数:
    * p: 来源玩家
    * msg: 消息文本
    * dur: 持续时间
    * channel: 聊天频道 [参考 MemHack::CHAT_CHANNEL]"""
    ...
def MHUI_SendChatMessage(msg: str, dur: float, color: int) -> None:
    """发送聊天信息
    参数:
    * msg: 消息文本
    * dur: 持续时间
    * color: 颜色 (ARGB16进制颜色代码)"""
    ...
def MHUI_SendErrorMessage(msg: str, dur: float, color: int) -> None:
    """发送错误信息
    配合播放错误音效和本地事件来可以达到自定义目标允许
    参数:
    * msg: 消息文本
    * dur: 持续时间
    * color: 颜色 (ARGB16进制颜色代码)"""
    ...
def MHUI_SendUpKeepMessage(msg: str, dur: float, color: int) -> None:
    """发送维修信息
    参数:
    * msg: 消息文本
    * dur: 持续时间
    * color: 颜色 (ARGB16进制颜色代码)"""
    ...
def MHUI_PlayNativeSound(label: str) -> None:
    """播放原生音效
    参数:
    * label: 标签 (参考War3.mpq中UI\\SoundInfo文件夹下的文件, 也可参考物编中的声音字段)"""
    ...
def MHUI_PlayErrorSound() -> None:
    """播放错误音效
    相当于MHUI_PlayNativeSound("InterfaceError")"""
    ...
def MHUI_DrawAttackSpeed(is_draw: bool) -> None:
    """绘制攻速
    启用后会在控制台攻击图标的提示工具中显示实际攻速
    参数:
    * is_draw: 是否绘制"""
    ...
def MHUI_DrawMoveSpeed(is_draw: bool) -> None:
    """绘制移速
    启用后会在控制台防御图标的提示工具中显示实际移速
    参数:
    * is_draw: 是否绘制"""
    ...
def MHUITickEvent_Register(trig: trigger) -> None:
    """注册 本地帧绘制 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHUIHPBarEvent_Register(trig: trigger) -> None:
    """注册 血条刷新 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHUIHPBarEvent_GetPoint() -> int: ...
def MHUIHPBarEvent_GetX() -> float:
    """获取血条的X偏移
    响应 血条刷新 事件
    返回值:
    * real (绝对锚点y坐标)"""
    ...
def MHUIHPBarEvent_SetX(x: float) -> None:
    """设置血条X偏移
    响应 血条刷新 事件
    参数:
    * x: x轴偏移 (绝对锚点)"""
    ...
def MHUIHPBarEvent_GetY() -> float:
    """获取血条的Y偏移
    响应 血条刷新 事件
    返回值:
    * real (绝对锚点y坐标)"""
    ...
def MHUIHPBarEvent_SetY(x: float) -> None:
    """设置血条Y偏移
    响应 血条刷新 事件
    绝对锚点
    参数:
    * y: y轴偏移 (绝对锚点)"""
    ...
def MHUIRenderEvent_Register(trig: trigger) -> None:
    """注册 预渲染 事件
    可在该事件中绘制自定义血条, 不会抖动
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHUI_EnableDrawMPBar(is_enable: bool) -> None:
    """绘制蓝条
    启用后会按照重置版的蓝条样式在单位头顶绘制蓝条
    参数:
    * is_enable: 是否开启"""
    ...
def MHUI_OnlyDrawAllyMPBar(is_only: bool) -> None:
    """仅绘制盟友蓝条
    参数:
    * is_only: 是否仅绘制盟友蓝条"""
    ...
def MHUI_MPBarDrawHeroLevel(is_draw: bool) -> None:
    """绘制英雄等级
    参数:
    * is_draw: 是否在蓝条旁绘制英雄等级"""
    ...
def MHUI_GetMPBarCount() -> int: ...
def MHUI_FixGarbled(is_enable: bool) -> None:
    """开启叠字修复
    并非窗口缩放
    参数:
    * is_enable: 开启叠字修复"""
    ...
def MHUIData_GetBuffIndicatorBuff(index: int) -> int:
    """获取状态指示器的Buff
    参数:
    * index: 序号 (取值范围1~8)"""
    ...
def MHUIData_GetTargetModeAbility() -> int:
    """获取CTargetMode的技能
    选择目标的时候该结构中会存储技能id"""
    ...
def MHUIData_GetTargetModeOrder() -> int:
    """获取CTargetMode的命令
    选择目标的时候该结构中会存储命令id"""
    ...
def MHUIData_GetTargetModeUnit() -> unit:
    """获取CTargetMode的目标单位
    选择目标的时候该结构中会存储目标单位"""
    ...
def MHUIData_GetTargetModeItem() -> item:
    """获取CTargetMode的目标物品
    选择目标的时候该结构中会存储目标物品"""
    ...
def MHUIData_GetTargetModeDest() -> destructable:
    """获取CTargetMode的目标可破坏物
    选择目标的时候该结构中会存储目标可破坏物"""
    ...
def MHUIData_GetTargetModeCastType() -> int:
    """获取CTargetMode的释放类型
    选取目标的时候该结构中会存储释放类型"""
    ...
def MHUIData_GetSelectModeUnit() -> unit: ...
def MHUIData_GetSelectModeItem() -> item: ...
def MHUIData_GetSelectModeDest() -> destructable: ...
def MHUIData_GetBuildFrameUnitId() -> int:
    """获取CBuildFrame的单位类型
    选择建造位置的时候该结构中会存储建筑的单位类型"""
    ...
def MHUIData_GetBuildFrameSpriteX() -> float:
    """获取CBuildFrame的模型坐标X
    选择建造位置的时候该结构中会存储建筑的模型坐标点X"""
    ...
def MHUIData_GetBuildFrameSpriteY() -> float:
    """获取CBuildFrame的模型坐标Y
    选择建造位置的时候该结构中会存储建筑的模型坐标点Y"""
    ...
def MHUIData_GetBuildFrameBuilder() -> unit:
    """获取CBuildFrame的建造者
    选择建造位置的时候该结构中会存储建筑的建造者"""
    ...
def MHUIData_GetBuildFrameBuildAbility() -> int:
    """获取CBuildFrame的建造技能
    选择建造位置的时候该结构中会存储建造者的建造技能"""
    ...
def MHUIData_GetCommandButtonCooldownFrame(command_button: int) -> int:
    """获取命令按钮的冷却模型
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮
    返回值:
    * integer (CSpriteFrame)"""
    ...
def MHUIData_GetCommandButtonStreamFrame(command_button: int) -> int:
    """获取命令按钮的流光模型
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮
    返回值:
    * integer (CSpriteFrame)"""
    ...
def MHUIData_GetCommandButtonAbility(command_button: int) -> int:
    """获取命令按钮的技能ID
    指技能栏/物品栏中的按钮
    CommandButton的AbilityId会有特殊情况, 以下情况时, OrderId为目标ID
    学习技能时			AbilityId = 'AHer';		OrderId = 要学习的技能ID
    购买单位时            AbilityId = 'Asel';		OrderId = 要购买的单位ID
    购买触发器添加的单位时 AbilityId = 'Asud';		OrderId = 要添加的单位ID
    购买中立物品时			AbilityId = 'Asei';		OrderId = 要购买的物品ID
    购买触发器添加的物品时 AbilityId = 'Asid';		OrderId = 要添加的物品ID
    购买友军物品时			AbilityId = 'Amai';		OrderId = 要购买的物品ID
    升级建筑时            AbilityId = 'Aupg';		OrderId = 升级后的建筑ID
    训练/研究时           AbilityId = 'Aque';		OrderId = 训练中的对象ID
    建造建筑时            AbilityId = 建造技能ID;	OrderId = 要建造的建筑ID
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonOrderId(command_button: int) -> int:
    """获取命令按钮的命令ID
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonCastType(command_button: int) -> int:
    """获取命令按钮的释放类型
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮
    返回值:
    * integer [参考 MemHack::ABILITY_CAST_TYPE]"""
    ...
def MHUIData_SetCommandButtonCastType(command_button: int, cast_type: int) -> None:
    """设置命令按钮的释放类型
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮
    * cast_type: 释放类型 [参考 MemHack::ABILITY_CAST_TYPE]"""
    ...
def MHUIData_GetCommandButtonItem(command_button: int) -> item:
    """获取命令按钮的物品
    指的物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonTip(command_button: int) -> str:
    """获取命令按钮的提示
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonUbertip(command_button: int) -> str:
    """获取命令按钮的扩展提示
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonGoldCost(command_button: int) -> int:
    """获取命令按钮的黄金消耗
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonLumberCost(command_button: int) -> int:
    """获取命令按钮的木材消耗
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonManaCost(command_button: int) -> int:
    """获取命令按钮的魔法消耗
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonFoodCost(command_button: int) -> int:
    """获取命令按钮的人口消耗
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonHotkey(command_button: int) -> int:
    """获取命令按钮的快捷键
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonX(command_button: int) -> int:
    """获取命令按钮的X坐标
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonY(command_button: int) -> int:
    """获取命令按钮的Y坐标
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_SetCommandButtonXY(command_button: int, x: int, y: int) -> None:
    """设置命令按钮的坐标
    指技能栏/物品栏中的按钮
    坐标取值范围与物编一致
    参数:
    * command_button: 命令按钮
    * x: x坐标
    * y: y坐标"""
    ...
def MHUIData_GetCommandButtonTexture(command_button: int) -> str:
    """获取命令按钮的贴图路径
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHUIData_GetCommandButtonCooldown(command_button: int) -> float:
    """获取命令按钮的当前冷却时间
    指技能栏/物品栏中的按钮
    参数:
    * command_button: 命令按钮"""
    ...
def MHGroup_GetSize(g: group) -> int:
    """获取单位数量
    参数:
    * g: 单位组"""
    ...
def MHGroup_GetSizeEx(g: group) -> int:
    """获取有效单位数量
    效率更低但会排除已被删除的单位
    参数:
    * g: 单位组"""
    ...
def MHGroup_ContainsUnit(g: group, u: unit) -> bool:
    """包含单位
    参数:
    * g: 单位组
    * u: 单位"""
    ...
def MHGroup_GetUnit(g: group, index: int) -> unit:
    """获取指定序号的单位
    参数:
    * g: 单位组
    * index: 序号 (从1开始)"""
    ...
def MHGroup_GetRandomUnit(g: group) -> unit:
    """获取随机单位
    不会选择到无效单位
    会调用随机数, 不要异步使用
    参数:
    * g: 单位组"""
    ...
def MHGroup_AddGroup(this_group: group, that_group: group) -> bool:
    """为单位组添加另一个单位组
    参数:
    * this_group: 要添加的单位组
    * that_group: 被添加的单位组"""
    ...
def MHGroup_RemoveGroup(this_group: group, that_group: group) -> bool:
    """为单位组删除另一个单位组
    参数:
    * this_group: 要删除的单位组
    * that_group: 被删除的单位组"""
    ...
def MHHero_GetMaxExp(u: unit, level: int) -> int:
    """获取最大经验值
    单位从0级到指定等级所需经验值
    参数:
    * u: 英雄
    * level: 等级"""
    ...
def MHHero_GetNeededExp(u: unit, level: int) -> int:
    """获取需求经验值
    单位从当前等级到指定等级所需经验值
    参数:
    * u: 英雄
    * level: 等级"""
    ...
def MHHero_GetPrimaryAttr(u: unit) -> int:
    """获取主属性
    参数:
    * u: 英雄
    返回值:
    * integer [参考 MemHack::HERO_ATTR]"""
    ...
def MHHero_SetPrimaryAttr(u: unit, attr: int) -> None:
    """设置主属性
    参数:
    * u: 英雄
    * attr: 英雄属性 [参考 MemHack::HERO_ATTR]"""
    ...
def MHHero_GetPrimaryAttrValue(u: unit, include_bonus: bool) -> int:
    """获取主属性数值
    参数:
    * u: 英雄
    * include_bonus: 包括加成"""
    ...
def MHHero_SetPrimaryAttrValue(u: unit, value: int, allow_bonus: bool) -> None:
    """设置主属性数值
    "永久奖励貌似无效项, 不需要理会" by ydwe
    参数:
    * u: 英雄
    * value: 主属性数值
    * allow_bonus: 允许永久奖励"""
    ...
def MHHero_GetAttrPlus(u: unit, attr: int) -> float:
    """获取属性成长
    参数:
    * u: 英雄
    * attr: 英雄属性 [参考 MemHack::HERO_ATTR]"""
    ...
def MHHero_SetAttrPlus(u: unit, attr: int, value: float) -> None:
    """设置属性成长
    游戏不会存储当前属性, 只会存储基础属性 (初始+绿字) 和 属性成长
    需要用到当前属性的时候就会计算: 基础属性 + 属性成长 * (英雄等级 - 1)
    参数:
    * u: 英雄
    * attr: 英雄属性 [参考 MemHack::HERO_ATTR]
    * value: 成长值"""
    ...
def MHHero_ModifyAbility(u: unit, old_id: int, new_id: int) -> bool:
    """替换学习技能
    只会影响未学习的技能
    参数:
    * u: 英雄
    * old_id: 旧的技能ID
    * new_id: 新的技能ID"""
    ...
def MHHero_ModifyAbilityEx(u: unit, index: int, new_id: int) -> bool:
    """替换学习技能Ex
    只会影响未学习的技能
    参数:
    * u: 英雄
    * index: 序号 (1~5)
    * new_id: 新的技能ID"""
    ...
def MHHero_ChangeAbility(u: unit, old_id: int, new_id: int) -> bool:
    """替换英雄技能
    最好替换同源技能
    会同时影响已学习和未学习的技能
    参数:
    * u: 英雄
    * old_id: 旧的技能ID
    * new_id: 新的技能ID"""
    ...
def MHHero_ChangeAbilityEx(u: unit, old_id: int, new_id: int) -> bool:
    """替换英雄技能Ex
    无同源技能限制
    本质上是替换学习技能 + 删除旧技能 + 添加新技能 + 设置技能等级
    参数:
    * u: 英雄
    * old_id: 旧的技能ID
    * new_id: 新的技能ID"""
    ...
def MHHeroGetExpEvent_Register(trig: trigger) -> None:
    """注册 任意单位获取经验值 事件
    该事件不可注销
    参数:
    * trig: 触发器"""
    ...
def MHHeroGetExpEvent_GetValue() -> int:
    """获取获得的经验值
    响应 任意单位获取经验值 事件"""
    ...
def MHHeroGetExpEvent_SetValue(value: int) -> None:
    """设置获得的经验值
    响应 任意单位获取经验值 事件
    非负数
    参数:
    * value: 新值"""
    ...
def MHItem_GetOwner(it: item) -> unit:
    """获取持有者
    参数:
    * it: 物品"""
    ...
def MHItem_GetAbilityCount(it: item) -> int:
    """获取技能数量
    参数:
    * it: 物品"""
    ...
def MHItem_GetAbility(it: item, index: int) -> ability:
    """获取技能
    当物品被持有的时候才会有技能
    技能是添加到单位身上的因此可以用[单位技能]库里的函数操作
    参数:
    * it: 物品
    * index: 序号 (1~5)
    返回值:
    * ability"""
    ...
def MHItem_GetAbilityId(it: item, index: int) -> int:
    """获取技能ID
    当物品被持有的时候才会有技能
    技能是添加到单位身上的因此可以用[单位技能]库里的函数操作
    参数:
    * it: 物品
    * index: 序号 (1~5)"""
    ...
def MHItem_SetCollisionType(it: item, to_other: int, from_other: int) -> None:
    """设置碰撞类型
    参数:
    * it: 物品
    * to_other: 自己碰撞别人时 [参考 MemHack::UNIT_COLLISION_TYPE]
    * from_other: 别人碰撞自己时 [参考 MemHack::UNIT_COLLISION_TYPE]"""
    ...
def MHItem_GetDefDataInt(item_id: int, flag: int) -> int:
    """获取物编数据 (整数)
    参数:
    * item_id: 物品ID
    * flag: 物编数据 [参考 MemHack::ITEM_DEF_DATA]"""
    ...
def MHItem_GetDefDataBool(item_id: int, flag: int) -> bool:
    """获取物编数据 (布尔值)
    参数:
    * item_id: 物品ID
    * flag: 物编数据 [参考 MemHack::ITEM_DEF_DATA]"""
    ...
def MHItem_GetDefDataStr(item_id: int, flag: int) -> str:
    """获取物编数据 (字符串)
    参数:
    * item_id: 物品ID
    * flag: 物编数据 [参考 MemHack::ITEM_DEF_DATA]"""
    ...
def MHItem_SetDefDataInt(item_id: int, flag: int, value: int) -> None:
    """设置物编数据 (整数)
    参数:
    * item_id: 物品ID
    * flag: 物编数据 [参考 MemHack::ITEM_DEF_DATA]
    * value: 新值"""
    ...
def MHItem_SetDefDataBool(item_id: int, flag: int, value: bool) -> None:
    """设置物编数据 (布尔值)
    参数:
    * item_id: 物品ID
    * flag: 在物编中的
    * value: 新值"""
    ...
def MHItem_SetDefDataStr(item_id: int, flag: int, value: str) -> None:
    """设置物编数据 (字符串)
    参数:
    * item_id: 物品ID
    * flag: 在物编中的
    * value: 新值"""
    ...
def MHItem_SetHookIcon(it: item, path: str) -> None:
    """设置物品图标
    可设置单个物品的图标
    参数:
    * it: 物品
    * path: 图标路径"""
    ...
def MHItem_GetHookIcon(it: item) -> str:
    """获取设置的物品图标
    参数:
    * it: 物品"""
    ...
def MHItem_ResetHookIcon(it: item) -> None:
    """重置物品图标
    将物品的图标重置到原本的状态
    参数:
    * it: 物品"""
    ...
def MHItem_SetHookName(it: item, path: str) -> None:
    """设置物品名称
    可设置单个物品的名称
    参数:
    * it: 物品
    * name: 名称"""
    ...
def MHItem_GetHookName(it: item) -> str:
    """获取设置的物品名称
    参数:
    * it: 物品"""
    ...
def MHItem_ResetHookName(it: item) -> None:
    """重置物品名称
    将物品的名称重置到原本的状态
    参数:
    * it: 物品"""
    ...
def MHItem_SetHookTip(it: item, path: str) -> None:
    """设置物品提示工具 - 普通
    可设置单个物品的提示工具 - 普通
    参数:
    * it: 物品
    * tip: 提示工具 - 普通"""
    ...
def MHItem_GetHookTip(it: item) -> str:
    """获取设置的物品提示工具 - 普通
    参数:
    * it: 物品"""
    ...
def MHItem_ResetHookTip(it: item) -> None:
    """重置物品提示工具 - 普通
    将物品的提示工具 - 普通重置到原本的状态
    参数:
    * it: 物品"""
    ...
def MHItem_SetHookUbertip(it: item, path: str) -> None:
    """设置物品提示工具 - 扩展
    可设置单个物品的提示工具 - 扩展
    参数:
    * it: 物品
    * tip: 提示工具 - 扩展"""
    ...
def MHItem_GetHookUbertip(it: item) -> str:
    """获取设置的物品提示工具 - 扩展
    参数:
    * it: 物品"""
    ...
def MHItem_ResetHookUbertip(it: item) -> None:
    """重置物品提示工具 - 扩展
    将物品的提示工具 - 扩展重置到原本的状态
    参数:
    * it: 物品"""
    ...
def MHItem_DisablePreSelectUI(it: item, is_disable: bool) -> None:
    """禁用预选UI
    指头顶提示
    参数:
    * it: 物品
    * is_disable: 是否禁用"""
    ...
def MHItemRemoveEvent_Register(trig: trigger) -> None:
    """注册 任意物品被删除 事件
    该事件不可注销
    参数:
    * trig: 触发器"""
    ...
def MHGame_GetGameDLL() -> int: ...
def MHGame_GetGameWar3() -> int: ...
def MHTool_ReadInt(addr: int) -> int: ...
def MHTool_ReadReal(addr: int) -> float: ...
def MHTool_ReadBool(addr: int) -> bool: ...
def MHTool_ReadStr(addr: int) -> str: ...
def MHTool_WriteInt(addr: int, value: int) -> None: ...
def MHTool_WriteReal(addr: int, value: float) -> None: ...
def MHTool_WriteBool(addr: int, value: bool) -> None: ...
def MHTool_WriteStr(addr: int, value: str) -> None: ...
def MHTool_VirtualProtect(addr: int, size: int, flag: int) -> int: ...
def MHTool_LoadModule(lib_path: str) -> bool: ...
def MHTool_GetNativeFunc(funcName: str) -> int: ...
def MHTool_GetObject(hash1: int, hash2: int) -> int: ...
def MHTool_GetAgent(hash1: int, hash2: int) -> int: ...
def MHTool_ToObject(h: handle) -> int: ...
def MHTool_HidToObject(hid: int) -> int: ...
def MHTool_ToHandle(obj: int) -> int: ...
def MHTool_IntToCode(c: int) -> code: ...
def MHTool_CodeToInt(c: code) -> int: ...
def MHMath_IsBitSet(flag: int, bit: int) -> bool:
    """包含Bit
    操作某些标志的时候用到
    例如0x6包含0x4和0x2. 百度搜索bitset
    参数:
    * flag: flag
    * bit: bit"""
    ...
def MHMath_AddBit(flag: int, bit: int) -> int:
    """添加bit
    操作某些标志的时候用到. 例如为0x6添加0x3结果为0x7. 百度搜索bitset
    参数:
    * flag: flag
    * bit: bit"""
    ...
def MHMath_RemoveBit(flag: int, bit: int) -> int:
    """删除bit
    操作某些标志的时候用到. 例如为0x6删除0x3结果为0x4. 百度搜索bitset
    参数:
    * flag: flag
    * bit: bit"""
    ...
def MHMath_Xor(op1: bool, op2: bool) -> bool:
    """逻辑异或
    相同为假, 不同为真
    参数:
    * op1: 操作数1
    * op2: 操作数2"""
    ...
def MHMath_BitwiseNot(op1: int) -> int:
    """按位取反
    位运算
    参数:
    * op1: 操作数1"""
    ...
def MHMath_BitwiseAnd(op1: int, op2: int) -> int:
    """按位与
    位运算
    参数:
    * op1: 操作数1
    * op2: 操作数2"""
    ...
def MHMath_BitwiseOr(op1: int, op2: int) -> int:
    """按位或
    位运算
    参数:
    * op1: 操作数1
    * op2: 操作数2"""
    ...
def MHMath_BitwiseXor(op1: int, op2: int) -> int:
    """按位异或
    位运算
    参数:
    * op1: 操作数1
    * op2: 操作数2"""
    ...
def MHMath_LShift(op1: int, op2: int) -> int:
    """左移位
    移位运算
    参数:
    * op1: 操作数1
    * op2: 操作数2"""
    ...
def MHMath_RShift(op1: int, op2: int) -> int:
    """右移位
    移位运算
    参数:
    * op1: 操作数1
    * op2: 操作数2"""
    ...
def MHMath_Log2(op1: int) -> int:
    """对数 (底数2)
    整数对数运算
    参数:
    * op1: 真数"""
    ...
def MHMath_ModI(dividend: int, modulus: int) -> int:
    """取余
    参数:
    * dividend: 被除数
    * modulus: 除数"""
    ...
def MHMath_ModF(dividend: float, modulus: float) -> float:
    """取余
    参数:
    * dividend: 被除数
    * modulus: 除数"""
    ...
def MHMath_Get4Bytes(byte_1: int, byte_2: int, byte_3: int, byte_4: int) -> int:
    """合成4Bytes
    例如0x11 + 0x45 + 0x14 + 0x19 --> 0x11451419
    参数:
    * byte_1: 字节1
    * byte_2: 字节2
    * byte_3: 字节3
    * byte_4: 字节4"""
    ...
def MHMath_ToHex(dec: int) -> str:
    """转换整数为16进制字符串
    参数:
    * dec: 10进制整数"""
    ...
def MHMath_ToDec(hex: str) -> int:
    """转换16进制字符串为整数
    仅支持DWORD
    参数:
    * hex: 16进制整数"""
    ...
def MHMsg_GetWindowWidth() -> int:
    """获取窗口宽度
    返回值是异步的
    返回值:
    * integer (像素)"""
    ...
def MHMsg_GetWindowHeight() -> int:
    """获取窗口高度
    返回值是异步的
    返回值:
    * integer (像素)"""
    ...
def MHMsg_SetWindowSize(width: int, height: int) -> bool:
    """设置窗口大小
    参数:
    * width: 宽度 (像素)
    * height: 高度 (像素)"""
    ...
def MHMsg_GetCursorX() -> float:
    """获取鼠标的屏幕坐标X
    返回值是异步的
    返回值:
    * real (屏幕坐标)"""
    ...
def MHMsg_GetCursorY() -> float:
    """获取鼠标的屏幕坐标Y
    返回值是异步的
    返回值:
    * real (屏幕坐标)"""
    ...
def MHMsg_GetMouseX() -> float:
    """获取鼠标的世界坐标X
    返回值是异步的
    返回值:
    * real (世界坐标)"""
    ...
def MHMsg_GetMouseY() -> float:
    """获取鼠标的世界坐标Y
    返回值是异步的
    返回值:
    * real (世界坐标)"""
    ...
def MHMsg_GetMouseZ() -> float:
    """获取鼠标的世界坐标Z
    返回值是异步的
    返回值:
    * real (世界坐标)"""
    ...
def MHMsg_PressKey(key: int) -> None:
    """强制按键
    参数:
    * key: 按键 [参考 MemHack::MEMHACK_VK]"""
    ...
def MHMsg_IsKeyDown(key: int) -> bool:
    """按键状态判断
    异步函数
    参数:
    * key: 按键 [参考 MemHack::MEMHACK_VK]"""
    ...
def MHMsg_WorldToScreenX(x: float, y: float, z: float) -> float:
    """世界坐标转屏幕坐标X
    返回值是异步的
    参数:
    * x: 世界坐标x
    * y: 世界坐标y
    * z: 世界坐标z"""
    ...
def MHMsg_WorldToScreenY(x: float, y: float, z: float) -> float:
    """世界坐标转屏幕坐标Y
    返回值是异步的
    参数:
    * x: 世界坐标x
    * y: 世界坐标y
    * z: 世界坐标z"""
    ...
def MHMsg_WorldToScreenScale(x: float, y: float, z: float) -> float:
    """世界坐标转屏幕缩放值
    返回值是异步的
    参数:
    * x: 世界坐标x
    * y: 世界坐标y
    * z: 世界坐标z"""
    ...
def MHMsg_ScreenToWorldX(x: float, y: float) -> float:
    """屏幕坐标转世界坐标X
    返回值是异步的
    参数:
    * x: 屏幕坐标x
    * y: 屏幕坐标y"""
    ...
def MHMsg_ScreenToWorldY(x: float, y: float) -> float:
    """屏幕坐标转世界坐标Y
    返回值是异步的
    参数:
    * x: 屏幕坐标x
    * y: 屏幕坐标y"""
    ...
def MHMsg_WorldToMinimapX(x: float) -> float:
    """世界坐标转小地图坐标X
    返回值是异步的
    获取的结果是相对于小地图UI左下锚点的偏移
    参数:
    * x: 世界坐标x"""
    ...
def MHMsg_WorldToMinimapY(y: float) -> float:
    """世界坐标转小地图坐标Y
    返回值是异步的
    获取的结果是相对于小地图UI左下锚点的偏移
    参数:
    * y: 世界坐标y"""
    ...
def MHMsg_MinimapToWorldX(x: float) -> float:
    """小地图坐标转世界坐标X
    返回值是异步的
    参数:
    * x: 小地图坐标x (相对于小地图UI左下锚点的偏移)"""
    ...
def MHMsg_MinimapToWorldY(y: float) -> float:
    """小地图坐标转世界坐标Y
    返回值是异步的
    参数:
    * x: 小地图坐标y (相对于小地图UI左下锚点的偏移)"""
    ...
def MHMsg_InScreen(x: float, y: float) -> bool:
    """在屏幕内
    返回值是异步的
    参数:
    * x: 世界坐标x
    * y: 世界坐标y"""
    ...
def MHMsg_CallTargetMode(aid: int, oid: int, flag: int) -> None:
    """调起指示器
    强制调起指示器, 要求当前选择的单位/单位组有对应的技能或命令
    参数:
    * aid: 技能id
    * oid: 命令id
    * flag: 释放类型 [参考 MemHack::ABILITY_CAST_TYPE]"""
    ...
def MHMsg_CallTargetModeEx(aid: int, oid: int, flag: int) -> None:
    """调起指示器Ex
    强制调起指示器, 不要求当前选择的单位/单位组有对应的技能或命令, 但可能按不下去 (会触发事件)
    参数:
    * aid: 技能id
    * oid: 命令id
    * flag: 释放类型 [参考 MemHack::ABILITY_CAST_TYPE]"""
    ...
def MHMsg_CallBuildMode(oid: int, flag: int) -> None:
    """调起建造指示器
    强制调起建造指示器, 要求当前选择的单位/单位组能建造对应建筑
    参数:
    * oid: 命令id (即单位类型)
    * flag: 释放类型 [参考 MemHack::ABILITY_CAST_TYPE]"""
    ...
def MHMsg_CancelIndicator() -> None:
    """取消指示器
    强制取消当前指示器"""
    ...
def MHMsg_IsIndicatorOn(indicator_type: int) -> bool:
    """指示器被激活
    参数:
    * indicator_type: 指示器类型 [参考 MemHack::INDICATOR_TYPE]"""
    ...
def MHMsg_GetCursorUnit() -> unit:
    """获取鼠标指向的单位
    返回值是异步的"""
    ...
def MHMsg_GetCursorItem() -> item:
    """获取鼠标指向的物品
    返回值是异步的"""
    ...
def MHMsg_GetCursorDest() -> destructable: ...
def MHMsg_SendImmediateOrder(oid: int, flag: int) -> None:
    """发布本地无目标命令
    参数:
    * oid: 命令ID
    * flag: 命令标志 [参考 MemHack::LOCAL_ORDER_FLAG]"""
    ...
def MHMsg_SendIndicatorOrder(target: widget, x: float, y: float, oid: int, flag: int) -> None:
    """发布指示器命令
    目标参数省略的时候为点目标命令
    参数:
    * target: 目标单位/物品/可破坏物
    * x: 目标点x
    * y: 目标点y
    * oid: 命令ID
    * flag: 命令标志 [参考 MemHack::LOCAL_ORDER_FLAG]"""
    ...
def MHMsg_SendSelectorOrder(x: float, y: float, oid: int, flag: int) -> None:
    """发布选择器命令
    参数:
    * x: 目标点x
    * y: 目标点y
    * oid: 命令ID
    * flag: 命令标志 [参考 MemHack::LOCAL_ORDER_FLAG]"""
    ...
def MHMsg_SendDropItemOrder(target: unit, x: float, y: float, it: item, flag: int) -> None:
    """发布丢弃物品命令
    目标参数省略的时候为点目标命令
    参数:
    * target: 目标单位
    * x: 目标点x
    * y: 目标点y
    * it: 要丢弃的物品
    * flag: 命令标志 [参考 MemHack::LOCAL_ORDER_FLAG]"""
    ...
def MHMsg_SendSmartOrder(target: widget, oid: int, flag: int) -> None:
    """发布右键物体命令
    目标参数省略的时候为点目标命令
    参数:
    * target: 目标单位/物品/可破坏物
    * oid: 命令ID
    * flag: 命令标志 [参考 MemHack::LOCAL_ORDER_FLAG]"""
    ...
def MHMsg_SetCustomFovFix(value: float) -> None:
    """设置窗口比例
    参数:
    * value: 窗口比例"""
    ...
def MHMsg_EnableWideScreen(is_enable: bool) -> None:
    """允许宽屏模式
    参数:
    * is_enable: 是否允许"""
    ...
def MHMsg_IsWindowedLaunch() -> bool:
    """是宽屏启动
    返回值是异步的"""
    ...
def MHMsg_ForceAspectRatio() -> None:
    """强制窗口比例
    仅窗口模式有效"""
    ...
def MHMsg_EnableBorderless(is_enable: bool) -> None:
    """窗口无边框
    仅窗口模式有效
    参数:
    * is_enable: 是否无边框"""
    ...
def MHMsg_EnableLockCursor(is_enable: bool) -> None:
    """窗口锁鼠
    仅窗口模式有效
    参数:
    * is_enable: 是否锁定"""
    ...
def MHMsgKeyUpEvent_Register(trig: trigger) -> None:
    """注册 本地玩家弹起按键 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgKeyDownEvent_Register(trig: trigger) -> None:
    """注册 本地玩家按下按键 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgKeyHoldEvent_Register(trig: trigger) -> None:
    """注册 本地玩家按住按键 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgMouseUpEvent_Register(trig: trigger) -> None:
    """注册 本地玩家鼠标弹起 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgMouseDownEvent_Register(trig: trigger) -> None:
    """注册 本地玩家鼠标按下 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgMouseScrollEvent_Register(trig: trigger) -> None:
    """注册 本地玩家鼠标滚动 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgMouseScrollEvent_GetValue() -> int:
    """获取滚动值
    响应 本地玩家鼠标滚动 事件
    返回值:
    * integer (往上滚正数往下滚负数)"""
    ...
def MHMsgMouseScrollEvent_SetValue(value: int) -> None:
    """设置滚动值
    响应 本地玩家鼠标滚动 事件
    参数:
    * value: 滚动值"""
    ...
def MHMsgMouseMoveEvent_Register(trig: trigger) -> None:
    """注册 本地玩家鼠标移动 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgIndicatorEvent_Register(trig: trigger) -> None:
    """注册 本地玩家按下目标指示器 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgIndicatorEvent_GetAbility() -> int:
    """获取指示器技能
    响应 本地玩家按下目标指示器 事件"""
    ...
def MHMsgIndicatorEvent_GetTargetUnit() -> unit:
    """获取指示器目标单位
    响应 本地玩家按下目标指示器 事件"""
    ...
def MHMsgIndicatorEvent_GetTargetItem() -> item:
    """获取指示器目标物品
    响应 本地玩家按下目标指示器 事件"""
    ...
def MHMsgIndicatorEvent_GetTargetDest() -> destructable:
    """获取指示器目标可破坏物
    响应 本地玩家按下目标指示器 事件"""
    ...
def MHMsgIndicatorEvent_GetTargetX() -> float:
    """获取指示器目标点X
    响应 本地玩家按下目标指示器 事件"""
    ...
def MHMsgIndicatorEvent_GetTargetY() -> float:
    """获取指示器目标点Y
    响应 本地玩家按下目标指示器 事件"""
    ...
def MHMsgSelectorEvent_Register(trig: trigger) -> None: ...
def MHMsgSelectorEvent_GetAbility() -> int: ...
def MHMsgSelectorEvent_GetTargetX() -> float: ...
def MHMsgSelectorEvent_GetTargetY() -> float: ...
def MHMsgCallTargetModeEvent_Register(trig: trigger) -> None:
    """注册 本地玩家调起指示器 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgCallTargetModeEvent_GetAbility() -> int:
    """获取调起的指示器技能
    响应 本地玩家调起指示器 事件"""
    ...
def MHMsgCallTargetModeEvent_GetCastType() -> int:
    """获取调起的指示器释放类型
    响应 本地玩家调起指示器 事件
    返回值:
    * integer [参考 MemHack::ABILITY_CAST_TYPE]"""
    ...
def MHMsgCallTargetModeEvent_SetCastType(cast_type: int) -> None:
    """设置调起的指示器释放类型
    响应 本地玩家调起指示器 事件
    参数:
    * cast_type: 释放类型 [参考 MemHack::ABILITY_CAST_TYPE]"""
    ...
def MHMsgCallBuildModeEvent_Register(trig: trigger) -> None:
    """注册 本地玩家调起建造指示器 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgCancelIndicatorEvent_Register(trig: trigger) -> None:
    """注册 本地玩家取消指示器 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgClickButtonEvent_Register(trig: trigger) -> None: ...
def MHMsgImmediateOrderEvent_Register(trig: trigger) -> None:
    """注册 本地玩家发布无目标命令 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgLocalOrderEvent_GetFlag() -> int:
    """获取本地命令的标志
    响应 本地玩家发布命令 事件
    返回值:
    * integer [参考 MemHack::LOCAL_ORDER_FLAG]"""
    ...
def MHMsgLocalOrderEvent_SetFlag(flag: int) -> None:
    """设置本地命令的标志
    响应 本地玩家发布命令 事件
    参数:
    * flag: 命令标志 [参考 MemHack::LOCAL_ORDER_FLAG]"""
    ...
def MHMsgWindowResizeEvent_Register(trig: trigger) -> None:
    """注册 本地玩家窗口大小变化 事件
    该事件不可注销
    异步事件仅支持逆天触发器
    参数:
    * trig: 触发器"""
    ...
def MHMsgWindowResizeEvent_GetOldWidth() -> int:
    """获取原窗口宽度
    响应 本地玩家窗口大小变化 事件"""
    ...
def MHMsgWindowResizeEvent_GetOldHeight() -> int:
    """获取原窗口高度
    响应 本地玩家窗口大小变化 事件"""
    ...
def MHMissile_Hide(missile: int, is_hide: bool) -> None:
    """隐藏
    不推荐使用
    参数:
    * missile: 投射物
    * is_hide: 是否隐藏"""
    ...
def MHMissile_IsHidden(missile: int) -> bool:
    """被隐藏
    不推荐使用
    参数:
    * missile: 投射物"""
    ...
def MHMissile_GetX(missile: int) -> float:
    """获取X坐标
    不推荐使用
    参数:
    * missile: 投射物"""
    ...
def MHMissile_GetY(missile: int) -> float:
    """获取Y坐标
    不推荐使用
    参数:
    * missile: 投射物"""
    ...
def MHMissile_GetZ(missile: int) -> float:
    """获取Z坐标
    不推荐使用
    参数:
    * missile: 投射物"""
    ...
def MHMissile_GetSource(missile: int) -> unit:
    """获取投射物来源
    不推荐使用
    参数:
    * missile: 投射物"""
    ...
def MHMissile_SetSource(missile: int, source: unit) -> None:
    """设置投射物来源
    不推荐使用
    参数:
    * missile: 投射物
    * source: 来源"""
    ...
def MHMissile_GetTargetUnit(missile: int) -> unit:
    """获取投射物目标单位
    不推荐使用
    参数:
    * missile: 投射物"""
    ...
def MHMissile_GetTargetItem(missile: int) -> item:
    """获取投射物目标物品
    不推荐使用
    参数:
    * missile: 投射物"""
    ...
def MHMissile_GetTargetDest(missile: int) -> destructable:
    """获取投射物目标可破坏物
    不推荐使用
    参数:
    * missile: 投射物"""
    ...
def MHMissile_SetTarget(missile: int, target: widget) -> None:
    """设置投射物目标
    不推荐使用
    参数:
    * missile: 投射物
    * target: 目标单位/物品/可破坏物"""
    ...
def MHMissile_GetAbility(missile: int) -> int:
    """获取投射物技能
    不推荐使用
    参数:
    * missile: 投射物"""
    ...
def MHMissile_SetModel(missile: int, model_path: str) -> None:
    """设置投射物模型
    不推荐使用
    参数:
    * missile: 投射物
    * model_path: 模型路径"""
    ...
def MHMissile_GetDataInt(missile: int, flag: int) -> int:
    """获取投射物数据 (整数)
    不推荐使用
    参数:
    * missile: 投射物
    * flag: 数据 [参考 MemHack::MISSILE_DATA]"""
    ...
def MHMissile_SetDataInt(missile: int, flag: int, value: int) -> None:
    """设置投射物数据 (整数)
    不推荐使用
    参数:
    * missile: 投射物
    * flag: 数据 [参考 MemHack::MISSILE_DATA]
    * value: 新值"""
    ...
def MHMissile_GetDataReal(missile: int, flag: int) -> float:
    """获取投射物数据 (实数)
    不推荐使用
    参数:
    * missile: 投射物
    * flag: 数据 [参考 MemHack::MISSILE_DATA]"""
    ...
def MHMissile_SetDataReal(missile: int, flag: int, value: float) -> None:
    """设置投射物数据 (实数)
    不推荐使用
    参数:
    * missile: 投射物
    * flag: 数据 [参考 MemHack::MISSILE_DATA]
    * value: 新值"""
    ...
def MHMissile_EnumInRange(x: float, y: float, range: float, callback: code) -> None:
    """选取投射物做动作
    不推荐使用
    参数:
    * x: 圆心x
    * y: 圆心y
    * range: 半径
    * callback: 选取回调"""
    ...
def MHMissile_EnumInRangeEx(x: float, y: float, range: float, func_name: str) -> None:
    """选取投射物做动作
    不推荐使用
    参数:
    * x: 圆心x
    * y: 圆心y
    * range: 半径
    * func_name: 选取回调 (函数名)"""
    ...
def MHMissile_GetEnumMissile() -> int:
    """获取选取的投射物
    在选取投射物做动作中, 指代被选取的投射物
    不推荐使用"""
    ...
def MHMissileLaunchEvent_Register(trig: trigger) -> None:
    """注册 任意投射物发射 事件
    该事件不可注销
    不推荐使用
    参数:
    * trig: 触发器"""
    ...
def MHMissileHitEvent_Register(trig: trigger) -> None:
    """注册 任意投射物命中 事件
    该事件不可注销
    不推荐使用
    参数:
    * trig: 触发器"""
    ...
def MHMissileHitEvent_GetTargetUnit() -> unit:
    """获取命中的单位
    响应 任意投射物命中 事件
    不推荐使用"""
    ...
def MHMissileHitEvent_GetTargetItem() -> unit:
    """获取命中的物品
    响应 任意投射物命中 事件
    不推荐使用"""
    ...
def MHMissileHitEvent_GetTargetDest() -> unit:
    """获取命中的可破坏物
    响应 任意投射物命中 事件
    不推荐使用"""
    ...
def MHMissileHitEvent_SetTarget(target: widget) -> None:
    """设置命中的目标
    响应 任意投射物命中 事件
    不推荐使用
    参数:
    * target: 目标单位/物品/可破坏物"""
    ...
def MHMissileHitEvent_GetDamage() -> float:
    """获取命中时的伤害
    不推荐使用
    响应 任意投射物命中 事件"""
    ...
def MHMissileHitEvent_SetDamage(damage: float) -> None:
    """设置命中时的伤害
    响应 任意投射物命中 事件
    不推荐使用
    参数:
    * damage: 伤害"""
    ...
def MHMissileHitEvent_Reset(source: unit, target: widget) -> bool:
    """重置投射物
    响应 任意投射物命中 事件
    重新运行投射物, 重置后本次命中不会结算
    不推荐使用
    参数:
    * source: 新的来源
    * target: 新的目标"""
    ...
def MHPlayer_GetSelectUnit() -> unit:
    """获取当前选择的单位
    返回值是异步的"""
    ...
def MHPlayer_GetSelectItem() -> item:
    """获取当前选择的物品
    返回值是异步的"""
    ...
def MHPlayer_CheckAvailable(p: player, id: int) -> bool:
    """检查可用性
    参数:
    * p: 玩家
    * id: 科技/单位/物品/技能等id"""
    ...
def MHPlayerGoldChangeEvent_Register(trig: trigger) -> None:
    """注册 任意玩家黄金变动 事件
    该事件不可注销
    参数:
    * trig: 触发器"""
    ...
def MHPlayerGoldChangeEvent_GetValue() -> int:
    """获取变动的黄金
    响应 任意玩家黄金变动 事件"""
    ...
def MHPlayerGoldChangeEvent_SetValue(value: int) -> None:
    """设置变动的黄金
    响应 任意玩家黄金变动 事件
    参数:
    * value: 变动值"""
    ...
def MHPlayerGoldChangeEvent_IsTax() -> bool:
    """获取变动的黄金是否计算税率
    响应 任意玩家黄金变动 事件"""
    ...
def MHPlayerGoldChangeEvent_SetTax(is_tax: bool) -> None:
    """设置变动的黄金是否计算税率
    响应 任意玩家黄金变动 事件
    参数:
    * is_tax: 是否计算税率"""
    ...
def MHPlayerLumberChangeEvent_Register(trig: trigger) -> None:
    """注册 任意玩家木材变动 事件
    该事件不可注销
    参数:
    * trig: 触发器"""
    ...
def MHPlayerLumberChangeEvent_GetValue() -> int:
    """获取变动的木材
    响应 任意玩家木材变动 事件"""
    ...
def MHPlayerLumberChangeEvent_SetValue(value: int) -> None:
    """设置变动的木材
    响应 任意玩家木材变动 事件
    参数:
    * value: 变动值"""
    ...
def MHPlayerLumberChangeEvent_IsTax() -> bool:
    """获取变动的木材是否计算税率
    响应 任意玩家木材变动 事件"""
    ...
def MHPlayerLumberChangeEvent_SetTax(is_tax: bool) -> None:
    """设置变动的木材是否计算税率
    响应 任意玩家木材变动 事件
    参数:
    * is_tax: 是否计算税率"""
    ...
def MHSlk_GetInt(table: str, id: int, field: str) -> int: ...
def MHSlk_GetReal(table: str, id: int, field: str) -> float: ...
def MHSlk_GetBool(table: str, id: int, field: str) -> bool: ...
def MHSlk_GetStr(table: str, id: int, field: str) -> str: ...
def MHString_FromId(id: int) -> str:
    """转换ID为字符串
    例如将'AHtb'这样的整数转为字符串"AHtb"
    参数:
    * id: ID"""
    ...
def MHString_ToId(id: str) -> int:
    """转换字符串为ID
    例如将字符串"AHtb"转为'AHtb'这样的整数
    参数:
    * id: ID字符串"""
    ...
def MHString_Find(str: str, target: str, start: int) -> int:
    """查找字符串
    参数:
    * str: 字符串
    * target: 目标字符串
    * start: 搜索起始位置
    返回值:
    * integer (-1: 未搜索到)"""
    ...
def MHString_Reverse(str: str) -> str:
    """反转字符串
    不支持中文
    参数:
    * str: 字符串"""
    ...
def MHString_Trim(str: str) -> str:
    """裁剪字符串
    去掉两边的空格
    参数:
    * str: 字符串"""
    ...
def MHString_LTrim(str: str) -> str:
    """裁剪字符串的左侧
    去掉左侧的空格
    参数:
    * str: 字符串"""
    ...
def MHString_RTrim(str: str) -> str:
    """裁剪字符串的右侧
    去掉右侧的空格
    参数:
    * str: 字符串"""
    ...
def MHString_Contain(str: str, target: str) -> bool:
    """包含字符串
    参数:
    * str: 字符串
    * target: 目标字符串"""
    ...
def MHString_GetCount(str: str, target: str) -> int:
    """包含的字符串数量
    参数:
    * str: 字符串
    * target: 目标字符串"""
    ...
def MHString_Sub(str: str, start: int, length: int) -> str:
    """截取字符串
    参数:
    * str: 字符串
    * start: 起始位置
    * length: 长度 (-1: 截取起始位置到字符串结束位置的所有字符)"""
    ...
def MHString_Replace(str: str, old_str: str, new_str: str) -> str:
    """替换字符串
    参数:
    * str: 字符串
    * old_str: 旧字符串
    * new_str: 新字符串"""
    ...
def MHString_Split(str: str, delimiter: str, index: int) -> str:
    """分割字符串
    参数:
    * str: 字符串
    * delimiter: 分隔符
    * index: 序号 (从1开始)"""
    ...
def MHString_RegexMatch(str: str, regex: str) -> bool:
    """正则匹配
    参数:
    * str: 字符串
    * regex: 正则表达式"""
    ...
def MHString_RegexSearch(str: str, regex: str, index: int, capture: int) -> str:
    """正则搜索
    参数:
    * str: 字符串
    * regex: 正则表达式
    * index: 序号 (从1开始)
    * capture: 捕获组 (为0时返回整个匹配字符串)"""
    ...
def MHString_RegexReplace(str: str, regex: str, new_val: int) -> str:
    """正则替换
    参数:
    * str: 字符串
    * regex: 正则表达式
    * new_val: 新字符串 (可以用$捕获组序号来引用原字符串中的捕获组)"""
    ...
def MHSyncEvent_Register(trig: trigger, key: str) -> None:
    """注册 数据同步 事件
    该事件不可注销
    参数:
    * trig: 触发器
    * key: 标签"""
    ...
def MHSyncEvent_Sync(key: str, data: str) -> None:
    """发送同步数据
    标签key最长32字节, 数据data长度没有限制
    参数:
    * key: 标签
    * data: 数据"""
    ...
def MHSyncEvent_GetKey() -> str:
    """获取被同步的标签
    响应 数据同步 事件"""
    ...
def MHSyncEvent_GetData() -> str:
    """获取被同步的数据
    响应 数据同步 事件"""
    ...
def MHTool_GetHandleType(h: handle) -> int:
    """获取handle类型
    填入Handle
    例如单位返回'+w3u'
    参数:
    * hd: handle"""
    ...
def MHTool_GetHandleIdType(hid: int) -> int:
    """获取Handle类型
    填入HandleId
    例如单位返回'+w3u'
    参数:
    * hid: handleid"""
    ...
def MHTool_GetLocalTime(flag: int) -> int:
    """获取系统时间
    返回值是异步的
    参数:
    * flag: 系统时间 [参考 MemHack::SYSTEM_TIME]"""
    ...
def MHTool_Clock() -> int:
    """获取计时
    clock()
    可用于函数运行效率测试
    返回值:
    * integer (毫秒 )"""
    ...
def MHTool_IsHandleValid(h: handle) -> bool:
    """判定Handle对象有效
    参数:
    * hd: handle对象"""
    ...
def MHTrigger_ClearEvent(trig: trigger) -> None:
    """清空触发器事件
    参数:
    * trig: 触发器"""
    ...
def MHUnit_EnumInRange(x: float, y: float, range: float, callback: str) -> None:
    """选取范围内的单位做动作
    参数:
    * x: 中心X
    * y: 中心Y
    * range: 半径
    * callback: 选取回调 (函数名)"""
    ...
def MHUnit_EnumInRangeEx(x: float, y: float, range: float, callback: code) -> None:
    """选取圆形范围内的单位做动作
    参数:
    * x: 中心X
    * y: 中心Y
    * range: 半径
    * callback: 选取回调"""
    ...
def MHUnit_EnumInScreen(callback: str) -> None:
    """选取屏幕内的单位做动作
    参数:
    * callback: 选取回调 (函数名)"""
    ...
def MHUnit_EnumInScreenEx(callback: code) -> None:
    """选取屏幕内的单位做动作
    参数:
    * callback: 选取回调"""
    ...
def MHUnit_GetEnumUnit() -> unit:
    """获取选取的单位
    在MH的选取单位做动作中, 指代被选取的单位"""
    ...
def MHUnit_CreateBuilding(p: player, uid: int, x: float, y: float, auto_build: bool, can_assist: bool) -> unit:
    """创建建筑
    参数:
    * p: 玩家
    * uid: 建筑
    * x: 坐标X
    * y: 坐标Y
    * auto_build: 是否自动建造
    * can_assist: 是否多敲"""
    ...
def MHUnit_CreateIllusion(p: player, u: unit, x: float, y: float) -> unit:
    """创建幻象
    参数:
    * p: 所属玩家
    * u: 单位
    * x: 坐标X
    * y: 坐标Y"""
    ...
def MHUnit_AddAbility(u: unit, aid: int, check_duplicate: bool) -> ability:
    """添加技能
    原版的添加技能会检查相同技能
    参数:
    * u: 单位
    * aid: 技能ID
    * check_duplicate: 是否检查相同技能"""
    ...
def MHUnit_RemoveAbility(u: unit, aid: int, check_duplicate: bool) -> bool:
    """删除技能
    原版的删除技能不会检查相同技能
    参数:
    * u: 单位
    * aid: 技能ID
    * check_duplicate: 是否检查相同技能"""
    ...
def MHUnit_GetAbility(u: unit, aid: int, search_base: bool) -> ability:
    """获取技能
    参数:
    * u: 单位
    * aid: 技能ID
    * search_base: 是否按基础ID搜索
    返回值:
    * ability"""
    ...
def MHUnit_GetAbilityCount(u: unit) -> int:
    """获取技能数量
    包括魔法效果
    参数:
    * u: 单位"""
    ...
def MHUnit_GetAbilityByIndex(u: unit, index: int) -> int:
    """获取指定序号的技能
    包括魔法效果
    后添加的技能更靠前
    参数:
    * u: 单位
    * index: 序号"""
    ...
def MHUnit_GetData(u: unit, flag: int) -> float:
    """获取数据
    参数:
    * u: 单位
    * flag: 数据 [参考 MemHack::UNIT_DATA]"""
    ...
def MHUnit_SetData(u: unit, flag: int, value: float) -> None:
    """设置数据
    参数:
    * u: 单位
    * flag: 数据 [参考 MemHack::UNIT_DATA]
    * value: 值"""
    ...
def MHUnit_GetAtkDataInt(u: unit, flag: int) -> int:
    """获取攻击数据 (整数)
    参数:
    * u: 单位
    * flag: 攻击数据 [参考 MemHack::UNIT_ATK_DATA]"""
    ...
def MHUnit_GetAtkDataReal(u: unit, flag: int) -> float:
    """获取攻击数据 (实数)
    参数:
    * u: 单位
    * flag: 攻击数据 [参考 MemHack::UNIT_ATK_DATA]"""
    ...
def MHUnit_SetAtkDataInt(u: unit, flag: int, value: int) -> None:
    """设置攻击数据 (整数)
    参数:
    * u: 单位
    * flag: 攻击数据 [参考 MemHack::UNIT_ATK_DATA]
    * value: 值"""
    ...
def MHUnit_SetAtkDataReal(u: unit, flag: int, value: float) -> None:
    """设置攻击数据 (实数)
    参数:
    * u: 单位
    * flag: 攻击数据 [参考 MemHack::UNIT_ATK_DATA]
    * value: 值"""
    ...
def MHUnit_GetDefDataInt(uid: int, flag: int) -> int:
    """获取物编数据 (整数)
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_DEF_DATA]"""
    ...
def MHUnit_GetDefDataReal(uid: int, flag: int) -> float:
    """获取物编数据 (实数)
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_DEF_DATA]"""
    ...
def MHUnit_GetDefDataBool(uid: int, flag: int) -> bool:
    """获取物编数据 (布尔值)
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_DEF_DATA]"""
    ...
def MHUnit_GetDefDataStr(uid: int, flag: int) -> str:
    """获取物编数据 (字符串)
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_DEF_DATA]"""
    ...
def MHUnit_SetDefDataInt(uid: int, flag: int, value: int) -> None:
    """设置物编数据 (整数)
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_DEF_DATA]
    * value: 值"""
    ...
def MHUnit_SetDefDataReal(uid: int, flag: int, value: float) -> None:
    """设置物编数据 (实数)
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_DEF_DATA]
    * value: 值"""
    ...
def MHUnit_SetDefDataBool(uid: int, flag: int, value: bool) -> None:
    """设置物编数据 (布尔值)
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_DEF_DATA]
    * value: 值"""
    ...
def MHUnit_SetDefDataStr(uid: int, flag: int, value: str) -> None:
    """设置物编数据 (字符串)
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_DEF_DATA]
    * value: 值"""
    ...
def MHUnit_GetLevelDefDataInt(uid: int, flag: int, level: int) -> int:
    """获取物编等级数据 (整数)
    并非等级而是序号
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_LEVEL_DEF_DATA]
    * level: 等级 (从1开始)"""
    ...
def MHUnit_GetLevelDefDataStr(uid: int, flag: int, level: int) -> str:
    """获取物编等级数据 (字符串)
    并非等级而是序号
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_LEVEL_DEF_DATA]
    * level: 等级 (从1开始)"""
    ...
def MHUnit_SetLevelDefDataInt(uid: int, flag: int, level: int, value: int) -> None:
    """设置物编等级数据 (整数)
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_LEVEL_DEF_DATA]
    * level: 等级 (从1开始)
    * value: 值"""
    ...
def MHUnit_SetLevelDefDataStr(uid: int, flag: int, level: int, value: str) -> None:
    """设置物编等级数据 (字符串)
    参数:
    * uid: 单位类型
    * flag: 物编数据 [参考 MemHack::UNIT_LEVEL_DEF_DATA]
    * level: 等级 (从1开始)
    * value: 值"""
    ...
def MHUnit_GetAttackTargetUnit(u: unit) -> unit:
    """获取当前攻击目标单位
    参数:
    * u: 单位"""
    ...
def MHUnit_GetAttackTargetItem(u: unit) -> item:
    """获取当前攻击目标物品
    参数:
    * u: 单位"""
    ...
def MHUnit_GetAttackTargetDest(u: unit) -> destructable:
    """获取当前攻击目标可破坏物
    参数:
    * u: 单位"""
    ...
def MHUnit_GetAttackTargetX(u: unit) -> float:
    """获取当前攻击目标点X
    参数:
    * u: 单位"""
    ...
def MHUnit_GetAttackTargetY(u: unit) -> float:
    """获取当前攻击目标点Y
    参数:
    * u: 单位"""
    ...
def MHUnit_GetAttackTimerRemain(u: unit) -> float:
    """获取攻击计时器剩余时间
    到下一次攻击开始所需时间
    移动、右键移动会启动一个0.5s的该计时器
    参数:
    * u: 单位"""
    ...
def MHUnit_SetAttackTimerRemain(u: unit, value: float) -> None:
    """设置攻击计时器剩余时间
    到下一次攻击开始所需时间
    移动、右键移动会启动一个0.5s的该计时器
    参数:
    * u: 单位
    * value: 时间"""
    ...
def MHUnit_GetAttackPointTimerRemain(u: unit) -> float:
    """获取前摇计时器剩余时间
    攻击前摇
    参数:
    * u: 单位"""
    ...
def MHUnit_SetAttackPointTimerRemain(u: unit, value: float) -> None:
    """设置前摇计时器剩余时间
    攻击前摇
    参数:
    * u: 单位
    * value: 时间"""
    ...
def MHUnit_GetBackswingTimerRemain(u: unit) -> float:
    """获取后摇计时器剩余时间
    攻击后摇
    参数:
    * u: 单位"""
    ...
def MHUnit_SetBackswingTimerRemain(u: unit, value: float) -> None:
    """设置后摇计时器剩余时间
    攻击后摇
    参数:
    * u: 单位
    * value: 时间"""
    ...
def MHUnit_ApplyTimedLife(u: unit, bid: int, dur: float) -> bool:
    """添加生命周期
    参数:
    * u: 单位
    * bid: 魔法效果ID (可自定义)
    * dur: 持续时间"""
    ...
def MHUnit_CancelTimedLife(u: unit) -> None:
    """取消生命周期
    参数:
    * u: 单位"""
    ...
def MHUnit_GetTimedLifeRemain(u: unit) -> float:
    """获取生命周期剩余时间
    参数:
    * u: 单位"""
    ...
def MHUnit_SetTimedLifeRemain(u: unit, value: float) -> None:
    """设置生命周期剩余时间
    参数:
    * u: 单位
    * value: 时间"""
    ...
def MHUnit_IsInvulnerable(u: unit) -> bool:
    """判定单位无敌
    相当于单位的标志1包含无敌
    参数:
    * u: 单位"""
    ...
def MHUnit_GetAsTarget(u: unit) -> int:
    """获取作为目标
    返回的是单位的真实作为目标
    参数:
    * u: 单位
    返回值:
    * integer [参考 MemHack::TARGET_ALLOW]"""
    ...
def MHUnit_GetAsTargetType(u: unit) -> int:
    """获取作为目标类型
    返回的是物编中 战斗-作为目标类型
    参数:
    * u: 单位
    返回值:
    * integer [参考 MemHack::TARGET_ALLOW]"""
    ...
def MHUnit_SetAsTargetType(u: unit, as_target_type: int) -> None:
    """设置作为目标类型
    设置的是物编中 战斗-作为目标类型
    参数:
    * u: 单位
    * as_target_type: 作为目标类型 [参考 MemHack::TARGET_ALLOW]"""
    ...
def MHUnit_CheckTargetAllow(u: unit, target: widget, target_allow: int) -> bool:
    """判定目标允许
    单位u是否可对目标target进行目标允许为target_allow的行为
    参数:
    * u: 单位
    * target: 目标单位/物品/可破坏物
    * target_allow: 目标允许 [参考 MemHack::TARGET_ALLOW]"""
    ...
def MHUnit_GetFlag1(u: unit) -> int:
    """获取标志1
    参数:
    * u: 单位
    返回值:
    * integer [参考 MemHack::UNIT_FLAG1]"""
    ...
def MHUnit_SetFlag1(u: unit, value: int) -> None:
    """设置标志1
    参数:
    * u: 单位
    * value: 标志1 [参考 MemHack::UNIT_FLAG1]"""
    ...
def MHUnit_IsFlag1(u: unit, flag: int) -> bool:
    """判定标志1
    参数:
    * u: 单位
    * flag: 标志1 [参考 MemHack::UNIT_FLAG1]"""
    ...
def MHUnit_Flag1Operator(u: unit, op: int, flag: int) -> None:
    """操作标志1
    参数:
    * u: 单位
    * op: 操作类型 [参考 MemHack::FLAG_OPERATOR]
    * flag: 标志1 [参考 MemHack::UNIT_FLAG1]"""
    ...
def MHUnit_GetFlag2(u: unit) -> int:
    """获取标志2
    参数:
    * u: 单位
    返回值:
    * integer [参考 MemHack::UNIT_FLAG2]"""
    ...
def MHUnit_SetFlag2(u: unit, value: int) -> None:
    """设置标志2
    参数:
    * u: 单位
    * value: 标志2 [参考 MemHack::UNIT_FLAG2]"""
    ...
def MHUnit_IsFlag2(u: unit, flag: int) -> bool:
    """判定标志2
    参数:
    * u: 单位
    * flag: 标志2 [参考 MemHack::UNIT_FLAG2]"""
    ...
def MHUnit_Flag2Operator(u: unit, op: int, flag: int) -> None:
    """操作标志2
    参数:
    * u: 单位
    * op: 操作类型 [参考 MemHack::FLAG_OPERATOR]
    * flag: 标志2 [参考 MemHack::UNIT_FLAG2]"""
    ...
def MHUnit_GetFlag3(u: unit) -> int:
    """获取标志3
    参数:
    * u: 单位"""
    ...
def MHUnit_SetFlag3(u: unit, value: int) -> None:
    """设置标志3
    参数:
    * u: 单位
    * value: 标志3 [参考 MemHack::UNIT_FLAG3]"""
    ...
def MHUnit_GetFlagType(u: unit) -> int:
    """获取种类
    参数:
    * u: 单位
    返回值:
    * integer [参考 MemHack::UNIT_FLAG_TYPE]"""
    ...
def MHUnit_SetFlagType(u: unit, value: int) -> None:
    """设置种类
    参数:
    * u: 单位
    * value: 种类 [参考 MemHack::UNIT_FLAG_TYPE]"""
    ...
def MHUnit_IsFlagType(u: unit, flag: int) -> bool:
    """判定种类
    参数:
    * u: 单位
    * flag: 种类 [参考 MemHack::UNIT_FLAG_TYPE]"""
    ...
def MHUnit_FlagTypeOperator(u: unit, op: int, flag: int) -> None:
    """操作单位种类
    参数:
    * u: 单位
    * op: 操作类型
    * flag: 种类 [参考 MemHack::UNIT_FLAG_TYPE]"""
    ...
def MHUnit_Kill(victim: unit, killer: unit) -> bool:
    """杀死单位
    等同于cj的杀死单位, 但是多了个设置凶手单位
    参数:
    * victim: 受害单位
    * killer: 凶手单位"""
    ...
def MHUnit_Revive(u: unit, x: float, y: float) -> bool:
    """复活单位
    复活英雄时相当于cj的立即复活, 无特效
    参数:
    * u: 单位
    * x: 坐标X
    * y: 坐标Y"""
    ...
def MHUnit_GetKiller(victim: unit) -> unit:
    """获取凶手单位
    没有事件的限制, 在任何时候都可以对死亡单位使用
    参数:
    * victim: 受害单位"""
    ...
def MHUnit_Stun(u: unit, is_stun: bool) -> None:
    """眩晕单位
    本质是单位的眩晕计数 + 1. 如果是第一次眩晕, 则会添加眩晕flag, 然后对单位发布眩晕命令
    参数:
    * u: 单位
    * is_stun: 是否眩晕"""
    ...
def MHUnit_GetStunCount(u: unit) -> int:
    """获取眩晕计数
    参数:
    * u: 单位"""
    ...
def MHUnit_SetEthereal(u: unit, is_add: bool) -> None:
    """设置虚无状态
    计数器
    可以在启用虚无前先启用'Aatk'(攻击)技能, 则不会禁用攻击
    如果先启用了攻击, 则禁用虚无后也要禁用攻击技能来恢复计数.
    参数:
    * u: 单位
    * is_add: 是否添加"""
    ...
def MHUnit_GetEtherealCount(u: unit) -> int:
    """获取虚无计数
    参数:
    * u: 单位"""
    ...
def MHUnit_SetInvisible(u: unit, is_add: bool, gradient_time: float) -> None:
    """设置单位隐形
    计数器
    参数:
    * u: 单位
    * is_add: 是否隐形
    * gradient_time: 渐变时间"""
    ...
def MHUnit_GetInvisionCount(u: unit) -> int:
    """获取隐形计数
    参数:
    * u: 单位"""
    ...
def MHUnit_DisableAutoAttack(u: unit, is_disable: bool) -> None:
    """禁用自动攻击
    计数器
    疾风步等隐形技能同款
    参数:
    * u: 单位
    * is_disable: 是否禁用"""
    ...
def MHUnit_GetDisableAutoAttackCount(u: unit) -> int:
    """获取禁用自动攻击计数
    参数:
    * u: 单位"""
    ...
def MHUnit_GetState(u: unit) -> int:
    """获取单位当前状态
    参数:
    * u: 单位
    返回值:
    * integer [参考 MemHack::UNIT_CUR_STATE]"""
    ...
def MHUnit_IsState(u: unit, state: int) -> bool:
    """判定状态
    参数:
    * u: 单位
    * state: 状态 [参考 MemHack::UNIT_CUR_STATE]"""
    ...
def MHUnit_DisableMove(u: unit, is_disable: bool) -> None:
    """禁止单位移动
    计数器
    相当于狼骑网, 不能移动但能转身
    参数:
    * u: 单位
    * is_disable: 是否禁用"""
    ...
def MHUnit_GetMoveType(u: unit) -> int:
    """获取移动类型
    参数:
    * u: 单位"""
    ...
def MHUnit_SetMoveType(u: unit, value: int) -> None:
    """设置移动类型
    参数:
    * u: 单位
    * value: 移动类型 [参考 MemHack::UNIT_MOVE_TYPE]"""
    ...
def MHUnit_SetPathType(u: unit, value: int) -> None:
    """设置寻路类型
    参数:
    * u: 单位
    * value: 寻路类型 [参考 MemHack::UNIT_PATH_TYPE]"""
    ...
def MHUnit_SetCollisionType(u: unit, to_other: int, from_other: int) -> None:
    """设置碰撞类型
    参数:
    * u: 单位
    * to_other: 自己碰撞别人时 [参考 MemHack::UNIT_COLLISION_TYPE]
    * from_other: 别人碰撞自己时 [参考 MemHack::UNIT_COLLISION_TYPE]"""
    ...
def MHUnit_CheckPosition(u: unit, x: float, y: float) -> bool:
    """判定可通行性
    单位能否通过xy坐标
    参数:
    * u: 单位
    * x: 坐标X
    * y: 坐标Y"""
    ...
def MHUnit_ModifyPositionX(u: unit, x: float, y: float) -> float:
    """修正X坐标
    若单位要移动到坐标(x, y), 获取通行性判定修正后的x坐标
    参数:
    * u: 单位
    * x: 坐标X
    * y: 坐标Y"""
    ...
def MHUnit_ModifyPositionY(u: unit, x: float, y: float) -> float:
    """修正Y坐标
    若单位要移动到坐标(x, y), 获取通行性判定修正后的y坐标
    参数:
    * u: 单位
    * x: 坐标X
    * y: 坐标Y"""
    ...
def MHUnit_GetIllusionDamageDeal(u: unit) -> float:
    """获取幻象造成伤害
    仅对幻象有效
    参数:
    * u: 单位"""
    ...
def MHUnit_SetIllusionDamageDeal(u: unit, value: float) -> None:
    """设置幻象造成伤害
    仅对真正的幻象起效
    参数:
    * u: 单位
    * value: 造成伤害倍率"""
    ...
def MHUnit_GetIllusionDamageReceive(u: unit) -> float:
    """获取幻象接受伤害
    仅对幻象有效
    参数:
    * u: 单位"""
    ...
def MHUnit_SetIllusionDamageReceive(u: unit, value: float) -> None:
    """设置幻象接受伤害
    仅对真正的幻象起效
    参数:
    * u: 单位
    * value: 接受伤害倍率"""
    ...
def MHUnit_SetColor(u: unit, color: int) -> None:
    """设置颜色
    类似于幻象和冰冻, 不会改变单位本来的颜色
    参数:
    * u: 单位
    * color: 颜色"""
    ...
def MHUnit_ResetColor(u: unit, color: int) -> None:
    """重置颜色
    重置MHUnit_SetColor设置的颜色, 也可以重置原生冰冻/幻想/操纵死尸等颜色
    参数:
    * u: 单位"""
    ...
def MHUnit_SetModel(u: unit, model_path: str, flag: bool) -> None:
    """设置模型
    参数:
    * u: 单位
    * model_path: 模型路径
    * flag: 参数 (作用未知)"""
    ...
def MHUnit_SetTeamColor(u: unit, color: playercolor) -> None:
    """设置队伍颜色
    填颜色就行
    参数:
    * u: 单位
    * color: 颜色 (ARGB16进制颜色代码)"""
    ...
def MHUnit_SetTeamGlow(u: unit, glow: playercolor) -> None:
    """设置队伍光晕
    填颜色就行
    参数:
    * u: 单位
    * glow: 队伍颜色 [参考 common::playercolor]"""
    ...
def MHUnit_GetAnimationProgress(u: unit) -> float:
    """获取动画进度
    参数:
    * u: 单位
    返回值:
    * real (0~1)"""
    ...
def MHUnit_SetAnimationProgress(u: unit, progress: float) -> None:
    """设置动画进度
    参数:
    * u: 单位
    * progress: 进度 (0~1)"""
    ...
def MHUnit_Morph(u: unit, uid: int) -> None:
    """变身
    参数:
    * u: 单位
    * uid: 目标单位类型"""
    ...
def MHUnit_LaunchAttack(source: unit, weapons_on: int, target: widget) -> None:
    """进行一次攻击
    不会打断当前动作
    会触发 任意单位攻击出手 事件
    参数:
    * source: 单位
    * weapons_on: 攻击索引 (0~3)
    * target: 目标单位/物品/可破坏物"""
    ...
def MHUnit_SetFacing(u: unit, deg: float, is_instant: bool) -> None:
    """设置朝向
    参数:
    * u: 单位
    * facing: 朝向 (角度)
    * is_instant: 是否立即"""
    ...
def MHUnit_Silence(u: unit, is_silence: bool) -> None:
    """沉默
    计数器
    参数:
    * u: 单位
    * is_silence: 是否沉默"""
    ...
def MHUnit_DisableAbility(u: unit, is_disable: bool, is_hide: bool, disable_magic: bool, disable_physical: bool) -> None:
    """禁用所有技能
    参数:
    * u: 单位
    * is_disable: 是否禁用
    * is_hide: 是否隐藏
    * disable_magic: 禁用魔法技能
    * disable_physical: 禁用物理技能"""
    ...
def MHUnit_RestoreLife(u: unit, value: float) -> None:
    """恢复生命值
    会触发 任意单位恢复生命值 事件
    参数:
    * u: 单位
    * value: 数值 (负数会扣血)"""
    ...
def MHUnit_RestoreMana(u: unit, value: float) -> None:
    """恢复魔法值
    会触发 任意单位恢复魔法值 事件
    参数:
    * u: 单位
    * value: 数值 (负数会扣蓝)"""
    ...
def MHUnit_UpdateInfoBar(u: unit) -> None:
    """更新信息栏
    设置某些属性后需要运行一次该函数
    参数:
    * u: 单位"""
    ...
def MHUnit_GetTrainId(u: unit, index: int) -> int:
    """获取训练列表中的ID
    仅对正在训练/研究的单位起效
    参数:
    * u: 单位
    * index: 序号 (1~7)"""
    ...
def MHUnit_CancelTrain(u: unit, index: int) -> None:
    """取消训练/研究
    参数:
    * u: 单位
    * index: 序号 (1~7)"""
    ...
def MHUnit_GetShopTarget(u: unit, p: player) -> unit:
    """获取商店目标单位
    返回值是同步的
    参数:
    * u: 商店
    * p: 玩家"""
    ...
def MHUnit_GetProgressSpeed(u: unit) -> float:
    """获取进度计时器的速度
    包括训练、研究、建造和升级
    默认速度为1
    参数:
    * u: 单位"""
    ...
def MHUnit_SetProgressSpeed(u: unit, speed: float) -> None:
    """设置进度计时器的速度
    包括训练、研究、建造和升级
    默认速度为1
    参数:
    * u: 单位
    * speed: 速度"""
    ...
def MHUnit_GetProgress(u: unit) -> float:
    """获取进度计时器的进度
    包括训练、研究、建造和升级
    参数:
    * u: 单位
    返回值:
    * real (0~1)"""
    ...
def MHUnit_SetProgress(u: unit, progress: float) -> None:
    """设置进度计时器的进度
    仅支持训练和研究
    参数:
    * u: 单位
    * progress: 进度 (0~1)"""
    ...
def MHUnit_SetProgressEx(u: unit, elapsed: float, total: float) -> None:
    """设置进度计时器的进度Ex
    仅支持训练和研究
    参数:
    * u: 单位
    * elapsed: 已经过的时间
    * total: 总时间"""
    ...
def MHUnit_BindToUnit(u: unit, target: unit, attach: str) -> None:
    """绑定到单位
    参数:
    * u: 单位
    * target: 目标单位
    * attach: 附加点"""
    ...
def MHUnit_BindToItem(u: unit, target: item, attach: str) -> None:
    """绑定到物品
    参数:
    * u: 单位
    * target: 目标物品
    * attach: 附加点"""
    ...
def MHUnit_BindToDest(u: unit, target: destructable, attach: str) -> None:
    """绑定到可破坏物
    参数:
    * u: 单位
    * target: 目标可破坏物
    * attach: 附加点"""
    ...
def MHUnit_BindToEffect(u: unit, target: effect, attach: str) -> None:
    """绑定到特效
    参数:
    * u: 单位
    * target: 目标特效
    * attach: 附加点"""
    ...
def MHUnit_UnbindFromObject(u: unit) -> None:
    """从物体上解绑
    参数:
    * u: 单位"""
    ...
def MHUnit_GetHPBar(u: unit) -> int:
    """获取单位血条
    返回一个CStatBar
    参数:
    * u: 单位
    返回值:
    * integer (CStatBar)"""
    ...
def MHUnit_GetOrderPlayer(u: unit) -> player:
    """获取发布命令的玩家
    当前有命令时才会返回
    触发发布的命令时, 返回玩家1
    参数:
    * u: 单位"""
    ...
def MHUnit_DisableOrder(u: unit, p: player) -> None:
    """禁止接收玩家命令
    参数:
    * u: 单位
    * p: 玩家"""
    ...
def MHUnit_EnableOrder(u: unit, p: player) -> None:
    """允许接收玩家命令
    参数:
    * u: 单位
    * p: 玩家"""
    ...
def MHUnit_IsDisableOrder(u: unit, p: player) -> bool:
    """被禁止接收玩家命令
    参数:
    * u: 单位
    * p: 玩家"""
    ...
def MHUnit_DisableControl(u: unit) -> None:
    """失控
    禁止该单位接收任何玩家的命令
    参数:
    * u: 单位"""
    ...
def MHUnit_EnableControl(u: unit) -> None:
    """恢复控制
    允许该单位接收任何玩家的命令
    参数:
    * u: 单位"""
    ...
def MHUnit_IsDisableControl(u: unit) -> bool:
    """已失控
    参数:
    * u: 单位"""
    ...
def MHUnit_SetAttackSpeedLimit(u: unit, limit: float) -> None:
    """设置攻速上限
    默认上限5
    单个单位的攻速上限, 可以突破每秒46次的最大攻速限制
    参数:
    * u: 单位
    * limit: 上限"""
    ...
def MHUnit_GetAttackSpeedLimit(u: unit) -> float:
    """获取攻速上限
    默认为平衡常数中设置的上限
    参数:
    * u: 单位"""
    ...
def MHUnit_ResetAttackSpeedLimit(u: unit) -> None:
    """重置攻速上限
    指代 单位-设置攻速上限 中设置的攻速上限
    参数:
    * u: 单位"""
    ...
def MHUnit_SetMoveSpeedLimit(u: unit, limit: float) -> None:
    """设置移速上限
    单个单位的移速上限, 不推荐超过1000
    参数:
    * u: 单位
    * limit: 上限"""
    ...
def MHUnit_GetMoveSpeedLimit(u: unit) -> float:
    """获取移速上限
    默认为平衡常数中设置的上限
    参数:
    * u: 单位"""
    ...
def MHUnit_ResetMoveSpeedLimit(u: unit) -> None:
    """重置移速上限
    指代 单位-设置移速上限 中设置的移速上限
    参数:
    * u: 单位"""
    ...
def MHUnit_AddSpellRange(u: unit, limit: float) -> None:
    """增加施法距离
    参数:
    * u: 单位
    * limit: 距离"""
    ...
def MHUnit_GetSpellRange(u: unit) -> float:
    """获取额外施法距离
    指代 单位-增加施法距离 中增加的施法距离
    参数:
    * u: 单位"""
    ...
def MHUnit_ResetSpellRange(u: unit) -> None:
    """重置施法距离
    指代 单位-增加施法距离 中增加的施法距离
    参数:
    * u: 单位"""
    ...
def MHUnit_EnableViewSkill(u: unit, p: player) -> None:
    """强制技能显示
    使得别的玩家也能看到该单位的技能, 但是无法使用
    参数:
    * u: 单位
    * p: 玩家"""
    ...
def MHUnit_DisableViewSkill(u: unit, p: player) -> None:
    """取消技能显示
    使得别的玩家也能看到该单位的技能, 但是无法使用
    参数:
    * u: 单位
    * p: 玩家"""
    ...
def MHUnit_IsEnableViewSkill(u: unit, p: player) -> bool:
    """已强制技能显示
    参数:
    * u: 单位
    * p: 玩家"""
    ...
def MHUnit_SetInfoName(u: unit, name: str) -> None:
    """设置名称信息
    仅有显示作用, 不会影响到本来的名字
    参数:
    * u: 单位
    * info_name: 名称信息"""
    ...
def MHUnit_GetInfoName(u: unit) -> str:
    """获取名称信息
    指动作 MHUnit_SetInfoName 中设置的单位名称
    参数:
    * u: 单位"""
    ...
def MHUnit_RestoreInfoName(u: unit) -> None:
    """恢复名称信息
    参数:
    * u: 单位"""
    ...
def MHUnit_SetInfoClass(u: unit, cls: str) -> None:
    """设置种类信息
    仅有显示作用, 不会影响到本来的种类. 能让不显示种类信息的单位强制显示
    参数:
    * u: 单位
    * info_class: 种类信息"""
    ...
def MHUnit_GetInfoClass(u: unit) -> str:
    """获取种类信息
    指动作 MHUnit_SetInfoClass 中设置的单位种类
    参数:
    * u: 单位"""
    ...
def MHUnit_RestoreInfoClass(u: unit) -> None:
    """恢复种类信息
    参数:
    * u: 单位"""
    ...
def MHUnit_DisablePreSelectUI(u: unit, is_disable: bool) -> None:
    """禁用预选UI
    指头顶提示和血条
    参数:
    * u: 单位
    * is_disable: 是否禁用"""
    ...
def MHUnitCreateEvent_Register(trig: trigger) -> None:
    """注册 任意单位被创建 事件
    该事件不可注销
    可替代任意单位进入可用地图
    参数:
    * trig: 触发器"""
    ...
def MHUnitRemoveEvent_Register(trig: trigger) -> None:
    """注册 任意单位被删除 事件
    该事件不可注销
    包括触发器删除和死亡后尸体消失
    参数:
    * trig: 触发器"""
    ...
def MHUnitAttackLaunchEvent_Register(trig: trigger) -> None:
    """注册 任意单位攻击出手 事件
    该事件不可注销
    前摇结束投射物出现的一瞬间
    参数:
    * trig: 触发器"""
    ...
def MHUnitAttackLaunchEvent_GetTargetUnit() -> unit:
    """获取攻击目标单位
    响应 任意单位攻击出手 事件"""
    ...
def MHUnitAttackLaunchEvent_GetTargetItem() -> item:
    """获取攻击目标物品
    响应 任意单位攻击出手 事件"""
    ...
def MHUnitAttackLaunchEvent_GetTargetDest() -> destructable:
    """获取攻击目标可破坏物
    响应 任意单位攻击出手 事件"""
    ...
def MHUnitAttackLaunchEvent_SetTarget(target: widget) -> None:
    """设置攻击目标单位
    响应 任意单位攻击出手 事件
    参数:
    * target: 目标单位"""
    ...
def MHUnitAttackLaunchEvent_GetWeapsOn() -> int:
    """获取攻击索引
    响应 任意单位攻击出手 事件
    返回值:
    * integer (0~3)"""
    ...
def MHUnitAttackLaunchEvent_SetWeapsOn(weapons_on: int) -> None:
    """设置攻击索引
    响应 任意单位攻击出手 事件
    参数:
    * weapons_on: 攻击索引 (0~3)"""
    ...
def MHUnitAttackLaunchEvent_Disable(is_disable: bool) -> None:
    """屏蔽攻击出手
    响应 任意单位攻击出手 事件
    屏蔽后本次攻击无效, 投射物也不会出现
    参数:
    * is_disable: 是否屏蔽"""
    ...
def MHUnitRestoreLifeEvent_Register(trig: trigger) -> None:
    """注册 任意单位恢复生命值 事件
    该事件不可注销
    不包括自然回血
    参数:
    * trig: 触发器"""
    ...
def MHUnitRestoreLifeEvent_GetValue() -> float:
    """获取恢复的生命值
    响应 任意单位恢复生命值 事件
    负数扣血"""
    ...
def MHUnitRestoreLifeEvent_SetValue(value: float) -> None:
    """设置恢复的生命值
    响应 任意单位恢复生命值 事件
    参数:
    * value: 数值 (负数扣血)"""
    ...
def MHUnitRestoreManaEvent_Register(trig: trigger) -> None:
    """注册 任意单位恢复魔法值 事件
    该事件不可注销
    不包括自然回蓝
    参数:
    * trig: 触发器"""
    ...
def MHUnitRestoreManaEvent_GetValue() -> float:
    """获取恢复的魔法值
    响应 任意单位恢复魔法值 事件
    负数扣蓝"""
    ...
def MHUnitRestoreManaEvent_SetValue(value: float) -> None:
    """设置恢复的魔法值
    响应 任意单位恢复魔法值 事件
    参数:
    * value: 数值 (负数扣蓝)"""
    ...
def MHUnitDispelEvent_Register(trig: trigger) -> None:
    """注册 任意单位被驱散魔法效果 事件
    该事件不可注销
    参数:
    * trig: 触发器"""
    ...
def MHUnitDispelEvent_GetSource() -> unit:
    """获取驱散魔法效果的单位
    响应 任意单位被驱散魔法效果 事件. 请用 事件单位 来获取被驱散魔法效果的单位"""
    ...
def MHUnitDispelEvent_GetDamage() -> float:
    """获取驱散魔法效果造成的伤害
    响应 任意单位被驱散魔法效果 事件
    获取的是对召唤物的伤害"""
    ...
def MHUnitDispelEvent_SetDamage(dmg: float) -> None:
    """设置驱散魔法效果造成的伤害
    响应 任意单位被驱散魔法效果 事件
    设置的是对召唤物的伤害
    参数:
    * dmg: 伤害"""
    ...
def MHUnitHarvestEvent_Register(trig: trigger) -> None:
    """注册 任意单位送回资源 事件
    该事件不可注销
    参数:
    * trig: 触发器"""
    ...
def MHUnitHarvestEvent_GetValue() -> int:
    """获取单位送回的资源量
    响应 任意单位送回资源 事件"""
    ...
def MHUnitHarvestEvent_SetValue(value: int) -> None:
    """设置单位送回的资源量
    响应 任意单位送回资源 事件
    参数:
    * value: 资源量"""
    ...
def MHUnitHarvestEvent_IsResourceGold() -> bool:
    """获取单位送回的资源类型
    响应 任意单位送回资源 事件"""
    ...
def MHUnitHarvestEvent_SetResourceGold(is_gold: bool) -> None:
    """设置单位送回的资源类型
    响应 任意单位送回资源 事件
    设置为False可将送回的黄金变为木材, 仅对农民、苦工、食尸鬼送回资源有效
    参数:
    * is_gold: 是黄金"""
    ...
def MHUnitSearchTargetEvent_Register(trig: trigger) -> None:
    """注册 任意单位获取仇恨目标 事件
    该事件不可注销
    可用于自定义仇恨系统
    参数:
    * trig: 触发器"""
    ...
def MHUnitSearchTargetEvent_GetTarget() -> unit:
    """获取仇恨目标单位
    响应 任意单位切换仇恨目标 事件"""
    ...
def MHUnitSearchTargetEvent_SetTarget(target: unit) -> None:
    """设置仇恨目标单位
    响应 任意单位切换仇恨目标 事件
    参数:
    * target: 目标单位"""
    ...

# =============================================================================
# KKAPI 原生接口（来自 KKWE KKAPI.j，已完全排除 KKPRE.j）
# =============================================================================

def DzGetSelectedLeaderUnit() -> unit:
    """[KKAPI] 当前选择的单位(异步)
    获取的单位是异步的，请谨慎操作"""
    ...
def DzIsChatBoxOpen() -> bool:
    """[KKAPI] 聊天框是否打开"""
    ...
def DzSetUnitPreselectUIVisible(whichUnit: unit, visible: bool) -> None:
    """[KKAPI] 设置单位的鼠标指向UI和血条显示/隐藏"""
    ...
def DzSetEffectAnimation(whichEffect: effect, index: int, flag: int) -> None:
    """[KKAPI] 设置特效播放动画"""
    ...
def DzSetEffectPos(whichEffect: effect, x: float, y: float, z: float) -> None:
    """[KKAPI] 设置特效坐标"""
    ...
def DzSetEffectVertexColor(whichEffect: effect, color: int) -> None:
    """[KKAPI] 设置特效颜色"""
    ...
def DzSetEffectVertexAlpha(whichEffect: effect, alpha: int) -> None:
    """[KKAPI] 设置特效透明度"""
    ...
def DzSetEffectModel(whichEffect: effect, model: str) -> None:
    """[KKAPI] 设置特效模型"""
    ...
def DzSetEffectTeamColor(whichHandle: effect, playerId: int) -> None:
    """[KKAPI] 设置特效队伍颜色"""
    ...
def DzFrameSetClip(whichframe: int, enable: bool) -> None:
    """[KKAPI] 设置控件视口
    设置控件视口后，他的子控件在边缘超出部分不会显示"""
    ...
def DzChangeWindowSize(width: int, height: int) -> bool:
    """[KKAPI] 设置魔兽窗口大小
    如修改窗口模式下的窗口大小为 1920/1080"""
    ...
def DzPlayEffectAnimation(whichEffect: effect, anim: str, link: str) -> None:
    """[KKAPI] 设置特效播放动画
    变身动画才需要附加链接名 一般情况填 “” 空字符串就行"""
    ...
def DzBindEffect(parent: widget, attachPoint: str, whichEffect: effect) -> None:
    """[KKAPI] 绑定特效"""
    ...
def DzUnbindEffect(whichEffect: effect) -> None:
    """[KKAPI] 解除绑定特效
    可以让绑定在单位身上的特效分离出来，被分离的特效能设置坐标、缩放"""
    ...
def DzSetWidgetSpriteScale(whichUnit: widget, scale: float) -> None:
    """[KKAPI] 单位缩放
    可以用来缩放单位"""
    ...
def DzSetEffectScale(whichHandle: effect, scale: float) -> None:
    """[KKAPI] 特效缩放
    可以用来缩放特效"""
    ...
def DzGetEffectVertexColor(whichEffect: effect) -> int:
    """[KKAPI] 获取特效颜色"""
    ...
def DzGetEffectVertexAlpha(whichEffect: effect) -> int:
    """[KKAPI] 获取特效透明度"""
    ...
def DzGetItemAbility(whichEffect: item, index: int) -> ability:
    """[KKAPI] 获取物品技能"""
    ...
def DzFrameGetChildrenCount(whichframe: int) -> int:
    """[KKAPI] 获取子控件数量"""
    ...
def DzFrameGetChild(whichframe: int, index: int) -> int:
    """[KKAPI] 获取子控件"""
    ...
def DzUnlockBlpSizeLimit(enable: bool) -> None:
    """[KKAPI] 解锁BLP像素限制
    填true会解除原本魔兽高清图片的512像素限制"""
    ...
def DzGetActivePatron(store: unit, p: player) -> unit:
    """[KKAPI] 获取商店目标"""
    ...
def DzGetLocalSelectUnitCount() -> int:
    """[KKAPI] 获取玩家选中的单位数量
    返回值是异步的，谨慎使用"""
    ...
def DzGetLocalSelectUnit(index: int) -> unit:
    """[KKAPI] 获取玩家选中的单位
    返回值是异步的，谨慎使用"""
    ...
def DzGetJassStringTableCount() -> int:
    """[KKAPI] 获取字符串数量"""
    ...
def DzModelRemoveFromCache(path: str) -> None:
    """[KKAPI] 清除模型内存缓存"""
    ...
def DzModelRemoveAllFromCache() -> None:
    """[KKAPI] 清除所有模型内存缓存"""
    ...
def DzFrameGetInfoPanelSelectButton(index: int) -> int:
    """[KKAPI] 获取框选控件
    鼠标框选单位后，控制面板的队列单位头像控件"""
    ...
def DzFrameGetInfoPanelBuffButton(index: int) -> int:
    """[KKAPI] 获取BUFF控件
    控制面板的单位属性下面的魔法效果buff控件"""
    ...
def DzFrameGetPeonBar() -> int:
    """[KKAPI] 获取农民控件"""
    ...
def DzFrameGetCommandBarButtonNumberText(whichframe: int) -> int:
    """[KKAPI] 获取技能右下角数字文本控件"""
    ...
def DzFrameGetCommandBarButtonNumberOverlay(whichframe: int) -> int:
    """[KKAPI] 获取技能右下角数字文本框体"""
    ...
def DzFrameGetCommandBarButtonCooldownIndicator(whichframe: int) -> int:
    """[KKAPI] 获取技能冷却指示器
    控件类型为sprite frame"""
    ...
def DzFrameGetCommandBarButtonAutoCastIndicator(whichframe: int) -> int:
    """[KKAPI] 获取技能自动施法指示器
    控件类型为sprite frame"""
    ...
def DzToggleFPS(show: bool) -> None:
    """[KKAPI] 设置FPS显示/隐藏"""
    ...
def DzGetFPS() -> int:
    """[KKAPI] 获取 FPS 帧数"""
    ...
def DzFrameWorldToMinimapPosX(x: float, y: float) -> float:
    """[KKAPI] 转换地图坐标为小地图x坐标
    小地图左下角为（0,0）"""
    ...
def DzFrameWorldToMinimapPosY(x: float, y: float) -> float:
    """[KKAPI] 转换地图坐标为小地图y坐标
    小地图左下角为（0,0）"""
    ...
def DzWidgetSetMinimapIcon(whichunit: unit, path: str) -> None:
    """[KKAPI] 自定义指定单位的小地图图标
    图标大小只支持16×16，设置图标之前需要开启：中立建筑 - 小地图特殊标志"""
    ...
def DzWidgetSetMinimapIconEnable(whichunit: unit, enable: bool) -> None:
    """[KKAPI] 开启/关闭自定义指定单位的小地图图标"""
    ...
def DzFrameGetWorldFrameMessage() -> int:
    """[KKAPI] 游戏提示信息界面
    如建筑升级完成提示"""
    ...
def DzSimpleMessageFrameAddMessage(whichframe: int, text: str, color: int, duration: float, permanent: bool) -> None:
    """[KKAPI] 显示游戏提示信息"""
    ...
def DzSimpleMessageFrameClear(whichframe: int) -> None:
    """[KKAPI] 清理游戏提示信息"""
    ...
def DzConvertScreenPositionX(x: float, y: float) -> float:
    """[KKAPI] 转换屏幕坐标到世界x坐标"""
    ...
def DzConvertScreenPositionY(x: float, y: float) -> float:
    """[KKAPI] 转换屏幕坐标到世界y坐标"""
    ...
def DzRegisterOnBuildLocal(func: code) -> None:
    """[KKAPI] 监听建筑选位置"""
    ...
def DzGetOnBuildOrderId() -> int:
    """[KKAPI] 获取建造的命令id
    用于监听建筑选位置后"""
    ...
def DzGetOnBuildOrderType() -> int:
    """[KKAPI] 获取建造的命令类型
    用于监听建筑选位置后"""
    ...
def DzGetOnBuildAgent() -> widget:
    """[KKAPI] 获取预建造对象
    用于监听建筑选位置后"""
    ...
def DzRegisterOnTargetLocal(func: code) -> None:
    """[KKAPI] 监听技能预选目标"""
    ...
def DzGetOnTargetAbilId() -> int:
    """[KKAPI] 获取监听到的技能
    用于监听技能预选后"""
    ...
def DzGetOnTargetOrderId() -> int:
    """[KKAPI] 获取监听到技能预选命令
    用于监听技能预选后"""
    ...
def DzGetOnTargetOrderType() -> int:
    """[KKAPI] 获取监听到技能预选命令类型
    用于监听技能预选后"""
    ...
def DzGetOnTargetAgent() -> widget:
    """[KKAPI] 获取监听到技能预选目标
    用于监听技能预选后"""
    ...
def DzGetOnTargetInstantTarget() -> widget:
    """[KKAPI] 获取监听到技能预选目标
    用于监听技能预选后"""
    ...
def DzOpenQQGroupUrl(url: str) -> bool:
    """[KKAPI] 打开QQ群链接
    必须包括http://qm.qq.com开头的QQ群链接，调用后触发玩家加群，注意每分钟只能触发一次。"""
    ...
def DzFrameEnableClipRect(enable: bool) -> None:
    """[KKAPI] 游戏界面限制设置
    当为 ‘否’ 时游戏里的界面可以拖到游戏外面"""
    ...
def DzSetUnitName(whichUnit: unit, name: str) -> None:
    """[KKAPI] 设置单位名字"""
    ...
def DzSetUnitPortrait(whichUnit: unit, modelFile: str) -> None:
    """[KKAPI] 设置单位头像模型"""
    ...
def DzSetUnitDescription(whichUnit: unit, value: str) -> None:
    """[KKAPI] 设置单位描述"""
    ...
def DzSetUnitMissileArc(whichUnit: unit, arc: float) -> None:
    """[KKAPI] 设置单位普攻弹道弧度"""
    ...
def DzSetUnitMissileModel(whichUnit: unit, modelFile: str) -> None:
    """[KKAPI] 设置单位普攻弹道模型"""
    ...
def DzSetUnitProperName(whichUnit: unit, name: str) -> None:
    """[KKAPI] 设置英雄称谓"""
    ...
def DzSetUnitMissileHoming(whichUnit: unit, enable: bool) -> None:
    """[KKAPI] 设置单位普攻弹道自导允许"""
    ...
def DzSetUnitMissileSpeed(whichUnit: unit, speed: float) -> None:
    """[KKAPI] 设置单位普攻弹道速度"""
    ...
def DzSetEffectVisible(whichHandle: effect, enable: bool) -> None:
    """[KKAPI] 特效显示/隐藏"""
    ...
def DzReviveUnit(whichUnit: unit, whichPlayer: player, hp: float, mp: float, x: float, y: float) -> None:
    """[KKAPI] 复活单位"""
    ...
def DzGetAttackAbility(whichUnit: unit) -> ability:
    """[KKAPI] 获取普攻技能"""
    ...
def DzAttackAbilityEndCooldown(whichHandle: ability) -> None:
    """[KKAPI] 结束普攻技能CD"""
    ...
def EXSetUnitArrayString(uid: int, id: int, n: int, name: str) -> bool:
    """[KKAPI]"""
    ...
def EXSetUnitInteger(uid: int, id: int, n: int) -> bool:
    """[KKAPI]"""
    ...
def DzDoodadCreate(id: int, var: int, x: float, y: float, z: float, rotate: float, scale: float) -> int:
    """[KKAPI] 新建地形装饰物"""
    ...
def DzDoodadGetTypeId(doodad: int) -> int:
    """[KKAPI] 装饰物的类型ID"""
    ...
def DzDoodadSetModel(doodad: int, modelFile: str) -> None:
    """[KKAPI] 设置装饰物模型"""
    ...
def DzDoodadSetTeamColor(doodad: int, color: int) -> None:
    """[KKAPI] 改变装饰物队伍颜色"""
    ...
def DzDoodadSetColor(doodad: int, color: int) -> None:
    """[KKAPI] 设置装饰物颜色"""
    ...
def DzDoodadGetX(doodad: int) -> float:
    """[KKAPI] 装饰物的X坐标"""
    ...
def DzDoodadGetY(doodad: int) -> float:
    """[KKAPI] 装饰物的Y坐标"""
    ...
def DzDoodadGetZ(doodad: int) -> float:
    """[KKAPI] 装饰物的Z坐标"""
    ...
def DzDoodadSetPosition(doodad: int, x: float, y: float, z: float) -> None:
    """[KKAPI] 设置装饰物位置"""
    ...
def DzDoodadSetOrientMatrixRotate(doodad: int, angle: float, axisX: float, axisY: float, axisZ: float) -> None:
    """[KKAPI] 设置装饰物旋转"""
    ...
def DzDoodadSetOrientMatrixScale(doodad: int, x: float, y: float, z: float) -> None:
    """[KKAPI] 修改装饰物尺寸"""
    ...
def DzDoodadSetOrientMatrixResize(doodad: int) -> None:
    """[KKAPI] 装饰物重置大小"""
    ...
def DzDoodadSetVisible(doodad: int, enable: bool) -> None:
    """[KKAPI] 装饰物显示/隐藏"""
    ...
def DzDoodadSetAnimation(doodad: int, animName: str, animRandom: bool) -> None:
    """[KKAPI] 装饰物播放动画"""
    ...
def DzDoodadSetTimeScale(doodad: int, scale: float) -> None:
    """[KKAPI] 设置装饰物动画播放速度"""
    ...
def DzDoodadGetTimeScale(doodad: int) -> float:
    """[KKAPI] 装饰物动画播放速度"""
    ...
def DzDoodadGetCurrentAnimationIndex(doodad: int) -> int:
    """[KKAPI] 装饰物当前动画编号"""
    ...
def DzDoodadGetAnimationCount(doodad: int) -> int:
    """[KKAPI] 装饰物动画数量"""
    ...
def DzDoodadGetAnimationName(doodad: int, index: int) -> str:
    """[KKAPI] 装饰物动画名"""
    ...
def DzDoodadGetAnimationTime(doodad: int, index: int) -> int:
    """[KKAPI] 装饰物动画时间"""
    ...
def DzUnlockOpCodeLimit(enable: bool) -> None:
    """[KKAPI] 解锁JASS字节码限制 [NEW]"""
    ...
def DzSetClipboard(content: str) -> bool:
    """[KKAPI] 设置剪切板 [NEW]"""
    ...
def DzDoodadRemove(doodad: int) -> None:
    """[KKAPI] 删除装饰物  [NEW]"""
    ...
def DzRemovePlayerTechResearched(whichPlayer: player, techid: int, removelevels: int) -> None:
    """[KKAPI] 降低玩家科技等级 [NEW]"""
    ...
def DzUnitFindAbility(whichUnit: unit, abilcode: int) -> ability:
    """[KKAPI] 获取单位的指定技能"""
    ...
def DzAbilitySetStringData(whichAbility: ability, key: str, value: str) -> None:
    """[KKAPI] 设置技能数据-字符串"""
    ...
def DzAbilitySetEnable(whichAbility: ability, enable: bool, hideUI: bool) -> None:
    """[KKAPI] 设置技能启用/禁用"""
    ...
def DzUnitSetMoveType(whichUnit: unit, moveType: str) -> None:
    """[KKAPI] 设置单位实例的移动类型"""
    ...
def DzFrameGetWidth(frame: int) -> float:
    """[KKAPI] 获取控件宽度"""
    ...
def DzFrameSetAnimateByIndex(frame: int, index: int, flag: int) -> None:
    """[KKAPI] 设置模型界面播放动画（编号）"""
    ...
def DzSetUnitDataCacheInteger(uid: int, id: int, index: int, v: int) -> None:
    """[KKAPI]"""
    ...
def DzUnitUIAddLevelArrayInteger(uid: int, id: int, lv: int, v: int) -> None:
    """[KKAPI]"""
    ...
def DzItemSetModel(whichItem: item, file: str) -> None:
    """[KKAPI] 设置物品模型 [NEW]"""
    ...
def DzItemSetVertexColor(whichItem: item, color: int) -> None:
    """[KKAPI] 设置物品颜色 [NEW]"""
    ...
def DzItemSetAlpha(whichItem: item, color: int) -> None:
    """[KKAPI] 设置物品透明度(0-255) [NEW]"""
    ...
def DzItemSetPortrait(whichItem: item, modelPath: str) -> None:
    """[KKAPI] 设置物品头像 [NEW]"""
    ...
def DzFrameHookHpBar(func: code) -> None:
    """[KKAPI] 血条刷新事件 [NEW]"""
    ...
def DzFrameGetTriggerHpBarUnit() -> unit:
    """[KKAPI] 触发血条的单位 [NEW]
    用于血条刷新事件下"""
    ...
def DzFrameGetTriggerHpBar() -> int:
    """[KKAPI] 触发的血条 [NEW]
    用于血条刷新事件下"""
    ...
def DzFrameGetUnitHpBar(whichUnit: unit) -> int:
    """[KKAPI] 获取单位血条 [NEW]
    获取单位血条"""
    ...
def DzGetCursorFrame() -> int:
    """[KKAPI] 鼠标界面 [NEW]"""
    ...
def DzFrameGetPointValid(frame: int, anchor: int) -> bool:
    """[KKAPI] 是否有指定锚点 [NEW]"""
    ...
def DzFrameGetPointRelative(frame: int, anchor: int) -> int:
    """[KKAPI] 获取相对锚点所在界面 [NEW]"""
    ...
def DzFrameGetPointRelativePoint(frame: int, anchor: int) -> int:
    """[KKAPI] 获取相对锚点的界面锚点 [NEW]"""
    ...
def DzFrameGetPointX(frame: int, anchor: int) -> float:
    """[KKAPI] 获取锚点X坐标 [NEW]"""
    ...
def DzFrameGetPointY(frame: int, anchor: int) -> float:
    """[KKAPI] 获取锚点Y坐标 [NEW]"""
    ...
def DzWriteLog(msg: str) -> None:
    """[KKAPI] 打印调试信息到平台日志 [NEW]
    用于调试，打印信息到平台日志文件"""
    ...
def DzTextTagGetFont() -> str:
    """[KKAPI] 获取当前漂浮文字的字体 [NEW]"""
    ...
def DzTextTagSetFont(fileName: str) -> None:
    """[KKAPI] 设置漂浮文字字体 [NEW]"""
    ...
def DzTextTagSetStartAlpha(t: texttag, alpha: int) -> None:
    """[KKAPI] 设置漂浮文字透明度 [NEW]"""
    ...
def DzTextTagGetShadowColor(t: texttag) -> int:
    """[KKAPI] 获取漂浮文字的阴影颜色 [NEW]"""
    ...
def DzTextTagSetShadowColor(t: texttag, color: int) -> None:
    """[KKAPI] 设置漂浮文字阴影颜色 [NEW]"""
    ...
def DzGroupGetCount(g: group) -> int:
    """[KKAPI] 获取单位组里单位数量 [NEW]"""
    ...
def DzGroupGetUnitAt(g: group, index: int) -> unit:
    """[KKAPI] 获取单位组里指定索引的单位 [NEW]"""
    ...
def DzUnitCreateIllusion(p: player, unitId: int, x: float, y: float, face: float) -> unit:
    """[KKAPI] 创建幻象单位 [NEW]"""
    ...
def DzUnitCreateIllusionFromUnit(u: unit) -> unit:
    """[KKAPI] 为单位创建幻象 [NEW]"""
    ...
def DzStringContains(s: str, whichString: str, caseSensitive: bool) -> bool:
    """[KKAPI] 检查字符串是否包含指定的子字符串 [NEW]"""
    ...
def DzStringFind(s: str, whichString: str, off: int, caseSensitive: bool) -> int:
    """[KKAPI] 字符串中查找子字符串并返回其位置 [NEW]"""
    ...
def DzStringFindFirstOf(s: str, whichString: str, off: int, caseSensitive: bool) -> int:
    """[KKAPI] 检测字符串里第一个包含指定字符串里任意字符的位置 [NEW]"""
    ...
def DzStringFindFirstNotOf(s: str, whichString: str, off: int, caseSensitive: bool) -> int:
    """[KKAPI] 检查字符串第一个不包含指定字符串里任意字符的位置 [NEW]"""
    ...
def DzStringFindLastOf(s: str, whichString: str, off: int, caseSensitive: bool) -> int:
    """[KKAPI] 从后往前查找字符串中包含指定字符串任意字符的所在位置 [NEW]"""
    ...
def DzStringFindLastNotOf(s: str, whichString: str, off: int, caseSensitive: bool) -> int:
    """[KKAPI] 从后往前查找字符串中不包含指定字符串任意字符的所在位置 [NEW]"""
    ...
def DzStringTrimLeft(s: str) -> str:
    """[KKAPI] 删除字符串左边的空格 [NEW]"""
    ...
def DzStringTrimRight(s: str) -> str:
    """[KKAPI] 删除字符串右边的空格 [NEW]"""
    ...
def DzStringTrim(s: str) -> str:
    """[KKAPI] 删除字符串两边的空格 [NEW]"""
    ...
def DzStringReverse(s: str) -> str:
    """[KKAPI] 反转字符串 [NEW]"""
    ...
def DzStringReplace(s: str, whichString: str, replaceWith: str, caseSensitive: bool) -> str:
    """[KKAPI] 字符串全局替换 [NEW]"""
    ...
def DzStringInsert(s: str, whichPosition: int, whichString: str) -> str:
    """[KKAPI] 插入字符串 [NEW]"""
    ...
def DzBitGet(i: int, byteIndex: int) -> int:
    """[KKAPI] 整数的2进制的位值 [NEW]"""
    ...
def DzBitSet(i: int, byteIndex: int, byteValue: int) -> int:
    """[KKAPI] 设置整数的2进制的位值 [NEW]"""
    ...
def DzBitGetByte(i: int, byteIndex: int) -> int:
    """[KKAPI] 整数的256进制的位值 [NEW]"""
    ...
def DzBitSetByte(i: int, byteIndex: int, byteValue: int) -> int:
    """[KKAPI] 设置整数的256进制的位值 [NEW]"""
    ...
def DzBitNot(i: int) -> int:
    """[KKAPI] 按位取反 [NEW]"""
    ...
def DzBitAnd(a: int, b: int) -> int:
    """[KKAPI] 按位与 [NEW]"""
    ...
def DzBitOr(a: int, b: int) -> int:
    """[KKAPI] 按位或 [NEW]"""
    ...
def DzBitXor(a: int, b: int) -> int:
    """[KKAPI] 按位异或 [NEW]"""
    ...
def DzBitShiftLeft(i: int, bitsToShift: int) -> int:
    """[KKAPI] 按位左移 [NEW]"""
    ...
def DzBitShiftRight(i: int, bitsToShift: int) -> int:
    """[KKAPI] 按位右移 [NEW]"""
    ...
def DzBitToInt(b1: int, b2: int, b3: int, b4: int) -> int:
    """[KKAPI] 4字节组合为整数 [NEW]
    这里组合是256进制，组合的结果其实是DCBA"""
    ...
def DzQueueGroupImmediateOrderById(whichGroup: group, order: int) -> bool:
    """[KKAPI] 对单位组添加命令到队列(无目标) [NEW]"""
    ...
def DzQueueGroupPointOrderById(whichGroup: group, order: int, x: float, y: float) -> bool:
    """[KKAPI] 对单位组添加命令到队列(指定坐标) [NEW]"""
    ...
def DzQueueGroupTargetOrderById(whichGroup: group, order: int, targetWidget: widget) -> bool:
    """[KKAPI]"""
    ...
def DzQueueIssueImmediateOrderById(whichUnit: unit, order: int) -> bool:
    """[KKAPI] 对单位添加命令到队列(无目标) [NEW]"""
    ...
def DzQueueIssuePointOrderById(whichUnit: unit, order: int, x: float, y: float) -> bool:
    """[KKAPI] 对单位添加命令到队列(指定坐标) [NEW]"""
    ...
def DzQueueIssueTargetOrderById(whichUnit: unit, order: int, targetWidget: widget) -> bool:
    """[KKAPI]"""
    ...
def DzQueueIssueInstantPointOrderById(whichUnit: unit, order: int, x: float, y: float, instantTargetWidget: widget) -> bool:
    """[KKAPI]"""
    ...
def DzQueueIssueInstantTargetOrderById(whichUnit: unit, order: int, targetWidget: widget, instantTargetWidget: widget) -> bool:
    """[KKAPI]"""
    ...
def DzQueueIssueBuildOrderById(whichPeon: unit, unitId: int, x: float, y: float) -> bool:
    """[KKAPI] 对单位添加建造命令到队列 [NEW]"""
    ...
def DzQueueIssueNeutralImmediateOrderById(forWhichPlayer: player, neutralStructure: unit, unitId: int) -> bool:
    """[KKAPI] 添加中介命令到队列(无目标) [NEW]"""
    ...
def DzQueueIssueNeutralPointOrderById(forWhichPlayer: player, neutralStructure: unit, unitId: int, x: float, y: float) -> bool:
    """[KKAPI] 添加中介命令到队列(指定坐标) [NEW]"""
    ...
def DzQueueIssueNeutralTargetOrderById(forWhichPlayer: player, neutralStructure: unit, unitId: int, target: widget) -> bool:
    """[KKAPI]"""
    ...
def DzUnitOrdersCount(u: unit) -> int:
    """[KKAPI] 获取单位的命令数量 [NEW]"""
    ...
def DzUnitOrdersClear(u: unit, onlyQueued: bool) -> None:
    """[KKAPI] 清除单位命令队列 [NEW]"""
    ...
def DzUnitOrdersExec(u: unit) -> None:
    """[KKAPI] 执行单位的命令队列 [NEW]"""
    ...
def DzUnitOrdersForceStop(u: unit, clearQueue: bool) -> None:
    """[KKAPI] 强制停止单位当前命令 [NEW]"""
    ...
def DzUnitOrdersReverse(u: unit) -> None:
    """[KKAPI] 反转单位命令队列 [NEW]
    原本单位添加命令队列后，会"""
    ...
def DzXlsxOpen(filePath: str) -> int:
    """[KKAPI] 打开Excel文件 [NEW]
    会返回一个工作表"""
    ...
def DzXlsxClose(docHandle: int) -> bool:
    """[KKAPI] 关闭工作表 [NEW]"""
    ...
def DzXlsxWorksheetGetRowCount(docHandle: int, sheetName: str) -> int:
    """[KKAPI] 工作表的总行数 [NEW]"""
    ...
def DzXlsxWorksheetGetColumnCount(docHandle: int, sheetName: str) -> int:
    """[KKAPI] 工作表的总列数 [NEW]"""
    ...
def DzXlsxWorksheetGetCellType(docHandle: int, sheetName: str, row: int, column: int) -> int:
    """[KKAPI] 单元格的数据类型 [NEW]
    0=None,1=String,2=Integer,3=Boolean,4=Real"""
    ...
def DzXlsxWorksheetGetCellString(docHandle: int, sheetName: str, row: int, column: int) -> str:
    """[KKAPI] 工作表的值（字符串） [NEW]"""
    ...
def DzXlsxWorksheetGetCellInteger(docHandle: int, sheetName: str, row: int, column: int) -> int:
    """[KKAPI] 工作表的值（整数） [NEW]"""
    ...
def DzXlsxWorksheetGetCellBoolean(docHandle: int, sheetName: str, row: int, column: int) -> bool:
    """[KKAPI] 工作表的值（布尔值） [NEW]"""
    ...
def DzXlsxWorksheetGetCellFloat(docHandle: int, sheetName: str, row: int, column: int) -> float:
    """[KKAPI] 工作表的值（实数） [NEW]"""
    ...
def DzFrameSetTexCoord(frame: int, left: float, top: float, right: float, bottom: float) -> None:
    """[KKAPI] 设置界面纹理坐标 [NEW]"""
    ...
def DzSetUnitAbilityRange(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能施法距离"""
    ...
def DzGetUnitAbilityRange(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能施法距离"""
    ...
def DzSetUnitAbilityArea(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能施法范围"""
    ...
def DzGetUnitAbilityArea(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能施法范围"""
    ...
def DzSetUnitAbilityCool(Unit: unit, abil_code: int, cool: float, max_cool: float) -> bool:
    """[KKAPI] 技能 - 设置技能冷却时间"""
    ...
def DzGetUnitAbilityCool(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能当前冷却时间"""
    ...
def DzGetUnitAbilityMaxCool(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能最大冷却时间"""
    ...
def DzSetUnitAbilityDataA(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能数据A"""
    ...
def DzGetUnitAbilityDataA(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能数据A"""
    ...
def DzSetUnitAbilityDataB(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能数据B"""
    ...
def DzGetUnitAbilityDataB(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能数据B"""
    ...
def DzSetUnitAbilityDataC(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能数据C"""
    ...
def DzGetUnitAbilityDataC(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能数据C"""
    ...
def DzSetUnitAbilityDataD(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能数据D"""
    ...
def DzGetUnitAbilityDataD(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能数据D"""
    ...
def DzSetUnitAbilityDataE(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能数据E"""
    ...
def DzGetUnitAbilityDataE(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能数据E"""
    ...
def DzSetUnitAbilityButtonPos(Unit: unit, abil_code: int, x: int, y: int) -> bool:
    """[KKAPI] 技能 - 设置技能按钮位置"""
    ...
def DzSetUnitAbilityHotkey(Unit: unit, abil_code: int, key: str) -> bool:
    """[KKAPI] 技能 - 设置技能快捷键"""
    ...
def DzConvertTargs2Str(targs: int) -> str:
    """[KKAPI] 转化 - 目标允许整数转字符串"""
    ...
def DzConvertStr2Targs(targs: str) -> int:
    """[KKAPI] 转化 - 目标允许字符串转整数
    例如“ground,friend,vuln,invu”"""
    ...
def DzSetUnitAbilityTargs(Unit: unit, abil_code: int, value: int) -> bool:
    """[KKAPI] 技能 - 设置技能目标允许"""
    ...
def DzGetUnitAbilityTargs(Unit: unit, abil_code: int) -> int:
    """[KKAPI] 技能 - 获取技能目标允许"""
    ...
def DzSetUnitAbilityCost(Unit: unit, abil_code: int, value: int) -> bool:
    """[KKAPI] 技能 - 设置技能魔法消耗"""
    ...
def DzGetUnitAbilityCost(Unit: unit, abil_code: int) -> int:
    """[KKAPI] 技能 - 获取技能魔法消耗"""
    ...
def DzSetUnitAbilityReqLevel(Unit: unit, abil_code: int, value: int) -> bool:
    """[KKAPI] 技能 - 设置技能等级要求"""
    ...
def DzGetUnitAbilityReqLevel(Unit: unit, abil_code: int) -> int:
    """[KKAPI] 技能 - 获取技能等级要求"""
    ...
def DzSetUnitAbilityUnitId(Unit: unit, abil_code: int, value: int) -> bool:
    """[KKAPI] 技能 - 设置建造技能单位ID（象牙塔）"""
    ...
def DzGetUnitAbilityUnitId(Unit: unit, abil_code: int) -> int:
    """[KKAPI] 技能 - 获取建造技能单位ID（象牙塔）
    象牙塔或者变身类技能有效"""
    ...
def DzSetUnitAbilityBuildOrderId(Unit: unit, abil_code: int, value: int) -> bool:
    """[KKAPI] 技能 - 设置建造技能命令ID（象牙塔）"""
    ...
def DzGetUnitAbilityBuildOrderId(Unit: unit, abil_code: int) -> int:
    """[KKAPI] 技能 - 获取建造技能命令ID（象牙塔）
    象牙塔类的技能有效"""
    ...
def DzSetUnitAbilityBuildModel(Unit: unit, abil_code: int, model_path: str, model_scale: float) -> bool:
    """[KKAPI] 技能 - 设置建造技能模型（象牙塔）"""
    ...
def DzUnitHasAbility(Unit: unit, abil_code: int) -> bool:
    """[KKAPI] 技能 - 判断单位是否拥有技能 (包含模版技能)
    单位拥有指定id 或者 指定模板id, 真实的模板技能id在 编辑器里units\\abilitydata.slk 里面的code列里"""
    ...
def KKCreateCommandButton() -> int:
    """[KKAPI] 技能 - 创建技能按钮控件
    创建的技能按钮可以拿来绑定技能。"""
    ...
def KKDestroyCommandButton(btn: int) -> None:
    """[KKAPI] 技能按钮 - 删除技能按钮"""
    ...
def KKCommandButtonClick(btn: int, mouse_type: int) -> None:
    """[KKAPI] 技能按钮 - 鼠标点击技能按钮"""
    ...
def KKCommandTargetClick(mouse_type: int, target: widget) -> bool:
    """[KKAPI] 技能按钮 - 目标指示器点击目标单位"""
    ...
def KKCommandTerrainClick(mouse_type: int, x: float, y: float, z: float) -> bool:
    """[KKAPI] 技能按钮 - 目标指示器点击地面坐标"""
    ...
def KKSetCommandUnitAbility(btn: int, Unit: unit, abil_code: int) -> None:
    """[KKAPI] 技能按钮 - 绑定单位技能"""
    ...
def DzItemGetVertexColor(Item: item) -> int:
    """[KKAPI] 物品 - 获取物品颜色"""
    ...
def DzItemSetSize(Item: item, size: float) -> None:
    """[KKAPI] 物品 - 物品大小"""
    ...
def DzItemGetSize(Item: item) -> float:
    """[KKAPI] 物品 - 获取物品大小"""
    ...
def DzItemMatRotateX(Item: item, x: float) -> None:
    """[KKAPI] 物品 - 模型按照X轴旋转"""
    ...
def DzItemMatRotateY(Item: item, y: float) -> None:
    """[KKAPI] 物品 - 模型按照Y轴旋转"""
    ...
def DzItemMatRotateZ(Item: item, z: float) -> None:
    """[KKAPI] 物品 - 模型按照Z轴旋转"""
    ...
def DzItemMatScale(Item: item, x: float, y: float, z: float) -> None:
    """[KKAPI] 物品 - 模型按照XYZ轴缩放"""
    ...
def DzItemMatReset(Item: item) -> None:
    """[KKAPI] 物品 - 模型重置旋转缩"""
    ...
def DzGetLastSelectedItem() -> item:
    """[KKAPI] 物品 - 当前选择的物品(异步)
    获取的物品是异步的，请谨慎操作"""
    ...
def DzSetPariticle2Size(Widget: agent, scale: float) -> None:
    """[KKAPI]"""
    ...
def DzSetUnitCollisionSize(Unit: unit, size: float) -> None:
    """[KKAPI] 单位 - 修改单位碰撞体积"""
    ...
def DzGetUnitCollisionSize(Unit: unit) -> float:
    """[KKAPI] 单位 - 获取单位的碰撞体积"""
    ...
def DzSetWidgetTexture(Handle: agent, TexturePath: str, ReplaceId: int) -> None:
    """[KKAPI]"""
    ...
def DzSetUnitSelectScale(Unit: unit, scale: float) -> None:
    """[KKAPI] 单位 - 修改单位选择圈缩放"""
    ...
def DzSetUnitHitIgnore(Unit: unit, ignore: bool) -> None:
    """[KKAPI] 单位 - 设置单位是否忽略点击"""
    ...
def DzEffectBindEffect(Handle: agent, AttachName: str, eff: effect) -> None:
    """[KKAPI] 特效 - 特效绑定特效"""
    ...
def DzFrameSetIgnoreTrackEvents(frame: int, ignore: bool) -> None:
    """[KKAPI] 界面 - 设置Frame控件忽略点击事件
    只能用在Frame类型的控件, 对SimpleFrame类型的控件无效, 忽略后可以鼠标穿透地面, 不忽略则会挡住鼠标点击。"""
    ...
def DzFrameAddModel(parent_frame: int) -> int:
    """[KKAPI] 界面 - 创建ui模型控件
    用来显示3d模型用的，需要手动设置镜头参数，旋转缩放才能正确显示。"""
    ...
def DzFrameSetModel2(model_frame: int, model_file: str, team_color_id: int) -> None:
    """[KKAPI] 界面 - ui模型 - 设置模型文件
    只能是ui模型控件, 队伍颜色id是0~15 0为红色"""
    ...
def DzFrameAddModelEffect(model_frame: int, attach_point: str, model_file: str) -> int:
    """[KKAPI] 界面 - ui模型 - 添加绑定特效
    重置模型后自动失效，只能是ui模型控件, 返回effect_frame"""
    ...
def DzFrameRemoveModelEffect(model_frame: int, effect_frame: int) -> None:
    """[KKAPI] 界面 - ui模型 - 移除绑定特效
    effect_frame只能是ui模型添加绑定特效的返回值"""
    ...
def DzFrameSetModelAnimationByIndex(model_frame: int, anim_index: int) -> None:
    """[KKAPI] 界面 - ui模型 - 播放动画指定索引
    可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelAnimation(model_frame: int, animation: str) -> None:
    """[KKAPI] 界面 - ui模型 - 播放动画指定动画名
    可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelCameraSource(model_frame: int, x: float, y: float, z: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置场景内镜头源点
    只能是ui模型控件"""
    ...
def DzFrameSetModelCameraTarget(model_frame: int, x: float, y: float, z: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置场景内镜头目标点
    只能是ui模型控件"""
    ...
def DzFrameSetModelSize(model_frame: int, size: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置缩放大小
    设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameGetModelSize(model_frame: int) -> float:
    """[KKAPI] 界面 - ui模型 - 获取缩放大小
    可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelPosition(model_frame: int, x: float, y: float, z: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置场景内的坐标(X Y Z)
    设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelX(model_frame: int, x: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置场景内的坐标X轴
    设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameGetModelX(model_frame: int) -> float:
    """[KKAPI] 界面 - ui模型 - 获取场景内的坐标X轴
    可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelY(model_frame: int, y: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置场景内的坐标Y轴
    设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameGetModelY(model_frame: int) -> float:
    """[KKAPI] 界面 - ui模型 - 获取场景内的坐标Y轴
    可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelZ(model_frame: int, z: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置场景内的坐标Z轴
    设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameGetModelZ(model_frame: int) -> float:
    """[KKAPI] 界面 - ui模型 - 获取场景内的坐标Z轴
    可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelSpeed(model_frame: int, speed: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置动画播放速度
    设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameGetModelSpeed(model_frame: int) -> float:
    """[KKAPI] 界面 - ui模型 - 获取动画播放速度
    可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelScale(model_frame: int, x: float, y: float, z: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置矩阵缩放
    每次调用累计乘法计算缩放, 设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelMatReset(model_frame: int) -> None:
    """[KKAPI] 界面 - ui模型 - 设置矩阵重置
    缩放重置为1, 旋转清零, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelRotateX(model_frame: int, x: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置矩阵旋转X轴
    每次调用累计乘法计算, 不想累计的重置后再设置, 设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelRotateY(model_frame: int, y: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置矩阵旋转Y轴
    每次调用累计乘法计算, 不想累计的重置后再设置, 设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelRotateZ(model_frame: int, z: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置矩阵旋转Z轴
    每次调用累计乘法计算, 不想累计的重置后再设置, 设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelColor(model_frame: int, color: int) -> None:
    """[KKAPI] 界面 - ui模型 - 设置模型颜色
    包含透明通道, 设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameGetModelColor(model_frame: int) -> int:
    """[KKAPI] 界面 - ui模型 - 获取颜色
    可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelTexture(model_frame: int, texture_file: str, replace_texutre_id: int) -> None:
    """[KKAPI] 界面 - ui模型 - 替换模型id贴图
    id是指模型里指定的纹理id, 设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzFrameSetModelParticle2Size(model_frame: int, scale: float) -> None:
    """[KKAPI] 界面 - ui模型 - 设置粒子2缩放大小
    必须是有粒子2的模型, 缩放是乘法计算需要大于0, 设置模型后会重置, 可以是ui模型控件、SPRITE、MODEL类型的控件"""
    ...
def DzGetGlueUI() -> int:
    """[KKAPI] 界面 - 获取游戏外界面底层
    返回GlueUI, 从config房间界面到加载界面完成 都属于GlueUI, 进入游戏后属于GameUI"""
    ...
def DzFrameGetMouse() -> int:
    """[KKAPI] 界面 - 获取鼠标控件
    返回的是SPRITE模型控件，可以通过缩放大小为0来隐藏鼠标, 需要注意的是游戏内跟游戏外鼠标UI不一样，可以游戏开始0秒之后再获取使用。"""
    ...
def DzFrameGetContext(frame: int) -> int:
    """[KKAPI] 界面 - 获取控件绑定的整数
    相当于获取 <<新建Frame [Tag]:DzCreateFrameByTagName>> 函数最后一个参数"""
    ...
def DzFrameGetName(frame: int) -> str:
    """[KKAPI] 界面 - 获取控件的全局名字
    相当于获取 <<新建Frame [Tag]:DzCreateFrameByTagName>> 函数第2个参数"""
    ...
def DzFrameSetNameContext(frame: int, name: str, context: int) -> None:
    """[KKAPI] 界面 - 设置控件全局名字跟绑定整数
    相当于修改 <<新建Frame [Tag]:DzCreateFrameByTagName>> 函数的第2个参数，跟最后一个参数,全局名字不能重复，否则退出游戏时会崩溃，可以使用修改后的名字跟整数查找控件，支持Frame、SimpleFrame、SimpleTexture、SimpleStringFont"""
    ...
def DzFrameSetTextFontSpacing(text_frame: int, spacing: float) -> None:
    """[KKAPI] 界面 - 设置文本控件字间距
    只能TEXT类型控件使用"""
    ...
def KKCommandGetCooldownModel(cmd_btn: int) -> int:
    """[KKAPI] 界面 - 获取技能/物品按钮的冷却模型控件
    获取技能或者物品按钮上面的 冷却模型控件，相当于是SPRITE类型的控件"""
    ...
def KKCommandSetCooldownModelSize(cmd_btn: int, size: float) -> None:
    """[KKAPI] 界面 - 设置技能/物品按钮的冷却模型缩放大小
    只能技能/物品按钮使用, 修改按钮大小后，需要手动缩放一次cd模型的缩放比例"""
    ...
def KKCommandSetCooldownModelSize2(cmd_btn: int, width: float, height: float) -> None:
    """[KKAPI] 界面 - 设置技能/物品按钮的冷却模型缩放指定宽高比例
    只能技能/物品按钮使用, 修改按钮大小后，需要手动缩放一次cd模型的缩放比例"""
    ...
def DzGetPlayerLastSelectedItem(p: player) -> item:
    """[KKAPI] 物品 - 玩家当前选择的物品(同步)
    返回值是同步的。每次选择物品后会延迟0.1秒刷新返回值。"""
    ...
def DzGetCacheModelCount() -> int:
    """[KKAPI] 获取当前缓存模型的数量
    返回值异步的，用来检测当前游戏模型数量用的"""
    ...
def DzSetMaxFps(max_fps: int) -> None:
    """[KKAPI] 游戏 - 限制最高帧数
    跟解锁上限不同，只能60之内, 例如30帧用来模拟卡顿的游戏环境"""
    ...
def DzEnableDrawSkillPanel(u: unit, is_enable: bool) -> None:
    """[KKAPI] 允许查看指定单位技能
    开启后可以看友军或敌军单位的技能"""
    ...
def DzEnableDrawSkillPanelByPlayer(p: player, is_enable: bool) -> None:
    """[KKAPI] 允许查看指定玩家单位技能
    开启后可以看友军或敌军单位的技能"""
    ...
def DzSetEffectFogVisible(eff: effect, is_visible: bool) -> None:
    """[KKAPI] 特效 - 设置特效迷雾可见
    只能对创建到地面的特效使用。迷雾即非视野 非黑色阴影的区域"""
    ...
def DzSetEffectMaskVisible(eff: effect, is_visible: bool) -> None:
    """[KKAPI] 特效 - 设置特效黑色阴影可见
    只能对创建到地面的特效使用。 黑色阴影即未解锁的区域"""
    ...
def DzFrameBindWidget(frame: int, u: widget, world_x: float, world_y: float, world_z: float, screen_x: float, screen_y: float, fog_visible: bool, unit_visible: bool, dead_visible: bool) -> None:
    """[KKAPI] 世界坐标 - 绑定Frame到单位实时位置
    绑定后会清除控件锚点, 每帧设置控件中心坐标为 世界坐标+偏移 转屏幕坐标 +偏移后的位置, 超出屏幕，或者不满足条件的情况下会对控件隐藏, 在删除单位，或者删除控件前解除绑定。"""
    ...
def DzFrameBindWorldPos(frame: int, world_x: float, world_y: float, world_z: float, screen_x: float, screen_y: float, fog_visible: bool) -> None:
    """[KKAPI] 世界坐标 - 绑定Frame到世界坐标实时位置
    绑定后会清除控件锚点, 每帧设置控件中心坐标为 世界坐标 转屏幕坐标 +偏移后的位置, 超出屏幕，或者不满足条件的情况下会对控件隐藏, 在删除控件前解除绑定。"""
    ...
def DzFrameUnBind(frame: int) -> None:
    """[KKAPI] 世界坐标 - 解除Frame的绑定
    解除绑定后不会再刷新位置跟改变隐藏显示"""
    ...
def DzDisableUnitPreselectUi() -> None:
    """[KKAPI] 界面 - 屏蔽所有单位指向UI跟血条
    屏蔽会保留选择圈，开局调用一次后即可屏蔽所有单位的，以便重写血条"""
    ...
def DzDisableItemPreselectUi() -> None:
    """[KKAPI] 界面 - 屏蔽所有物品指向UI
    屏蔽会保留选择圈，开局调用一次后即可屏蔽所有物品的，以便写物品地面UI"""
    ...
def DzFrameGetLowerLevelFrame() -> int:
    """[KKAPI] 界面 - 获取低于控制台的底层Frame
    返回FRAME控件，用来创建比控制台大头像更低级的ui, 例如控制台背景, 血条等。"""
    ...
def DzFrameSetCheckBoxState(check_box_frame: int, checked: bool) -> None:
    """[KKAPI] 界面 - 设置复选框勾选状态
    只能对CHECKBOX、GLUECHECKBOX 类型使用"""
    ...
def DzFrameGetCheckBoxState(check_box_frame: int) -> bool:
    """[KKAPI] 界面 - 获取复选框勾选状态
    只能对CHECKBOX、GLUECHECKBOX 类型使用"""
    ...
def DzFrameIsFocus(frame: int) -> bool:
    """[KKAPI] 界面 - 获取控件是否焦点
    支持Frame控件使用, 不支持SimpleFrame"""
    ...
def DzFrameSetEditBoxActive(frame: int, is_active: bool) -> None:
    """[KKAPI] 界面 - 设置编辑框激活状态
    true可以主动调用激活焦点的同时激活输入法, false关闭输入法, 只能对EDITBOX、GLUEEDITBOX类型使用"""
    ...
def DzFrameSetEditBoxDisableIme(frame: int, is_disable: bool) -> None:
    """[KKAPI] 界面 - 设置编辑框禁用输入法
    true禁用输入法, 禁用后只能输入英文字母跟数字, 不禁用可以打中文, 只能对EDITBOX、GLUEEDITBOX类型使用"""
    ...
def DzIsWindowMode() -> bool:
    """[KKAPI] 硬件 - 当前游戏是否窗口化模式
    判断启动参数是否带-window 返回值是异步的，因为每个玩家的窗口都不同"""
    ...
def DzIsWindowActive() -> bool:
    """[KKAPI] 硬件 - 当前游戏窗口是否活动窗口
    切游戏出去后会返回false, 返回值是异步的，因为每个玩家的窗口都不同"""
    ...
def DzWindowSetPoint(x: int, y: int) -> None:
    """[KKAPI] 硬件 - 设置游戏窗口位置
    只有窗口模式才有效，屏幕XY轴是指用户屏幕 0,0 为右上角"""
    ...
def DzWindowSetSize(width: int, height: int) -> None:
    """[KKAPI] 硬件 - 设置游戏窗口大小
    只有窗口模式才有效, 改变大小之后 可以通过屏幕大小 设置窗口位置来居中"""
    ...
def DzGetSystemMetricsWidth() -> int:
    """[KKAPI] 硬件 - 获取屏幕设备宽度
    返回值是异步的，因为每个玩家都不同"""
    ...
def DzGetSystemMetricsHeight() -> int:
    """[KKAPI] 硬件 - 获取屏幕设备高度
    返回值是异步的，因为每个玩家都不同"""
    ...
def DzGetDoodadsCount() -> int:
    """[KKAPI] 装饰物 - 获取当前地形装饰物数量
    返回值地形上的装饰物数量"""
    ...
def DzSetDoodadsMatScale(doodads_index: int, x: float, y: float, z: float) -> None:
    """[KKAPI] 装饰物 - 设置地形装饰物矩阵缩放
    每次调用是乘法计算， 需要填大于0的数值，填0会直接导致之后的计算失效"""
    ...
def DzSetDoodadsMatRotateX(doodads_index: int, x: float) -> None:
    """[KKAPI] 装饰物 - 设置地形装饰物矩阵旋转X轴
    每次调用是乘法计算"""
    ...
def DzSetDoodadsMatRotateY(doodads_index: int, y: float) -> None:
    """[KKAPI] 装饰物 - 设置地形装饰物矩阵旋转Y轴
    每次调用是乘法计算"""
    ...
def DzSetDoodadsMatRotateZ(doodads_index: int, z: float) -> None:
    """[KKAPI] 装饰物 - 设置装饰物矩阵旋转Z轴
    每次调用是乘法计算"""
    ...
def DzSetDoodadsMatReset(doodads_index: int) -> None:
    """[KKAPI] 装饰物 - 设置地形装饰物矩阵重置
    将缩放重置为1，将旋转角度重置为0"""
    ...
def DzSetUnitAbilityArt(u: unit, abil_id: int, art_path: str) -> bool:
    """[KKAPI] 技能 - 设置技能图标"""
    ...
def DzGetUnitAbilityArt(u: unit, abil_id: int) -> str:
    """[KKAPI] 技能 - 获取技能图标
    返回当前技能图标"""
    ...
def DzSetUnitAbilityTip(u: unit, abil_id: int, tip: str) -> bool:
    """[KKAPI] 技能 - 设置技能提示"""
    ...
def DzGetUnitAbilityTip(u: unit, abil_id: int) -> str:
    """[KKAPI] 技能 - 获取技能提示
    返回当前技能提示tip"""
    ...
def DzSetUnitAbilityUberTip(u: unit, abil_id: int, ubertip: str) -> bool:
    """[KKAPI] 技能 - 设置技能提示扩展"""
    ...
def DzGetUnitAbilityUberTip(u: unit, abil_id: int) -> str:
    """[KKAPI] 技能 - 获取技能提示扩展
    返回当前技能提示扩展ubertip"""
    ...
def DzSetUnitAbilityUpdate(u: unit, abil_id: int) -> bool:
    """[KKAPI] 技能 - 设置刷新数据"""
    ...
def DzSetUnitAbilityOrderId(u: unit, abil_id: int, order_id: int) -> bool:
    """[KKAPI] 技能 - 设置技能命令ID"""
    ...
def DzGetUnitAbilityOrderId(u: unit, abil_id: int) -> int:
    """[KKAPI] 技能 - 获取技能命令ID
    返回当前使用的命令ID"""
    ...
def DzSetUnitAbilitySpellBookList(u: unit, abil_id: int, abil_list: str, save_cooldown: bool) -> bool:
    """[KKAPI] 技能 - 设置魔法书的技能列表"""
    ...
def DzGetUnitAbilitySpellBookList(u: unit, abil_id: int) -> str:
    """[KKAPI] 技能 - 获取魔法书的技能列表
    返回当前魔法书的技能列表"""
    ...
def DzSetUnitAbilityMissileArt(u: unit, abil_id: int, missile_art: str) -> bool:
    """[KKAPI] 技能 - 设置技能投射物模型"""
    ...
def DzGetUnitAbilityMissileArt(u: unit, abil_id: int) -> str:
    """[KKAPI] 技能 - 获取技能投射物模型
    返回技能投射物的路径"""
    ...
def DzSetUnitAbilityMissileSpeed(u: unit, abil_id: int, missile_speed: float) -> bool:
    """[KKAPI] 技能 - 设置技能投射物速度"""
    ...
def DzGetUnitAbilityMissileSpeed(u: unit, abil_id: int) -> float:
    """[KKAPI] 技能 - 获取技能投射物速度
    返回技能投射物的速度"""
    ...
def DzSetUnitAbilityMissileArc(u: unit, abil_id: int, missile_arc: float) -> bool:
    """[KKAPI] 技能 - 设置技能投射物弧度"""
    ...
def DzGetUnitAbilityMissileArc(u: unit, abil_id: int) -> float:
    """[KKAPI] 技能 - 获取技能投射物弧度
    返回技能投射物的弧度"""
    ...
def DzSetUnitAbilityMissileHoming(u: unit, abil_id: int, missile_homing: bool) -> bool:
    """[KKAPI] 技能 - 设置技能投射物允许自导"""
    ...
def DzGetUnitAbilityMissileHoming(u: unit, abil_id: int) -> bool:
    """[KKAPI] 技能 - 获取技能投射物允许自导
    返回技能投射物是否允许自导"""
    ...
def DzSetUnitAbilityMissileCount(u: unit, abil_id: int, missile_count: int) -> bool:
    """[KKAPI] 技能 - 设置技能投射物数量 (弹幕攻击)"""
    ...
def DzGetUnitAbilityMissileCount(u: unit, abil_id: int) -> int:
    """[KKAPI] 技能 - 获取技能投射物数量 (弹幕攻击)
    返回Aroc弹幕攻击的技能投射物数量"""
    ...
def DzSetUnitAbilityMissileDamage(u: unit, abil_id: int, damage: float, max_damage: float, atktp: attacktype, dmgtp: damagetype) -> bool:
    """[KKAPI] 技能 - 设置技能投射物伤害 (弹幕攻击)"""
    ...
def DzGetUnitAbilityMissileDamage(u: unit, abil_id: int) -> float:
    """[KKAPI] 技能 - 获取技能投射物伤害 (弹幕攻击)
    返回Aroc弹幕攻击的技能投射物伤害"""
    ...
def DzGetUnitAbilityMissileMaxDamage(u: unit, abil_id: int) -> float:
    """[KKAPI] 技能 - 获取技能投射物最大伤害 (弹幕攻击)
    返回Aroc弹幕攻击的技能投射物最大伤害"""
    ...
def DzSendKeyboard(p: player, key_code: int, is_down: int) -> None:
    """[KKAPI] 游戏 - 模拟按键 (窗口消息)"""
    ...
def DzForceUiKeyboard(p: player, key_code: int, is_down: int) -> None:
    """[KKAPI] 游戏 - 模拟按键 (游戏UI消息)"""
    ...
def DzDisableWindowKeyboard(p: player, key_code: int) -> None:
    """[KKAPI] 游戏 - 屏蔽按键 (窗口消息)"""
    ...
def DzDisableGameUIKeyboard(p: player, key_code: int) -> None:
    """[KKAPI] 游戏 - 屏蔽按键 (游戏UI消息)"""
    ...
def DzUnitCanPlaceAround(obj: widget, x: float, y: float) -> bool:
    """[KKAPI] 单位 - 是否可以被放置到坐标
    判断地面通行条件以及碰撞范围"""
    ...
def DzPositionCanPlaceAround(x: float, y: float, collision_size: float, collision_type: int) -> bool:
    """[KKAPI] 坐标 - 是否可以能够通过物体
    根据碰撞范围 碰撞类型判断地面通行条件"""
    ...
def DzGetTerrainZ(x: float, y: float) -> float:
    """[KKAPI] 坐标 - 获取地形Z轴高度
    跟GetLocationZ获取的结果一致, 地形z轴在某些特殊情况下可能会是异步的，请小心使用。"""
    ...
def DzGetUnitZ(u: unit) -> float:
    """[KKAPI] 单位 - 获取单位Z轴高度
    相当于 飞行高度+GetLocationZ, 地形z轴在某些特殊情况下可能会是异步的，请小心使用。"""
    ...
def DzGetUnitOverheadOffset(u: widget) -> float:
    """[KKAPI] 单位 - 获取单位头顶高度偏移
    加上单位z轴高度 相当于血条高度, 头顶高度偏移,因本地模型可能不一致结果可能是异步的,请小心使用"""
    ...
def DzFrameSetModelEnableWideScreen(frame: int, is_enable: bool) -> None:
    """[KKAPI] 界面 - ui模型 - 设置宽屏补丁
    只能是ui模型控件, true时强制指定ui模型开启宽屏补丁, false时强制指定ui模型关闭宽屏补丁。"""
    ...
def DzSetUnitAbilityEnable(u: unit, abil_id: int) -> bool:
    """[KKAPI] 技能 - 设置技能启用"""
    ...
def DzSetUnitAbilityDisable(u: unit, abil_id: int) -> bool:
    """[KKAPI] 技能 - 设置技能禁用"""
    ...
def DzGetUnitAbilityIsDisabled(u: unit, abil_id: int) -> bool:
    """[KKAPI] 技能 - 获取当前是否禁用状态
    默被禁用后返回true"""
    ...
def DzGetUnitAbilityDisabledCount(u: unit, abil_id: int) -> int:
    """[KKAPI] 技能 - 获取当前禁用的内部计数
    大于0是禁用状态，否则是开启状态"""
    ...
def DzSetUnitAbilityTechReach(u: unit, abil_id: int, reach: bool) -> bool:
    """[KKAPI] 技能 - 设置技能科技条件达成"""
    ...
def DzGetUnitAbilityTechReach(u: unit, abil_id: int) -> bool:
    """[KKAPI] 技能 - 获取当前科技条件是否达成
    true是已经解锁，false是未解锁科技"""
    ...
def DzSetUnitAbilityTechReachTip(u: unit, abil_id: int, tip: str) -> bool:
    """[KKAPI] 技能 - 设置技能科技条件文本"""
    ...
def DzAsyncGetCurrentBuildingAbilityId() -> int:
    """[KKAPI] 建造 - 异步获取当前正在建造的技能Id
    默认返回0,准备建造状态下 返回技能id, 注意该函数返回值是异步的，请谨慎使用。"""
    ...
def DzAsyncGetCurrentBuildingUnitId() -> int:
    """[KKAPI] 建造 - 异步获取当前正在建造的单位Id
    默认返回0,准备建造状态下 返回单位id, 注意该函数返回值是异步的，请谨慎使用。"""
    ...
def DzFrameUnlockMouseRectLimit(is_unlock: bool) -> None:
    """[KKAPI] 界面 - 解锁右下角区域鼠标焦点限制"""
    ...
def KKSimpleFrameIsVisible(simple_frame: int) -> bool:
    """[KKAPI] 界面 - 判断SimpleFrame类型控件是否显示
    支持SimpleFrame、SimpleTexture、SimpleFontString及其扩展控件, 以及判断聊天框控件是否显示"""
    ...
def DzFrameGetChatEditBar() -> int:
    """[KKAPI] 界面 - 原生 - 获取聊天输入栏控件
    返回回车键按下时打开的聊天输入框控件。"""
    ...
def DzGetLocalChatRecipient() -> int:
    """[KKAPI] 玩家 - 获取本地玩家的聊天频道
    返回值是异步的, 用在发生聊天消息时 获取玩家当前的聊天频道"""
    ...
def DzPlayerSendChat(p: player, msg: str, recipient: int) -> None:
    """[KKAPI] 玩家 - 发送聊天消息(触发同步事件)"""
    ...
def DzEnableHashtableSetNull(is_enable: bool) -> None:
    """[KKAPI] 哈希表 - 开启保存空值(逆天设置null)"""
    ...
def DzSetItemCollisionSize(it: item, size: float) -> None:
    """[KKAPI] 物品 - 修改物品碰撞体积"""
    ...
def DzGetItemCollisionSize(it: item) -> float:
    """[KKAPI] 物品 - 获取物品的碰撞体积"""
    ...
def DzSetUnitDisableLocalOrder(u: unit, is_disable: bool) -> None:
    """[KKAPI] 单位 - 设置单位屏蔽本地命令(模拟失控)"""
    ...
def DzGetUnitDisableLocalOrder(u: unit) -> bool:
    """[KKAPI] 单位 - 获取单位本地命令是否被屏蔽
    判断该单位当前是否失控状态"""
    ...
def DzSetUnitDisableControlOrder(u: unit, is_disable: bool) -> None:
    """[KKAPI] 单位 - 设置单位屏蔽控制命令(模拟失控)"""
    ...
def DzGetUnitDisableControlOrder(u: unit) -> bool:
    """[KKAPI] 单位 - 获取单位控制命令是否被屏蔽
    判断该单位当前是否失控状态"""
    ...
def DzSetUnitAttack1TargetType(u: unit, target_type: int) -> None:
    """[KKAPI] 单位 - 设置单位攻击1目标允许"""
    ...
def DzGetUnitAttack1TargetType(u: unit) -> int:
    """[KKAPI] 单位 - 获取单位攻击1目标允许
    返回值可使用“转化 - 目标允许整数转字符串”"""
    ...
def DzSetUnitAttack2TargetType(u: unit, target_type: int) -> None:
    """[KKAPI] 单位 - 设置单位攻击2目标允许"""
    ...
def DzGetUnitAttack2TargetType(u: unit) -> int:
    """[KKAPI] 单位 - 获取单位攻击2目标允许
    返回值可使用“转化 - 目标允许整数转字符串”"""
    ...
def DzSetUnitAsAttackTargetType(u: unit, target_type: int) -> None:
    """[KKAPI] 单位 - 设置单位作为目标类型"""
    ...
def DzGetUnitAsAttackTargetType(u: unit) -> int:
    """[KKAPI] 单位 - 获取单位作为目标类型
    返回值可使用“转化 - 目标允许整数转字符串”"""
    ...
def DzFrameBindAddHideRect(frame: int, left: float, bottom: float, right: float, top: float, width: float, height: float) -> None:
    """[KKAPI] 世界坐标 - 为绑定的Frame添加隐藏区域
    需要先绑定Frame到世界坐标或者物品单位实时坐标后, 再使用该函数。可以在控件进入区域时隐藏控件。屏幕区域左右0~0.8, 上下0~0.6"""
    ...
def DzFrameGetRealWidth(frame: int) -> float:
    """[KKAPI] 界面 - 获取控件实际宽度
    自适应文本控件等特殊情况要在改变文字内容后延迟1帧之后才能获取到正确的值"""
    ...
def DzFrameGetRealHeight(frame: int) -> float:
    """[KKAPI] 界面 - 获取控件实际高度
    自适应文本控件等特殊情况要在改变文字内容后延迟1帧之后才能获取到正确的值"""
    ...
def DzSetUnitAbilitySpellBookAddAbility(u: unit, abil_id: int, add_abil_id: int) -> bool:
    """[KKAPI] 技能 - 设置魔法书技能列表添加新技能"""
    ...
def DzSetUnitAbilitySpellBookRemoveAbility(u: unit, abil_id: int, remove_abil_id: int) -> bool:
    """[KKAPI] 技能 - 设置魔法书技能列表移除指定技能"""
    ...
def KKCommandButtonGetAbilityId(command_button: int) -> int:
    """[KKAPI] 技能按钮 - 获取按钮上的技能ID
    参数是原生或自己创建的技能按钮、物品按钮、 返回值是异步的, 当按钮有绑定技能时 会返回正确的ID"""
    ...
def KKCommandButtonGetOrderId(command_button: int) -> int:
    """[KKAPI] 技能按钮 - 获取按钮上的命令ID
    参数是原生或自己创建的技能按钮、物品按钮、 返回值是异步的, 当按钮有绑定时 会返回正确的ID"""
    ...
def DzFixUnitEventMemoryLeak() -> None:
    """[KKAPI] 游戏 - 修复单位命令事件泄漏"""
    ...
def DzGetUnitPojectileLaunchX(u: unit) -> float:
    """[KKAPI] 单位 - 获取投射物发射坐标X"""
    ...
def DzGetUnitPojectileLaunchY(u: unit) -> float:
    """[KKAPI] 单位 - 获取投射物发射坐标Y"""
    ...
def DzGetUnitPojectileLaunchZ(u: unit) -> float:
    """[KKAPI] 单位 - 获取投射物发射坐标Z"""
    ...
def DzLaunchMissile(source: unit, target: widget, model: str, team_color: int, color: int, x: float, y: float, z: float, scale: float, speed: float, attack_type: attacktype, damage_type: damagetype, weapon_type: weapontype, damage: float, arc: float, homing: bool, can_miss: bool, never_miss: bool, attack: bool, flags: int) -> bool:
    """[KKAPI] 投射物 - 发射箭矢
    只封装了单位目标, flag 256(0x100) = 单位所受伤害是攻击伤害, 攻击 = 单位所受伤害是物理伤害"""
    ...
def DzLaunchMissileBounce(source: unit, target: widget, model: str, team_color: int, color: int, x: float, y: float, z: float, scale: float, speed: float, attack_type: attacktype, damage_type: damagetype, weapon_type: weapontype, damage: float, arc: float, homing: bool, can_miss: bool, never_miss: bool, attack: bool, flags: int, target_flags: int, target_count: int, bounce_range: float, damage_loss: float) -> bool:
    """[KKAPI] 投射物 - 发射箭矢(弹射)
    只封装了单位目标, flag 256(0x100) = 单位所受伤害是攻击伤害, 攻击 = 单位所受伤害是物理伤害"""
    ...
def DzLaunchMissileLine(source: unit, target: widget, model: str, team_color: int, color: int, x: float, y: float, z: float, scale: float, speed: float, attack_type: attacktype, damage_type: damagetype, weapon_type: weapontype, damage: float, arc: float, homing: bool, can_miss: bool, never_miss: bool, attack: bool, flags: int, target_flags: int, damage_loss: float, distance: float, range: float) -> bool:
    """[KKAPI] 投射物 - 发射箭矢(穿透)
    只封装了单位目标, flag 256(0x100) = 单位所受伤害是攻击伤害, 攻击 = 单位所受伤害是物理伤害"""
    ...
def DzLaunchMissileSplash(source: unit, target: widget, model: str, team_color: int, color: int, x: float, y: float, z: float, scale: float, speed: float, attack_type: attacktype, damage_type: damagetype, weapon_type: weapontype, damage: float, arc: float, homing: bool, can_miss: bool, never_miss: bool, attack: bool, flags: int, target_flags: int, half_factor: float, quar_factor: float, full_area: float, half_area: float, quar_area: float) -> bool:
    """[KKAPI] 投射物 - 发射箭矢(溅射)
    只封装了单位目标, flag 256(0x100) = 单位所受伤害是攻击伤害, 攻击 = 单位所受伤害是物理伤害"""
    ...
def DzLaunchArtillery(source: unit, target: widget, target_x: float, target_y: float, model: str, team_color: int, color: int, x: float, y: float, z: float, scale: float, speed: float, attack_type: attacktype, damage_type: damagetype, weapon_type: weapontype, damage: float, arc: float, attack: bool, flags: int, min_distance: float, target_flags: int, half_factor: float, quar_factor: float, full_area: float, half_area: float, quar_area: float) -> bool:
    """[KKAPI] 投射物 - 发射炮火
    只封装了单位目标, 目标 null 则类似于攻击地面, flag 256(0x100) = 单位所受伤害是攻击伤害, 攻击 = 单位所受伤害是物理伤害"""
    ...
def DzLaunchArtilleryLine(source: unit, target: widget, target_x: float, target_y: float, model: str, team_color: int, color: int, x: float, y: float, z: float, scale: float, speed: float, attack_type: attacktype, damage_type: damagetype, weapon_type: weapontype, damage: float, arc: float, attack: bool, flags: int, min_distance: float, target_flags: int, half_factor: float, quar_factor: float, full_area: float, half_area: float, quar_area: float, damage_loss: float, distance: float, range: float) -> bool:
    """[KKAPI] 投射物 - 发射炮火(穿透)
    只封装了单位目标, 目标 null 则类似于攻击地面, flag 256(0x100) = 单位所受伤害是攻击伤害, 攻击 = 单位所受伤害是物理伤害"""
    ...
def DzLaunchMissileCarrionSwarmEx(source: unit, model: str, team_color: int, color: int, x: float, y: float, z: float, facing: float, distance: float, scale: float, speed: float, attack_type: attacktype, damage_type: damagetype, weapon_type: weapontype, damage: float, flags: int, target_flags: int, start_radius: float, end_radius: float, max_damage: float, buffID: int) -> bool:
    """[KKAPI] 投射物 - 发射技能投射物(腐臭蜂群)
    只封装了单位目标, 魔法效果用途未知, flag 256(0x100) = 单位所受伤害是攻击伤害"""
    ...
def DzKillUnit(whichUnit: unit, killer: unit) -> bool:
    """[KKAPI] 单位 - 杀死(指定凶手)
    杀死单位时指定凶手"""
    ...
def DzSetUnitXY(whichUnit: unit, x: float, y: float) -> bool:
    """[KKAPI] 单位 - 设置XY坐标(不打断命令)
    相当于同时 设置单位X轴+设置单位Y轴, 并且不会触发错误的进入区域事件, 不会发布stop命令, 性能比设置单位位置高7倍。"""
    ...
def DzSetUnitAbilityEngineeringUpgrade(whichUnit: unit, old_id: int, new_id: int, update_hero_ability: bool) -> bool:
    """[KKAPI] 技能 - 工程升级 - 替换技能(要相同模板)
    相当于替换技能, 将指定技能替换成目标技能, 只能替换相同模板的类型, 不同模板替换会错误，谨慎使用。"""
    ...
def DzSetUnitAbilityEngineeringUpgradeCancel(whichUnit: unit, old_id: int) -> bool:
    """[KKAPI] 技能 - 工程升级 - 取消替换技能"""
    ...
def DzGetUnitAbilityEngineeringUpgradeNewId(whichUnit: unit, old_id: int) -> int:
    """[KKAPI] 技能 - 工程升级 - 获取替换后的技能ID
    输入旧的id 获取 新的id"""
    ...
def DzGetUnitAbilityEngineeringUpgradeOldId(whichUnit: unit, new_id: int) -> int:
    """[KKAPI] 技能 - 工程升级 - 获取替换前的技能ID
    输入新的id 获取 旧的id"""
    ...
def DzSetUnitAbilityCastTime(u: unit, abil_id: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能魔法施法时间"""
    ...
def DzGetUnitAbilityCastTime(u: unit, abil_id: int) -> float:
    """[KKAPI] 技能 - 获取技能魔法施法时间"""
    ...
def DzSetUnitAbilityDuration(u: unit, abil_id: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能持续时间(普通)"""
    ...
def DzGetUnitAbilityDuration(u: unit, abil_id: int) -> float:
    """[KKAPI] 技能 - 获取技能持续时间(普通)"""
    ...
def DzSetUnitAbilityHeroDuration(u: unit, abil_id: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能持续时间(英雄)"""
    ...
def DzGetUnitAbilityHeroDuration(u: unit, abil_id: int) -> float:
    """[KKAPI] 技能 - 获取技能持续时间(英雄)"""
    ...
def DzSetUnitAbilityCastPoint(u: unit, abil_id: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能魔法施放点(前摇)"""
    ...
def DzGetUnitAbilityCastPoint(u: unit, abil_id: int) -> float:
    """[KKAPI] 技能 - 获取技能魔法施放点(前摇)"""
    ...
def DzSetUnitAbilityBackSwing(u: unit, abil_id: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能魔法施放回复(后摇)"""
    ...
def DzGetUnitAbilityBackSwing(u: unit, abil_id: int) -> float:
    """[KKAPI] 技能 - 设置技能魔法施放回复(后摇)"""
    ...
def DzSetUnitLifeRegen(whichUnit: unit, regen: float) -> bool:
    """[KKAPI] 单位 - 设置每秒生命恢复"""
    ...
def DzGetUnitLifeRegen(whichUnit: unit) -> float:
    """[KKAPI] 单位 - 获取每秒生命恢复"""
    ...
def DzSetUnitManaRegen(whichUnit: unit, regen: float) -> bool:
    """[KKAPI] 单位 - 设置每秒魔法恢复"""
    ...
def DzGetUnitManaRegen(whichUnit: unit) -> float:
    """[KKAPI] 单位 - 获取每秒魔法恢复"""
    ...
def DzSetUnitMinSpeed(whichUnit: unit, speed: float, ignore_polymorph: bool) -> bool:
    """[KKAPI] 单位 - 设置最低移动速度"""
    ...
def DzGetUnitMinSpeed(whichUnit: unit) -> float:
    """[KKAPI] 单位 - 获取最低移动速度"""
    ...
def DzSetUnitMaxSpeed(whichUnit: unit, speed: float, ignore_polymorph: bool) -> bool:
    """[KKAPI] 单位 - 设置最高移动速度"""
    ...
def DzGetUnitMaxSpeed(whichUnit: unit) -> float:
    """[KKAPI] 单位 - 获取最高移动速度"""
    ...
def DzSetUnitCastPoint(whichUnit: unit, cast_point: float) -> bool:
    """[KKAPI] 单位 - 设置魔法施放点(前摇)
    不会影响已经初始化的技能, 修改之后添加的所有技能会使用该前摇"""
    ...
def DzGetUnitCastPoint(whichUnit: unit) -> float:
    """[KKAPI] 单位 - 获取魔法施放点(前摇)"""
    ...
def DzSetUnitBackSwing(whichUnit: unit, back_swing: float) -> bool:
    """[KKAPI] 单位 - 设置魔法施放回复(后摇)
    不会影响已经初始化的技能, 修改之后添加的所有技能会使用该后摇"""
    ...
def DzGetUnitBackSwing(whichUnit: unit) -> float:
    """[KKAPI] 单位 - 获取魔法施放回复(后摇)"""
    ...
def DzSetUnitAttackTargetCount(whichUnit: unit, index: int, target_count: int) -> bool:
    """[KKAPI] 单位 - 设置攻击最大目标数
    仅 箭矢(弹射) 攻击类型有效, 并且物编需要填全伤害范围。 第二个参数index 为0的时候 代表攻击1   1的时候代表攻击2"""
    ...
def DzGetUnitAttackTargetCount(whichUnit: unit, index: int) -> int:
    """[KKAPI] 单位 - 获取攻击最大目标数
    第二个参数index 为0的时候 代表攻击1   1的时候代表攻击2"""
    ...
def DzSetHeroPrimaryAttributeType(whichUnit: unit, attribute: int, keep_primary_bonus: bool) -> bool:
    """[KKAPI] 英雄 - 设置主属性类型"""
    ...
def DzGetHeroPrimaryAttributeType(whichUnit: unit) -> int:
    """[KKAPI] 英雄 - 获取主属性类型"""
    ...
def DzSetHeroPrimaryAttribute(whichUnit: unit, attribute: int) -> bool:
    """[KKAPI] 英雄 - 设置主属性
    白字属性"""
    ...
def DzGetHeroPrimaryAttribute(whichUnit: unit, include_bonus: bool) -> int:
    """[KKAPI] 英雄 - 获取主属性
    加成指的是绿字"""
    ...
def DzSetHeroPrimaryAttributePlus(whichUnit: unit, attreibute: int, value: float, keep_current_bonus: bool) -> bool:
    """[KKAPI] 英雄 - 设置属性成长
    因内部是混用整数和实数 所以保留数值为 TRUE 时会可能丢失/获取额外属性"""
    ...
def DzGetHeroPrimaryAttributePlus(whichUnit: unit, attribute: int) -> float:
    """[KKAPI] 英雄 - 获取属性成长"""
    ...
def DzDisableAttackSpeedLimit() -> None:
    """[KKAPI] 游戏 - 禁用攻速限制
    极限可以大概每秒 9360, 但是你确定电脑撑得住?"""
    ...
def DzSetMinMaxAttackSpeedFactor(min_factor: float, max_factor: float) -> None:
    """[KKAPI] 游戏 - 设置攻速上限
    除非禁用攻速限制, 不然最终攻速无法超过每秒 50 次"""
    ...
def DzSetMoveSpeedBonusesStack(is_enable: bool) -> None:
    """[KKAPI] 游戏 - 设置移速可叠加
    多个技能，多个物品的移动速度能叠加。平衡性常数那个有bug"""
    ...
def DzSetGlobalUnitMinMaxMoveSpeed(building_min: float, building_max: float, unit_min: float, unit_max: float, GC_building_min: float, GC_building_max: float, GC_unit_min: float, GC_unit_max: float, harvest_min: float, windwalk_max: float) -> None:
    """[KKAPI] 游戏 - 设置全局移速 上/下 限
    副作用: 会影响转身速度"""
    ...
def DzGroupEnumPlayerControlGroup(whichGroup: group, whichPlayer: player, index: int, clear: bool) -> int:
    """[KKAPI] 单位组 - 添加编队单位到单位组
    获取指定玩家0~9的编队单位，传没有玩家 来获取本地玩家的异步编队单位"""
    ...
def DzTriggerClearEvents(whichTrigger: trigger) -> bool:
    """[KKAPI] 触发器 - 清除所有事件"""
    ...
def DzUnitAddItemToSlot(whichUnit: unit, whichItem: item, slot: int) -> bool:
    """[KKAPI] 单位 - 添加物品到指定格子
    索引从 0 开始"""
    ...
def DzUnitDamageTarget(whichUnit: unit, whichWidget: widget, damage: float, whichWeaponType: weapontype, whichAttackType: attacktype, whichDamageType: damagetype, flag: int, is_attack: bool, whichKiller: unit, extraData: int) -> bool:
    """[KKAPI] 单位 - 造成伤害(指定凶手)"""
    ...
def DzSaveHandleId(whichHashtable: hashtable, parentKey: int, childKey: int, handleId: int) -> bool:
    """[KKAPI] 哈希表 - 保存Handle ID
    保存Handle ID到哈希表中,不改变引用计数, 保存后可以读取指定类型的哈希表实现I2任意类型"""
    ...
def DzSaveHandleIdEx(whichHashtable: hashtable, parentKey: int, childKey: int, handleId: int, handleType: int) -> bool:
    """[KKAPI] 哈希表 - 保存Handle ID(指定类型)
    类型: 1=引用计数类型 2=texttag 3=lightning 4=image 5=ubersplat 6=fogstate"""
    ...
def DzLoadHandleId(whichHashtable: hashtable, parentKey: int, childKey: int) -> int:
    """[KKAPI] 哈希表 - 读取Handle ID
    从哈希表中读取保存的Handle ID"""
    ...
def DzSetHashtableLimit(maxCount: int) -> None:
    """[KKAPI] 哈希表 - 设置数量上限
    默认上限为256个"""
    ...
def DzDisableRemoveExtraDeadHero() -> None:
    """[KKAPI] 游戏 - 禁用移除多余死亡英雄
    调用后不再自动移除多余的死亡英雄, 还需将英雄的占用人口设置为0 或者提高人口上限"""
    ...
def DzSetPlayerPathFindingLimit(whichPlayer: player, limit1: int, limit2: int, limit3: int, limit4: int) -> bool:
    """[KKAPI] 游戏 - 设置玩家寻路上限
    默认值: 深度=800 动态=300 快速=900 本地=1100, 参数全填9999 牺牲性能 换取群体单位移动时不卡寻路。"""
    ...
def DzSetGameConstantFoodCeiling(value: int) -> None:
    """[KKAPI] 游戏 - 设置人口上限常量
    修改游戏的人口上限常量, 默认限制为200"""
    ...
def DzDisableLoadingPressAKey() -> None:
    """[KKAPI] 游戏 - 禁用加载完毕按键继续
    修改过载入图的地图每次进游戏都需要确认, 调用后加载完毕不再需要按键继续,"""
    ...
def DzMultiboardGetFrame(whichMultiboard: multiboard) -> int:
    """[KKAPI] 界面 - 获取多面板Frame
    返回多面板的Frame句柄"""
    ...
def DzTimerDialogGetFrame(whichTimerDialog: timerdialog) -> int:
    """[KKAPI] 界面 - 获取计时器对话框Frame
    返回计时器对话框的Frame句柄"""
    ...
def DzFrameAddTextShadow(whichFrame: int, offsetX: float, offsetY: float, color: int) -> bool:
    """[KKAPI] 界面 - 添加文字阴影
    支持CTextFrame, CMessageFrame, CSimpleFontString, CSimpleMessageFrame"""
    ...
def DzFrameDuplicateTextShadow(whichFrame: int, count: int) -> bool:
    """[KKAPI] 界面 - 复制文字阴影(模拟描边)
    先添加文字阴影，再调用此函数。在原有阴影基础上复制额外的阴影,均匀分布在圆周上"""
    ...
def DzSetCommandButtonShowCooldown(showAbility: bool, showItem: bool) -> None:
    """[KKAPI] 技能按钮 - 显示冷却时间文本
    在命令按钮上显示剩余冷却时间文本"""
    ...
def DzSetCommandButtonShowHotkey(showAbility: bool, showItem: bool) -> None:
    """[KKAPI] 技能按钮 - 显示快捷键文本
    在命令按钮上显示快捷键文本"""
    ...
def DzSetCommandButtonHotkeyBackground(filepath: str) -> None:
    """[KKAPI] 技能按钮 - 设置快捷键文本背景
    设置快捷键文本的背景纹理路径"""
    ...
def DzEffectGroupCreate() -> dzeffectgroup:
    """[KKAPI]"""
    ...
def DzEffectGroupGetSize(whichEffectGroup: dzeffectgroup) -> int:
    """[KKAPI] 特效组 - 获取特效数量
    包括删除了但没移出的特效"""
    ...
def DzEffectGroupAt(whichEffectGroup: dzeffectgroup, index: int) -> effect:
    """[KKAPI] 特效组 - 第N个特效
    从1开始  循环1到特效组数量"""
    ...
def DzEffectGroupClear(whichEffectGroup: dzeffectgroup) -> int:
    """[KKAPI] 特效组 - 清除
    清除了变成空的特效组，可以重新添加，如果再使用需要删除掉。"""
    ...
def DzEffectGroupAdd(whichEffectGroup: dzeffectgroup, whichEffect: effect, allowDuplicate: bool) -> int:
    """[KKAPI]"""
    ...
def DzEffectGroupRemove(whichEffectGroup: dzeffectgroup, whichEffect: effect, firstOnly: bool) -> bool:
    """[KKAPI] 特效组 - 移出"""
    ...
def DzEffectGroupEnumRange(whichEffectGroup: dzeffectgroup, x: float, y: float, range: float, clear: bool, allowDuplicate: bool) -> int:
    """[KKAPI]"""
    ...
def DzEffectGroupEnumRect(whichEffectGroup: dzeffectgroup, whichRect: rect, clear: bool, allowDuplicate: bool) -> int:
    """[KKAPI]"""
    ...
def DzEffectGroupContains(whichEffectGroup: dzeffectgroup, whichEffect: effect) -> bool:
    """[KKAPI] 特效组 - 是否包含特效"""
    ...
def DzEffectGroupDestroy(whichEffectGroup: dzeffectgroup) -> bool:
    """[KKAPI] 特效组 - 删除"""
    ...
def DzGetEnumEffect() -> effect:
    """[KKAPI] 特效组 - 选取特效
    选取做动作里获取当前选取的特效"""
    ...
def DzForEffectGroup(whichEffectGroup: dzeffectgroup, callback: code) -> int:
    """[KKAPI] 特效组 - 选取做多动作
    在动作里使用 DzGetEnumEffect 获取当前选取的特效"""
    ...
def DzHandle2EffectGroup(handleID: int) -> dzeffectgroup:
    """[KKAPI] 特效组 - 转换 handle ID 为特效组
    整数地址转换为特效组"""
    ...
def SaveDzEffectGroupHandle(table: hashtable, parentKey: int, childKey: int, g: dzeffectgroup) -> bool:
    """[KKAPI] 哈希表 - 保存特效组
    保存特效组句柄到哈希表中"""
    ...
def LoadDzEffectGroupHandle(table: hashtable, parentKey: int, childKey: int) -> dzeffectgroup:
    """[KKAPI] 哈希表 - 读取特效组
    从哈希表中读取保存的特效组句柄"""
    ...
def DzUpdateEffectSmartPosition(whichEffect: effect) -> bool:
    """[KKAPI] 特效 - 更新坐标
    先读取Sprite的坐标 然后设置成特效的坐标,如果使用旧版japi修改特效位置 是需要调用该函数刷新坐标。"""
    ...
def DzRemoveEffect(whichEffect: effect) -> bool:
    """[KKAPI] 特效 - 立即删除(不播放死亡动画)
    不会播放死亡动画立即删除特效"""
    ...
def DzRemoveEffectTimed(whichEffect: effect, time: float) -> bool:
    """[KKAPI]"""
    ...
def DzSetEffectAlwaysRender(whichEffect: effect, flag: bool) -> bool:
    """[KKAPI] 特效 - 设置始终渲染
    可以在 战争迷雾/黑色阴影/屏幕外 时显示此特效,多了会掉帧,可以对体积巨大的模型使用"""
    ...
def DzDieEffectTimed(whichEffect: effect, time: float) -> bool:
    """[KKAPI]"""
    ...
def DzSetEffectGroupBlacklist(whichEffect: effect, flag: bool) -> bool:
    """[KKAPI] 特效 - 设置特效组黑名单(异步特效坐标专用)
    标记后该特效不会被特效组选取到, 异步特效坐标专用， 标记之后不会导致选取异步"""
    ...
def DzSetEffectAttachedModelScale(whichEffect: effect, scaleX: float, scaleY: float, scaleZ: float) -> bool:
    """[KKAPI] 特效 - 设置绑定特效的缩放大小
    修改特效模型作为附着模型渲染时的缩放, 设为1.0还原"""
    ...
def DzFrameSetAttachedModelScale(frame: int, scaleX: float, scaleY: float, scaleZ: float) -> bool:
    """[KKAPI] 界面 - 设置UI模型绑定特效的缩放大小
    修改UI模型控件的模型作为附着模型渲染时的缩放, 设为1.0还原"""
    ...
def DzEffectReplayBirth(whichEffect: effect) -> None:
    """[KKAPI] 特效 - 重新播放出生动画
    先播放birth动画, 结束后自动播放stand动画"""
    ...
def DzGetBuffBar() -> int:
    """[KKAPI] 界面 - 获取 Buff 栏
    返回控制面板单位详情中的 Buff 栏 frame"""
    ...
def DzGetBuffBarButton(row: int, col: int) -> int:
    """[KKAPI] 界面 - 获取 Buff 栏按钮
    返回控制面板单位详情中的 Buff 按钮 frame"""
    ...
def DzBuffBarResize(row: int, col: int) -> None:
    """[KKAPI] 界面 - 调整 Buff 栏"""
    ...
def DzSetBuffBarShowDuplicatedBuff(flag: bool) -> None:
    """[KKAPI] 界面 - 设置 Buff 栏显示重复 Buff"""
    ...
def DzUnitAddBuff(target: unit, source: unit, typeId: int, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float, data4: float, data5: float, data6: float, data7: float, data8: float, data9: float, data10: float, data11: float) -> bool:
    """[KKAPI] Buff - 添加 Buff"""
    ...
def DzUnitAddBuffBdet(target: unit, buffId: int, level: int, priority: int, duration: float, detectPlayer: player, detectType: int) -> bool:
    """[KKAPI] Buff - 添加被探测到 Bdet
    类型填3, 添加后可以被敌人看到自己的隐身状态"""
    ...
def DzUnitAddBuffBUan(target: unit, buffId: int, level: int, priority: int, duration: float, invulnerable: int) -> bool:
    """[KKAPI] Buff - 添加操纵死尸 BUan
    做为 被召唤出来的死尸 到期后杀死 1为无敌 0不无敌  会受到驱逐魔法的伤害"""
    ...
def DzUnitAddBuffBFig(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加召唤出来的物品 BFig
    做为 被物品召唤出来的召唤物 到期后杀死 会受到驱逐魔法的伤害"""
    ...
def DzUnitAddBuffBEfn(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加自然之力 BEfn
    做为 被自然之力召唤出来的树人 到期后杀死 会受到驱逐魔法的伤害"""
    ...
def DzUnitAddBuffBhwd(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加治疗守卫 Bhwd
    做为 被召唤出来的治疗守卫 到期后杀死 会受到驱逐魔法的伤害"""
    ...
def DzUnitAddBuffBplg(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加疾病云雾 Bplg
    做为 疾病云雾的蝗虫单位 无法选中 到期后杀死 会受到驱逐魔法的伤害"""
    ...
def DzUnitAddBuffBrai(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加骷髅战士 Brai
    做为 被召唤出来的骷髅战士 到期后杀死  会受到驱逐魔法的伤害"""
    ...
def DzUnitAddBuffBHwe(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加水元素 BHwe
    做为 被召唤出来的水元素 到期后杀死  会受到驱逐魔法的伤害"""
    ...
def DzUnitAddBuffBTLF(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加定时的生命 BTLF
    做为 定时的生命 到期后杀死  会受到驱逐魔法的伤害"""
    ...
def DzUnitAddBuffBdef(target: unit, buffId: int, level: int, priority: int, duration: float, armor: float) -> bool:
    """[KKAPI] Buff - 添加守护卷轴 Bdef
    能添加绿字护甲的buff"""
    ...
def DzUnitAddBuffBdig(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, dps: float) -> bool:
    """[KKAPI] Buff - 添加吞噬 Bdig
    每秒对target造成伤害"""
    ...
def DzUnitAddBuffBHds(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加神圣护甲 BHds
    持续时间内无敌"""
    ...
def DzUnitAddBuffBNdo(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, dps: float, owner: player, unitId: int, count: int, lifeTime: float, summonBuffId: int) -> bool:
    """[KKAPI] Buff - 添加魔鬼缠身 BNdo
    每秒造成伤害 持续时间内死亡 会召唤单位"""
    ...
def DzUnitAddBuffBNdi(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加魔鬼缠身 (奴) BNdi
    作为被 召唤的单位 到期后杀死"""
    ...
def DzUnitAddBuffBNdh(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, moveSpeed: float, attackSpeed: float, disableType: int, missChance: float) -> bool:
    """[KKAPI] Buff - 添加醉酒云雾 BNdh
    持续时间内 增加减少移速百分比 增加减少攻速百分比 增加减少丢失概率 负数减少"""
    ...
def DzUnitAddBuffBOeq(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, moveSpeed: float, attackSpeed: float) -> bool:
    """[KKAPI] Buff - 添加地震 BOeq
    持续时间内 增加减少移速百分比 增加减少攻速百分比 负数减少"""
    ...
def DzUnitAddBuffBeat(target: unit, buffId: int, level: int, priority: int, duration: float, health: float, mana: float) -> bool:
    """[KKAPI] Buff - 添加吃树 Beat
    持续时间内 生命恢复百分比 魔法恢复百分比"""
    ...
def DzUnitAddBuffBgra(target: unit, buffId: int, level: int, priority: int, duration: float, attackCount: int, disableWeapon: int, enableWeapon: int, treeId: int) -> bool:
    """[KKAPI] Buff - 添加拔树 Bgra"""
    ...
def DzUnitAddBuffBena(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, owner: player, fallTime: float, height: float, meleeRange: float) -> bool:
    """[KKAPI] Buff - 添加诱捕 (空中的) Bena
    持续时间内不能移动 并且飞行单位会落到地面 近战单位可以设置攻击距离"""
    ...
def DzUnitAddBuffBeng(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, owner: player, fallTime: float, height: float, meleeRange: float) -> bool:
    """[KKAPI] Buff - 添加诱捕 (地面的) Beng
    持续时间内不能移动 并且飞行单位会落到地面 近战单位可以设置攻击距离"""
    ...
def DzUnitAddBuffBwea(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, owner: player, fallTime: float, height: float, meleeRange: float) -> bool:
    """[KKAPI] Buff - 添加蛛网 (空中的) Bwea
    持续时间内不能移动 并且飞行单位会落到地面 近战单位可以设置攻击距离"""
    ...
def DzUnitAddBuffBweb(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, owner: player, fallTime: float, height: float, meleeRange: float) -> bool:
    """[KKAPI] Buff - 添加蛛网 (地面的) Bweb
    持续时间内不能移动 并且飞行单位会落到地面 近战单位可以设置攻击距离"""
    ...
def DzUnitAddBuffBEer(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, dps: float) -> bool:
    """[KKAPI] Buff - 添加纠缠根须 BEer
    持续期间不能移动 不能攻击 并且每秒受到伤害"""
    ...
def DzUnitAddBuffBcrsV2(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, missChance: float) -> bool:
    """[KKAPI] Buff - 添加诅咒 Bcrs
    持续期间 攻击丢失百分比"""
    ...
def DzUnitAddBuffBeye(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加岗哨守卫 Beye
    作为被 召唤的岗哨守卫 持续时间内隐身 攻击不会显影 到期后杀死"""
    ...
def DzUnitAddBuffBfae(target: unit, buffId: int, level: int, priority: int, duration: float, owner: player, armorReduce: float) -> bool:
    """[KKAPI] Buff - 添加精灵之火 Bfae
    持续期间 减少护甲"""
    ...
def DzUnitAddBuffBshs(target: unit, buffId: int, level: int, priority: int, duration: float, owner: player) -> bool:
    """[KKAPI] Buff - 添加影子权杖 Bshs
    添加后可以被敌人看到自己的隐身状态"""
    ...
def DzUnitAddBuffBNlm(target: unit, buffId: int, level: int, priority: int, duration: float, splitCount: int, splitDelay: float, attackNeeded: int, healthBonus: float, lifeTimeBonus: float, maxCount: int, remainingCount: int, distance: float) -> bool:
    """[KKAPI] Buff - 添加炎魔 BNlm
    会分裂单位 到期后杀死"""
    ...
def DzUnitAddBuffBNso(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, damage: float, interval: float, moveSpeedReduce: float, attackSpeedReduce: float, attackReduce: float) -> bool:
    """[KKAPI] Buff - 添加灵魂燃烧 BNso
    持续期间受到伤害 并且 降低移速 攻速 攻击力 倍数"""
    ...
def DzUnitAddBuffBPSE(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加被击晕的 BPSE
    持续期间 晕眩 不能攻击移动"""
    ...
def DzUnitAddBuffBHfa(target: unit, buffId: int, level: int, priority: int, duration: float, damage: float) -> bool:
    """[KKAPI] Buff - 添加烈焰风暴 BHfa
    这个伤害可能没什么作用 加了仅仅是防止被其他烈焰风暴aoe伤害而已"""
    ...
def DzUnitAddBuffBUfa(target: unit, buffId: int, level: int, priority: int, duration: float, debuffDuration: float, armor: float) -> bool:
    """[KKAPI] Buff - 添加霜冻护甲 BUfa
    持续时间获得 额外护甲"""
    ...
def DzUnitAddBuffBfro(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, moveSpeed: float, attackSpeed: float) -> bool:
    """[KKAPI] Buff - 添加被减速的 Bfro
    持续期间 增加减少 移速 攻速 百分比 负数减少"""
    ...
def DzUnitAddBuffBOhx(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, unitId: int) -> bool:
    """[KKAPI] Buff - 添加妖术 BOhx"""
    ...
def DzUnitAddBuffBNht(target: unit, buffId: int, level: int, priority: int, duration: float, damageIncrease: float, armor: float, healthRegen: float, manaRegen: float) -> bool:
    """[KKAPI] Buff - 添加恐怖嚎叫 BNht
    持续期间 增加减少 攻击 护甲 生命恢复 魔法恢复  负数减少"""
    ...
def DzUnitAddBuffBprg(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, moveSpeedUpdateCount: float, attackSpeedUpdateCount: float, pauseDuration: float, heroPauseDuration: float) -> bool:
    """[KKAPI] Buff - 添加净化 Bprg
    获得时会暂停单位 之后减速"""
    ...
def DzUnitAddBuffBhea(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加医疗 Bhea
    没有治疗效果  添加之后不会被其他技能治疗"""
    ...
def DzUnitAddBuffBrej(target: unit, buffId: int, level: int, priority: int, duration: float, health: float, mana: float) -> bool:
    """[KKAPI] Buff - 添加生命恢复 Brej
    持续时间内 恢复生命值 恢复魔法值  参数是总的恢复量"""
    ...
def DzUnitAddBuffBIrm(target: unit, buffId: int, level: int, priority: int, duration: float, mana: float, dispel: int) -> bool:
    """[KKAPI] Buff - 添加净化药水 BIrm
    恢复魔法值  最后一个参数填1被攻击时驱散"""
    ...
def DzUnitAddBuffBIrl(target: unit, buffId: int, level: int, priority: int, duration: float, health: float, dispel: int) -> bool:
    """[KKAPI] Buff - 添加再生物品 BIrl
    恢复生命值  最后一个参数填1被攻击时驱散"""
    ...
def DzUnitAddBuffBIrg(target: unit, buffId: int, level: int, priority: int, duration: float, health: float, mana: float, dispel: int) -> bool:
    """[KKAPI] Buff - 添加生命恢复 BIrg
    恢复生命值 恢复魔法值  最后一个参数填1被攻击时驱散"""
    ...
def DzUnitAddBuffBfre(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, mirrorImage: int) -> bool:
    """[KKAPI] Buff - 添加冰冻 Bfre
    持续时间 不能移动  最后一个参数 镜像单位填1 否则填0"""
    ...
def DzUnitAddBuffBIcb(target: unit, buffId: int, level: int, priority: int, duration: float, armorReduce: float) -> bool:
    """[KKAPI] Buff - 添加腐蚀 BIcb
    持续时间内 降低护甲"""
    ...
def DzUnitAddBuffBIrb(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加再生 BIrb
    作为被复活的召唤物 到期后杀死"""
    ...
def DzUnitAddBuffBIpv(target: unit, buffId: int, level: int, priority: int, duration: float, lifeSteal: float, damageBonus: float) -> bool:
    """[KKAPI] Buff - 添加吸血药水 BIpv
    生命偷取值 0.75 就是每次伤害的75%的回复生命值,  并且期间增加攻击力"""
    ...
def DzUnitAddBuffBUcb(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加腐尸甲虫 BUcb
    作为被召唤的甲虫 到期后杀死"""
    ...
def DzUnitAddBuffBEia(target: unit, buffId: int, level: int, priority: int, duration: float, damage: float) -> bool:
    """[KKAPI] Buff - 添加献祭(施法者) BEia
    单独添加没有效果 要跟 `Buff - 添加献祭 BEim` 一起添加到单位身上"""
    ...
def DzUnitAddBuffBEim(target: unit, buffId: int, level: int, priority: int, duration: float, manaCost: float, interval: float, area: float, damage: float, targetFlags: int, owner: player) -> bool:
    """[KKAPI] Buff - 添加献祭 BEim
    持续时间内 消耗魔法 对范围造成伤害"""
    ...
def DzUnitAddBuffBNpi(target: unit, buffId: int, level: int, priority: int, duration: float, manaCost: float, interval: float, area: float, damage: float, targetFlags: int, owner: player) -> bool:
    """[KKAPI] Buff - 添加永久的献祭 BNpi"""
    ...
def DzUnitAddBuffBpig(target: unit, buffId: int, level: int, priority: int, duration: float, manaCost: float, interval: float, area: float, damage: float, targetFlags: int, owner: player) -> bool:
    """[KKAPI] Buff - 添加永久的献祭 Bpig"""
    ...
def DzUnitAddBuffBIcf(target: unit, buffId: int, level: int, priority: int, duration: float, manaCost: float, interval: float, area: float, damage: float, targetFlags: int, owner: player) -> bool:
    """[KKAPI] Buff - 添加火焰风衣 BIcf"""
    ...
def DzStartManageInventory(maxSize: int) -> bool:
    """[KKAPI] 物品栏 - 设置物品栏格子数量
    初始化修改格子数量后, 可以超过6格拾取 并且通过 `物品栏 - 获取物品栏按钮` 获取超过6格的ui 然后把ui设置大小跟锚点位置。通过 `单位持有物品` 获取超过6格的物品handle"""
    ...
def DzSetInventoryHotkey(slot: int, hotkey: str) -> bool:
    """[KKAPI] 物品栏 - 设置快捷键
    可以为超过6格的物品栏格子绑定快捷键"""
    ...
def DzGetInventoryMaxSize() -> int:
    """[KKAPI] 物品栏 - 获取物品栏最大格数"""
    ...
def DzGetInventoryDropSlotOrderID(slot: int) -> int:
    """[KKAPI] 物品栏 - 获取 移动物品 的命令ID"""
    ...
def DzGetInventoryUseSlotOrderID(slot: int) -> int:
    """[KKAPI] 物品栏 - 获取 使用物品 的命令ID"""
    ...
def DzGetInventoryBarButton(slot: int) -> int:
    """[KKAPI] 物品栏 - 获取物品栏按钮
    索引从0开始, 扩展的物品栏需要用这个获取 UI (因为 DzFrameGetItemBarButton 只允许获取前6个)"""
    ...
def DzTriggerRegisterPlayerUnitSwapItemSlotEvent(whichTrigger: trigger, whichPlayer: player) -> event:
    """[KKAPI]"""
    ...
def DzGetSwapItemSlotEventFromSlotID() -> int:
    """[KKAPI] 移动物品栏物品事件 - 获取来源格子ID
    索引从0开始"""
    ...
def DzGetSwapItemSlotEventToSlotID() -> int:
    """[KKAPI] 移动物品栏物品事件 - 获取目标格子ID
    索引从0开始"""
    ...
def DzUnitAddBuffBUim(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float) -> bool:
    """[KKAPI] Buff - 添加穿刺 BUim
    会暂停 空中+持续 的总时间 并造成伤害"""
    ...
def DzUnitAddBuffBNin(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float) -> bool:
    """[KKAPI] Buff - 添加地狱火 BNin
    添加时杀死target xy目前看不出有什么作用"""
    ...
def DzUnitAddBuffBinf(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float, data4: float) -> bool:
    """[KKAPI] Buff - 添加心灵之火 Binf
    攻击是增加百分比, 防御 跟 恢复速度 都是固定值"""
    ...
def DzUnitAddBuffBinv(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float) -> bool:
    """[KKAPI] Buff - 添加隐形术 Binv
    持续时间内隐身, 攻击或施法时解除"""
    ...
def DzUnitAddBuffBvul(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加无敌的 Bvul
    持续时间内无敌"""
    ...
def DzUnitAddBuffBlsh(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float) -> bool:
    """[KKAPI] Buff - 添加闪电护盾 Blsh
    少了 目标允许 和 玩家 参数"""
    ...
def DzUnitAddBuffBlshV2(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float, data4: int, owner: player) -> bool:
    """[KKAPI] Buff - 添加闪电护盾 Blsh
    持续时间内 对范围内的敌人造成伤害"""
    ...
def DzUnitAddBuffBams(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加反魔法外壳 Bams
    持续时间内 魔法免疫"""
    ...
def DzUnitAddBuffBam2(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float) -> bool:
    """[KKAPI] Buff - 添加反魔法外壳 (额外的) Bam2
    持续时间内 护盾会抵消魔法伤害"""
    ...
def DzUnitAddBuffBmfl(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float, data4: float, data5: float, data6: float, data7: float, data8: int, data9: int, data10: int) -> bool:
    """[KKAPI] Buff - 添加魔力之焰 Bmfl
    持续时间内 周围敌人释放技能时 会受到伤害"""
    ...
def DzUnitAddBuffBNms(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float) -> bool:
    """[KKAPI] Buff - 添加魔法护盾 BNms
    持续时间内 根据当前蓝量 跟 伤害吸收比 抵消魔法伤害"""
    ...
def DzUnitAddBuffBOmi(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float) -> bool:
    """[KKAPI] Buff - 添加镜像 BOmi
    作为镜像单位 持续期间 伤害小于1是减伤大于1是增伤, 到期后会杀死单位"""
    ...
def DzUnitAddBuffBIil(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float) -> bool:
    """[KKAPI] Buff - 添加幻象物品 BIil
    作为镜像单位 持续期间 伤害小于1是减伤大于1是增伤, 到期后会杀死单位"""
    ...
def DzUnitAddBuffBNpa(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float, data4: int, data5: int, data6: int, data7: float, owner: player, data8: int) -> bool:
    """[KKAPI] Buff - 添加寄生虫 BNpa
    持续时间内掉血 减速 并且期间死亡 会召唤单位"""
    ...
def DzUnitAddBuffBNpm(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加寄生虫 BNpm
    作为召唤单位 到期后杀死"""
    ...
def DzUnitAddBuffBpsh(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加变相移动 Bpsh
    持续时间内 模型不可见 且 无法被攻击"""
    ...
def DzUnitAddBuffBply(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: int) -> bool:
    """[KKAPI] Buff - 添加变形术 Bply
    持续时间内 变成小动物 且不能施法跟攻击"""
    ...
def DzUnitAddBuffBNsa(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float) -> bool:
    """[KKAPI] Buff - 添加避难权杖 BNsa
    持续时间内 不能移动跟攻击施法 恢复生命值"""
    ...
def DzUnitAddBuffBHtc(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float) -> bool:
    """[KKAPI] Buff - 添加雷霆一击 BHtc
    持续时间内 增加或负数减少 移动速度 攻击速度 倍数-0.5 是降低50%的意思"""
    ...
def DzUnitAddBuffBCtc(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float) -> bool:
    """[KKAPI] Buff - 添加雷霆一击 BCtc
    持续时间内 增加或负数减少 移动速度 攻击速度 倍数-0.5 是降低50%的意思"""
    ...
def DzUnitAddBuffBNfy(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: int, data3: float, data4: int, data5: float, data6: float) -> bool:
    """[KKAPI] Buff - 添加口袋工厂 BNfy
    作为口袋工厂召唤单位, 持续时间内按间隔召唤生产单位, 到期后工厂单位会被杀死"""
    ...
def DzUnitAddBuffBNcg(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float) -> bool:
    """[KKAPI] Buff - 添加人工地精 BNcg
    作为召唤单位 到期后被杀死, 离开约束范围也会被杀死, x y 仅在单位为 null 时使用"""
    ...
def DzUnitAddBuffBNto(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加龙卷风 BNto
    作为龙卷风召唤单位 持续时间内无敌 到期后杀死"""
    ...
def DzUnitAddBuffBuhf(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float) -> bool:
    """[KKAPI] Buff - 添加邪恶狂热 Buhf
    持续时间内 每秒受到伤害 并且增加攻速"""
    ...
def DzUnitAddBuffBuns(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float) -> bool:
    """[KKAPI] Buff - 添加反召唤 Buns
    单位被暂停 持续受到伤害 并且获得金币跟木材  这个持续时间无效 直到死亡为止"""
    ...
def DzUnitAddBuffBOvc(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加巫毒(施法者) BOvc
    只有特效 没别的附加效果"""
    ...
def DzUnitAddBuffBOvd(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加巫毒 BOvd
    持续时间内 单位无敌"""
    ...
def DzUnitAddBuffBOwd(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加守卫 BOwd
    作为被召唤出来的守卫 到期后杀死"""
    ...
def DzUnitAddBuffBImo(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float) -> bool:
    """[KKAPI] Buff - 添加怪兽诱捕守卫 BImo
    到期后杀死"""
    ...
def DzUnitAddBuffBNwm(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加水奴 BNwm
    作为被召唤出来的单位, 到期后杀死"""
    ...
def DzUnitAddBuffBmec(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加机械类的小玩艺 Bmec
    作为被召唤出来的单位, 到期后杀死"""
    ...
def DzUnitAddBuffBNsg(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加熊 BNsg
    作为被召唤出来的单位, 到期后杀死"""
    ...
def DzUnitAddBuffBNsq(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加豪猪 BNsq
    作为被召唤出来的单位, 到期后杀死"""
    ...
def DzUnitAddBuffBNsw(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加战鹰 BNsw
    作为被召唤出来的单位, 到期后杀死"""
    ...
def DzUnitAddBuffBOwk(target: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float, data4: int) -> bool:
    """[KKAPI] Buff - 添加疾步风 BOwk
    持续时间内 隐身 + 移动速度 最后1启用 0不启用, 攻击或者施法后解除"""
    ...
def DzUnitAddBuffBfrz(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加冰冻喷吐 Bfrz
    持续时间内 被冰冻 不能施法攻击移动"""
    ...
def DzUnitAddBuffBliq(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float, data4: int) -> bool:
    """[KKAPI] Buff - 添加液体炸弹 Bliq
    持续期间减移动速度 攻击速度"""
    ...
def DzUnitAddBuffBNab(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float, data4: float, data5: float) -> bool:
    """[KKAPI] Buff - 添加酸性炸弹 BNab
    持续时间内 减少移速 攻速 护甲, 并且持续受到伤害"""
    ...
def DzUnitAddBuffBNsl(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加灵魂保存 BNsl
    持续时间内无敌，到期后会被杀死"""
    ...
def DzUnitAddBuffBHbn(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float) -> bool:
    """[KKAPI] Buff - 添加驱散 BHbn
    持续时间内 无法攻击施法  增加或负数降低移速攻速"""
    ...
def DzUnitAddBuffBbsk(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float) -> bool:
    """[KKAPI] Buff - 添加狂战士 Bbsk
    期间增加 或者负数减少 移动速度 攻击速度 受到伤害加深"""
    ...
def DzUnitAddBuffBNdm(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加黑暗之奴 BNdm"""
    ...
def DzUnitAddBuffBNba(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, owner: player, data1: int, data2: int, data3: float, data4: int) -> bool:
    """[KKAPI] Buff - 添加黑暗之箭 BNba
    目标单位 需要在单位物编 战斗 - 死亡类型   这一项勾选可召唤, 在持续时间内死亡可以召唤单位"""
    ...
def DzUnitAddBuffBNrd(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float) -> bool:
    """[KKAPI] Buff - 添加火焰雨 BNrd
    持续期间 受到伤害"""
    ...
def DzUnitAddBuffBblo(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float) -> bool:
    """[KKAPI] Buff - 添加嗜血术 Bblo"""
    ...
def DzUnitAddBuffBfzy(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: float) -> bool:
    """[KKAPI] Buff - 添加狂热 Bfzy
    增加攻速 移速 放大模型"""
    ...
def DzUnitAddBuffBNbf(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float) -> bool:
    """[KKAPI] Buff - 添加火焰呼吸 BNbf
    持续时间内 每秒受到伤害"""
    ...
def DzUnitAddBuffBCbf(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float) -> bool:
    """[KKAPI] Buff - 添加霜冻闪电 BCbf"""
    ...
def DzUnitAddBuffBpos(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: int, data2: int) -> bool:
    """[KKAPI] Buff - 添加占据 Bpos
    持续期间 单位被暂停   1无敌 0不无敌"""
    ...
def DzUnitAddBuffBpoc(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加占据 (施法者) Bpoc
    持续期间头顶多个特效"""
    ...
def DzUnitAddBuffBcmg(target: unit, buffId: int, level: int, priority: int, duration: float) -> bool:
    """[KKAPI] Buff - 添加控制魔法 Bcmg
    到期后被杀死"""
    ...
def DzUnitAddBuffBclf(target: unit, source: unit, buffId: int, level: int, priority: int, duration: float, data1: float, data2: float, data3: int, data4: float) -> bool:
    """[KKAPI] Buff - 添加乌云技能 Bclf
    持续时间内 增加或负数减少 移速 攻速,  禁止类型 1近战 2远程 4特殊 8魔法 如果要同时禁止近战跟远程 1+2即可"""
    ...
def DzSetUnitAbilityDataF(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能数据F"""
    ...
def DzGetUnitAbilityDataF(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能数据F"""
    ...
def DzSetUnitAbilityDataG(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能数据G"""
    ...
def DzGetUnitAbilityDataG(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能数据G"""
    ...
def DzSetUnitAbilityDataH(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能数据H"""
    ...
def DzGetUnitAbilityDataH(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能数据H"""
    ...
def DzSetUnitAbilityDataI(Unit: unit, abil_code: int, value: float) -> bool:
    """[KKAPI] 技能 - 设置技能数据I"""
    ...
def DzGetUnitAbilityDataI(Unit: unit, abil_code: int) -> float:
    """[KKAPI] 技能 - 获取技能数据I"""
    ...

# ===========================================================================
# BlizzardAPI.j 原生接口补全 (139 个)
# ===========================================================================
def DzGetMouseTerrainX() -> float:
    """hardware"""
    ...
def DzGetMouseTerrainY() -> float: ...
def DzGetMouseTerrainZ() -> float: ...
def DzIsMouseOverUI() -> bool: ...
def DzGetMouseX() -> int: ...
def DzGetMouseY() -> int: ...
def DzGetMouseXRelative() -> int: ...
def DzGetMouseYRelative() -> int: ...
def DzSetMousePos(x: int, y: int) -> None: ...
def DzTriggerRegisterMouseEvent(trig: trigger, btn: int, status: int, sync: bool, func: str) -> None: ...
def DzTriggerRegisterMouseEventByCode(trig: trigger, btn: int, status: int, sync: bool, funcHandle: Callable[..., Any]) -> None: ...
def DzTriggerRegisterKeyEvent(trig: trigger, key: int, status: int, sync: bool, func: str) -> None: ...
def DzTriggerRegisterKeyEventByCode(trig: trigger, key: int, status: int, sync: bool, funcHandle: Callable[..., Any]) -> None: ...
def DzTriggerRegisterMouseWheelEvent(trig: trigger, sync: bool, func: str) -> None: ...
def DzTriggerRegisterMouseWheelEventByCode(trig: trigger, sync: bool, funcHandle: Callable[..., Any]) -> None: ...
def DzTriggerRegisterMouseMoveEvent(trig: trigger, sync: bool, func: str) -> None: ...
def DzTriggerRegisterMouseMoveEventByCode(trig: trigger, sync: bool, funcHandle: Callable[..., Any]) -> None: ...
def DzGetTriggerKey() -> int: ...
def DzGetWheelDelta() -> int: ...
def DzIsKeyDown(iKey: int) -> bool: ...
def DzGetTriggerKeyPlayer() -> player: ...
def DzGetWindowWidth() -> int: ...
def DzGetWindowHeight() -> int: ...
def DzGetWindowX() -> int: ...
def DzGetWindowY() -> int: ...
def DzTriggerRegisterWindowResizeEvent(trig: trigger, sync: bool, func: str) -> None: ...
def DzTriggerRegisterWindowResizeEventByCode(trig: trigger, sync: bool, funcHandle: Callable[..., Any]) -> None: ...
def DzDestructablePosition(d: destructable, x: float, y: float) -> None:
    """plus"""
    ...
def DzSetUnitPosition(whichUnit: unit, x: float, y: float) -> None: ...
def DzExecuteFunc(funcName: str) -> None: ...
def DzGetUnitUnderMouse() -> unit: ...
def DzSetUnitTexture(whichUnit: unit, path: str, texId: int) -> None: ...
def DzSetMemory(address: int, value: float) -> None: ...
def DzSetUnitID(whichUnit: unit, id_: int) -> None: ...
def DzSetUnitModel(whichUnit: unit, path: str) -> None: ...
def DzSetWar3MapMap(map: str) -> None: ...
def DzGetLocale() -> str: ...
def DzGetUnitNeededXP(whichUnit: unit, level: int) -> int: ...
def DzTriggerRegisterSyncData(trig: trigger, prefix: str, server: bool) -> None:
    """sync"""
    ...
def DzSyncData(prefix: str, data: str) -> None: ...
def DzGetTriggerSyncPrefix() -> str: ...
def DzGetTriggerSyncData() -> str: ...
def DzGetTriggerSyncPlayer() -> player: ...
def DzSyncBuffer(prefix: str, data: str, dataLen: int) -> None: ...
def DzSyncDataImmediately(prefix: str, data: str) -> None:
    """native DzGetPushContext takes nothing returns string"""
    ...
def DzFrameHideInterface() -> None:
    """gui"""
    ...
def DzFrameEditBlackBorders(upperHeight: float, bottomHeight: float) -> None: ...
def DzFrameGetPortrait() -> int: ...
def DzFrameGetMinimap() -> int: ...
def DzFrameGetCommandBarButton(row: int, column: int) -> int: ...
def DzFrameGetHeroBarButton(buttonId: int) -> int: ...
def DzFrameGetHeroHPBar(buttonId: int) -> int: ...
def DzFrameGetHeroManaBar(buttonId: int) -> int: ...
def DzFrameGetItemBarButton(buttonId: int) -> int: ...
def DzFrameGetMinimapButton(buttonId: int) -> int: ...
def DzFrameGetUpperButtonBarButton(buttonId: int) -> int: ...
def DzFrameGetTooltip() -> int: ...
def DzFrameGetChatMessage() -> int: ...
def DzFrameGetUnitMessage() -> int: ...
def DzFrameGetTopMessage() -> int: ...
def DzGetColor(r: int, g: int, b: int, a: int) -> int: ...
def DzFrameSetUpdateCallback(func: str) -> None: ...
def DzFrameSetUpdateCallbackByCode(funcHandle: Callable[..., Any]) -> None: ...
def DzFrameShow(frame: int, enable: bool) -> None: ...
def DzCreateFrame(frame: str, parent: int, id_: int) -> int: ...
def DzCreateSimpleFrame(frame: str, parent: int, id_: int) -> int: ...
def DzDestroyFrame(frame: int) -> None: ...
def DzLoadToc(fileName: str) -> None: ...
def DzFrameSetPoint(frame: int, point: int, relativeFrame: int, relativePoint: int, x: float, y: float) -> None: ...
def DzFrameSetAbsolutePoint(frame: int, point: int, x: float, y: float) -> None: ...
def DzFrameClearAllPoints(frame: int) -> None: ...
def DzFrameSetEnable(name: int, enable: bool) -> None: ...
def DzFrameSetScript(frame: int, eventId: int, func: str, sync: bool) -> None: ...
def DzFrameSetScriptByCode(frame: int, eventId: int, funcHandle: Callable[..., Any], sync: bool) -> None: ...
def DzFrameSetScriptBlock(frame: int, eventId: int, funcHandle: Callable[..., Any], sync: bool) -> None: ...
def DzFrameSetScriptAsync(frame: int, eventId: int, funcName: str) -> None: ...
def DzFrameSetScriptByCodeAsync(frame: int, eventId: int, func: Callable[..., Any]) -> None: ...
def DzFrameSetScriptBlockAsync(frame: int, eventId: int, func: Callable[..., Any]) -> None: ...
def DzGetTriggerUIEventPlayer() -> player: ...
def DzGetTriggerUIEventFrame() -> int: ...
def DzFrameFindByName(name: str, id_: int) -> int: ...
def DzSimpleFrameFindByName(name: str, id_: int) -> int: ...
def DzSimpleFontStringFindByName(name: str, id_: int) -> int: ...
def DzSimpleTextureFindByName(name: str, id_: int) -> int: ...
def DzGetGameUI() -> int: ...
def DzClickFrame(frame: int) -> None: ...
def DzSetCustomFovFix(value: float) -> None: ...
def DzEnableWideScreen(enable: bool) -> None: ...
def DzFrameSetText(frame: int, text: str) -> None: ...
def DzFrameGetText(frame: int) -> str: ...
def DzFrameSetTextSizeLimit(frame: int, size: int) -> None: ...
def DzFrameGetTextSizeLimit(frame: int) -> int: ...
def DzFrameSetTextColor(frame: int, color: int) -> None: ...
def DzGetMouseFocus() -> int: ...
def DzFrameSetAllPoints(frame: int, relativeFrame: int) -> bool: ...
def DzFrameSetFocus(frame: int, enable: bool) -> bool: ...
def DzFrameSetModel(frame: int, modelFile: str, modelType: int, flag: int) -> None: ...
def DzFrameGetEnable(frame: int) -> bool: ...
def DzFrameSetAlpha(frame: int, alpha: int) -> None: ...
def DzFrameGetAlpha(frame: int) -> int: ...
def DzFrameSetAnimate(frame: int, animId: int, autocast: bool) -> None: ...
def DzFrameSetAnimateOffset(frame: int, offset: float) -> None: ...
def DzFrameSetTexture(frame: int, texture: str, flag: int) -> None: ...
def DzFrameSetScale(frame: int, scale: float) -> None: ...
def DzFrameSetTooltip(frame: int, tooltip: int) -> None: ...
def DzFrameCageMouse(frame: int, enable: bool) -> None: ...
def DzFrameGetValue(frame: int) -> float: ...
def DzFrameSetMinMaxValue(frame: int, minValue: float, maxValue: float) -> None: ...
def DzFrameSetStepValue(frame: int, step: float) -> None: ...
def DzFrameSetValue(frame: int, value: float) -> None: ...
def DzFrameSetSize(frame: int, w: float, h: float) -> None: ...
def DzCreateFrameByTagName(frameType: str, name: str, parent: int, template: str, id_: int) -> int: ...
def DzFrameSetVertexColor(frame: int, color: int) -> None: ...
def DzOriginalUIAutoResetPoint(enable: bool) -> None: ...
def DzFrameSetPriority(frame: int, priority: int) -> None: ...
def DzFrameSetParent(frame: int, parent: int) -> None: ...
def DzFrameGetHeight(frame: int) -> float: ...
def DzFrameSetFont(frame: int, fileName: str, height: float, flag: int) -> None: ...
def DzFrameGetParent(frame: int) -> int: ...
def DzFrameSetTextAlignment(frame: int, align: int) -> None: ...
def DzGetClientWidth() -> int: ...
def DzGetClientHeight() -> int: ...
def DzFrameIsVisible(frame: int) -> bool: ...
def DzSimpleFrameShow(frame: int, enable: bool) -> None:
    """显示/隐藏SimpleFrame"""
    ...
def DzFrameAddText(frame: int, text: str) -> None:
    """追加文字（支持TextArea）"""
    ...
def DzUnitSilence(whichUnit: unit, disable: bool) -> None:
    """沉默单位-禁用技能"""
    ...
def DzUnitDisableAttack(whichUnit: unit, disable: bool) -> None:
    """禁用攻击"""
    ...
def DzUnitDisableInventory(whichUnit: unit, disable: bool) -> None:
    """禁用道具"""
    ...
def DzUpdateMinimap() -> None:
    """刷新小地图"""
    ...
def DzUnitChangeAlpha(whichUnit: unit, alpha: int, forceUpdate: bool) -> None:
    """修改单位alpha"""
    ...
def DzUnitSetCanSelect(whichUnit: unit, state: bool) -> None:
    """设置单位是否可以选中"""
    ...
def DzUnitSetTargetable(whichUnit: unit, state: bool) -> None:
    """修改单位是否可以被设置为目标"""
    ...
def DzSaveMemoryCache(cache: str) -> None:
    """保存内存数据"""
    ...
def DzGetMemoryCache() -> str:
    """读取内存数据"""
    ...
def DzSetSpeed(ratio: float) -> None:
    """设置加速倍率"""
    ...
def DzConvertWorldPosition(x: float, y: float, z: float, callback: Callable[..., Any]) -> bool:
    """转换世界坐标为屏幕坐标-异步"""
    ...
def DzGetConvertWorldPositionX() -> float:
    """转换世界坐标为屏幕坐标-获取转换后的X坐标"""
    ...
def DzGetConvertWorldPositionY() -> float:
    """转换世界坐标为屏幕坐标-获取转换后的Y坐标"""
    ...
def DzCreateCommandButton(parent: int, icon: str, name: str, desc: str) -> int:
    """创建command button"""
    ...

# ===========================================================================
# DzAPI.j 原生接口补全 (6 个)
# ===========================================================================
def DzAPI_Map_HasMallItem(whichPlayer: player, key: str) -> bool: ...
def DzAPI_Map_GetMapLevel(whichPlayer: player) -> int: ...
def RequestExtraIntegerData(dataType: int, whichPlayer: player, param1: str, param2: str, param3: bool, param4: int, param5: int, param6: int) -> int:
    """native DzAPI_Map_GetGuildName takes player whichPlayer returns string"""
    ...
def RequestExtraBooleanData(dataType: int, whichPlayer: player, param1: str, param2: str, param3: bool, param4: int, param5: int, param6: int) -> bool: ...
def RequestExtraStringData(dataType: int, whichPlayer: player, param1: str, param2: str, param3: bool, param4: int, param5: int, param6: int) -> str: ...
def RequestExtraRealData(dataType: int, whichPlayer: player, param1: str, param2: str, param3: bool, param4: int, param5: int, param6: int) -> float: ...
