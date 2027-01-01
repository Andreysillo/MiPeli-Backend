from app.catalog import GENRES
from app.schemas import Answers
from app.services.filters import discover_params, mood_bans

PROVIDERS = {"Netflix": [8], "HBO Max": [1899], "ViX": [457]}


def answers(**kw):
    base = dict(
        moods=[], company="solo", avoid=[], duelPicks=[], liked=[], boosted=[], disliked=[], seen=[], numMovies=5,
    )
    return Answers(**(base | kw))


def test_moods_become_or_genres():
    p = discover_params(answers(moods=["tension"]), [], PROVIDERS)
    assert p["with_genres"] == "53|80|9648"  # Thriller, Crimen, Misterio
    assert p["without_genres"] == "99" and "with_watch_providers" not in p  # los documentales nunca


def test_avoid_and_family_ban_are_excluded_and_never_wanted():
    p = discover_params(answers(moods=["tension", "laugh"], company="family", avoid=["Romance"]), [], PROVIDERS)
    # La familia prohíbe Terror, Thriller y Crimen: del ánimo "tensión" solo queda Misterio
    assert p["with_genres"] == "35|9648"
    assert p["without_genres"] == "27,53,80,99,10749"


def test_a_scare_ignores_the_company_and_cannot_avoid_horror():
    alone = discover_params(answers(moods=["scare"], avoid=["Romance"]), [], PROVIDERS)
    family = answers(moods=["scare"], company="family", avoid=["Romance", "Terror"])
    assert discover_params(family, [], PROVIDERS) == alone
    assert alone["with_genres"] == "27" and alone["without_genres"] == "99,10749"
    assert discover_params(answers(moods=["scare", "laugh"]), [], PROVIDERS)["with_genres"] == "27"


def test_family_asks_for_an_age_rating_except_for_a_scare():
    assert discover_params(answers(company="family"), [], PROVIDERS)["certification.lte"] == "PG-13"
    for other in (answers(), answers(moods=["scare"], company="family")):
        assert "certification.lte" not in discover_params(other, [], PROVIDERS)


def test_the_genres_of_the_mood_cannot_be_avoided():
    p = discover_params(answers(moods=["laugh"], avoid=["Comedia", "Drama"]), [], PROVIDERS)
    assert p["with_genres"] == "35" and p["without_genres"] == "18,99"


def test_runtime_and_quality_floor():
    p = discover_params(answers(maxRuntime=100), [], PROVIDERS)
    assert p["with_runtime.lte"] == 100 and p["vote_count.gte"] == 300 and p["vote_average.gte"] == 6.3
    assert p["with_runtime.gte"] == 70  # ni cortos ni especiales
    assert "with_runtime.lte" not in discover_params(answers(), [], PROVIDERS)


def test_deep_mood_asks_for_acclaimed_dramas():
    p = discover_params(answers(moods=["real", "laugh"]), [], PROVIDERS)
    assert p["vote_average.gte"] == 7.3 and str(GENRES["Drama"]) in p["with_genres"].split("|")


def test_deep_mood_drops_action_crime_and_thriller_unless_another_mood_wants_them():
    without = discover_params(answers(moods=["real"]), [], PROVIDERS)["without_genres"].split(",")
    assert {str(GENRES[g]) for g in ("Acción", "Crimen", "Thriller")} <= set(without)
    assert mood_bans(["real", "tension"]) == ["Acción", "Ciencia ficción", "Aventura"]


def test_feel_asks_for_romance_without_horror_or_action():
    p = discover_params(answers(moods=["feel"]), [], PROVIDERS)
    assert p["with_genres"] == str(GENRES["Romance"])
    assert {str(GENRES["Terror"]), str(GENRES["Acción"])} <= set(p["without_genres"].split(","))


def test_platforms_filter_with_region_and_subscription_types():
    p = discover_params(answers(), ["Netflix", "HBO Max"], PROVIDERS)
    assert p["with_watch_providers"] == "8|1899" and p["watch_region"] == "CR"
    assert p["with_watch_monetization_types"] == "flatrate|free|ads"


def test_anywhere_or_unknown_platforms_do_not_filter():  # "Cine" lo mandaba la app antes
    for owned in ([], ["Cine"], ["Claro video"], ["Cine", "Claro video"]):
        assert "with_watch_providers" not in discover_params(answers(), owned, PROVIDERS), owned
    # Mezcla: filtra solo por las que TMDB sí conoce
    assert discover_params(answers(), ["Cine", "ViX", "Claro video"], PROVIDERS)["with_watch_providers"] == "457"


def test_cozy_requires_animation_or_family():
    assert discover_params(answers(moods=["cozy"]), [], PROVIDERS)["with_genres"] == "16|10751"
    assert discover_params(answers(moods=["cozy"], company="family"), [], PROVIDERS)["with_genres"] == "16|10751"


def test_cozy_as_a_couple_also_allows_romance():
    assert discover_params(answers(moods=["cozy"], company="couple"), [], PROVIDERS)["with_genres"] == "16|10749|10751"


def test_cozy_with_another_mood_keeps_both():
    # Acurrucarme + reír: animación, familia o comedia
    assert discover_params(answers(moods=["cozy", "laugh"]), [], PROVIDERS)["with_genres"] == "16|35|10751"
