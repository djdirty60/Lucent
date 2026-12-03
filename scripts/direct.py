# -*- coding: utf-8 -*-
"""Lucent 3.0.35: Lucent Direct (Skin settings > Home and menu > Lucent Direct). Off by default.

With it on, a Home row of a video add-on comes from a copy Lucent keeps of that row, so it is there at once, also when
you switch tabs; the add-on itself only starts when you open or play a title. The copy is kept fresh in the background:

- the row path becomes plugin://skin.lucent/?direct=1&rev=<n>&src=<the add-on's own path> (Includes_Home.xml,
  NuvioW<n>Src); plugin.py hands it to serve() below, which lists the copy as full Kodi items (art, info, watched,
  resume, the add-on's own properties), so every badge, the hero, Info and the menu work as without Direct;
- the helper calls tick() every few seconds: a row is fetched again when its copy is old, right after you watched
  something, and when the add-on says it has new content (lucent.video.widgets, lucent.lib.changed); when a copy
  changed, lucent.direct.rev goes up and Kodi reloads the rows, from the copies, without waiting for the add-on.
"""
import hashlib
import json
import os
import time

import xbmc
import xbmcgui
import xbmcvfs

HOME = xbmcgui.Window(10000)
FOLDER = "special://profile/addon_data/skin.lucent/direct/"
ON = "Skin.HasSetting(lucent.direct)"
REV = "lucent.direct.rev"
FRESH_ACCOUNT = 5 * 60          # rows of your account (continue, next up, watchlist ...): fetched again after 5 minutes
FRESH_OTHER = 3 * 60 * 60       # other rows (popular, new ...): after 3 hours
USED = 7 * 24 * 3600            # only rows that were on Home this week are kept fresh
ACCOUNT_WORDS = ("continue", "nextup", "next_up", "watching", "watchlist", "progress", "inprogress", "tonight",
                 "history", "collection", "trakt", "simkl", "lib_", "recent", "resume", "upnext", "up_next")
FIELDS = ["title", "genre", "year", "rating", "playcount", "director", "trailer", "tagline", "plot", "plotoutline",
          "originaltitle", "lastplayed", "writer", "studio", "mpaa", "country", "premiered", "runtime", "votes",
          "firstaired", "season", "episode", "showtitle", "file", "resume", "tvshowid", "art", "uniqueid", "dateadded",
          "streamdetails", "userrating", "watchedepisodes", "tag", "mimetype"]
STATE = {"seen": {}, "busy": False, "last": 0.0, "playing": False}


def log(text):
    xbmc.log(f"[skin.lucent] direct: {text}", xbmc.LOGINFO)


def clean(src):
    """The add-on's own path without the parameters the skin adds to make Kodi reload a row."""
    parts = src.split("&")
    keep = [p for p in parts if not p.startswith(("reload=", "rev="))]
    return "&".join(keep)


def key(src):
    return hashlib.md5(clean(src).encode("utf-8")).hexdigest()


def path_of(src):
    return xbmcvfs.translatePath(FOLDER + key(src) + ".json")


def load(src):
    try:
        with open(path_of(src), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save(src, data):
    os.makedirs(xbmcvfs.translatePath(FOLDER), exist_ok=True)
    tmp = path_of(src) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path_of(src))


def fetch(src):
    """The row as the add-on gives it now (Files.GetDirectory runs the add-on), or None when it failed."""
    src = clean(src)
    for fields in (FIELDS + ["customproperties"], FIELDS):        # customproperties: Kodi 21 and newer
        req = {"jsonrpc": "2.0", "id": 1, "method": "Files.GetDirectory",
               "params": {"directory": src, "media": "video", "properties": fields}}
        try:
            res = json.loads(xbmc.executeJSONRPC(json.dumps(req)))
        except ValueError:
            return None
        if "error" in res:
            if fields[-1] == "customproperties":
                continue
            log(f"{src[:80]}: {res['error'].get('message', '')}")
            return None
        files = (res.get("result") or {}).get("files") or []
        return [f for f in files if f.get("label") != ".."]
    return None


