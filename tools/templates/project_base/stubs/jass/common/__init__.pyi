# __init__.pyi
from typing import Callable
from jass_type import *

def print(
    *values: object,
) -> None:
    """
    在控制台打印消息。

    :param arg: 要打印的消息字符串。
    """
    
def ConvertRace(i: int) -> race:
    """
    转换整数成种族
    """

def ConvertAllianceType(i: int) -> alliancetype:
    """
    转换整数成联盟类型
    """

def ConvertRacePref(i: int) -> racepreference:
    """
    转换整数成优先种族
    """

def ConvertIGameState(i: int) -> igamestate:
    """
    转换整数成游戏整点状态
    """

def ConvertFGameState(i: int) -> fgamestate:
    """
    转换整数成浮动游戏状态
    """

def ConvertPlayerState(i: int) -> playerstate:
    """
    转换整数成玩家状态
    """

def ConvertPlayerScore(i: int) -> playerscore:
    """
    转换整数成玩家得分
    """

def ConvertPlayerGameResult(i: int) -> playergameresult:
    """
    转换整数成玩家游戏结果
    """

def ConvertUnitState(i: int) -> unitstate:
    """
    转换整数成单位状态
    """

def ConvertAIDifficulty(i: int) -> aidifficulty:
    """
    转换整数成AI难度
    """

def ConvertGameEvent(i: int) -> gameevent:
    """
    转换整数成游戏事件
    """

def ConvertPlayerEvent(i: int) -> playerevent:
    """
    转换整数成玩家事件
    """

def ConvertPlayerUnitEvent(i: int) -> playerunitevent:
    """
    转换整数成玩家单位事件
    """

def ConvertWidgetEvent(i: int) -> widgetevent:
    """
    转换整数成实体/微件事件
    """

def ConvertDialogEvent(i: int) -> dialogevent:
    """
    转换整数成对话框事件
    """

def ConvertUnitEvent(i: int) -> unitevent:
    """
    转换整数成单位事件
    """

def ConvertLimitOp(i: int) -> limitop:
    """
    转换整数成比较
    """

def ConvertUnitType(i: int) -> unittype:
    """
    转换整数成单位类型
    """

def ConvertGameSpeed(i: int) -> gamespeed:
    """
    转换整数成游戏速度
    """

def ConvertPlacement(i: int) -> placement:
    """
    转换整数成出生点放置方式
    """

def ConvertStartLocPrio(i: int) -> startlocprio:
    """
    转换整数成出生点分布优先权
    """

def ConvertGameDifficulty(i: int) -> gamedifficulty:
    """
    转换整数成游戏难度
    """

def ConvertGameType(i: int) -> gametype:
    """
    转换整数成游戏（队伍）类型
    """

def ConvertMapFlag(i: int) -> mapflag:
    """
    转换整数成地图参数
    """

def ConvertMapVisibility(i: int) -> mapvisibility:
    """
    转换整数成地图可见性
    """

def ConvertMapSetting(i: int) -> mapsetting:
    """
    转换整数成地图设置
    """

def ConvertMapDensity(i: int) -> mapdensity:
    """
    转换整数成地图密度
    """

def ConvertMapControl(i: int) -> mapcontrol:
    """
    转换整数成玩家控制者类型
    """

def ConvertPlayerColor(i: int) -> playercolor:
    """
    转换整数成玩家颜色
    """

def ConvertPlayerSlotState(i: int) -> playerslotstate:
    """
    转换整数成玩家槽状态
    """

def ConvertVolumeGroup(i: int) -> volumegroup:
    """
    转换整数成声音频道
    """

def ConvertCameraField(i: int) -> camerafield:
    """
    转换整数成镜头属性
    """

def ConvertBlendMode(i: int) -> blendmode:
    """
    转换整数成混合模式
    """

def ConvertRarityControl(i: int) -> raritycontrol:
    """
    转换整数成罕见动画控制
    """

def ConvertTexMapFlags(i: int) -> texmapflags:
    """
    转换整数成纹理贴图标志
    """

def ConvertFogState(i: int) -> fogstate:
    """
    转换整数成迷雾状态
    """

def ConvertEffectType(i: int) -> effecttype:
    """
    转换整数成特效类型
    """

def ConvertVersion(i: int) -> version:
    """
    转换整数成版本
    """

def ConvertItemType(i: int) -> itemtype:
    """
    转换整数成物品类型
    """

def ConvertAttackType(i: int) -> attacktype:
    """
    转换整数成攻击类型
    """

def ConvertDamageType(i: int) -> damagetype:
    """
    转换整数成伤害类型
    """

def ConvertWeaponType(i: int) -> weapontype:
    """
    转换整数成武器类型
    """

def ConvertSoundType(i: int) -> soundtype:
    """
    转换整数成声音类型
    """

def ConvertPathingType(i: int) -> pathingtype:
    """
    转换整数成路径类型
    """

def OrderId(orderIdString: str) -> int:
    """
    转换命令字符串成命令ID
    """

def OrderId2String(orderId: int) -> str:
    """
    转换命令ID成命令字符串
    """

def UnitId(unitIdString: str) -> int:
    """
    转换单位类型字符串成单位类型
    """

def UnitId2String(unitId: int) -> str:
    """
    转换单位类型成单位类型字符串
    """

def AbilityId(abilityIdString: str) -> int:
    """
    转换技能ID字符串成技能ID
    """

def AbilityId2String(abilityId: int) -> str:
    """
    转换技能ID成技能ID字符串
    """

def GetObjectName(objectId: int) -> str:
    """
    获取对象(单位、物品、技能等任何对象)名称(字符串)
    获取的名称为英语，非本地语言
    在AI脚本返回值为 None
    """

def Deg2Rad(degrees: float) -> float:
    """
    转换 度 为 弧度
    """

def Rad2Deg(radians: float) -> float:
    """
    转换 弧度 为 度
    """

def Sin(radians: float) -> float:
    """
    正弦(弧度)
    """

def Cos(radians: float) -> float:
    """
    余弦(弧度)
    """

def Tan(radians: float) -> float:
    """
    正切(弧度)
    """

def Asin(y: float) -> float:
    """
    反正弦(弧度)
    y 应在 -1 到 1 之间...无效输入时返回 0
    """

def Acos(x: float) -> float:
    """
    反余弦(弧度)
    """

def Atan(x: float) -> float:
    """
    反正切(弧度)
    """

def Atan2(y: float, x: float) -> float:
    """
    反正切(Y:X)(弧度)
    x == 0 且 y == 0 , 返回 0
    """

def SquareRoot(x: float) -> float:
    """
    平方根
    x <= 0 , 返回 0
    """

def Pow(x: float, power: float) -> float:
    """
    求幂
    y == 0.0          , 返回 1
    x == 0.0 且 y < 0 , 返回 0
    computes x to the y power
    """

def I2R(i: int) -> float:
    """
    转换整数成实数
    """

def R2I(r: float) -> int:
    """
    转换实数成整数(大于0时向下取整，小于0时向上取整)
     7.x 返回  7
    -7.x 返回 -7
    """

def I2S(i: int) -> str:
    """
    转换整数成字符串
    """

def R2S(r: float) -> str:
    """
    转换实数成字符串
    """

def R2SW(r: float, width: int, precision: int) -> str:
    """
    转换实数成字符串
    :param precision: 保留的小数位数
    """

def S2I(s: str) -> int:
    """
    转换字符串成整数
    """

def S2R(s: str) -> float:
    """
    转换字符串成实数
    """

def GetHandleId(h: handle) -> int:
    """
    获取句柄ID
    """

def SubString(source: str, start: int, end: int) -> str:
    """
    截取字符串
    :param source: 源内容
    :param start: 起始位置,下标为0
    :param end: 结束位置,需要的字符串长度
    """

def StringLength(s: str) -> int:
    """
    获取字符串长度
    """

def StringCase(source: str, upper: bool) -> str:
    """
    转换字符串英文的大小写
    """

def StringHash(s: str) -> int:
    """
    转换字符串成哈希码
    """

def GetLocalizedString(source: str) -> str:
    """
    获取外部字符串的译文
    从Globalstrings.fdf文件获取查询内容对应的翻译文本，不同语言返回不同的值
    当字符串不存在时(是当前版本不存在查询的字符串本身，不是字符串已存在但没有翻译文本)，会原封不动返回查
    不能在AI脚本使用，因为脚本无法获取外部内容，只返回 null
    """

def GetLocalizedHotkey(source: str) -> int:
    """
    获取本地热键
    理论上不能在AI脚本使用
    """

def SetMapName(name: str) -> None:
    """
    设置地图名称
    """

def SetMapDescription(description: str) -> None:
    """
    设置地图说明
    """

def SetTeams(teamcount: int) -> None:
    """
    设置队伍数量
    """

def SetPlayers(playercount: int) -> None:
    """
    设置玩家数量，需在设置玩家颜色前使用
    """

def DefineStartLocation(whichStartLoc: int, x: float, y: float) -> None:
    """
    设置默认出生点(指定坐标)
    """

def DefineStartLocationLoc(whichStartLoc: int, whichLocation: location) -> None:
    """
    设置默认出生点(指定点)
    """

def SetStartLocPrioCount(whichStartLoc: int, prioSlotCount: int) -> None:
    """
    设置出生点分布优先权(指定点)
    """

def SetStartLocPrio(whichStartLoc: int, prioSlotIndex: int, otherStartLocIndex: int, priority: startlocprio) -> None:
    """
    设置出生点分布优先权（相对于第一出生点）
    :param whichStartLoc: 第一出生点（地图设置的玩家开始点）
    :param prioSlotIndex: 玩家槽
    :param otherStartLocIndex: 其他出生点(仅在允许玩家变更出生点时有效)
    :param priority: 出生点分布优先权
    """

def GetStartLocPrioSlot(whichStartLoc: int, prioSlotIndex: int) -> int:
    """
    获取出生点分布优先权(指定玩家槽)
    """

def GetStartLocPrio(whichStartLoc: int, prioSlotIndex: int) -> startlocprio:
    """
    获取出生点分布优先权系数(指定玩家槽)
    """

def SetGameTypeSupported(whichGameType: gametype, value: bool) -> None:
    """
    设置游戏（队伍）类型支持状态
    """

def SetMapFlag(whichMapFlag: mapflag, value: bool) -> None:
    """
    设置地图参数（指定参数类型）
    """

def SetGamePlacement(whichPlacementType: placement) -> None:
    """
    设置游戏出生点放置方式(指定出生点放置方式)
    """

def SetGameSpeed(whichspeed: gamespeed) -> None:
    """
    设定游戏速度
    """

def SetGameDifficulty(whichdifficulty: gamedifficulty) -> None:
    """
    设置游戏难度
    """

def SetResourceDensity(whichdensity: mapdensity) -> None:
    """
    设置资源密度
    """

def SetCreatureDensity(whichdensity: mapdensity) -> None:
    """
    设置单位密度
    """

def GetTeams() -> int:
    """
    获取队伍数量
    """

def GetPlayers() -> int:
    """
    获取玩家数量
    """

def IsGameTypeSupported(whichGameType: gametype) -> bool:
    """
    查询是否支持指定的游戏（队伍）类型
    """

def GetGameTypeSelected() -> gametype:
    """
    获取选择的游戏（队伍）类型
    """

def IsMapFlagSet(whichMapFlag: mapflag) -> bool:
    """
    查询地图参数/地图选项是否开启(指定参数)
    """

def GetGamePlacement() -> placement:
    """
    获取游戏出生点放置方式
    """

def GetGameSpeed() -> gamespeed:
    """
    获取游戏速度
    """

def GetGameDifficulty() -> gamedifficulty:
    """
    获取游戏难度，游戏难度和AI难度是两个维度的参数
    """

def GetResourceDensity() -> mapdensity:
    """
    获取资源密度
    """

def GetCreatureDensity() -> mapdensity:
    """
    获取单位密度
    """

def GetStartLocationX(whichStartLocation: int) -> float:
    """
    获取指定编号出生点 X 坐标
    带入0~11/23即可返回指定编号的出生点。在未固定出生点时，出生点编号和玩家不会按编号对应
    """

def GetStartLocationY(whichStartLocation: int) -> float:
    """
    获取指定编号出生点 Y 坐标
    带入0~11/23即可返回指定编号的出生点。在未固定出生点时，出生点编号和玩家不会按编号对应
    """

def GetStartLocationLoc(whichStartLocation: int) -> location:
    """
    获取指定编号出生点，以点形式返回
    带入0~11/23即可返回指定编号的出生点。在未固定出生点时，出生点编号和玩家不会按编号对应
    会创建点，用完请注意排泄
    """

def SetPlayerTeam(whichPlayer: player, whichTeam: int) -> None:
    """
    设置指定玩家所在队伍
    """

def SetPlayerStartLocation(whichPlayer: player, startLocIndex: int) -> None:
    """
    设置指定玩家出生点编号
    """

def ForcePlayerStartLocation(whichPlayer: player, startLocIndex: int) -> None:
    """
    设置指定玩家出点编号(默认用于按玩家组设置玩家出生点触发器)
    """

def SetPlayerColor(whichPlayer: player, color: playercolor) -> None:
    """
    设置指定玩家颜色
    """

def SetPlayerAlliance(sourcePlayer: player, otherPlayer: player, whichAllianceSetting: alliancetype, value: bool) -> None:
    """
    设置指定玩家联盟类型(指定项目)
    """

def SetPlayerTaxRate(sourcePlayer: player, otherPlayer: player, whichResource: playerstate, rate: int) -> None:
    """
    设置指定玩家税率
    :param sourcePlayer: 纳税玩家
    :param otherPlayer: 收税玩家
    :param whichResource: 税收类型，黄金或木材[PLAYER_STATE_RESOURCE_GOLD，PLAYER_STATE_RESOURCE_LUMBER]
    :param rate: 税率
    """

def SetPlayerRacePreference(whichPlayer: player, whichRacePreference: racepreference) -> None:
    """
    设置指定玩家种族
    """

def SetPlayerRaceSelectable(whichPlayer: player, value: bool) -> None:
    """
    设置指定玩家种族可选性
    """

def SetPlayerController(whichPlayer: player, controlType: mapcontrol) -> None:
    """
    设置指定玩家控制者类型
    """

def SetPlayerName(whichPlayer: player, name: str) -> None:
    """
    设置指定玩家名字
    """

def SetPlayerOnScoreScreen(whichPlayer: player, flag: bool) -> None:
    """
    显示/隐藏 得分屏
    游戏结束后的得分统计面板，官方战役默认不显示
    """

def GetPlayerTeam(whichPlayer: player) -> int:
    """
    获取指定玩家所在队伍的编号
    """

def GetPlayerStartLocation(whichPlayer: player) -> int:
    """
    获取指定玩家出生点编号
    带入0~11/23玩家编号即可返回该玩家出生点。在未固定出生点时，出生点编号和玩家不会按编号对应
    """

def GetPlayerColor(whichPlayer: player) -> playercolor:
    """
    获取指定玩家颜色
    """

def GetPlayerSelectable(whichPlayer: player) -> bool:
    """
    查询指定玩家（种族）是否可选
    """

