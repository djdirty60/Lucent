"""Lucent: remember the view per kind of content (Settings > Lucent > Remember view per kind).

Kodi remembers a view per folder, so every new series opens in the default view again. With this on, Lucent notes the
view you pick for a kind of content (films, series, seasons, episodes, albums, ...) and uses it in every folder of
that kind. The helper calls tick() several times a second.
Kept in Skin.String(lucent.view.<window>.<content>), for example lucent.view.videos.episodes = 55.
"""
import time

import xbmc

OFF = "Skin.HasSetting(lucent.view.remember.off)"
WINDOWS = {"videos": (56, 58, 51, 52, 57, 55, 53, 50, 71, 73, 74, 75, 76, 77, 78, 79, 80, 86, 87), "music": (50, 54, 52, 81, 82, 83, 84, 85)}
STATE = {"key": "", "path": "", "since": 0.0, "view": 0, "applied": 0, "until": 0.0, "restore": None, "wait": ""}
# 3.0.21 (#44): the media window hides its list until the remembered view is on screen (MediaViews in
# Includes_Views.xml), so a new folder no longer shows the default view for a moment first. 'done' says for which
# folder the view is right; 'guard' says the fast loop below is running (without it the skin never hides anything).
HOME_ID = 10000
DONE = "lucent.view.done"
GUARD = "lucent.view.guard"
# issue #9: the title you were on in a folder (Films, Series ...), so going back into it starts there again
POSITIONS = {}


def cond(text):
    return xbmc.getCondVisibility(text)


def label(text):
    return xbmc.getInfoLabel(text)


def visible_view(ids):
    for view in ids:
        if cond(f"Control.IsVisible({view})"):
            return view
    return 0


def tick():
    if cond(OFF):
        return
    window = next((w for w in WINDOWS if cond(f"Window.IsActive({w})")), "")
    if not window or cond("Container.IsUpdating | System.HasActiveModalDialog"):
        STATE["path"] = "" if not window else STATE["path"]
        return
    path = label("Container.FolderPath")
    content = label("Container.Content") or "none"
    opened = not STATE["path"]                                # the window was just opened (not a step inside it)
    # 2.1.38 (#27): browsing files (sources, folders) has its own remembered views. A scanned folder there also says
    # 'movies', so Files and the Movies library shared one view: List in Files made Movies a list too.
    files = not path.startswith(("videodb://", "musicdb://", "library://", "plugin://", "special://"))
    key = f"lucent.view.{window}.{'files.' if files else ''}{content}"
    if window == "videos" and content == "episodes":
        if path == STATE["path"] and STATE["key"] == SEASON_KEY:
            key = SEASON_KEY
        elif path != STATE["path"] and season_folder(path):
            key = SEASON_KEY                                  # 3.0.35: one season's episodes as the series page (58);
            # 3.1.4 (#12): 58 is the default, a view you pick yourself there is remembered and used from then on
    view = visible_view(WINDOWS[window])
    now = time.time()
    if view == 58 and key == SEASON_KEY:
        season_focus(path)
    if path != STATE["path"] or key != STATE["key"]:
        if not int(label("Container.NumItems") or 0):
            return                                            # #44: not filled yet, so its kind is not known yet
        # a new folder: bring the view chosen for this kind, once
        xbmc.executebuiltin("ClearProperty(lucent.view.picked,home)")   # 3.1.18: a pick counts for its own folder only
        STATE.update(path=path, key=key, since=now, view=view, applied=0, until=0.0, again=0, wait="",
                     restore=POSITIONS.get(path) if opened else None)
        saved = (label(f"Skin.String({key})") or "58") if key == SEASON_KEY else label(f"Skin.String({key})")
        if saved.isdigit() and int(saved) != view and int(saved) in WINDOWS[window]:
            done("")                                          # #44: keep the list hidden until the view is on
            xbmc.executebuiltin(f"Container.SetViewMode({saved})")
            STATE.update(applied=int(saved), until=now + 2.0, wait=f"view {view} -> {saved}")
        else:
            done(path)
        return
    if STATE["applied"] and (view == STATE["applied"] or now - STATE["since"] > 1.0):
        # 3.0.30: one log line when the list stayed hidden noticeably long, so a report shows it
        hidden = now - STATE["since"]
        if STATE.get("wait") and hidden > 0.25:
            ok = "on screen" if view == STATE["applied"] else "did not come, gave up"
            xbmc.log(f"[skin.lucent] views: list hidden {hidden:.2f} s in {key} ({STATE['wait']}, {ok})", xbmc.LOGINFO)
        STATE["wait"] = ""
        done(path)                                            # the chosen view is on screen (or we stop waiting)
    if STATE["restore"] and now - STATE["since"] > 0.4:
        restore(view)
    elif view and now - STATE["since"] > 1.0:
        remember(path)
    if view and view != STATE["view"]:
        if STATE["applied"] and view == STATE["applied"] and now < STATE["until"]:
            STATE["view"] = view                              # our own change
            return
        STATE["view"] = view
        if now - STATE["since"] <= 0.8:
            return
        # 3.0.24: only a view you picked yourself is remembered: a key press after the folder opened. Kodi itself
        # sometimes sets its own view again on a slow add-on list (it loads in steps or refreshes); that was saved as
        # "your choice" and your view became List (50) again. Then bring the remembered view back instead.
        # 3.1.18: only when it came from the view button of the side menu (2, it sets lucent.view.picked). Any key counted before: after
        # Choose art on the info page Kodi reloads the list and sometimes shows it as List (50); the Back press you
        # made just then made that "your choice", and the list stayed List until you picked Posters again.
        pressed = bool(label("Window(home).Property(lucent.view.picked)")) or cond("Control.HasFocus(2)")
        if pressed:
            xbmc.executebuiltin("ClearProperty(lucent.view.picked,home)")
            xbmc.executebuiltin(f"Skin.SetString({key},{view})")
            xbmc.log(f"[skin.lucent] views: {key} = {view}", xbmc.LOGINFO)
            return
        saved = (label(f"Skin.String({key})") or "58") if key == SEASON_KEY else label(f"Skin.String({key})")
        recent = [t for t in STATE.get("reverts") or [] if now - t < 10]
        if saved.isdigit() and int(saved) != view and int(saved) in WINDOWS[window] and len(recent) < 3:
            STATE["reverts"] = recent + [now]                    # 3.1.18: at most 3 times in 10 s (was 3 per folder)
            xbmc.executebuiltin(f"Container.SetViewMode({saved})")
            STATE.update(applied=int(saved), until=now + 2.0)
            xbmc.log(f"[skin.lucent] views: Kodi set {view} by itself, back to {saved}", xbmc.LOGINFO)


