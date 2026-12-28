import random
import re

from app.catalog import DUELS, SUPERHERO_KEYWORD
from app.schemas import Answers, Candidate, Company, Lang, Mood
from app.services.filters import discover_params
from app.services.movies import get_candidates
from app.services.sources import from_discover

# Los duelos de la encuesta salen del ánimo, la compañía y lo que se pidió evitar: se eligen entre películas
# muy conocidas de cada ánimo (el duelo es para elegir, no para descubrir) y cambian en cada encuesta.
DUEL_COUNT = 4
DUEL_MIN_VOTES = 3000
DUEL_MIN_RATING = 7.0


def saga(title: str) -> str:
    """La saga por el título: "Spider-Man: Sin camino a casa", "El Padrino II" y "Toy Story 4" son de la de su primera.
    ponytail: heurística por título; si se cuelan sagas con otros nombres, usar belongs_to_collection de TMDB"""
    base = title.split(":")[0].strip()
    return re.sub(r"(\s+(\d+|[IVX]+))+$", "", base).lower()


def saga_of(movie: Candidate) -> str:
    """La colección de TMDB si la tiene; si no, la saga por el título."""
    return f"c{movie.collection}" if movie.collection else saga(movie.title)


def pair_up(pool: list[tuple[int, set[int]]], count: int, rng: random.Random) -> list[tuple[int, int]]:
    """Empareja al azar, cada una con la que menos géneros comparte: elegir entre dos parecidas no dice nada."""
    pool = pool[:]
    rng.shuffle(pool)
    pairs = []
    while len(pool) >= 2 and len(pairs) < count:
        first, genres = pool.pop()
        j = min(range(len(pool)), key=lambda i: len(genres & pool[i][1]) / (len(genres | pool[i][1]) or 1))
        pairs.append((first, pool.pop(j)[0]))
    return pairs


async def build_duels(
    tmdb, cache, moods: list[Mood], company: Company, avoid: list[str], lang: Lang, rng: random.Random | None = None
) -> list[tuple[Candidate, Candidate]]:
    """Hasta DUEL_COUNT duelos repartidos entre los ánimos, sin repetir saga. Sin ánimo, o si no alcanza nada, los fijos
    de catalog.DUELS. Si una película no se pudo traer, se omite su duelo."""
    rng = rng or random.Random()
    plans: list[tuple[int, list[tuple[int, int]]]] = []  # por ánimo: cuántos duelos le tocan y de qué pares salen
    taken: set[int] = set()
    for i, mood in enumerate(moods):
        share = DUEL_COUNT // len(moods) + (i < DUEL_COUNT % len(moods))
        answers = Answers(
            moods=[mood],
            company=company,
            avoid=avoid,
            duelPicks=[],
            liked=[],
            boosted=[],
            disliked=[],
            seen=[],
            numMovies=1,
        )
        # sin superhéroes: en un duelo de ciencia ficción cerebral, Spider-Man no dice nada del gusto
        params = discover_params(answers, [], {}) | {
            "vote_count.gte": DUEL_MIN_VOTES,
            "without_keywords": SUPERHERO_KEYWORD,
        }
        params["vote_average.gte"] = max(params["vote_average.gte"], DUEL_MIN_RATING)
        found = await from_discover(tmdb, cache, params)
        pool = [(mid, set(d["genres"])) for mid, d in found.items() if mid not in taken]
        got = pair_up(pool, share * 2, rng)  # el doble, por si hay que saltar alguno de una saga repetida
        taken |= {mid for pair in got for mid in pair}
        plans.append((share, got))
    if not any(got for _, got in plans):
        plans = [(DUEL_COUNT, DUELS)]
    movies = await get_candidates(tmdb, cache, [mid for _, got in plans for pair in got for mid in pair], lang)
    duels, sagas = [], set()
    for share, got in plans:
        mine = 0
        for a, b in got:
            if mine == share:
                break
            if a not in movies or b not in movies:
                continue
            keys = {saga_of(movies[a]), saga_of(movies[b])}
            if len(keys) < 2 or keys & sagas:
                continue
            sagas |= keys
            duels.append((movies[a], movies[b]))
            mine += 1
    return duels