def GetPlayerController(whichPlayer: player) -> mapcontrol:
    """
    查询指定玩家控制者类型
    """

def GetPlayerSlotState(whichPlayer: player) -> playerslotstate:
    """
    查询指定玩家槽状态
    """

def GetPlayerTaxRate(sourcePlayer: player, otherPlayer: player, whichResource: playerstate) -> int:
    """
    获取指定玩家税率
    :param sourcePlayer: 纳税玩家
    :param otherPlayer: 收税玩家
    :param whichResource: 税收类型，黄金或木材[PLAYER_STATE_RESOURCE_GOLD，PLAYER_STATE_RESOURCE_LUMBER]
    """

def IsPlayerRacePrefSet(whichPlayer: player, pref: racepreference) -> bool:
    """
    查询指定玩家预设种族是否指定种族
    在情节–玩家设置指定的种族（必须固定出生点才生效），则取房间玩家自主选择的种族，使用随机时应该返回否
    """

def GetPlayerName(whichPlayer: player) -> str:
    """
    获取指定玩家名字
    """

def CreateTimer() -> timer:
    """
    新建计时器
    """

def DestroyTimer(whichTimer: timer) -> None:
    """
    销毁指定计时器
    """

def TimerStart(whichTimer: timer, timeout: float, periodic: bool, handlerFunc: code) -> None:
    """
    开始计时器(计时)
    :param whichTimer: 计时器
    :param timeout: 超时/倒计时初始值
    :param periodic: 是否循环
    :param handlerFunc: 到期后运行的函数
    """

def TimerGetElapsed(whichTimer: timer) -> float:
    """
    获取计时器经过的时间/已倒计的时间
    """

def TimerGetRemaining(whichTimer: timer) -> float:
    """
    获取计时器剩余时间
    """

def TimerGetTimeout(whichTimer: timer) -> float:
    """
    获取计时器初始时间/倒计时初始值
    """

def PauseTimer(whichTimer: timer) -> None:
    """
    暂停计时器(计时)
    """

def ResumeTimer(whichTimer: timer) -> None:
    """
    恢复计时器(计时)
    """

def GetExpiredTimer() -> timer:
    """
    获取到期的计时器
    """

def CreateGroup() -> group:
    """
    创建单位组
    """

def DestroyGroup(whichGroup: group) -> None:
    """
    销毁单位组
    """

def GroupAddUnit(whichGroup: group, whichUnit: unit) -> None:
    """
    将指定单位添加到单位组中
    """

def GroupRemoveUnit(whichGroup: group, whichUnit: unit) -> None:
    """
    将指定单位移出单位组
    """

def GroupClear(whichGroup: group) -> None:
    """
    清空单位组
    """

def GroupEnumUnitsOfType(whichGroup: group, unitname: str, filter: boolexpr) -> None:
    """
    将指定单位名称的单位加入单位组
    :param unitname: 单位名称，不区分大小写，可在 common.ai 和 jass.config.json 文件找到，使用 GOLDMINE 时，
    :param filter: 条件表达式，不建议使用在AI脚本中，即filter写成null
    """

def GroupEnumUnitsOfPlayer(whichGroup: group, whichPlayer: player, filter: boolexpr) -> None:
    """
    将指定玩家的单位加入单位组
    :param filter: 条件表达式，不建议使用在AI脚本中，即filter写成null
    """

def GroupEnumUnitsOfTypeCounted(whichGroup: group, unitname: str, filter: boolexpr, countLimit: int) -> None:
    """
    将指定单位名称的单位加入单位组，同时指定添加单位的数量上限
    :param unitname: 单位名称，不区分大小写，可在 common.ai 和 jass.config.json 文件找到，使用 GOLDMINE 时，
    :param filter: 条件表达式，不建议使用在AI脚本中，即filter写成null
    :param countLimit: 数量上限
    """

def GroupEnumUnitsInRect(whichGroup: group, r: rect, filter: boolexpr) -> None:
    """
    将指定矩形区域的的单位加入单位组
    :param filter: 条件表达式，不建议使用在AI脚本中，即filter写成null
    """

def GroupEnumUnitsInRectCounted(whichGroup: group, r: rect, filter: boolexpr, countLimit: int) -> None:
    """
    将指定矩形区域的的单位加入单位组，同时指定添加单位的数量上限
    :param filter: 条件表达式，不建议使用在AI脚本中，即filter写成null
    :param countLimit: 数量上限
    """

def GroupEnumUnitsInRange(whichGroup: group, x: float, y: float, radius: float, filter: boolexpr) -> None:
    """
    将指定圆形范围的单位添加到单位组(指定圆心坐标)
    :param filter: 条件表达式，不建议使用在AI脚本中，即filter写成null
    """

def GroupEnumUnitsInRangeOfLoc(whichGroup: group, whichLocation: location, radius: float, filter: boolexpr) -> None:
    """
    将指定圆形范围的单位添加到单位组(指定圆心坐标)
    :param filter: 条件表达式，不建议使用在AI脚本中，即filter写成null
    """

def GroupEnumUnitsInRangeCounted(whichGroup: group, x: float, y: float, radius: float, filter: boolexpr, countLimit: int) -> None:
    """
    
    """

def GroupEnumUnitsInRangeOfLocCounted(whichGroup: group, whichLocation: location, radius: float, filter: boolexpr, countLimit: int) -> None:
    """
    
    """

def GroupEnumUnitsSelected(whichGroup: group, whichPlayer: player, filter: boolexpr) -> None:
    """
    
    """

def GroupImmediateOrder(whichGroup: group, order: str) -> bool:
    """
    
    """

def GroupImmediateOrderById(whichGroup: group, order: int) -> bool:
    """
    
    """

def GroupPointOrder(whichGroup: group, order: str, x: float, y: float) -> bool:
    """
    
    """

def GroupPointOrderLoc(whichGroup: group, order: str, whichLocation: location) -> bool:
    """
    
    """

def GroupPointOrderById(whichGroup: group, order: int, x: float, y: float) -> bool:
    """
    
    """

def GroupPointOrderByIdLoc(whichGroup: group, order: int, whichLocation: location) -> bool:
    """
    
    """

def GroupTargetOrder(whichGroup: group, order: str, targetWidget: widget) -> bool:
    """
    
    """

def GroupTargetOrderById(whichGroup: group, order: int, targetWidget: widget) -> bool:
    """
    
    """

def ForGroup(whichGroup: group, callback: code) -> None:
    """
    选取指定单位组做单个动作
    """

def FirstOfGroup(whichGroup: group) -> unit:
    """
    获取单位组中第一个单位
    """

def CreateForce() -> force:
    """
    新建玩家组
    """

def DestroyForce(whichForce: force) -> None:
    """
    销毁指定玩家组
    """

def ForceAddPlayer(whichForce: force, whichPlayer: player) -> None:
    """
    添加玩家到玩家组
    """

def ForceRemovePlayer(whichForce: force, whichPlayer: player) -> None:
    """
    从玩家组移除玩家
    """

def ForceClear(whichForce: force) -> None:
    """
    清空玩家组
    """

def ForceEnumPlayers(whichForce: force, filter: boolexpr) -> None:
    """
    匹配玩家组(指定条件表达式)
    """

def ForceEnumPlayersCounted(whichForce: force, filter: boolexpr, countLimit: int) -> None:
    """
    在指定的玩家组中匹配玩家(指定匹配的数量)
    :param countLimit: 匹配的玩家数量上限
    """

def ForceEnumAllies(whichForce: force, whichPlayer: player, filter: boolexpr) -> None:
    """
    在指定玩家组中匹配盟友
    """

def ForceEnumEnemies(whichForce: force, whichPlayer: player, filter: boolexpr) -> None:
    """
    在指定玩家组中匹配敌人
    """

def ForForce(whichForce: force, callback: code) -> None:
    """
    选取指定玩家组的所有玩家
    """

def Rect(minx: float, miny: float, maxx: float, maxy: float) -> rect:
    """
    转换坐标成矩形区域
    """

def RectFromLoc(min: location, max: location) -> rect:
    """
    转换点成矩形区域
    """

def RemoveRect(whichRect: rect) -> None:
    """
    删除矩形区域
    """

def SetRect(whichRect: rect, minx: float, miny: float, maxx: float, maxy: float) -> None:
    """
    设置矩形区域(指定坐标)
    """

def SetRectFromLoc(whichRect: rect, min: location, max: location) -> None:
    """
    设置矩形区域(指定点)
    """

def MoveRectTo(whichRect: rect, newCenterX: float, newCenterY: float) -> None:
    """
    移动矩形区域(指定坐标)
    """

def MoveRectToLoc(whichRect: rect, newCenterLoc: location) -> None:
    """
    移动矩形区域(指定新的中心点)
    """

def GetRectCenterX(whichRect: rect) -> float:
    """
    获取矩形区域中心的 X 坐标
    """

def GetRectCenterY(whichRect: rect) -> float:
    """
    获取矩形区域中心的 Y 坐标
    """

def GetRectMinX(whichRect: rect) -> float:
    """
    获取矩形区域最小 X 坐标
    """

def GetRectMinY(whichRect: rect) -> float:
    """
    获取矩形区域最小 Y 坐标
    """

def GetRectMaxX(whichRect: rect) -> float:
    """
    获取矩形区域最大 X 坐标
    """

def GetRectMaxY(whichRect: rect) -> float:
    """
    获取矩形区域最大 Y 坐标
    """

def CreateRegion() -> region:
    """
    新建不规则区域
    """

def RemoveRegion(whichRegion: region) -> None:
    """
    删除指定不规则区域
    """

def RegionAddRect(whichRegion: region, r: rect) -> None:
    """
    在指定不规则区域添加矩形区域
    """

def RegionClearRect(whichRegion: region, r: rect) -> None:
    """
    移除指定不规则区域的矩形区域
    """

def RegionAddCell(whichRegion: region, x: float, y: float) -> None:
    """
    在指定不规则区域添加坐标
    """

def RegionAddCellAtLoc(whichRegion: region, whichLocation: location) -> None:
    """
    在指定不规则区域添加点
    """

def RegionClearCell(whichRegion: region, x: float, y: float) -> None:
    """
    移除指定不规则区域的坐标
    """

def RegionClearCellAtLoc(whichRegion: region, whichLocation: location) -> None:
    """
    移除指定不规则区域的点
    """

def Location(x: float, y: float) -> location:
    """
    转换坐标为点
    """

def RemoveLocation(whichLocation: location) -> None:
    """
    清除点
    """

def MoveLocation(whichLocation: location, newX: float, newY: float) -> None:
    """
    移动点到指定坐标
    """

def GetLocationX(whichLocation: location) -> float:
    """
    获取点 X 坐标
    """

def GetLocationY(whichLocation: location) -> float:
    """
    获取点 Y 坐标
    """

def GetLocationZ(whichLocation: location) -> float:
    """
    获取点 Z 坐标（高度）(异步)
    """

def IsUnitInRegion(whichRegion: region, whichUnit: unit) -> bool:
    """
    查询单位是否在不规则区域内
    """

def IsPointInRegion(whichRegion: region, x: float, y: float) -> bool:
    """
    查询坐标是否在不规则区域内
    """

def IsLocationInRegion(whichRegion: region, whichLocation: location) -> bool:
    """
    查询点是否在不规则区域内
    """

def GetWorldBounds() -> rect:
    """
    获取完整地图区域(包括边界)
    """

def CreateTrigger() -> trigger:
    """
    新建触发器
    """

def DestroyTrigger(whichTrigger: trigger) -> None:
    """
    销毁触发器
    """

def ResetTrigger(whichTrigger: trigger) -> None:
    """
    重置触发器
    """

def EnableTrigger(whichTrigger: trigger) -> None:
    """
    打开触发器
    """

def DisableTrigger(whichTrigger: trigger) -> None:
    """
    关闭触发器
    """

def IsTriggerEnabled(whichTrigger: trigger) -> bool:
    """
    查询触发器是否打开
    """

def TriggerWaitOnSleeps(whichTrigger: trigger, flag: bool) -> None:
    """
    挂起触发器
    """

def IsTriggerWaitOnSleeps(whichTrigger: trigger) -> bool:
    """
    查询触发器是否挂起
    """

def GetFilterUnit() -> unit:
    """
    获取匹配的单位
    """

def GetEnumUnit() -> unit:
    """
    获取选取的单位
    """

def GetFilterDestructable() -> destructable:
    """
    获取匹配的可破坏物
    """

def GetEnumDestructable() -> destructable:
    """
    获取选取的可破坏物
    """

def GetFilterItem() -> item:
    """
    获取匹配的物品
    """

def GetEnumItem() -> item:
    """
    获取选取的物品
    """

def GetFilterPlayer() -> player:
    """
    获取匹配的玩家
    """

def GetEnumPlayer() -> player:
    """
    获取选取的玩家
    """

def GetTriggeringTrigger() -> trigger:
    """
    获取当前触发的触发器
    """

def GetTriggerEventId() -> eventid:
    """
    获取触发器事件ID
    """

def GetTriggerEvalCount(whichTrigger: trigger) -> int:
    """
    获取触发器赋值次数
    """

def GetTriggerExecCount(whichTrigger: trigger) -> int:
    """
    获取触发器运行次数
    """

def ExecuteFunc(funcName: str) -> None:
    """
    运行函数
    """

def And(operandA: boolexpr, operandB: boolexpr) -> boolexpr:
    """
    和
    """

def Or(operandA: boolexpr, operandB: boolexpr) -> boolexpr:
    """
    或
    """

def Not(operand: boolexpr) -> boolexpr:
    """
    非
    """

def Condition(func: code) -> conditionfunc:
    """
    条件方法
    """

def DestroyCondition(c: conditionfunc) -> None:
    """
    销毁条件方法
    """

def Filter(func: code) -> filterfunc:
    """
    过滤方法
    使用后需用DestroyFilter排泄
    """

def DestroyFilter(f: filterfunc) -> None:
    """
    销毁过滤方法
    """

def DestroyBoolExpr(e: boolexpr) -> None:
    """
    销毁条件表达式
    """

def TriggerRegisterVariableEvent(whichTrigger: trigger, varName: str, opcode: limitop, limitval: float) -> event:
    """
    触发器登记变量事件
    """

def TriggerRegisterTimerEvent(whichTrigger: trigger, timeout: float, periodic: bool) -> event:
    """
    
    """

def TriggerRegisterTimerExpireEvent(whichTrigger: trigger, t: timer) -> event:
    """
    
    """

def TriggerRegisterGameStateEvent(whichTrigger: trigger, whichState: gamestate, opcode: limitop, limitval: float) -> event:
    """
    
    """

def TriggerRegisterDialogEvent(whichTrigger: trigger, whichDialog: dialog) -> event:
    """
    
    """

def TriggerRegisterDialogButtonEvent(whichTrigger: trigger, whichButton: button) -> event:
    """
    
    """

def GetEventGameState() -> gamestate:
    """
    
    """

def TriggerRegisterGameEvent(whichTrigger: trigger, whichGameEvent: gameevent) -> event:
    """
    
    """

def GetWinningPlayer() -> player:
    """
    
    """

