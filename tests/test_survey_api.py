import pytest
from fastapi.testclient import TestClient

from app.catalog import DUELS, SUGGESTIONS
from app.clients.tmdb import TmdbError
from app.deps import get_cache, get_tmdb
from app.main import app
from app.routes import catalog
from app.services.duels import DUEL_COUNT


class FakeTmdb:
    def __init__(self, broken=()):
        self.broken, self.calls = set(broken), 0

    async def get(self, path, **params):
        self.calls += 1
        if path == "/discover/movie":
            good = {"genre_ids": [], "vote_count": 5000, "vote_average": 8}
            return {"results": [{"id": i, **good} for i in range(100, 120)]}
        mid = int(path.split("/")[2])
        if mid in self.broken:
            raise TmdbError("caído")
        if path.endswith("/watch/providers"):
            if -mid in self.broken:  # negativo: solo fallan sus plataformas
                raise TmdbError("caído")
            return {"results": {"CR": {"flatrate": [{"provider_name": "Netflix"}]}}}
        es = {"iso_639_1": "es", "iso_3166_1": "MX", "data": {"title": f"es{mid}"}}
        return {"id": mid, "title": f"m{mid}", "release_date": "2001-01-01", "poster_path": "/p.jpg",
                "translations": {"translations": [es]}}


@pytest.fixture
def client(cache, monkeypatch):
    monkeypatch.setattr(catalog.survey_limit, "_hits", {})
    monkeypatch.setattr(catalog.movies_limit, "_hits", {})

    def make(tmdb):
        app.dependency_overrides |= {get_tmdb: lambda: tmdb, get_cache: lambda: cache}
        return TestClient(app)

    yield make
    app.dependency_overrides.clear()


def test_duels_come_in_pairs_with_posters_and_are_cached(client):
    tmdb = FakeTmdb()
    c = client(tmdb)
    r = c.get("/survey/duels")
    assert r.status_code == 200
    assert [[a["id"], b["id"]] for a, b in r.json()] == [list(p) for p in DUELS]
    assert r.json()[0][0]["title"] == f"es{DUELS[0][0]}" and r.json()[0][0]["poster"].endswith("/p.jpg")
    c.get("/survey/duels", params={"lang": "en"})
    assert tmdb.calls == 2 * len(DUELS)  # la segunda vez, en otro idioma, sale de la caché


def test_a_failing_movie_drops_only_its_duel(client):
    r = client(FakeTmdb(broken={DUELS[0][1]})).get("/survey/duels")
    assert [a["id"] for a, _ in r.json()] == [a for a, _ in DUELS[1:]]


def test_duels_depend_on_the_seed_and_not_on_the_language(client):
    c = client(FakeTmdb())

    def ids(**params):
        return [[m["id"] for m in pair] for pair in c.get("/survey/duels", params={"moods": "feel", **params}).json()]

    first = ids(seed="1")
    assert len(first) == DUEL_COUNT
    assert ids(seed="1", lang="en") == first  # la misma encuesta en otro idioma
    assert ids(seed="2") != first


def test_suggestions_take_one_of_each_group_and_depend_on_the_seed(client):
    c = client(FakeTmdb())

    def ids(**params):
        return [m["id"] for m in c.get("/survey/suggestions", params=params).json()]

    first = ids(seed="1")
    assert len(first) == len(SUGGESTIONS) and all(len(set(first) & set(group)) == 1 for group in SUGGESTIONS)
    assert ids(seed="1", lang="en") == first  # la misma encuesta en otro idioma
    assert ids(seed="2") != first


def test_suggestions_skip_failures(client):
    r = client(FakeTmdb(broken=SUGGESTIONS[1])).get("/survey/suggestions", params={"lang": "en"})
    assert len(r.json()) == len(SUGGESTIONS) - 1 and r.json()[0]["title"] == f"m{r.json()[0]['id']}"


def test_movies_by_id_keep_the_order_and_skip_failures(client):
    tmdb = FakeTmdb(broken={3})
    c = client(tmdb)
    r = c.get("/movies", params={"ids": "5, 3,1,5", "lang": "es"})
    assert r.status_code == 200
    assert [m["id"] for m in r.json()] == [5, 1] and r.json()[0]["title"] == "es5"
    c.get("/movies", params={"ids": "1,5", "lang": "en"})
    assert tmdb.calls == 3  # 5, 3 y 1 una vez: lo demás sale de la caché


@pytest.mark.parametrize("ids", ["1,abc", "-1", ",".join(str(i) for i in range(catalog.MAX_IDS + 1))])
def test_movies_reject_bad_ids(client, ids):
    assert client(FakeTmdb()).get("/movies", params={"ids": ids}).status_code == 422


def test_movies_with_watch_add_platforms_and_skip_the_ones_that_fail(client):
    r = client(FakeTmdb(broken={-3})).get("/movies", params={"ids": "5,3,1", "watch": "true"})
    assert [(m["id"], m["platforms"]) for m in r.json()] == [(5, ["Netflix"]), (1, ["Netflix"])]
    plain = client(FakeTmdb()).get("/movies", params={"ids": "5"}).json()
    assert plain[0]["platforms"] == []  # sin watch, solo datos


def test_movies_with_watch_allow_one_survey_at_most(client):
    ids = ",".join(str(i) for i in range(1, catalog.MAX_WATCH + 2))
    assert client(FakeTmdb()).get("/movies", params={"ids": ids, "watch": "true"}).status_code == 422


def test_movies_without_ids_is_empty(client):
    assert client(FakeTmdb()).get("/movies").json() == []


def test_movies_rate_limit(client):
    c = client(FakeTmdb())
    for _ in range(catalog.movies_limit.limit):
        assert c.get("/movies", params={"ids": "1"}).status_code == 200
    assert c.get("/movies", params={"ids": "1"}).status_code == 429


def test_duels_validate_the_answers(client):
    c = client(FakeTmdb())
    assert c.get("/survey/duels", params={"moods": "nope"}).status_code == 422
    assert c.get("/survey/duels", params={"moods": ["feel", "laugh", "scare"]}).status_code == 422
    assert c.get("/survey/duels", params={"company": "boss"}).status_code == 422
