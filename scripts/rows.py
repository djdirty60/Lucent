# -*- coding: utf-8 -*-
"""Lucent 3.0.36: the rows of Home (replaces the old widget system and Lucent Direct).

Every row on Home is a slot (1-10). The helper runs RowService: it reads the rows you set for the tab you are on
(Skin.String nuvio.tab<T>.w<N>.* or nuvio.home.w<N>.*, plus rows.json for the extras), puts them in the slots as
Window(home) properties (lucent.slot.<n>.label/path/style/...), and the slot's list comes from
plugin://skin.lucent/?rows=1&id=<row>&rev=<n> (plugin.py -> serve()), which lists a ready copy at once.

- always at once: each source of a row is kept as a copy (direct.py); the row lists the copy, the source is fetched
  again in the background (account rows after 5 minutes, others after 3 hours, at once when the add-on or the library
  says there is something new, and 15 s after you watched something). All rows of all tabs are fetched once when
  Kodi starts, so even the first visit of a tab is at once.
- never empty: a row whose list is empty gets no slot, so its title disappears too; a source that fails keeps its
  last good copy.
- smart order: rows with a time rule that fits now come first, then rows with something new since your last visit,
  then the rest as you set them; a title already in a row higher up is left out lower down.
- composite rows: a row can have extra sources (rows.json); their titles are merged, doubles out, newest first.
- 'Only not seen' per row, 'All' opens the source itself, a 'new' counter per tab in the menu, and how often you
  watch something from each row (for the row manager).
"""
import hashlib
import json
import os
import threading
import time

import xbmc
import xbmcgui
import xbmcvfs

import direct

HOME = xbmcgui.Window(10000)
NL = xbmc.getLanguage(xbmc.ISO_639_1) == "nl"
RULE_TEXT = {"morning": ("on top in the morning", "'s ochtends bovenaan"), "afternoon": ("on top in the afternoon", "'s middags bovenaan"),
             "evening": ("on top in the evening", "'s avonds bovenaan"), "night": ("on top at night", "'s nachts bovenaan"),
             "weekend": ("on top at the weekend", "weekend bovenaan")}
NW = 10
KEYS = ("label", "path", "style", "sort", "limit", "timg", "bg", "notitle")
DATA = "special://profile/addon_data/skin.lucent/"
EXTRA = DATA + "rows.json"
FINAL = DATA + "rows/"
RULES = {"morning": (6, 12), "afternoon": (12, 18), "evening": (18, 23), "night": (23, 6), "weekend": None}
STATE = {"tab": None, "applied": "", "focus": "", "lock": threading.Lock(), "visit": (None, 0.0), "dirty": False}


def log(text):
    xbmc.log(f"[skin.lucent] rows: {text}", xbmc.LOGINFO)


def label(text):
    return xbmc.getInfoLabel(text)


def cond(text):
    return xbmc.getCondVisibility(text)


# ------------------------------------------------------------------ settings of the rows
CACHE = {}


def cached(path, reader):
    """A file read once and kept while it does not change (a tab switch reads every copy of its rows: on a small box
    parsing them again each time made the switch slow)."""
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        CACHE.pop(path, None)
        return None
    hit = CACHE.get(path)
    if hit and hit[0] == stamp:
        return hit[1]
    data = reader(path)
    CACHE[path] = (stamp, data)
    return data


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def load_copy(src):
    """direct.load(), from memory while the copy on disk is the same."""
    return cached(direct.path_of(src), read_json)


def load_extra(copy=True):
    """rows.json. copy=False gives the cached object itself, for code that only reads it (4.1.1: a full copy on every
    call made tab switches slow on small boxes once the 'seen' lists had grown)."""
    try:
        data = cached(xbmcvfs.translatePath(EXTRA), read_json)
        if copy:
            data = json.loads(json.dumps(data))
        if isinstance(data, dict):
            data.setdefault("rows", {})
            data.setdefault("stats", {})
            data.setdefault("seen", {})
            data.setdefault("since", {})
            return data
    except (OSError, ValueError):
        pass
    return {"rows": {}, "stats": {}, "seen": {}, "since": {}}


def save_extra(data):
    os.makedirs(xbmcvfs.translatePath(DATA), exist_ok=True)
    path = xbmcvfs.translatePath(EXTRA)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(path + ".tmp", path)


