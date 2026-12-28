import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo import AsyncMongoClient

from app.cache import ensure_indexes
from app.clients.omdb import OmdbClient
from app.clients.tmdb import TmdbClient
from app.config import settings
from app.repositories.mongo import MongoSurveyRepository
from app.routes import catalog, feedback, recommend, surveys


@asynccontextmanager
async def lifespan(app: FastAPI):
    client = None
    if settings.mongodb_uri:
        client = AsyncMongoClient(settings.mongodb_uri, tz_aware=True)
        app.state.db = client[settings.mongodb_db]
        await ensure_indexes(app.state.db["cache"])
        await MongoSurveyRepository(app.state.db["surveys"]).ensure_indexes()
    # Sin TMDB_TOKEN la API arranca igual (sirve /health y /surveys); las rutas de TMDB responden 503
    app.state.tmdb = TmdbClient(settings.tmdb_token) if settings.tmdb_token else None
    app.state.omdb = OmdbClient(settings.omdb_key) if settings.omdb_key else None
    yield
    if app.state.omdb:
        await app.state.omdb.aclose()
    if app.state.tmdb:
        await app.state.tmdb.aclose()
    if client:
        await client.close()


app = FastAPI(title="MiPeli API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Retry-After"],  # sin esto el navegador no lo deja leer y no se sabe cuánto esperar
)


# No toca la base: Render lo llama seguido y, si fallara por Mongo, reiniciaría la API sin motivo
@app.get("/health")
async def health():
    return {"status": "ok"}


DB_PING_TIMEOUT = 2.0


# Para un monitor externo (UptimeRobot): comprueba Mongo y, de paso, mantiene activo el cluster gratis de Atlas,
# que se pausa tras 30 días sin conexiones
@app.get("/health/db")
async def health_db():
    db = getattr(app.state, "db", None)
    if db is None:
        return {"status": "ok", "db": "not configured"}
    try:
        await asyncio.wait_for(db.command("ping"), DB_PING_TIMEOUT)
    except Exception:
        return JSONResponse({"status": "error", "db": "down"}, status_code=503)
    return {"status": "ok", "db": "ok"}


app.include_router(surveys.router)
app.include_router(recommend.router)
app.include_router(catalog.router)
app.include_router(feedback.router)
