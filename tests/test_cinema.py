from datetime import date

from app.services.cinema import in_theaters, now_showing, with_cinema

TODAY = date(2026, 12, 20)


def test_premiere_inside_the_window_is_in_theaters():
    assert in_theaters([{"type": 3, "date": "2026-12-01"}], TODAY)
    assert in_theaters([{"type": 2, "date": "2026-11-05"}], TODAY)  # limitado, justo dentro de los 45 días


def test_rerelease_counts_even_if_the_premiere_is_old():
    assert in_theaters([{"type": 3, "date": "2019-05-30"}, {"type": 3, "date": "2026-12-10"}], TODAY)


def test_outside_the_window_or_not_theatrical_is_not_in_theaters():
    assert not in_theaters([{"type": 3, "date": "2026-11-04"}], TODAY)  # día 46
    assert not in_theaters([{"type": 3, "date": "2026-12-25"}], TODAY)  # todavía no se estrena
    assert not in_theaters([{"type": 4, "date": "2026-12-10"}], TODAY)  # digital
    assert not in_theaters([], TODAY)


def test_cinema_goes_first_without_repeating():
    assert with_cinema(["Netflix"], True) == ["Cine", "Netflix"]
    assert with_cinema(["Netflix", "Cine"], True) == ["Cine", "Netflix"]
    assert with_cinema(["Netflix"], False) == ["Netflix"]


class FakeTmdb:
    def __init__(self):
        self.calls = []

    async def get(self, path, **params):
        self.calls.append((path, params))
        return {"results": [{"id": 1, "genre_ids": [878]}, {"id": 2}]}


async def test_now_showing_asks_cr_theatrical_releases_in_the_window_and_caches(cache):
    tmdb = FakeTmdb()
    got = await now_showing(tmdb, cache, TODAY)
    assert got == {1: {"genres": [878], "via": []}, 2: {"genres": [], "via": []}}
    await now_showing(tmdb, cache, TODAY)
    assert len(tmdb.calls) == 1
    params = tmdb.calls[0][1]
    assert params["region"] == "CR" and params["with_release_type"] == "2|3"
    assert params["release_date.gte"] == "2026-11-05" and params["release_date.lte"] == "2026-12-20"
