# __init__.pyi
from collections.abc import Coroutine, Callable
from typing import Any, Optional

# Base
class handle(int):
    pass

class agent(handle):
    pass

# widget hierarchy
class widget(agent):
    pass

class unit(widget):
    pass

class destructable(widget):
    pass

class item(widget):
    pass

# ability hierarchy
class ability(agent):
    pass

class buff(ability):
    pass

# boolexpr hierarchy
class boolexpr(agent):
    pass

class conditionfunc(boolexpr):
    pass

class filterfunc(boolexpr):
    pass

# gamestate hierarchy
class gamestate(handle):
    pass

class igamestate(gamestate):
    pass

class fgamestate(gamestate):
    pass

# eventid hierarchy
class eventid(handle):
    pass

class gameevent(eventid):
    pass

class playerevent(eventid):
    pass

class playerunitevent(eventid):
    pass

class unitevent(eventid):
    pass

class limitop(eventid):
    pass

class widgetevent(eventid):
    pass

class dialogevent(eventid):
    pass

# agent subclasses
class event(agent):
    pass

class player(agent):
    pass

class force(agent):
    pass

class group(agent):
    pass

class trigger(agent):
    pass

class triggercondition(agent):
    pass

class triggeraction(handle):
    pass

class timer(agent):
    pass

class location(agent):
    pass

class region(agent):
    pass

class rect(agent):
    pass

class sound(agent):
    pass

class fogmodifier(agent):
    pass

class dialog(agent):
    pass

class button(agent):
    pass

class quest(agent):
    pass

class questitem(agent):
    pass

class defeatcondition(agent):
    pass

class timerdialog(agent):
    pass

class leaderboard(agent):
    pass

class multiboard(agent):
    pass

class multiboarditem(agent):
    pass

class trackable(agent):
    pass

class gamecache(agent):
    pass

class hashtable(agent):
    pass

# handle subclasses (primitive enums)
class race(handle):
    pass

class alliancetype(handle):
    pass

class racepreference(handle):
    pass

class playerstate(handle):
    pass

class playerscore(handle):
    pass

class playergameresult(handle):
    pass

class unitstate(handle):
    pass

class aidifficulty(handle):
    pass

class unittype(handle):
    pass

class gamespeed(handle):
    pass

class gamedifficulty(handle):
    pass

class gametype(handle):
    pass

class mapflag(handle):
    pass

class mapvisibility(handle):
    pass

class mapsetting(handle):
    pass

class mapdensity(handle):
    pass

class mapcontrol(handle):
    pass

class playerslotstate(handle):
    pass

class volumegroup(handle):
    pass

class camerafield(handle):
    pass

class camerasetup(handle):
    pass

class playercolor(handle):
    pass

class placement(handle):
    pass

class startlocprio(handle):
    pass

class raritycontrol(handle):
    pass

class blendmode(handle):
    pass

class texmapflags(handle):
    pass

class effect(agent):
    pass

class effecttype(handle):
    pass

class weathereffect(handle):
    pass

class terraindeformation(handle):
    pass

class fogstate(handle):
    pass

class version(handle):
    pass

class itemtype(handle):
    pass

class texttag(handle):
    pass

class attacktype(handle):
    pass

class damagetype(handle):
    pass

class weapontype(handle):
    pass

class soundtype(handle):
    pass

class lightning(handle):
    pass

class pathingtype(handle):
    pass

class image(handle):
    pass

class ubersplat(handle):
    pass

class unitpool(handle):
    pass

class itempool(handle):
    pass



# KKAPI extended handle types
class dzeffectgroup(agent):
    pass

type code = Callable[[], None] | Callable[[], bool] | Callable[[], Coroutine[Any, Any, None]]
