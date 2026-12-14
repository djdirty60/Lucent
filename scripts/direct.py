# -*- coding: utf-8 -*-
"""Lucent 3.1.0: the copies of the sources of the Home rows (used by rows.py).

Every source of a row (an add-on folder, a library list ...) is kept as a copy in addon_data/skin.lucent/direct/: the
items with their info, art and the add-on's own properties (Files.GetDirectory with customproperties). rows.py builds
the rows of Home from these copies, and fetches a source again with refresh() when its copy is old or something new
happened; a fetch that fails keeps the last good copy.
"""
import hashlib
import json
import os
import re
import threading
import time

import xbmc
import xbmcgui
import xbmcvfs

HOME = xbmcgui.Window(10000)
FOLDER = "special://profile/addon_data/skin.lucent/direct/"
FRESH_ACCOUNT = 5 * 60          # rows of your account (continue, next up, watchlist ...): fetched again after 5 minutes
FRESH_OTHER = 3 * 60 * 60       # other rows (popular, new ...): after 3 hours
ERRORS = FOLDER + "errors.json"  # 3.1.5: sources whose last fetch failed (rows manager: 'source gives an error')
_LOCK = threading.Lock()
ACCOUNT_WORDS = ("continue", "nextup", "next_up", "watching", "watchlist", "progress", "inprogress", "tonight",
                 "history", "collection", "trakt", "simkl", "lib_", "recent", "resume", "upnext", "up_next",
                 "next_episode", "nextepisode")   # 3.1.23 (#54): Red Light/POV 'build_next_episode' is your account too
FIELDS = ["title", "genre", "year", "rating", "playcount", "director", "trailer", "tagline", "plot", "plotoutline",
          "originaltitle", "lastplayed", "writer", "studio", "mpaa", "country", "premiered", "runtime", "votes",
          "firstaired", "season", "episode", "showtitle", "file", "resume", "tvshowid", "art", "uniqueid", "dateadded",
          "streamdetails", "userrating", "watchedepisodes", "tag", "mimetype"]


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


def fetch(src, size=0):
    """The row as the add-on gives it now (Files.GetDirectory runs the add-on), or None when it failed.
    size: how many titles the row wants (rows manager 'Titles'); the video add-on of the Lucent repository is asked
    for that many (&limit=, 3.1.6), other add-ons decide their own page size."""
    src = clean(src)
    if size and src.startswith("plugin://plugin.video.lucent/") and "limit=" not in src and "action=list" in src \
            and "name=service_row" not in src:          # 3.1.7: never for the streaming services row (its tiles)
        src += ("&" if "?" in src else "?") + f"limit={int(size)}"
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


def errors():
    """{key(src): time of the last failed fetch} - only sources whose last fetch failed."""
    try:
        with open(xbmcvfs.translatePath(ERRORS), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def note_error(src, failed):
    with _LOCK:
        data = errors()
        k = key(src)
        if not failed and k not in data:
            return
        if failed:
            data[k] = time.time()
        else:
            data.pop(k, None)
        try:
            os.makedirs(xbmcvfs.translatePath(FOLDER), exist_ok=True)
            tmp = xbmcvfs.translatePath(ERRORS) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            os.replace(tmp, xbmcvfs.translatePath(ERRORS))
        except OSError:
            pass


def refresh(src, reason="", size=0):
    """Fetch one row again and keep the copy; True when it is different from before."""
    items = fetch(src, size)
    note_error(src, items is None)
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
def addon_of(entry):
    """The add-on id when this entry is an add-on itself (a tile of addons://sources/..., or the root of an add-on)."""
    path = entry.get("file", "") or ""
    m = re.match(r"^(?:plugin|script)://([\w.\-]+)/?$", path) or re.match(r"^addons://[^?]*/([\w.\-]+\.[\w.\-]+)/?$", path)
    if m:
        return m.group(1)
    # 3.1.12: a film or episode of an add-on also carries addon.id (the add-on it comes from): that is no add-on tile
    # (it got the add-on menu Openen / Instellingen, and OK started the add-on instead of the title)
    if (entry.get("type") or "unknown") != "unknown" or "?" in path:
        return ""
    props = {k.lower(): v for k, v in (entry.get("customproperties") or {}).items()}
    return props.get("addon.id", "")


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
        args = dict(width=int(v.get("width") or 0), height=int(v.get("height") or 0), codec=v.get("codec", ""),
                    duration=int(v.get("duration") or 0))
        try:
            detail = xbmc.VideoStreamDetail(hdrType=v.get("hdrtype", ""), **args)
        except TypeError:                                 # Kodi 22 renamed it hdrtype (3.1.10: the card was dropped)
            try:
                detail = xbmc.VideoStreamDetail(hdrtype=v.get("hdrtype", ""), **args)
            except TypeError:
                detail = xbmc.VideoStreamDetail(**args)
        tag.addVideoStream(detail)
    for a in streams.get("audio") or []:
        tag.addAudioStream(xbmc.AudioStreamDetail(channels=int(a.get("channels") or 0), codec=a.get("codec", ""),
                                                  language=a.get("language", "")))
    props = dict(entry.get("customproperties") or {})
    folder = entry.get("filetype") == "directory"
    lower = {k.lower(): v for k, v in props.items()}
    addon = addon_of(entry)
    if addon:
        # 3.1.9: an add-on tile (Add-ons rows: video / program add-ons): never 'playable' - OK starts the add-on
        # (Home: RunAddon via lucent.addon), Kodi gave 'Playback failed' when it tried to play it
        props["lucent.addon"] = addon
        props["IsPlayable"] = "false"
    elif "lucent_open" in lower or "action=service_open" in entry.get("file", ""):
        props["IsPlayable"] = "false"                 # a streaming service tile of the video add-on: it opens its page
    elif not folder and "isplayable" not in lower:
        props["IsPlayable"] = "true"
    props["lucent.direct"] = "1"
    li.setProperties({k: str(v) for k, v in props.items()})
    li.setPath(entry.get("file", ""))
    return entry.get("file", ""), li, folder
