import asyncio
from itertools import zip_longest

from app.catalog import GENRES, MOOD_GENRES
from app.clients.omdb import imdb_rating
from app.clients.tmdb import TmdbError
from app.schemas import Answers, Candidate, Lang
from app.services.filters import MIN_RUNTIME, banned_genres, discover_params
from app.services.movies import get_movie, get_platforms
from app.services.reference import region_providers
from app.services.sources import from_anchors, from_directors, from_discover

# Facade de la recomendación: una sola llamada arma las candidatas; el puntaje lo calcula el frontend.
MAX_DETAILS = 60  # cuántas candidatas se completan con detalle (cada una son hasta 3 llamadas la primera vez)
CONCURRENCY = 8  # llamadas a la vez, para no golpear a TMDB
# Las ganadoras de los duelos solo completan hasta tantas anclas para TMDB /recommendations: las favoritas dicen más
# (elegir El lobo de Wall Street en un duelo de comedia traía La La Land); sin favoritas, los duelos son la señal
MIN_REC_ANCHORS = 3
ANIMATION = str(GENRES["Animación"])


def tmdb_ids(*lists: list[str]) -> list[int]:
    """Los ids de TMDB de las listas de la encuesta, sin repetir y en orden (lo que no es número se ignora)."""
    return list(dict.fromkeys(int(v) for values in lists for v in values if v.isdigit()))


def merge(*sources: dict[int, dict]) -> dict[int, dict]:
    """Intercala las fuentes (una de cada una) para que ninguna llene sola el cupo; une las anclas de cada id."""
    out: dict[int, dict] = {}
    for row in zip_longest(*(list(s.items()) for s in sources)):
        for item in row:
            if item:
                mid, data = item
                got = out.setdefault(mid, {"genres": data["genres"], "via": []})
                got["via"] += [a for a in data["via"] if a not in got["via"]]
    return out


def shortlist(pool: dict[int, dict], excluded: set[int], banned: set[int]) -> list[tuple[int, list[int]]]:
    """Quita lo visto, lo descartado y lo elegido, y lo que tenga un género prohibido (las recomendaciones
    de las anclas no pasan por el filtro de discover). Devuelve las primeras MAX_DETAILS con sus anclas."""
    keep = [(mid, d["via"]) for mid, d in pool.items() if mid not in excluded and not banned & set(d["genres"])]
    return keep[:MAX_DETAILS]


def platform_filter(owned: list[str], providers: dict[str, list[int]]) -> set[str] | None:
    """Las plataformas que se pueden comprobar entre las elegidas, o None si no hay que filtrar
    ("Recomiéndame donde sea", o solo plataformas que TMDB no lista en CR)."""
    checkable = {p for p in owned if p in providers}
    return checkable or None


async def build_candidates(
    tmdb, omdb, cache, answers: Answers, owned_platforms: list[str], lang: Lang
) -> list[Candidate]:
    favorites = tmdb_ids(answers.liked, answers.boosted)
    anchors = tmdb_ids(answers.liked, answers.boosted, answers.duelPicks)  # las favoritas primero
    rec_anchors = anchors[: max(len(favorites), MIN_REC_ANCHORS)]
    excluded = {*anchors, *tmdb_ids(answers.seen, answers.disliked)}
    banned = {GENRES[n] for n in banned_genres(answers) if n in GENRES}
    providers = await region_providers(tmdb, cache)

    recs = await from_anchors(tmdb, cache, rec_anchors)
    # primero las que recomiendan más anclas a la vez
    sources = [dict(sorted(recs.items(), key=lambda kv: -len(kv[1]["via"])))]
    sources.append(await from_directors(tmdb, cache, tmdb_ids(answers.liked), anchors))
    params = discover_params(answers, owned_platforms, providers)
    sources.append(await from_discover(tmdb, cache, params))
    # Con animación entre los géneros pedidos ("acurrucarme"), discover sale casi todo animado: una tanda aparte sin
    # animación trae Mi pobre angelito o Paddington (el frontend deja como mucho 6 animadas si alguna favorita no lo es)
    if ANIMATION in params.get("with_genres", "").split("|"):
        without = ",".join(filter(None, [params.get("without_genres"), ANIMATION]))
        sources.append(await from_discover(tmdb, cache, {**params, "without_genres": without}))
    # Un susto y otro ánimo: además del terror en general, el que también es de lo otro (con "reír", Shaun of the Dead)
    if "scare" in answers.moods:
        for genre in (g for m in answers.moods if m != "scare" for g in MOOD_GENRES[m]):
            if GENRES[genre] not in banned:
                both = f"{GENRES['Terror']},{GENRES[genre]}"
                sources.append(await from_discover(tmdb, cache, {**params, "with_genres": both}))
    picks = shortlist(merge(*sources), excluded, banned)

    allowed = platform_filter(owned_platforms, providers)
    gate = asyncio.Semaphore(CONCURRENCY)

    async def complete(mid: int, via: list[int]) -> Candidate | None:
        async with gate:
            try:
                platforms = await get_platforms(tmdb, cache, mid)
                if allowed and not allowed & set(platforms):
                    return None  # no está en sus plataformas: ni se pide el detalle
                got = await get_movie(tmdb, cache, mid, lang)
            except TmdbError:
                return None  # si falla una película, el resto sigue
            movie = Candidate(**{**got, "platforms": platforms, "viaAnchors": via})
            if movie.runtime and movie.runtime < MIN_RUNTIME:
                return None  # cortos y especiales que llegan por las anclas o los directores
            if answers.maxRuntime and movie.runtime and movie.runtime > answers.maxRuntime:
                return None
            if omdb and movie.imdbId:
                movie.imdb = await imdb_rating(omdb, cache, movie.imdbId)
            return movie

    done = await asyncio.gather(*(complete(mid, via) for mid, via in picks))
    return [m for m in done if m]
