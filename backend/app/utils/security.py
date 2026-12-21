import secrets

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt

from pwdlib import PasswordHash

from app.config import settings


JWT_ALGORITHM = "HS256"
JWT_ISSUER = "twiggy-genie"
JWT_AUDIENCE = "twiggy-api"


if settings.jwt_algorithm != JWT_ALGORITHM:
    raise RuntimeError(
        "Twiggy Genie requires HS256"
    )

if len(settings.jwt_secret_key.encode("utf-8")) < 32:
    raise RuntimeError(
        "JWT_SECRET_KEY must be at least 32 bytes"
    )

if settings.access_token_expire_minutes <= 0:
    raise RuntimeError(
        "Access token expiration must be positive"
    )


password_hasher = PasswordHash.recommended()

# Prevent obvious timing differences for unknown accounts.
DUMMY_PASSWORD_HASH = password_hasher.hash(
    secrets.token_urlsafe(32)
)


class AuthenticationError(Exception):
    pass


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(
    password: str,
    stored_hash: str,
) -> bool:
    return password_hasher.verify(
        password,
        stored_hash,
    )


def create_access_token(user_id: UUID) -> str:
    now = datetime.now(timezone.utc)

    expiration = now + timedelta(
        minutes=settings.access_token_expire_minutes
    )

    payload = {
        "sub": str(user_id),
        "iat": now,
        "nbf": now,
        "exp": expiration,
        "jti": str(uuid4()),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "token_use": "access",
    }

    return jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> UUID:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={
                "require": [
                    "sub",
                    "iat",
                    "nbf",
                    "exp",
                    "jti",
                    "iss",
                    "aud",
                    "token_use",
                ]
            },
        )

        if payload["token_use"] != "access":
            raise AuthenticationError(
                "Invalid token type"
            )

        return UUID(payload["sub"])

    except (
        jwt.InvalidTokenError,
        ValueError,
        TypeError,
        KeyError,
    ) as error:
        raise AuthenticationError(
            "Invalid or expired access token"
        ) from error