def row_id(tab, path):
    """A row keeps its id (and so its settings in rows.json) when it moves to another place on its tab."""
    return f"{tab}_{hashlib.md5(path.encode('utf-8')).hexdigest()[:10]}"


def tabs():
    """['1', '2', ...]: every tab that has rows of its own ('home' when none has)."""
    out = []
    for t in range(1, 13):
        if label(f"Skin.String(nuvio.tab{t}.w1.path)") or any(label(f"Skin.String(nuvio.tab{t}.w{n}.path)") for n in range(2, NW + 1)):
            out.append(str(t))
    return out or ["home"]


def current_tab():
    """The tab in the menu now: its own rows, or Home's rows for a tab without rows of its own."""
    t = label("Container(9000).ListItem.Property(tab)")
    if t and label(f"Skin.String(nuvio.tab{t}.w1.path)"):
        return t
    start = label("Skin.String(nuvio.hometab)")             # Home's rows are a copy of the rows of the start tab
    if start.isdigit() and label(f"Skin.String(nuvio.tab{start}.w1.path)"):
        return start
    return "home"


ROWS_CACHE = {}
ROWS_TTL = 2.0                                                   # 4.1.1: one round of Skin.String look-ups per tab switch
ROWS_GEN = [0]                                                   # goes up when the cache is emptied


def forget_rows():
    """4.1.2: the settings of a row changed (rows manager, menu editor): read them again. In 4.1.1 a change within
    2 seconds of the last look was missed and the row kept its old state."""
    ROWS_GEN[0] += 1
    ROWS_CACHE.clear()


def rows_of(tab):
    try:
        stamp = os.stat(xbmcvfs.translatePath(EXTRA)).st_mtime_ns
    except OSError:
        stamp = 0
    hit = ROWS_CACHE.get(tab)
    if hit and time.time() - hit[0] < ROWS_TTL and hit[1] == stamp:
        return [dict(r) for r in hit[2]]
    gen = ROWS_GEN[0]
    out = _rows_of(tab)
    if gen == ROWS_GEN[0]:                                       # not when it was emptied while another thread read
        ROWS_CACHE[tab] = (time.time(), stamp, out)
    return [dict(r) for r in out]


def _rows_of(tab):
    base = "nuvio.home" if tab == "home" else f"nuvio.tab{tab}"
    extra = (load_extra(copy=False) or {}).get("rows") or {}
    out = []
    for n in range(1, NW + 1):
        cfg = {k: label(f"Skin.String({base}.w{n}.{k})") for k in KEYS}
        if not cfg["path"]:
            continue
        rid = row_id(tab, cfg["path"])
        cfg.update(id=rid, n=n, tab=tab, **{k: v for k, v in (extra.get(rid) or {}).items() if k in ("hidden", "rule", "sources", "unwatched", "refresh")})
        out.append(cfg)
    return out


def tr(pair, *args):
    text = pair[1 if NL else 0]
    return text.format(*args) if args else text


def source_name(src):
    """'your library', or the name of the add-on a row comes from."""
    if src.startswith(("videodb://", "library://", "plugin://skin.lucent/")):
        return tr(("your library", "je bibliotheek"))
    if src.startswith("plugin://"):
        addon = src[9:].split("/")[0]
        return label(f"System.AddonTitle({addon})") or addon
    return tr(("a folder", "een map"))


def sub_text(row):
    """The grey text next to the title of a row on Home: its time rule, or its sources when it has more than one."""
    if row.get("rule") in RULE_TEXT:
        return tr(RULE_TEXT[row["rule"]])
    srcs = sources_of(row)
    if len(srcs) > 1:
        names = []
        for src in srcs:
            name = source_name(src)
            if name not in names:
                names.append(name)
        return " + ".join(names)
    return ""


def sources_of(row):
    return [row["path"]] + [s for s in row.get("sources") or [] if s and s != row["path"]]


# ------------------------------------------------------------------ the lists
def item_key(entry):
    ids = entry.get("uniqueid") or {}
    for k in ("tmdb", "imdb", "tvdb"):
        if ids.get(k):
            ep = f":{entry.get('season')}x{entry.get('episode')}" if entry.get("type") == "episode" else ""
            return f"{k}:{ids[k]}{ep}"
    return entry.get("file") or entry.get("label", "")


