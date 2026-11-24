import httpx
import pytest

from app.clients.tmdb import TmdbClient, TmdbError


def client(handler, attempts=3):
    waits = []

    async def sleep(s):
        waits.append(s)

    c = TmdbClient("secret-token", transport=httpx.MockTransport(handler), attempts=attempts, sleep=sleep)
    return c, waits


async def test_ok_sends_bearer_and_params():
    seen = {}

    def handler(req):
        seen["auth"] = req.headers["Authorization"]
        seen["url"] = str(req.url)
        return httpx.Response(200, json={"id": 550})

    c, _ = client(handler)
    assert await c.get("/movie/550", language="es-MX", region=None) == {"id": 550}
    assert seen["auth"] == "Bearer secret-token"
    assert "language=es-MX" in seen["url"] and "region" not in seen["url"]
    await c.aclose()


async def test_retries_after_429_respecting_retry_after():
    calls = iter([httpx.Response(429, headers={"Retry-After": "3"}), httpx.Response(200, json={"ok": True})])
    c, waits = client(lambda req: next(calls))
    assert await c.get("/movie/550") == {"ok": True}
    assert waits == [3.0]
    await c.aclose()


async def test_gives_up_after_max_attempts_without_leaking_token():
    c, waits = client(lambda req: httpx.Response(503), attempts=3)
    with pytest.raises(TmdbError) as e:
        await c.get("/movie/550")
    assert "secret-token" not in str(e.value)
    assert waits == [1, 2]
    await c.aclose()


async def test_client_errors_are_not_retried():
    c, waits = client(lambda req: httpx.Response(404))
    with pytest.raises(TmdbError):
        await c.get("/movie/0")
    assert waits == []
    await c.aclose()


async def test_network_error_is_retried():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("boom")
        return httpx.Response(200, json={"ok": True})

    c, waits = client(handler)
    assert await c.get("/configuration") == {"ok": True}
    assert waits == [1]
    await c.aclose()
