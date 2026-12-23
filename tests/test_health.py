import asyncio

import pytest
from fastapi.testclient import TestClient

from app.main import app


def test_health():
    with TestClient(app) as c:
        r = c.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


class FakeDb:
    def __init__(self, fail=False, hang=False):
        self.fail, self.hang = fail, hang

    async def command(self, name):
        assert name == "ping"
        if self.hang:
            await asyncio.sleep(10)
        if self.fail:
            raise ConnectionError("Atlas caído")
        return {"ok": 1}


@pytest.fixture
def with_db(monkeypatch):
    def use(db):
        monkeypatch.setattr(app.state, "db", db, raising=False)
        return TestClient(app)  # sin lifespan: no abre la base real

    return use


def test_db_health_pings_mongo(with_db):
    r = with_db(FakeDb()).get("/health/db")
    assert r.status_code == 200 and r.json() == {"status": "ok", "db": "ok"}


@pytest.mark.parametrize("db", [FakeDb(fail=True), FakeDb(hang=True)])
def test_db_health_is_503_when_mongo_fails_or_hangs(with_db, monkeypatch, db):
    monkeypatch.setattr("app.main.DB_PING_TIMEOUT", 0.1)
    r = with_db(db).get("/health/db")
    assert r.status_code == 503 and r.json() == {"status": "error", "db": "down"}


def test_db_health_without_mongo(with_db):
    r = with_db(None).get("/health/db")
    assert r.status_code == 200 and r.json()["db"] == "not configured"