def watched(entry):
    return int(entry.get("playcount") or 0) > 0


def not_a_title(entry):
    """3.1.4: items a list shows for itself, not titles: '..', and the 'Order: ...' item the video add-on puts on top
    of a Trakt list when the Videos window is open while the row is fetched (SpecialSort top/bottom)."""
    props = {str(k).lower(): str(v).lower() for k, v in (entry.get("customproperties") or {}).items()}
    return entry.get("label") == ".." or props.get("specialsort") in ("top", "bottom") or \
        "action=traktlist_order" in (entry.get("file") or "")


def gather(row):
    """The titles of a row from the copies of its sources, or None when no copy is there yet."""
    lists = []
    for src in sources_of(row):
        data = load_copy(src)
        if data is not None:
            lists.append(data.get("items") or [])
    if not lists:
        return None
    if len(lists) == 1:
        items = list(lists[0])
    else:                                                       # composite: newest first
        merged = [i for lst in lists for i in lst]
        merged.sort(key=lambda e: e.get("dateadded") or e.get("premiered") or e.get("firstaired") or "", reverse=True)
        items = merged
    seen, out = set(), []
    for entry in items:
        if not_a_title(entry):
            continue
        key = item_key(entry)
        if key in seen:
            continue
        seen.add(key)
        if row.get("unwatched") and watched(entry):
            continue
        out.append(entry)
    return out


def rule_now(rule):
    if not rule or rule not in RULES:
        return False
    now = time.localtime()
    if rule == "weekend":
        return now.tm_wday >= 5
    start, end = RULES[rule]
    return (start <= now.tm_hour < end) if start < end else (now.tm_hour >= start or now.tm_hour < end)


def plan(tab, ruled=None):
    """[(row, items)] in the order of the slots: rows whose time rule fits now first, then the rest exactly as you set
    them; doubles out (a title shows in the highest row only); empty rows and rows not fetched yet left out.
    3.1.4: no more moving up of rows with something new (rows did not stay in the order you set), and a row that
    arrives later takes its own place instead of the last one. ruled: the rows with a fitting time rule, worked out
    when you came to the tab, so nothing jumps while you stay."""
    rows = [r for r in rows_of(tab) if not r.get("hidden")]
    lists = {r["id"]: gather(r) for r in rows}
    if ruled is None:
        ruled = {r["id"] for r in rows if rule_now(r.get("rule"))}
    STATE.setdefault("ruled", {})[tab] = ruled
    rows.sort(key=lambda r: (0 if r["id"] in ruled else 1, r["n"]))
    used, out = set(), []
    for r in rows:
        items = lists[r["id"]]
        if items is None:                               # 3.1.1: not fetched yet: no slot (and no empty cards) until
            pend = STATE.setdefault("pending", [])               # fetched in the background, top rows first (3.1.5)
            pend.extend(x for x in sources_of(r) if not failed_recently(x) and x not in pend)
            continue
        keep = [i for i in items if item_key(i) not in used]
        if not keep:
            continue
        used.update(item_key(i) for i in keep)
        out.append((r, keep))
    return out


def resumed(entry):
    resume = entry.get("resume") or {}
    try:
        return float(resume.get("position") or 0) > 0
    except (TypeError, ValueError):
        return False


def continue_row(row):
    """A Continue watching / Next episode row (by its sources, or sorted by last played)."""
    return row.get("sort") == "lastplayed" or any(k in src.lower() for src in sources_of(row)
                                                   for k in ("continue", "inprogress", "nextup", "next_up", "upnext", "up_next", "resume"))


