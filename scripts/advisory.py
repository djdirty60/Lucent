# -*- coding: utf-8 -*-
"""Lucent 3.1.21: a content advisory at the top left when a film or episode starts, and again after a pause.

Like on Netflix: a red bar with lines such as "Geweld · Matig" for 12 seconds. The lines come from IMDb's parents guide
(violence, bad language, alcohol/drugs, frightening, sex/nudity) with their weight (mild, moderate, severe); kinds
rated "none" are left out. An episode uses its series. Answers are kept for 30 days (advisory.json).
Off with Skin settings > Kijken > Melding over de inhoud bij het starten (Skin.HasSetting(lucent.advisory.off)).
The helper creates the Watcher once.
"""
import json
import threading
import time
import urllib.request

import xbmc
import xbmcgui
import xbmcvfs

HOME = xbmcgui.Window(10000)
FILE = "special://profile/addon_data/skin.lucent/advisory.json"
KEEP_DAYS = 30
SHOW = 12                                                        # seconds on screen
P = "lucent.advisory."
NL = xbmc.getLanguage(xbmc.ISO_639_1) == "nl"

KINDS = {                                                        # IMDb category id -> (English, Dutch), in this order
    "VIOLENCE": ("Violence", "Geweld"),
    "FRIGHTENING": ("Frightening", "Beangstigend"),
    "NUDITY": ("Sex/nudity", "Seks/naakt"),
    "PROFANITY": ("Bad language", "Grof taalgebruik"),
    "ALCOHOL": ("Alcohol/drugs", "Alcohol/drugs"),
}
WEIGHT = {"MILD": ("Mild", "Licht"), "MODERATE": ("Moderate", "Matig"), "SEVERE": ("Severe", "Heftig")}
QUERY = ('query G($id: ID!) { title(id: $id) { parentsGuide { categories { category { id text } '
         'severity { id text } } } } }')


def log(text):
    xbmc.log(f"[skin.lucent] advisory: {text}", xbmc.LOGINFO)


def rpc(method, params):
    answer = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})))
    return answer.get("result") or {}


def load():
    try:
        with xbmcvfs.File(FILE) as fh:
            data = json.loads(fh.read() or "{}")
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save(data):
    cutoff = time.time() - KEEP_DAYS * 86400
    data = {k: v for k, v in data.items() if v.get("at", 0) > cutoff}
    try:
        xbmcvfs.mkdirs("special://profile/addon_data/skin.lucent/")
        with xbmcvfs.File(FILE, "w") as fh:
            fh.write(json.dumps(data))
    except Exception:  # noqa: BLE001
        pass


def imdb_id():
    """The IMDb number of what plays: the series for an episode, else the film."""
    if xbmc.getInfoLabel("VideoPlayer.TVShowTitle"):
        show = xbmc.getInfoLabel("VideoPlayer.TvShowDBID")
        if show.isdigit():
            ids = (rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": int(show), "properties": ["uniqueid"]})
                   .get("tvshowdetails") or {}).get("uniqueid") or {}
            if str(ids.get("imdb", "")).startswith("tt"):
                return ids["imdb"]
        return tmdb_imdb("tv", xbmc.getInfoLabel("VideoPlayer.UniqueID(tmdb)") if not show.isdigit() else "")
    number = xbmc.getInfoLabel("VideoPlayer.IMDBNumber")
    if number.startswith("tt"):
        return number
    dbid = xbmc.getInfoLabel("VideoPlayer.DBID")
    if dbid.isdigit():
        ids = (rpc("VideoLibrary.GetMovieDetails", {"movieid": int(dbid), "properties": ["uniqueid"]})
               .get("moviedetails") or {}).get("uniqueid") or {}
        if str(ids.get("imdb", "")).startswith("tt"):
            return ids["imdb"]
    return tmdb_imdb("movie", xbmc.getInfoLabel("VideoPlayer.UniqueID(tmdb)"))


def tmdb_imdb(kind, tmdb):
    """No IMDb number from Kodi: ask TMDB (the skin's own key, as on the info page)."""
    if not tmdb.isdigit():
        return ""
    try:
        import info
        data = info.http(f"{info.TMDB}{kind}/{tmdb}/external_ids?api_key={info.tmdb_key()}")
        return data.get("imdb_id") or ""
    except Exception as exc:  # noqa: BLE001
        log(f"tmdb {kind} {tmdb}: {exc}")
        return ""


def guide(imdb):
    """[(kind id, weight id), ...] from IMDb's parents guide; kept for 30 days."""
    data = load()
    hit = data.get(imdb)
    if hit is not None:
        return hit.get("lines") or []
    body = json.dumps({"query": QUERY, "variables": {"id": imdb}}).encode()
    request = urllib.request.Request("https://api.graphql.imdb.com/", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=8) as answer:
            result = json.loads(answer.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - no internet: no advisory
        log(f"imdb {imdb}: {exc}")
        return []
    cats = ((((result.get("data") or {}).get("title") or {}).get("parentsGuide") or {}).get("categories")) or []
    lines = []
    for cat in cats:
        kind = ((cat.get("category") or {}).get("id") or "").upper()
        weight = ((cat.get("severity") or {}).get("id") or "").upper()
        if kind in KINDS and weight in WEIGHT:
            lines.append([kind, weight])
    lines.sort(key=lambda kw: list(KINDS).index(kw[0]))
    data[imdb] = {"lines": lines, "at": time.time()}
    save(data)
    log(f"{imdb}: {lines or 'nothing above none'}")
    return lines


def clear():
    for n in range(1, 6):
        HOME.clearProperty(f"{P}{n}")
    HOME.clearProperty(P + "count")
    HOME.clearProperty(P + "show")


class Watcher(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.token = 0

    def wanted(self):
        return (not xbmc.getCondVisibility("Skin.HasSetting(lucent.advisory.off)") and self.isPlayingVideo()
                and xbmc.getInfoLabel("VideoPlayer.Content") in ("movies", "episodes", "")
                and not xbmc.getCondVisibility("VideoPlayer.HasEpg | Pvr.IsPlayingTv"))

    def onAVStarted(self):  # noqa: N802 - Kodi callback name
        self.lines = []
        clear()
        try:
            if not self.wanted():
                return
            imdb = imdb_id()
            self.lines = guide(imdb) if imdb else []
            self.show()
        except Exception as exc:  # noqa: BLE001 - never break playback
            log(f"start: {exc}")

    def onPlayBackResumed(self):  # noqa: N802
        if self.lines and self.wanted():
            self.show()

    def onPlayBackPaused(self):  # noqa: N802
        clear()

    def onPlayBackStopped(self):  # noqa: N802
        self.lines = []
        clear()

    onPlayBackEnded = onPlayBackStopped

    def show(self):
        if not self.lines:
            return
        clear()
        for n, (kind, weight) in enumerate(self.lines[:5], start=1):
            HOME.setProperty(f"{P}{n}", f"{KINDS[kind][1 if NL else 0]}[COLOR FFC9C9C9]  ·  {WEIGHT[weight][1 if NL else 0]}[/COLOR]")
        HOME.setProperty(P + "count", str(min(5, len(self.lines))))
        HOME.setProperty(P + "show", "1")
        self.token += 1
        token = self.token
        threading.Thread(target=self.hide_later, args=(token,), daemon=True).start()

    def hide_later(self, token):
        xbmc.Monitor().waitForAbort(SHOW)
        if token == self.token:
            HOME.clearProperty(P + "show")
