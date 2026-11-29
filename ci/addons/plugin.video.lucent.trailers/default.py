"""CI stand-in for Lucent Trailers: logs the address it was asked for and plays a local clip."""
import sys
import time

import xbmc
import xbmcgui
import xbmcplugin
import xbmcvfs

xbmc.log(f"[ci-lucenttrailers] resolve {sys.argv[0]}{sys.argv[2]}", xbmc.LOGINFO)
time.sleep(2)
xbmcgui.Window(10000).setProperty("lucent.trailers.playing", "1")
xbmcgui.Window(10000).setProperty("lucent.trailers.zoom", "1.33")   # like "Always zoom in"
path = xbmcvfs.translatePath("special://home/addons/plugin.video.lucent/resources/formattest/hevc4k.mp4")
xbmcplugin.setResolvedUrl(int(sys.argv[1]), True, xbmcgui.ListItem(path=path))
