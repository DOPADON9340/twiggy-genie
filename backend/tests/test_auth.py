from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
import pytest

from fastapi.testclient import TestClient

from sqlalchemy import select

from app.main import app
from app.config import settings
from app.database import SessionLocal

from app.models import (
    User,
    Cart,
    Confirmation,
)

from app.utils.security import (
    decode_access_token,
    JWT_ISSUER,
    JWT_AUDIENCE,
)


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def bearer(token):
    return {
        "Authorization": f"Bearer {token}"
    }


def create_eval_user(
    client,
    diet="veg",
    allergens=None,
    budget=500,
    city="Bengaluru",
):
    response = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )

    assert response.status_code == 200
    assert set(response.json()) == {"token"}

    return response.json()["token"]


def test_signup_and_login(client):
    email = f"test-{uuid4().hex}@example.com"

    payload = {
        "name": "Test User",
        "email": email,
        "password": "StrongTestPassword123!",
        "profile": {
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanuts"],
            "budget": 500,
            "address": "Test delivery address",
        },
    }

    response = client.post(
        "/api/auth/signup",
        json=payload,
    )

    assert response.status_code == 201

    data = response.json()

    assert "password" not in data["user"]
    assert "password_hash" not in data["user"]

    assert data["profile"]["allergens"] == ["peanut"]

    user_id = UUID(data["user"]["id"])

    with SessionLocal() as db:
        user = db.get(User, user_id)

        assert user.password_hash.startswith("$argon2id$")
        assert user.password_hash != payload["password"]

        cart = db.scalar(
            select(Cart).where(
                Cart.user_id == user_id,
                Cart.kind == "personal",
            )
        )

        assert cart is not None

    login = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": payload["password"],
        },
    )

    assert login.status_code == 200

    assert decode_access_token(
        login.json()["token"]
    ) == user_id


def test_wrong_password_and_duplicate_signup(client):
    email = f"test-{uuid4().hex}@example.com"

    payload = {
        "name": "Test User",
        "email": email,
        "password": "StrongTestPassword123!",
        "profile": {
            "city": "Mumbai",
            "diet": "veg",
            "allergens": [],
            "budget": 500,
            "address": "Test address",
        },
    }

    assert client.post(
        "/api/auth/signup",
        json=payload,
    ).status_code == 201

    assert client.post(
        "/api/auth/signup",
        json=payload,
    ).status_code == 409

    response = client.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": "incorrect-password",
        },
    )

    assert response.status_code == 401


def test_eval_token_creates_fresh_users(client):
    token_a = create_eval_user(
        client,
        diet="veg",
        allergens=["peanut"],
    )

    token_b = create_eval_user(
        client,
        diet="veg",
        allergens=["peanut"],
    )

    user_a = decode_access_token(token_a)
    user_b = decode_access_token(token_b)

    assert user_a != user_b

    with SessionLocal() as db:
        assert db.get(User, user_a).is_eval_user
        assert db.get(User, user_b).is_eval_user

        assert db.get(User, user_a).password_hash is None

        cart_a = db.scalar(
            select(Cart).where(
                Cart.user_id == user_a,
                Cart.kind == "personal",
            )
        )

        cart_b = db.scalar(
            select(Cart).where(
                Cart.user_id == user_b,
                Cart.kind == "personal",
            )
        )

        assert cart_a is not None
        assert cart_b is not None
        assert cart_a.id != cart_b.id


def test_profile_isolation(client):
    token_a = create_eval_user(
        client,
        diet="jain",
        allergens=["dairy"],
        budget=300,
    )

    token_b = create_eval_user(
        client,
        diet="nonveg",
        budget=800,
    )

    profile_a = client.get(
        "/api/profile",
        headers=bearer(token_a),
    ).json()

    profile_b = client.get(
        "/api/profile",
        headers=bearer(token_b),
    ).json()

    assert profile_a["user_id"] != profile_b["user_id"]
    assert profile_a["diet"] == "jain"
    assert profile_b["diet"] == "nonveg"

    updated = client.put(
        "/api/profile",
        headers=bearer(token_a),
        json={
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanuts"],
            "budget": 600,
            "address": "Updated address",
        },
    )

    assert updated.status_code == 200
    assert updated.json()["budget"] == 600

    unchanged = client.get(
        "/api/profile",
        headers=bearer(token_b),
    ).json()

    assert unchanged["budget"] == 800
    assert unchanged["diet"] == "nonveg"


def test_missing_and_invalid_tokens(client):
    assert client.get(
        "/api/profile"
    ).status_code == 401

    assert client.get(
        "/api/profile",
        headers=bearer("invalid-token"),
    ).status_code == 401


def test_expired_token(client):
    valid_token = create_eval_user(client)

    user_id = decode_access_token(valid_token)

    now = datetime.now(timezone.utc)

    expired_token = jwt.encode(
        {
            "sub": str(user_id),
            "iat": now - timedelta(minutes=10),
            "nbf": now - timedelta(minutes=10),
            "exp": now - timedelta(minutes=5),
            "jti": str(uuid4()),
            "iss": JWT_ISSUER,
            "aud": JWT_AUDIENCE,
            "token_use": "access",
        },
        settings.jwt_secret_key,
        algorithm="HS256",
    )

    response = client.get(
        "/api/profile",
        headers=bearer(expired_token),
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "override",
    [
        {"diet": "unknown-diet"},
        {"allergens": ["unknown-allergen"]},
        {"city": "Unsupported City"},
        {"budget": -500},
    ],
)
def test_invalid_eval_profiles(client, override):
    payload = {
        "diet": "veg",
        "allergens": [],
        "city": "Bengaluru",
        "budget": 500,
    }

    payload.update(override)

    response = client.post(
        "/api/eval/token",
        json=payload,
    )

    assert response.status_code == 422


def test_profile_update_invalidates_confirmation(client):
    token = create_eval_user(client)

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
            total=200,
            snapshot={},
            expires_at=(
                datetime.now(timezone.utc)
                + timedelta(minutes=5)
            ),
        )

        db.add(confirmation)
        db.flush()

        confirmation_id = confirmation.id

    response = client.put(
        "/api/profile",
        headers=bearer(token),
        json={
            "city": "Bengaluru",
            "address": "Updated test address",
            "diet": "jain",
            "allergens": ["dairy"],
            "budget": 500,
        },
    )

    assert response.status_code == 200

    with SessionLocal() as db:
        confirmation = db.get(
            Confirmation,
            confirmation_id,
        )

        assert confirmation.invalidated_at is not None
