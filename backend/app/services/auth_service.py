from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User, Profile, Cart

from app.utils.security import (
    AuthenticationError,
    DUMMY_PASSWORD_HASH,
    decode_access_token,
    verify_password,
)


def create_user_with_profile(
    db: Session,
    *,
    name: str,
    email: str,
    password_hash: str | None,
    profile_data: dict,
    is_eval_user: bool = False,
):
    user = User(
        name=name.strip(),
        email=email.strip().casefold(),
        password_hash=password_hash,
        is_active=True,
        is_eval_user=is_eval_user,
    )

    db.add(user)

    # Generate the user's UUID before creating related records.
    db.flush()

    profile = Profile(
        user_id=user.id,
        **profile_data,
    )

    cart = Cart(
        user_id=user.id,
        kind="personal",
        version=1,
    )

    db.add_all([profile, cart])

    db.flush()

    return user, profile


def authenticate_credentials(
    db: Session,
    email: str,
    password: str,
) -> User:
    normalized_email = email.strip().casefold()

    user = db.scalar(
        select(User).where(
            User.email == normalized_email
        )
    )

    stored_hash = (
        user.password_hash
        if user and user.password_hash
        else DUMMY_PASSWORD_HASH
    )

    password_valid = verify_password(
        password,
        stored_hash,
    )

    if (
        not user
        or not user.is_active
        or user.is_eval_user
        or not user.password_hash
        or not password_valid
    ):
        raise AuthenticationError(
            "Invalid email or password"
        )

    return user


def authenticate_token(
    db: Session,
    token: str,
) -> User:
    user_id = decode_access_token(token)

    user = db.get(User, user_id)

    if not user or not user.is_active:
        raise AuthenticationError(
            "Invalid or inactive account"
        )

    return user


def get_user_profile(
    db: Session,
    user_id,
) -> Profile | None:
    return db.scalar(
        select(Profile).where(
            Profile.user_id == user_id
        )
    )
