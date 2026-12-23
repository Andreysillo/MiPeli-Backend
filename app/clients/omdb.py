import re
from datetime import timedelta

import httpx

from app.cache import get_or_fetch
from app.resilience import CircuitBreaker, CircuitOpen

BASE_URL = "https://www.omdbapi.com/"
OMDB_TTL = timedelta(days=14)
IMDB_ID = re.compile(r"tt\d{7,10}")  # con otro formato OMDb responde JSON roto


class OmdbError(Exception):
    """OMDb falló (caído, clave mala o cuota agotada: los dos últimos dan 401). La clave nunca va en el mensaje."""


class OmdbClient:
    """Adapter de OMDb: solo la nota de IMDb. Sin reintentos: el plan gratis da 1000 consultas al día
    y de las caídas se encarga el Circuit Breaker. OMDb solo acepta la clave en la URL: no registrar URLs."""

    def __init__(
        self, key: str, *, transport: httpx.AsyncBaseTransport | None = None, breaker: CircuitBreaker | None = None
    ):
        self._key = key
        self._breaker = breaker or CircuitBreaker("omdb")
        self._http = httpx.AsyncClient(base_url=BASE_URL, timeout=5.0, transport=transport)

    async def rating(self, imdb_id: str) -> float | None:
        """La nota de IMDb, o None si OMDb no la tiene ("N/A", id desconocido o mal formado)."""
        if not IMDB_ID.fullmatch(imdb_id or ""):
            return None
        return await self._breaker.call(self._fetch, imdb_id)  # con el fusible abierto lanza CircuitOpen

    async def _fetch(self, imdb_id: str) -> float | None:
        try:
            r = await self._http.get("", params={"i": imdb_id, "apikey": self._key})
        except httpx.TransportError as e:
            raise OmdbError(f"OMDb no responde ({type(e).__name__})") from None
        if r.is_error:
            raise OmdbError(f"OMDb respondió {r.status_code}")
        try:
            return float(r.json().get("imdbRating", ""))
        except (TypeError, ValueError):  # "N/A", Response False o JSON roto: la película sigue, sin nota
            return None

    async def aclose(self) -> None:
        await self._http.aclose()


async def imdb_rating(omdb, cache, imdb_id: str) -> float | None:
    """La nota con caché de 14 días (también se guarda el "no tiene", para no volver a preguntar a diario).
    Si OMDb falla o el fusible está abierto devuelve None sin guardarlo: la recomendación sigue sin la nota."""

    async def fetch():
        return await omdb.rating(imdb_id)

    try:
        return await get_or_fetch(cache, f"omdb:{imdb_id}", OMDB_TTL, fetch)
    except (OmdbError, CircuitOpen):
        return None
