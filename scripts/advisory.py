# -*- coding: utf-8 -*-
"""Lucent 3.1.21: a content advisory at the top left when a film or episode starts, and again after a pause.

Like on Netflix: a red bar with the Kijkwijzer age and its descriptors (Geweld, Angst, Grof taalgebruik, ...) for 12
seconds, from TMDB (release dates of a film, content ratings of a series, the Netherlands first, then Belgium). IMDb's
parents guide (with Mild/Moderate) refused us (403), so there is no weight. An episode uses its series. Answers are
kept for 30 days (advisory.json); a title without Kijkwijzer descriptors shows nothing.
Off with Skin settings > Kijken > Melding over de inhoud bij het starten (Skin.HasSetting(lucent.advisory.off)).
The helper creates the Watcher once.
"""
import json
import threading
import time

import xbmc
import xbmcgui
import xbmcvfs

HOME = xbmcgui.Window(10000)
FILE = "special://profile/addon_data/skin.lucent/advisory.json"
KEEP_DAYS = 30
SHOW = 12                                                        # seconds on screen
P = "lucent.advisory."
NL = xbmc.getLanguage(xbmc.ISO_639_1) == "nl"

# Kijkwijzer (as TMDB gives it for the Netherlands): word in the descriptor -> (English, Dutch), in this order
KINDS = [
    (("geweld", "violen"), ("Violence", "Geweld")),
    (("angst", "fear", "frighten", "horror"), ("Fear", "Angst")),
    (("seks", "sex", "nud"), ("Sex", "Seks")),
    (("discrimin",), ("Discrimination", "Discriminatie")),
    (("drug", "alcohol", "substance"), ("Drugs/alcohol", "Drugs/alcohol")),
    (("taal", "language", "profan"), ("Bad language", "Grof taalgebruik")),
]
COUNTRIES = ("NL", "BE")                                         # Kijkwijzer (Belgium uses it too)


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


def tmdb_of():
    """(kind, TMDB number) of what plays: the series for an episode, else the film."""
    if xbmc.getInfoLabel("VideoPlayer.TVShowTitle"):
        show = xbmc.getInfoLabel("VideoPlayer.TvShowDBID")
        if show.isdigit():
            ids = (rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": int(show), "properties": ["uniqueid"]})
                   .get("tvshowdetails") or {}).get("uniqueid") or {}
            if str(ids.get("tmdb", "")).isdigit():
                return "tv", str(ids["tmdb"])
        for label in ("VideoPlayer.Property(tvshow.tmdb_id)", "VideoPlayer.TvShow.UniqueID(tmdb)"):
            number = xbmc.getInfoLabel(label)
            if number.isdigit():
                return "tv", number
        return "tv", ""
    number = xbmc.getInfoLabel("VideoPlayer.UniqueID(tmdb)")
    if number.isdigit():
        return "movie", number
    dbid = xbmc.getInfoLabel("VideoPlayer.DBID")
    if dbid.isdigit():
        ids = (rpc("VideoLibrary.GetMovieDetails", {"movieid": int(dbid), "properties": ["uniqueid"]})
               .get("moviedetails") or {}).get("uniqueid") or {}
        if str(ids.get("tmdb", "")).isdigit():
            return "movie", str(ids["tmdb"])
    return "movie", ""


def parse(kind, data):
    """[age, [descriptor, ...]] from TMDB's release dates (film) or content ratings (series), Dutch Kijkwijzer first."""
    for country in COUNTRIES:
        for row in data.get("results") or []:
            if row.get("iso_3166_1") != country:
                continue
            if kind == "movie":
                dates = row.get("release_dates") or []
                best = next((d for d in dates if d.get("descriptors")), None) or next(
                    (d for d in dates if d.get("certification")), None) or {}
                age, words = best.get("certification") or "", best.get("descriptors") or []
            else:
                age, words = row.get("rating") or "", row.get("descriptors") or []
            if age or words:
                return [age, words]
    return ["", []]


def lines_for(words):
    """The descriptors in Kijkwijzer's order and words; unknown ones as TMDB gives them."""
    out, seen = [], set()
    for keys, names in KINDS:
        if any(k in w.lower() for w in words for k in keys):
            out.append(names[1 if NL else 0])
            seen.update(w for w in words if any(k in w.lower() for k in keys))
    out += [w for w in words if w not in seen]
    return out


def guide(kind, tmdb):
    """[age, [line, ...]] for a film or series; kept for 30 days."""
    key = f"{kind}:{tmdb}"
    data = load()
    hit = data.get(key)
    if hit is not None:
        return hit.get("guide") or ["", []]
    try:
        import info
        path = "release_dates" if kind == "movie" else "content_ratings"
        answer = info.http(f"{info.TMDB}{kind}/{tmdb}/{path}?api_key={info.tmdb_key()}")
    except Exception as exc:  # noqa: BLE001 - no internet: no advisory
        log(f"tmdb {key}: {exc}")
        return ["", []]
    age, words = parse(kind, answer or {})
    result = [age, lines_for(words)]
    data[key] = {"guide": result, "at": time.time()}
    save(data)
    log(f"{key}: {result}")
    return result


def clear():
    for n in range(1, 7):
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
            kind, tmdb = tmdb_of()
            age, lines = guide(kind, tmdb) if tmdb else ["", []]
            self.lines = ([("Kijkwijzer " if NL else "Age rating ") + age] if age else []) + lines if lines else []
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
        for n, line in enumerate(self.lines[:6], start=1):
            HOME.setProperty(f"{P}{n}", f"[COLOR FFC9C9C9]{line}[/COLOR]" if n == 1 and line.startswith(("Kijkwijzer", "Age")) else line)
        HOME.setProperty(P + "count", str(min(6, len(self.lines))))
        HOME.setProperty(P + "show", "1")
        self.token += 1
        token = self.token
        threading.Thread(target=self.hide_later, args=(token,), daemon=True).start()

    def hide_later(self, token):
        xbmc.Monitor().waitForAbort(SHOW)
        if token == self.token:
            HOME.clearProperty(P + "show")
