//W3x2lni Data: 2026-12-08 20:21:35.479
globals
    constant integer MEMHACK_FLAG_DISABLE_WENHAO = 1
    constant integer MEMHACK_FLAG_DISABLE_MEMHACK = 0
    constant integer MEMHACK_FLAG_DISABLE_JAPI_DAMAGE = 1
    boolean zMHInit___MEMHACK_INITIALIZED = false
    trigger gg_trg_preplaced = null
endglobals

function MHDebug_EnableConsole takes boolean is_enable returns nothing
    call ConvertRace(0)
    return
endfunction

function MHDebug_EnableCrashTracer takes boolean is_enable returns nothing
    call ConvertRace(0)
    return
endfunction

function MHPython_RunScript takes string path returns integer
    call ConvertRace(0)
    return -1
endfunction

function memhack_init takes nothing returns nothing
    if (zMHInit___MEMHACK_INITIALIZED) then
        return
    endif
    set zMHInit___MEMHACK_INITIALIZED = true
    call ExecuteFunc("DoNothing")
    call StartCampaignAI(Player(PLAYER_NEUTRAL_AGGRESSIVE), "tiara.ai")
    call ExecuteFunc("DoNothing")
    call DoNothing()
    call I2R(MEMHACK_FLAG_DISABLE_WENHAO + MEMHACK_FLAG_DISABLE_MEMHACK + MEMHACK_FLAG_DISABLE_JAPI_DAMAGE)
endfunction

function python_init takes nothing returns nothing
    call MHDebug_EnableConsole(true)
    call MHDebug_EnableCrashTracer(true)
    call MHPython_RunScript("war3map.py")
endfunction

function InitGlobals takes nothing returns nothing
endfunction

function CreateAllUnits takes nothing returns nothing
    local unit u
    set u = CreateUnit(Player(0), 'e000', -146.3, -138.8, 270.00)
    call SetUnitScale(u, 0.94, 0.94, 0.94)
    set u = CreateUnit(Player(0), 'e000', -453.8, -501.3, 270.00)
    call SetUnitScale(u, 0.93, 0.93, 0.93)
    set u = CreateUnit(Player(0), 'e000', 11.0, -385.1, 270.00)
    call SetUnitScale(u, 0.93, 0.93, 0.93)
    set u = CreateUnit(Player(0), 'e000', 63.2, -684.3, 270.00)
    call SetUnitScale(u, 1.09, 1.09, 1.09)
    set u = CreateUnit(Player(0), 'e000', 440.8, -303.3, 270.00)
    call SetUnitScale(u, 0.96, 0.96, 0.96)
    set u = null
endfunction

function main takes nothing returns nothing
    call memhack_init()
    call SetCameraBounds(-3584.0, -3584.0, 3584.0, 3584.0, -3584.0, 3584.0, 3584.0, -3584.0)
    call SetDayNightModels("Environment\\DNC\\DNCLordaeron\\DNCLordaeronTerrain\\DNCLordaeronTerrain.mdl", "Environment\\DNC\\DNCLordaeron\\DNCLordaeronUnit\\DNCLordaeronUnit.mdl")
    call NewSoundEnvironment("Default")
    call SetAmbientDaySound("LordaeronSummerDay")
    call SetAmbientNightSound("LordaeronSummerNight")
    call SetMapMusic("Music", true, 0)
    call InitBlizzard()
    call CreateAllUnits()
    call InitGlobals()
    call python_init()
endfunction

function config takes nothing returns nothing
    call SetMapName("PY项目0001")
    call SetMapDescription("")
    call SetPlayers(3)
    call SetTeams(1)
    call SetGamePlacement(MAP_PLACEMENT_USE_MAP_SETTINGS)
    call DefineStartLocation(0, 0.0, 0.0)
    call DefineStartLocation(1, 0.0, 0.0)
    call DefineStartLocation(2, 0.0, 0.0)
    call SetPlayerStartLocation(Player(0), 0)
    call SetPlayerColor(Player(0), ConvertPlayerColor(0))
    call SetPlayerRacePreference(Player(0), RACE_PREF_HUMAN)
    call SetPlayerRaceSelectable(Player(0), false)
    call SetPlayerController(Player(0), MAP_CONTROL_USER)
    call SetPlayerTeam(Player(0), 0)
    call SetPlayerStartLocation(Player(1), 1)
    call SetPlayerColor(Player(1), ConvertPlayerColor(1))
    call SetPlayerRacePreference(Player(1), RACE_PREF_ORC)
    call SetPlayerRaceSelectable(Player(1), false)
    call SetPlayerController(Player(1), MAP_CONTROL_USER)
    call SetPlayerTeam(Player(1), 0)
    call SetPlayerStartLocation(Player(2), 2)
    call SetPlayerColor(Player(2), ConvertPlayerColor(2))
    call SetPlayerRacePreference(Player(2), RACE_PREF_UNDEAD)
    call SetPlayerRaceSelectable(Player(2), false)
    call SetPlayerController(Player(2), MAP_CONTROL_COMPUTER)
    call SetPlayerTeam(Player(2), 0)
endfunction
