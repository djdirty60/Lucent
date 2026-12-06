"""CI stand-in for Seren: lists that are fast, slow, very slow, empty the first two times, or always empty."""
import json
import os
import sys
import time
import urllib.parse

import xbmcgui
import xbmcplugin

handle = int(sys.argv[1])
q = dict(urllib.parse.parse_qsl(sys.argv[2][1:]))
if q.get("play"):                                   # 2.1.21: play a title (resume test): the 120 s test video
    xbmcplugin.setResolvedUrl(handle, True, xbmcgui.ListItem(path="/tmp/ci/test.mkv", offscreen=True))
    sys.exit(0)
if q.get("list") == "rs":                             # 2.1.21: one half-watched episode of an add-on's own row
    li = xbmcgui.ListItem("Chapter 9", offscreen=True)
    tag = li.getVideoInfoTag()
    tag.setMediaType("episode"); tag.setTitle("Chapter 9"); tag.setTvShowTitle("Resume Show"); tag.setSeason(3); tag.setEpisode(7)
    tag.setPlot("The crew looks for a new place to dig, but the weather turns and the machines break down.")
    tag.setDuration(120); tag.setResumePoint(45, 120)
    li.setArt({"thumb": "/tmp/ci/art/fanart2.jpg", "fanart": "/tmp/ci/art/fanart2.jpg"})
    li.setProperty("IsPlayable", "true")
    xbmcplugin.setContent(handle, "episodes")
    xbmcplugin.addDirectoryItems(handle, [("plugin://plugin.video.fakeseren/?play=rs0", li, False)], 1)
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
    sys.exit(0)
kind = q.get("list", "fast")
if kind == "fail":                                          # 3.1.5: a source that gives an error (not logged in)
    xbmcplugin.endOfDirectory(handle, succeeded=False, cacheToDisc=False)
    sys.exit(0)
STATE = "/tmp/ci/fake_calls.json"
try:
    calls = json.load(open(STATE))
except Exception:
    calls = {}
calls[kind] = calls.get(kind, 0) + 1
os.makedirs("/tmp/ci", exist_ok=True)
json.dump(calls, open(STATE, "w"))
n = 60 if kind == "many" else 25
if kind.startswith("slow"):
    time.sleep(12)
elif kind.startswith("slower"):
    time.sleep(30)
elif kind == "flaky" and calls[kind] <= 2:
    n = 0
elif kind == "empty":
    n = 0
icon = "special://home/addons/plugin.video.fakeseren/icon.png"
ART = "special://home/addons/plugin.video.fakeseren/art/"
SHOW = ["Glasswork", "Red Harbour", "Lumen", "Night Ferry", "Northbound", "Copper Sky", "The Quiet Year", "Saltwater",
        "Hollow Pines", "Afterglow", "Paper Tigers", "Low Tide"]
GENRES = ["Drama", "Mystery", "Documentary", "Thriller", "Science fiction", "Comedy"]
PLOT = ("A fictional placeholder synopsis used for this screenshot. The real text comes from Trakt and TMDB through "
        "Seren, and wraps onto up to three lines here.")