def arrange(items, sort, limit, keep_going=False):
    """3.1.1: sort and limit of a row in here (no longer by Kodi), so the 'See all' card stays the last one.
    3.1.4: keep_going (a Continue watching row): what you are in the middle of comes first, then the next episodes,
    each in their own order."""
    keys = {"title": (lambda e: (e.get("title") or e.get("label") or "").lower(), False),
            "year": (lambda e: int(e.get("year") or 0), True),
            "rating": (lambda e: float(e.get("rating") or 0), True),
            "dateadded": (lambda e: e.get("dateadded") or "", True),
            "lastplayed": (lambda e: e.get("lastplayed") or "", True),
            "playcount": (lambda e: int(e.get("playcount") or 0), True)}
    items = list(items)
    if sort in keys:
        key, rev = keys[sort]
        items.sort(key=key, reverse=rev)
    elif sort == "random":
        import random
        random.Random(time.strftime("%Y-%m-%d")).shuffle(items)          # a new order each day, not on every visit
    if keep_going:
        items = [e for e in items if resumed(e)] + [e for e in items if not resumed(e)]
    try:
        n = int(limit) if limit not in ("", None) else 25
    except ValueError:
        n = 25
    return items[:n] if n > 0 else items


REFRESH = {"often": 5 * 60, "normal": 3 * 60 * 60, "rarely": 24 * 60 * 60}   # 3.1.5: rows manager 'Refresh'


def refresh_kind(row):
    """often / normal / rarely: chosen in the rows manager, otherwise by the kind of source (your account: often)."""
    if row.get("refresh") in REFRESH:
        return row["refresh"]
    return "often" if any(direct.is_account(s) for s in sources_of(row)) else "normal"


def sizes():
    """{source: the most titles a row with this source wants} (rows manager 'Titles'; 0 = all -> 100)."""
    out = {}
    for tab in tabs():
        for r in rows_of(tab):
            lim = r.get("limit")
            if lim in ("", None) or not str(lim).isdigit():
                continue                                  # not chosen in the rows manager: the source as it always was
            want = 100 if lim == "0" else int(lim)
            for src in sources_of(r):
                out[src] = max(out.get(src, 0), want)
    return out


def failed_recently(src):
    """A source that gave nothing is tried again later: after 2 minutes, then 4, 8 ... up to 30 minutes (an add-on
    without an account answers with an error every time; asking it every few seconds only fills the log)."""
    when, times = STATE.setdefault("failed", {}).get(src, (0, 0))
    return time.time() - when < min(120 * 2 ** max(0, times - 1), 1800)


def note_failure(src, ok):
    failed = STATE.setdefault("failed", {})
    if ok:
        failed.pop(src, None)
    else:
        failed[src] = (time.time(), failed.get(src, (0, 0))[1] + 1)


def final_path(rid):
    return xbmcvfs.translatePath(FINAL + rid.replace("/", "_") + ".json")


def apply(tab, why=""):
    """Put the rows of a tab in the slots (and the lists they show in their files). The order is worked out when you
    come to a tab (why='tab'); while you stay, new content only changes the lists, not the order."""
    with STATE["lock"]:
        forget_rows()
        rows = plan(tab, None if why == "tab" else STATE.setdefault("ruled", {}).get(tab))
        configured = "1" if any(not r.get("hidden") for r in rows_of(tab)) else ""
        if HOME.getProperty("lucent.rows.set") != configured:
            HOME.setProperty("lucent.rows.set", configured)
        # 3.1.7 (#51): no 'Nothing here yet' while rows of this tab are still being fetched for the first time
        waiting = any(load_copy(src) is None and not failed_recently(src)
                      for r in rows_of(tab) if not r.get("hidden") for src in sources_of(r))
        if HOME.getProperty("lucent.rows.waiting") != ("1" if waiting else ""):
            HOME.setProperty("lucent.rows.waiting", "1" if waiting else "")
        HOME.setProperty("lucent.rows.ready", "1")
        os.makedirs(xbmcvfs.translatePath(FINAL), exist_ok=True)
        for slot in range(1, NW + 1):
            pre = f"lucent.slot.{slot}."
            if slot > len(rows):
                if HOME.getProperty(pre + "id"):
                    for k in KEYS + ("id", "src", "sub", "unwatched", "count"):
                        HOME.clearProperty(pre + k)
                continue
            row, items = rows[slot - 1]
            rev = "new"
            if items is not None:
                total = len(items)
                items = arrange(items, row.get("sort"), row.get("limit"), continue_row(row))
                more = total - len(items)                       # the source has more than the row shows: See all
                body = json.dumps({"items": items, "more": more, "total": total}, sort_keys=True)
                rev = hashlib.md5(body.encode("utf-8")).hexdigest()[:10]
                path = final_path(row["id"])
                try:
                    with open(path, encoding="utf-8") as fh:
                        same = fh.read() == body
                except OSError:
                    same = False
                if not same:
                    with open(path + ".tmp", "w", encoding="utf-8") as fh:
                        fh.write(body)
                    os.replace(path + ".tmp", path)
            values = {k: row.get(k, "") for k in KEYS}
            values["sort"] = ""                                 # sorted and limited here (arrange); Kodi keeps the order
            values["limit"] = str(len(items) + 1) if items is not None else "61"
            values["path"] = f"plugin://skin.lucent/?rows=1&id={row['id']}&rev={rev}"
            values["src"] = row["path"]
            values["id"] = row["id"]
            values["sub"] = sub_text(row)
            values["unwatched"] = "1" if row.get("unwatched") else ""
            values["count"] = str(len(items)) if items is not None else ""
            for k, v in values.items():
                if HOME.getProperty(pre + k) != v:
                    HOME.setProperty(pre + k, v)
        STATE["applied"] = tab
        if why == "tab":
            log(f"tab {tab}: {len(rows)} rows")


