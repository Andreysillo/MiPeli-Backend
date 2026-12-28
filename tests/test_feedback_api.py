import uuid

import pytest
from fastapi.testclient import TestClient

from app.cache import MemoryCache
from app.deps import get_feedback
from app.main import app
from app.routes.feedback import feedback_limit


def body(**changes):
    return {
        "id": str(uuid.uuid4()), "useful": True, "movies": [496243, 670], "moods": ["tension"], "company": "solo",
        **changes,
    }


@pytest.fixture
def coll():
    coll = MemoryCache()
    app.dependency_overrides[get_feedback] = lambda: coll
    feedback_limit._hits.clear()
    yield coll
    app.dependency_overrides.clear()
    feedback_limit._hits.clear()


@pytest.fixture
def c(coll):
    return TestClient(app)


def test_saves_without_a_token_and_keeps_nothing_personal(c, coll):
    b = body()
    assert c.post("/feedback", json=b).status_code == 204
    doc = coll.docs[b["id"]]
    assert doc["useful"] is True and doc["movies"] == [496243, 670]
    assert set(doc) == {"_id", "at", "useful", "movies", "moods", "company"}


def test_changing_your_mind_replaces_the_rating(c, coll):
    b = body()
    c.post("/feedback", json=b)
    c.post("/feedback", json={**b, "useful": False})
    assert [d["useful"] for d in coll.docs.values()] == [False]


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "no-es-un-uuid"},
        {"movies": []},
        {"movies": list(range(1, 12))},
        {"movies": [2**70]},
        {"moods": ["laugh", "tension", "feel"]},
        {"useful": "quizás"},
    ],
)
def test_invalid_body_is_422(c, coll, bad):
    assert c.post("/feedback", json=body(**bad)).status_code == 422
    assert coll.docs == {}


def test_limit_per_ip(c):
    assert [c.post("/feedback", json=body()).status_code for _ in range(11)] == [204] * 10 + [429]
