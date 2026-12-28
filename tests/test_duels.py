import random

from app.catalog import DUELS, GENRES
from app.services.duels import DUEL_COUNT, DUEL_MIN_VOTES, build_duels, pair_up, saga

DRAMA, COMEDY, ACTION, CRIME = (GENRES[g] for g in ("Drama", "Comedia", "Acción", "Crimen"))


class FakeTmdb:
    """Discover devuelve `pool` (ids desde 1000 si es otro ánimo) y guarda los parámetros; el detalle, lo mínimo."""

    def __init__(self, pool, titles=None, collections=None):
        self.pool, self.titles, self.discover = pool, titles or {}, []
        self.collections = collections or {}

    async def get(self, path, **params):
        if path == "/discover/movie":
            self.discover.append(params)
            shift = 1000 * (len(self.discover) > 2)  # el segundo ánimo pide sus dos órdenes después
            good = {"vote_count": 5000, "vote_average": 8}
            return {"results": [{"id": mid + shift, "genre_ids": g, **good} for mid, g in self.pool]}
        mid = int(path.strip("/").split("/")[1])
        saga = {"id": self.collections[mid]} if mid in self.collections else None
        title = self.titles.get(mid, f"m{mid}")
        return {"id": mid, "title": title, "runtime": 100, "genres": [{"id": DRAMA}], "belongs_to_collection": saga}


def test_pairs_join_the_least_alike():
    pool = [(1, {DRAMA}), (2, {DRAMA}), (3, {COMEDY}), (4, {COMEDY})]
    pairs = pair_up(pool, 2, random.Random(1))
    assert len(pairs) == 2 and all(len({p[0] <= 2, p[1] <= 2}) == 2 for p in pairs)  # siempre drama contra comedia
    assert len({mid for p in pairs for mid in p}) == 4


def test_sequels_and_spin_offs_share_a_saga():
    assert saga("Spider-Man: Sin camino a casa") == saga("Spider-Man: Un nuevo universo") == "spider-man"
    assert saga("El Padrino II") == saga("El Padrino") and saga("Toy Story 4") == "toy story"
    assert saga("Se7en") != saga("Seven Samurai")


async def test_one_movie_per_saga(cache):
    titles = {1: "Saga: A", 2: "Otra", 3: "Saga: B", 4: "Distinta", 5: "Saga 3", 6: "Más"}
    tmdb = FakeTmdb([(i, [DRAMA] if i % 2 else [COMEDY]) for i in titles], titles)
    got = await build_duels(tmdb, cache, ["feel"], "solo", [], "es", random.Random(4))
    names = [saga(m.title) for pair in got for m in pair]
    assert names.count("saga") <= 1 and got  # de la saga de 3, a lo más una


async def test_duels_follow_the_mood_and_change_between_surveys(cache):
    pool = [(i, [DRAMA] if i % 2 else [COMEDY]) for i in range(1, 21)]
    tmdb = FakeTmdb(pool)
    first = await build_duels(tmdb, cache, ["real"], "solo", ["Romance"], "es", random.Random(1))
    assert len(first) == DUEL_COUNT
    params = tmdb.discover[0]
    assert params["vote_count.gte"] == DUEL_MIN_VOTES and params["vote_average.gte"] == 7.3
    assert params["without_keywords"] == 9715  # sin superhéroes
    without = set(params["without_genres"].split(","))
    assert {str(GENRES["Romance"]), str(ACTION), str(CRIME)} <= without  # lo evitado y lo que saca "algo profundo"
    again = await build_duels(tmdb, cache, ["real"], "solo", ["Romance"], "es", random.Random(2))
    assert [(a.id, b.id) for a, b in first] != [(a.id, b.id) for a, b in again]


async def test_two_moods_share_the_duels_without_repeats(cache):
    tmdb = FakeTmdb([(i, [DRAMA] if i % 2 else [COMEDY]) for i in range(1, 9)])
    got = await build_duels(tmdb, cache, ["feel", "laugh"], "couple", [], "es", random.Random(3))
    ids = [m.id for pair in got for m in pair]
    assert len(got) == DUEL_COUNT and len(set(ids)) == len(ids)
    assert sum(i < 1000 for i in ids) == 4  # dos duelos de cada ánimo


async def test_without_mood_or_results_fall_back_to_the_fixed_duels(cache):
    for moods, pool in (([], [(1, [DRAMA]), (2, [COMEDY])]), (["scare"], [])):
        got = await build_duels(FakeTmdb(pool), cache, moods, "solo", [], "es", random.Random(1))
        assert [(a.id, b.id) for a, b in got] == DUELS


async def test_the_tmdb_collection_counts_as_a_saga_even_with_other_titles(cache):
    pool = [(i, [DRAMA] if i % 2 else [COMEDY]) for i in range(1, 7)]
    tmdb = FakeTmdb(pool, collections={1: 9, 2: 9, 3: 9, 4: 9})  # cuatro de la misma saga con títulos distintos
    got = await build_duels(tmdb, cache, ["feel"], "solo", [], "es", random.Random(5))
    ids = [m.id for pair in got for m in pair]
    assert got and sum(i <= 4 for i in ids) <= 1
