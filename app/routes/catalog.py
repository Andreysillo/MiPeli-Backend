import random
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.catalog import GENRES, SUGGESTIONS
from app.clients.omdb import OmdbClient
from app.clients.tmdb import TmdbClient
from app.deps import get_cache, get_omdb, get_tmdb
from app.ratelimit import RateLimit
from app.schemas import Candidate, Company, Lang, Mood, SearchResult
from app.services.duels import build_duels
from app.services.movies import get_candidates, search_movies, with_watch

router = APIRouter(tags=["catalog"])

# Pública como /recommend. Más holgado porque se busca mientras se escribe (el frontend debe esperar ~300 ms)
search_limit = RateLimit(limit=60, window=60)
survey_limit = RateLimit(limit=30, window=60)
movies_limit = RateLimit(limit=30, window=60)
MAX_IDS = 50  # por llamada: el perfil pide en tandas las películas de sus encuestas guardadas
MAX_WATCH = 10  # con watch=true: una encuesta guardada (hasta 10 películas)


@router.get("/search", response_model=list[SearchResult], dependencies=[Depends(search_limit)])
async def search(
    tmdb: Annotated[TmdbClient, Depends(get_tmdb)],
    cache: Annotated[object, Depends(get_cache)],
    q: Annotated[str, Query(max_length=100)] = "",
    lang: Lang = "es",
):
    """Hasta 8 películas para elegir en la encuesta (id de TMDB, título, año y póster)."""
    return await search_movies(tmdb, cache, q, lang)


Tmdb = Annotated[TmdbClient, Depends(get_tmdb)]
Cache = Annotated[object, Depends(get_cache)]


@router.get("/survey/duels", response_model=list[tuple[Candidate, Candidate]], dependencies=[Depends(survey_limit)])
async def duels(
    tmdb: Tmdb,
    cache: Cache,
    lang: Lang = "es",
    moods: Annotated[list[Mood] | None, Query(max_length=2)] = None,
    company: Company = "solo",
    avoid: Annotated[list[str] | None, Query()] = None,
    seed: Annotated[str | None, Query(max_length=40)] = None,
):
    """Los duelos de la encuesta según lo ya contestado: `moods` y `avoid` se repiten (?moods=feel&moods=laugh).
    Lo que no es un género del catálogo en `avoid` se ignora. Con la misma `seed` salen los mismos duelos:
    la encuesta manda la suya y así no cambian a mitad de camino al recargar ni al cambiar de idioma."""
    known = [g for g in avoid or [] if g in GENRES]
    return await build_duels(tmdb, cache, moods or [], company, known, lang, random.Random(seed))


@router.get("/survey/suggestions", response_model=list[Candidate], dependencies=[Depends(survey_limit)])
async def suggestions(
    tmdb: Tmdb, cache: Cache, lang: Lang = "es", seed: Annotated[str | None, Query(max_length=40)] = None
):
    """Películas para tocar si no se les ocurre una favorita: una de cada grupo de SUGGESTIONS, en orden al azar.
    Con la misma `seed` salen las mismas (la encuesta manda la suya: no cambian al recargar ni al cambiar de idioma)."""
    rng = random.Random(seed)
    ids = [rng.choice(group) for group in SUGGESTIONS]
    rng.shuffle(ids)
    movies = await get_candidates(tmdb, cache, ids, lang)
    return [movies[i] for i in ids if i in movies]


def parse_ids(raw: str, most: int = MAX_IDS) -> list[int]:
    """"1,2,3" → [1, 2, 3], sin repetir y en orden. Algo que no sea un id, o más de `most`, es un 422."""
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if len(parts) > most or not all(p.isdigit() for p in parts):
        raise HTTPException(422, f"ids: hasta {most} ids de TMDB separados por coma")
    return list(dict.fromkeys(int(p) for p in parts))


@router.get("/movies", response_model=list[Candidate], dependencies=[Depends(movies_limit)])
async def movies(
    tmdb: Tmdb,
    cache: Cache,
    omdb: Annotated[OmdbClient | None, Depends(get_omdb)],
    ids: Annotated[str, Query(max_length=600)] = "",
    lang: Lang = "es",
    watch: bool = False,
):
    """Películas por id de TMDB, en el orden pedido: las miniaturas del perfil y las elegidas de una encuesta guardada.
    Con watch=true (hasta MAX_WATCH), también dónde verlas hoy en CR y la nota: lo recomendado en esa encuesta.
    Las que TMDB no encuentra se omiten."""
    wanted = parse_ids(ids, MAX_WATCH if watch else MAX_IDS)
    found = await get_candidates(tmdb, cache, wanted, lang)
    if watch:
        found = await with_watch(tmdb, omdb, cache, found)
    return [found[i] for i in wanted if i in found]
