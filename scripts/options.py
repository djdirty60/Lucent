# -*- coding: utf-8 -*-
"""Lucent: the Options button on the info page of a film, series, season, episode or collection in the Kodi library.

    RunScript(special://skin/scripts/options.py)
    RunScript(special://skin/scripts/options.py,show)    3.0.30: the series of the seasons page (Options button there)

The same choices as Kodi's own Manage menu (which Kodi only offers from a list's context menu):
  Edit title  ·  Edit sort title  ·  Choose art  ·  Remove from library
A title the video add-on put in the library is removed through that add-on (and from your account's collection),
otherwise it would simply come back at its next library run.
"""
import os
import json
import time

import xbmc
import xbmcgui

NL = xbmc.getLanguage(xbmc.ISO_639_1) == "nl"
LV = "plugin.video.lucent"          # its library: special://profile/addon_data/plugin.video.lucent/library/

T = {
    "options": ("Options", "Opties"),
    "saved": ("Saved", "Opgeslagen"),
    "not_saved": ("Not saved: {0}", "Niet opgeslagen: {0}"),
    "none": ("None (remove this picture)", "Geen (deze afbeelding weghalen)"),
    "local": ("On your device", "Op je apparaat"),
    "count": ("{0} pictures", "{0} plaatjes"),
    "count1": ("1 picture", "1 plaatje"),
    "refresh_all": ("Refresh the whole library", "Hele bibliotheek vernieuwen"),
    "nothing": ("No pictures found for this type", "Geen afbeeldingen gevonden voor dit soort"),
    "remove_q": ("Remove [B]{0}[/B] from the library?", "[B]{0}[/B] uit de bibliotheek halen?"),
    "removed": ("Removed from the library", "Uit de bibliotheek gehaald"),
    "remove_part": ("Remove [B]{0}[/B] of {1} from the library?\n\nIt stays out, also after the next library update of the video add-on. "
                    "Nothing changes on your account.",
                    "[B]{0}[/B] van {1} uit de bibliotheek halen?\n\nHij blijft weg, ook na de volgende bibliotheekronde van de video-add-on. "
                    "Op je account verandert niets."),
    "season_word": ("season {0}", "seizoen {0}"),
    "refresh_eps": ("Refresh the information of all episodes too?", "Ook de informatie van alle afleveringen vernieuwen?"),
    "refreshing": ("Refreshing {0}...", "{0} wordt vernieuwd..."),
}
ART = {"poster": ("Poster", "Poster"), "fanart": ("Background", "Achtergrond"), "clearlogo": ("Logo", "Logo"),
       "landscape": ("Landscape", "Liggend"), "banner": ("Banner", "Banner"), "clearart": ("Clear art", "Clearart"),
       "discart": ("Disc", "Disc"), "keyart": ("Key art", "Keyart"), "thumb": ("Thumbnail", "Miniatuur"),
       "characterart": ("Characters", "Personages")}
# Kodi's own words for the menu (they are translated in every language)
EDIT_TITLE, EDIT_SORT, CHOOSE_ART, REMOVE = 16105, 16107, 13511, 646
KIND = {  # dbtype: (id field, details method, set method, remove method)
    "movie": ("movieid", "VideoLibrary.GetMovieDetails", "VideoLibrary.SetMovieDetails", "VideoLibrary.RemoveMovie"),
    "tvshow": ("tvshowid", "VideoLibrary.GetTVShowDetails", "VideoLibrary.SetTVShowDetails", "VideoLibrary.RemoveTVShow"),
    "episode": ("episodeid", "VideoLibrary.GetEpisodeDetails", "VideoLibrary.SetEpisodeDetails", "VideoLibrary.RemoveEpisode"),
    "season": ("seasonid", "VideoLibrary.GetSeasonDetails", "VideoLibrary.SetSeasonDetails", None),
    "set": ("setid", "VideoLibrary.GetMovieSetDetails", "VideoLibrary.SetMovieSetDetails", None),
}


def tr(key, *args):
    text = T[key][1 if NL else 0]
    return text.format(*args) if args else text


def loc(number):
    return xbmc.getLocalizedString(number)


def log(text):
    xbmc.log(f"[skin.lucent] options: {text}", xbmc.LOGINFO)


LAST_ERROR = [""]


