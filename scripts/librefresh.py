"""3.1.17: Refresh the whole video library at once (Skin settings > Bibliotheek vernieuwen, or Options on an info page).

Every film and series gets the same refresh as Options > Refresh, one after the other, in the background:
- a title of the video add-on's library goes through that add-on (refresh_title: it first writes its .nfo again
  with the MediUX, TMDB and fanart.tv pictures, then lets Kodi refresh it);
- any other title gets Kodi's own refresh (VideoLibrary.RefreshMovie / RefreshTVShow, episodes not again).
Pictures you chose yourself in Choose art (artchoices.json, written by options.py) are put back afterwards.
Started again while it runs, it asks whether to stop.
"""
import json
import time

import xbmc
import xbmcgui
import xbmcvfs

LV = "plugin.video.lucent"
CHOICES = "special://profile/addon_data/skin.lucent/artchoices.json"
HOME = xbmcgui.Window(10000)
BUSY = "lucent.librefresh"
STOP = "lucent.librefresh.stop"
WAIT = 90                                                        # seconds at most per title
NL = xbmc.getLanguage(xbmc.ISO_639_1) == "nl"

T = {
    "title": ("Refresh the whole library", "Hele bibliotheek vernieuwen"),
    "ask": ("Fetch the information and pictures of all {0} films and series again? Pictures you chose yourself stay. "
            "It runs in the background and can take a while.",
            "De informatie en plaatjes van alle {0} films en series opnieuw ophalen? Plaatjes die je zelf hebt gekozen "
            "blijven staan. Het loopt op de achtergrond en kan even duren."),
    "stop_q": ("The library is being refreshed. Stop?", "De bibliotheek wordt vernieuwd. Stoppen?"),
    "empty": ("There are no films or series in your library", "Er staan geen films of series in je bibliotheek"),
    "busy": ("{0} of {1}: {2}", "{0} van {1}: {2}"),
    "done": ("Library refreshed: {0} titles", "Bibliotheek vernieuwd: {0} titels"),
    "stopped": ("Stopped after {0} titles", "Gestopt na {0} titels"),
}


def tr(key, *args):
    text = T[key][1 if NL else 0]
    return text.format(*args) if args else text


def log(text):
    xbmc.log(f"[skin.lucent] librefresh: {text}", xbmc.LOGINFO)


def rpc(method, params):
    answer = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})))
    if "error" in answer:
        log(f"{method}: {answer['error']}")
        return None
    return answer.get("result")


class Watch(xbmc.Monitor):
    """Notes which library items Kodi has just written (VideoLibrary.OnUpdate)."""
    def __init__(self):
        super().__init__()
        self.done = []

    def onNotification(self, sender, method, data):  # noqa: N802
        if method != "VideoLibrary.OnUpdate":
            return
        try:
            item = (json.loads(data) or {}).get("item") or {}
        except ValueError:
            return
        self.done.append((item.get("type"), item.get("id")))


def choices():
    try:
        with open(xbmcvfs.translatePath(CHOICES), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001 - nothing chosen yet
        return {}


def titles():
    out = []
    for kind, method, key, idkey in (("movie", "VideoLibrary.GetMovies", "movies", "movieid"),
                                     ("tvshow", "VideoLibrary.GetTVShows", "tvshows", "tvshowid")):
        result = rpc(method, {"properties": ["file", "title"], "sort": {"method": "sorttitle"}}) or {}
        out += [(kind, row[idkey], row.get("file") or "", row.get("title") or row.get("label") or "") for row in result.get(key) or []]
    return out


def put_back(kind, file, mine):
    """Your own pictures for this title, on whatever library number it has now."""
    wanted = mine.get(f"{kind}|{file}")
    if not wanted:
        return
    method, key, idkey = (("VideoLibrary.GetMovies", "movies", "movieid") if kind == "movie"
                          else ("VideoLibrary.GetTVShows", "tvshows", "tvshowid"))
    found = (rpc(method, {"properties": ["file"], "filter": {"field": "path", "operator": "startswith",
                                                             "value": file.rsplit("/", 1)[0] + "/"}}) or {}).get(key) or []
    for row in found:
        if row.get("file") == file:
            setter = "VideoLibrary.SetMovieDetails" if kind == "movie" else "VideoLibrary.SetTVShowDetails"
            rpc(setter, {idkey: row[idkey], "art": wanted})
            log(f"own pictures back on {file}: {sorted(wanted)}")
            return


def main():
    if HOME.getProperty(BUSY):
        if xbmcgui.Dialog().yesno(tr("title"), tr("stop_q")):
            HOME.setProperty(STOP, "1")
        return
    todo = titles()
    if not todo:
        xbmcgui.Dialog().notification(tr("title"), tr("empty"), xbmcgui.NOTIFICATION_INFO, 3000)
        return
    if not xbmcgui.Dialog().yesno(tr("title"), tr("ask", len(todo))):
        return
    xbmc.executebuiltin("Dialog.Close(movieinformation)")
    HOME.setProperty(BUSY, "1")
    HOME.clearProperty(STOP)
    mine = choices()
    watch = Watch()
    bar = xbmcgui.DialogProgressBG()
    bar.create(tr("title"))
    count = 0
    try:
        for n, (kind, dbid, file, name) in enumerate(todo, start=1):
            if watch.abortRequested() or HOME.getProperty(STOP):
                break
            bar.update(int((n - 1) * 100 / len(todo)), tr("title"), tr("busy", n, len(todo), name))
            watch.done = []
            if LV in file:
                xbmc.executebuiltin(f"RunPlugin(plugin://{LV}/?action=refresh_title&dbtype={kind}&dbid={dbid})")
            else:
                params = {"movieid": dbid} if kind == "movie" else {"tvshowid": dbid, "refreshepisodes": False}
                rpc("VideoLibrary.RefreshMovie" if kind == "movie" else "VideoLibrary.RefreshTVShow", params)
            start = time.time()
            while time.time() - start < WAIT:                    # until Kodi wrote a film/series again (or time is up)
                if watch.waitForAbort(0.5) or HOME.getProperty(STOP):
                    break
                if any(t == kind for t, _id in watch.done):
                    watch.waitForAbort(1)
                    break
            else:
                log(f"no answer within {WAIT} s for {kind} {dbid} ({name})")
            put_back(kind, file, mine)
            count = n
    finally:
        bar.close()
        HOME.clearProperty(BUSY)
        stopped = bool(HOME.getProperty(STOP)) or count < len(todo)
        HOME.clearProperty(STOP)
    log(f"{count} of {len(todo)} titles refreshed")
    xbmcgui.Dialog().notification(tr("title"), tr("stopped", count) if stopped else tr("done", count),
                                  xbmcgui.NOTIFICATION_INFO, 5000)
    xbmc.executebuiltin("Container.Refresh")


if __name__ == "__main__":
    main()
