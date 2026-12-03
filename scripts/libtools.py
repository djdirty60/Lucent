# -*- coding: utf-8 -*-
"""Lucent: small jobs on Kodi's own library, from the side menu of the lists (no other add-on needed).

    RunScript(special://skin/scripts/libtools.py,surprise,<0 film | 1 series | 2 either>)
        something from your library you have not seen yet (asks for a genre), shown on its info page
    RunScript(special://skin/scripts/libtools.py,nextinset,<videodb://movies/sets/<id>/...>)
        play the next film of a collection: the one you started, else the first unseen one (by year)
"""
import json
import random
import re
import sys

import xbmc
import xbmcgui

NL = xbmc.getLanguage(xbmc.ISO_639_1) == "nl"


def t(nl, en):
    return nl if NL else en


def log(text):
    xbmc.log(f"[skin.lucent] libtools: {text}", xbmc.LOGINFO)


def rpc(method, params):
    answer = json.loads(xbmc.executeJSONRPC(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})))
    if "error" in answer:
        log(f"{method}: {answer['error']}")
    return answer.get("result") or {}


def surprise(args):
    kinds = [t("Film", "Film"), t("Serie", "Series"), t("Maakt niet uit", "Either")]
    pick = int(args[0]) if args and args[0].isdigit() else xbmcgui.Dialog().select(t("Verras me", "Surprise me"), kinds)
    if pick < 0:
        return
    pools = []
    if pick in (0, 2):
        pools.append(("movie", "VideoLibrary.GetMovies", "movies", "movieid"))
    if pick in (1, 2):
        pools.append(("tvshow", "VideoLibrary.GetTVShows", "tvshows", "tvshowid"))
    genres = set()
    for kind, *_ in pools:
        for genre in rpc("VideoLibrary.GetGenres", {"type": kind}).get("genres", []):
            genres.add(genre.get("label", ""))
    genres = sorted(g for g in genres if g)
    choice = xbmcgui.Dialog().select(t("Welk genre?", "Which genre?"), [t("Alle genres", "All genres")] + genres)
    if choice < 0:
        return
    genre = genres[choice - 1] if choice > 0 else ""
    found = []
    for kind, method, field, idname in pools:
        props = ["title", "year", "art", "plot", "genre", "rating", "file"]
        if kind == "movie":
            rules = [{"field": "playcount", "operator": "is", "value": "0"}]
            if genre:
                rules.append({"field": "genre", "operator": "is", "value": genre})
            flt = {"and": rules} if len(rules) > 1 else rules[0]
        else:                                     # a series counts while not every episode is watched
            flt = {"field": "genre", "operator": "is", "value": genre} if genre else None
            props += ["watchedepisodes", "episode"]
        params = {"properties": props}
        if flt:
            params["filter"] = flt
        for item in rpc(method, params).get(field, []):
            if kind == "tvshow" and item.get("episode") and item.get("watchedepisodes", 0) >= item.get("episode", 0):
                continue
            found.append((kind, idname, item))
    if not found:
        xbmcgui.Dialog().notification("Lucent", t("Niets gevonden dat je nog niet zag", "Nothing unseen found"),
                                      xbmcgui.NOTIFICATION_INFO, 4000)
        return
    kind, idname, item = random.choice(found)
    log(f"surprise: {item.get('title')} ({kind})")
    li = xbmcgui.ListItem(item.get("title", ""), offscreen=True)
    li.setArt(item.get("art") or {})
    li.setPath(item.get("file", ""))
    tag = li.getVideoInfoTag()
    tag.setMediaType(kind)
    tag.setDbId(int(item[idname]))
    tag.setTitle(item.get("title", ""))
    tag.setYear(int(item.get("year") or 0))
    tag.setPlot(item.get("plot", ""))
    tag.setGenres(item.get("genre") or [])
    xbmcgui.Dialog().info(li)


