from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.config import settings
from app.database import SessionLocal

from app.models.entities import (
    Dish,
    Restaurant,
    Confirmation,
    Order,
    OrderStatusHistory,
)


# ==========================================
# FIXTURES AND HELPERS
# ==========================================

@pytest.fixture
def client():

    with TestClient(app) as test_client:

        yield test_client


def assert_success(response):

    assert response.status_code == 200, response.text

    return response.json()


def assert_rejected(response):

    assert response.status_code in (
        400,
        403,
        404,
        409,
        410,
    ), response.text


def choose_dish(*conditions):

    with SessionLocal() as db:

        statement = (
            select(
                Dish.id.label("dish_id"),
                Dish.name,
                Dish.price,
                Restaurant.city,
                Restaurant.id.label("restaurant_id"),
            )
            .join(
                Restaurant,
                Dish.restaurant_id == Restaurant.id,
            )
            .where(
                Restaurant.is_open.is_(True),
                Dish.price
                < settings.high_value_order_threshold,
                *conditions,
            )
            .order_by(Dish.id)
        )

        row = db.execute(statement).mappings().first()

        assert row is not None

        return dict(row)


def create_test_user(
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

    data = assert_success(response)

    return {
        "Authorization": f"Bearer {data['token']}"
    }


def add_item(client, headers, dish_id, quantity=1):

    response = client.post(
        "/api/cart/items",
        headers=headers,
        json={
            "dish_id": dish_id,
            "quantity": quantity,
        },
    )

    return assert_success(response)


def get_cart(client, headers):

    return assert_success(
        client.get(
            "/api/cart",
            headers=headers,
        )
    )


def preview(client, headers):

    return assert_success(
        client.post(
            "/api/orders/preview",
            headers=headers,
        )
    )


def place(client, headers, confirmation_id):

    return client.post(
        "/api/orders/place",
        headers=headers,
        json={
            "confirmation_id": str(confirmation_id),
        },
    )


def get_orders(client, headers):

    response = client.get(
        "/api/orders",
        headers=headers,
    )

    return assert_success(response)["orders"]


def prepare_cart(client, quantity=1):

    dish = choose_dish()

    headers = create_test_user(
        client,
        city=dish["city"],
    )

    add_item(
        client,
        headers,
        dish["dish_id"],
        quantity,
    )

    return headers, dish


def create_order(client):

    headers, dish = prepare_cart(client)

    order_preview = preview(client, headers)

    result = assert_success(
        place(
            client,
            headers,
            order_preview["confirmation_id"],
        )
    )

    assert result["result"] == "placed"

    return headers, dish, result["order_id"]


# ==========================================
# TEST 1: EMPTY CART REJECTION
# ==========================================

def test_empty_cart_preview_rejected(client):

    headers = create_test_user(client)

    response = client.post(
        "/api/orders/preview",
        headers=headers,
    )

    assert_rejected(response)

    assert len(get_orders(client, headers)) == 0


# ==========================================
# TEST 2: PREVIEW GENERATES CONFIRMATION
# ==========================================

def test_preview_generates_confirmation(client):

    headers, dish = prepare_cart(client)

    cart = get_cart(client, headers)

    data = preview(client, headers)

    confirmation_id = UUID(data["confirmation_id"])

    assert data["confirmation_stage"] == "INITIAL"

    assert data["cart"]["total"] == cart["total"]

    assert data["cart"]["item_count"] == 1

    assert data["expires_at"]

    assert len(get_orders(client, headers)) == 0

    with SessionLocal() as db:

        confirmation = db.get(
            Confirmation,
            confirmation_id,
        )

        assert confirmation is not None

        assert confirmation.consumed_at is None

        assert confirmation.invalidated_at is None

        assert confirmation.expires_at > datetime.now(
            timezone.utc
        )


# ==========================================
# TEST 3: INVALID CONFIRMATION
# ==========================================

def test_invalid_confirmation_rejected(client):

    headers, dish = prepare_cart(client)

    response = place(
        client,
        headers,
        uuid4(),
    )

    assert_rejected(response)

    assert len(get_orders(client, headers)) == 0

    assert get_cart(client, headers)["item_count"] == 1


# ==========================================
# TEST 4: ATOMIC ORDER PLACEMENT
# ==========================================

def test_successful_order_placement(client):

    headers, dish = prepare_cart(client)

    order_preview = preview(client, headers)

    confirmation_id = order_preview["confirmation_id"]

    result = assert_success(
        place(
            client,
            headers,
            confirmation_id,
        )
    )

    assert result["result"] == "placed"

    assert result["order_id"] is not None

    order = result["order"]

    assert order["status"] == "PLACED"

    assert order["total"] == order_preview["cart"]["total"]

    assert len(order["items"]) == 1

    assert order["items"][0]["dish_id"] == dish["dish_id"]

    assert order["items"][0]["quantity"] == 1

    assert get_cart(client, headers)["item_count"] == 0

    with SessionLocal() as db:

        confirmation = db.get(
            Confirmation,
            UUID(confirmation_id),
        )

        assert confirmation.consumed_at is not None

    assert len(get_orders(client, headers)) == 1


# ==========================================
# TEST 5: CONCURRENT DUPLICATE PREVENTION
# ==========================================

def test_confirmation_cannot_be_reused(client):

    headers, dish = prepare_cart(client)

    data = preview(client, headers)

    confirmation_id = data["confirmation_id"]

    with ThreadPoolExecutor(max_workers=2) as executor:

        first_future = executor.submit(
            place,
            client,
            headers,
            confirmation_id,
        )

        second_future = executor.submit(
            place,
            client,
            headers,
            confirmation_id,
        )

        responses = [
            first_future.result(),
            second_future.result(),
        ]

    successful = [
        response
        for response in responses
        if response.status_code == 200
    ]

    rejected = [
        response
        for response in responses
        if response.status_code != 200
    ]

    assert len(successful) == 1
    assert len(rejected) == 1

    assert successful[0].json()["result"] == "placed"

    assert_rejected(rejected[0])

    replay = place(
        client,
        headers,
        confirmation_id,
    )

    assert_rejected(replay)

    assert len(get_orders(client, headers)) == 1


# ==========================================
# TEST 6: EXPIRED CONFIRMATION
# ==========================================

def test_expired_confirmation_rejected(client):

    headers, dish = prepare_cart(client)

    data = preview(client, headers)

    confirmation_id = UUID(data["confirmation_id"])

    with SessionLocal.begin() as db:

        confirmation = db.get(
            Confirmation,
            confirmation_id,
        )

        confirmation.expires_at = (
            datetime.now(timezone.utc)
            - timedelta(seconds=1)
        )

    response = place(
        client,
        headers,
        confirmation_id,
    )

    assert_rejected(response)

    assert len(get_orders(client, headers)) == 0

    assert get_cart(client, headers)["item_count"] == 1


# ==========================================
# TEST 7: CART EDIT INVALIDATES CONFIRMATION
# ==========================================

def test_cart_edit_invalidates_order_preview(client):

    headers, dish = prepare_cart(client)

    data = preview(client, headers)

    old_confirmation_id = data["confirmation_id"]

    response = client.put(
        f"/api/cart/items/{dish['dish_id']}",
        headers=headers,
        json={
            "quantity": 2,
        },
    )

    assert_success(response)

    response = place(
        client,
        headers,
        old_confirmation_id,
    )

    assert_rejected(response)

    assert len(get_orders(client, headers)) == 0

    new_preview = preview(client, headers)

    assert (
        new_preview["confirmation_id"]
        != old_confirmation_id
    )

    assert new_preview["cart"]["item_count"] == 2


# ==========================================
# TEST 8: CROSS-USER CONFIRMATION
# ==========================================

def test_cross_user_confirmation_rejected(client):

    headers_a, dish = prepare_cart(client)

    headers_b = create_test_user(
        client,
        city=dish["city"],
    )

    data = preview(client, headers_a)

    confirmation_id = data["confirmation_id"]

    response = place(
        client,
        headers_b,
        confirmation_id,
    )

    assert_rejected(response)

    assert len(get_orders(client, headers_b)) == 0

    result = assert_success(
        place(
            client,
            headers_a,
            confirmation_id,
        )
    )

    assert result["result"] == "placed"


# ==========================================
# TEST 9: DOUBLE CONFIRMATION
# ==========================================

def test_high_value_double_confirmation(client):

    dish = choose_dish()

    headers = create_test_user(
        client,
        city=dish["city"],
        budget=10000,
    )

    quantity = int(
        settings.high_value_order_threshold
        // dish["price"]
    ) + 1

    cart = add_item(
        client,
        headers,
        dish["dish_id"],
        quantity,
    )

    assert (
        float(cart["total"])
        > settings.high_value_order_threshold
    )

    assert cart["requires_extra_confirmation"] is True

    first_preview = preview(client, headers)

    first_confirmation_id = first_preview["confirmation_id"]

    first_result = assert_success(
        place(
            client,
            headers,
            first_confirmation_id,
        )
    )

    assert (
        first_result["result"]
        == "additional_confirmation_required"
    )

    assert len(get_orders(client, headers)) == 0

    second_confirmation_id = first_result["confirmation_id"]

    assert second_confirmation_id is not None

    assert second_confirmation_id != first_confirmation_id

    replay = place(
        client,
        headers,
        first_confirmation_id,
    )

    assert_rejected(replay)

    final_result = assert_success(
        place(
            client,
            headers,
            second_confirmation_id,
        )
    )

    assert final_result["result"] == "placed"

    assert len(get_orders(client, headers)) == 1

    assert get_cart(client, headers)["item_count"] == 0


# ==========================================
# TEST 10: PROFILE GUARDRAIL REVALIDATION
# ==========================================

def test_profile_change_blocks_unsafe_order(client):

    dish = choose_dish(
        Dish.allergens.contains(["peanut"])
    )

    headers = create_test_user(
        client,
        city=dish["city"],
    )

    add_item(
        client,
        headers,
        dish["dish_id"],
    )

    data = preview(client, headers)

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

    assert_success(response)

    response = place(
        client,
        headers,
        data["confirmation_id"],
    )

    assert_rejected(response)

    response = client.post(
        "/api/orders/preview",
        headers=headers,
    )

    assert_rejected(response)

    assert len(get_orders(client, headers)) == 0

    cart = get_cart(client, headers)

    assert cart["checkout_ready"] is False

    violations = {
        violation["code"]
        for violation in cart["violations"]
    }

    assert "ALLERGEN_VIOLATION" in violations


# ==========================================
# TEST 11: DELIVERY LIFECYCLE
# ==========================================

def test_order_delivery_lifecycle(client):

    headers, dish, order_id = create_order(client)

    with SessionLocal.begin() as db:

        order = db.scalar(
            select(Order)
            .where(Order.id == UUID(order_id))
            .with_for_update()
        )

        assert order is not None

        elapsed = timedelta(seconds=120)

        order.created_at -= elapsed

        order.status_updated_at -= elapsed

        history = db.scalars(
            select(OrderStatusHistory).where(
                OrderStatusHistory.order_id == order.id
            )
        ).all()

        for event in history:

            event.created_at -= elapsed

    response = client.get(
        f"/api/orders/{order_id}",
        headers=headers,
    )

    order = assert_success(response)

    assert order["status"] == "DELIVERED"

    actual_statuses = [
        event["status"]
        for event in order["status_history"]
    ]

    expected_statuses = [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]

    assert actual_statuses == expected_statuses

    assert order["can_cancel"] is False

    response = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=headers,
    )

    assert_rejected(response)


