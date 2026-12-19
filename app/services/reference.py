from datetime import timedelta

from app.cache import get_or_fetch
from app.catalog import PLATFORM_ALIASES, REGION

PROVIDERS_TTL = timedelta(hours=12)


def platform_name(provider_name: str) -> str | None:
    """Nombre de plataforma del frontend para un proveedor de TMDB, o None si no es una de las nuestras."""
    return PLATFORM_ALIASES.get(" ".join(provider_name.split()).lower())


async def region_providers(tmdb, cache) -> dict[str, list[int]]:
    """Plataforma del frontend → ids de proveedor de TMDB en CR (para `with_watch_providers`). Caché de 12 h."""

    async def fetch():
        data = await tmdb.get("/watch/providers/movie", watch_region=REGION)
        out: dict[str, list[int]] = {}
        for p in data.get("results", []):
            name = platform_name(p.get("provider_name", ""))
            if name:
                out.setdefault(name, []).append(p["provider_id"])
        return out

    return await get_or_fetch(cache, f"tmdb:providers:{REGION}", PROVIDERS_TTL, fetch)
