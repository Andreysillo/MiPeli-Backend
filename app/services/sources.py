import hashlib
import json
from datetime import date, timedelta

from app.cache import get_or_fetch
from app.services.filters import MIN_RATING, MIN_VOTES, MIN_VOTES_RECENT, RECENT_DAYS

# Fuentes de candidatas. Cada una devuelve {id: {"genres": [...], "via": [...]}}: ids de TMDB con sus géneros
# (para descartar lo prohibido sin pedir el detalle) y las anclas que la recomendaron. Son funciones separadas
# para poder sumar otras después (Strategy) sin reescribir la fachada.
SOURCE_TTL = timedelta(hours=12)
CREDITS_TTL = timedelta(days=30)  # quién dirigió una película no cambia
MAX_ANCHORS = 5
MAX_BY_DIRECTOR = 8  # las más votadas de cada director: las conocidas primero
# Discover se pide de dos formas: lo más popular trae lo conocido y la mejor nota, lo bueno que no es tendencia
DISCOVER_SORTS = ("popularity.desc", "vote_average.desc")


def _item(m: dict) -> dict:
    return {"genres": m.get("genre_ids", []), "via": []}


def _good(m: dict) -> bool:
    """El piso de calidad: sin él, una favorita poco votada trae películas de 2 votos o nota 4. A los estrenos de los
    últimos dos años se les piden MIN_VOTES_RECENT votos."""
    recent = (m.get("release_date") or "") >= (date.today() - timedelta(days=RECENT_DAYS)).isoformat()
    votes = MIN_VOTES_RECENT if recent else MIN_VOTES
    return m.get("vote_count", 0) >= votes and m.get("vote_average", 0) >= MIN_RATING


async def from_anchors(tmdb, cache, anchor_ids: list[int]) -> dict[int, dict]:
    """TMDB /recommendations de cada ancla (máx. 5), sin las que no pasan el piso de calidad.
    Si dos anclas recomiendan la misma, suma las dos en `via`."""
    out: dict[int, dict] = {}
    for anchor in list(dict.fromkeys(anchor_ids))[:MAX_ANCHORS]:

        async def fetch(anchor=anchor):
            data = await tmdb.get(f"/movie/{anchor}/recommendations")
            return [{"id": m["id"], "genre_ids": m.get("genre_ids", [])} for m in data.get("results", []) if _good(m)]

        # v3: desde que a los estrenos se les piden más votos (las listas guardadas antes venían sin ese filtro)
        for m in await get_or_fetch(cache, f"tmdb:recs:v3:{anchor}", SOURCE_TTL, fetch):
            if m["id"] in anchor_ids:
                continue  # no se recomienda un ancla a sí misma ni a otra ya elegida
            out.setdefault(m["id"], _item(m))["via"].append(anchor)
    return out


async def _directors(tmdb, cache, movie_id: int) -> list[int]:
    async def fetch():
        data = await tmdb.get(f"/movie/{movie_id}/credits")
        return [c["id"] for c in data.get("crew", []) if c.get("job") == "Director"]

    return await get_or_fetch(cache, f"tmdb:directors:{movie_id}", CREDITS_TTL, fetch)


async def _directed(tmdb, cache, person_id: int) -> list[dict]:
    async def fetch():
        data = await tmdb.get(f"/person/{person_id}/movie_credits")
        films = [m for m in data.get("crew", []) if m.get("job") == "Director" and _good(m)]
        films.sort(key=lambda m: -m.get("vote_count", 0))
        return [{"id": m["id"], "genre_ids": m.get("genre_ids", [])} for m in films[:MAX_BY_DIRECTOR]]

    return await get_or_fetch(cache, f"tmdb:directed:v2:{person_id}", SOURCE_TTL, fetch)


async def from_directors(tmdb, cache, favorite_ids: list[int], skip: list[int]) -> dict[int, dict]:
    """Las películas más votadas (y que pasan el piso) de los directores de las favoritas; `via` es la favorita.
    `skip`: las anclas, que no se recomiendan."""
    out: dict[int, dict] = {}
    for fav in list(dict.fromkeys(favorite_ids))[:MAX_ANCHORS]:
        for person in await _directors(tmdb, cache, fav):
            for m in await _directed(tmdb, cache, person):
                if m["id"] not in skip:
                    via = out.setdefault(m["id"], _item(m))["via"]
                    if fav not in via:
                        via.append(fav)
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
            return [{"id": m["id"], "genre_ids": m.get("genre_ids", [])} for m in data.get("results", []) if _good(m)]

        pages.append(await get_or_fetch(cache, f"tmdb:discover:v2:{_key(query)}", SOURCE_TTL, fetch))
    out: dict[int, dict] = {}
    for pair in zip(*pages, strict=False):
        for m in pair:
            out.setdefault(m["id"], _item(m))
    for page in pages:  # lo que sobra de la página más larga
        for m in page:
            out.setdefault(m["id"], _item(m))
    return out
