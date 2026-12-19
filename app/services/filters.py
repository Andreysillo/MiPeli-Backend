from app.catalog import CINEMA, COMPANY_RULES, GENRES, MOOD_GENRES, REGION
from app.schemas import Answers

# Piso de calidad para discover: sin él salen películas con dos votos
MIN_VOTES = 300
MIN_RATING = 6.3
WATCH_TYPES = "flatrate|free|ads"  # igual que movies.WATCH_KINDS: suscripción o gratis


def _ids(names) -> list[int]:
    return sorted({GENRES[n] for n in names if n in GENRES})


def discover_params(answers: Answers, owned_platforms: list[str], providers: dict[str, list[int]]) -> dict:
    """Parámetros de TMDB /discover/movie a partir de la encuesta. Función pura.

    - El ánimo sube géneros (OR); lo que se pidió evitar y lo que prohíbe la compañía se excluye.
    - Las plataformas filtran solo si alguna tiene datos en TMDB: "Cine" se calcula aparte, y elegir solo
      plataformas que TMDB no lista en CR (Claro video) no debe dejar la búsqueda vacía.
    """
    banned = _ids([*answers.avoid, *COMPANY_RULES[answers.company]["ban"]])
    wanted = [g for g in _ids(n for m in answers.moods for n in MOOD_GENRES[m]) if g not in banned]
    params: dict = {
        "sort_by": "popularity.desc",
        "include_adult": "false",
        "vote_count.gte": MIN_VOTES,
        "vote_average.gte": MIN_RATING,
    }
    if wanted:
        params["with_genres"] = "|".join(map(str, wanted))
    if banned:
        params["without_genres"] = ",".join(map(str, banned))
    if answers.maxRuntime:
        params["with_runtime.lte"] = answers.maxRuntime
    provider_ids = sorted({i for p in owned_platforms if p != CINEMA for i in providers.get(p, [])})
    if provider_ids:
        params |= {
            "watch_region": REGION,
            "with_watch_providers": "|".join(map(str, provider_ids)),
            "with_watch_monetization_types": WATCH_TYPES,
        }
    return params
