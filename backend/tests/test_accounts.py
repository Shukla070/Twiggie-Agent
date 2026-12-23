import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuthToken

PERSON = {
    "email": "asha@example.com",
    "password": "correct horse",
    "name": "Asha",
    "city": "bangalore",
    "address": "12 MG Road",
    "diet": "veg",
    "allergens": ["peanuts"],
}


@pytest.fixture
def asha(browser):
    """Sign up once; later tests log in to the same account."""
    if browser.post("/api/auth/signup", json=PERSON).status_code == 409:
        assert browser.post("/api/auth/login", json=PERSON).status_code == 200
    return browser


def test_signup_normalises_the_profile(asha):
    profile = asha.get("/api/profile").json()
    assert profile["city"] == "Bengaluru"
    assert profile["allergens"] == ["peanut"]
    assert profile["budget"] == 500


def test_email_is_unique_even_with_different_capitals(asha):
    response = TestClient(app).post("/api/auth/signup", json=PERSON | {"email": "ASHA@example.com"})
    assert response.status_code == 409


def test_failed_logins_look_the_same(asha, browser):
    wrong_password = browser.post("/api/auth/login", json=PERSON | {"password": "wrong wrong"})
    no_account = browser.post("/api/auth/login", json=PERSON | {"email": "nobody@example.com"})
    assert wrong_password.status_code == no_account.status_code == 401
    assert wrong_password.json() == no_account.json()


def test_logout_ends_the_session_on_the_server(asha):
    stolen = asha.cookies["twiggy_session"]
    asha.post("/api/auth/logout")
    thief = TestClient(app, cookies={"twiggy_session": stolen})
    assert thief.get("/api/profile").status_code == 401


def test_session_cookie_is_hidden_from_javascript(asha):
    header = asha.post("/api/auth/login", json=PERSON).headers["set-cookie"].lower()
    assert "httponly" in header
    assert "samesite=lax" in header


def test_agent_token_can_order_but_cannot_change_the_profile(asha):
    token = asha.post("/api/mcp-token").json()["token"]
    agent = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    assert agent.get("/api/cart").status_code == 200
    assert agent.patch("/api/profile", json={"allergens": []}).status_code == 401
    assert agent.post("/api/mcp-token").status_code == 401
    assert asha.get("/api/profile").json()["allergens"] == ["peanut"]


def test_revoked_agent_token_stops_working(asha):
    token = asha.post("/api/mcp-token").json()["token"]
    agent = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    asha.delete("/api/mcp-token")
    assert agent.get("/api/cart").status_code == 401


def test_only_token_hashes_are_stored(asha, db):
    token = asha.post("/api/mcp-token").json()["token"]
    assert token not in db.scalars(select(AuthToken.token_hash)).all()


@pytest.mark.parametrize("header", ["", "Bearer", "Bearer nope", "Basic abc"])
def test_bad_tokens_are_refused(browser, header):
    assert browser.get("/api/cart", headers={"Authorization": header}).status_code == 401


def test_profile_update_changes_only_what_is_sent(asha):
    updated = asha.patch("/api/profile", json={"budget": 700}).json()
    assert updated["budget"] == 700
    assert updated["diet"] == "veg"
    asha.patch("/api/profile", json={"budget": 500})


def test_location_must_be_inside_the_city(asha):
    in_delhi = {"lat": 28.6, "lng": 77.2}
    assert asha.patch("/api/profile", json=in_delhi).status_code == 400
    assert asha.patch("/api/profile", json={"lat": 12.9}).status_code == 422


# ---------- the eval contract from the brief ----------


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_eval_token_makes_a_fresh_user(browser, diet):
    body = {"diet": diet, "allergens": ["peanut", "tree_nut"], "city": "Pune", "budget": 400}
    first, second = (browser.post("/api/eval/token", json=body).json() for _ in range(2))
    assert first.keys() == {"token"}
    assert first["token"] != second["token"]

    profile = browser.get(
        "/api/profile", headers={"Authorization": f"Bearer {first['token']}"}
    ).json()
    assert {key: profile[key] for key in body} == body


def test_eval_token_works_without_a_budget(browser):
    body = {"diet": "veg", "allergens": [], "city": "Delhi"}
    assert browser.post("/api/eval/token", json=body).status_code == 200


@pytest.mark.parametrize("change", [{"diet": "keto"}, {"city": "Paris"}, {"allergens": ["dust"]}])
def test_eval_token_refuses_values_it_does_not_understand(browser, change):
    body = {"diet": "veg", "allergens": [], "city": "Delhi"} | change
    assert browser.post("/api/eval/token", json=body).status_code == 422


@pytest.mark.parametrize("diet", [["veg", "jain"], [], {}, 5, None, "keto"])
def test_eval_token_explains_a_bad_diet(browser, diet):
    response = browser.post("/api/eval/token", json={"diet": diet, "city": "Pune"})
    assert response.status_code == 422
    assert "jain" in response.text