SEASON_KEY = "lucent.view.videos.seasonfolder"


def season_folder(path):
    """3.0.35: is this folder the episodes of one season of one series? Then it shows as the series page (view 58),
    with on its first button where to go on (lucent.s58.*)."""
    import xbmcgui
    home = xbmcgui.Window(HOME_ID)
    total = int(label("Container.NumItems") or 0)
    if not total:
        return False
    items = []
    for i in range(min(total + 1, 400)):
        name = label(f"Container.ListItemAbsolute({i}).Label")
        if not name or name == "..":
            continue
        items.append(i)
    if not items:
        return False
    first, last = items[0], items[-1]
    show = label(f"Container.ListItemAbsolute({first}).TVShowTitle")
    season = label(f"Container.ListItemAbsolute({first}).Season")
    if not show or season == "" or show != label(f"Container.ListItemAbsolute({last}).TVShowTitle") \
            or season != label(f"Container.ListItemAbsolute({last}).Season"):
        if home.getProperty("lucent.seasonfolder") == path:
            home.clearProperty("lucent.seasonfolder")
        return False
    seen = [cond(f"Integer.IsGreater(Container.ListItemAbsolute({i}).PlayCount,0)") for i in items]
    nxt = next((i for i, w in zip(items, seen) if not w), None)
    state = "again" if all(seen) else ("continue" if any(seen) or cond("Integer.IsGreater(Container.ListItemAbsolute(%d).PercentPlayed,0)" % items[0]) else "play")
    pick = nxt if nxt is not None else items[0]
    home.setProperty("lucent.s58.state", state)
    home.setProperty("lucent.s58.idx", str(pick))
    home.setProperty("lucent.s58.next", f"S{season} A{label(f'Container.ListItemAbsolute({pick}).Episode')}")
    home.setProperty("lucent.s58.left", str(seen.count(False)) if 0 < seen.count(False) < len(seen) else "")
    one = lambda name: label(f"Container.ListItemAbsolute({first}).{name}")   # noqa: E731
    home.setProperty("lucent.s58.show", show)
    home.setProperty("lucent.s58.season", season)
    home.setProperty("lucent.s58.year", one("Year"))
    home.setProperty("lucent.s58.mpaa", one("MPAA"))
    home.setProperty("lucent.s58.logo", one("Art(tvshow.clearlogo)"))
    home.setProperty("lucent.s58.fanart", one("Art(tvshow.fanart)") or one("Art(fanart)"))
    home.setProperty("lucent.s58.parent", "1" if first > 0 else "")
    home.setProperty("lucent.s58.count", str(len(items)))
    home.setProperty("lucent.seasonfolder", path)
    STATE["s58"] = ""
    return True