def serve(handle, query):
    """plugin.py: the list of one row, ready (or fetched now the very first time)."""
    import urllib.parse
    import xbmcplugin
    params = dict(urllib.parse.parse_qsl(query.lstrip("?")))
    rid = params.get("id", "")
    items = None
    more, total = 0, 0
    try:
        with open(final_path(rid), encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            items, more, total = data.get("items") or [], int(data.get("more") or 0), int(data.get("total") or 0)
        else:
            items = data
    except (OSError, ValueError):
        items = []                                      # 3.1.1: never fetch here (that kept Home waiting); the service does
    out = []
    for entry in items or []:
        try:
            out.append(direct.build(entry))
        except Exception:  # noqa: BLE001
            # 3.1.3: never an empty row because one kind of item cannot be built: log why, show it plainly
            import traceback
            log(f"item {entry.get('type', '')} '{entry.get('label', '')[:40]}': " + traceback.format_exc().replace("\n", " | ")[-600:])
            try:
                li = xbmcgui.ListItem(entry.get("label", ""), offscreen=True)
                li.setArt({k: v for k, v in (entry.get("art") or {}).items() if isinstance(v, str)})
                out.append((entry.get("file", ""), li, entry.get("filetype") == "directory"))
            except Exception:  # noqa: BLE001
                pass
    content = "videos"
    kinds = [e.get("type") for e in items or []]
    if kinds:
        content = direct.kind_of(items)
    if out and more > 0:                                        # 3.1.3: the last card opens the whole list, only
        # when the source has more than the row shows
        tab = rid.partition("_")[0]
        row = next((r for r in rows_of(tab) if r["id"] == rid), None)
        if row:
            card = xbmcgui.ListItem(tr(("See all", "Alles bekijken")), offscreen=True)
            card.setProperty("lucent.seeall", "1")
            card.setProperty("lucent.seeall.count", tr(("{0} titles", "{0} titels")).format(total))
            card.setArt({"thumb": "special://skin/media/blank.png"})     # no folder icon or tile behind the card
            out.append((row["path"], card, True))
    xbmcplugin.setContent(handle, content)
    xbmcplugin.addDirectoryItems(handle, out, len(out))
    xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)


# ------------------------------------------------------------------ new titles per tab, stats
SEEN_MAX = 1000                                                  # titles remembered per tab (4.1.1: was 3000)


def _remember(extra, tab, keys, rids, present=None):
    """3.1.11: titles you saw on a tab stay seen (before, 'seen' was replaced by what the rows held at that moment,
    so a title that went out of a row and came back, or a row that loaded only after the visit, counted as new
    again: '54 nieuw' while nothing was new).
    4.1.2: what is in the rows now (present) is never forgotten, also with more than SEEN_MAX titles on a tab; only
    the oldest titles that are no longer there go."""
    old = list(extra["seen"].get(tab) or [])
    have = set(old)
    present = set(present if present is not None else keys)
    gone = [k for k in old if k not in present] + sorted(k for k in keys if k not in have and k not in present)
    here = [k for k in old if k in present] + sorted(k for k in keys if k not in have and k in present)
    room = max(0, SEEN_MAX - len(here))
    extra["seen"][tab] = (gone[-room:] if room else []) + here
    rows = extra.setdefault("seenrows", {})
    rows[tab] = sorted(set(rows.get(tab) or []) | set(rids))