def rpc(method, params):
    request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    try:
        answer = json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    except Exception as error:  # noqa: BLE001
        log(f"{method}: {error}")
        LAST_ERROR[0] = str(error)
        return None
    if "error" in answer:
        log(f"{method} {json.dumps(params)[:200]}: {answer['error']}")
        LAST_ERROR[0] = str((answer["error"].get("data") or {}).get("stack", {}).get("message") or answer["error"].get("message") or "")
        return None
    return answer.get("result")


def info(label):
    return xbmc.getInfoLabel(f"ListItem.{label}")


def _show_from_path(path):
    """videodb://tvshows/titles/901/ or .../titles/901/-1/ (all episodes) or .../genres/3/901/ -> 901."""
    path = str(path or "")
    if not path.startswith("videodb://tvshows/"):
        return 0
    parts = [p for p in path[len("videodb://tvshows/"):].split("?")[0].split("/") if p]
    numbers = [p for p in parts[1:] if p.isdigit()]
    if not numbers:
        return 0
    return int(numbers[0] if parts[0] == "titles" or len(numbers) == 1 else numbers[1])


def _show_from_title(title):
    if not title:
        return 0
    shows = (rpc("VideoLibrary.GetTVShows", {"filter": {"field": "title", "operator": "is", "value": title}}) or {}).get("tvshows") or []
    return shows[0]["tvshowid"] if len(shows) == 1 else 0


