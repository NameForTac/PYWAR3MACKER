# __init__.pyi
from typing import Callable
from jass_type import *


def AddAssault(qty: int, id: int) -> bool:
    """"""

def AddDefenders(qty: int, id: int) -> bool:
    """"""

def AddGuardPost(id: int, x: float, y: float) -> None:
    """"""

def AttackMoveKill(target: unit) -> None:
    """"""

def AttackMoveXY(x: int, y: int) -> None:
    """"""

def CaptainAtGoal() -> bool:
    """"""

def CaptainAttack(x: float, y: float) -> None:
    """"""

def CaptainGoHome() -> None:
    """"""

def CaptainGroupSize() -> int:
    """"""

def CaptainInCombat(attack_captain: bool) -> bool:
    """"""

def CaptainIsEmpty() -> bool:
    """"""

def CaptainIsFull() -> bool:
    """"""

def CaptainIsHome() -> bool:
    """"""

def CaptainReadiness() -> int:
    """"""

def CaptainReadinessHP() -> int:
    """"""

def CaptainReadinessMa() -> int:
    """"""

def CaptainRetreating() -> bool:
    """"""

def CaptainVsPlayer(id: player) -> None:
    """"""

def CaptainVsUnits(id: player) -> None:
    """"""

def ClearCaptainTargets() -> None:
    """"""

def ClearHarvestAI() -> None:
    """"""

def CommandsWaiting() -> int:
    """"""

def ConvertUnits(qty: int, id: int) -> bool:
    """"""

def CreateCaptains() -> None:
    """"""

def CreepsOnMap() -> bool:
    """"""

def DebugBreak() -> None:
    """空函数，没作用"""

def DebugFI(str: str, val: int) -> None:
    """"""

def DebugS(str: str) -> None:
    """"""

def DebugUnitID(str: str, val: int) -> None:
    """"""

def DisablePathing() -> None:
    """"""

def DisplayText(p: int, str: str) -> None:
    """"""

def DisplayTextI(p: int, str: str, val: int) -> None:
    """"""

def DisplayTextII(p: int, str: str, v1: int, v2: int) -> None:
    """"""

def DisplayTextIII(p: int, str: str, v1: int, v2: int, v3: int) -> None:
    """"""

def DoAiScriptDebug() -> bool:
    """"""

def FillGuardPosts() -> None:
    """"""

def GetAiPlayer() -> int:
    """"""

def GetAllianceTarget() -> unit:
    """"""

def GetBuilding(p: player) -> unit:
    """"""

def GetCreepCamp(min: int, max: int, flyers_ok: bool) -> unit:
    """"""

def GetEnemyBase() -> unit:
    """"""

def GetEnemyExpansion() -> unit:
    """"""

def GetEnemyPower() -> int:
    """"""

def GetExpansionFoe() -> unit:
    """"""

def GetExpansionPeon() -> unit:
    """"""

def GetExpansionX() -> int:
    """"""

def GetExpansionY() -> int:
    """"""

def GetGoldOwned() -> int:
    """"""

def GetHeroId() -> int:
    """"""

def GetHeroLevelAI() -> int:
    """"""

def GetLastCommand() -> int:
    """"""

def GetLastData() -> int:
    """"""

def GetMegaTarget() -> unit:
    """"""

def GetMinesOwned() -> int:
    """"""

def GetNextExpansion() -> int:
    """"""

def GetPlayerUnitTypeCount(p: player, unitid: int) -> int:
    """"""

def GetTownUnitCount(id: int, tn: int, dn: bool) -> int:
    """"""

def GetUnitBuildTime(unitid: int) -> int:
    """"""

def GetUnitCount(unitid: int) -> int:
    """"""

def GetUnitCountDone(unitid: int) -> int:
    """"""

def GetUnitGoldCost(unitid: int) -> int:
    """"""

def GetUnitWoodCost(unitid: int) -> int:
    """"""

