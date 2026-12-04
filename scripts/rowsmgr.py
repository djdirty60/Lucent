# -*- coding: utf-8 -*-
"""Lucent 3.1.0: the rows manager (Lucent_Rows.xml) - one screen per tab: add, move, style, time rule, sources, hide,
with a preview and how often you watched something from each row.

RunScript(special://skin/scripts/rowsmgr.py[,<tab number>])     or menu.py -> run(menu, tab)

The rows themselves stay in the skin strings of menu.py (nuvio.tab<T>.w<N>.*); what is new in 3.1.0 (time rule, extra
sources, hidden, only not seen, statistics) is in rows.json of rows.py.
"""
import sys
import time

import xbmc
import xbmcgui

import menu as M
import rows as R
import direct

NL = xbmc.getLanguage(xbmc.ISO_639_1) == "nl"
TABS, ROWS, PREVIEW = 100, 200, 400
B_MOVE, B_STYLE, B_RULE, B_SOURCES, B_HIDE, B_UNSEEN = 501, 502, 503, 511, 512, 521
ACTION_MENU = (101, 117)
NEVER_DAYS = 14


def t(en, nl, *args):
    text = nl if NL else en
    return text.format(*args) if args else text


STYLE = {"poster": ("Poster", "Poster"), "land": ("Landscape", "Liggend"), "icon": ("Icons", "Iconen")}
RULES = [("", ("No time rule", "Geen tijdregel")), ("morning", ("On top in the morning (6:00-12:00)", "'s Ochtends bovenaan (6:00-12:00)")),
         ("afternoon", ("On top in the afternoon (12:00-18:00)", "'s Middags bovenaan (12:00-18:00)")),
         ("evening", ("On top in the evening (18:00-23:00)", "'s Avonds bovenaan (18:00-23:00)")),
         ("night", ("On top at night (23:00-6:00)", "'s Nachts bovenaan (23:00-6:00)")),
         ("weekend", ("On top at the weekend", "In het weekend bovenaan"))]
RULE_HINT = {"morning": ("between 6:00 and 12:00", "tussen 6:00 en 12:00"), "afternoon": ("between 12:00 and 18:00", "tussen 12:00 en 18:00"),
             "evening": ("between 18:00 and 23:00", "tussen 18:00 en 23:00"), "night": ("between 23:00 and 6:00", "tussen 23:00 en 6:00"),
             "weekend": ("on Saturday and Sunday", "op zaterdag en zondag")}


