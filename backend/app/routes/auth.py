from datetime import datetime, timezone
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status,
)

from sqlalchemy import select, update, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db

from app.models import (
    User,
    Profile,
    CartItem,
    Confirmation,
)

from app.schemas.auth import (
    SignupInput,
    LoginInput,
    ProfileInput,
    ProfileResponse,
    UserResponse,
    AccountResponse,
    AuthResponse,
    EvalTokenInput,
    EvalTokenResponse,
)

from app.services.auth_service import (
    create_user_with_profile,
    authenticate_credentials,
    get_user_profile,
)

from app.utils.security import (
    AuthenticationError,
    create_access_token,
    hash_password,
)

from app.utils.dependencies import get_current_user


router = APIRouter(prefix="/api")


def require_profile(
    db: Session,
    user: User,
) -> Profile:
    profile = get_user_profile(db, user.id)

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="Profile not found",
        )

    return profile


def build_auth_response(
    user: User,
    profile: Profile,
) -> AuthResponse:
    return AuthResponse(
        token=create_access_token(user.id),
        token_type="bearer",
        user=UserResponse.model_validate(user),
        profile=ProfileResponse.model_validate(profile),
    )


# =========================================================
# 1. USER SIGNUP
# =========================================================

@router.post(
    "/auth/signup",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Authentication"],
)
def signup(
    payload: SignupInput,
    db: Session = Depends(get_db),
):
    if not payload.name.strip():
        raise HTTPException(
            status_code=422,
            detail="Name cannot be empty",
        )

    try:
        user, profile = create_user_with_profile(
            db,
            name=payload.name,
            email=str(payload.email),
            password_hash=hash_password(
                payload.password.get_secret_value()
            ),
            profile_data=payload.profile.model_dump(),
        )

        db.commit()

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Unable to register with these account details",
        )

    return build_auth_response(
        user,
        profile,
    )


# =========================================================
# 2. USER LOGIN
# =========================================================

@router.post(
    "/auth/login",
    response_model=AuthResponse,
    tags=["Authentication"],
)
def login(
    payload: LoginInput,
    db: Session = Depends(get_db),
):
    try:
        user = authenticate_credentials(
            db,
            email=str(payload.email),
            password=payload.password.get_secret_value(),
        )

    except AuthenticationError:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password",
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )

    profile = require_profile(db, user)

    return build_auth_response(
        user,
        profile,
    )


# =========================================================
# 3. AUTHENTICATED ACCOUNT
# =========================================================

@router.get(
    "/auth/me",
    response_model=AccountResponse,
    tags=["Authentication"],
)
def get_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = require_profile(
        db,
        current_user,
    )

    return AccountResponse(
        user=UserResponse.model_validate(
            current_user
        ),
        profile=ProfileResponse.model_validate(
            profile
        ),
    )


# =========================================================
# 4. GET PROFILE
# =========================================================

@router.get(
    "/profile",
    response_model=ProfileResponse,
    tags=["Profile"],
)
def read_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return require_profile(
        db,
        current_user,
    )


# =========================================================
# 5. UPDATE PROFILE
# =========================================================

@router.put(
    "/profile",
    response_model=ProfileResponse,
    tags=["Profile"],
)
def update_profile(
    payload: ProfileInput,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = db.scalar(
        select(Profile)
        .where(
            Profile.user_id == current_user.id
        )
        .with_for_update()
    )

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="Profile not found",
        )

    for field, value in payload.model_dump().items():
        setattr(profile, field, value)

    # Find group or personal carts containing this user's items.
    affected_cart_ids = (
        select(CartItem.cart_id)
        .where(
            CartItem.added_by_user_id == current_user.id
        )
    )

    # A profile update invalidates outstanding confirmations.
    # The cart must be reviewed under the updated restrictions.
    db.execute(
        update(Confirmation)
        .where(
            or_(
                Confirmation.user_id == current_user.id,
                Confirmation.cart_id.in_(affected_cart_ids),
            ),
            Confirmation.consumed_at.is_(None),
            Confirmation.invalidated_at.is_(None),
        )
        .values(
            invalidated_at=datetime.now(timezone.utc)
        )
    )

    db.commit()
    db.refresh(profile)

    return profile


# =========================================================
# 6. MANDATORY EVALUATION TOKEN ENDPOINT
# =========================================================

@router.post(
    "/eval/token",
    response_model=EvalTokenResponse,
    tags=["Evaluation"],
)
def create_eval_token(
    payload: EvalTokenInput,
    db: Session = Depends(get_db),
):
    evaluation_id = uuid4().hex

    profile_data = {
        **payload.model_dump(),
        "address": f"Evaluation address, {payload.city}",
        "lat": None,
        "lng": None,
    }

    user, _ = create_user_with_profile(
        db,
        name="Evaluation User",
        email=f"eval-{evaluation_id}@twiggy.invalid",
        password_hash=None,
        profile_data=profile_data,
        is_eval_user=True,
    )

    db.commit()

    return EvalTokenResponse(
        token=create_access_token(user.id)
    )
