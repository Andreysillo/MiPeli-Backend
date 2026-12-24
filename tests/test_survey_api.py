import pytest
from fastapi.testclient import TestClient

from app.catalog import DUELS, SUGGESTIONS
from app.clients.tmdb import TmdbError
from app.deps import get_cache, get_tmdb
from app.main import app
from app.routes import catalog


class FakeTmdb:
    def __init__(self, broken=()):
        self.broken, self.calls = set(broken), 0

    async def get(self, path, **params):
        self.calls += 1
        mid = int(path.split("/")[2])
        if mid in self.broken:
            raise TmdbError("caído")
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


def test_suggestions_keep_their_order_and_skip_failures(client):
    r = client(FakeTmdb(broken={SUGGESTIONS[1]})).get("/survey/suggestions", params={"lang": "en"})
    assert [m["id"] for m in r.json()] == [SUGGESTIONS[0], *SUGGESTIONS[2:]]
    assert r.json()[0]["title"] == f"m{SUGGESTIONS[0]}"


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


def test_movies_without_ids_is_empty(client):
    assert client(FakeTmdb()).get("/movies").json() == []


def test_movies_rate_limit(client):
    c = client(FakeTmdb())
    for _ in range(catalog.movies_limit.limit):
        assert c.get("/movies", params={"ids": "1"}).status_code == 200
    assert c.get("/movies", params={"ids": "1"}).status_code == 429
