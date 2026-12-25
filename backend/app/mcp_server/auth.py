from uuid import UUID

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from mcp.server.auth.provider import (
    AccessToken,
    TokenVerifier,
)

from mcp.server.auth.middleware.auth_context import (
    get_access_token,
)

from mcp.server.fastmcp.exceptions import ToolError

from app.database import SessionLocal
from app.services.auth_service import authenticate_token
from app.utils.security import AuthenticationError


MCP_SCOPE = "twiggy:commerce"


def verify_user_token(token: str):
    """
    Reuse the existing JWT verification and
    active-user validation.
    """

    try:
        with SessionLocal() as db:

            user = authenticate_token(
                db,
                token,
            )

            return AccessToken(
                token=token,
                client_id=str(user.id),
                scopes=[MCP_SCOPE],
            )

    except (AuthenticationError, HTTPException):
        return None


class TwiggyTokenVerifier(TokenVerifier):

    async def verify_token(
        self,
        token: str,
    ) -> AccessToken | None:

        return await run_in_threadpool(
            verify_user_token,
            token,
        )


def get_authenticated_user_id() -> UUID:
    """
    Resolve the authenticated user from the
    MCP request context.

    Never trust a user_id supplied by the model.
    """

    access_token = get_access_token()

    if access_token is None:
        raise ToolError("Authentication required")

    if MCP_SCOPE not in access_token.scopes:
        raise ToolError("Insufficient permissions")

    try:
        return UUID(access_token.client_id)

    except ValueError:
        raise ToolError("Invalid authenticated identity")