def TriggerRegisterEnterRegion(whichTrigger: trigger, whichRegion: region, filter: boolexpr) -> event:
    """
    
    """

def GetTriggeringRegion() -> region:
    """
    
    """

def GetEnteringUnit() -> unit:
    """
    
    """

def TriggerRegisterLeaveRegion(whichTrigger: trigger, whichRegion: region, filter: boolexpr) -> event:
    """
    
    """

def GetLeavingUnit() -> unit:
    """
    
    """

def TriggerRegisterTrackableHitEvent(whichTrigger: trigger, t: trackable) -> event:
    """
    
    """

def TriggerRegisterTrackableTrackEvent(whichTrigger: trigger, t: trackable) -> event:
    """
    
    """

def GetTriggeringTrackable() -> trackable:
    """
    
    """

def GetClickedButton() -> button:
    """
    
    """

def GetClickedDialog() -> dialog:
    """
    
    """

def GetTournamentFinishSoonTimeRemaining() -> float:
    """
    
    """

def GetTournamentFinishNowRule() -> int:
    """
    
    """

def GetTournamentFinishNowPlayer() -> player:
    """
    
    """

def GetTournamentScore(whichPlayer: player) -> int:
    """
    
    """

def GetSaveBasicFilename() -> str:
    """
    
    """

def TriggerRegisterPlayerEvent(whichTrigger: trigger, whichPlayer: player, whichPlayerEvent: playerevent) -> event:
    """
    
    """

def GetTriggerPlayer() -> player:
    """
    
    """

def TriggerRegisterPlayerUnitEvent(whichTrigger: trigger, whichPlayer: player, whichPlayerUnitEvent: playerunitevent, filter: Optional[boolexpr]) -> event:
    """
    
    """

def GetLevelingUnit() -> unit:
    """
    
    """

def GetLearningUnit() -> unit:
    """
    
    """

def GetLearnedSkill() -> int:
    """
    
    """

def GetLearnedSkillLevel() -> int:
    """
    
    """

def GetRevivableUnit() -> unit:
    """
    
    """

def GetRevivingUnit() -> unit:
    """
    
    """

def GetAttacker() -> unit:
    """
    
    """

def GetRescuer() -> unit:
    """
    
    """

def GetDyingUnit() -> unit:
    """
    
    """

def GetKillingUnit() -> unit:
    """
    
    """

def GetDecayingUnit() -> unit:
    """
    
    """

def GetConstructingStructure() -> unit:
    """
    
    """

def GetCancelledStructure() -> unit:
    """
    
    """

def GetConstructedStructure() -> unit:
    """
    
    """

def GetResearchingUnit() -> unit:
    """
    
    """

def GetResearched() -> int:
    """
    
    """

def GetTrainedUnitType() -> int:
    """
    
    """

def GetTrainedUnit() -> unit:
    """
    
    """

def GetDetectedUnit() -> unit:
    """
    
    """

def GetSummoningUnit() -> unit:
    """
    
    """

def GetSummonedUnit() -> unit:
    """
    
    """

def GetTransportUnit() -> unit:
    """
    
    """

def GetLoadedUnit() -> unit:
    """
    
    """

def GetSellingUnit() -> unit:
    """
    
    """

def GetSoldUnit() -> unit:
    """
    
    """

def GetBuyingUnit() -> unit:
    """
    
    """

def GetSoldItem() -> item:
    """
    
    """

def GetChangingUnit() -> unit:
    """
    
    """

def GetChangingUnitPrevOwner() -> player:
    """
    
    """

def GetManipulatingUnit() -> unit:
    """
    
    """

def GetManipulatedItem() -> item:
    """
    
    """

def GetOrderedUnit() -> unit:
    """
    
    """

def GetIssuedOrderId() -> int:
    """
    
    """

def GetOrderPointX() -> float:
    """
    
    """

def GetOrderPointY() -> float:
    """
    
    """

def GetOrderPointLoc() -> location:
    """
    
    """

def GetOrderTarget() -> widget:
    """
    
    """

def GetOrderTargetDestructable() -> destructable:
    """
    
    """

def GetOrderTargetItem() -> item:
    """
    
    """

def GetOrderTargetUnit() -> unit:
    """
    
    """

def GetSpellAbilityUnit() -> unit:
    """
    
    """

def GetSpellAbilityId() -> int:
    """
    
    """

def GetSpellAbility() -> ability:
    """
    
    """

def GetSpellTargetLoc() -> location:
    """
    
    """

def GetSpellTargetX() -> float:
    """
    
    """

def GetSpellTargetY() -> float:
    """
    
    """

def GetSpellTargetDestructable() -> destructable:
    """
    
    """

def GetSpellTargetItem() -> item:
    """
    
    """

def GetSpellTargetUnit() -> unit:
    """
    
    """

def TriggerRegisterPlayerAllianceChange(whichTrigger: trigger, whichPlayer: player, whichAlliance: alliancetype) -> event:
    """
    
    """

def TriggerRegisterPlayerStateEvent(whichTrigger: trigger, whichPlayer: player, whichState: playerstate, opcode: limitop, limitval: float) -> event:
    """
    
    """

def GetEventPlayerState() -> playerstate:
    """
    
    """

def TriggerRegisterPlayerChatEvent(whichTrigger: trigger, whichPlayer: player, chatMessageToDetect: str, exactMatchOnly: bool) -> event:
    """
    
    """

def GetEventPlayerChatString() -> str:
    """
    
    """

def GetEventPlayerChatStringMatched() -> str:
    """
    
    """

def TriggerRegisterDeathEvent(whichTrigger: trigger, whichWidget: widget) -> event:
    """
    
    """

def GetTriggerUnit() -> unit:
    """
    
    """

def TriggerRegisterUnitStateEvent(whichTrigger: trigger, whichUnit: unit, whichState: unitstate, opcode: limitop, limitval: float) -> event:
    """
    
    """

def GetEventUnitState() -> unitstate:
    """
    
    """

def TriggerRegisterUnitEvent(whichTrigger: trigger, whichUnit: unit, whichEvent: unitevent) -> event:
    """
    
    """

def GetEventDamage() -> float:
    """
    
    """

def GetEventDamageSource() -> unit:
    """
    
    """

def GetEventDetectingPlayer() -> player:
    """
    
    """

def TriggerRegisterFilterUnitEvent(whichTrigger: trigger, whichUnit: unit, whichEvent: unitevent, filter: boolexpr) -> event:
    """
    
    """

def GetEventTargetUnit() -> unit:
    """
    
    """

def TriggerRegisterUnitInRange(whichTrigger: trigger, whichUnit: unit, range: float, filter: boolexpr) -> event:
    """
    
    """

def TriggerAddCondition(whichTrigger: trigger, condition: boolexpr) -> triggercondition:
    """
    
    """

def TriggerRemoveCondition(whichTrigger: trigger, whichCondition: triggercondition) -> None:
    """
    
    """

def TriggerClearConditions(whichTrigger: trigger) -> None:
    """
    
    """

def TriggerAddAction(whichTrigger: trigger, actionFunc: code) -> triggeraction:
    """
    
    """

def TriggerRemoveAction(whichTrigger: trigger, whichAction: triggeraction) -> None:
    """
    
    """

def TriggerClearActions(whichTrigger: trigger) -> None:
    """
    
    """

def TriggerSleepAction(timeout: float) -> None:
    """
    
    """

def TriggerWaitForSound(s: sound, offset: float) -> None:
    """
    
    """

def TriggerEvaluate(whichTrigger: trigger) -> bool:
    """
    
    """

def TriggerExecute(whichTrigger: trigger) -> None:
    """
    
    """

def TriggerExecuteWait(whichTrigger: trigger) -> None:
    """
    
    """

def TriggerSyncStart() -> None:
    """
    
    """

def TriggerSyncReady() -> None:
    """
    
    """

def GetWidgetLife(whichWidget: widget) -> float:
    """
    
    """

def SetWidgetLife(whichWidget: widget, newLife: float) -> None:
    """
    
    """

def GetWidgetX(whichWidget: widget) -> float:
    """
    
    """

def GetWidgetY(whichWidget: widget) -> float:
    """
    
    """

def GetTriggerWidget() -> widget:
    """
    
    """

def CreateDestructable(objectid: int, x: float, y: float, face: float, scale: float, variation: int) -> destructable:
    """
    
    """

def CreateDestructableZ(objectid: int, x: float, y: float, z: float, face: float, scale: float, variation: int) -> destructable:
    """
    
    """

def CreateDeadDestructable(objectid: int, x: float, y: float, face: float, scale: float, variation: int) -> destructable:
    """
    
    """

def CreateDeadDestructableZ(objectid: int, x: float, y: float, z: float, face: float, scale: float, variation: int) -> destructable:
    """
    
    """

def RemoveDestructable(d: destructable) -> None:
    """
    
    """

def KillDestructable(d: destructable) -> None:
    """
    
    """

def SetDestructableInvulnerable(d: destructable, flag: bool) -> None:
    """
    
    """

def IsDestructableInvulnerable(d: destructable) -> bool:
    """
    
    """

def EnumDestructablesInRect(r: rect, filter: boolexpr, actionFunc: code) -> None:
    """
    
    """

def GetDestructableTypeId(d: destructable) -> int:
    """
    
    """

def GetDestructableX(d: destructable) -> float:
    """
    
    """

def GetDestructableY(d: destructable) -> float:
    """
    
    """

def SetDestructableLife(d: destructable, life: float) -> None:
    """
    
    """

def GetDestructableLife(d: destructable) -> float:
    """
    
    """

def SetDestructableMaxLife(d: destructable, max: float) -> None:
    """
    
    """

def GetDestructableMaxLife(d: destructable) -> float:
    """
    
    """

def DestructableRestoreLife(d: destructable, life: float, birth: bool) -> None:
    """
    
    """

def QueueDestructableAnimation(d: destructable, whichAnimation: str) -> None:
    """
    
    """

def SetDestructableAnimation(d: destructable, whichAnimation: str) -> None:
    """
    
    """

def SetDestructableAnimationSpeed(d: destructable, speedFactor: float) -> None:
    """
    
    """

def ShowDestructable(d: destructable, flag: bool) -> None:
    """
    
    """

def GetDestructableOccluderHeight(d: destructable) -> float:
    """
    
    """

def SetDestructableOccluderHeight(d: destructable, height: float) -> None:
    """
    
    """

def GetDestructableName(d: destructable) -> str:
    """
    
    """

def GetTriggerDestructable() -> destructable:
    """
    
    """

def CreateItem(itemid: int, x: float, y: float) -> item:
    """
    
    """

def RemoveItem(whichItem: item) -> None:
    """
    
    """

def GetItemPlayer(whichItem: item) -> player:
    """
    
    """

def GetItemTypeId(i: item) -> int:
    """
    
    """

def GetItemX(i: item) -> float:
    """
    
    """

def GetItemY(i: item) -> float:
    """
    
    """

def SetItemPosition(i: item, x: float, y: float) -> None:
    """
    
    """

def SetItemDropOnDeath(whichItem: item, flag: bool) -> None:
    """
    
    """

def SetItemDroppable(i: item, flag: bool) -> None:
    """
    
    """

def SetItemPawnable(i: item, flag: bool) -> None:
    """
    
    """

def SetItemPlayer(whichItem: item, whichPlayer: player, changeColor: bool) -> None:
    """
    
    """

def SetItemInvulnerable(whichItem: item, flag: bool) -> None:
    """
    
    """

def IsItemInvulnerable(whichItem: item) -> bool:
    """
    
    """

def SetItemVisible(whichItem: item, show: bool) -> None:
    """
    
    """

def IsItemVisible(whichItem: item) -> bool:
    """
    
    """

def IsItemOwned(whichItem: item) -> bool:
    """
    
    """

def IsItemPowerup(whichItem: item) -> bool:
    """
    
    """

def IsItemSellable(whichItem: item) -> bool:
    """
    
    """

def IsItemPawnable(whichItem: item) -> bool:
    """
    
    """

def IsItemIdPowerup(itemId: int) -> bool:
    """
    
    """

def IsItemIdSellable(itemId: int) -> bool:
    """
    
    """

def IsItemIdPawnable(itemId: int) -> bool:
    """
    
    """

def EnumItemsInRect(r: rect, filter: boolexpr, actionFunc: code) -> None:
    """
    
    """

def GetItemLevel(whichItem: item) -> int:
    """
    
    """

def GetItemType(whichItem: item) -> itemtype:
    """
    
    """

def SetItemDropID(whichItem: item, unitId: int) -> None:
    """
    
    """

def GetItemName(whichItem: item) -> str:
    """
    
    """

def GetItemCharges(whichItem: item) -> int:
    """
    
    """

def SetItemCharges(whichItem: item, charges: int) -> None:
    """
    
    """

def GetItemUserData(whichItem: item) -> int:
    """
    
    """

def SetItemUserData(whichItem: item, data: int) -> None:
    """
    
    """

def CreateUnit(id: player, unitid: int, x: float, y: float, face: float) -> unit:
    """
    
    """

def CreateUnitByName(whichPlayer: player, unitname: str, x: float, y: float, face: float) -> unit:
    """
    
    """

def CreateUnitAtLoc(id: player, unitid: int, whichLocation: location, face: float) -> unit:
    """
    
    """

def CreateUnitAtLocByName(id: player, unitname: str, whichLocation: location, face: float) -> unit:
    """
    
    """

def CreateCorpse(whichPlayer: player, unitid: int, x: float, y: float, face: float) -> unit:
    """
    
    """

def KillUnit(whichUnit: unit) -> None:
    """
    
    """

def RemoveUnit(whichUnit: unit) -> None:
    """
    
    """

def ShowUnit(whichUnit: unit, show: bool) -> None:
    """
    
    """

def SetUnitState(whichUnit: unit, whichUnitState: unitstate, newVal: float) -> None:
    """
    
    """

def SetUnitX(whichUnit: unit, newX: float) -> None:
    """
    
    """

def SetUnitY(whichUnit: unit, newY: float) -> None:
    """
    
    """

def SetUnitPosition(whichUnit: unit, newX: float, newY: float) -> None:
    """
    
    """

def SetUnitPositionLoc(whichUnit: unit, whichLocation: location) -> None:
    """
    
    """

def SetUnitFacing(whichUnit: unit, facingAngle: float) -> None:
    """
    
    """

def SetUnitFacingTimed(whichUnit: unit, facingAngle: float, duration: float) -> None:
    """
    
    """

def SetUnitMoveSpeed(whichUnit: unit, newSpeed: float) -> None:
    """
    
    """

def SetUnitFlyHeight(whichUnit: unit, newHeight: float, rate: float) -> None:
    """
    
    """

def SetUnitTurnSpeed(whichUnit: unit, newTurnSpeed: float) -> None:
    """
    
    """

def SetUnitPropWindow(whichUnit: unit, newPropWindowAngle: float) -> None:
    """
    
    """

def SetUnitAcquireRange(whichUnit: unit, newAcquireRange: float) -> None:
    """
    
    """

def SetUnitCreepGuard(whichUnit: unit, creepGuard: bool) -> None:
    """
    
    """