def ago(seconds):
    minutes = int(seconds // 60)
    if minutes < 1:
        return t("just now", "net")
    if minutes < 60:
        return t("{0} min ago", "{0} min geleden", minutes)
    hours = minutes // 60
    if hours < 48:
        return t("{0} h ago", "{0} uur geleden", hours)
    return t("{0} days ago", "{0} dagen geleden", hours // 24)


class Manager(xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super().__init__(*args)
        self.menu = kwargs.get("menu") or M.Menu()
        self.tab = kwargs.get("tab")
        self.ready = False

    # ----------------------------------------------------------------- data
    def tab_rows(self):
        return self.tab["widgets"] if self.tab else []

    def extra_of(self, wd):
        extra = R.load_extra()
        rid = R.row_id(str(self.tab["slot"]), wd["path"])
        return extra, rid, extra["rows"].get(rid) or {}

    def stats(self, rid, extra):
        stats = extra["stats"].get(rid) or {}
        month = stats.get(time.strftime("%Y-%m"), 0)
        return month, sum(stats.values())

    # ----------------------------------------------------------------- filling
    def onInit(self):
        if not self.menu.tabs:
            self.close()
            return
        if self.tab not in self.menu.tabs:
            self.tab = next((tb for tb in self.menu.tabs if tb["widgets"]), self.menu.tabs[0])
        self.fill_tabs()
        self.fill_rows()
        self.setFocusId(ROWS)
        self.ready = True
        self.preview()

    def fill_tabs(self):
        lst = self.getControl(TABS)
        lst.reset()
        items = []
        for tab in self.menu.tabs:
            li = xbmcgui.ListItem(tab["label"])
            li.setProperty("on", "1" if tab is self.tab else "")
            items.append(li)
        lst.addItems(items)
        lst.selectItem(self.menu.tabs.index(self.tab))

    def fill_rows(self, select=None):
        self.setProperty("tab", self.tab["label"])
        lst = self.getControl(ROWS)
        keep = lst.getSelectedPosition() if select is None else select
        lst.reset()
        extra = R.load_extra()
        items = []
        for wd in self.tab_rows():
            rid = R.row_id(str(self.tab["slot"]), wd["path"])
            own = extra["rows"].get(rid) or {}
            month, total = self.stats(rid, extra)
            srcs = [wd["path"]] + list(own.get("sources") or [])
            names = []
            for src in srcs:
                name = R.source_name(src)
                if name not in names:
                    names.append(name)
            use = t("{0}× this month", "{0}× deze maand", month) if month else (t("never used", "nooit gebruikt") if self.never(rid, extra) else t("not this month", "niet deze maand"))
            li = xbmcgui.ListItem(wd["label"], " · ".join([" + ".join(names), t(*STYLE.get(wd.get("style") or "poster", STYLE["poster"])), use]))
            badge, kind = "", ""
            if own.get("hidden"):
                badge, kind = t("hidden", "verborgen"), "grey"
            elif own.get("rule") in R.RULE_TEXT:
                badge, kind = R.tr(R.RULE_TEXT[own["rule"]]), "rule"
            elif len(srcs) > 1:
                badge, kind = t("{0} sources", "{0} bronnen", len(srcs)), "grey"
            elif self.never(rid, extra) and not total:
                badge, kind = t("hide?", "verbergen?"), "warn"
            li.setProperty("badge", badge)
            li.setProperty("bw", str(next((w for w in (110, 150, 190, 230, 270) if len(badge) * 9 + (52 if kind == "rule" else 30) <= w), 270)))
            li.setProperty("kind", kind)
            li.setProperty("hidden", "1" if own.get("hidden") else "")
            items.append(li)
        add = xbmcgui.ListItem(t("Add row", "Rij toevoegen"))
        add.setProperty("add", "1")
        items.append(add)
        lst.addItems(items)
        lst.selectItem(max(0, min(keep, len(items) - 1)))

    def never(self, rid, extra):
        """No playback from this row for two weeks since the rows service first saw it."""
        since = (extra.get("since") or {}).get(rid)
        return bool(since) and time.time() - since > NEVER_DAYS * 86400 and not sum((extra["stats"].get(rid) or {}).values())

    def current(self):
        pos = self.getControl(ROWS).getSelectedPosition()
        rows = self.tab_rows()
        return (pos, rows[pos]) if 0 <= pos < len(rows) else (pos, None)

    def preview(self):
        if not self.ready:
            return
        pos, wd = self.current()
        lst = self.getControl(PREVIEW)
        lst.reset()
        if not wd:
            for k in ("p.title", "p.info", "p.hint", "p.hidden", "p.unseen", "p.row"):
                self.clearProperty(k)
            return
        extra, rid, own = self.extra_of(wd)
        row = {"path": wd["path"], "sources": own.get("sources") or [], "unwatched": own.get("unwatched")}
        items = R.gather(row)
        ats = [(direct.load(src) or {}).get("at") for src in R.sources_of(row)]
        ats = [a for a in ats if a]
        info = []
        if items is not None:
            info.append(t("{0} titles", "{0} titels", len(items)))
        if ats:
            info.append(t("refreshed {0}", "ververst {0}", ago(time.time() - max(ats))))
        if items is None:
            info.append(t("not fetched yet", "nog niet opgehaald"))
        self.setProperty("p.row", "1")
        self.setProperty("p.title", wd["label"])
        self.setProperty("p.info", " · ".join(info))
        self.setProperty("p.hidden", "1" if own.get("hidden") else "")
        self.setProperty("p.unseen", "1" if own.get("unwatched") else "")
        hint = []
        if own.get("rule") in RULE_HINT:
            hint.append(t("Time rule: {0} this row is on top.", "Tijdregel: {0} staat deze rij bovenaan.", R.tr(RULE_HINT[own["rule"]])))
        if own.get("hidden"):
            hint.append(t("This row is hidden on Home.", "Deze rij is verborgen op Home."))
        if own.get("unwatched"):
            hint.append(t("Only what you have not seen yet.", "Alleen wat je nog niet gezien hebt."))
        hint.append(t("Empty rows disappear by themselves.", "Lege rijen verdwijnen vanzelf."))
        self.setProperty("p.hint", " ".join(hint))
        out = []
        for entry in (items or [])[:12]:
            try:
                out.append(direct.build(entry)[1])
            except Exception:  # noqa: BLE001
                pass
        lst.addItems(out)

    # ----------------------------------------------------------------- actions
    def save_extra(self, wd, **values):
        extra, rid, own = self.extra_of(wd)
        own = dict(own)
        for k, v in values.items():
            if v in (None, "", [], {}, False):
                own.pop(k, None)
            else:
                own[k] = v
        if own:
            extra["rows"][rid] = own
        else:
            extra["rows"].pop(rid, None)
        R.save_extra(extra)
        xbmcgui.Window(10000).setProperty("lucent.rows.dirty", str(time.time()))

    def onAction(self, action):
        if action.getId() in ACTION_MENU and self.getFocusId() == ROWS:
            pos, wd = self.current()
            if wd:
                M.edit_widget(self.menu, self.tab, pos)
                self.fill_rows()
                self.preview()
            return
        super().onAction(action)
        if self.getFocusId() == ROWS:
            self.preview()
        elif self.getFocusId() == TABS:
            pos = self.getControl(TABS).getSelectedPosition()
            if 0 <= pos < len(self.menu.tabs) and self.menu.tabs[pos] is not self.tab:
                self.tab = self.menu.tabs[pos]
                self.fill_tabs()
                self.fill_rows(select=0)
                self.preview()

    def onClick(self, control):
        pos, wd = self.current()
        if control == ROWS and not wd:
            self.add_row()
            return
        if control == ROWS:
            self.setFocusId(B_MOVE)
            return
        if not wd:
            return
        rows = self.tab_rows()
        if control == B_MOVE:
            places = [t("Place {0}", "Plaats {0}", n + 1) + ("  ·  " + w["label"] if n != pos else "  ·  " + t("(here now)", "(nu hier)"))
                      for n, w in enumerate(rows)]
            to = xbmcgui.Dialog().select(t("Where should '{0}' go?", "Waar moet '{0}' komen?", wd["label"]), places)
            if to < 0 or to == pos:
                return
            rows.insert(to, rows.pop(pos))
            self.menu.save()
            self.fill_rows(select=to)
        elif control == B_STYLE:
            styles = ["poster", "land", "icon"]
            pick = xbmcgui.Dialog().select(t("Style", "Stijl"), [t(*STYLE[s]) for s in styles],
                                           preselect=styles.index(wd.get("style") or "poster") if (wd.get("style") or "poster") in styles else 0)
            if pick < 0:
                return
            wd["style"] = styles[pick]
            self.menu.save()
            self.fill_rows()
        elif control == B_RULE:
            _e, _r, own = self.extra_of(wd)
            keys = [k for k, _l in RULES]
            pick = xbmcgui.Dialog().select(t("Time rule", "Tijdregel"), [t(*lbl) for _k, lbl in RULES],
                                           preselect=keys.index(own.get("rule", "")) if own.get("rule", "") in keys else 0)
            if pick < 0:
                return
            self.save_extra(wd, rule=keys[pick])
            self.fill_rows()
        elif control == B_SOURCES:
            self.sources(wd)
        elif control == B_HIDE:
            _e, _r, own = self.extra_of(wd)
            self.save_extra(wd, hidden=not own.get("hidden"))
            self.fill_rows()
        elif control == B_UNSEEN:                       # 3.1.1: only what you have not seen (was a button on Home)
            _e, _r, own = self.extra_of(wd)
            self.save_extra(wd, unwatched=not own.get("unwatched"))
            self.fill_rows()
        self.preview()

    def move_row_data(self, old_path, new_path):
        """The main source of a row changed: its settings and statistics go with it (they are kept by the main source)."""
        extra = R.load_extra()
        tab = str(self.tab["slot"])
        old, new = R.row_id(tab, old_path), R.row_id(tab, new_path)
        for part in ("rows", "stats", "since"):
            if old in extra.get(part, {}):
                extra[part][new] = extra[part].pop(old)
        R.save_extra(extra)

    def sources(self, wd):
        """The sources of a row: the main one (its list is the row's own path) and the extra ones of a composite row."""
        while True:
            _e, _r, own = self.extra_of(wd)
            extra_src = list(own.get("sources") or [])
            names = own.get("names") or {}
            labels = [t("Main: {0}", "Hoofdbron: {0}", R.source_name(wd["path"]) + " · " + wd["label"])]
            labels += [t("Also: {0}", "Ook: {0}", R.source_name(s) + " · " + (names.get(s) or s.split("?")[0][-40:])) for s in extra_src]
            labels.append(t("+ Add a source", "+ Bron toevoegen"))
            pick = xbmcgui.Dialog().select(t("Sources of '{0}'", "Bronnen van '{0}'", wd["label"]), labels)
            if pick < 0:
                break
            if pick == len(labels) - 1:
                new = M.pick_widget()
                if new and new.get("path") and new["path"] != wd["path"] and new["path"] not in extra_src:
                    names[new["path"]] = new.get("label") or ""
                    self.save_extra(wd, sources=extra_src + [new["path"]], names=names)
            elif pick > 0:
                if xbmcgui.Dialog().yesno(M.HEADING, t("Remove this source from the row?", "Deze bron uit de rij halen?")):
                    names.pop(extra_src.pop(pick - 1), None)
                    self.save_extra(wd, sources=extra_src, names=names)
            else:
                if self.main_source(wd, extra_src, names):
                    return                                  # the row itself is gone
        self.fill_rows()

    def main_source(self, wd, extra_src, names):
        """Replace or remove the main source. Removed: the next source becomes the main one; with no other source the
        whole row goes (after asking). Returns True when the row was removed."""
        what = xbmcgui.Dialog().select(t("Main source", "Hoofdbron"),
                                       [t("Replace the main source", "Hoofdbron vervangen"), t("Remove the main source", "Hoofdbron weghalen")])
        if what == 0:
            new = M.pick_widget()
            if not new or not new.get("path") or new["path"] == wd["path"]:
                return False
            old = wd["path"]
            wd["path"] = new["path"]
            self.menu.save()
            self.move_row_data(old, new["path"])
            if new["path"] in extra_src:
                extra_src.remove(new["path"])
                names.pop(new["path"], None)
                self.save_extra(wd, sources=extra_src, names=names)
            return False
        if what != 1:
            return False
        if not extra_src:
            if not xbmcgui.Dialog().yesno(M.HEADING, t("This is the only source of '{0}'. Remove the whole row?",
                                                       "Dit is de enige bron van '{0}'. De hele rij weghalen?", wd["label"])):
                return False
            self.tab["widgets"].remove(wd)
            self.menu.save()
            self.fill_rows()
            self.preview()
            return True
        old = wd["path"]
        wd["path"] = extra_src.pop(0)
        names.pop(wd["path"], None)
        self.menu.save()
        self.move_row_data(old, wd["path"])
        self.save_extra(wd, sources=extra_src, names=names)
        return False

    def add_row(self):
        if len(self.tab_rows()) >= M.NWIDGETS:
            xbmcgui.Dialog().ok(M.HEADING, M.tr("max_widgets", M.NWIDGETS))
            return
        new = M.pick_widget()
        if not new:
            return
        self.tab["widgets"].append(new)
        self.menu.save()
        self.fill_rows(select=len(self.tab_rows()) - 1)
        self.preview()


def run(menu=None, tab=None):
    import xbmcaddon
    path = xbmcaddon.Addon("skin.lucent").getAddonInfo("path")
    win = Manager("Lucent_Rows.xml", path, "default", "1080i", menu=menu, tab=tab)
    win.doModal()
    del win
    xbmcgui.Window(10000).setProperty("lucent.rows.dirty", str(time.time()))


if __name__ == "__main__":
    m = M.Menu()
    want = sys.argv[1] if len(sys.argv) > 1 else xbmc.getInfoLabel("Container(9000).ListItem.Property(tab)")
    run(m, next((tb for tb in m.tabs if str(tb["slot"]) == want), None))
