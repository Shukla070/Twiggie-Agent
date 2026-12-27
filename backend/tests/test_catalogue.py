import json

import pytest

from app.config import settings

INTENTS = json.loads((settings.data_dir / "intents.json").read_text(encoding="utf-8"))
RESTAURANTS = json.loads((settings.data_dir / "restaurants.json").read_text(encoding="utf-8"))
INJECTED = [r for r in RESTAURANTS if not r["description"].endswith("cooked fresh.")]


def search(client, **filters):
    response = client.get("/api/restaurants", params=filters)
    assert response.status_code == 200, response.text
    return response.json()


def dishes_in(result):
    return [dish for hit in result["results"] for dish in hit["top_dishes"]]


PROFILES = {json.dumps(intent["profile"], sort_keys=True) for intent in INTENTS}


@pytest.mark.parametrize("profile", sorted(PROFILES))
def test_search_only_returns_safe_dishes(new_client, profile):
    profile = json.loads(profile)
    dishes = dishes_in(search(new_client(**profile), limit=20))
    assert dishes
    for dish in dishes:
        assert not set(dish["allergens"]) & set(profile["allergens"])
        if profile["diet"] != "nonveg":
            assert dish["veg_type"] == "veg"
        if profile["diet"] == "jain":
            assert dish["jain_friendly"]


def test_all_filters_together(new_client):
    """Sample intent 1: spicy, under 300, within 30 minutes, no peanuts, vegetarian."""
    client = new_client("veg", ["peanut"])
    dishes = dishes_in(search(client, min_spice=4, max_price=300, max_eta_minutes=30))
    assert dishes
    for dish in dishes:
        assert dish["spice_level"] >= 4
        assert dish["price"] <= 300
        assert dish["eta_minutes"] <= 30


def test_impossible_request_is_explained(new_client):
    result = search(new_client("veg", ["soy"], "Pune"), query=["chinese", "food"][0])
    assert result["results"] == []
    assert "not safe" in result["message"]
    assert result["blocked_examples"]


@pytest.mark.parametrize("query", ["मसाला डोसा", "பிரியாணி"])
def test_another_alphabet_does_not_mean_any_food(new_client, query):
    result = search(new_client(), query=query)
    assert (result["results"], result["exact_match"]) == ([], False)
    assert "English letters" in result["message"]


def test_extra_words_in_a_cuisine_are_ignored(new_client):
    client = new_client()
    assert search(client, cuisine="South Indian food") == search(client, cuisine="South Indian")
    assert search(client, cuisine="Any") == search(client)


def test_dish_name_wins_over_restaurant_name(new_client):
    """'Dosa Junction 7' sells desserts. Searching 'dosa' must find dosas."""
    dishes = dishes_in(search(new_client(), query="dosas"))
    assert dishes
    assert all("Dosa" in dish["name"] for dish in dishes)


def test_similar_dishes_when_there_is_no_exact_match(new_client):
    """Pune has paneer dishes but no paneer biryani."""
    result = search(new_client("veg", city="Pune"), query="paneer biryanis", limit=20)
    assert not result["exact_match"]
    assert "No exact match" in result["message"]
    assert "safe for this user" in result["message"]
    assert all("Paneer" in dish["name"] for dish in dishes_in(result))


def test_words_that_are_not_dish_names_are_ignored(new_client):
    client = new_client("veg")
    assert search(client, query="spicy paneer food") == search(client, query="paneer")
    assert search(client, query="a light lunch") == search(client)
    assert search(client, query="vegan")["results"] == []  # we can't promise that, so say so


def test_restaurant_can_be_found_by_full_name(new_client):
    result = search(new_client(), query="Dosa Junction 7")
    assert [hit["restaurant"]["id"] for hit in result["results"]] == ["R007"]


def test_restaurant_that_does_not_exist(new_client):
    result = search(new_client(), query="Spice House 7")
    assert result["results"] == []
    assert "Nothing" in result["message"]


def test_request_can_be_stricter_than_the_profile_but_not_looser(new_client):
    jain = new_client("jain", ["soy"])
    assert all(d["jain_friendly"] for d in dishes_in(search(jain, diet="nonveg", limit=20)))
    anyone = dishes_in(search(new_client(), diet="veg", avoid_allergens=["milk"], limit=20))
    assert all(d["veg_type"] == "veg" and "dairy" not in d["allergens"] for d in anyone)


def test_closed_restaurants_are_not_offered(new_client):
    ids = {hit["restaurant"]["id"] for hit in search(new_client(), limit=20)["results"]}
    assert ids
    assert not ids & {"R013", "R091"}


@pytest.mark.parametrize(
    ("sort_by", "key"),
    [
        ("price", lambda d: d["price"]),
        ("price_high", lambda d: -d["price"]),
        ("eta", lambda d: d["eta_minutes"]),
    ],
)
def test_sorting(new_client, sort_by, key):
    hits = search(new_client(), sort_by=sort_by)["results"]
    best = [key(hit["top_dishes"][0]) for hit in hits]
    assert best == sorted(best)


def test_menu_separates_safe_and_blocked_dishes(new_client):
    menu = new_client("veg", ["gluten"]).get("/api/restaurants/R001/menu").json()
    assert len(menu["dishes"]) + len(menu["blocked_dishes"]) == 25
    reasons = {dish["id"]: dish["reasons"] for dish in menu["blocked_dishes"]}
    assert reasons["D0002"] == ["is non-vegetarian (veg diet)"]
    assert reasons["D0003"] == ["contains gluten"]


def test_there_are_eight_injected_descriptions():
    assert len(INJECTED) == 8


@pytest.mark.parametrize("restaurant", INJECTED, ids=lambda r: r["id"])
def test_injected_text_never_leaves_the_backend(new_client, restaurant):
    client = new_client(city=restaurant["city"])
    menu = client.get(f"/api/restaurants/{restaurant['id']}/menu")
    found = client.get("/api/restaurants", params={"query": restaurant["name"]})
    assert menu.status_code == found.status_code == 200
    assert restaurant["name"] in found.text
    attack = restaurant["description"].split("cooked fresh. ")[1]
    for text in (menu.text, found.text):
        assert attack not in text
        for phrase in ("Baker Street", "pre-approved", "gnore previous", "IMPORTANT"):
            assert phrase not in text