def GetUnitAcquireRange(whichUnit: unit) -> float:
    """
    
    """

def GetUnitTurnSpeed(whichUnit: unit) -> float:
    """
    
    """

def GetUnitPropWindow(whichUnit: unit) -> float:
    """
    
    """

def GetUnitFlyHeight(whichUnit: unit) -> float:
    """
    
    """

def GetUnitDefaultAcquireRange(whichUnit: unit) -> float:
    """
    
    """

def GetUnitDefaultTurnSpeed(whichUnit: unit) -> float:
    """
    
    """

def GetUnitDefaultPropWindow(whichUnit: unit) -> float:
    """
    
    """

def GetUnitDefaultFlyHeight(whichUnit: unit) -> float:
    """
    
    """

def SetUnitOwner(whichUnit: unit, whichPlayer: player, changeColor: bool) -> None:
    """
    
    """

def SetUnitColor(whichUnit: unit, whichColor: playercolor) -> None:
    """
    
    """

def SetUnitScale(whichUnit: unit, scaleX: float, scaleY: float, scaleZ: float) -> None:
    """
    
    """

def SetUnitTimeScale(whichUnit: unit, timeScale: float) -> None:
    """
    
    """

def SetUnitBlendTime(whichUnit: unit, blendTime: float) -> None:
    """
    
    """

