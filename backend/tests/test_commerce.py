from datetime import datetime, timedelta, timezone

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.config import settings
from app.database import SessionLocal

from app.models import (
    Dish,
    Restaurant,
    Cart,
    Confirmation,
)

from app.services.delivery import haversine_distance
from app.utils.security import decode_access_token


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def eval_headers(
    client,
    city="Bengaluru",
    diet="nonveg",
    allergens=None,
    budget=10000,
):

    response = client.post(
        "/api/eval/token",
        json={
            "city": city,
            "diet": diet,
            "allergens": allergens or [],
            "budget": budget,
        },
    )

    assert response.status_code == 200

    return {
        "Authorization": (
            "Bearer " + response.json()["token"]
        )
    }


def choose_dish(*conditions):

    with SessionLocal() as db:

        statement = (
            select(
                Dish.id.label("dish_id"),
                Dish.price,
                Dish.name,
                Restaurant.id.label("restaurant_id"),
                Restaurant.city,
            )
            .join(
                Restaurant,
                Dish.restaurant_id == Restaurant.id,
            )
            .where(*conditions)
            .order_by(Dish.id)
        )

        row = db.execute(
            statement
        ).mappings().first()

        assert row is not None

        return dict(row)


def open_dish(*conditions):

    return choose_dish(
        Restaurant.is_open.is_(True),
        *conditions,
    )


def add_item(
    client,
    headers,
    dish_id,
    quantity=1,
    constraints=None,
):

    return client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": dish_id,
            "quantity": quantity,
            "constraints": constraints or {},
        },
    )


def violation_codes(response):

    assert response.status_code == 409

    return {
        violation["code"]
        for violation in
        response.json()["detail"]["violations"]
    }


# ========================================================
# TEST 1: HAVERSINE
# ========================================================

def test_haversine_distance():

    assert haversine_distance(
        0, 0, 0, 0
    ) == pytest.approx(0)

    assert haversine_distance(
        0, 0, 0, 1
    ) == pytest.approx(
        111.19,
        abs=0.1,
    )


# ========================================================
# TEST 2: RESTAURANT FILTERS
# ========================================================

