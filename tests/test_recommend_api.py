import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.deps import get_cache, get_omdb, get_tmdb
from app.main import app
from app.routes import recommend as route
from app.schemas import Candidate

ANSWERS = {
    "moods": ["tension"], "company": "solo", "avoid": [], "duelPicks": ["27205"], "liked": [],
    "boosted": [], "disliked": [], "seen": [], "numMovies": 5,
}


@pytest.fixture
def c(monkeypatch, cache):
    seen = {}

    async def fake_build(tmdb, omdb, cache_, answers, owned, lang):
        seen.update(answers=answers, owned=owned, lang=lang)
        return [Candidate(id=1, title="Oldboy", platforms=["Netflix"])]

    monkeypatch.setattr(route, "build_candidates", fake_build)
    monkeypatch.setattr(route.recommend_limit, "_hits", {})
    app.dependency_overrides |= {get_tmdb: lambda: object(), get_omdb: lambda: None, get_cache: lambda: cache}
    client = TestClient(app)
    client.seen = seen
    yield client
    app.dependency_overrides.clear()


def test_recommends_without_a_token(c):
    r = c.post("/recommend", json={"answers": ANSWERS, "ownedPlatforms": ["Netflix"], "lang": "en"})
    assert r.status_code == 200
    assert r.json()[0]["title"] == "Oldboy" and r.json()[0]["platforms"] == ["Netflix"]
    assert c.seen["owned"] == ["Netflix"] and c.seen["lang"] == "en" and c.seen["answers"].duelPicks == ["27205"]


def test_platforms_and_lang_are_optional(c):
    assert c.post("/recommend", json={"answers": ANSWERS}).status_code == 200
    assert c.seen["owned"] == [] and c.seen["lang"] == "es"


@pytest.mark.parametrize("body", [
    {},
    {"answers": {**ANSWERS, "moods": ["a", "b"]}},
    {"answers": ANSWERS, "lang": "fr"},
    {"answers": ANSWERS, "ownedPlatforms": ["x" * 41]},
])
def test_invalid_bodies_are_rejected(c, body):
    assert c.post("/recommend", json=body).status_code == 422


def test_rate_limit_per_ip(c):
    def post(ip):
        return c.post("/recommend", json={"answers": ANSWERS}, headers={"X-Forwarded-For": ip})

    for _ in range(route.recommend_limit.limit):
        assert post("1.1.1.1").status_code == 200
    headers = {"X-Forwarded-For": "1.1.1.1, 10.0.0.1", "Origin": settings.origins[0]}
    r = c.post("/recommend", json={"answers": ANSWERS}, headers=headers)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0  # cuenta el primer valor: la IP del cliente
    assert "retry-after" in r.headers["Access-Control-Expose-Headers"].lower()  # el navegador puede leerlo
    assert post("2.2.2.2").status_code == 200


def test_without_tmdb_it_is_unavailable(c):
    del app.dependency_overrides[get_tmdb]
    app.state.tmdb = None
    assert c.post("/recommend", json={"answers": ANSWERS}).status_code == 503