def new_counts():
    """The red 'N nieuw' in the menu: titles in rows you have looked at before that were not there at your last
    visits. A row you never saw on that tab (just added, or still loading during your visit) counts as seen."""
    extra = load_extra()
    changed = False
    here = STATE.get("tab")
    for tab in tabs():
        if tab == here and extra["seen"].get(tab):              # the tab you are on: what changes there you see
            visited(tab)
            extra = load_extra()
            continue
        seen = set(extra["seen"].get(tab) or [])
        known = set((extra.get("seenrows") or {}).get(tab) or [])
        new, absorb, rids, present = set(), set(), [], set()
        for r in rows_of(tab):
            items = gather(r)
            if not items:
                continue
            keys = {item_key(i) for i in items}
            present |= keys
            if r["id"] in known:
                new |= keys - seen
            else:
                absorb |= keys
                rids.append(r["id"])
        if seen and (absorb or rids):
            _remember(extra, tab, absorb, rids, present)
            changed = True
        count = len(new - absorb) if seen else 0
        prop = f"lucent.tabnew.{tab}"
        value = str(count) if count else ""
        if HOME.getProperty(prop) != value:
            HOME.setProperty(prop, value)
    if changed:
        save_extra(extra)


def visited(tab):
    """You stayed on a tab for a while: what is there now counts as seen (added to what you saw before)."""
    extra = load_extra()
    keys, rids = set(), []
    for r in rows_of(tab):
        items = gather(r)
        if items:
            keys |= {item_key(i) for i in items}
            rids.append(r["id"])
    seen = set(extra["seen"].get(tab) or [])
    known = set((extra.get("seenrows") or {}).get(tab) or [])
    if not keys <= seen or not set(rids) <= known:
        _remember(extra, tab, keys, rids)
        save_extra(extra)
    HOME.clearProperty(f"lucent.tabnew.{tab}")


def count_play(rid):
    if not rid:
        return
    extra = load_extra()
    month = time.strftime("%Y-%m")
    stats = extra["stats"].setdefault(rid, {})
    stats[month] = stats.get(month, 0) + 1
    save_extra(extra)