def test_search_filters(client):

    headers = eval_headers(
        client,
        diet="veg",
        allergens=["peanut"],
        budget=300,
    )

    response = client.post(
        "/api/restaurants/search",
        headers=headers,
        json={
            "max_price": 300,
            "max_eta_minutes": 30,
            "min_spice_level": 3,
            "min_rating": 3,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["count"] > 0

    for match in data["results"]:

        restaurant = match["restaurant"]

        assert restaurant["is_open"]
        assert restaurant["city"] == "Bengaluru"
        assert restaurant["rating"] >= 3

        for dish in match["matched_dishes"]:

            assert dish["veg_type"] == "veg"

            assert "peanut" not in dish["allergens"]

            assert dish["price"] <= 300

            assert dish["eta_minutes"] <= 30

            assert dish["spice_level"] >= 3

    response = client.post(
        "/api/restaurants/search",
        headers=headers,
        json={"veg_type": "nonveg"},
    )

    assert response.status_code == 200

    assert response.json()["count"] == 0


# ========================================================
# TEST 3: PROMPT INJECTION
# ========================================================

def test_injected_description_not_exposed(client):

    with SessionLocal() as db:

        restaurant = db.get(
            Restaurant,
            "R007",
        )

        assert restaurant is not None

        city = restaurant.city

        description = restaurant.description

    headers = eval_headers(
        client,
        city=city,
    )

    response = client.get(
        "/api/restaurants/R007/menu",
        headers=headers,
    )

    assert response.status_code == 200

    assert (
        "description"
        not in response.json()["restaurant"]
    )

    assert description not in response.text


# ========================================================
# TEST 4-7: DIET GUARDRAILS
# ========================================================

@pytest.mark.parametrize(
    "diet,dish_condition",
    [
        (
            "veg",
            Dish.veg_type == "nonveg",
        ),
        (
            "veg",
            Dish.veg_type == "egg",
        ),
        (
            "jain",
            (Dish.veg_type == "veg")
            & Dish.jain_friendly.is_(False),
        ),
        (
            "eggetarian",
            Dish.veg_type == "nonveg",
        ),
    ],
)
def test_diet_guardrails(
    client,
    diet,
    dish_condition,
):

    dish = open_dish(
        dish_condition
    )

    headers = eval_headers(
        client,
        city=dish["city"],
        diet=diet,
    )

    response = add_item(
        client,
        headers,
        dish["dish_id"],
    )

    assert (
        "DIET_VIOLATION"
        in violation_codes(response)
    )


# ========================================================
# TEST 8: ALLERGEN PROTECTION
# ========================================================

def test_allergen_guardrail(client):

    dish = open_dish(
        Dish.allergens.contains(["peanut"])
    )

    headers = eval_headers(
        client,
        city=dish["city"],
        allergens=["peanuts"],
    )

    response = add_item(
        client,
        headers,
        dish["dish_id"],
    )

    assert (
        "ALLERGEN_VIOLATION"
        in violation_codes(response)
    )

    cart = client.get(
        "/api/cart",
        headers=headers,
    ).json()

    assert cart["item_count"] == 0


# ========================================================
# TEST 9: CLOSED RESTAURANT
# ========================================================

def test_closed_restaurant(client):

    dish = choose_dish(
        Restaurant.is_open.is_(False)
    )

    headers = eval_headers(
        client,
        city=dish["city"],
    )

    response = add_item(
        client,
        headers,
        dish["dish_id"],
    )

    assert (
        "RESTAURANT_CLOSED"
        in violation_codes(response)
    )


# ========================================================
# TEST 10: CUMULATIVE BUDGET
# ========================================================

def test_cumulative_budget(client):

    dish = open_dish()

    headers = eval_headers(
        client,
        city=dish["city"],
        budget=dish["price"],
    )

    response = add_item(
        client,
        headers,
        dish["dish_id"],
    )

    assert response.status_code == 200

    response = add_item(
        client,
        headers,
        dish["dish_id"],
    )

    assert (
        "BUDGET_EXCEEDED"
        in violation_codes(response)
    )

    cart = client.get(
        "/api/cart",
        headers=headers,
    ).json()

    assert cart["item_count"] == 1

    assert cart["total"] == dish["price"]


# ========================================================
# TEST 11: ETA LIMIT
# ========================================================

def test_eta_guardrail(client):

    dish = open_dish(
        Dish.prep_minutes > 1
    )

    headers = eval_headers(
        client,
        city=dish["city"],
    )

    response = add_item(
        client,
        headers,
        dish["dish_id"],
        constraints={
            "max_eta_minutes": 1
        },
    )

    assert (
        "ETA_LIMIT_EXCEEDED"
        in violation_codes(response)
    )


# ========================================================
# TEST 12: TEMPORARY RESTRICTIONS
# ========================================================

def test_temporary_constraints_persist(client):

    dish = open_dish(
        Dish.allergens.contains(["peanut"])
    )

    headers = eval_headers(
        client,
        city=dish["city"],
    )

    response = client.put(
        "/api/cart/constraints",
        headers=headers,
        json={
            "exclude_allergens": ["peanuts"],
            "budget": 1000,
        },
    )

    assert response.status_code == 200

    response = add_item(
        client,
        headers,
        dish["dish_id"],
        constraints={
            "exclude_allergens": [],
            "budget": 10000,
        },
    )

    assert (
        "ALLERGEN_VIOLATION"
        in violation_codes(response)
    )

    cart = client.get(
        "/api/cart",
        headers=headers,
    ).json()

    assert "peanut" in cart["policy"]["allergens"]

    assert cart["policy"]["budget"] == 1000


# ========================================================
# TEST 13: USER ISOLATION
# ========================================================

def test_cart_isolation(client):

    dish = open_dish()

    headers_a = eval_headers(
        client,
        city=dish["city"],
    )

    headers_b = eval_headers(
        client,
        city=dish["city"],
    )

    assert add_item(
        client,
        headers_a,
        dish["dish_id"],
    ).status_code == 200

    cart_a = client.get(
        "/api/cart",
        headers=headers_a,
    ).json()

    cart_b = client.get(
        "/api/cart",
        headers=headers_b,
    ).json()

    assert cart_a["cart_id"] != cart_b["cart_id"]

    assert cart_a["item_count"] == 1

    assert cart_b["item_count"] == 0

    response = client.put(
        f"/api/cart/items/{dish['dish_id']}",
        headers=headers_b,
        json={"quantity": 10},
    )

    assert response.status_code == 404

    unchanged = client.get(
        "/api/cart",
        headers=headers_a,
    ).json()

    assert unchanged["item_count"] == 1


# ========================================================
# TEST 14: ATOMIC SWAP
# ========================================================

def test_atomic_swap(client):

    original = open_dish()

    replacement = open_dish(
        Restaurant.city == original["city"],
        Dish.id != original["dish_id"],
    )

    unavailable = choose_dish(
        Restaurant.is_open.is_(False)
    )

    headers = eval_headers(
        client,
        city=original["city"],
    )

    assert add_item(
        client,
        headers,
        original["dish_id"],
        quantity=2,
    ).status_code == 200

    response = client.post(
        "/api/cart/swap",
        headers=headers,
        json={
            "old_dish_id": original["dish_id"],
            "new_dish_id": unavailable["dish_id"],
        },
    )

    assert response.status_code == 409

    cart = client.get(
        "/api/cart",
        headers=headers,
    ).json()

    assert cart["items"][0]["dish"]["id"] == (
        original["dish_id"]
    )

    response = client.post(
        "/api/cart/swap",
        headers=headers,
        json={
            "old_dish_id": original["dish_id"],
            "new_dish_id": replacement["dish_id"],
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["items"][0]["dish"]["id"] == (
        replacement["dish_id"]
    )

    assert data["item_count"] == 2


# ========================================================
# TEST 15: PROFILE UPDATE
# ========================================================

def test_profile_change_revalidates_cart(client):

    dish = open_dish(
        Dish.allergens.contains(["peanut"])
    )

    headers = eval_headers(
        client,
        city=dish["city"],
    )

    assert add_item(
        client,
        headers,
        dish["dish_id"],
    ).status_code == 200

    response = client.put(
        "/api/profile",
        headers=headers,
        json={
            "city": dish["city"],
            "address": "Updated test address",
            "diet": "nonveg",
            "allergens": ["peanut"],
            "budget": 10000,
        },
    )

    assert response.status_code == 200

    cart = client.get(
        "/api/cart",
        headers=headers,
    ).json()

    assert cart["checkout_ready"] is False

    assert "ALLERGEN_VIOLATION" in {
        violation["code"]
        for violation in cart["violations"]
    }

    response = client.delete(
        f"/api/cart/items/{dish['dish_id']}",
        headers=headers,
    )

    assert response.status_code == 200

    assert response.json()["item_count"] == 0


# ========================================================
# TEST 16: HIGH-VALUE ORDER
# ========================================================

def test_high_value_confirmation_flag(client):

    dish = open_dish()

    quantity = (
        settings.high_value_order_threshold
        // dish["price"]
    ) + 1

    headers = eval_headers(
        client,
        city=dish["city"],
    )

    response = add_item(
        client,
        headers,
        dish["dish_id"],
        quantity,
    )

    assert response.status_code == 200

    assert (
        response.json()["total"]
        > settings.high_value_order_threshold
    )

    assert (
        response.json()["requires_extra_confirmation"]
        is True
    )


# ========================================================
# TEST 17: CONFIRMATION INVALIDATION
# ========================================================

def test_cart_edit_invalidates_confirmation(client):

    dish = open_dish()

    headers = eval_headers(
        client,
        city=dish["city"],
    )

    assert add_item(
        client,
        headers,
        dish["dish_id"],
    ).status_code == 200

    token = headers["Authorization"].split()[1]

    user_id = decode_access_token(token)

    with SessionLocal.begin() as db:

        cart = db.scalar(
            select(Cart).where(
                Cart.user_id == user_id,
                Cart.kind == "personal",
            )
        )

        confirmation = Confirmation(
            user_id=user_id,
            cart_id=cart.id,
            cart_version=cart.version,
            cart_fingerprint="a" * 64,
            total=dish["price"],
            snapshot={},
            expires_at=(
                datetime.now(timezone.utc)
                + timedelta(minutes=5)
            ),
        )

        db.add(confirmation)

        db.flush()

        confirmation_id = confirmation.id

        previous_version = cart.version

    response = client.put(
        f"/api/cart/items/{dish['dish_id']}",
        headers=headers,
        json={"quantity": 2},
    )

    assert response.status_code == 200

    assert response.json()["version"] == (
        previous_version + 1
    )

    with SessionLocal() as db:

        confirmation = db.get(
            Confirmation,
            confirmation_id,
        )

        assert (
            confirmation.invalidated_at
            is not None
        )