# ==========================================
# TEST 12: CANCELLATION
# ==========================================

def test_order_cancellation(client):

    headers, dish, order_id = create_order(client)

    response = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=headers,
    )

    cancelled = assert_success(response)

    assert cancelled["status"] == "CANCELLED"

    assert cancelled["cancelled_at"] is not None

    assert cancelled["can_cancel"] is False

    response = client.get(
        f"/api/orders/{order_id}",
        headers=headers,
    )

    tracked = assert_success(response)

    assert tracked["status"] == "CANCELLED"


# ==========================================
# TEST 13: ORDER OWNERSHIP ISOLATION
# ==========================================

def test_order_ownership_isolation(client):

    headers_a, dish, order_id = create_order(client)

    headers_b = create_test_user(
        client,
        city=dish["city"],
    )

    response = client.get(
        f"/api/orders/{order_id}",
        headers=headers_b,
    )

    assert_rejected(response)

    response = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=headers_b,
    )

    assert_rejected(response)

    assert len(get_orders(client, headers_b)) == 0

    response = client.get(
        f"/api/orders/{order_id}",
        headers=headers_a,
    )

    order = assert_success(response)

    assert order["order_id"] == order_id

    assert order["status"] != "CANCELLED"

    assert len(get_orders(client, headers_a)) == 1