import asyncio
import re
import unicodedata
from datetime import timedelta

from app.cache import get_or_fetch
from app.catalog import BLOCKED_ANYWHERE, BLOCKED_TERMS, GENRE_NAMES, REGION, TAGS
from app.clients.omdb import imdb_rating
from app.clients.tmdb import TmdbError
from app.schemas import Candidate, Lang
from app.services.reference import platform_name

MOVIE_TTL = timedelta(days=30)
WATCH_TTL = timedelta(hours=12)
SEARCH_TTL = timedelta(hours=12)
MAX_RESULTS = 8
TMDB_LANG = {"es": "es-MX", "en": "en-US"}
POSTER_BASE = "https://image.tmdb.org/t/p/w500"
# Para cada idioma de la interfaz, las traducciones de TMDB en orden de preferencia (país); None = cualquiera
TRANSLATIONS: dict[str, list[str | None]] = {"es": ["MX", "ES", None], "en": ["US", "GB", None]}
MAX_CAST = 5
AND = {"es": "y", "en": "and"}
# Versión de lo que se guarda por película: se sube cuando cambia su forma, para no servir copias viejas
MOVIE_KEY = "tmdb:movie:v5:{}"  # v5: con la colección, los votos y las etiquetas
WATCH_KINDS = ("flatrate", "free", "ads")
APPEND = "credits,translations,keywords"  # suscripción o gratis; alquiler y compra no cuentan


def localized(raw: dict, lang: Lang) -> tuple[str, str]:
    """Título y sinopsis en el idioma pedido, tomados de las traducciones de TMDB (si faltan, los de la respuesta)."""
    found = [t for t in raw.get("translations", {}).get("translations", []) if t.get("iso_639_1") == lang]
    for country in TRANSLATIONS[lang]:
        for t in found:
            data = t.get("data", {})
            if (country is None or t.get("iso_3166_1") == country) and (data.get("title") or data.get("overview")):
                return data.get("title") or raw.get("title") or "", data.get("overview") or raw.get("overview") or ""
    return raw.get("title") or raw.get("original_title") or "", raw.get("overview") or ""


def join_names(names: list[str], lang: Lang) -> str | None:
    """"A", "A y B", "A, B y C" (o con "and" en inglés)."""
    names = list(dict.fromkeys(names))
    if len(names) < 2:
        return names[0] if names else None
    return f"{', '.join(names[:-1])} {AND[lang]} {names[-1]}"


def to_candidate(raw: dict, lang: Lang) -> Candidate:
    """Convierte el detalle de TMDB (en inglés, con credits y translations) en una Candidate. Función pura.
    El detalle se pide en inglés porque en español TMDB da el reparto con su nombre original (p. ej. en coreano)."""
    crew = raw.get("credits", {}).get("crew", [])
    countries = raw.get("production_countries") or []
    date = raw.get("release_date") or ""
    poster = raw.get("poster_path")
    title, overview = localized(raw, lang)
    return Candidate(
        id=raw["id"],
        title=title,
        year=int(date[:4]) if date[:4].isdigit() else None,
        director=join_names([c["name"] for c in crew if c.get("job") == "Director"], lang),
        cast=[c["name"] for c in raw.get("credits", {}).get("cast", [])[:MAX_CAST]],
        genres=[GENRE_NAMES[g["id"]] for g in raw.get("genres", []) if g["id"] in GENRE_NAMES],
        runtime=raw.get("runtime") or None,
        country=countries[0]["iso_3166_1"] if countries else None,
        overview=overview,
        poster=f"{POSTER_BASE}{poster}" if poster else None,
        imdbId=raw.get("imdb_id") or None,
        collection=(raw.get("belongs_to_collection") or {}).get("id"),
        votes=raw.get("vote_count") or None,
        tags=[TAGS[k["id"]] for k in raw.get("keywords", {}).get("keywords", []) if k.get("id") in TAGS],
    )


def watch_platforms(raw: dict) -> list[str]:
    """Plataformas del frontend donde se puede ver en CR (sin repetir, en el orden de TMDB)."""
    cr = raw.get("results", {}).get(REGION, {})
    names = [platform_name(p.get("provider_name", "")) for kind in WATCH_KINDS for p in cr.get(kind, [])]
    return list(dict.fromkeys(n for n in names if n))


