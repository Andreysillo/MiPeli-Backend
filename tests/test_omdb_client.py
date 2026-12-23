import httpx
import pytest

from app.clients.omdb import OmdbClient, OmdbError, imdb_rating


def client(handler):
    return OmdbClient("secret-key", transport=httpx.MockTransport(handler))


async def test_returns_the_rating_and_sends_the_id():
    seen = {}

    def handler(req):
        seen.update(req.url.params)
        return httpx.Response(200, json={"Response": "True", "imdbRating": "8.5"})

    c = client(handler)
    assert await c.rating("tt6751668") == 8.5
    assert seen == {"i": "tt6751668", "apikey": "secret-key"}
    await c.aclose()


@pytest.mark.parametrize("body", [
    {"Response": "True", "imdbRating": "N/A"},
    {"Response": "False", "Error": "Error getting data."},
    {"Response": "True", "imdbRating": None},
])
async def test_missing_rating_is_none(body):
    c = client(lambda req: httpx.Response(200, json=body))
    assert await c.rating("tt6751668") is None
    await c.aclose()


async def test_broken_json_is_none():
    c = client(lambda req: httpx.Response(200, text='{"Error":"Conversion from string "x" to type"}'))
    assert await c.rating("tt6751668") is None
    await c.aclose()


async def test_malformed_ids_never_reach_omdb():
    calls = []
    c = client(lambda req: calls.append(req) or httpx.Response(200, json={}))
    assert await c.rating("tt0000000x") is None
    assert await c.rating("") is None
    assert calls == []
    await c.aclose()


@pytest.mark.parametrize("handler", [
    lambda req: httpx.Response(401, json={"Response": "False", "Error": "Invalid API key!"}),
    lambda req: (_ for _ in ()).throw(httpx.ConnectError("down")),
])
async def test_failures_raise_without_leaking_the_key(handler):
    c = client(handler)
    with pytest.raises(OmdbError) as e:
        await c.rating("tt6751668")
    assert "secret-key" not in str(e.value)
    await c.aclose()


class FakeOmdb:
    def __init__(self, value):
        self.value, self.calls = value, 0

    async def rating(self, imdb_id):
        self.calls += 1
        return self.value


@pytest.mark.parametrize("value", [7.9, None])
async def test_ratings_are_cached_even_when_missing(cache, value):
    omdb = FakeOmdb(value)
    assert await imdb_rating(omdb, cache, "tt1234567") == value
    assert await imdb_rating(omdb, cache, "tt1234567") == value
    assert omdb.calls == 1


class Failing:
    def __init__(self):
        self.calls = 0

    def __call__(self, req):
        self.calls += 1
        return httpx.Response(401, json={"Response": "False", "Error": "Request limit reached!"})


async def test_open_breaker_stops_calling_omdb_and_ratings_fall_back_to_none(cache):
    handler = Failing()
    c = client(handler)
    for i in range(5):
        assert await imdb_rating(c, cache, f"tt100000{i}") is None
    assert handler.calls == 3  # tras 3 fallos el fusible se abre y OMDb no recibe más llamadas
    assert cache.docs == {}  # las fallas no se guardan: se vuelve a preguntar cuando OMDb vuelva
    await c.aclose()
