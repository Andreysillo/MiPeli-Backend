import logging
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

log = logging.getLogger(__name__)
T = TypeVar("T")


class CircuitOpen(Exception):
    """El fusible está abierto: no se llama al servicio hasta que pase la espera."""


class CircuitBreaker:
    """Cerrado: las llamadas pasan. Tras `failures` fallos seguidos se abre y las rechaza durante `cooldown` s.
    Después queda semiabierto: deja pasar un solo intento de prueba; si sale bien se cierra, si falla se reabre.
    El reloj es inyectable para probarlo sin esperar."""

    def __init__(
        self, name: str, failures: int = 3, cooldown: float = 300, clock: Callable[[], float] = time.monotonic
    ):
        self.name, self._max, self._cooldown, self._clock = name, failures, cooldown, clock
        self._failures = 0
        self._opened_at: float | None = None

    @property
    def state(self) -> str:
        if self._opened_at is None:
            return "closed"
        return "open" if self._clock() - self._opened_at < self._cooldown else "half-open"

    async def call(self, fn: Callable[..., Awaitable[T]], *args) -> T:
        state = self.state
        if state == "open":
            raise CircuitOpen(self.name)
        if state == "half-open":
            self._opened_at = self._clock()  # este es el intento de prueba; los que lleguen mientras tanto esperan
        try:
            result = await fn(*args)
        except Exception:
            self._failures += 1
            if self._failures >= self._max:
                if state != "half-open":
                    log.warning("Circuito %s abierto tras %d fallos seguidos", self.name, self._failures)
                self._opened_at = self._clock()
            raise
        self._failures, self._opened_at = 0, None
        return result