async def get_movie(tmdb, cache, movie_id: int, lang: Lang) -> dict:
    """La película normalizada en el idioma pedido.
    Una sola llamada a TMDB sirve para los dos idiomas; la caché (30 días) guarda solo lo que se usa."""

    async def fetch():
        raw = await tmdb.get(f"/movie/{movie_id}", language="en-US", append_to_response=APPEND)
        return {lg: to_candidate(raw, lg).model_dump() for lg in TRANSLATIONS}

    doc = await get_or_fetch(cache, MOVIE_KEY.format(movie_id), MOVIE_TTL, fetch)
    return doc[lang]


async def get_platforms(tmdb, cache, movie_id: int) -> list[str]:
    """Dónde se puede ver hoy en CR. Caché de 12 h (cambia más seguido que los datos de la película)."""

    async def fetch():
        return watch_platforms(await tmdb.get(f"/movie/{movie_id}/watch/providers"))

    return await get_or_fetch(cache, f"tmdb:watch:{movie_id}", WATCH_TTL, fetch)


def normalize_query(q: str) -> str:
    return " ".join(q.split()).lower()


LEET = str.maketrans("013457@$", "oieastas")
BLOCKED = re.compile(rf"{'|'.join(BLOCKED_ANYWHERE)}|\b(?:{'|'.join(BLOCKED_TERMS)})[sz]?\b")


def is_blocked(text: str) -> bool:
    """Si lleva un término de BLOCKED_*, también con tildes, mayúsculas, guiones o números por letras."""
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch))
    return bool(BLOCKED.search(" ".join(re.findall(r"[a-z]+", plain.translate(LEET)))))


async def _search(tmdb, cache, q: str, lang: Lang) -> list[dict]:
    async def fetch():
        data = await tmdb.get("/search/movie", query=q, language=TMDB_LANG[lang], include_adult="false")
        return [
            {
                "id": m["id"],
                "title": m.get("title") or m.get("original_title") or "",
                "original": m.get("original_title") or "",
                "year": int(m["release_date"][:4]) if (m.get("release_date") or "")[:4].isdigit() else None,
                "poster": f"{POSTER_BASE}{m['poster_path']}" if m.get("poster_path") else None,
                "votes": m.get("vote_count", 0),
            }
            for m in data.get("results", [])
        ]

    return await get_or_fetch(cache, f"tmdb:search:{lang}:{q}", SEARCH_TTL, fetch)


async def search_movies(tmdb, cache, q: str, lang: Lang) -> list[dict]:
    """Busca en los dos idiomas (en español TMDB no encuentra "parasite", que es como muchos la conocen),
    junta por id con el título en el idioma pedido y ordena por votos: la relevancia de TMDB pone primero
    películas casi desconocidas. Caché de 12 h por idioma y búsqueda. Con insultos de odio (BLOCKED_TERMS) no
    busca, y omite las películas que los llevan en cualquiera de sus títulos."""
    q = normalize_query(q)
    if not q or is_blocked(q):
        return []
    other: Lang = "en" if lang == "es" else "es"
    found: dict[int, dict] = {}
    hidden: set[int] = set()
    for results in (await _search(tmdb, cache, q, lang), await _search(tmdb, cache, q, other)):
        for m in results:
            found.setdefault(m["id"], m)  # gana el título del idioma pedido
            # .get: lo que ya estaba en caché antes de guardar el título original
            if is_blocked(f"{m['title']} / {m.get('original', '')}"):
                hidden.add(m["id"])
    return sorted((m for m in found.values() if m["id"] not in hidden), key=lambda m: -m["votes"])[:MAX_RESULTS]


async def get_candidates(tmdb, cache, ids: list[int], lang: Lang) -> dict[int, Candidate]:
    """Varias películas a la vez (solo datos, sin plataformas ni nota). Las que fallan en TMDB se omiten."""

    async def one(mid: int) -> Candidate | None:
        try:
            return Candidate(**await get_movie(tmdb, cache, mid, lang))
        except TmdbError:
            return None

    found = await asyncio.gather(*(one(mid) for mid in dict.fromkeys(ids)))
    return {m.id: m for m in found if m}


async def with_watch(tmdb, omdb, cache, movies: dict[int, Candidate]) -> dict[int, Candidate]:
    """Les suma dónde verlas hoy en CR y la nota de IMDb (para reabrir una encuesta guardada).
    Si TMDB falla con una, se omite: sin plataformas diría que no está en streaming."""

    async def one(m: Candidate) -> Candidate | None:
        try:
            m.platforms = await get_platforms(tmdb, cache, m.id)
        except TmdbError:
            return None
        if omdb and m.imdbId:
            m.imdb = await imdb_rating(omdb, cache, m.imdbId)
        return m

    done = await asyncio.gather(*(one(m) for m in movies.values()))
    return {m.id: m for m in done if m}
