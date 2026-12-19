from app.catalog import AVOID_OPTIONS, COMPANY_RULES, GENRE_NAMES, GENRES, MOOD_GENRES
from app.services.reference import platform_name, region_providers

# Lo que devuelve TMDB para CR (recortado), con sus rarezas reales: "VIX " con espacio y la tienda de Apple
SAMPLE = {"results": [
    {"provider_id": 8, "provider_name": "Netflix"},
    {"provider_id": 119, "provider_name": "Amazon Prime Video"},
    {"provider_id": 337, "provider_name": "Disney Plus"},
    {"provider_id": 1899, "provider_name": "HBO Max"},
    {"provider_id": 350, "provider_name": "Apple TV"},
    {"provider_id": 2, "provider_name": "Apple TV Store"},
    {"provider_id": 457, "provider_name": "VIX "},
    {"provider_id": 1866, "provider_name": "ViX Premium Amazon Channel"},
]}


class FakeTmdb:
    def __init__(self):
        self.calls = 0

    async def get(self, path, **params):
        self.calls += 1
        assert path == "/watch/providers/movie" and params == {"watch_region": "CR"}
        return SAMPLE


def test_every_configured_genre_exists():
    names = {g for gs in MOOD_GENRES.values() for g in gs}
    names |= {g for r in COMPANY_RULES.values() for g in r["boost"] + r["ban"]}
    names |= set(AVOID_OPTIONS)
    assert names <= set(GENRES)
    assert GENRE_NAMES[53] == "Thriller"


def test_platform_name_normalizes_and_skips_unknowns():
    assert platform_name("VIX ") == "ViX"
    assert platform_name("Disney Plus") == "Disney+"
    assert platform_name("Apple TV Store") is None
    assert platform_name("ViX Premium Amazon Channel") is None


async def test_region_providers_maps_and_caches(cache):
    tmdb = FakeTmdb()
    got = await region_providers(tmdb, cache)
    assert got == {
        "Netflix": [8], "Prime Video": [119], "Disney+": [337], "HBO Max": [1899], "Apple TV": [350], "ViX": [457],
    }
    await region_providers(tmdb, cache)  # la segunda sale de la caché
    assert tmdb.calls == 1
