# MiPeli-Backend

API for [MiPeli](https://github.com/Andreysillo/MiPeli-Frontend): FastAPI on Render, MongoDB Atlas, with TMDB and OMDb behind a cache with soft expiry. The backend returns candidate movies with all their data; scoring, reasons and flags stay in the frontend (`src/recommend.ts`). The full contract is in the frontend repo, `docs/recomendacion.md`.

## Run locally

Needs Python 3.12, the version in `.python-version` (CI and Render read it from there).

```bash
python -m venv .venv
.venv/Scripts/activate        # Windows; on Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # fill in the values below (never commit .env)
uvicorn app.main:app --reload
```

| Variable | What it is | Without it |
|---|---|---|
| `MONGODB_URI` | Atlas connection string | Starts without a database: `/surveys` is unavailable and the cache lives in memory |
| `MONGODB_DB` | Database name (`mipeli`) | |
| `FIREBASE_PROJECT_ID` | Firebase project used to verify ID tokens | `/surveys` can't verify tokens |
| `CORS_ORIGINS` | Allowed origins, comma separated | Only `http://localhost:8000` |
| `TMDB_TOKEN` | TMDB API Read Access Token | `/recommend`, `/search`, `/survey/*` and `/movies` answer 503 |
| `OMDB_KEY` | OMDb key, for the IMDb rating | Candidates come without `imdb` |

## Endpoints

| Endpoint | Access | Limit per IP |
|---|---|---|
| `GET /health` | Public. Never touches the database (it is Render's health check) | |
| `GET /health/db` | Public. Pings MongoDB, 503 if it fails. For an external monitor | |
| `POST /recommend` | Public, so guests also get recommendations | 10 per minute |
| `GET /search?q=&lang=` (hate slurs return nothing) | Public | 60 per minute (debounce ~300 ms in the frontend) |
| `GET /survey/duels?lang=&moods=&company=&avoid=&seed=` (`moods` and `avoid` repeat), `GET /survey/suggestions?lang=&seed=` | Public | 30 per minute |
| `GET /movies?ids=&lang=&watch=` | Public. With `watch=true`, also today's platforms in Costa Rica and the IMDb rating (to reopen a saved survey) | 30 per minute, up to 50 TMDB ids per call (10 with `watch=true`) |
| `POST /feedback` | Public and anonymous: "were the recommendations useful?" | 10 per minute |
| `GET`, `POST`, `DELETE /surveys` (all of the account's, before deleting it), `PATCH`, `DELETE /surveys/{id}` | `Authorization: Bearer <Firebase ID token>` | |

Over the limit the API answers 429 with `Retry-After`. The client IP comes from `CF-Connecting-IP` (Render sits behind Cloudflare), so a forged `X-Forwarded-For` doesn't bypass it. The limit lives in memory: it resets on each deploy or sleep and only holds while there is a single instance.

`POST /recommend` receives `{ answers, ownedPlatforms, lang }`. `answers` uses TMDB ids as strings in `liked`, `duelPicks`, `boosted`, `seen` and `disliked`; an empty `ownedPlatforms` means "anywhere". It returns up to 60 `Candidate` (about 30 with typical filters):

```json
{
  "id": 496243, "title": "Parásitos", "year": 2019, "director": "Bong Joon Ho",
  "cast": ["Song Kang-ho", "..."], "genres": ["Thriller", "Comedia", "Drama"],
  "runtime": 133, "country": "KR", "overview": "...",
  "poster": "https://image.tmdb.org/t/p/w500/...", "imdbId": "tt6751668", "imdb": 8.5,
  "platforms": ["Prime Video"], "viaAnchors": [27205]
}
```

`title`, `overview` and the director separator ("A y B" / "A and B") follow `lang`; `genres` always uses the frontend's Spanish names (`app/catalog.py`), which the frontend translates. `platforms` uses the frontend names of the streaming platforms in Costa Rica. `imdb` is `null` when OMDb has no rating or is down.

`POST /feedback` receives `{ id, useful, movies, moods, company }`: a UUID made by the frontend (sending it again replaces the rating), yes or no, and the TMDB ids that were recommended. It stores no account and no IP. To see how each mood is doing, in Atlas or `mongosh`:

```js
db.feedback.aggregate([{ $unwind: "$moods" }, { $group: { _id: "$moods", votes: { $sum: 1 }, useful: { $avg: { $cond: ["$useful", 1, 0] } } } }])
```

## Cache

Everything from TMDB and OMDb goes through `get_or_fetch` (`app/cache.py`) into one `cache` collection. Expiry is soft: stale data is fetched again, and if the API fails the old copy is served. A 90-day TTL index only removes abandoned entries.

| Data | Key | Expires after |
|---|---|---|
| Movie details (credits, release dates, es/en translations) | `tmdb:movie:v2:{id}` | 30 days |
| IMDb rating | `omdb:{imdb_id}` | 14 days |
| Streaming platforms in CR | `tmdb:watch:{id}` | 12 h |
| CR provider list | `tmdb:providers:CR` | 12 h |
| Recommendations per anchor, discover pages | `tmdb:recs:{id}`, `tmdb:discover:{params}` | 12 h |
| Search results | `tmdb:search:{lang}:{query}` | 12 h |

OMDb sits behind a circuit breaker: after 3 failures in a row it stops calling for 5 minutes and candidates come without a rating. Its key travels in the URL, so URLs are never logged.

## Quality

```bash
ruff check .
pytest
```

The Mongo tests run only with `TEST_MONGODB_URI` (for example a local Docker `mongo:7`); CI sets it with a MongoDB service.

## Layout

```
app/main.py          FastAPI, CORS, lifespan that opens/closes Mongo, TMDB and OMDb; /health and /health/db
app/config.py        settings from environment variables
app/deps.py          dependencies (clients, cache, repository, current user) that tests override
app/cache.py         get_or_fetch with soft expiry and stale-if-error; MemoryCache when there is no database
app/catalog.py       configuration: moods, company rules, genres, platform aliases, fallback duels, suggestions and search terms to hide
app/services/duels.py  survey duels from the answers so far: well-known movies of each mood, least-alike pairs, one per saga
app/clients/         TMDB (retries on 429/5xx) and OMDb adapters
app/resilience.py    circuit breaker (OMDb only)
app/ratelimit.py     sliding-window limit per IP
app/services/        filters, sources, movies and the build_candidates facade
app/routes/          recommend, catalog (search and survey), feedback and surveys
tests/               unit tests with fake clients; no network
render.yaml          Render Blueprint (free plan, health check)
```
