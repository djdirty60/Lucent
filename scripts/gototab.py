# -*- coding: utf-8 -*-
"""4.0.1: from the menu at the top in a list: open Home on the tab that was chosen.

The list sets Window(home).Property(lucent.gototab) to the tab number (property "tab" of HomeMenuItems). Home's menu
(list 9000) may hide tabs, so the position is looked up by that property, not counted.
"""
import xbmc
import xbmcgui

HOME = xbmcgui.Window(10000)


def main():
    wanted = HOME.getProperty("lucent.gototab")
    HOME.clearProperty("lucent.gototab")
    xbmc.executebuiltin("ActivateWindow(home)")
    monitor = xbmc.Monitor()
    for _ in range(40):                       # wait until Home and its menu are there (at most 4 s)
        if xbmc.getCondVisibility("Window.IsActive(home) + Integer.IsGreater(Container(9000).NumItems,0)"):
            break
        if monitor.waitForAbort(0.1):
            return
    if not wanted:
        return
    count = int(xbmc.getInfoLabel("Container(9000).NumItems") or 0)
    for index in range(count):
        if xbmc.getInfoLabel(f"Container(9000).ListItemAbsolute({index}).Property(tab)") == wanted:
            xbmc.executebuiltin(f"SetFocus(9000,{index},absolute)")
            return


if __name__ == "__main__":
    main()