def kind_of(items):
    kinds = [i.get("type") for i in items if i.get("type") in ("movie", "tvshow", "episode", "season")]
    if not kinds:
        return "videos"
    top = max(set(kinds), key=kinds.count)
    return {"movie": "movies", "tvshow": "tvshows", "episode": "episodes", "season": "seasons"}[top]


def is_account(src):
    low = src.lower()
    return any(w in low for w in ACCOUNT_WORDS)


def refresh(src, reason=""):
    """Fetch one row again and keep the copy; True when it is different from before."""
    items = fetch(src)
    if items is None:
        return False
    old = load(src) or {}
    data = {"src": clean(src), "at": time.time(), "used": old.get("used", time.time()), "content": kind_of(items), "items": items}
    changed = json.dumps(old.get("items"), sort_keys=True) != json.dumps(items, sort_keys=True)
    save(src, data)
    if changed:
        log(f"row new ({reason or 'old'}): {clean(src)[:90]} ({len(items)})")
    return changed


# ------------------------------------------------------------------ the plugin side: list a copy
def build(entry):
    li = xbmcgui.ListItem(entry.get("label", ""), entry.get("label2", "") or "", offscreen=True)
    art = dict(entry.get("art") or {})
    if entry.get("thumbnail") and "thumb" not in art:
        art["thumb"] = entry["thumbnail"]
    if entry.get("fanart") and "fanart" not in art:
        art["fanart"] = entry["fanart"]
    li.setArt(art)
    tag = li.getVideoInfoTag()
    kind = entry.get("type")
    if kind in ("movie", "tvshow", "season", "episode", "musicvideo", "set", "video"):
        tag.setMediaType(kind)
    tag.setTitle(entry.get("title") or entry.get("label", ""))
    calls = (("year", tag.setYear, int), ("plot", tag.setPlot, str), ("plotoutline", tag.setPlotOutline, str),
             ("tagline", tag.setTagLine, str), ("rating", tag.setRating, float), ("votes", tag.setVotes, int),
             ("userrating", tag.setUserRating, int), ("playcount", tag.setPlaycount, int), ("mpaa", tag.setMpaa, str),
             ("premiered", tag.setPremiered, str), ("firstaired", tag.setFirstAired, str), ("runtime", tag.setDuration, int),
             ("showtitle", tag.setTvShowTitle, str), ("originaltitle", tag.setOriginalTitle, str),
             ("trailer", tag.setTrailer, str), ("dateadded", tag.setDateAdded, str), ("lastplayed", tag.setLastPlayed, str))
    for name, setter, cast in calls:
        value = entry.get(name)
        if value not in (None, "", 0, 0.0) or (name == "playcount" and value is not None):
            try:
                setter(cast(value))
            except (TypeError, ValueError):
                pass
    if entry.get("season", -1) not in (-1, None):
        tag.setSeason(int(entry["season"]))
    if entry.get("episode", -1) not in (-1, None):
        tag.setEpisode(int(entry["episode"]))
    for name, setter in (("genre", tag.setGenres), ("director", tag.setDirectors), ("writer", tag.setWriters),
                         ("studio", tag.setStudios), ("country", tag.setCountries), ("tag", tag.setTags)):
        if entry.get(name):
            setter(list(entry[name]))
    ids = {k: str(v) for k, v in (entry.get("uniqueid") or {}).items() if v}
    if ids:
        tag.setUniqueIDs(ids, "tmdb" if "tmdb" in ids else next(iter(ids)))
    resume = entry.get("resume") or {}
    if resume.get("position"):
        tag.setResumePoint(float(resume["position"]), float(resume.get("total") or 0))
    streams = entry.get("streamdetails") or {}
    for v in streams.get("video") or []:
        tag.addVideoStream(xbmc.VideoStreamDetail(width=int(v.get("width") or 0), height=int(v.get("height") or 0),
                                                  codec=v.get("codec", ""), duration=int(v.get("duration") or 0),
                                                  hdrType=v.get("hdrtype", "")))
    for a in streams.get("audio") or []:
        tag.addAudioStream(xbmc.AudioStreamDetail(channels=int(a.get("channels") or 0), codec=a.get("codec", ""),
                                                  language=a.get("language", "")))
    props = dict(entry.get("customproperties") or {})
    folder = entry.get("filetype") == "directory"
    if not folder and "IsPlayable" not in props and "isplayable" not in {k.lower() for k in props}:
        props["IsPlayable"] = "true"
    props["lucent.direct"] = "1"
    li.setProperties({k: str(v) for k, v in props.items()})
    li.setPath(entry.get("file", ""))
    return entry.get("file", ""), li, folder