def GetUpgradeGoldCost(id: int) -> int:
    """"""

def GetUpgradeLevel(id: int) -> int:
    """"""

def GetUpgradeWoodCost(id: int) -> int:
    """"""

def GroupTimedLife(allow: bool) -> None:
    """"""

def HarvestGold(town: int, peons: int) -> None:
    """"""

def HarvestWood(town: int, peons: int) -> None:
    """"""

def IgnoredUnits(unitid: int) -> int:
    """"""

def InitAssault() -> None:
    """"""

def IsTowered(target: unit) -> bool:
    """"""

def LoadZepWave(x: int, y: int) -> None:
    """"""

def MeleeDifficulty() -> int:
    """"""

def MergeUnits(qty: int, a: int, b: int, make: int) -> bool:
    """"""

def PopLastCommand() -> None:
    """"""

def PurchaseZeppelin() -> None:
    """"""

def RemoveInjuries() -> None:
    """"""

def RemoveSiege() -> None:
    """"""

def ResetCaptainLocs() -> None:
    """"""

def ReturnGuardPosts() -> None:
    """"""

def SetAllianceTarget(id: unit) -> None:
    """"""

def SetAmphibious() -> None:
    """"""

def SetCampaignAI() -> None:
    """"""

def SetCaptainChanges(allow: bool) -> None:
    """"""

def SetCaptainHome(which: int, x: float, y: float) -> None:
    """"""

def SetDefendPlayer(state: bool) -> None:
    """"""

def SetExpansion(peon: unit, id: int) -> bool:
    """"""

def SetGroupsFlee(state: bool) -> None:
    """"""

def SetHeroesBuyItems(state: bool) -> None:
    """"""

def SetHeroesFlee(state: bool) -> None:
    """"""

def SetHeroesTakeItems(state: bool) -> None:
    """"""

def SetHeroLevels(func: code) -> None:
    """"""

def SetIgnoreInjured(state: bool) -> None:
    """"""

def SetMeleeAI() -> None:
    """"""

def SetNewHeroes(state: bool) -> None:
    """"""

def SetPeonsRepair(state: bool) -> None:
    """"""

def SetProduce(qty: int, id: int, town: int) -> bool:
    """"""

def SetRandomPaths(state: bool) -> None:
    """"""

def SetReplacementCount(qty: int) -> None:
    """"""

def SetSlowChopping(state: bool) -> None:
    """"""

def SetSmartArtillery(state: bool) -> None:
    """"""

def SetStagePoint(x: float, y: float) -> None:
    """"""

def SetTargetHeroes(state: bool) -> None:
    """"""

def SetUnitsFlee(state: bool) -> None:
    """"""

def SetUpgrade(id: int) -> bool:
    """"""

def SetWatchMegaTargets(state: bool) -> None:
    """"""

def ShiftTownSpot(x: float, y: float) -> None:
    """"""

def Sleep(seconds: float) -> None:
    """"""

def StartGetEnemyBase() -> None:
    """"""

def StartThread(func: code) -> None:
    """"""

def StopGathering() -> None:
    """"""

def SuicidePlayer(id: player, check_full: bool) -> bool:
    """"""

def SuicidePlayerUnits(id: player, check_full: bool) -> bool:
    """"""

def SuicideUnit(count: int, unitid: int) -> None:
    """"""

def SuicideUnitEx(ct: int, uid: int, pid: int) -> None:
    """"""

def TeleportCaptain(x: float, y: float) -> None:
    """"""

def TownHasHall(townid: int) -> bool:
    """"""

def TownHasMine(townid: int) -> bool:
    """"""

def TownThreatened() -> bool:
    """"""

def TownWithMine() -> int:
    """"""

def UnitAlive(id: unit) -> bool:
    """"""

def UnitInvis(id: unit) -> bool:
    """"""

def Unsummon(unitid: unit) -> None:
    """"""

def WaitGetEnemyBase() -> bool:
    """"""


# ── common.ai non-const globals ──