def _show_from_path(path):
    """videodb://tvshows/titles/901/ (or .../genres/3/901/) -> 901."""
    path = str(path or "")
    if not path.startswith("videodb://tvshows/"):
        return 0
    parts = [p for p in path[len("videodb://tvshows/"):].split("?")[0].split("/") if p]
    numbers = [p for p in parts[1:] if p.isdigit()]
    if not numbers:
        return 0
    return int(numbers[0] if parts[0] == "titles" or len(numbers) == 1 else numbers[1])


def _find_show():
    """3.0.32: the library number of the series of the seasons page, also when the page was opened from a row on Home
    (videodb://inprogresstvshows/12/, library://video/tvshows/titles.xml/12/) or the path has no number: then by title."""
    import re
    for label in ("Container(56).ListItem.TvShowDBID", "ListItem.TvShowDBID"):
        value = xbmc.getInfoLabel(label)
        if value.isdigit():
            return int(value)
    path = xbmc.getInfoLabel("Container.FolderPath")
    dbid = _show_from_path(path)
    if dbid:
        return dbid
    m = re.search(r"(?:inprogresstvshows|recentlyaddedepisodes|tvshows[^/]*/[^/]+)/(\d+)/", path.split("?")[0])
    if m and (path.startswith("videodb://") or path.startswith("library://video/")):
        return int(m.group(1))
    for label in ("Container(56).ListItem.TVShowTitle", "Container.ShowTitle", "ListItem.TVShowTitle"):
        title = xbmc.getInfoLabel(label)
        if title:
            shows = rpc("VideoLibrary.GetTVShows", {"filter": {"field": "title", "operator": "is", "value": title}}).get("tvshows") or []
            if len(shows) == 1:
                return int(shows[0]["tvshowid"])
    return 0


def show_info():
    """3.0.31: More info on the seasons page: the info page of the series itself (Action(Info) there showed the
    season under the cursor, which has almost no information)."""
    dbid = _find_show()
    props = ["title", "originaltitle", "plot", "year", "premiered", "rating", "votes", "genre", "studio", "mpaa", "cast",
             "art", "file", "uniqueid", "tag", "episode", "watchedepisodes", "season", "playcount", "runtime",
             "sorttitle", "dateadded", "lastplayed", "imdbnumber"]
    show = rpc("VideoLibrary.GetTVShowDetails", {"tvshowid": dbid, "properties": props}).get("tvshowdetails") if dbid else None
    if not show:
        log(f"showinfo: no library series ({dbid}), info of the season instead")
        xbmc.executebuiltin("SetFocus(56)")
        xbmc.executebuiltin("Action(Info)")
        return
    # 3.0.34: the library path of the series (videodb://), not its folder on disk: with the folder Kodi 22 tried to add
    # the series again ('ShowInfo: could not add episode ... tvshow does not exist yet') and showed nothing
    li = xbmcgui.ListItem(show.get("title", ""), path=f"videodb://tvshows/titles/{dbid}/", offscreen=True)
    li.setArt(show.get("art") or {})
    li.setIsFolder(True)
    li.setProperty("TotalEpisodes", str(show.get("episode") or 0))
    li.setProperty("WatchedEpisodes", str(show.get("watchedepisodes") or 0))
    li.setProperty("UnWatchedEpisodes", str(max(0, (show.get("episode") or 0) - (show.get("watchedepisodes") or 0))))
    li.setProperty("TotalSeasons", str(show.get("season") or 0))
    tag = li.getVideoInfoTag()
    tag.setMediaType("tvshow")
    tag.setDbId(dbid)
    tag.setTitle(show.get("title", ""))
    tag.setTvShowTitle(show.get("title", ""))
    tag.setOriginalTitle(show.get("originaltitle", ""))
    tag.setSortTitle(show.get("sorttitle", ""))
    tag.setPlot(show.get("plot", ""))
    tag.setYear(int(show.get("year") or 0))
    tag.setPremiered(show.get("premiered", ""))
    tag.setFirstAired(show.get("premiered", ""))
    tag.setGenres(show.get("genre") or [])
    tag.setStudios(show.get("studio") or [])
    tag.setTags(show.get("tag") or [])
    tag.setMpaa(show.get("mpaa", ""))
    tag.setDuration(int(show.get("runtime") or 0))
    tag.setPlaycount(int(show.get("playcount") or 0))
    tag.setDateAdded(show.get("dateadded", ""))
    tag.setLastPlayed(show.get("lastplayed", ""))
    tag.setIMDBNumber(show.get("imdbnumber", ""))
    tag.setUniqueIDs(show.get("uniqueid") or {}, "tmdb" if "tmdb" in (show.get("uniqueid") or {}) else "")
    tag.setRating(float(show.get("rating") or 0), int(show.get("votes") or 0), "", True)
    tag.setCast([xbmc.Actor(c.get("name", ""), c.get("role", ""), int(c.get("order") or 0), c.get("thumbnail", ""))
                 for c in show.get("cast") or []])
    log(f"showinfo: {show.get('title')} ({dbid})")
    xbmcgui.Dialog().info(li)