def serve(handle, query):
    """plugin.py: list the copy of the row in the query (after &src=, as written, so nothing in it gets lost)."""
    import xbmcplugin
    src = query.split("&src=", 1)[1] if "&src=" in query else ""
    data = load(src) if src else None
    if data is None and src:                        # the first time: fetch it now (as slow as without Direct)
        refresh(src, "first")
        data = load(src)
    rows = []
    if data:
        data["used"] = time.time()
        try:
            save(src, data)
        except OSError:
            pass
        for entry in data.get("items") or []:
            try:
                rows.append(build(entry))
            except Exception as error:  # noqa: BLE001 - one odd item does not empty the row
                log(f"item: {type(error).__name__}: {error}")
    xbmcplugin.setContent(handle, (data or {}).get("content", "videos"))
    xbmcplugin.addDirectoryItems(handle, rows, len(rows))
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)


# ------------------------------------------------------------------ the service side: keep the copies fresh
def tick():
    """helper.py, every few seconds while Kodi runs."""
    if not xbmc.getCondVisibility(ON) or STATE["busy"]:
        return
    now = time.time()
    reasons = []
    for prop in ("lucent.video.widgets", "lucent.lib.changed"):     # the add-on or the library says: something new
        value = HOME.getProperty(prop)
        if STATE["seen"].get(prop, value) != value:
            reasons.append(prop)
        STATE["seen"][prop] = value
    playing = xbmc.getCondVisibility("Player.HasVideo")
    if STATE["playing"] and not playing:
        STATE["after_play"] = now + 15                               # after watching: give the add-on 15 s, then fetch
    STATE["playing"] = playing
    if playing or xbmc.getCondVisibility("System.HasActiveModalDialog"):
        return
    after_play = STATE.get("after_play") and now >= STATE["after_play"]
    if not reasons and not after_play and now - STATE["last"] < 20:
        return
    STATE["last"] = now
    if after_play:
        STATE["after_play"] = 0
        reasons.append("watched")
    import threading
    STATE["busy"] = True
    threading.Thread(target=_round, args=(reasons,), daemon=True).start()


def _round(reasons):
    try:
        changed = False
        folder = xbmcvfs.translatePath(FOLDER)
        names = os.listdir(folder) if os.path.isdir(folder) else []
        now = time.time()
        for name in names:
            if not name.endswith(".json") or xbmc.Monitor().abortRequested():
                continue
            try:
                with open(os.path.join(folder, name), encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, ValueError):
                continue
            src = data.get("src", "")
            if not src:
                continue
            if now - data.get("used", 0) > USED:
                os.remove(os.path.join(folder, name))               # not on Home for a week: let it go
                continue
            account = is_account(src)
            old = now - data.get("at", 0) > (FRESH_ACCOUNT if account else FRESH_OTHER)
            pushed = bool(reasons) and (account or "lucent.video.widgets" in reasons and "plugin.video.lucent" in src)
            if old or pushed:
                changed = refresh(src, ",".join(reasons) if pushed else "") or changed
        if changed:
            HOME.setProperty(REV, str(int(time.time())))
    except Exception as error:  # noqa: BLE001
        log(f"round: {type(error).__name__}: {error}")
    finally:
        STATE["busy"] = False


def clear():
    """Skin settings: throw all copies away (they come back the next time a row is shown)."""
    folder = xbmcvfs.translatePath(FOLDER)
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass
    HOME.setProperty(REV, str(int(time.time())))