def season_focus(path):
    """View 58 hides the '..' item left of the first episode: start on the first episode, and Left from it goes to the
    side menu, as on the series page."""
    if not cond("Control.HasFocus(58)") or label("ListItem.Label") != "..":
        return
    now = time.time()
    if STATE.get("s58") != path:
        STATE["s58"], STATE["s58_at"] = path, now
        xbmc.executebuiltin("Control.SetFocus(58,1,absolute)")
    elif now - STATE.get("s58_at", 0) > 1.0 and not cond("System.IdleTime(1)"):
        STATE["s58_at"] = now                             # you pressed Left on the first episode: the side menu
        xbmc.executebuiltin("SetFocus(9050)")
    elif now - STATE.get("s58_at", 0) > 1.0:
        STATE["s58_at"] = now                             # focus came here by itself (Kodi, a refresh): first episode
        xbmc.executebuiltin("Control.SetFocus(58,1,absolute)")


def done(path):
    import xbmcgui
    xbmcgui.Window(HOME_ID).setProperty(DONE, path)


def fast_loop(monitor, stop):
    """Run tick() quickly while a media window opens a folder, so the remembered view is set before the folder is shown.

    3.1.1: only fast (20 times a second) while a folder is new or its view is still being set; after that once a second,
    and not at all while you scroll. Every question to Kodi from a script waits for the picture being drawn, and the
    full tick asks about 20 of them: 20 times a second that made scrolling in the library stutter on small boxes (#46).
    """
    import xbmcgui
    home = xbmcgui.Window(HOME_ID)
    home.setProperty(GUARD, "1")
    media = " | ".join(f"Window.IsActive({w})" for w in WINDOWS)
    seen, changed, last = None, 0.0, 0.0
    try:
        while not stop.is_set() and not monitor.abortRequested():
            busy = cond(media)
            fast = False
            if busy:
                now = time.time()
                path = label("Container.FolderPath")
                if path != seen:
                    seen, changed = path, now
                fast = now - changed < 1.5 or (now - changed < 10 and (path != STATE["path"] or bool(STATE["wait"]) or bool(STATE["restore"])))
                if fast or (now - last >= 1.0 and not cond("Container.Scrolling")):
                    last = now
                    try:
                        tick()
                    except Exception as error:  # noqa: BLE001
                        xbmc.log(f"[skin.lucent] views: {error}", xbmc.LOGINFO)
            else:
                seen = None
            if monitor.waitForAbort(0.05 if fast else 0.25 if busy else 0.5):
                break
    finally:
        home.clearProperty(GUARD)
        home.clearProperty(DONE)


def remember(path):
    item = label("ListItem.Label")
    if item and item != "..":
        POSITIONS[path] = (item, label("ListItem.FileNameAndPath"))
        if len(POSITIONS) > 60:
            POSITIONS.pop(next(iter(POSITIONS)))


def restore(view):
    """Back on the title you were on when you left this folder (found by its name and file, not by number)."""
    item, file = STATE["restore"]
    STATE["restore"] = None
    if not view or label("ListItem.Label") == item:
        return
    total = int(label("Container.NumItems") or 0)
    for i in range(min(total + 1, 3000)):
        if label(f"Container({view}).ListItemAbsolute({i}).Label") == item and \
                (not file or label(f"Container({view}).ListItemAbsolute({i}).FileNameAndPath") == file):
            xbmc.executebuiltin(f"SetFocus({view},{i},absolute)")
            return


def choose_s56_episodes():
    """Season page: how the episodes are shown - a row (as before), a timeline, cards or a list with flags."""
    import xbmcgui
    names = [xbmc.getLocalizedString(n) for n in (31868, 31850, 31851, 31854)]
    keys = ["", "timeline", "cards", "flags"]
    now = label("Skin.String(lucent.s56.eps)")
    pick = xbmcgui.Dialog().select(xbmc.getLocalizedString(31867), names, preselect=keys.index(now) if now in keys else 0)
    if pick < 0:
        return
    if keys[pick]:
        xbmc.executebuiltin(f"Skin.SetString(lucent.s56.eps,{keys[pick]})")
    else:
        xbmc.executebuiltin("Skin.Reset(lucent.s56.eps)")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "s56eps":
        choose_s56_episodes()
