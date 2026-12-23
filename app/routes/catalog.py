from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.clients.tmdb import TmdbClient
from app.deps import get_cache, get_tmdb
from app.ratelimit import RateLimit
from app.schemas import Lang, SearchResult
from app.services.movies import search_movies

router = APIRouter(tags=["catalog"])

# Pública como /recommend. Más holgado porque se busca mientras se escribe (el frontend debe esperar ~300 ms)
search_limit = RateLimit(limit=60, window=60)


@router.get("/search", response_model=list[SearchResult], dependencies=[Depends(search_limit)])
async def search(
    tmdb: Annotated[TmdbClient, Depends(get_tmdb)],
    cache: Annotated[object, Depends(get_cache)],
    q: Annotated[str, Query(max_length=100)] = "",
    lang: Lang = "es",
):
    """Hasta 8 películas para elegir en la encuesta (id de TMDB, título, año y póster)."""
    return await search_movies(tmdb, cache, q, lang)