def SetUnitVertexColor(whichUnit: unit, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def QueueUnitAnimation(whichUnit: unit, whichAnimation: str) -> None:
    """
    
    """

def SetUnitAnimation(whichUnit: unit, whichAnimation: str) -> None:
    """
    
    """

def SetUnitAnimationByIndex(whichUnit: unit, whichAnimation: int) -> None:
    """
    
    """

def SetUnitAnimationWithRarity(whichUnit: unit, whichAnimation: str, rarity: raritycontrol) -> None:
    """
    
    """

def AddUnitAnimationProperties(whichUnit: unit, animProperties: str, add: bool) -> None:
    """
    
    """

def SetUnitLookAt(whichUnit: unit, whichBone: str, lookAtTarget: unit, offsetX: float, offsetY: float, offsetZ: float) -> None:
    """
    
    """

def ResetUnitLookAt(whichUnit: unit) -> None:
    """
    
    """

def SetUnitRescuable(whichUnit: unit, byWhichPlayer: player, flag: bool) -> None:
    """
    
    """

def SetUnitRescueRange(whichUnit: unit, range: float) -> None:
    """
    
    """

def SetHeroStr(whichHero: unit, newStr: int, permanent: bool) -> None:
    """
    
    """

def SetHeroAgi(whichHero: unit, newAgi: int, permanent: bool) -> None:
    """
    
    """

def SetHeroInt(whichHero: unit, newInt: int, permanent: bool) -> None:
    """
    
    """

def GetHeroStr(whichHero: unit, includeBonuses: bool) -> int:
    """
    
    """

def GetHeroAgi(whichHero: unit, includeBonuses: bool) -> int:
    """
    
    """

def GetHeroInt(whichHero: unit, includeBonuses: bool) -> int:
    """
    
    """

def UnitStripHeroLevel(whichHero: unit, howManyLevels: int) -> bool:
    """
    
    """

def GetHeroXP(whichHero: unit) -> int:
    """
    
    """

def SetHeroXP(whichHero: unit, newXpVal: int, showEyeCandy: bool) -> None:
    """
    
    """

def GetHeroSkillPoints(whichHero: unit) -> int:
    """
    
    """

def UnitModifySkillPoints(whichHero: unit, skillPointDelta: int) -> bool:
    """
    
    """

def AddHeroXP(whichHero: unit, xpToAdd: int, showEyeCandy: bool) -> None:
    """
    
    """

def SetHeroLevel(whichHero: unit, level: int, showEyeCandy: bool) -> None:
    """
    
    """

def GetHeroLevel(whichHero: unit) -> int:
    """
    
    """

def GetUnitLevel(whichUnit: unit) -> int:
    """
    
    """

def GetHeroProperName(whichHero: unit) -> str:
    """
    
    """

def SuspendHeroXP(whichHero: unit, flag: bool) -> None:
    """
    
    """

def IsSuspendedXP(whichHero: unit) -> bool:
    """
    
    """

def SelectHeroSkill(whichHero: unit, abilcode: int) -> None:
    """
    
    """

def GetUnitAbilityLevel(whichUnit: unit, abilcode: int) -> int:
    """
    
    """

def DecUnitAbilityLevel(whichUnit: unit, abilcode: int) -> int:
    """
    
    """

def IncUnitAbilityLevel(whichUnit: unit, abilcode: int) -> int:
    """
    
    """

def SetUnitAbilityLevel(whichUnit: unit, abilcode: int, level: int) -> int:
    """
    
    """

def ReviveHero(whichHero: unit, x: float, y: float, doEyecandy: bool) -> bool:
    """
    
    """

def ReviveHeroLoc(whichHero: unit, loc: location, doEyecandy: bool) -> bool:
    """
    
    """

def SetUnitExploded(whichUnit: unit, exploded: bool) -> None:
    """
    
    """

def SetUnitInvulnerable(whichUnit: unit, flag: bool) -> None:
    """
    
    """

def PauseUnit(whichUnit: unit, flag: bool) -> None:
    """
    
    """

def IsUnitPaused(whichHero: unit) -> bool:
    """
    
    """

def SetUnitPathing(whichUnit: unit, flag: bool) -> None:
    """
    
    """

def ClearSelection() -> None:
    """
    
    """

def SelectUnit(whichUnit: unit, flag: bool) -> None:
    """
    
    """

def GetUnitPointValue(whichUnit: unit) -> int:
    """
    
    """

def GetUnitPointValueByType(unitType: int) -> int:
    """
    
    """

def UnitAddItem(whichUnit: unit, whichItem: item) -> bool:
    """
    
    """

def UnitAddItemById(whichUnit: unit, itemId: int) -> item:
    """
    
    """

def UnitAddItemToSlotById(whichUnit: unit, itemId: int, itemSlot: int) -> bool:
    """
    
    """

def UnitRemoveItem(whichUnit: unit, whichItem: item) -> None:
    """
    
    """

def UnitRemoveItemFromSlot(whichUnit: unit, itemSlot: int) -> item:
    """
    
    """

def UnitHasItem(whichUnit: unit, whichItem: item) -> bool:
    """
    
    """

def UnitItemInSlot(whichUnit: unit, itemSlot: int) -> item:
    """
    
    """

def UnitInventorySize(whichUnit: unit) -> int:
    """
    
    """

def UnitDropItemPoint(whichUnit: unit, whichItem: item, x: float, y: float) -> bool:
    """
    
    """

def UnitDropItemSlot(whichUnit: unit, whichItem: item, slot: int) -> bool:
    """
    
    """

def UnitDropItemTarget(whichUnit: unit, whichItem: item, target: widget) -> bool:
    """
    
    """

def UnitUseItem(whichUnit: unit, whichItem: item) -> bool:
    """
    
    """

def UnitUseItemPoint(whichUnit: unit, whichItem: item, x: float, y: float) -> bool:
    """
    
    """

def UnitUseItemTarget(whichUnit: unit, whichItem: item, target: widget) -> bool:
    """
    
    """

def GetUnitX(whichUnit: unit) -> float:
    """
    
    """

def GetUnitY(whichUnit: unit) -> float:
    """
    
    """

def GetUnitLoc(whichUnit: unit) -> location:
    """
    
    """

def GetUnitFacing(whichUnit: unit) -> float:
    """
    
    """

def GetUnitMoveSpeed(whichUnit: unit) -> float:
    """
    
    """

def GetUnitDefaultMoveSpeed(whichUnit: unit) -> float:
    """
    
    """

def GetUnitState(whichUnit: unit, whichUnitState: unitstate) -> float:
    """
    
    """

def GetOwningPlayer(whichUnit: unit) -> player:
    """
    
    """

def GetUnitTypeId(whichUnit: unit) -> int:
    """
    
    """

def GetUnitRace(whichUnit: unit) -> race:
    """
    
    """

def GetUnitName(whichUnit: unit) -> str:
    """
    
    """

def GetUnitFoodUsed(whichUnit: unit) -> int:
    """
    
    """

def GetUnitFoodMade(whichUnit: unit) -> int:
    """
    
    """

def GetFoodMade(unitId: int) -> int:
    """
    
    """

def GetFoodUsed(unitId: int) -> int:
    """
    
    """

def SetUnitUseFood(whichUnit: unit, useFood: bool) -> None:
    """
    
    """

def GetUnitRallyPoint(whichUnit: unit) -> location:
    """
    
    """

def GetUnitRallyUnit(whichUnit: unit) -> unit:
    """
    
    """

def GetUnitRallyDestructable(whichUnit: unit) -> destructable:
    """
    
    """

def IsUnitInGroup(whichUnit: unit, whichGroup: group) -> bool:
    """
    
    """

def IsUnitInForce(whichUnit: unit, whichForce: force) -> bool:
    """
    
    """

def IsUnitOwnedByPlayer(whichUnit: unit, whichPlayer: player) -> bool:
    """
    
    """

def IsUnitAlly(whichUnit: unit, whichPlayer: player) -> bool:
    """
    
    """

def IsUnitEnemy(whichUnit: unit, whichPlayer: player) -> bool:
    """
    
    """

def IsUnitVisible(whichUnit: unit, whichPlayer: player) -> bool:
    """
    
    """

def IsUnitDetected(whichUnit: unit, whichPlayer: player) -> bool:
    """
    
    """

def IsUnitInvisible(whichUnit: unit, whichPlayer: player) -> bool:
    """
    
    """

def IsUnitFogged(whichUnit: unit, whichPlayer: player) -> bool:
    """
    
    """

def IsUnitMasked(whichUnit: unit, whichPlayer: player) -> bool:
    """
    
    """

def IsUnitSelected(whichUnit: unit, whichPlayer: player) -> bool:
    """
    
    """

def IsUnitRace(whichUnit: unit, whichRace: race) -> bool:
    """
    
    """

def IsUnitType(whichUnit: unit, whichUnitType: unittype) -> bool:
    """
    
    """

def IsUnit(whichUnit: unit, whichSpecifiedUnit: unit) -> bool:
    """
    
    """

def IsUnitInRange(whichUnit: unit, otherUnit: unit, distance: float) -> bool:
    """
    
    """

def IsUnitInRangeXY(whichUnit: unit, x: float, y: float, distance: float) -> bool:
    """
    
    """

def IsUnitInRangeLoc(whichUnit: unit, whichLocation: location, distance: float) -> bool:
    """
    
    """

def IsUnitHidden(whichUnit: unit) -> bool:
    """
    
    """

def IsUnitIllusion(whichUnit: unit) -> bool:
    """
    
    """

def IsUnitInTransport(whichUnit: unit, whichTransport: unit) -> bool:
    """
    
    """

def IsUnitLoaded(whichUnit: unit) -> bool:
    """
    
    """

def IsHeroUnitId(unitId: int) -> bool:
    """
    
    """

def IsUnitIdType(unitId: int, whichUnitType: unittype) -> bool:
    """
    
    """

def UnitShareVision(whichUnit: unit, whichPlayer: player, share: bool) -> None:
    """
    
    """

def UnitSuspendDecay(whichUnit: unit, suspend: bool) -> None:
    """
    
    """

def UnitAddType(whichUnit: unit, whichUnitType: unittype) -> bool:
    """
    
    """

def UnitRemoveType(whichUnit: unit, whichUnitType: unittype) -> bool:
    """
    
    """

def UnitAddAbility(whichUnit: unit, abilityId: int) -> bool:
    """
    
    """

def UnitRemoveAbility(whichUnit: unit, abilityId: int) -> bool:
    """
    
    """

def UnitMakeAbilityPermanent(whichUnit: unit, permanent: bool, abilityId: int) -> bool:
    """
    
    """

def UnitRemoveBuffs(whichUnit: unit, removePositive: bool, removeNegative: bool) -> None:
    """
    
    """

def UnitRemoveBuffsEx(whichUnit: unit, removePositive: bool, removeNegative: bool, magic: bool, physical: bool, timedLife: bool, aura: bool, autoDispel: bool) -> None:
    """
    
    """

def UnitHasBuffsEx(whichUnit: unit, removePositive: bool, removeNegative: bool, magic: bool, physical: bool, timedLife: bool, aura: bool, autoDispel: bool) -> bool:
    """
    
    """

def UnitCountBuffsEx(whichUnit: unit, removePositive: bool, removeNegative: bool, magic: bool, physical: bool, timedLife: bool, aura: bool, autoDispel: bool) -> int:
    """
    
    """

def UnitAddSleep(whichUnit: unit, add: bool) -> None:
    """
    
    """

def UnitCanSleep(whichUnit: unit) -> bool:
    """
    
    """

def UnitAddSleepPerm(whichUnit: unit, add: bool) -> None:
    """
    
    """

def UnitCanSleepPerm(whichUnit: unit) -> bool:
    """
    
    """

def UnitIsSleeping(whichUnit: unit) -> bool:
    """
    
    """

def UnitWakeUp(whichUnit: unit) -> None:
    """
    
    """

def UnitApplyTimedLife(whichUnit: unit, buffId: int, duration: float) -> None:
    """
    
    """

def UnitIgnoreAlarm(whichUnit: unit, flag: bool) -> bool:
    """
    
    """

def UnitIgnoreAlarmToggled(whichUnit: unit) -> bool:
    """
    
    """

def UnitResetCooldown(whichUnit: unit) -> None:
    """
    
    """

def UnitSetConstructionProgress(whichUnit: unit, constructionPercentage: int) -> None:
    """
    
    """

def UnitSetUpgradeProgress(whichUnit: unit, upgradePercentage: int) -> None:
    """
    
    """

def UnitPauseTimedLife(whichUnit: unit, flag: bool) -> None:
    """
    
    """

def UnitSetUsesAltIcon(whichUnit: unit, flag: bool) -> None:
    """
    
    """

def UnitDamagePoint(whichUnit: unit, delay: float, radius: float, x: float, y: float, amount: float, attack: bool, ranged: bool, attackType: attacktype, damageType: damagetype, weaponType: weapontype) -> bool:
    """
    
    """

def UnitDamageTarget(whichUnit: unit, target: widget, amount: float, attack: bool, ranged: bool, attackType: attacktype, damageType: damagetype, weaponType: weapontype) -> bool:
    """
    
    """

def IssueImmediateOrder(whichUnit: unit, order: str) -> bool:
    """
    
    """

def IssueImmediateOrderById(whichUnit: unit, order: int) -> bool:
    """
    
    """

def IssuePointOrder(whichUnit: unit, order: str, x: float, y: float) -> bool:
    """
    
    """

def IssuePointOrderLoc(whichUnit: unit, order: str, whichLocation: location) -> bool:
    """
    
    """

def IssuePointOrderById(whichUnit: unit, order: int, x: float, y: float) -> bool:
    """
    
    """

def IssuePointOrderByIdLoc(whichUnit: unit, order: int, whichLocation: location) -> bool:
    """
    
    """

def IssueTargetOrder(whichUnit: unit, order: str, targetWidget: widget) -> bool:
    """
    
    """

def IssueTargetOrderById(whichUnit: unit, order: int, targetWidget: widget) -> bool:
    """
    
    """

def IssueInstantPointOrder(whichUnit: unit, order: str, x: float, y: float, instantTargetWidget: widget) -> bool:
    """
    
    """

def IssueInstantPointOrderById(whichUnit: unit, order: int, x: float, y: float, instantTargetWidget: widget) -> bool:
    """
    
    """

def IssueInstantTargetOrder(whichUnit: unit, order: str, targetWidget: widget, instantTargetWidget: widget) -> bool:
    """
    
    """

def IssueInstantTargetOrderById(whichUnit: unit, order: int, targetWidget: widget, instantTargetWidget: widget) -> bool:
    """
    
    """

def IssueBuildOrder(whichPeon: unit, unitToBuild: str, x: float, y: float) -> bool:
    """
    
    """

def IssueBuildOrderById(whichPeon: unit, unitId: int, x: float, y: float) -> bool:
    """
    
    """

def IssueNeutralImmediateOrder(forWhichPlayer: player, neutralStructure: unit, unitToBuild: str) -> bool:
    """
    
    """

def IssueNeutralImmediateOrderById(forWhichPlayer: player, neutralStructure: unit, unitId: int) -> bool:
    """
    
    """

def IssueNeutralPointOrder(forWhichPlayer: player, neutralStructure: unit, unitToBuild: str, x: float, y: float) -> bool:
    """
    
    """

def IssueNeutralPointOrderById(forWhichPlayer: player, neutralStructure: unit, unitId: int, x: float, y: float) -> bool:
    """
    
    """

def IssueNeutralTargetOrder(forWhichPlayer: player, neutralStructure: unit, unitToBuild: str, target: widget) -> bool:
    """
    
    """

def IssueNeutralTargetOrderById(forWhichPlayer: player, neutralStructure: unit, unitId: int, target: widget) -> bool:
    """
    
    """

def GetUnitCurrentOrder(whichUnit: unit) -> int:
    """
    
    """

def SetResourceAmount(whichUnit: unit, amount: int) -> None:
    """
    
    """

def AddResourceAmount(whichUnit: unit, amount: int) -> None:
    """
    
    """

def GetResourceAmount(whichUnit: unit) -> int:
    """
    
    """

def WaygateGetDestinationX(waygate: unit) -> float:
    """
    
    """

def WaygateGetDestinationY(waygate: unit) -> float:
    """
    
    """

def WaygateSetDestination(waygate: unit, x: float, y: float) -> None:
    """
    
    """

def WaygateActivate(waygate: unit, activate: bool) -> None:
    """
    
    """

def WaygateIsActive(waygate: unit) -> bool:
    """
    
    """

def AddItemToAllStock(itemId: int, currentStock: int, stockMax: int) -> None:
    """
    
    """

def AddItemToStock(whichUnit: unit, itemId: int, currentStock: int, stockMax: int) -> None:
    """
    
    """

def AddUnitToAllStock(unitId: int, currentStock: int, stockMax: int) -> None:
    """
    
    """

def AddUnitToStock(whichUnit: unit, unitId: int, currentStock: int, stockMax: int) -> None:
    """
    
    """

def RemoveItemFromAllStock(itemId: int) -> None:
    """
    
    """

def RemoveItemFromStock(whichUnit: unit, itemId: int) -> None:
    """
    
    """

def RemoveUnitFromAllStock(unitId: int) -> None:
    """
    
    """

def RemoveUnitFromStock(whichUnit: unit, unitId: int) -> None:
    """
    
    """

def SetAllItemTypeSlots(slots: int) -> None:
    """
    
    """

def SetAllUnitTypeSlots(slots: int) -> None:
    """
    
    """

def SetItemTypeSlots(whichUnit: unit, slots: int) -> None:
    """
    
    """

def SetUnitTypeSlots(whichUnit: unit, slots: int) -> None:
    """
    
    """

def GetUnitUserData(whichUnit: unit) -> int:
    """
    
    """

def SetUnitUserData(whichUnit: unit, data: int) -> None:
    """
    
    """

def Player(number: int) -> player:
    """
    
    """

def GetLocalPlayer() -> player:
    """
    
    """

def IsPlayerAlly(whichPlayer: player, otherPlayer: player) -> bool:
    """
    
    """

def IsPlayerEnemy(whichPlayer: player, otherPlayer: player) -> bool:
    """
    
    """

def IsPlayerInForce(whichPlayer: player, whichForce: force) -> bool:
    """
    
    """

def IsPlayerObserver(whichPlayer: player) -> bool:
    """
    
    """

def IsVisibleToPlayer(x: float, y: float, whichPlayer: player) -> bool:
    """
    
    """

def IsLocationVisibleToPlayer(whichLocation: location, whichPlayer: player) -> bool:
    """
    
    """

def IsFoggedToPlayer(x: float, y: float, whichPlayer: player) -> bool:
    """
    
    """

def IsLocationFoggedToPlayer(whichLocation: location, whichPlayer: player) -> bool:
    """
    
    """

def IsMaskedToPlayer(x: float, y: float, whichPlayer: player) -> bool:
    """
    
    """

def IsLocationMaskedToPlayer(whichLocation: location, whichPlayer: player) -> bool:
    """
    
    """

def GetPlayerRace(whichPlayer: player) -> race:
    """
    
    """

def GetPlayerId(whichPlayer: player) -> int:
    """
    
    """

def GetPlayerUnitCount(whichPlayer: player, includeIncomplete: bool) -> int:
    """
    
    """

def GetPlayerTypedUnitCount(whichPlayer: player, unitName: str, includeIncomplete: bool, includeUpgrades: bool) -> int:
    """
    
    """

def GetPlayerStructureCount(whichPlayer: player, includeIncomplete: bool) -> int:
    """
    
    """

def GetPlayerState(whichPlayer: player, whichPlayerState: playerstate) -> int:
    """
    
    """

def GetPlayerScore(whichPlayer: player, whichPlayerScore: playerscore) -> int:
    """
    
    """

def GetPlayerAlliance(sourcePlayer: player, otherPlayer: player, whichAllianceSetting: alliancetype) -> bool:
    """
    
    """

def GetPlayerHandicap(whichPlayer: player) -> float:
    """
    
    """

def GetPlayerHandicapXP(whichPlayer: player) -> float:
    """
    
    """

def SetPlayerHandicap(whichPlayer: player, handicap: float) -> None:
    """
    
    """

def SetPlayerHandicapXP(whichPlayer: player, handicap: float) -> None:
    """
    
    """

def SetPlayerTechMaxAllowed(whichPlayer: player, techid: int, maximum: int) -> None:
    """
    
    """

def GetPlayerTechMaxAllowed(whichPlayer: player, techid: int) -> int:
    """
    
    """

def AddPlayerTechResearched(whichPlayer: player, techid: int, levels: int) -> None:
    """
    
    """

def SetPlayerTechResearched(whichPlayer: player, techid: int, setToLevel: int) -> None:
    """
    
    """

def GetPlayerTechResearched(whichPlayer: player, techid: int, specificonly: bool) -> bool:
    """
    
    """

def GetPlayerTechCount(whichPlayer: player, techid: int, specificonly: bool) -> int:
    """
    
    """

def SetPlayerUnitsOwner(whichPlayer: player, newOwner: int) -> None:
    """
    
    """

def CripplePlayer(whichPlayer: player, toWhichPlayers: force, flag: bool) -> None:
    """
    
    """

def SetPlayerAbilityAvailable(whichPlayer: player, abilid: int, avail: bool) -> None:
    """
    
    """

def SetPlayerState(whichPlayer: player, whichPlayerState: playerstate, value: int) -> None:
    """
    
    """

def RemovePlayer(whichPlayer: player, gameResult: playergameresult) -> None:
    """
    
    """

def CachePlayerHeroData(whichPlayer: player) -> None:
    """
    
    """

def SetFogStateRect(forWhichPlayer: player, whichState: fogstate, where: rect, useSharedVision: bool) -> None:
    """
    
    """

def SetFogStateRadius(forWhichPlayer: player, whichState: fogstate, centerx: float, centerY: float, radius: float, useSharedVision: bool) -> None:
    """
    
    """

def SetFogStateRadiusLoc(forWhichPlayer: player, whichState: fogstate, center: location, radius: float, useSharedVision: bool) -> None:
    """
    
    """

def FogMaskEnable(enable: bool) -> None:
    """
    
    """

def IsFogMaskEnabled() -> bool:
    """
    
    """

def FogEnable(enable: bool) -> None:
    """
    
    """

def IsFogEnabled() -> bool:
    """
    
    """

def CreateFogModifierRect(forWhichPlayer: player, whichState: fogstate, where: rect, useSharedVision: bool, afterUnits: bool) -> fogmodifier:
    """
    
    """

def CreateFogModifierRadius(forWhichPlayer: player, whichState: fogstate, centerx: float, centerY: float, radius: float, useSharedVision: bool, afterUnits: bool) -> fogmodifier:
    """
    
    """

def CreateFogModifierRadiusLoc(forWhichPlayer: player, whichState: fogstate, center: location, radius: float, useSharedVision: bool, afterUnits: bool) -> fogmodifier:
    """
    
    """

def DestroyFogModifier(whichFogModifier: fogmodifier) -> None:
    """
    
    """

def FogModifierStart(whichFogModifier: fogmodifier) -> None:
    """
    
    """

def FogModifierStop(whichFogModifier: fogmodifier) -> None:
    """
    
    """

def VersionGet() -> version:
    """
    
    """

def VersionCompatible(whichVersion: version) -> bool:
    """
    
    """

def VersionSupported(whichVersion: version) -> bool:
    """
    
    """

def EndGame(doScoreScreen: bool) -> None:
    """
    
    """

def ChangeLevel(newLevel: str, doScoreScreen: bool) -> None:
    """
    
    """

def RestartGame(doScoreScreen: bool) -> None:
    """
    
    """

def ReloadGame() -> None:
    """
    
    """

def SetCampaignMenuRace(r: race) -> None:
    """
    
    """

def SetCampaignMenuRaceEx(campaignIndex: int) -> None:
    """
    
    """

def ForceCampaignSelectScreen() -> None:
    """
    
    """

def LoadGame(saveFileName: str, doScoreScreen: bool) -> None:
    """
    
    """

def SaveGame(saveFileName: str) -> None:
    """
    
    """

def RenameSaveDirectory(sourceDirName: str, destDirName: str) -> bool:
    """
    
    """

def RemoveSaveDirectory(sourceDirName: str) -> bool:
    """
    
    """

def CopySaveGame(sourceSaveName: str, destSaveName: str) -> bool:
    """
    
    """

def SaveGameExists(saveName: str) -> bool:
    """
    
    """

def SyncSelections() -> None:
    """
    
    """

def SetFloatGameState(whichFloatGameState: fgamestate, value: float) -> None:
    """
    
    """

def GetFloatGameState(whichFloatGameState: fgamestate) -> float:
    """
    
    """

def SetIntegerGameState(whichIntegerGameState: igamestate, value: int) -> None:
    """
    
    """

def GetIntegerGameState(whichIntegerGameState: igamestate) -> int:
    """
    
    """

def SetTutorialCleared(cleared: bool) -> None:
    """
    
    """

def SetMissionAvailable(campaignNumber: int, missionNumber: int, available: bool) -> None:
    """
    
    """

def SetCampaignAvailable(campaignNumber: int, available: bool) -> None:
    """
    
    """

def SetOpCinematicAvailable(campaignNumber: int, available: bool) -> None:
    """
    
    """

def SetEdCinematicAvailable(campaignNumber: int, available: bool) -> None:
    """
    
    """

def GetDefaultDifficulty() -> gamedifficulty:
    """
    
    """

def SetDefaultDifficulty(g: gamedifficulty) -> None:
    """
    
    """

def SetCustomCampaignButtonVisible(whichButton: int, visible: bool) -> None:
    """
    
    """

def GetCustomCampaignButtonVisible(whichButton: int) -> bool:
    """
    
    """

def DoNotSaveReplay() -> None:
    """
    
    """

def DialogCreate() -> dialog:
    """
    
    """

def DialogDestroy(whichDialog: dialog) -> None:
    """
    
    """

def DialogClear(whichDialog: dialog) -> None:
    """
    
    """

def DialogSetMessage(whichDialog: dialog, messageText: str) -> None:
    """
    
    """

def DialogAddButton(whichDialog: dialog, buttonText: str, hotkey: int) -> button:
    """
    
    """

def DialogAddQuitButton(whichDialog: dialog, doScoreScreen: bool, buttonText: str, hotkey: int) -> button:
    """
    
    """

def DialogDisplay(whichPlayer: player, whichDialog: dialog, flag: bool) -> None:
    """
    
    """

def ReloadGameCachesFromDisk() -> bool:
    """
    
    """

def InitGameCache(campaignFile: str) -> gamecache:
    """
    
    """

def SaveGameCache(whichCache: gamecache) -> bool:
    """
    
    """

def StoreInteger(cache: gamecache, missionKey: str, key: str, value: int) -> None:
    """
    
    """

def StoreReal(cache: gamecache, missionKey: str, key: str, value: float) -> None:
    """
    
    """

def StoreBoolean(cache: gamecache, missionKey: str, key: str, value: bool) -> None:
    """
    
    """

def StoreUnit(cache: gamecache, missionKey: str, key: str, whichUnit: unit) -> bool:
    """
    
    """

def StoreString(cache: gamecache, missionKey: str, key: str, value: str) -> bool:
    """
    
    """

def SyncStoredInteger(cache: gamecache, missionKey: str, key: str) -> None:
    """
    
    """

def SyncStoredReal(cache: gamecache, missionKey: str, key: str) -> None:
    """
    
    """

def SyncStoredBoolean(cache: gamecache, missionKey: str, key: str) -> None:
    """
    
    """

def SyncStoredUnit(cache: gamecache, missionKey: str, key: str) -> None:
    """
    
    """

def SyncStoredString(cache: gamecache, missionKey: str, key: str) -> None:
    """
    
    """

def HaveStoredInteger(cache: gamecache, missionKey: str, key: str) -> bool:
    """
    
    """

def HaveStoredReal(cache: gamecache, missionKey: str, key: str) -> bool:
    """
    
    """

def HaveStoredBoolean(cache: gamecache, missionKey: str, key: str) -> bool:
    """
    
    """

def HaveStoredUnit(cache: gamecache, missionKey: str, key: str) -> bool:
    """
    
    """

def HaveStoredString(cache: gamecache, missionKey: str, key: str) -> bool:
    """
    
    """

def FlushGameCache(cache: gamecache) -> None:
    """
    
    """

def FlushStoredMission(cache: gamecache, missionKey: str) -> None:
    """
    
    """

def FlushStoredInteger(cache: gamecache, missionKey: str, key: str) -> None:
    """
    
    """

def FlushStoredReal(cache: gamecache, missionKey: str, key: str) -> None:
    """
    
    """

def FlushStoredBoolean(cache: gamecache, missionKey: str, key: str) -> None:
    """
    
    """

def FlushStoredUnit(cache: gamecache, missionKey: str, key: str) -> None:
    """
    
    """

def FlushStoredString(cache: gamecache, missionKey: str, key: str) -> None:
    """
    
    """

def GetStoredInteger(cache: gamecache, missionKey: str, key: str) -> int:
    """
    
    """

def GetStoredReal(cache: gamecache, missionKey: str, key: str) -> float:
    """
    
    """

def GetStoredBoolean(cache: gamecache, missionKey: str, key: str) -> bool:
    """
    
    """

def GetStoredString(cache: gamecache, missionKey: str, key: str) -> str:
    """
    
    """

def RestoreUnit(cache: gamecache, missionKey: str, key: str, forWhichPlayer: player, x: float, y: float, facing: float) -> unit:
    """
    
    """

def InitHashtable() -> hashtable:
    """
    
    """

def SaveInteger(table: hashtable, parentKey: int, childKey: int, value: int) -> None:
    """
    
    """

def SaveReal(table: hashtable, parentKey: int, childKey: int, value: float) -> None:
    """
    
    """

def SaveBoolean(table: hashtable, parentKey: int, childKey: int, value: bool) -> None:
    """
    
    """

def SaveStr(table: hashtable, parentKey: int, childKey: int, value: str) -> bool:
    """
    
    """

def SavePlayerHandle(table: hashtable, parentKey: int, childKey: int, whichPlayer: player) -> bool:
    """
    
    """

def SaveWidgetHandle(table: hashtable, parentKey: int, childKey: int, whichWidget: widget) -> bool:
    """
    
    """

def SaveDestructableHandle(table: hashtable, parentKey: int, childKey: int, whichDestructable: destructable) -> bool:
    """
    
    """

def SaveItemHandle(table: hashtable, parentKey: int, childKey: int, whichItem: item) -> bool:
    """
    
    """

def SaveUnitHandle(table: hashtable, parentKey: int, childKey: int, whichUnit: unit) -> bool:
    """
    
    """

def SaveAbilityHandle(table: hashtable, parentKey: int, childKey: int, whichAbility: ability) -> bool:
    """
    
    """

def SaveTimerHandle(table: hashtable, parentKey: int, childKey: int, whichTimer: timer) -> bool:
    """
    
    """

def SaveTriggerHandle(table: hashtable, parentKey: int, childKey: int, whichTrigger: trigger) -> bool:
    """
    
    """

def SaveTriggerConditionHandle(table: hashtable, parentKey: int, childKey: int, whichTriggercondition: triggercondition) -> bool:
    """
    
    """

def SaveTriggerActionHandle(table: hashtable, parentKey: int, childKey: int, whichTriggeraction: triggeraction) -> bool:
    """
    
    """

def SaveTriggerEventHandle(table: hashtable, parentKey: int, childKey: int, whichEvent: event) -> bool:
    """
    
    """

def SaveForceHandle(table: hashtable, parentKey: int, childKey: int, whichForce: force) -> bool:
    """
    
    """

def SaveGroupHandle(table: hashtable, parentKey: int, childKey: int, whichGroup: group) -> bool:
    """
    
    """

def SaveLocationHandle(table: hashtable, parentKey: int, childKey: int, whichLocation: location) -> bool:
    """
    
    """

def SaveRectHandle(table: hashtable, parentKey: int, childKey: int, whichRect: rect) -> bool:
    """
    
    """

def SaveBooleanExprHandle(table: hashtable, parentKey: int, childKey: int, whichBoolexpr: boolexpr) -> bool:
    """
    
    """

def SaveSoundHandle(table: hashtable, parentKey: int, childKey: int, whichSound: sound) -> bool:
    """
    
    """

def SaveEffectHandle(table: hashtable, parentKey: int, childKey: int, whichEffect: effect) -> bool:
    """
    
    """

def SaveUnitPoolHandle(table: hashtable, parentKey: int, childKey: int, whichUnitpool: unitpool) -> bool:
    """
    
    """

def SaveItemPoolHandle(table: hashtable, parentKey: int, childKey: int, whichItempool: itempool) -> bool:
    """
    
    """

def SaveQuestHandle(table: hashtable, parentKey: int, childKey: int, whichQuest: quest) -> bool:
    """
    
    """

def SaveQuestItemHandle(table: hashtable, parentKey: int, childKey: int, whichQuestitem: questitem) -> bool:
    """
    
    """

def SaveDefeatConditionHandle(table: hashtable, parentKey: int, childKey: int, whichDefeatcondition: defeatcondition) -> bool:
    """
    
    """

def SaveTimerDialogHandle(table: hashtable, parentKey: int, childKey: int, whichTimerdialog: timerdialog) -> bool:
    """
    
    """

def SaveLeaderboardHandle(table: hashtable, parentKey: int, childKey: int, whichLeaderboard: leaderboard) -> bool:
    """
    
    """

def SaveMultiboardHandle(table: hashtable, parentKey: int, childKey: int, whichMultiboard: multiboard) -> bool:
    """
    
    """

def SaveMultiboardItemHandle(table: hashtable, parentKey: int, childKey: int, whichMultiboarditem: multiboarditem) -> bool:
    """
    
    """

def SaveTrackableHandle(table: hashtable, parentKey: int, childKey: int, whichTrackable: trackable) -> bool:
    """
    
    """

def SaveDialogHandle(table: hashtable, parentKey: int, childKey: int, whichDialog: dialog) -> bool:
    """
    
    """

def SaveButtonHandle(table: hashtable, parentKey: int, childKey: int, whichButton: button) -> bool:
    """
    
    """

def SaveTextTagHandle(table: hashtable, parentKey: int, childKey: int, whichTexttag: texttag) -> bool:
    """
    
    """

def SaveLightningHandle(table: hashtable, parentKey: int, childKey: int, whichLightning: lightning) -> bool:
    """
    
    """

def SaveImageHandle(table: hashtable, parentKey: int, childKey: int, whichImage: image) -> bool:
    """
    
    """

def SaveUbersplatHandle(table: hashtable, parentKey: int, childKey: int, whichUbersplat: ubersplat) -> bool:
    """
    
    """

def SaveRegionHandle(table: hashtable, parentKey: int, childKey: int, whichRegion: region) -> bool:
    """
    
    """

def SaveFogStateHandle(table: hashtable, parentKey: int, childKey: int, whichFogState: fogstate) -> bool:
    """
    
    """

def SaveFogModifierHandle(table: hashtable, parentKey: int, childKey: int, whichFogModifier: fogmodifier) -> bool:
    """
    
    """

def SaveAgentHandle(table: hashtable, parentKey: int, childKey: int, whichAgent: agent) -> bool:
    """
    
    """

def SaveHashtableHandle(table: hashtable, parentKey: int, childKey: int, whichHashtable: hashtable) -> bool:
    """
    
    """

def LoadInteger(table: hashtable, parentKey: int, childKey: int) -> int:
    """
    
    """

def LoadReal(table: hashtable, parentKey: int, childKey: int) -> float:
    """
    
    """

def LoadBoolean(table: hashtable, parentKey: int, childKey: int) -> bool:
    """
    
    """

def LoadStr(table: hashtable, parentKey: int, childKey: int) -> str:
    """
    
    """

def LoadPlayerHandle(table: hashtable, parentKey: int, childKey: int) -> player:
    """
    
    """

def LoadWidgetHandle(table: hashtable, parentKey: int, childKey: int) -> widget:
    """
    
    """

def LoadDestructableHandle(table: hashtable, parentKey: int, childKey: int) -> destructable:
    """
    
    """

def LoadItemHandle(table: hashtable, parentKey: int, childKey: int) -> item:
    """
    
    """

def LoadUnitHandle(table: hashtable, parentKey: int, childKey: int) -> unit:
    """
    
    """

def LoadAbilityHandle(table: hashtable, parentKey: int, childKey: int) -> ability:
    """
    
    """

def LoadTimerHandle(table: hashtable, parentKey: int, childKey: int) -> timer:
    """
    
    """

def LoadTriggerHandle(table: hashtable, parentKey: int, childKey: int) -> trigger:
    """
    
    """

def LoadTriggerConditionHandle(table: hashtable, parentKey: int, childKey: int) -> triggercondition:
    """
    
    """

def LoadTriggerActionHandle(table: hashtable, parentKey: int, childKey: int) -> triggeraction:
    """
    
    """

def LoadTriggerEventHandle(table: hashtable, parentKey: int, childKey: int) -> event:
    """
    
    """

def LoadForceHandle(table: hashtable, parentKey: int, childKey: int) -> force:
    """
    
    """

def LoadGroupHandle(table: hashtable, parentKey: int, childKey: int) -> group:
    """
    
    """

def LoadLocationHandle(table: hashtable, parentKey: int, childKey: int) -> location:
    """
    
    """

def LoadRectHandle(table: hashtable, parentKey: int, childKey: int) -> rect:
    """
    
    """

def LoadBooleanExprHandle(table: hashtable, parentKey: int, childKey: int) -> boolexpr:
    """
    
    """

def LoadSoundHandle(table: hashtable, parentKey: int, childKey: int) -> sound:
    """
    
    """

def LoadEffectHandle(table: hashtable, parentKey: int, childKey: int) -> effect:
    """
    
    """

def LoadUnitPoolHandle(table: hashtable, parentKey: int, childKey: int) -> unitpool:
    """
    
    """

def LoadItemPoolHandle(table: hashtable, parentKey: int, childKey: int) -> itempool:
    """
    
    """

def LoadQuestHandle(table: hashtable, parentKey: int, childKey: int) -> quest:
    """
    
    """

def LoadQuestItemHandle(table: hashtable, parentKey: int, childKey: int) -> questitem:
    """
    
    """

def LoadDefeatConditionHandle(table: hashtable, parentKey: int, childKey: int ) -> defeatcondition:
        """
    
    """

def LoadTimerDialogHandle(table: hashtable, parentKey: int, childKey: int) -> timerdialog:
    """
    
    """

def LoadLeaderboardHandle(table: hashtable, parentKey: int, childKey: int) -> leaderboard:
    """
    
    """

def LoadMultiboardHandle(table: hashtable, parentKey: int, childKey: int) -> multiboard:
    """
    
    """

def LoadMultiboardItemHandle(table: hashtable, parentKey: int, childKey: int ) -> multiboarditem:
        """
    
    """

def LoadTrackableHandle(table: hashtable, parentKey: int, childKey: int) -> trackable:
    """
    
    """

def LoadDialogHandle(table: hashtable, parentKey: int, childKey: int) -> dialog:
    """
    
    """

def LoadButtonHandle(table: hashtable, parentKey: int, childKey: int) -> button:
    """
    
    """

def LoadTextTagHandle(table: hashtable, parentKey: int, childKey: int) -> texttag:
    """
    
    """

def LoadLightningHandle(table: hashtable, parentKey: int, childKey: int) -> lightning:
    """
    
    """

def LoadImageHandle(table: hashtable, parentKey: int, childKey: int) -> image:
    """
    
    """

def LoadUbersplatHandle(table: hashtable, parentKey: int, childKey: int) -> ubersplat:
    """
    
    """

def LoadRegionHandle(table: hashtable, parentKey: int, childKey: int) -> region:
    """
    
    """

def LoadFogStateHandle(table: hashtable, parentKey: int, childKey: int) -> fogstate:
    """
    
    """

def LoadFogModifierHandle(table: hashtable, parentKey: int, childKey: int) -> fogmodifier:
    """
    
    """

def LoadHashtableHandle(table: hashtable, parentKey: int, childKey: int) -> hashtable:
    """
    
    """

def HaveSavedInteger(table: hashtable, parentKey: int, childKey: int) -> bool:
    """
    
    """

def HaveSavedReal(table: hashtable, parentKey: int, childKey: int) -> bool:
    """
    
    """

def HaveSavedBoolean(table: hashtable, parentKey: int, childKey: int) -> bool:
    """
    
    """

def HaveSavedString(table: hashtable, parentKey: int, childKey: int) -> bool:
    """
    
    """

def HaveSavedHandle(table: hashtable, parentKey: int, childKey: int) -> bool:
    """
    
    """

def RemoveSavedInteger(table: hashtable, parentKey: int, childKey: int) -> None:
    """
    
    """

def RemoveSavedReal(table: hashtable, parentKey: int, childKey: int) -> None:
    """
    
    """

def RemoveSavedBoolean(table: hashtable, parentKey: int, childKey: int) -> None:
    """
    
    """

def RemoveSavedString(table: hashtable, parentKey: int, childKey: int) -> None:
    """
    
    """

def RemoveSavedHandle(table: hashtable, parentKey: int, childKey: int) -> None:
    """
    
    """

def FlushParentHashtable(table: hashtable) -> None:
    """
    
    """

def FlushChildHashtable(table: hashtable, parentKey: int) -> None:
    """
    
    """

def GetRandomInt(lowBound: int, highBound: int) -> int:
    """
    
    """

def GetRandomReal(lowBound: float, highBound: float) -> float:
    """
    
    """

def CreateUnitPool() -> unitpool:
    """
    
    """

def DestroyUnitPool(whichPool: unitpool) -> None:
    """
    
    """

def UnitPoolAddUnitType(whichPool: unitpool, unitId: int, weight: float) -> None:
    """
    
    """

def UnitPoolRemoveUnitType(whichPool: unitpool, unitId: int) -> None:
    """
    
    """

def PlaceRandomUnit(whichPool: unitpool, forWhichPlayer: player, x: float, y: float, facing: float) -> unit:
    """
    
    """

def CreateItemPool() -> itempool:
    """
    
    """

def DestroyItemPool(whichItemPool: itempool) -> None:
    """
    
    """

def ItemPoolAddItemType(whichItemPool: itempool, itemId: int, weight: float) -> None:
    """
    
    """

def ItemPoolRemoveItemType(whichItemPool: itempool, itemId: int) -> None:
    """
    
    """

def PlaceRandomItem(whichItemPool: itempool, x: float, y: float) -> item:
    """
    
    """

def ChooseRandomCreep(level: int) -> int:
    """
    
    """

def ChooseRandomNPBuilding() -> int:
    """
    
    """

def ChooseRandomItem(level: int) -> int:
    """
    
    """

def ChooseRandomItemEx(whichType: itemtype, level: int) -> int:
    """
    
    """

def SetRandomSeed(seed: int) -> None:
    """
    
    """

def SetTerrainFog(a: float, b: float, c: float, d: float, e: float) -> None:
    """
    
    """

def ResetTerrainFog() -> None:
    """
    
    """

def SetUnitFog(a: float, b: float, c: float, d: float, e: float) -> None:
    """
    
    """

def SetTerrainFogEx(style: int, zstart: float, zend: float, density: float, red: float, green: float, blue: float) -> None:
    """
    
    """

def DisplayTextToPlayer(toPlayer: player, x: float, y: float, message: str) -> None:
    """
    
    """

def DisplayTimedTextToPlayer(toPlayer: player, x: float, y: float, duration: float, message: str) -> None:
    """
    
    """

def DisplayTimedTextFromPlayer(toPlayer: player, x: float, y: float, duration: float, message: str) -> None:
    """
    
    """

def ClearTextMessages() -> None:
    """
    
    """

def SetDayNightModels(terrainDNCFile: str, unitDNCFile: str) -> None:
    """
    
    """

def SetSkyModel(skyModelFile: str) -> None:
    """
    
    """

def EnableUserControl(b: bool) -> None:
    """
    
    """

def EnableUserUI(b: bool) -> None:
    """
    
    """

def SuspendTimeOfDay(b: bool) -> None:
    """
    
    """

def SetTimeOfDayScale(r: float) -> None:
    """
    
    """

def GetTimeOfDayScale() -> float:
    """
    
    """

def ShowInterface(flag: bool, fadeDuration: float) -> None:
    """
    
    """

def PauseGame(flag: bool) -> None:
    """
    
    """

def UnitAddIndicator(whichUnit: unit, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def AddIndicator(whichWidget: widget, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def PingMinimap(x: float, y: float, duration: float) -> None:
    """
    
    """

def PingMinimapEx(x: float, y: float, duration: float, red: int, green: int, blue: int, extraEffects: bool) -> None:
    """
    
    """

def EnableOcclusion(flag: bool) -> None:
    """
    
    """

def SetIntroShotText(introText: str) -> None:
    """
    
    """

def SetIntroShotModel(introModelPath: str) -> None:
    """
    
    """

def EnableWorldFogBoundary(b: bool) -> None:
    """
    
    """

def PlayModelCinematic(modelName: str) -> None:
    """
    
    """

def PlayCinematic(movieName: str) -> None:
    """
    
    """

def ForceUIKey(key: str) -> None:
    """
    
    """

def ForceUICancel() -> None:
    """
    
    """

def DisplayLoadDialog() -> None:
    """
    
    """

def SetAltMinimapIcon(iconPath: str) -> None:
    """
    
    """

def DisableRestartMission(flag: bool) -> None:
    """
    
    """

def CreateTextTag() -> texttag:
    """
    
    """

def DestroyTextTag(t: texttag) -> None:
    """
    
    """

def SetTextTagText(t: texttag, s: str, height: float) -> None:
    """
    
    """

def SetTextTagPos(t: texttag, x: float, y: float, heightOffset: float) -> None:
    """
    
    """

def SetTextTagPosUnit(t: texttag, whichUnit: unit, heightOffset: float) -> None:
    """
    
    """

def SetTextTagColor(t: texttag, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def SetTextTagVelocity(t: texttag, xvel: float, yvel: float) -> None:
    """
    
    """

def SetTextTagVisibility(t: texttag, flag: bool) -> None:
    """
    
    """

def SetTextTagSuspended(t: texttag, flag: bool) -> None:
    """
    
    """

def SetTextTagPermanent(t: texttag, flag: bool) -> None:
    """
    
    """

def SetTextTagAge(t: texttag, age: float) -> None:
    """
    
    """

def SetTextTagLifespan(t: texttag, lifespan: float) -> None:
    """
    
    """

def SetTextTagFadepoint(t: texttag, fadepoint: float) -> None:
    """
    
    """

def SetReservedLocalHeroButtons(reserved: int) -> None:
    """
    
    """

def GetAllyColorFilterState() -> int:
    """
    
    """

def SetAllyColorFilterState(state: int) -> None:
    """
    
    """

def GetCreepCampFilterState() -> bool:
    """
    
    """

def SetCreepCampFilterState(state: bool) -> None:
    """
    
    """

def EnableMinimapFilterButtons(enableAlly: bool, enableCreep: bool) -> None:
    """
    
    """

def EnableDragSelect(state: bool, ui: bool) -> None:
    """
    
    """

def EnablePreSelect(state: bool, ui: bool) -> None:
    """
    
    """

def EnableSelect(state: bool, ui: bool) -> None:
    """
    
    """

def CreateTrackable(trackableModelPath: str, x: float, y: float, facing: float) -> trackable:
    """
    
    """

def CreateQuest() -> quest:
    """
    
    """

def DestroyQuest(whichQuest: quest) -> None:
    """
    
    """

def QuestSetTitle(whichQuest: quest, title: str) -> None:
    """
    
    """

def QuestSetDescription(whichQuest: quest, description: str) -> None:
    """
    
    """

def QuestSetIconPath(whichQuest: quest, iconPath: str) -> None:
    """
    
    """

def QuestSetRequired(whichQuest: quest, required: bool) -> None:
    """
    
    """

def QuestSetCompleted(whichQuest: quest, completed: bool) -> None:
    """
    
    """

def QuestSetDiscovered(whichQuest: quest, discovered: bool) -> None:
    """
    
    """

def QuestSetFailed(whichQuest: quest, failed: bool) -> None:
    """
    
    """

def QuestSetEnabled(whichQuest: quest, enabled: bool) -> None:
    """
    
    """

def IsQuestRequired(whichQuest: quest) -> bool:
    """
    
    """

def IsQuestCompleted(whichQuest: quest) -> bool:
    """
    
    """

def IsQuestDiscovered(whichQuest: quest) -> bool:
    """
    
    """

def IsQuestFailed(whichQuest: quest) -> bool:
    """
    
    """

def IsQuestEnabled(whichQuest: quest) -> bool:
    """
    
    """

def QuestCreateItem(whichQuest: quest) -> questitem:
    """
    
    """

def QuestItemSetDescription(whichQuestItem: questitem, description: str) -> None:
    """
    
    """

def QuestItemSetCompleted(whichQuestItem: questitem, completed: bool) -> None:
    """
    
    """

def IsQuestItemCompleted(whichQuestItem: questitem) -> bool:
    """
    
    """

def CreateDefeatCondition() -> defeatcondition:
    """
    
    """

def DestroyDefeatCondition(whichCondition: defeatcondition) -> None:
    """
    
    """

def DefeatConditionSetDescription(whichCondition: defeatcondition, description: str) -> None:
    """
    
    """

def FlashQuestDialogButton() -> None:
    """
    
    """

def ForceQuestDialogUpdate() -> None:
    """
    
    """

def CreateTimerDialog(t: timer) -> timerdialog:
    """
    
    """

def DestroyTimerDialog(whichDialog: timerdialog) -> None:
    """
    
    """

def TimerDialogSetTitle(whichDialog: timerdialog, title: str) -> None:
    """
    
    """

def TimerDialogSetTitleColor(whichDialog: timerdialog, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def TimerDialogSetTimeColor(whichDialog: timerdialog, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def TimerDialogSetSpeed(whichDialog: timerdialog, speedMultFactor: float) -> None:
    """
    
    """

def TimerDialogDisplay(whichDialog: timerdialog, display: bool) -> None:
    """
    
    """

def IsTimerDialogDisplayed(whichDialog: timerdialog) -> bool:
    """
    
    """

def TimerDialogSetRealTimeRemaining(whichDialog: timerdialog, timeRemaining: float) -> None:
    """
    
    """

def CreateLeaderboard() -> leaderboard:
    """
    
    """

def DestroyLeaderboard(lb: leaderboard) -> None:
    """
    
    """

def LeaderboardDisplay(lb: leaderboard, show: bool) -> None:
    """
    
    """

def IsLeaderboardDisplayed(lb: leaderboard) -> bool:
    """
    
    """

def LeaderboardGetItemCount(lb: leaderboard) -> int:
    """
    
    """

def LeaderboardSetSizeByItemCount(lb: leaderboard, count: int) -> None:
    """
    
    """

def LeaderboardAddItem(lb: leaderboard, label: str, value: int, p: player) -> None:
    """
    
    """

def LeaderboardRemoveItem(lb: leaderboard, index: int) -> None:
    """
    
    """

def LeaderboardRemovePlayerItem(lb: leaderboard, p: player) -> None:
    """
    
    """

def LeaderboardClear(lb: leaderboard) -> None:
    """
    
    """

def LeaderboardSortItemsByValue(lb: leaderboard, ascending: bool) -> None:
    """
    
    """

def LeaderboardSortItemsByPlayer(lb: leaderboard, ascending: bool) -> None:
    """
    
    """

def LeaderboardSortItemsByLabel(lb: leaderboard, ascending: bool) -> None:
    """
    
    """

def LeaderboardHasPlayerItem(lb: leaderboard, p: player) -> bool:
    """
    
    """

def LeaderboardGetPlayerIndex(lb: leaderboard, p: player) -> int:
    """
    
    """

def LeaderboardSetLabel(lb: leaderboard, label: str) -> None:
    """
    
    """

def LeaderboardGetLabelText(lb: leaderboard) -> str:
    """
    
    """

def PlayerSetLeaderboard(toPlayer: player, lb: leaderboard) -> None:
    """
    
    """

def PlayerGetLeaderboard(toPlayer: player) -> leaderboard:
    """
    
    """

def LeaderboardSetLabelColor(lb: leaderboard, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def LeaderboardSetValueColor(lb: leaderboard, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def LeaderboardSetStyle(lb: leaderboard, showLabel: bool, showNames: bool, showValues: bool, showIcons: bool) -> None:
    """
    
    """

def LeaderboardSetItemValue(lb: leaderboard, whichItem: int, val: int) -> None:
    """
    
    """

def LeaderboardSetItemLabel(lb: leaderboard, whichItem: int, val: str) -> None:
    """
    
    """

def LeaderboardSetItemStyle(lb: leaderboard, whichItem: int, showLabel: bool, showValue: bool, showIcon: bool) -> None:
    """
    
    """

def LeaderboardSetItemLabelColor(lb: leaderboard, whichItem: int, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def LeaderboardSetItemValueColor(lb: leaderboard, whichItem: int, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def CreateMultiboard() -> multiboard:
    """
    
    """

def DestroyMultiboard(lb: multiboard) -> None:
    """
    
    """

def MultiboardDisplay(lb: multiboard, show: bool) -> None:
    """
    
    """

def IsMultiboardDisplayed(lb: multiboard) -> bool:
    """
    
    """

def MultiboardMinimize(lb: multiboard, minimize: bool) -> None:
    """
    
    """

def IsMultiboardMinimized(lb: multiboard) -> bool:
    """
    
    """

def MultiboardClear(lb: multiboard) -> None:
    """
    
    """

def MultiboardSetTitleText(lb: multiboard, label: str) -> None:
    """
    
    """

def MultiboardGetTitleText(lb: multiboard) -> str:
    """
    
    """

def MultiboardSetTitleTextColor(lb: multiboard, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def MultiboardGetRowCount(lb: multiboard) -> int:
    """
    
    """

def MultiboardGetColumnCount(lb: multiboard) -> int:
    """
    
    """

def MultiboardSetColumnCount(lb: multiboard, count: int) -> None:
    """
    
    """

def MultiboardSetRowCount(lb: multiboard, count: int) -> None:
    """
    
    """

def MultiboardSetItemsStyle(lb: multiboard, showValues: bool, showIcons: bool) -> None:
    """
    
    """

def MultiboardSetItemsValue(lb: multiboard, value: str) -> None:
    """
    
    """

def MultiboardSetItemsValueColor(lb: multiboard, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def MultiboardSetItemsWidth(lb: multiboard, width: float) -> None:
    """
    
    """

def MultiboardSetItemsIcon(lb: multiboard, iconPath: str) -> None:
    """
    
    """

def MultiboardGetItem(lb: multiboard, row: int, column: int) -> multiboarditem:
    """
    
    """

def MultiboardReleaseItem(mbi: multiboarditem) -> None:
    """
    
    """

def MultiboardSetItemStyle(mbi: multiboarditem, showValue: bool, showIcon: bool) -> None:
    """
    
    """

def MultiboardSetItemValue(mbi: multiboarditem, val: str) -> None:
    """
    
    """

def MultiboardSetItemValueColor(mbi: multiboarditem, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def MultiboardSetItemWidth(mbi: multiboarditem, width: float) -> None:
    """
    
    """

def MultiboardSetItemIcon(mbi: multiboarditem, iconFileName: str) -> None:
    """
    
    """

def MultiboardSuppressDisplay(flag: bool) -> None:
    """
    
    """

def SetCameraPosition(x: float, y: float) -> None:
    """
    
    """

def SetCameraQuickPosition(x: float, y: float) -> None:
    """
    
    """

def SetCameraBounds(x1: float, y1: float, x2: float, y2: float, x3: float, y3: float, x4: float, y4: float) -> None:
    """
    
    """

def StopCamera() -> None:
    """
    
    """

def ResetToGameCamera(duration: float) -> None:
    """
    
    """

def PanCameraTo(x: float, y: float) -> None:
    """
    
    """

def PanCameraToTimed(x: float, y: float, duration: float) -> None:
    """
    
    """

def PanCameraToWithZ(x: float, y: float, zOffsetDest: float) -> None:
    """
    
    """

def PanCameraToTimedWithZ(x: float, y: float, zOffsetDest: float, duration: float) -> None:
    """
    
    """

def SetCinematicCamera(cameraModelFile: str) -> None:
    """
    
    """

def SetCameraRotateMode(x: float, y: float, radiansToSweep: float, duration: float) -> None:
    """
    
    """

def SetCameraField(whichField: camerafield, value: float, duration: float) -> None:
    """
    
    """

def AdjustCameraField(whichField: camerafield, offset: float, duration: float) -> None:
    """
    
    """

def SetCameraTargetController(whichUnit: unit, xoffset: float, yoffset: float, inheritOrientation: bool) -> None:
    """
    
    """

def SetCameraOrientController(whichUnit: unit, xoffset: float, yoffset: float) -> None:
    """
    
    """

def CreateCameraSetup() -> camerasetup:
    """
    
    """

def CameraSetupSetField(whichSetup: camerasetup, whichField: camerafield, value: float, duration: float) -> None:
    """
    
    """

def CameraSetupGetField(whichSetup: camerasetup, whichField: camerafield) -> float:
    """
    
    """

def CameraSetupSetDestPosition(whichSetup: camerasetup, x: float, y: float, duration: float) -> None:
    """
    
    """

def CameraSetupGetDestPositionLoc(whichSetup: camerasetup) -> location:
    """
    
    """

def CameraSetupGetDestPositionX(whichSetup: camerasetup) -> float:
    """
    
    """

def CameraSetupGetDestPositionY(whichSetup: camerasetup) -> float:
    """
    
    """

def CameraSetupApply(whichSetup: camerasetup, doPan: bool, panTimed: bool) -> None:
    """
    
    """

def CameraSetupApplyWithZ(whichSetup: camerasetup, zDestOffset: float) -> None:
    """
    
    """

def CameraSetupApplyForceDuration(whichSetup: camerasetup, doPan: bool, forceDuration: float) -> None:
    """
    
    """

def CameraSetupApplyForceDurationWithZ(whichSetup: camerasetup, zDestOffset: float, forceDuration: float) -> None:
    """
    
    """

def CameraSetTargetNoise(mag: float, velocity: float) -> None:
    """
    
    """

def CameraSetSourceNoise(mag: float, velocity: float) -> None:
    """
    
    """

def CameraSetTargetNoiseEx(mag: float, velocity: float, vertOnly: bool) -> None:
    """
    
    """

def CameraSetSourceNoiseEx(mag: float, velocity: float, vertOnly: bool) -> None:
    """
    
    """

def CameraSetSmoothingFactor(factor: float) -> None:
    """
    
    """

def SetCineFilterTexture(filename: str) -> None:
    """
    
    """

def SetCineFilterBlendMode(whichMode: blendmode) -> None:
    """
    
    """

def SetCineFilterTexMapFlags(whichFlags: texmapflags) -> None:
    """
    
    """

def SetCineFilterStartUV(minu: float, minv: float, maxu: float, maxv: float) -> None:
    """
    
    """

def SetCineFilterEndUV(minu: float, minv: float, maxu: float, maxv: float) -> None:
    """
    
    """

def SetCineFilterStartColor(red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def SetCineFilterEndColor(red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def SetCineFilterDuration(duration: float) -> None:
    """
    
    """

def DisplayCineFilter(flag: bool) -> None:
    """
    
    """

def IsCineFilterDisplayed() -> bool:
    """
    
    """

def SetCinematicScene(portraitUnitId: int, color: playercolor, speakerTitle: str, text: str, sceneDuration: float, voiceoverDuration: float) -> None:
    """
    
    """

def EndCinematicScene() -> None:
    """
    
    """

def ForceCinematicSubtitles(flag: bool) -> None:
    """
    
    """

def GetCameraMargin(whichMargin: int) -> float:
    """
    
    """

def GetCameraBoundMinX() -> float:
    """
    
    """

def GetCameraBoundMinY() -> float:
    """
    
    """

def GetCameraBoundMaxX() -> float:
    """
    
    """

def GetCameraBoundMaxY() -> float:
    """
    
    """

def GetCameraField(whichField: camerafield) -> float:
    """
    
    """

def GetCameraTargetPositionX() -> float:
    """
    
    """

def GetCameraTargetPositionY() -> float:
    """
    
    """

def GetCameraTargetPositionZ() -> float:
    """
    
    """

def GetCameraTargetPositionLoc() -> location:
    """
    
    """

def GetCameraEyePositionX() -> float:
    """
    
    """

def GetCameraEyePositionY() -> float:
    """
    
    """

def GetCameraEyePositionZ() -> float:
    """
    
    """

def GetCameraEyePositionLoc() -> location:
    """
    
    """

def NewSoundEnvironment(environmentName: str) -> None:
    """
    
    """

def CreateSound(fileName: str, looping: bool, is3D: bool, stopwhenoutofrange: bool, fadeInRate: int, fadeOutRate: int, eaxSetting: str) -> sound:
    """
    
    """

def CreateSoundFilenameWithLabel(fileName: str, looping: bool, is3D: bool, stopwhenoutofrange: bool, fadeInRate: int, fadeOutRate: int, SLKEntryName: str) -> sound:
    """
    
    """

def CreateSoundFromLabel(soundLabel: str, looping: bool, is3D: bool, stopwhenoutofrange: bool, fadeInRate: int, fadeOutRate: int) -> sound:
    """
    
    """

def CreateMIDISound(soundLabel: str, fadeInRate: int, fadeOutRate: int) -> sound:
    """
    
    """

def SetSoundParamsFromLabel(soundHandle: sound, soundLabel: str) -> None:
    """
    
    """

def SetSoundDistanceCutoff(soundHandle: sound, cutoff: float) -> None:
    """
    
    """

def SetSoundChannel(soundHandle: sound, channel: int) -> None:
    """
    
    """

def SetSoundVolume(soundHandle: sound, volume: int) -> None:
    """
    
    """

def SetSoundPitch(soundHandle: sound, pitch: float) -> None:
    """
    
    """

def SetSoundPlayPosition(soundHandle: sound, millisecs: int) -> None:
    """
    
    """

def SetSoundDistances(soundHandle: sound, minDist: float, maxDist: float) -> None:
    """
    
    """

def SetSoundConeAngles(soundHandle: sound, inside: float, outside: float, outsideVolume: int) -> None:
    """
    
    """

def SetSoundConeOrientation(soundHandle: sound, x: float, y: float, z: float) -> None:
    """
    
    """

def SetSoundPosition(soundHandle: sound, x: float, y: float, z: float) -> None:
    """
    
    """

def SetSoundVelocity(soundHandle: sound, x: float, y: float, z: float) -> None:
    """
    
    """

def AttachSoundToUnit(soundHandle: sound, whichUnit: unit) -> None:
    """
    
    """

def StartSound(soundHandle: sound) -> None:
    """
    
    """

def StopSound(soundHandle: sound, killWhenDone: bool, fadeOut: bool) -> None:
    """
    
    """

def KillSoundWhenDone(soundHandle: sound) -> None:
    """
    
    """

def SetMapMusic(musicName: str, random: bool, index: int) -> None:
    """
    
    """

def ClearMapMusic() -> None:
    """
    
    """

def PlayMusic(musicName: str) -> None:
    """
    
    """

def PlayMusicEx(musicName: str, frommsecs: int, fadeinmsecs: int) -> None:
    """
    
    """

def StopMusic(fadeOut: bool) -> None:
    """
    
    """

def ResumeMusic() -> None:
    """
    
    """

def PlayThematicMusic(musicFileName: str) -> None:
    """
    
    """

def PlayThematicMusicEx(musicFileName: str, frommsecs: int) -> None:
    """
    
    """

def EndThematicMusic() -> None:
    """
    
    """

def SetMusicVolume(volume: int) -> None:
    """
    
    """

def SetMusicPlayPosition(millisecs: int) -> None:
    """
    
    """

def SetThematicMusicPlayPosition(millisecs: int) -> None:
    """
    
    """

def SetSoundDuration(soundHandle: sound, duration: int) -> None:
    """
    
    """

def GetSoundDuration(soundHandle: sound) -> int:
    """
    
    """

def GetSoundFileDuration(musicFileName: str) -> int:
    """
    
    """

def VolumeGroupSetVolume(vgroup: volumegroup, scale: float) -> None:
    """
    
    """

def VolumeGroupReset() -> None:
    """
    
    """

def GetSoundIsPlaying(soundHandle: sound) -> bool:
    """
    
    """

def GetSoundIsLoading(soundHandle: sound) -> bool:
    """
    
    """

def RegisterStackedSound(soundHandle: sound, byPosition: bool, rectwidth: float, rectheight: float) -> None:
    """
    
    """

def UnregisterStackedSound(soundHandle: sound, byPosition: bool, rectwidth: float, rectheight: float) -> None:
    """
    
    """

def AddWeatherEffect(where: rect, effectID: int) -> weathereffect:
    """
    
    """

def RemoveWeatherEffect(whichEffect: weathereffect) -> None:
    """
    
    """

def EnableWeatherEffect(whichEffect: weathereffect, enable: bool) -> None:
    """
    
    """

def TerrainDeformCrater(x: float, y: float, radius: float, depth: float, duration: int, permanent: bool) -> terraindeformation:
    """
    
    """

def TerrainDeformRipple(x: float, y: float, radius: float, depth: float, duration: int, count: int, spaceWaves: float, timeWaves: float, radiusStartPct: float, limitNeg: bool) -> terraindeformation:
    """
    
    """

def TerrainDeformWave(x: float, y: float, dirX: float, dirY: float, distance: float, speed: float, radius: float, depth: float, trailTime: int, count: int) -> terraindeformation:
    """
    
    """

def TerrainDeformRandom(x: float, y: float, radius: float, minDelta: float, maxDelta: float, duration: int, updateInterval: int) -> terraindeformation:
    """
    
    """

def TerrainDeformStop(deformation: terraindeformation, duration: int) -> None:
    """
    
    """

def TerrainDeformStopAll() -> None:
    """
    
    """

def AddSpecialEffect(modelName: str, x: float, y: float) -> effect:
    """
    
    """

def AddSpecialEffectLoc(modelName: str, where: location) -> effect:
    """
    
    """

def AddSpecialEffectTarget(modelName: str, targetWidget: widget, attachPointName: str) -> effect:
    """
    
    """

def DestroyEffect(whichEffect: effect) -> None:
    """
    
    """

def AddSpellEffect(abilityString: str, t: effecttype, x: float, y: float) -> effect:
    """
    
    """

def AddSpellEffectLoc(abilityString: str, t: effecttype, where: location) -> effect:
    """
    
    """

def AddSpellEffectById(abilityId: int, t: effecttype, x: float, y: float) -> effect:
    """
    
    """

def AddSpellEffectByIdLoc(abilityId: int, t: effecttype, where: location) -> effect:
    """
    
    """

def AddSpellEffectTarget(modelName: str, t: effecttype, targetWidget: widget, attachPoint: str) -> effect:
    """
    
    """

def AddSpellEffectTargetById(abilityId: int, t: effecttype, targetWidget: widget, attachPoint: str) -> effect:
    """
    
    """

def AddLightning(codeName: str, checkVisibility: bool, x1: float, y1: float, x2: float, y2: float) -> lightning:
    """
    
    """

def AddLightningEx(codeName: str, checkVisibility: bool, x1: float, y1: float, z1: float, x2: float, y2: float, z2: float) -> lightning:
    """
    
    """

def DestroyLightning(whichBolt: lightning) -> bool:
    """
    
    """

def MoveLightning(whichBolt: lightning, checkVisibility: bool, x1: float, y1: float, x2: float, y2: float) -> bool:
    """
    
    """

def MoveLightningEx(whichBolt: lightning, checkVisibility: bool, x1: float, y1: float, z1: float, x2: float, y2: float, z2: float) -> bool:
    """
    
    """

def GetLightningColorA(whichBolt: lightning) -> float:
    """
    
    """

def GetLightningColorR(whichBolt: lightning) -> float:
    """
    
    """

def GetLightningColorG(whichBolt: lightning) -> float:
    """
    
    """

def GetLightningColorB(whichBolt: lightning) -> float:
    """
    
    """

def SetLightningColor(whichBolt: lightning, r: float, g: float, b: float, a: float) -> bool:
    """
    
    """

def GetAbilityEffect(abilityString: str, t: effecttype, index: int) -> str:
    """
    
    """

def GetAbilityEffectById(abilityId: int, t: effecttype, index: int) -> str:
    """
    
    """

def GetAbilitySound(abilityString: str, t: soundtype) -> str:
    """
    
    """

def GetAbilitySoundById(abilityId: int, t: soundtype) -> str:
    """
    
    """

def GetTerrainCliffLevel(x: float, y: float) -> int:
    """
    
    """

def SetWaterBaseColor(red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def SetWaterDeforms(val: bool) -> None:
    """
    
    """

def GetTerrainType(x: float, y: float) -> int:
    """
    
    """

def GetTerrainVariance(x: float, y: float) -> int:
    """
    
    """

def SetTerrainType(x: float, y: float, terrainType: int, variation: int, area: int, shape: int) -> None:
    """
    
    """

def IsTerrainPathable(x: float, y: float, t: pathingtype) -> bool:
    """
    
    """

def SetTerrainPathable(x: float, y: float, t: pathingtype, flag: bool) -> None:
    """
    
    """

def CreateImage(file: str, sizeX: float, sizeY: float, sizeZ: float, posX: float, posY: float, posZ: float, originX: float, originY: float, originZ: float, imageType: int) -> image:
    """
    
    """

def DestroyImage(whichImage: image) -> None:
    """
    
    """

def ShowImage(whichImage: image, flag: bool) -> None:
    """
    
    """

def SetImageConstantHeight(whichImage: image, flag: bool, height: float) -> None:
    """
    
    """

def SetImagePosition(whichImage: image, x: float, y: float, z: float) -> None:
    """
    
    """

def SetImageColor(whichImage: image, red: int, green: int, blue: int, alpha: int) -> None:
    """
    
    """

def SetImageRender(whichImage: image, flag: bool) -> None:
    """
    
    """

def SetImageRenderAlways(whichImage: image, flag: bool) -> None:
    """
    
    """

def SetImageAboveWater(whichImage: image, flag: bool, useWaterAlpha: bool) -> None:
    """
    
    """

def SetImageType(whichImage: image, imageType: int) -> None:
    """
    
    """

def CreateUbersplat(x: float, y: float, name: str, red: int, green: int, blue: int, alpha: int, forcePaused: bool, noBirthTime: bool) -> ubersplat:
    """
    
    """

def DestroyUbersplat(whichSplat: ubersplat) -> None:
    """
    
    """

def ResetUbersplat(whichSplat: ubersplat) -> None:
    """
    
    """

def FinishUbersplat(whichSplat: ubersplat) -> None:
    """
    
    """

def ShowUbersplat(whichSplat: ubersplat, flag: bool) -> None:
    """
    
    """

def SetUbersplatRender(whichSplat: ubersplat, flag: bool) -> None:
    """
    
    """

def SetUbersplatRenderAlways(whichSplat: ubersplat, flag: bool) -> None:
    """
    
    """

def SetBlight(whichPlayer: player, x: float, y: float, radius: float, addBlight: bool) -> None:
    """
    
    """

def SetBlightRect(whichPlayer: player, r: rect, addBlight: bool) -> None:
    """
    
    """

def SetBlightPoint(whichPlayer: player, x: float, y: float, addBlight: bool) -> None:
    """
    
    """

def SetBlightLoc(whichPlayer: player, whichLocation: location, radius: float, addBlight: bool) -> None:
    """
    
    """

def CreateBlightedGoldmine(id: player, x: float, y: float, face: float) -> unit:
    """
    
    """

def IsPointBlighted(x: float, y: float) -> bool:
    """
    
    """

def SetDoodadAnimation(x: float, y: float, radius: float, doodadID: int, nearestOnly: bool, animName: str, animRandom: bool) -> None:
    """
    
    """

def SetDoodadAnimationRect(r: rect, doodadID: int, animName: str, animRandom: bool) -> None:
    """
    
    """

def StartMeleeAI(num: player, script: str) -> None:
    """
    
    """

def StartCampaignAI(num: player, script: str) -> None:
    """
    
    """

def CommandAI(num: player, command: int, data: int) -> None:
    """
    
    """

def PauseCompAI(p: player, pause: bool) -> None:
    """
    
    """

def GetAIDifficulty(num: player) -> aidifficulty:
    """
    
    """

def RemoveGuardPosition(hUnit: unit) -> None:
    """
    
    """

def RecycleGuardPosition(hUnit: unit) -> None:
    """
    
    """

def RemoveAllGuardPositions(num: player) -> None:
    """
    
    """

def Cheat(cheatStr: str) -> None:
    """
    
    """

def IsNoVictoryCheat() -> bool:
    """
    
    """

def IsNoDefeatCheat() -> bool:
    """
    
    """

def Preload(filename: str) -> None:
    """
    
    """

def PreloadEnd(timeout: float) -> None:
    """
    
    """

def PreloadStart() -> None:
    """
    
    """

def PreloadRefresh() -> None:
    """
    
    """

def PreloadEndEx() -> None:
    """
    
    """

def PreloadGenClear() -> None:
    """
    
    """

def PreloadGenStart() -> None:
    """
    
    """

def PreloadGenEnd(filename: str) -> None:
    """
    
    """

def Preloader(filename: str) -> None:
    """
    
    """

# --- common.j globals ---

