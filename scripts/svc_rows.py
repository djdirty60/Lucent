# -*- coding: utf-8 -*-
"""Lucent: the rows of the streaming service page (service.py and the generator of Lucent_Service.xml use this table).

As Wilfried's example (video, 6 Dec 2026): films and series each their own row under each other, then the genres
(films and series of a genre under each other). Continue watching, Top 10 and Coming soon are one row with both.
Each row: (list id, kind in the video add-on, extra parameters, how many titles (0 = all), layout, row title (en, nl),
line above the title at the top (en, nl; {n} = number, {s} = service)).
"""
GENRES = [  # (en, nl, TMDb film genre, TMDb series genre)
    (("Action", "Actie"), 28, 10759), (("Adventure", "Avontuur"), 12, 10759), (("Animation", "Animatie"), 16, 16),
    (("Comedy", "Komedie"), 35, 35), (("Crime", "Misdaad"), 80, 80), (("Documentary", "Documentaire"), 99, 99),
    (("Drama", "Drama"), 18, 18), (("Family", "Familie"), 10751, 10751), (("Fantasy", "Fantasy"), 14, 10765),
    (("History", "Geschiedenis"), 36, 0), (("Horror", "Horror"), 27, 0), (("Mystery", "Mysterie"), 9648, 9648),
    (("Romance", "Romantiek"), 10749, 0), (("Science fiction", "Sciencefiction"), 878, 10765),
    (("Thriller", "Thriller"), 53, 0), (("War", "Oorlog"), 10752, 10768), (("Western", "Western"), 37, 37),
]

ROWS = [
    (811, "continueall", "", 0, "land", ("Continue watching", "Verder kijken"), ("Continue watching", "Verder kijken")),
    (812, "top10all", "", 10, "top10", ("Top 10 today", "Top 10 vandaag"), ("Number {n} on {s} today", "Nummer {n} op {s} vandaag")),
    (813, "newmovie", "", 0, "poster", ("New films", "Nieuwe films"), ("New on {s}", "Nieuw op {s}")),
    (814, "newtv", "", 0, "poster", ("New series", "Nieuwe series"), ("New on {s}", "Nieuw op {s}")),
    (815, "soonall", "", 0, "soon", ("Coming soon", "Binnenkort"), ("Coming soon on {s}", "Binnenkort op {s}")),
    (816, "popmovie", "", 0, "poster", ("Popular films", "Populaire films"), ("Popular on {s}", "Populair op {s}")),
    (817, "poptv", "", 0, "poster", ("Popular series", "Populaire series"), ("Popular on {s}", "Populair op {s}")),
    (818, "topmovie", "", 0, "poster", ("Top rated films", "Best beoordeelde films"), ("Top rated on {s}", "Best beoordeeld op {s}")),
    (819, "toptv", "", 0, "poster", ("Top rated series", "Best beoordeelde series"), ("Top rated on {s}", "Best beoordeeld op {s}")),
]
_cid = 820
for (_en, _nl), _film, _tv in GENRES:
    for _api, _gid, _what in (("movie", _film, ("films", "films")), ("tv", _tv, ("series", "series"))):
        if _gid:
            ROWS.append((_cid, "genre" + _api, f"&genre={_gid}", 0, "poster", (f"{_en} {_what[0]}", f"{_nl} {_what[1]}"),
                         (f"{_en} on {{s}}", f"{_nl} op {{s}}")))
            _cid += 1
ROW_IDS = [r[0] for r in ROWS]
