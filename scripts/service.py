"""Lucent: one streaming service in a pop-up (Lucent_Service.xml), as the example Wilfried chose: at the top
the title you stand on, big (line above it, title, year · genre · age · score, story, Watch / Trailer / My list), under
it rows under each other as on Home: Continue watching, Top 10 today, New, Coming soon (with the date), Popular and Top
rated. At the top right All / Films / Series.

  RunScript(special://skin/scripts/service.py,<TMDb provider id>,<name>,<logo url>[,lucentvideo])

The rows come from the video add-on (action=list&name=service_list&kind=...), fetched here (Files.GetDirectory) so a
row that is empty or that the add-on does not know (yet) is simply left out. OK on a title opens its page, Back closes
the pop-up.
"""
import sys
import threading
import time
import urllib.parse

import xbmc
import xbmcaddon
import xbmcgui

import direct

HOME = xbmcgui.Window(10000)
NL = xbmc.getLanguage(xbmc.ISO_639_1) == "nl"
CLOSE = (9, 10, 92, 216, 247, 257, 275, 61467, 61448)
LV = "plugin://plugin.video.lucent/?action=list&name=service_list&provider={0}&kind={1}&widget=1"
# list id, kind in the video add-on, how many, row title, line above the title of the hero
ROWS = [(811, "continue", 0, ("Continue watching", "Verder kijken"), ("Continue watching", "Verder kijken")),
        (812, "top10", 10, ("Top 10 today", "Top 10 vandaag"), ("Number {n} on {s} today", "Nummer {n} op {s} vandaag")),
        (813, "new", 0, ("New", "Nieuw"), ("New on {s}", "Nieuw op {s}")),
        (814, "soon", 0, ("Coming soon", "Binnenkort"), ("Coming soon on {s}", "Binnenkort op {s}")),
        (815, "pop", 0, ("Popular", "Populair"), ("Popular on {s}", "Populair op {s}")),
        (816, "top", 0, ("Top rated", "Best beoordeeld"), ("Top rated on {s}", "Best beoordeeld op {s}"))]
ROW_IDS = [r[0] for r in ROWS]
KIND_IDS = {701: "all", 702: "movie", 703: "tv"}
TYPES = {"movie": ("Film", "Film"), "tvshow": ("Series", "Serie"), "episode": ("Episode", "Aflevering"), "season": ("Season", "Seizoen")}
ACCENT = [("netflix", "FFE50914"), ("disney", "FF1E6BFF"), ("hbo", "FF8A3FFC"), ("max", "FF2F6BFF"), ("apple", "FFC9CDD2"),
          ("prime", "FF00A8E1"), ("amazon", "FF00A8E1"), ("hulu", "FF1CE783"), ("paramount", "FF0064FF"), ("peacock", "FFF2C94C"),
          ("skyshowtime", "FF7B61FF"), ("videoland", "FFE4002B"), ("viaplay", "FFE3007E"), ("starz", "FFDDDDDD")]