# 3.0.32: the quick choices above the poster wall (Kodi library): Alles, Niet gezien, Nieuw, 4K, Onder 2 uur, A–Z
CHIPS = {
    "unwatched": {"rules": {"and": [{"field": "playcount", "operator": "is", "value": "0"}]}},
    "new": {"order": {"direction": "descending", "method": "dateadded"}},
    "4k": {"rules": {"and": [{"field": "videoresolution", "operator": "is", "value": "2160"}]}},
    "short": {"rules": {"and": [{"field": "time", "operator": "lessthan", "value": "02:00:00"}]}},
    "az": {"order": {"direction": "ascending", "method": "sorttitle"}},
}


def chip(args):
    import urllib.parse
    name = args[0] if args else "all"
    path = xbmc.getInfoLabel("Container.FolderPath").split("?")[0]
    if not path.startswith(("videodb://movies/titles", "videodb://tvshows/titles")):
        return
    home = xbmcgui.Window(10000)
    if name not in CHIPS:
        home.clearProperty("lucent.chip")
        xbmc.executebuiltin(f"Container.Update({path},replace)")
        return
    xsp = dict(CHIPS[name], type="movies" if path.startswith("videodb://movies/") else "tvshows")
    home.setProperty("lucent.chip", name)
    url = path + "?xsp=" + urllib.parse.quote(json.dumps(xsp, separators=(",", ":")))
    log(f"chip {name}: {url}")
    xbmc.executebuiltin(f"Container.Update({url},replace)")


def next_in_set(args):
    match = re.search(r"videodb://movies/sets/(\d+)", ",".join(args))
    if not match:
        return
    detail = rpc("VideoLibrary.GetMovieSetDetails", {
        "setid": int(match.group(1)),
        "movies": {"properties": ["title", "playcount", "file", "year", "resume"], "sort": {"method": "year"}}}).get("setdetails", {})
    films = detail.get("movies", [])
    todo = [m for m in films if (m.get("resume") or {}).get("position")] or [m for m in films if not m.get("playcount")]
    if not todo:
        xbmcgui.Dialog().notification("Lucent", t("Je hebt deze hele collectie gezien", "You have seen this whole collection"),
                                      xbmcgui.NOTIFICATION_INFO, 4000)
        return
    film = todo[0]
    log(f"next in set: {film.get('title')}")
    resume = ",resume" if (film.get("resume") or {}).get("position") else ""
    xbmc.executebuiltin(f'PlayMedia("{film["file"]}"{resume})')


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "surprise":
        surprise(sys.argv[2:])
    elif action == "nextinset":
        next_in_set(sys.argv[2:])
    elif action == "chip":
        chip(sys.argv[2:])
    elif action == "showinfo":
        show_info()
