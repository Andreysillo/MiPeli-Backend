"""Configuración del recomendador, espejo de `src/survey.ts` del frontend. Si cambia allá, cambia aquí."""

# Géneros con el nombre que usa el frontend y su id en TMDB. Se trabaja con ids porque los nombres
# cambian con el idioma (TMDB en español llama "Suspense" a Thriller).
GENRES: dict[str, int] = {
    "Acción": 28, "Aventura": 12, "Animación": 16, "Comedia": 35, "Crimen": 80, "Documental": 99,
    "Drama": 18, "Familia": 10751, "Fantasía": 14, "Historia": 36, "Terror": 27, "Música": 10402,
    "Misterio": 9648, "Romance": 10749, "Ciencia ficción": 878, "Thriller": 53, "Bélica": 10752,
    "Western": 37,
}
GENRE_NAMES: dict[int, str] = {v: k for k, v in GENRES.items()}

# Cada ánimo sube estos géneros (moods en survey.ts)
MOOD_GENRES: dict[str, list[str]] = {
    "laugh": ["Comedia"],
    "tension": ["Thriller", "Misterio", "Crimen"],
    "feel": ["Drama", "Romance"],
    "mind": ["Ciencia ficción", "Misterio", "Fantasía"],
    "epic": ["Acción", "Aventura", "Fantasía"],
    "scare": ["Terror"],
    "cozy": ["Animación", "Familia", "Comedia", "Aventura"],
    "real": ["Drama"],  # "algo profundo": dramas que pesan; la clave sigue siendo "real" por las encuestas guardadas
}

# Ánimos que piden más nota en discover que el piso general: "algo profundo" busca los dramas aclamados, no cualquiera
MOOD_MIN_RATING: dict[str, float] = {"real": 7.3}

# Géneros que un ánimo saca de las candidatas, salvo que otro ánimo elegido los pida: "algo profundo" es Aftersun,
# The Father o Schindler, no El Padrino, Caracortada ni El club de la pelea
MOOD_BANS: dict[str, list[str]] = {
    "real": ["Acción", "Crimen", "Thriller", "Ciencia ficción", "Aventura"],
    "feel": ["Terror", "Acción"],  # "emocionarme" son historias de amor: ni Sangre asesina (acción) ni terror
}

# Lo que nunca se recomienda: MiPeli recomienda películas, no documentales
NEVER_GENRES: list[str] = ["Documental"]
# Keywords de TMDB que el frontend recibe como `tags`: navideñas y de superhéroes son nicho y bajan si no las pidió
TAGS: dict[int, str] = {207317: "christmas", 9715: "superhero"}
SUPERHERO_KEYWORD = 9715

# Ánimos cuyo filtro es más estricto que sus géneros: para "acurrucarme" no basta una aventura cualquiera,
# tiene que ser animación o familiar (o romance, si se ve en pareja); "emocionarme" busca romance (los dramas que pesan
# son de "algo profundo"). Los demás géneros del ánimo solo suben el puntaje.
MOOD_REQUIRED: dict[str, list[str]] = {"cozy": ["Animación", "Familia"], "feel": ["Romance"]}
MOOD_REQUIRED_BY_COMPANY: dict[tuple[str, str], list[str]] = {("cozy", "couple"): ["Romance"]}

# Lo que suma y lo que excluye cada compañía (companyRules en survey.ts)
COMPANY_RULES: dict[str, dict[str, list[str]]] = {
    "solo": {"boost": [], "ban": []},
    "couple": {"boost": ["Romance", "Comedia"], "ban": []},
    "friends": {"boost": ["Comedia", "Acción", "Aventura", "Terror"], "ban": []},
    "family": {"boost": ["Animación", "Familia", "Aventura", "Comedia"], "ban": ["Terror", "Thriller", "Crimen"]},
}

AVOID_OPTIONS: list[str] = [
    "Terror", "Romance", "Animación", "Ciencia ficción", "Acción", "Comedia", "Drama", "Thriller",
    "Crimen", "Misterio", "Aventura", "Fantasía", "Familia", "Música", "Western", "Bélica", "Historia",
]

# Nombre de proveedor en TMDB (en minúsculas y sin espacios sobrantes) → nombre de plataforma en el frontend.
# Solo suscripción: "Apple TV Store" (alquiler) y los canales de Amazon quedan fuera a propósito.
PLATFORM_ALIASES: dict[str, str] = {
    "netflix": "Netflix",
    "amazon prime video": "Prime Video",
    "disney plus": "Disney+",
    "hbo max": "HBO Max", "max": "HBO Max",
    "apple tv": "Apple TV", "apple tv plus": "Apple TV", "apple tv+": "Apple TV",
    "paramount plus": "Paramount+", "paramount+": "Paramount+",
    "mubi": "Mubi",
    "crunchyroll": "Crunchyroll",
    "vix": "ViX",
    "claro video": "Claro video",  # hoy TMDB no lo lista en CR; queda por si aparece
    "pluto tv": "Pluto TV",
}
REGION = "CR"

# Duelos y sugerencias de la encuesta (duels y suggestions en survey.ts), como ids de TMDB
DUELS: list[tuple[int, int]] = [
    (807, 194),  # Seven / Amélie
    (27205, 115),  # Inception / The Big Lebowski
    (496243, 129),  # Parasite / Spirited Away
    (949, 76),  # Heat / Before Sunrise
]
SUGGESTIONS: list[int] = [
    496243, 27205, 157336, 354912,  # Parasite, Inception, Interstellar, Coco
    419430, 313369, 244786, 129,  # Get Out, La La Land, Whiplash, Spirited Away
    670, 545611, 120467, 807,  # Oldboy, Everything Everywhere All at Once, The Grand Budapest Hotel, Seven
]
