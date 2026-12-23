from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.catalog import DUELS, SUGGESTIONS
from app.clients.tmdb import TmdbClient
from app.deps import get_cache, get_tmdb
from app.ratelimit import RateLimit
from app.schemas import Candidate, Lang, SearchResult
from app.services.movies import get_candidates, search_movies

router = APIRouter(tags=["catalog"])

# Pública como /recommend. Más holgado porque se busca mientras se escribe (el frontend debe esperar ~300 ms)
search_limit = RateLimit(limit=60, window=60)
survey_limit = RateLimit(limit=30, window=60)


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
async def duels(tmdb: Tmdb, cache: Cache, lang: Lang = "es"):
    """Los cuatro duelos de la encuesta. Si una película no se pudo traer, se omite su duelo."""
    movies = await get_candidates(tmdb, cache, [i for pair in DUELS for i in pair], lang)
    return [(movies[a], movies[b]) for a, b in DUELS if a in movies and b in movies]


@router.get("/survey/suggestions", response_model=list[Candidate], dependencies=[Depends(survey_limit)])
async def suggestions(tmdb: Tmdb, cache: Cache, lang: Lang = "es"):
    """Películas para tocar si no se les ocurre una favorita."""
    movies = await get_candidates(tmdb, cache, SUGGESTIONS, lang)
    return [movies[i] for i in SUGGESTIONS if i in movies]
