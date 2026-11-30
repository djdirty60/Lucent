"""3.0.26: on the info page the extra backgrounds a video add-on gives a title (ListItem.Art(fanart1) to fanart5,
Kodi 22 add-ons such as Lucent Video set them) take turns with the normal background, one every 10 seconds.

The helper calls tick() about once a second. It only sets Window(home).Property(lucent.fanart.idx); the variable
ItemFanart (xml/Variables.xml) picks the picture. Off with the skin setting lucent.fanart.cycle.off.
Titles without extra backgrounds (and Kodi 21) keep the normal background: nothing changes for them."""
import time

import xbmc
import xbmcgui

HOME = xbmcgui.Window(10000)
PROP = "lucent.fanart.idx"
EVERY = 10
STATE = {"title": None, "since": 0.0, "pos": 0}


def _clear():
    if HOME.getProperty(PROP):
        HOME.clearProperty(PROP)
    STATE.update(title=None, pos=0)


def tick():
    if xbmc.getCondVisibility("Skin.HasSetting(lucent.fanart.cycle.off) | !Window.IsVisible(movieinformation)"):
        _clear()
        return
    title = xbmc.getInfoLabel("ListItem.DBID") + "|" + xbmc.getInfoLabel("ListItem.Label") + "|" + xbmc.getInfoLabel("ListItem.Year")
    extra = [n for n in range(1, 6) if xbmc.getInfoLabel(f"ListItem.Art(fanart{n})")]
    now = time.time()
    if title != STATE["title"]:                 # another title: start again with its normal background
        if HOME.getProperty(PROP):
            HOME.clearProperty(PROP)
        STATE.update(title=title, since=now, pos=0)
        return
    if not extra or now - STATE["since"] < EVERY:
        return
    order = [0] + extra                         # 0 = the normal background
    STATE["pos"] = (STATE["pos"] + 1) % len(order)
    STATE["since"] = now
    if order[STATE["pos"]]:
        HOME.setProperty(PROP, str(order[STATE["pos"]]))
    else:
        HOME.clearProperty(PROP)
