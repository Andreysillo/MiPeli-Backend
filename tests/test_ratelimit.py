from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.ratelimit import RateLimit, client_ip


def req(ip):
    return SimpleNamespace(headers={"x-forwarded-for": ip}, client=None)


def test_sliding_window_frees_slots_as_time_passes():
    now = [0.0]
    limit = RateLimit(2, 60, clock=lambda: now[0])
    limit(req("1.1.1.1"))
    now[0] = 30
    limit(req("1.1.1.1"))
    with pytest.raises(HTTPException) as e:
        limit(req("1.1.1.1"))
    assert e.value.status_code == 429 and e.value.headers["Retry-After"] == "31"
    now[0] = 60  # la primera ya salió de la ventana
    limit(req("1.1.1.1"))


def test_cloudflare_ip_wins_over_a_spoofed_forwarded_for():
    headers = {"cf-connecting-ip": "9.9.9.9", "x-forwarded-for": "1.2.3.4, 9.9.9.9"}
    spoofed = SimpleNamespace(headers=headers, client=None)
    assert client_ip(spoofed) == "9.9.9.9"
    assert client_ip(req("1.2.3.4, 10.0.0.1")) == "1.2.3.4"  # local, sin Cloudflare
    assert client_ip(SimpleNamespace(headers={}, client=SimpleNamespace(host="127.0.0.1"))) == "127.0.0.1"
