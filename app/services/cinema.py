from datetime import date, timedelta

from app.cache import get_or_fetch
from app.catalog import CINEMA, REGION

CINEMA_TTL = timedelta(hours=12)
WINDOW = timedelta(days=45)  # cuánto se considera "en cartelera" después del estreno
THEATRICAL = {2, 3}  # tipos de estreno de TMDB: 2 = limitado, 3 = en cines


def in_theaters(releases: list[dict], today: date | None = None) -> bool:
    """Si alguno de los estrenos en CR ({type, date}) es en cines y cae en los últimos 45 días.
    Cuenta también los reestrenos: basta con que una de las fechas esté en la ventana."""
    today = today or date.today()
    start = (today - WINDOW).isoformat()
    return any(r.get("type") in THEATRICAL and start <= r.get("date", "") <= today.isoformat() for r in releases)


def with_cinema(platforms: list[str], showing: bool) -> list[str]:
    """Pone "Cine" de primero si está en cartelera."""
    return [CINEMA, *(p for p in platforms if p != CINEMA)] if showing else platforms


async def now_showing(tmdb, cache, today: date | None = None) -> dict[int, dict]:
    """La cartelera de CR como fuente de candidatas, con la misma forma que las de sources.py. Caché de 12 h."""
    today = today or date.today()

    async def fetch():
        data = await tmdb.get(
            "/discover/movie", region=REGION, with_release_type="2|3", sort_by="popularity.desc",
            **{"release_date.gte": (today - WINDOW).isoformat(), "release_date.lte": today.isoformat()},
        )
        return [{"id": m["id"], "genre_ids": m.get("genre_ids", [])} for m in data.get("results", [])]

    movies = await get_or_fetch(cache, f"tmdb:cinema:{REGION}", CINEMA_TTL, fetch)
    return {m["id"]: {"genres": m["genre_ids"], "via": []} for m in movies}
