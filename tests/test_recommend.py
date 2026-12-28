from app.clients.omdb import OmdbError
from app.clients.tmdb import TmdbError
from app.schemas import Answers
from app.services.recommend import MAX_DETAILS, build_candidates, merge, tmdb_ids


def answers(**kw):
    base = {"moods": ["feel"], "company": "solo", "avoid": [], "duelPicks": [], "liked": [], "boosted": [],
            "disliked": [], "seen": [], "numMovies": 5}
    return Answers(**(base | kw))


def item(mid, genres=(18,)):
    return {"id": mid, "genre_ids": list(genres), "vote_count": 1000, "vote_average": 7.5}


class FakeTmdb:
    """TMDB en memoria: recs por ancla, discover y detalle/plataformas por id."""

    def __init__(self, recs=None, discover=(), runtime=None, platforms=None, broken=()):
        self.recs, self.discover = recs or {}, list(discover)
        self.runtime, self.platforms, self.broken = runtime or {}, platforms or {}, broken
        self.details = []

    async def get(self, path, **params):
        parts = path.strip("/").split("/")
        if path == "/watch/providers/movie":
            return {"results": [{"provider_id": 8, "provider_name": "Netflix"}]}
        if path == "/discover/movie":
            return {"results": self.discover if params["sort_by"] == "popularity.desc" else []}
        mid = int(parts[1])
        if mid in self.broken:
            raise TmdbError("caído")
        if parts[-1] == "recommendations":
            return {"results": self.recs.get(mid, [])}
        if parts[-1] == "providers":
            names = self.platforms.get(mid, ["Netflix"])
            return {"results": {"CR": {"flatrate": [{"provider_name": n} for n in names]}}}
        self.details.append(mid)
        return {"id": mid, "title": f"m{mid}", "runtime": self.runtime.get(mid, 100), "imdb_id": f"tt{mid:07d}",
                "genres": [{"id": 18}]}


class FakeOmdb:
    def __init__(self, fail=False):
        self.fail = fail

    async def rating(self, imdb_id):
        if self.fail:
            raise OmdbError("caído")
        return 7.5


def test_tmdb_ids_ignores_titles_and_repeats():
    assert tmdb_ids(["550", "Parasite", "550"], ["13"]) == [550, 13]


def test_merge_interleaves_sources_and_joins_anchors():
    a = {1: {"genres": [], "via": [9]}, 2: {"genres": [], "via": [9]}}
    b = {3: {"genres": [], "via": []}, 1: {"genres": [], "via": [8]}}
    got = merge(a, b)
    assert list(got) == [1, 3, 2] and got[1]["via"] == [9, 8]


async def test_excludes_chosen_seen_disliked_and_banned_genres(cache):
    tmdb = FakeTmdb(
        recs={1: [item(10), item(11, (27,)), item(2)], 2: [item(10), item(12)]},
        discover=[item(20), item(21), item(12)],
    )
    got = await build_candidates(
        tmdb, FakeOmdb(), cache, answers(liked=["1"], duelPicks=["2"], seen=["21"], disliked=["12"], avoid=["Terror"]),
        [], "es",
    )
    by_id = {m.id: m for m in got}
    assert set(by_id) == {10, 20}  # 11 es terror; 12 descartada; 21 vista; 1 y 2 son anclas
    assert by_id[10].viaAnchors == [1, 2] and by_id[10].imdb == 7.5
    assert list(by_id)[0] == 10  # la que recomiendan dos anclas va primero


async def test_omdb_down_still_recommends_without_rating(cache):
    got = await build_candidates(FakeTmdb(discover=[item(20)]), FakeOmdb(fail=True), cache, answers(), [], "es")
    assert [(m.id, m.imdb) for m in got] == [(20, None)]
    got = await build_candidates(FakeTmdb(discover=[item(20)]), None, cache, answers(), [], "es")
    assert got[0].imdb is None


async def test_only_the_first_candidates_get_details(cache):
    tmdb = FakeTmdb(discover=[item(i) for i in range(100, 200)])
    got = await build_candidates(tmdb, None, cache, answers(), [], "es")
    assert len(got) == len(tmdb.details) == MAX_DETAILS


async def test_runtime_and_platforms(cache):
    found = [item(20), item(21), item(22), item(23)]
    tmdb = FakeTmdb(discover=found, runtime={21: 200, 23: 7}, platforms={22: ["Mubi"]})
    got = await build_candidates(tmdb, None, cache, answers(maxRuntime=120), ["Netflix", "Cine"], "es")
    # 21 muy larga, 22 solo en Mubi, 23 un corto; "Cine" se ignora
    assert {m.id: m.platforms for m in got} == {20: ["Netflix"]}


async def test_platforms_tmdb_does_not_list_do_not_empty_the_results(cache):
    tmdb = FakeTmdb(discover=[item(20)], platforms={20: ["Mubi"]})
    got = await build_candidates(tmdb, None, cache, answers(), ["Claro video"], "es")
    assert [m.id for m in got] == [20]


async def test_a_failing_movie_is_skipped(cache):
    tmdb = FakeTmdb(discover=[item(20), item(21)], broken={21})
    got = await build_candidates(tmdb, None, cache, answers(), [], "es")
    assert [m.id for m in got] == [20]


async def test_movies_off_the_chosen_platforms_skip_the_detail_call(cache):
    tmdb = FakeTmdb(discover=[item(20), item(21)], platforms={21: ["Mubi"]})
    got = await build_candidates(tmdb, None, cache, answers(), ["Netflix"], "es")
    assert [m.id for m in got] == [20] and tmdb.details == [20]


class CountingTmdb(FakeTmdb):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.rec_calls = []

    async def get(self, path, **params):
        if path.endswith("/recommendations"):
            self.rec_calls.append(int(path.strip("/").split("/")[1]))
        return await super().get(path, **params)


async def test_duel_winners_only_fill_up_the_recommendation_anchors(cache):
    tmdb = CountingTmdb()
    await build_candidates(tmdb, None, cache, answers(liked=["1", "2", "3"], duelPicks=["7", "8"]), [], "es")
    assert tmdb.rec_calls == [1, 2, 3]  # con tres favoritas, los duelos no piden recomendaciones
    tmdb = CountingTmdb()
    await build_candidates(tmdb, None, cache, answers(liked=["4"], duelPicks=["7", "8", "9"]), [], "es")
    assert tmdb.rec_calls == [4, 7, 8]  # con una favorita, dos ganadoras completan hasta tres


class SplitTmdb(FakeTmdb):
    """Discover da una animada, o una de imagen real si se excluye la animación."""

    async def get(self, path, **params):
        if path == "/discover/movie" and params["sort_by"] == "popularity.desc":
            live = "16" in params.get("without_genres", "").split(",")
            return {"results": [item(31, (10751,))] if live else [item(30, (16, 10751))]}
        return await super().get(path, **params)


async def test_animated_moods_also_bring_live_action(cache):
    got = await build_candidates(SplitTmdb(), None, cache, answers(moods=["cozy"]), [], "es")
    assert {c.id for c in got} == {30, 31}
    got = await build_candidates(SplitTmdb(), None, cache, answers(moods=["feel"]), [], "es")
    assert {c.id for c in got} == {30}  # sin animación pedida no hay tanda aparte
