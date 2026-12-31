import pytest
from fastapi.testclient import TestClient

from app.deps import get_cache, get_tmdb
from app.main import app
from app.routes import catalog
from app.services.movies import MAX_RESULTS, is_blocked, search_movies


def hit(id_, title, votes, date="2019-05-30", poster="/p.jpg"):
    return {"id": id_, "title": title, "vote_count": votes, "release_date": date, "poster_path": poster}


class FakeTmdb:
    def __init__(self, by_lang):
        self.by_lang, self.calls = by_lang, []

    async def get(self, path, **params):
        self.calls.append(params)
        return {"results": self.by_lang.get(params["language"], [])}


PARASITE = FakeTmdb({
    "es-MX": [hit(1, "Parasite", 93, "1982"), hit(496243, "Parásitos", 22000)],
    "en-US": [hit(496243, "Parasite", 22000), hit(2, "Parasite Dolls", 41, "", None)],
})


async def test_searches_both_languages_and_sorts_by_votes(cache):
    got = await search_movies(PARASITE, cache, "  Parasite ", "es")
    assert [(m["id"], m["title"]) for m in got] == [(496243, "Parásitos"), (1, "Parasite"), (2, "Parasite Dolls")]
    assert got[0]["year"] == 2019 and got[0]["poster"].endswith("/p.jpg")
    assert got[2]["year"] is None and got[2]["poster"] is None
    assert {c["query"] for c in PARASITE.calls} == {"parasite"}


async def test_english_interface_keeps_english_titles(cache):
    got = await search_movies(PARASITE, cache, "parasite", "en")
    assert got[0]["title"] == "Parasite"


async def test_results_are_capped_and_cached(cache):
    tmdb = FakeTmdb({"es-MX": [hit(i, f"m{i}", i) for i in range(20)]})
    assert len(await search_movies(tmdb, cache, "m", "es")) == MAX_RESULTS
    await search_movies(tmdb, cache, "M ", "es")
    assert len(tmdb.calls) == 2  # un idioma cada uno, una sola vez


async def test_empty_query_does_not_call_tmdb(cache):
    tmdb = FakeTmdb({})
    assert await search_movies(tmdb, cache, "   ", "es") == []
    assert tmdb.calls == []


@pytest.mark.parametrize("text", ["faggot", "FAGGOTS", "f4ggot", "Maricón", "maricones", "Faggotgirl", "white  power"])
def test_hate_terms_are_blocked(text):
    assert is_blocked(text)


@pytest.mark.parametrize("text", ["El cisne negro", "Raccoon", "Japón", "The Mistress of Spices", "1917", "300"])
def test_normal_titles_are_not_blocked(text):
    assert not is_blocked(text)


async def test_blocked_searches_and_titles_give_nothing(cache):
    tmdb = FakeTmdb({
        "es-MX": [hit(1, "Título limpio", 9), hit(2, "Otra", 5), hit(3, "Limpia", 4) | {"original_title": "Faggot"}],
        "en-US": [hit(1, "The Faggots", 9)],
    })
    assert await search_movies(tmdb, cache, "Faggot", "es") == [] and tmdb.calls == []
    # el título en otro idioma o el original también la descartan
    assert [m["id"] for m in await search_movies(tmdb, cache, "otra", "es")] == [2]


@pytest.fixture
def c(cache, monkeypatch):
    monkeypatch.setattr(catalog.search_limit, "_hits", {})
    app.dependency_overrides |= {get_tmdb: lambda: PARASITE, get_cache: lambda: cache}
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_search_endpoint_is_public_and_light(c):
    r = c.get("/search", params={"q": "parasite"})
    assert r.status_code == 200
    assert r.json()[0] == {"id": 496243, "title": "Parásitos", "year": 2019, "poster": r.json()[0]["poster"]}


@pytest.mark.parametrize("params", [{"q": "x" * 101}, {"q": "a", "lang": "fr"}])
def test_search_rejects_invalid_params(c, params):
    assert c.get("/search", params=params).status_code == 422


def test_search_is_rate_limited(c):
    for _ in range(catalog.search_limit.limit):
        assert c.get("/search", params={"q": "parasite"}).status_code == 200
    assert c.get("/search", params={"q": "parasite"}).status_code == 429
