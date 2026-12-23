import json
from pathlib import Path

from app.services.movies import (
    get_movie,
    get_platforms,
    join_names,
    localized,
    region_releases,
    to_candidate,
    watch_platforms,
)

FIX = Path(__file__).parent / "fixtures"
MOVIE = json.loads((FIX / "tmdb_movie_parasite.json").read_text(encoding="utf-8"))
WATCH = json.loads((FIX / "tmdb_watch_parasite.json").read_text(encoding="utf-8"))


class FakeTmdb:
    def __init__(self):
        self.calls = []

    async def get(self, path, **params):
        self.calls.append((path, params))
        return WATCH if path.endswith("/watch/providers") else MOVIE


def test_to_candidate_from_real_tmdb_shape():
    c = to_candidate(MOVIE, "es")
    assert c.id == 496243 and c.title == "Parásitos" and c.year == 2019
    assert c.director == "Bong Joon Ho"
    assert len(c.cast) == 5 and c.cast[0] == "Song Kang-ho"
    assert c.genres == ["Comedia", "Thriller", "Drama"]  # TMDB dice "Suspense"; el frontend, Thriller
    assert c.country == "KR" and c.runtime == 133
    assert c.poster.startswith("https://image.tmdb.org/t/p/w500/") and c.imdbId == "tt6751668"
    assert c.overview and c.imdb is None and c.platforms == []


def test_title_and_overview_follow_the_language():
    es, en = to_candidate(MOVIE, "es"), to_candidate(MOVIE, "en")
    assert en.title == "Parasite" and es.title == "Parásitos"
    assert es.overview != en.overview and es.cast == en.cast  # el reparto no cambia de idioma
    # Sin traducción al idioma pedido se usa lo que trae la respuesta
    assert localized({"title": "Solo inglés", "overview": "o"}, "es") == ("Solo inglés", "o")


def test_to_candidate_tolerates_missing_fields():
    c = to_candidate({"id": 1, "title": "X", "genres": [{"id": 10770, "name": "Película de TV"}]}, "es")
    assert c.year is None and c.director is None and c.poster is None and c.genres == [] and c.runtime is None


def test_watch_platforms_keeps_subscriptions_only():
    assert watch_platforms(WATCH) == ["Netflix", "Prime Video"]  # Apple TV Store (alquiler) queda fuera
    assert watch_platforms({"results": {}}) == []


def test_region_releases():
    raw = {"release_dates": {"results": [
        {"iso_3166_1": "US", "release_dates": [{"type": 3, "release_date": "2019-10-11T00:00:00.000Z"}]},
        {"iso_3166_1": "CR", "release_dates": [{"type": 3, "release_date": "2026-12-04T00:00:00.000Z"}]},
    ]}}
    assert region_releases(raw) == [{"type": 3, "date": "2026-12-04"}]
    assert region_releases(MOVIE) == []


async def test_one_tmdb_call_serves_both_languages(cache):
    tmdb = FakeTmdb()
    es = await get_movie(tmdb, cache, 496243, "es")
    en = await get_movie(tmdb, cache, 496243, "en")
    assert es["movie"]["title"] == "Parásitos" and en["movie"]["title"] == "Parasite"
    assert len(tmdb.calls) == 1
    path, params = tmdb.calls[0]
    assert path == "/movie/496243" and params["language"] == "en-US"
    assert params["append_to_response"] == "credits,release_dates,translations"


async def test_get_platforms_is_cached(cache):
    tmdb = FakeTmdb()
    assert await get_platforms(tmdb, cache, 496243) == ["Netflix", "Prime Video"]
    await get_platforms(tmdb, cache, 496243)
    assert len(tmdb.calls) == 1


def test_every_director_is_credited_in_the_interface_language():
    assert join_names(["Daniel Kwan", "Daniel Scheinert"], "es") == "Daniel Kwan y Daniel Scheinert"
    assert join_names(["A", "B", "C", "A"], "en") == "A, B and C"
    assert join_names(["Bong Joon Ho"], "es") == "Bong Joon Ho"
    assert join_names([], "es") is None
