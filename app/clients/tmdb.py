import asyncio
from collections.abc import Awaitable, Callable

import httpx

BASE_URL = "https://api.themoviedb.org/3"
RETRYABLE = {429, 500, 502, 503, 504}


class TmdbError(Exception):
    """TMDB no respondió bien tras los reintentos (el token nunca va en el mensaje)."""


class TmdbClient:
    """Adapter de TMDB: la app pide `get(path, **params)`; aquí quedan la URL, el token y los reintentos."""

    def __init__(
        self,
        token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        attempts: int = 3,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=8.0,
            transport=transport,
        )
        self._attempts = attempts
        self._sleep = sleep  # inyectable: las pruebas no esperan de verdad

    async def get(self, path: str, **params) -> dict:
        for attempt in range(1, self._attempts + 1):
            try:
                r = await self._http.get(path, params={k: v for k, v in params.items() if v is not None})
            except httpx.TransportError as e:
                if attempt == self._attempts:
                    raise TmdbError(f"TMDB no responde ({type(e).__name__}) en {path}") from None
                await self._sleep(2 ** (attempt - 1))
                continue
            if r.status_code not in RETRYABLE:
                if r.is_error:
                    raise TmdbError(f"TMDB respondió {r.status_code} en {path}")
                return r.json()
            if attempt == self._attempts:
                raise TmdbError(f"TMDB respondió {r.status_code} en {path} tras {attempt} intentos")
            # 429: TMDB dice cuánto esperar; si no, espera creciente (1 s, 2 s…)
            wait = float(r.headers.get("Retry-After", 2 ** (attempt - 1)))
            await self._sleep(min(wait, 10.0))
        raise AssertionError("inalcanzable")

    async def aclose(self) -> None:
        await self._http.aclose()
