from app.catalog import (
    COMPANY_RULES,
    GENRES,
    MOOD_BANS,
    MOOD_GENRES,
    MOOD_MIN_RATING,
    MOOD_REQUIRED,
    MOOD_REQUIRED_BY_COMPANY,
    NEVER_GENRES,
    REGION,
)
from app.schemas import Answers

# Piso de calidad para discover: sin él salen películas con dos votos
MIN_VOTES = 300
MIN_RATING = 6.3
# Los estrenos juntan votos rápido y con notas infladas (Sangre asesina: 331 votos y 8,5): de los últimos dos años
# se piden más. El filtro va en sources._good, porque discover no admite un piso por fecha
MIN_VOTES_RECENT = 1500
RECENT_DAYS = 730
# Ni cortos ni especiales: Paperman dura 7 minutos y el especial de Bo Burnham, 60
MIN_RUNTIME = 70
# En familia, clasificación de EE. UU. hasta PG-13: por género no se nota que Deadpool no es para niños.
# Desde G, porque TMDB cuenta "sin clasificar" como menos que G y por ahí entra Ninfomanía
FAMILY_RATING = {"certification_country": "US", "certification.gte": "G", "certification.lte": "PG-13"}
WATCH_TYPES = "flatrate|free|ads"  # igual que movies.WATCH_KINDS: suscripción o gratis


def _ids(names) -> list[int]:
    return sorted({GENRES[n] for n in names if n in GENRES})


def mood_filter_genres(mood: str, company: str) -> list[str]:
    """Los géneros que un ánimo exige en la búsqueda: los suyos o, si es estricto, solo los obligatorios."""
    required = MOOD_REQUIRED.get(mood)
    if required is None:
        return MOOD_GENRES[mood]
    return [*required, *MOOD_REQUIRED_BY_COMPANY.get((mood, company), [])]


def mood_bans(moods: list[str]) -> list[str]:
    """Los géneros que los ánimos elegidos sacan (MOOD_BANS), menos los que otro de esos ánimos pide."""
    wanted = {g for m in moods for g in MOOD_GENRES[m]}
    return [g for m in moods for g in MOOD_BANS.get(m, []) if g not in wanted]


def settle(answers: Answers) -> Answers:
    """El ánimo manda (settle en survey.ts): lo que pide no se evita, aunque haya quedado guardado de otra vez, y con
    "un buen susto" no cuenta con quién se ve."""
    wanted = {g for m in answers.moods for g in MOOD_GENRES[m]}
    company = "solo" if "scare" in answers.moods else answers.company
    return answers.model_copy(update={"company": company, "avoid": [g for g in answers.avoid if g not in wanted]})


def banned_genres(answers: Answers) -> list[str]:
    """Lo que no puede salir: lo evitado, lo que prohíbe la compañía, lo que sacan los ánimos y los documentales."""
    answers = settle(answers)
    return [*answers.avoid, *COMPANY_RULES[answers.company]["ban"], *mood_bans(answers.moods), *NEVER_GENRES]


def discover_params(answers: Answers, owned_platforms: list[str], providers: dict[str, list[int]]) -> dict:
    """Parámetros de TMDB /discover/movie a partir de la encuesta. Función pura.

    - El ánimo pide géneros (OR); "acurrucarme" exige animación o familia (o romance en pareja), y "algo profundo"
      sube el piso de nota.
    - Lo que se pidió evitar y lo que prohíbe la compañía se excluye (con "un buen susto", la compañía no cuenta).
    - Las plataformas filtran solo si alguna tiene datos en TMDB: elegir solo plataformas que TMDB no lista
      en CR (Claro video, o el "Cine" que mandaba la app antes) no debe dejar la búsqueda vacía.
    """
    answers = settle(answers)
    banned = _ids(banned_genres(answers))
    # Un susto se pide solo: con "Terror o Comedia", lo popular son comedias. El otro ánimo ordena en el frontend
    asked = ["scare"] if "scare" in answers.moods else answers.moods
    mood_genres = _ids(n for m in asked for n in mood_filter_genres(m, answers.company))
    wanted = [g for g in mood_genres if g not in banned]
    params: dict = {
        "sort_by": "popularity.desc",
        "include_adult": "false",
        "vote_count.gte": MIN_VOTES,
        "vote_average.gte": max([MIN_RATING, *(MOOD_MIN_RATING.get(m, 0) for m in answers.moods)]),
    }
    if wanted:
        params["with_genres"] = "|".join(map(str, wanted))
    if banned:
        params["without_genres"] = ",".join(map(str, banned))
    if answers.company == "family":
        params |= FAMILY_RATING
    params["with_runtime.gte"] = MIN_RUNTIME
    if answers.maxRuntime:
        params["with_runtime.lte"] = answers.maxRuntime
    provider_ids = sorted({i for p in owned_platforms for i in providers.get(p, [])})
    if provider_ids:
        params |= {
            "watch_region": REGION,
            "with_watch_providers": "|".join(map(str, provider_ids)),
            "with_watch_monetization_types": WATCH_TYPES,
        }
    return params
