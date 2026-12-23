from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.ratelimit import RateLimit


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
