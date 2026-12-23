from typing import Annotated

from fastapi import APIRouter, Depends

from app.clients.omdb import OmdbClient
from app.clients.tmdb import TmdbClient
from app.deps import get_cache, get_omdb, get_tmdb
from app.ratelimit import RateLimit
from app.schemas import Candidate, RecommendRequest
from app.services.recommend import build_candidates

router = APIRouter(tags=["recommend"])

# Pública (los invitados también reciben recomendaciones); solo la protege el límite por IP
recommend_limit = RateLimit(limit=10, window=60)


@router.post("/recommend", response_model=list[Candidate], dependencies=[Depends(recommend_limit)])
async def recommend(
    body: RecommendRequest,
    tmdb: Annotated[TmdbClient, Depends(get_tmdb)],
    omdb: Annotated[OmdbClient | None, Depends(get_omdb)],
    cache: Annotated[object, Depends(get_cache)],
):
    """Entre 30 y 60 candidatas con todos sus datos; el frontend calcula el puntaje y elige."""
    return await build_candidates(tmdb, omdb, cache, body.answers, body.ownedPlatforms, body.lang)