class Item:
    def __init__(self, show=False):
        self.show_mode = show
        if show:
            # 3.0.30: the Options button of the seasons page: the series itself, not the season under the cursor
            self.kind = "tvshow"
            self.title = info("TVShowTitle") or xbmc.getInfoLabel("Container.ShowTitle")
            self.dbid = (int(info("TvShowDBID") or 0) or _show_from_path(xbmc.getInfoLabel("Container.FolderPath"))
                         or _show_from_title(self.title))
            self.season = 0
            self.episode = 0
            self.show_dbid = self.dbid
            self.show_title = self.title
            details = (rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": self.dbid, "properties": ["file", "uniqueid"]}) or {}).get("tvshowdetails") or {} if self.dbid else {}
            self.tmdb = str((details.get("uniqueid") or {}).get("tmdb") or "")
            self.file = str(details.get("file") or "").replace("\\", "/")
            return
        self.kind = info("DBType")
        self.dbid = int(info("DBID") or 0)
        self.title = info("Title") or info("Label")
        self.season = int(info("Season") or -1) if self.kind in ("season", "episode") else 0
        self.episode = int(info("Episode") or 0) if self.kind == "episode" else 0
        self.show_dbid = int(info("TvShowDBID") or 0)
        self.show_title = info("TVShowTitle")
        self.tmdb = info("UniqueID(tmdb)")
        self.file = (info("FileNameAndPath") or info("Path")).replace("\\", "/")

    @property
    def ok(self):
        return self.kind in KIND and self.dbid > 0

    def ref(self):
        return {KIND[self.kind][0]: self.dbid}

    def lucent(self):
        """Written by the video add-on's library (then removing must go through it)."""
        if LV in self.file and self.tmdb.isdigit():
            return True
        if self.kind == "tvshow" and self.tmdb.isdigit():
            details = rpc(KIND["tvshow"][1], {"tvshowid": self.dbid, "properties": ["file"]}) or {}
            return LV in (details.get("tvshowdetails") or {}).get("file", "")
        return False

    def choices(self):
        out = []
        if self.kind != "season" or self.season > 0:
            out.append(("title", loc(EDIT_TITLE)))
        if self.kind in ("movie", "tvshow"):
            out.append(("sorttitle", loc(EDIT_SORT)))
        out.append(("art", loc(CHOOSE_ART)))
        if self.kind in ("movie", "tvshow", "episode") or (self.kind == "season" and self.season >= 0):
            out.append(("remove", loc(REMOVE)))
        out.append(("refresh", loc(184)))                  # 3.0.0: Kodi's Refresh (was a button of its own on the info page)
        if self.kind in ("movie", "tvshow"):
            out.append(("refreshall", tr("refresh_all")))  # 3.1.17: the whole library at once (librefresh.py)
        return out

    def show_tmdb(self):
        """For an episode or season of a series from the video add-on's library: the TMDB id of the series ('' else)."""
        if not self.show_dbid:
            return ""
        details = (rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": self.show_dbid, "properties": ["file", "uniqueid"]}) or {}).get("tvshowdetails") or {}
        tmdb = str((details.get("uniqueid") or {}).get("tmdb") or "")
        return tmdb if LV in details.get("file", "") and tmdb.isdigit() else ""

    def code(self):
        return f"S{self.season:02d}E{self.episode:02d}" if self.kind == "episode" else f"S{self.season:02d}"


def save(item, fields):
    result = rpc(KIND[item.kind][2], dict(item.ref(), **fields))
    if result is not None:
        xbmcgui.Dialog().notification(tr("options"), tr("saved"), xbmcgui.NOTIFICATION_INFO, 2000)
        return True
    # 3.0.31: say so when Kodi refuses the change (before, the menu just came back as if nothing happened)
    xbmcgui.Dialog().notification(tr("options"), tr("not_saved", LAST_ERROR[0] or "?"), xbmcgui.NOTIFICATION_ERROR, 6000)
    return False


class _Closed(Exception):
    """A dialog closed before anyone could use it."""


def edit_text(item, field, heading):
    details = rpc(KIND[item.kind][1], dict(item.ref(), properties=[field])) or {}
    current = next(iter(details.values()), {}).get(field, "") if details else ""
    shown = time.time()
    new = xbmcgui.Dialog().input(heading, defaultt=current or (item.title if field == "title" else ""))
    if not new and time.time() - shown < 0.3:                # closed at once by something else: stop (see run)
        raise _Closed()
    log(f"edit {item.kind} {item.dbid} {field}: {current!r} -> {new!r}")
    if new is None or new == current or (field == "title" and not new.strip()):
        return False
    return save(item, {field: new.strip()})


# 3.1.11: TMDB's own picture lists, added under what Kodi has stored (Kodi keeps only what the scraper or the video
# add-on wrote, often 10 or 20 per kind). Kind -> TMDB list; "w500"/"original" for the picture, "w300" for the preview.
TMDB_ART = {"poster": "posters", "fanart": "backdrops", "landscape": "backdrops", "clearlogo": "logos", "thumb": "stills"}


def tmdb_more(item, kind):
    """Every TMDB picture of this kind for the film/series (season poster, episode still); [] when unknown or offline."""
    key = TMDB_ART.get(kind)
    if not key:
        return []
    if item.kind == "movie" and item.tmdb.isdigit():
        path = f"movie/{item.tmdb}/images"
    elif item.kind == "tvshow" and item.tmdb.isdigit():
        path = f"tv/{item.tmdb}/images"
    else:
        show = ""
        if item.show_dbid:
            details = (rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": item.show_dbid, "properties": ["uniqueid"]}) or {}).get("tvshowdetails") or {}
            show = str((details.get("uniqueid") or {}).get("tmdb") or "")
        if not show.isdigit():
            return []
        if item.kind == "season" and kind == "poster" and item.season >= 0:
            path = f"tv/{show}/season/{item.season}/images"
        elif item.kind == "episode" and kind == "thumb" and item.season >= 0 and item.episode > 0:
            path = f"tv/{show}/season/{item.season}/episode/{item.episode}/images"
        else:
            return []
    try:
        import info
        import urllib.parse
        data = info.http(info.TMDB + path + "?" + urllib.parse.urlencode({"api_key": info.tmdb_key()}))
    except Exception as exc:  # noqa: BLE001 - no internet or no TMDB: just Kodi's own list
        log(f"tmdb art {path}: {exc}")
        return []
    rows = [r for r in data.get(key) or [] if r.get("file_path") and not r["file_path"].endswith(".svg")]
    if kind == "fanart":                                         # backgrounds without text, landscape with text first
        rows = [r for r in rows if not r.get("iso_639_1")] or rows
    elif kind == "landscape":
        rows = [r for r in rows if r.get("iso_639_1")] or rows
    wanted = "nl" if NL else "en"
    rank = {wanted: 0, "en": 1, None: 2}
    rows.sort(key=lambda r: (rank.get(r.get("iso_639_1"), 3), -(r.get("vote_average") or 0)))
    big = "original" if kind == "clearlogo" else ("w1280" if key in ("backdrops", "stills") else "w780")
    return [{"url": "https://image.tmdb.org/t/p/%s%s" % (big, r["file_path"]),
             "previewurl": "https://image.tmdb.org/t/p/w300%s" % r["file_path"]} for r in rows]


def art_source(url):
    """3.1.15: where a picture comes from, shown under its name in Choose art."""
    import urllib.parse
    u = urllib.parse.unquote(url or "").lower()
    for host, name in (("mediux", "MediUX"), ("fanart.tv", "fanart.tv"), ("tmdb.org", "TMDb"), ("themoviedb", "TMDb"),
                       ("tvdb", "TheTVDB"), ("imdb", "IMDb"), ("media-amazon", "IMDb")):
        if host in u:
            return name
    if u.startswith(("http://", "https://", "image://http")):
        return urllib.parse.urlparse(u.replace("image://", "", 1)).netloc
    return tr("local") if u else ""


SOURCE_ORDER = ["MediUX", "fanart.tv", "TMDb"]                  # 3.1.16: order of the sources in Choose art


def pick_from(kind, title, entries, preselect):
    """The picture list: list to the left, big preview beside it (DialogSelect with lucent.artpick)."""
    home = xbmcgui.Window(10000)
    home.setProperty("lucent.artpick", kind)
    try:
        return xbmcgui.Dialog().select(title, entries, useDetails=True, preselect=preselect)
    finally:
        home.clearProperty("lucent.artpick")


CHOICES = "special://profile/addon_data/skin.lucent/artchoices.json"


def remember_choice(item, kind, value):
    """3.1.17: the pictures you chose yourself, by the title's file (its library number can change on a refresh).
    librefresh.py puts them back after refreshing the whole library."""
    if item.kind not in ("movie", "tvshow"):
        return
    details = next(iter((rpc(KIND[item.kind][1], dict(item.ref(), properties=["file"])) or {}).values()), {}) or {}
    file = details.get("file") or ""
    if not file:
        return
    import xbmcvfs
    path = xbmcvfs.translatePath(CHOICES)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:  # noqa: BLE001 - not there yet
        data = {}
    data.setdefault(f"{item.kind}|{file}", {})[kind] = value
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
    except Exception as exc:  # noqa: BLE001
        log(f"choices not saved: {exc}")


def choose_art(item):
    """Type list -> pictures of that type. Back from the pictures returns to the type list, back from there to Options."""
    kinds = (rpc("VideoLibrary.GetAvailableArtTypes", {"item": item.ref()}) or {}).get("availablearttypes") or []
    order = list(ART)
    kinds = sorted(set(kinds) | {"poster", "fanart"}, key=lambda k: order.index(k) if k in order else 99)
    labels = [ART.get(k, (k, k))[1 if NL else 0] for k in kinds]
    pick = 0
    while True:
        pick = xbmcgui.Dialog().select(loc(CHOOSE_ART), labels, preselect=pick)
        if pick < 0:
            return False                                         # back: to the Options menu
        kind = kinds[pick]
        found = (rpc("VideoLibrary.GetAvailableArt", {"item": item.ref(), "arttype": kind}) or {}).get("availableart") or []
        have = {(a.get("url") or "").rsplit("/", 1)[-1] for a in found}
        found += [a for a in tmdb_more(item, kind) if a["url"].rsplit("/", 1)[-1] not in have]   # 3.1.11: the whole list
        if not found:
            xbmcgui.Dialog().notification(tr("options"), tr("nothing"), xbmcgui.NOTIFICATION_INFO, 3000)
            continue
        # 3.1.16: first the source (MediUX, fanart.tv, TMDb, ...), then its pictures; Back from the pictures returns to
        # the sources, Back from there to the picture types. With one source the pictures come straight away.
        groups = {}
        for art in found:
            groups.setdefault(art_source(art.get("url")), []).append(art)
        names = sorted(groups, key=lambda g: (SOURCE_ORDER.index(g) if g in SOURCE_ORDER else len(SOURCE_ORDER), g))
        src = 0
        while True:
            if len(names) > 1:
                rows = []
                for g in names:
                    first = groups[g][0]
                    li = xbmcgui.ListItem(g, tr("count1") if len(groups[g]) == 1 else tr("count", len(groups[g])))
                    thumb = first.get("previewurl") or first.get("url") or ""
                    li.setArt({"thumb": thumb, "icon": thumb})
                    li.setProperty("full", first.get("url") or thumb)
                    rows.append(li)
                src = pick_from(kind, labels[pick], rows, src)
                if src < 0:
                    break                                        # back: to the list of picture types
                title, pics = f"{labels[pick]} · {names[src]}", groups[names[src]]
            else:
                title, pics = labels[pick], found
            entries = [xbmcgui.ListItem(tr("none"))]
            for n, art in enumerate(pics, start=1):
                li = xbmcgui.ListItem(f"{labels[pick]} {n}", art_source(art.get("url")))     # 3.1.15: source on line two
                thumb = art.get("previewurl") or art.get("url") or ""
                li.setArt({"thumb": thumb, "icon": thumb})
                li.setProperty("full", art.get("url") or thumb)  # the big preview next to the list
                entries.append(li)
            choice = pick_from(kind, title, entries, 1)
            if choice < 0:
                if len(names) > 1:
                    continue                                     # back: to the list of sources
                break                                            # back: to the list of picture types
            value = None if choice == 0 else pics[choice - 1].get("url")
            if save(item, {"art": {kind: value}}):
                remember_choice(item, kind, value)               # 3.1.17: kept when the whole library is refreshed
                return True
            return False


def remove(item):
    if item.kind in ("episode", "season"):
        return remove_part(item)
    if item.lucent():                                            # the video add-on asks and removes it (also from the account)
        xbmc.executebuiltin("Dialog.Close(movieinformation)")
        kind = "movie" if item.kind == "movie" else "tvshow"
        xbmc.executebuiltin(f"RunPlugin(plugin://{LV}/?action=library_remove&type={kind}&tmdb={item.tmdb})")
        return True
    if not xbmcgui.Dialog().yesno(loc(REMOVE), tr("remove_q", item.title)):
        return False
    xbmc.executebuiltin("Dialog.Close(movieinformation)")
    rpc(KIND[item.kind][3], item.ref())
    xbmcgui.Dialog().notification(tr("options"), tr("removed"), xbmcgui.NOTIFICATION_INFO, 2500)
    xbmc.sleep(500)
    xbmc.executebuiltin("Container.Refresh")
    return True


def remove_part(item):
    """One episode or a whole season. Of a series from the video add-on's library it goes through that add-on, which
    keeps it out for good (otherwise its next run would bring it back); of any other series Kodi forgets the episode(s)."""
    what = item.code() if item.kind == "episode" else tr("season_word", item.season)
    show = item.show_title or item.title
    if not xbmcgui.Dialog().yesno(loc(REMOVE), tr("remove_part", what, show)):
        return False
    xbmc.executebuiltin("Dialog.Close(movieinformation)")
    tmdb = item.show_tmdb()
    if tmdb:
        part = f"&episode={item.episode}" if item.kind == "episode" else ""
        xbmc.executebuiltin(f"RunPlugin(plugin://{LV}/?action=library_skip&tmdb={tmdb}&season={item.season}{part})")
    elif item.kind == "episode":
        rpc("VideoLibrary.RemoveEpisode", {"episodeid": item.dbid})
        xbmcgui.Dialog().notification(tr("options"), tr("removed"), xbmcgui.NOTIFICATION_INFO, 2500)
    else:
        episodes = (rpc("VideoLibrary.GetEpisodes", {"tvshowid": item.show_dbid, "season": item.season}) or {}).get("episodes") or []
        for ep in episodes:
            rpc("VideoLibrary.RemoveEpisode", {"episodeid": ep["episodeid"]})
        xbmcgui.Dialog().notification(tr("options"), tr("removed"), xbmcgui.NOTIFICATION_INFO, 2500)
    xbmc.sleep(500)
    xbmc.executebuiltin("Container.Refresh")
    return True                                                  # removed: the menu does not come back


def reopen(item):
    """Kodi's info page does not refresh by itself: show it again with the new title or picture."""
    xbmc.executebuiltin("Container.Refresh")
    if not xbmc.getCondVisibility("Window.IsActive(videos)"):
        return
    xbmc.executebuiltin("Dialog.Close(movieinformation)")
    monitor = xbmc.Monitor()
    for _ in range(20):
        if not xbmc.getCondVisibility("Window.IsActive(movieinformation)") or monitor.waitForAbort(0.1):
            break
    for _ in range(20):                                   # wait for the refreshed list, then open the same item again
        if xbmc.getInfoLabel("Container.ListItem.DBID") == str(item.dbid) and not xbmc.getCondVisibility("Container.IsUpdating"):
            xbmc.executebuiltin("Action(Info)")
            return
        if monitor.waitForAbort(0.15):
            return


class _Watch(xbmc.Monitor):
    """Notes when the video library changes (the refresh job of Kodi writes the series and its episodes)."""
    def __init__(self):
        super().__init__()
        self.last = 0.0

    def onNotification(self, sender, method, data):  # noqa: N802
        if method in ("VideoLibrary.OnUpdate", "VideoLibrary.OnScanFinished"):
            self.last = time.time()


def refresh_show(item):
    """3.0.31: Refresh on the seasons page: Kodi's own library refresh of the series (like Refresh on its info page),
    optionally with all its episodes; afterwards the seasons page is reloaded."""
    episodes = xbmcgui.Dialog().yesno(loc(184), tr("refresh_eps"))
    watch = _Watch()
    if rpc("VideoLibrary.RefreshTVShow", {"tvshowid": item.dbid, "refreshepisodes": bool(episodes)}) is None:
        return
    log(f"refresh tvshow {item.dbid} (episodes: {bool(episodes)})")
    xbmcgui.Dialog().notification(item.title or loc(184), tr("refreshing", item.title or ""), xbmcgui.NOTIFICATION_INFO, 3000, False)
    start = time.time()
    while not watch.abortRequested() and time.time() - start < 180:   # wait for the job: first change, then 3 quiet s
        if watch.waitForAbort(0.5):
            return
        if watch.last and time.time() - watch.last > 3:
            break
    xbmc.executebuiltin("Container.Refresh")


def run(show=False):
    item = Item(show)
    if not item.ok:
        log(f"not a library item ({item.kind} {item.dbid})")
        return
    choices = item.choices()
    pick = 0
    monitor = xbmc.Monitor()
    quick = 0
    while not monitor.abortRequested():                          # back from a choice returns here, back here closes
        home = xbmcgui.Window(10000)
        home.setProperty("lucent.smallselect", "1")             # DialogSelect: compact, in the middle of the screen
        home.setProperty("lucent.select.kicker", item.title or item.show_title or "")   # 3.0.33: small line above 'Opties'
        shown = time.time()
        try:
            pick = xbmcgui.Dialog().select(tr("options"), [label for _key, label in choices], preselect=pick)
        finally:
            home.clearProperty("lucent.smallselect")
            home.clearProperty("lucent.select.kicker")
        if pick < 0:
            return
        # 3.0.31: a menu that answers at once was closed by something else (Kodi closing its dialogs, a second copy):
        # nobody chose. Without this check the menu and the keyboard kept opening and closing each other.
        quick = quick + 1 if time.time() - shown < 0.3 else 0
        if quick >= 2:
            log("menu closed by something else, stopped")
            return
        key = choices[pick][0]
        changed = False
        try:
            if key == "title":
                changed = edit_text(item, "title", loc(EDIT_TITLE))
            elif key == "sorttitle":
                changed = edit_text(item, "sorttitle", loc(EDIT_SORT))
        except _Closed:
            log("keyboard closed by something else, stopped")
            return
        if key == "art":
            changed = choose_art(item)
        elif key == "remove":
            if remove(item):
                if item.show_mode:                          # the seasons of a removed series: back to the list
                    xbmc.executebuiltin("Action(ParentDir)")
                return
            continue
        elif key == "refreshall":
            xbmc.executebuiltin("RunScript(special://skin/scripts/librefresh.py)")
            return
        elif key == "refresh":
            if item.kind in ("movie", "tvshow") and item.lucent():
                # 3.1.16: a title of the video add-on's library: the add-on first writes its .nfo again (MediUX, TMDb,
                # fanart.tv pictures), then lets Kodi refresh (refresh_title, Lucent Video 1.0.32); Kodi's own Refresh
                # would only read the old .nfo
                if not item.show_mode:
                    xbmc.executebuiltin("Dialog.Close(movieinformation)")
                log(f"refresh {item.kind} {item.dbid} via the video add-on")
                xbmc.executebuiltin(f"RunPlugin(plugin://{LV}/?action=refresh_title&dbtype={item.kind}&dbid={item.dbid})")
            elif item.show_mode:                              # 3.0.31: the seasons page has no info page: refresh the series itself
                refresh_show(item)
            else:
                xbmc.executebuiltin("SendClick(movieinformation,6)")   # the info page's own Refresh (control 6)
            return
        if changed:
            time.sleep(0.2)
            if item.show_mode:
                xbmc.executebuiltin("Container.Refresh")
            else:
                reopen(item)
            return


BUSY = "lucent.options.busy"


if __name__ == "__main__":
    import sys
    # 3.0.31: one Options menu at a time. On a slow box the menu takes about 2 s to come up; pressing OK again started a
    # second copy, and two copies sharing Kodi's one keyboard kept closing and reopening it (Kodi had to be restarted).
    _home = xbmcgui.Window(10000)
    _busy = _home.getProperty(BUSY)
    if _busy and time.time() - float(_busy or 0) < 600:
        log("already open, second press ignored")
    else:
        _home.setProperty(BUSY, str(time.time()))
        try:
            run(show=len(sys.argv) > 1 and sys.argv[1] == "show")
        finally:
            _home.clearProperty(BUSY)
