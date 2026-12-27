import hashlib
import json
from datetime import timedelta

from app.cache import get_or_fetch
from app.services.filters import MIN_RATING, MIN_VOTES

# Fuentes de candidatas. Cada una devuelve {id: {"genres": [...], "via": [...]}}: ids de TMDB con sus géneros
# (para descartar lo prohibido sin pedir el detalle) y las anclas que la recomendaron. Son funciones separadas
# para poder sumar otras después (Strategy) sin reescribir la fachada.
SOURCE_TTL = timedelta(hours=12)
MAX_ANCHORS = 5
# Discover se pide de dos formas: lo más popular trae lo conocido y la mejor nota, lo bueno que no es tendencia
DISCOVER_SORTS = ("popularity.desc", "vote_average.desc")


def _item(m: dict) -> dict:
    return {"genres": m.get("genre_ids", []), "via": []}


def _good(m: dict) -> bool:
    """El mismo piso de calidad que discover: sin él, una favorita poco votada trae películas de 2 votos o nota 4."""
    return m.get("vote_count", 0) >= MIN_VOTES and m.get("vote_average", 0) >= MIN_RATING


async def from_anchors(tmdb, cache, anchor_ids: list[int]) -> dict[int, dict]:
    """TMDB /recommendations de cada ancla (máx. 5), sin las que no pasan el piso de calidad.
    Si dos anclas recomiendan la misma, suma las dos en `via`."""
    out: dict[int, dict] = {}
    for anchor in list(dict.fromkeys(anchor_ids))[:MAX_ANCHORS]:

        async def fetch(anchor=anchor):
            data = await tmdb.get(f"/movie/{anchor}/recommendations")
            return [{"id": m["id"], "genre_ids": m.get("genre_ids", [])} for m in data.get("results", []) if _good(m)]

        # v2: desde que se filtra por calidad (las listas guardadas antes venían sin filtrar)
        for m in await get_or_fetch(cache, f"tmdb:recs:v2:{anchor}", SOURCE_TTL, fetch):
            if m["id"] in anchor_ids:
                continue  # no se recomienda un ancla a sí misma ni a otra ya elegida
            out.setdefault(m["id"], _item(m))["via"].append(anchor)
    return out


def _key(params: dict) -> str:
    return hashlib.sha1(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]


async def from_discover(tmdb, cache, params: dict) -> dict[int, dict]:
    """TMDB /discover con los filtros de la encuesta, una página por cada orden, intercaladas y sin repetir."""
    pages = []
    for sort in DISCOVER_SORTS:
        query = {**params, "sort_by": sort}

        async def fetch(query=query):
            data = await tmdb.get("/discover/movie", **query)
            return [{"id": m["id"], "genre_ids": m.get("genre_ids", [])} for m in data.get("results", [])]

        pages.append(await get_or_fetch(cache, f"tmdb:discover:{_key(query)}", SOURCE_TTL, fetch))
    out: dict[int, dict] = {}
    for pair in zip(*pages, strict=False):
        for m in pair:
            out.setdefault(m["id"], _item(m))
    for page in pages:  # lo que sobra de la página más larga
        for m in page:
            out.setdefault(m["id"], _item(m))
    return out
