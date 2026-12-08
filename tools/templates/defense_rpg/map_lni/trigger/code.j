//TESH.scrollpos=0
//TESH.alwaysfold=0
#define MEMHACK_DISABLE_WENHAO 1
#define MEMHACK_INCLUDE_ALL 1
#include "memory_hack.j"
#define InitGlobals() InitGlobals() YDNL call python_init()

function python_init takes nothing returns nothing
    call MHDebug_EnableConsole(true)
    call MHDebug_EnableCrashTracer(true)
    call MHPython_RunScript("war3map.py")
endfunction
