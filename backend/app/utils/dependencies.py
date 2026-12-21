from fastapi import Depends, HTTPException, status

from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)

from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User

from app.services.auth_service import authenticate_token

from app.utils.security import AuthenticationError


bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="JWT Bearer Token",
)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = (
        Depends(bearer_scheme)
    ),
    db: Session = Depends(get_db),
) -> User:

    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing access token",
        headers={
            "WWW-Authenticate": "Bearer"
        },
    )

    if credentials is None:
        raise unauthorized

    if credentials.scheme.lower() != "bearer":
        raise unauthorized

    try:
        return authenticate_token(
            db,
            credentials.credentials,
        )

    except AuthenticationError:
        raise unauthorized