import pytest

from app.resilience import CircuitBreaker, CircuitOpen


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class Service:
    def __init__(self):
        self.calls, self.fail = 0, True

    async def __call__(self):
        self.calls += 1
        if self.fail:
            raise RuntimeError("caído")
        return "ok"


async def trip(breaker, service, times=3):
    for _ in range(times):
        with pytest.raises(RuntimeError):
            await breaker.call(service)


async def test_opens_after_three_failures_in_a_row_and_stops_calling():
    clock, service = Clock(), Service()
    breaker = CircuitBreaker("x", clock=clock)
    await trip(breaker, service)
    assert breaker.state == "open"
    with pytest.raises(CircuitOpen):
        await breaker.call(service)
    assert service.calls == 3


async def test_a_success_resets_the_count():
    service = Service()
    breaker = CircuitBreaker("x", clock=Clock())
    await trip(breaker, service, 2)
    service.fail = False
    assert await breaker.call(service) == "ok"
    service.fail = True
    await trip(breaker, service, 2)
    assert breaker.state == "closed"


async def test_after_the_cooldown_one_trial_closes_it():
    clock, service = Clock(), Service()
    breaker = CircuitBreaker("x", clock=clock)
    await trip(breaker, service)
    clock.now = 299
    assert breaker.state == "open"
    clock.now = 300
    assert breaker.state == "half-open"
    service.fail = False
    assert await breaker.call(service) == "ok"
    assert breaker.state == "closed"


async def test_a_failed_trial_reopens_it_for_another_cooldown():
    clock, service = Clock(), Service()
    breaker = CircuitBreaker("x", clock=clock)
    await trip(breaker, service)
    clock.now = 300
    await trip(breaker, service, 1)
    assert breaker.state == "open"
    clock.now = 599
    with pytest.raises(CircuitOpen):
        await breaker.call(service)
    assert service.calls == 4


async def test_only_one_trial_passes_while_half_open():
    clock = Clock()
    breaker = CircuitBreaker("x", clock=clock)
    await trip(breaker, Service())
    clock.now = 300
    seen = []

    async def slow():
        with pytest.raises(CircuitOpen):  # mientras la prueba sigue en curso, otra llamada no pasa
            await breaker.call(Service())
        seen.append("rechazada")
        return "ok"

    assert await breaker.call(slow) == "ok"
    assert seen == ["rechazada"] and breaker.state == "closed"
