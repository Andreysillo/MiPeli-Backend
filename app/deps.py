from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth import Verifier, firebase_verifier
from app.cache import MemoryCache
from app.clients.omdb import OmdbClient
from app.clients.tmdb import TmdbClient
from app.config import settings
from app.repositories.memory import MemorySurveyRepository
from app.repositories.mongo import MongoSurveyRepository
from app.repositories.surveys import SurveyRepository

bearer = HTTPBearer(auto_error=False)


@lru_cache
def get_verifier() -> Verifier:
    return firebase_verifier(settings.firebase_project_id)


async def current_user(
    cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    verify: Annotated[Verifier, Depends(get_verifier)],
) -> str:
    """El uid del token verificado (nunca de lo que diga el cliente). 401 si falta, es inválido o venció."""
    if cred is None:
        raise HTTPException(401, "Falta el token", headers={"WWW-Authenticate": "Bearer"})
    try:
        return await run_in_threadpool(verify, cred.credentials)
    except Exception:
        raise HTTPException(401, "Token inválido o vencido", headers={"WWW-Authenticate": "Bearer"}) from None


@lru_cache
def _memory_repo() -> MemorySurveyRepository:
    return MemorySurveyRepository()


def get_surveys(request: Request) -> SurveyRepository:
    """Mongo cuando hay base configurada; sin MONGODB_URI (desarrollo local) queda en memoria."""
    db = getattr(request.app.state, "db", None)
    # ponytail: en memoria se pierde al reiniciar; solo para desarrollo sin base
    return MongoSurveyRepository(db["surveys"]) if db is not None else _memory_repo()


def get_tmdb(request: Request) -> TmdbClient:
    """El cliente de TMDB que abrió el lifespan (uno para toda la app)."""
    tmdb = getattr(request.app.state, "tmdb", None)
    if tmdb is None:
        raise HTTPException(503, "TMDB no está configurado")
    return tmdb


def get_omdb(request: Request) -> OmdbClient | None:
    """El cliente de OMDb, o None sin OMDB_KEY: la nota de IMDb es opcional y se recomienda igual sin ella."""
    return getattr(request.app.state, "omdb", None)


@lru_cache
def _memory_cache() -> MemoryCache:
    return MemoryCache()


def get_cache(request: Request):
    """La colección "cache" de Mongo, o una en memoria si no hay base (desarrollo local)."""
    db = getattr(request.app.state, "db", None)
    return db["cache"] if db is not None else _memory_cache()


@lru_cache
def _memory_feedback() -> MemoryCache:
    return MemoryCache()


def get_feedback(request: Request):
    """La colección "feedback" de Mongo, o una en memoria si no hay base (desarrollo local)."""
    db = getattr(request.app.state, "db", None)
    return db["feedback"] if db is not None else _memory_feedback()
