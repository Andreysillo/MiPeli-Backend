import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request

MAX_TRACKED = 10_000  # IPs guardadas antes de limpiar las que ya no tienen peticiones recientes


def client_ip(request: Request) -> str:
    """La IP del cliente. Render está detrás de un proxy: la real es el primer valor de X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")


class RateLimit:
    """Límite por IP con ventana deslizante: como máximo `limit` peticiones cada `window` segundos. Si se pasa,
    responde 429 con Retry-After. Se usa como dependencia: `Depends(RateLimit(10, 60))`."""

    # ponytail: vive en la memoria de cada instancia (se reinicia con el deploy y no se comparte entre
    # instancias) y X-Forwarded-For lo puede falsear el cliente. Protege la cuota de TMDB y OMDb de abusos
    # casuales, no de un ataque; si hace falta más, Redis o el rate limiting del proxy.

    def __init__(self, limit: int, window: float, clock: Callable[[], float] = time.monotonic):
        self.limit, self.window, self._clock = limit, window, clock
        self._hits: dict[str, deque[float]] = {}

    def __call__(self, request: Request) -> None:
        now = self._clock()
        if len(self._hits) > MAX_TRACKED:
            self._hits = {ip: q for ip, q in self._hits.items() if q and q[-1] > now - self.window}
        hits = self._hits.setdefault(client_ip(request), deque())
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if len(hits) >= self.limit:
            retry = int(hits[0] + self.window - now) + 1
            raise HTTPException(
                429, "Demasiadas peticiones, intenta en un momento", headers={"Retry-After": str(retry)}
            )
        hits.append(now)
