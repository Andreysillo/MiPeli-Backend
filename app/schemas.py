from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

Mood = Literal["laugh", "tension", "feel", "mind", "epic", "scare", "cozy", "real"]
Company = Literal["solo", "couple", "friends", "family"]
Short = Annotated[str, StringConstraints(max_length=120)]  # un título (hoy) o un id de TMDB (después)
TitleList = Annotated[list[Short], Field(max_length=100)]

MAX_NAME = 50


class Answers(BaseModel):
    """Las respuestas con que se hizo una encuesta (las plataformas son preferencia de hoy y no se guardan)."""

    moods: Annotated[list[Mood], Field(max_length=2)]
    maxRuntime: Annotated[int, Field(ge=1, le=600)] | None = None
    company: Company
    avoid: Annotated[list[Annotated[str, StringConstraints(max_length=40)]], Field(max_length=30)]
    duelPicks: TitleList
    liked: TitleList
    boosted: TitleList
    disliked: TitleList
    seen: TitleList
    numMovies: Annotated[int, Field(ge=1, le=10)]


Lang = Literal["es", "en"]


class Candidate(BaseModel):
    """Una película candidata, con la forma de `Movie` del frontend. El puntaje lo calcula el frontend."""

    id: int  # id de TMDB
    title: str
    year: int | None = None
    director: str | None = None
    cast: list[str] = []
    genres: list[str] = []  # nombres del frontend (catalog.GENRES)
    runtime: int | None = None
    country: str | None = None  # código ISO del primer país de producción
    overview: str = ""  # en el idioma pedido
    poster: str | None = None  # URL completa en image.tmdb.org
    imdbId: str | None = None
    collection: int | None = None  # id de la colección (saga) en TMDB: El Padrino I, II y III comparten la misma
    votes: int | None = None  # votos en TMDB: cuán conocida es
    tags: list[str] = []  # keywords de TMDB que importan (catalog.TAGS): "christmas", "superhero"
    imdb: float | None = None  # nota de IMDb (OMDb), si se pudo obtener
    platforms: list[str] = []  # nombres del frontend de las plataformas de streaming en CR
    viaAnchors: list[int] = []  # ids de las anclas que la recomendaron


class RecommendRequest(BaseModel):
    """Lo que manda el frontend para recomendar: las respuestas (con ids de TMDB), las plataformas que tiene hoy
    (vacío = "Recomiéndame donde sea") y el idioma de la interfaz."""

    answers: Answers
    ownedPlatforms: Annotated[list[Annotated[str, StringConstraints(max_length=40)]], Field(max_length=20)] = []
    lang: Lang = "es"


class SearchResult(BaseModel):
    """Un resultado de búsqueda, liviano: lo justo para elegir la película en la encuesta."""

    id: int
    title: str
    year: int | None = None
    poster: str | None = None


class Survey(BaseModel):
    id: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    at: int  # ms desde epoch, como Date.now() del frontend
    name: Annotated[str, StringConstraints(max_length=MAX_NAME)] | None = None
    titles: TitleList  # foto de lo recomendado (títulos hoy; ids de TMDB después)
    answers: Answers


class Rename(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_NAME)]  # vacío = quitar el nombre


class Feedback(BaseModel):
    """Si las recomendaciones sirvieron, con lo justo para mejorarlas. El id lo crea el frontend, uno por encuesta."""

    id: UUID
    useful: bool
    movies: Annotated[list[Annotated[int, Field(ge=1, le=2**31 - 1)]], Field(min_length=1, max_length=10)]
    moods: Annotated[list[Mood], Field(max_length=2)]
    company: Company