# ------------------------------------------------------------------ the service in the helper
class RowService:
    def __init__(self, monitor, stop):
        self.monitor, self.stop = monitor, stop
        self.last_round = 0.0
        self.seen_props = {}
        self.playing = False
        self.after_play = 0.0
        self.started = time.time()
        self.preloaded = False
        self.busy = False
        self.inflight = set()
        self.home_since = None
        self.next_lazy = 0.0
        self.autofocus = ""

    def run(self):
        self.forget_317()
        while not self.stop.is_set() and not self.monitor.abortRequested():
            try:
                self.tick()
            except Exception as error:  # noqa: BLE001
                log(f"tick: {type(error).__name__}: {error}")
            home = cond("Window.IsActive(home)")
            # 4.1.1: quick (0.1 s) while you are in the menu, so a tab switch shows its rows at once; 0.25 s on the
            # rest of Home; 1 s elsewhere
            wait = (0.1 if cond("Control.HasFocus(9000)") else 0.25) if home else 1.0
            if self.monitor.waitForAbort(wait):
                break

    @staticmethod
    def forget_317():
        """3.1.7: skin 3.1.6 asked the video add-on for every row with &limit=, and those copies lost properties (the
        streaming service tiles had no logo and OK on them gave 'Playback failed'). Once: the copies of the video
        add-on are dropped, so they are fetched again the normal way."""
        if label("Skin.String(lucent.rows.copies)") == "317":
            return
        folder = xbmcvfs.translatePath(direct.FOLDER)
        try:
            names = os.listdir(folder)
        except OSError:
            names = []
        gone = 0
        for name in names:
            if not name.endswith(".json") or name == "errors.json":
                continue
            path = os.path.join(folder, name)
            try:
                with open(path, encoding="utf-8") as fh:
                    src = (json.load(fh) or {}).get("src", "")
            except (OSError, ValueError):
                continue
            if src.startswith("plugin://plugin.video.lucent/"):
                try:
                    os.remove(path)
                    gone += 1
                except OSError:
                    pass
        CACHE.clear()
        log(f"3.1.7: {gone} copies of the video add-on fetched again")
        xbmc.executebuiltin("Skin.SetString(lucent.rows.copies,317)")

    def tick(self):
        now = time.time()
        playing = cond("Player.HasVideo")
        if playing and not self.playing:
            count_play(STATE.get("focus_row", ""))
        if self.playing and not playing:
            self.after_play = now + 15
        self.playing = playing
        if not cond("Window.IsActive(home)"):
            self.home_since = None
        if cond("Window.IsActive(home)") and not cond("System.HasActiveModalDialog"):
            tab = current_tab() if label("Container(9000).ListItem.Property(tab)") or not label("Container(9000).NumItems").strip("0") else None
            dirty = HOME.getProperty("lucent.rows.dirty")
            # 3.1.9: right after a menu closes Kodi 22 can report the menu without its item for a moment (tab None):
            # nothing changes then. lucent.rows.for says for which menu tab the slots are filled; Home.xml hides
            # rows that belong to another tab (the rows of the start tab flashed up)
            menu_tab = label("Container(9000).ListItem.Property(tab)")
            if tab is not None and tab != STATE["tab"] and not cond("Control.HasFocus(9000)"):
                self.odd_since = getattr(self, "odd_since", None) or now       # a tab change outside the menu ...
            else:
                self.odd_since = None
            if tab is None or (STATE["tab"] and self.odd_since and now - self.odd_since < 10):   # ... counts after 10 s
                # 3.1.10: you change tab in the side menu only. Right after a menu or window closes, Kodi 22 reports
                # another tab for a moment (the log of 6 Dec: 'tab 2' and then back to 'tab 6' each time); those
                # moments no longer switch the rows (the rows of Films flashed up)
                pass
            elif tab != STATE["tab"]:
                STATE.update(tab=tab, visit=(tab, now), dirty_seen=dirty)
                apply(tab, "tab")
                HOME.setProperty("lucent.rows.for", menu_tab)
            elif menu_tab and HOME.getProperty("lucent.rows.for") != menu_tab:
                HOME.setProperty("lucent.rows.for", menu_tab)       # another menu tab with the same rows (Home)
            elif dirty != STATE.get("dirty_seen"):
                STATE["dirty_seen"] = dirty
                apply(tab, "update")
            elif STATE["visit"][0] == tab and STATE["visit"][1] and now - STATE["visit"][1] > 4:
                STATE["visit"] = (tab, 0.0)
                threading.Thread(target=visited, args=(tab,), daemon=True).start()
            self.preload_lazy(now)
            self.focus_first_row(now)
            focus = label("System.CurrentControlId")
            if focus.isdigit() and (8101 <= int(focus) <= 8110 or 8201 <= int(focus) <= 8210):
                STATE["focus_row"] = HOME.getProperty(f"lucent.slot.{int(focus) % 100}.id")
        if STATE.get("pending") and not playing:
            # rows that were never fetched: at once, each in its own thread (not after a whole round or after a slow
            # row), then they show
            todo = [x for x in STATE["pending"] if x not in self.inflight]
            STATE["pending"] = todo[4:]                         # at most 4 at a time, the rows highest up first
            for src in todo[:4]:
                self.inflight.add(src)
                threading.Thread(target=self.first, args=([src],), daemon=True).start()
        if playing or self.busy:
            return
        reasons = []
        for prop in ("lucent.video.widgets", "lucent.lib.changed", "lucent.rows.force"):
            value = HOME.getProperty(prop)
            if self.seen_props.get(prop, value) != value:
                reasons.append(prop)
            self.seen_props[prop] = value
        if self.after_play and now >= self.after_play:
            self.after_play = 0.0
            reasons.append("watched")
        if not self.preloaded and now - self.started > 8:
            self.preloaded = True
            reasons.append("start")
        if not reasons and now - self.last_round < 30:
            return
        self.last_round = now
        self.busy = True
        threading.Thread(target=self.round, args=(reasons,), daemon=True).start()

    def focus_first_row(self, now):
        """3.1.7 (#51): when Kodi starts, the cursor waits on the side menu until the rows are there; as soon as the
        first row shows it goes there - unless you already moved in the menu, or after a minute."""
        if self.autofocus is None:
            return
        menu = label("Container(9000).CurrentItem")
        if self.autofocus == "":
            self.autofocus = menu
        if now - self.started > 60 or menu != self.autofocus or not cond("Control.HasFocus(9000)"):
            self.autofocus = None
            return
        if cond("Control.IsVisible(9991)"):
            self.autofocus = None
            xbmc.executebuiltin("SetFocus(9100)")
            log("first row there: cursor to the rows (#51)")

    def preload_lazy(self, now):
        """3.1.5: rows 4-10 wait until you go near them (setting 'Load rows when you get to them'); now they also load
        by themselves a moment after Home is shown, one by one, so there are fewer empty cards when you scroll down."""
        if self.home_since is None:
            self.home_since = now
        if now - self.home_since < 1.5 or now < self.next_lazy or cond("Skin.HasSetting(lucent.lazy.off)"):
            return
        for n in range(4, NW + 1):
            if HOME.getProperty(f"lucent.slot.{n}.path") and not HOME.getProperty(f"lucent.load.{n}"):
                HOME.setProperty(f"lucent.load.{n}", "1")
                self.next_lazy = now + 0.4
                return

    def first(self, sources):
        try:
            for src in sources:
                if self.monitor.abortRequested() or self.stop.is_set():
                    break
                if load_copy(src) is not None:
                    continue
                direct.refresh(src, "first", sizes().get(src, 0))
                note_failure(src, load_copy(src) is not None)
                if load_copy(src) is not None:
                    HOME.setProperty("lucent.rows.dirty", str(time.time()))  # its row shows at once
        except Exception as error:  # noqa: BLE001
            log(f"first: {type(error).__name__}: {error}")
        finally:
            for src in sources:
                self.inflight.discard(src)

    def round(self, reasons):
        """Fetch the sources that are old (or that something new happened to) and update the slots when a list changed."""
        try:
            changed = False
            now = time.time()
            all_sources, fresh, want = [], {}, sizes()
            order = [STATE.get("tab") or ""] + [t for t in tabs() if t != STATE.get("tab")]   # 3.1.5: the tab you see first
            for tab in [t for t in order if t]:
                for r in rows_of(tab):
                    age = REFRESH[refresh_kind(r)]
                    for src in sources_of(r):
                        if src not in all_sources:
                            all_sources.append(src)
                        fresh[src] = min(fresh.get(src, age), age)        # used by two rows: the most often one
            all_sources.sort(key=lambda x: load_copy(x) is not None)   # never fetched first (stable: in row order)
            for src in all_sources:
                if self.monitor.abortRequested() or self.stop.is_set() or cond("Player.HasVideo"):
                    break
                data = load_copy(src)
                account = direct.is_account(src)
                old = data is None or now - data.get("at", 0) > fresh.get(src, direct.FRESH_OTHER)
                pushed = (("start" in reasons or "pending" in reasons) and data is None) or ("watched" in reasons and account) or \
                    ("lucent.lib.changed" in reasons and src.startswith(("videodb://", "plugin://skin.lucent/"))) or \
                    ("lucent.video.widgets" in reasons and "plugin.video.lucent" in src) or \
                    "lucent.rows.force" in reasons
                if (old or pushed) and failed_recently(src) and "lucent.rows.force" not in reasons:
                    continue                                                  # it gave nothing a moment ago
                if old or pushed:
                    before = data.get("at") if data else None
                    changed = direct.refresh(src, ",".join(reasons) or "old", want.get(src, 0)) or changed
                    after = load_copy(src)
                    note_failure(src, after is not None and after.get("at") != before)
                    if data is None and after is not None:
                        HOME.setProperty("lucent.rows.dirty", str(time.time()))  # a first copy: its row shows at once
            if changed:
                HOME.setProperty("lucent.rows.dirty", str(time.time()))
            new_counts()
            extra = load_extra()                                    # when each row was first seen (rows manager: never used)
            ids = [r["id"] for tab in tabs() for r in rows_of(tab)]
            if any(rid not in extra["since"] for rid in ids):
                for rid in ids:
                    extra["since"].setdefault(rid, time.time())
                save_extra(extra)
        except Exception as error:  # noqa: BLE001
            log(f"round: {type(error).__name__}: {error}")
        finally:
            self.busy = False