DAYS = (("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), ("ma", "di", "wo", "do", "vr", "za", "zo"))
MONTHS = (("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
          ("jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"))


def t(en, nl):
    return nl if NL else en


def tr(pair, **values):
    text = pair[1] if NL else pair[0]
    return text.format(**values) if values else text


def log(text):
    xbmc.log(f"[skin.lucent] service.py: {text}", xbmc.LOGINFO)


def nice_date(iso):
    """'2026-12-11' -> 'vr 11 dec' / 'Fri 11 Dec'."""
    try:
        day = time.strptime(iso[:10], "%Y-%m-%d")
    except (TypeError, ValueError):
        return ""
    return f"{DAYS[NL][day.tm_wday]} {day.tm_mday} {MONTHS[NL][day.tm_mon - 1]}"


def props_of(entry):
    return {k.lower(): v for k, v in (entry.get("customproperties") or {}).items()}


def tmdb_of(entry):
    return str((entry.get("uniqueid") or {}).get("tmdb") or props_of(entry).get("tmdb_id") or "")


def age_of(mpaa):
    text = (mpaa or "").replace("Rated ", "").strip()
    if ":" in text:
        text = text.split(":")[-1]
    if "-" in text and text.split("-")[0].isalpha() and len(text.split("-")[0]) == 2:
        text = text.split("-", 1)[1]
    return text.strip()


class Service(xbmcgui.WindowXMLDialog):
    def setup(self, pid, name, logo, source=""):
        self.pid, self.name, self.logo = pid, name, logo
        self.closed = False
        self.gen = 0
        self.data = {}
        self.totals = {}
        self.row = 0
        self.seen = None
        self.lock = threading.Lock()

    def onInit(self):
        self.setProperty("svc.name", self.name)
        self.setProperty("svc.logo", self.logo)
        low = (self.name or "").lower()
        self.setProperty("svc.accent", next((c for k, c in ACCENT if k in low), "FFDCE2E7"))
        for key, en, nl in (("all", "All", "Alles"), ("movies", "Films", "Films"), ("series", "Series", "Series"),
                            ("watch", "Watch", "Kijken"), ("trailer", "Trailer", "Trailer"), ("list", "My list", "Mijn lijst"),
                            ("empty", "Nothing here (yet) for this service.", "Hier staat (nog) niets voor deze dienst."),
                            ("loading", "Loading ...", "Bezig met laden ...")):
            self.setProperty(f"svc.t.{key}", t(en, nl))
        for cid, _kind, _n, title, _kick in ROWS:
            self.setProperty(f"svc.title.{cid}", tr(title))
        self.setProperty("svc.sub.812", t(f"the most popular on {self.name}", f"het populairst op {self.name}"))
        if not self.getProperty("svc.kind"):
            self.setProperty("svc.kind", "all")
        self.load()
        if not getattr(self, "watching", False):
            self.watching = True
            threading.Thread(target=self.watch, daemon=True).start()
            threading.Thread(target=self.follow, daemon=True).start()

    # ----------------------------------------------------------------- the rows
    def load(self):
        """(Again) all rows for All / Films / Series, each in its own thread."""
        self.gen += 1
        self.data = {}
        self.setProperty("svc.loading", "1")
        self.clearProperty("svc.none")
        self.clearProperty("svc.firstrow")
        for cid in ROW_IDS:
            self.clearProperty(f"svc.has.{cid}")
            try:
                self.getControl(cid).reset()
            except RuntimeError:
                pass
        self.pending = len(ROWS)
        for row in ROWS:
            threading.Thread(target=self.fetch_row, args=(self.gen, self.getProperty("svc.kind") or "all", row), daemon=True).start()

    def fetch(self, kind):
        return direct.fetch(LV.format(self.pid, kind))

    def fetch_row(self, gen, kind, row):
        cid, name, most, _title, _kick = row
        items = None
        try:
            items = self.fetch(name + kind)
            if items is None and kind == "all":           # the video add-on has no 'all' list (yet): films and series mixed
                films, series = self.fetch(name + "movie") or [], self.fetch(name + "tv") or []
                items = [x for pair in zip(films, series) for x in pair] + films[len(series):] + series[len(films):]
            items = [x for x in (items or []) if tmdb_of(x) or x.get("file")]
        except Exception as error:  # noqa: BLE001
            log(f"{name}{kind}: {type(error).__name__}: {error}")
        if most:
            items = (items or [])[:most]
        if gen != self.gen or self.closed:
            return
        for x in items or []:
            total = props_of(x).get("lucent.total")
            if name == "pop" and total and x.get("type") in ("movie", "tvshow"):
                self.totals.setdefault(x["type"], total)
        self.show_totals()
        self.fill(cid, name, items or [])
        with self.lock:
            self.first_row()
            self.pending -= 1
            done = self.pending <= 0
        if done:
            self.clearProperty("svc.loading")
            if not any(self.data.get(c) for c in ROW_IDS):
                self.setProperty("svc.none", "1")

    def fill(self, cid, name, items):
        out = []
        for n, entry in enumerate(items):
            try:
                li = direct.build(entry)[1]
            except Exception as error:  # noqa: BLE001
                log(f"build: {error}")
                continue
            li.setProperty("svc.n", str(n + 1))
            if name == "soon":
                li.setProperty("svc.date", nice_date(props_of(entry).get("lucent.soon.date", "")))
                li.setProperty("svc.label", props_of(entry).get("lucent.soon.label", ""))
            out.append(li)
        self.data[cid] = items
        if not out:
            return
        try:
            ctl = self.getControl(cid)
            ctl.reset()
            ctl.addItems(out)
        except RuntimeError:
            return
        self.setProperty(f"svc.has.{cid}", "1")

    def first_row(self):
        """When the rows above it are known: the cursor goes to the first row that has titles (in the order of the page,
        not the one that happened to come in first)."""
        if self.row:
            return
        for cid in ROW_IDS:
            if cid not in self.data:
                return                                    # a row above is still coming
            if self.data[cid]:
                self.row = cid
                self.setProperty("svc.firstrow", str(cid))
                if self.getFocusId() not in (701, 702, 703, 901, 902, 903):
                    self.setFocusId(cid)
                self.hero(cid)
                return

    def show_totals(self):
        parts = []
        if self.totals.get("movie"):
            parts.append(t(f"{self.totals['movie']} films", f"{self.totals['movie']} films"))
        if self.totals.get("tvshow"):
            parts.append(t(f"{self.totals['tvshow']} series", f"{self.totals['tvshow']} series"))
        self.setProperty("svc.count", " · ".join(parts))

    # ----------------------------------------------------------------- the title at the top
    def current(self, cid=None):
        cid = cid or self.row
        items = self.data.get(cid) or []
        try:
            pos = self.getControl(cid).getSelectedPosition()
        except (RuntimeError, TypeError):
            return cid, None
        return cid, (items[pos] if 0 <= pos < len(items) else None)

    def hero(self, cid):
        cid, entry = self.current(cid)
        if not entry:
            return
        self.row = cid
        self.setProperty("svc.scrolled", "" if str(cid) == self.getProperty("svc.firstrow") else "1")
        row = next(r for r in ROWS if r[0] == cid)
        try:
            n = self.getControl(cid).getSelectedPosition() + 1
        except RuntimeError:
            n = 1
        kick = [tr(row[4], n=n, s=self.name)]
        if row[1] == "soon":
            date = nice_date(props_of(entry).get("lucent.soon.date", ""))
            if date:
                kick.append(date)
        kick.append(tr(TYPES.get(entry.get("type"), ("", ""))) or "")
        resume = entry.get("resume") or {}
        if row[1] == "continue" and resume.get("total") and resume.get("position"):
            left = int((float(resume["total"]) - float(resume["position"])) // 60)
            if left > 0:
                kick.append(t(f"{left} min left", f"nog {left} min"))
        title = entry.get("title") or entry.get("label", "")
        if entry.get("type") == "episode" and entry.get("showtitle"):
            title = entry["showtitle"]
        art = entry.get("art") or {}
        rating = entry.get("rating") or 0
        year = str(entry.get("year") or "")
        genre = " / ".join((entry.get("genre") or [])[:2])
        age = age_of(entry.get("mpaa"))
        score = f"★ {float(rating):.1f}" if rating else ""
        before = " · ".join(x for x in (year, genre) if x)
        if age:
            meta, after = (before + " · ") if before else "", (" · " + score) if score else ""
        else:
            meta, after = " · ".join(x for x in (before, score) if x), ""
        values = {"kick": " · ".join(k for k in kick if k), "title": title, "meta": meta, "age": age, "after": after,
                  "plot": entry.get("plot") or "",
                  "fan": art.get("fanart") or art.get("tvshow.fanart") or art.get("landscape") or entry.get("fanart") or "",
                  "soon": "1" if row[1] == "soon" else ""}
        for k, v in values.items():
            self.setProperty(f"svc.h.{k}", v)

    def follow(self):
        """The title at the top follows the cursor in the rows (also while you hold a key)."""
        mon = xbmc.Monitor()
        while not self.closed and not mon.abortRequested():
            try:
                cid = self.getFocusId()
                if cid in ROW_IDS:
                    spot = (cid, self.getControl(cid).getSelectedPosition())
                    if spot != self.seen:
                        self.seen = spot
                        self.hero(cid)
            except (RuntimeError, TypeError):
                pass
            if mon.waitForAbort(0.1):
                return

    # ----------------------------------------------------------------- buttons
    def onClick(self, cid):
        if cid in KIND_IDS:
            if self.getProperty("svc.kind") != KIND_IDS[cid]:
                self.setProperty("svc.kind", KIND_IDS[cid])
                self.row = 0
                self.seen = None
                self.load()
            return
        if cid == 902:
            self.trailer()
            return
        if cid == 903:
            if self.row:
                xbmc.executebuiltin(f"RunScript(special://skin/scripts/info.py,lists,{self.row})")
            return
        if cid not in ROW_IDS and cid != 901:
            return
        if cid in ROW_IDS:
            self.row = cid
        _cid, entry = self.current()
        if not entry:
            return
        tmdb_id = tmdb_of(entry)
        if not tmdb_id:
            return
        kind = "tv" if entry.get("type") in ("tvshow", "episode", "season") else "movie"
        HOME.setProperty("nuvio.open.tmdb", tmdb_id)
        HOME.setProperty("nuvio.open.type", kind)
        HOME.clearProperty("nuvio.open.trakt")
        xbmc.executebuiltin("RunScript(special://skin/scripts/info.py,open,path)")

    def trailer(self):
        """The title's trailer from TMDb, played through the YouTube add-on."""
        _cid, entry = self.current()
        if not entry:
            return
        tmdb_id = tmdb_of(entry)
        kind = "tv" if entry.get("type") in ("tvshow", "episode", "season") else "movie"
        key = ""
        if tmdb_id.isdigit():
            try:
                import info
                lang = "nl" if NL else "en"
                videos = info.tmdb(f"{kind}/{tmdb_id}/videos", include_video_language=f"{lang},en,null").get("results") or []
                videos = [v for v in videos if v.get("site") == "YouTube" and v.get("key")]
                order = ["Trailer", "Teaser", "Clip"]
                videos.sort(key=lambda v: (order.index(v.get("type")) if v.get("type") in order else 99, not v.get("official")))
                key = videos[0]["key"] if videos else ""
            except Exception as error:  # noqa: BLE001
                xbmc.log(f"[skin.lucent] service.py trailer: {error}", xbmc.LOGINFO)
        if not key:
            xbmcgui.Dialog().notification(self.name or "Lucent", t("No trailer found", "Geen trailer gevonden"), xbmcgui.NOTIFICATION_INFO, 3000)
            return
        self.close()
        import info
        xbmc.executebuiltin(f"PlayMedia({info.trailer_url(key, tmdb_id, kind)})")   # 3.0.24: Lucent Trailers when installed

    def watch(self):
        """While the pop-up is open: when a title page opened from it is left with Play, the pop-up goes away.
        It sits above everything, so the seasons of a series opened behind it and it looked as if Play did nothing.
        (A title in the lists opens its page through the video add-on, so this watches instead of hooking the click.)"""
        mon = xbmc.Monitor()
        page = False
        HOME.clearProperty("lucent.svc.folder")
        while not self.closed and not mon.abortRequested():
            folder = HOME.getProperty("lucent.svc.folder")
            if folder:                                  # a series was clicked: its seasons open (info.py seasons)
                HOME.clearProperty("lucent.svc.folder")
                self.close()
                mon.waitForAbort(0.3)
                xbmc.executebuiltin(f'ActivateWindow(Videos,"{folder}",return)')
                return
            if xbmc.getCondVisibility("Window.IsVisible(movieinformation) | Window.IsVisible(1180)"):
                page = True
            elif page:
                if mon.waitForAbort(1.5):            # a next page (similar title, a person ...) may come up
                    return
                if xbmc.getCondVisibility("Window.IsVisible(movieinformation) | Window.IsVisible(1180)"):
                    continue
                page = False
                leave = HOME.getProperty("nuvio.open.leave")
                folder = HOME.getProperty("nuvio.open.folder")
                xbmc.log(f"[skin.lucent] service.py: page closed, leave={leave!r} folder={bool(folder)}", xbmc.LOGINFO)
                if leave or xbmc.getCondVisibility("Player.HasVideo"):
                    self.close()
                    # Play on a series page: Kodi cannot open the seasons under this pop-up, so it is done here
                    if folder and not xbmc.getCondVisibility("Player.HasVideo"):
                        mon.waitForAbort(0.3)
                        xbmc.executebuiltin(f'ActivateWindow(Videos,"{folder}",return)')
                    return
            if mon.waitForAbort(0.3):
                return

    def close(self):
        self.closed = True
        super().close()

    def onAction(self, action):
        if action.getId() in CLOSE:
            self.close()


def main():
    args = sys.argv[1:]
    if not args or not args[0].isdigit():
        return
    name = urllib.parse.unquote(args[1]) if len(args) > 1 else ""
    logo = urllib.parse.unquote(args[2]) if len(args) > 2 else ""
    window = Service("Lucent_Service.xml", xbmcaddon.Addon("skin.lucent").getAddonInfo("path"), "Default", "1080i")
    window.setup(args[0], name, logo, args[3] if len(args) > 3 else "")
    window.doModal()
    window.closed = True
    del window


main()
