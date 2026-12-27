from app.services.filters import MIN_RATING, MIN_VOTES
from app.services.sources import MAX_ANCHORS, from_anchors, from_discover


def movie(id_, genres=(18,), votes=1000, rating=7.5):
    return {"id": id_, "genre_ids": list(genres), "title": f"m{id_}", "vote_count": votes, "vote_average": rating}


class FakeTmdb:
    def __init__(self, recs=None, discover=None):
        self.recs, self.discover, self.calls = recs or {}, discover or {}, []

    async def get(self, path, **params):
        self.calls.append((path, params))
        if path.endswith("/recommendations"):
            return {"results": self.recs.get(int(path.split("/")[2]), [])}
        return {"results": self.discover.get(params["sort_by"], [])}


async def test_anchors_count_shared_recommendations(cache):
    tmdb = FakeTmdb(recs={1: [movie(10), movie(11)], 2: [movie(11), movie(12, (35,))]})
    got = await from_anchors(tmdb, cache, [1, 2])
    assert got == {
        10: {"genres": [18], "via": [1]}, 11: {"genres": [18], "via": [1, 2]}, 12: {"genres": [35], "via": [2]},
    }


async def test_anchors_never_recommend_themselves_and_are_capped(cache):
    tmdb = FakeTmdb(recs={1: [movie(2), movie(10)], 2: [movie(1)]})
    got = await from_anchors(tmdb, cache, [1, 2])
    assert list(got) == [10]
    await from_anchors(tmdb, cache, list(range(100, 100 + MAX_ANCHORS + 3)))
    assert len([c for c in tmdb.calls if c[0].endswith("/recommendations")]) == 2 + MAX_ANCHORS


async def test_anchors_skip_little_voted_or_low_rated(cache):
    tmdb = FakeTmdb(recs={1: [movie(10), movie(11, votes=MIN_VOTES - 1), movie(12, rating=MIN_RATING - 0.1)]})
    assert list(await from_anchors(tmdb, cache, [1])) == [10]


async def test_anchors_are_cached(cache):
    tmdb = FakeTmdb(recs={1: [movie(10)]})
    await from_anchors(tmdb, cache, [1])
    await from_anchors(tmdb, cache, [1])
    assert len(tmdb.calls) == 1


async def test_discover_interleaves_both_orders_without_repeats(cache):
    tmdb = FakeTmdb(discover={
        "popularity.desc": [movie(1), movie(2), movie(3)],
        "vote_average.desc": [movie(9), movie(2)],
    })
    got = await from_discover(tmdb, cache, {"with_genres": "18", "sort_by": "ignored"})
    assert list(got) == [1, 9, 2, 3]
    assert {c[1]["sort_by"] for c in tmdb.calls} == {"popularity.desc", "vote_average.desc"}
    assert all(c[1]["with_genres"] == "18" for c in tmdb.calls)


async def test_discover_cache_depends_on_the_filters(cache):
    tmdb = FakeTmdb(discover={"popularity.desc": [movie(1)], "vote_average.desc": []})
    await from_discover(tmdb, cache, {"with_genres": "18"})
    await from_discover(tmdb, cache, {"with_genres": "18"})
    assert len(tmdb.calls) == 2  # dos órdenes, una sola vez
    await from_discover(tmdb, cache, {"with_genres": "35"})
    assert len(tmdb.calls) == 4