if kind == "svc":
    # streaming services like the video add-on sends them: a square coloured logo as art, the skin's own logo as svclogo
    items = []
    for i, (name, key) in enumerate((("Netflix", "netflix"), ("Hulu", "hulu"), ("Starz", "starz"), ("MGM+", "mgm"),
                                     ("Peacock", "peacock"), ("AMC+", "amc"))):
        li = xbmcgui.ListItem(name, offscreen=True)
        sq = f"{ART}svc{i}.png"
        if i in (1, 2):      # 2.1.13: a service with its own picture (video add-on 1.0): no svclogo, the wide logo as clearlogo
            li.setArt({"poster": sq, "thumb": sq, "icon": sq, "landscape": sq, "clearlogo": f"special://skin/media/services/{key}.png", "fanart": ""})
        else:
            li.setArt({"poster": sq, "thumb": sq, "icon": sq, "landscape": sq, "fanart": ""})
            li.setProperty("svclogo", f"special://skin/media/services/{key}.png")
        li.setProperty("lucent_open", "1")
        li.setProperty("IsPlayable", "false")
        items.append((f"plugin://plugin.video.fakeseren/?list=fast&svc={i}", li, False))
    xbmcplugin.addDirectoryItems(handle, items, len(items))
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
elif kind == "seas":                        # 3.0.32: an add-on's season list of one series (series page, view 56)
    items = []
    for n in (1, 2, 3):
        li = xbmcgui.ListItem(f"Season {n}", offscreen=True)
        tag = li.getVideoInfoTag()
        tag.setMediaType("season")
        tag.setTvShowTitle("Noordzee")
        tag.setTitle(f"Season {n}")
        tag.setSeason(n)
        tag.setYear(2022)
        tag.setGenres(["Crime"])
        tag.setMpaa("16")
        tag.setPlot(PLOT)
        tag.setRating(8.1, 1200, "imdb", True)
        tag.setRating(7.9, 800, "tmdb", False)
        li.setArt({"poster": f"{ART}p{n}.jpg", "fanart": f"{ART}f{n}.jpg", "tvshow.fanart": f"{ART}f{n}.jpg"})
        items.append((f"plugin://plugin.video.fakeseren/?list=se&season={n}", li, True))
    xbmcplugin.setContent(handle, "seasons")
    xbmcplugin.addDirectoryItems(handle, items, len(items))
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
elif kind in ("sm", "ss", "se", "th", "thn", "one"):          # one: 3.1.4, the episodes of one season of one series
    TH = kind in ("th", "thn")
    NOID = kind == "thn"                      # 2.1.12: like TMDb Movies, no tvshow.tmdb_id at all                         # #19: episodes like TMDb Helper sends them (tvshow.tmdb_id, no Lucent properties)
    kind = "se" if TH else kind
    items = []
    BIG = "big=1" in sys.argv[2]                # 3.0.35: more than 12 titles, sorted by name, for the letter bar
    names = sorted(SHOW + [t + " II" for t in SHOW]) if BIG else SHOW
    for i, title in enumerate(names):
        li = xbmcgui.ListItem(title, offscreen=True)
        tag = li.getVideoInfoTag()
        tag.setTitle(title)
        tag.setYear(2016 + i % 9)
        tag.setRating(round(6.4 + (i * 7 % 30) / 10, 1))
        tag.setGenres([GENRES[i % 6], GENRES[(i + 2) % 6]])
        tag.setPlot(PLOT)
        tag.setMpaa("12")
        tag.setDuration((95 + i * 7 % 50) * 60)
        tag.setTrailer(f"plugin://plugin.video.youtube/play/?video_id=ci{kind}{i}")
        if kind in ("se", "one"):
            tag.setMediaType("episode")
            tag.setTvShowTitle("Show One" if kind == "one" else title)
            tag.setSeason(2)
            tag.setEpisode(7 + i)
            tag.setTitle(f"Chapter {5 + i}")
            li.setLabel(f"Chapter {5 + i}")
            if i % 2 == 0:
                tag.setResumePoint(600 + i * 300, 3000)
            if i in (0, 3):                       # season premiere (3 = already watched: badge left of the tick)
                tag.setEpisode(1)
            if i == 3:
                tag.setPlaycount(1)
            if NOID:                              # the episode's air date, as add-ons give it
                tag.setFirstAired("2026-11-01")
            if TH and not NOID:
                li.setProperty("tvshow.tmdb_id", str(1399 + i))
            if i == 1 and not TH:
                li.setProperty("lucent.season.finale", "1")
            if i in (2, 4):                       # TMDb Helper style (#19): episode_type on the item
                li.setProperty("episode_type", "season_finale" if i == 2 else "mid_season_finale")
            if i in (1, 2, 4, 5) and not TH:
                li.setProperty("lucent.season.left", "nog %d" % (i + 1))
                if i in (1, 2):                   # 2.1.16: the video add-on's count with this episode included
                    li.setProperty("lucent.season.towatch", "nog %d" % (i + 2))
                elif i == 4:
                    li.setProperty("lucent.season.towatch", "%d to watch" % (i + 2))
            li.setArt({"thumb": f"{ART}f{i}.jpg", "fanart": f"{ART}f{i}.jpg", "poster": f"{ART}p{i}.jpg", "landscape": f"{ART}f{i}.jpg"})
        else:
            tag.setMediaType("movie" if kind == "sm" else "tvshow")
            li.setArt({"poster": f"{ART}p{i}.jpg", "thumb": f"{ART}p{i}.jpg", "fanart": f"{ART}f{(i + 3) % 12}.jpg", "landscape": f"{ART}f{(i + 3) % 12}.jpg"})
        li.setProperty("IsPlayable", "true")
        items.append((f"plugin://plugin.video.fakeseren/?play={kind}{i}", li, False))
    xbmcplugin.setContent(handle, {"sm": "movies", "ss": "tvshows", "se": "episodes", "one": "episodes"}[kind])
    if BIG:
        xbmcplugin.addSortMethod(handle, xbmcplugin.SORT_METHOD_LABEL)
    xbmcplugin.addDirectoryItems(handle, items, len(items))
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
else:
    items = []
    NAMES = ["Mango", "Zebra", "Apple", "Kiwi", "Delta", "Banana", "Yankee", "Echo", "Lima", "Charlie", "Oscar", "Hotel",
             "Golf", "Nectar", "Fig", "Juliet", "Papa", "Quebec", "Romeo", "Sierra", "Tango", "Uniform", "Victor", "Whiskey", "Xray"]
    for i in range(n):
        title = NAMES[i] if kind in ("names", "labels") else f"{kind} {i + 1}"
        if kind == "icons":             # 3.0.15 (#40): folders with only their own transparent icon, like drives of a source
            li = xbmcgui.ListItem(f"Drive {i + 1}", offscreen=True)
            li.setArt({"thumb": ART + "drive.png", "icon": ART + "drive.png"})
            items.append((f"plugin://plugin.video.fakeseren/?list=fast&from={i}", li, True))
            continue
        if kind == "labels":            # an add-on folder that only gives names (no title, year ...), like many add-ons do
            li = xbmcgui.ListItem(title, offscreen=True)
            li.setArt({"poster": icon, "thumb": icon})
            items.append((f"plugin://plugin.video.fakeseren/?list=fast&from={i}", li, True))
            continue
        li = xbmcgui.ListItem(title, offscreen=True)
        tag = li.getVideoInfoTag()
        tag.setMediaType("movie")
        tag.setTitle(title)
        tag.setYear(2000 + (i * 7) % 25)
        tag.setRating(round(1 + (i * 3) % 9 + 0.5, 1))
        tag.setDateAdded(f"2026-01-{(i * 11) % 28 + 1:02d} 12:00:00")
        li.setArt({"poster": icon, "thumb": icon, "fanart": icon})
        if kind == "fast2x" and i < 6:              # 2.1.2 test: streaming service tiles, like the video add-on sends them
            keys = ("netflix", "hulu", "starz", "mgm", "peacock", "amc")
            sq = f"{ART}svc{i}.png"
            li.setArt({"poster": sq, "thumb": sq, "icon": sq, "landscape": sq})
            li.setProperty("svclogo", f"special://skin/media/services/{keys[i]}.png")
        li.setProperty("IsPlayable", "true")
        if kind == "folder":
            items.append((f"plugin://plugin.video.fakeseren/?list=fast&from={i}", li, True))
        else:
            items.append((f"plugin://plugin.video.fakeseren/?play={kind}{i}", li, False))
    xbmcplugin.setContent(handle, "movies")
    xbmcplugin.addDirectoryItems(handle, items, len(items))
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
