import asyncio
from app.routes.chat import router as chat_router
from contextlib import asynccontextmanager, suppress
from app.routes.tracking import router as tracking_router
from fastapi import FastAPI, Request

from fastapi.middleware.cors import CORSMiddleware

from fastapi.exceptions import RequestValidationError

from fastapi.responses import JSONResponse

from app.config import settings

from app.routes.auth import router as auth_router

from app.routes.commerce import (
    router as commerce_router,
)

from app.routes.orders import (
    router as orders_router,
)

from app.services.commerce import CommerceError

from app.simulator.order_simulator import (
    run_order_simulator,
)

from app.mcp_server.server import (
    create_mcp_server,
)



# ==================================================
# APPLICATION LIFESPAN
# ==================================================


@asynccontextmanager
async def lifespan(app: FastAPI):

    # Create a new server during each startup.
    # This also supports repeated pytest lifespans.
    mcp_server = create_mcp_server()

    app.state.mcp_http_app = (
        mcp_server.streamable_http_app()
    )

    try:

        async with mcp_server.session_manager.run():

            simulator_task = asyncio.create_task(
                run_order_simulator()
            )

            try:
                yield

            finally:

                simulator_task.cancel()

                with suppress(asyncio.CancelledError):
                    await simulator_task

    finally:

        app.state.mcp_http_app = None


# ==================================================
# FASTAPI APPLICATION
# ==================================================


app = FastAPI(
    title="Twiggy Genie API",

    description=(
        "AI-powered food ordering platform "
        "with secure MCP integration"
    ),

    version="1.0.0",

    lifespan=lifespan,
)


# ==================================================
# CORS
# ==================================================


app.add_middleware(
    CORSMiddleware,

    allow_origins=list({
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:6274",
        "http://127.0.0.1:6274",
        settings.frontend_url.rstrip("/"),
    }),

    allow_credentials=False,

    allow_methods=["*"],

    allow_headers=["*"],

    expose_headers=[
        "Mcp-Session-Id",
        "MCP-Protocol-Version",
        "WWW-Authenticate",
    ],
)


# ==================================================
# VALIDATION ERROR HANDLER
# ==================================================


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
):

    errors = [
        {
            "loc": list(error["loc"]),
            "msg": error["msg"],
            "type": error["type"],
        }
        for error in exc.errors()
    ]

    return JSONResponse(
        status_code=422,
        content={"detail": errors},
    )


# ==================================================
# COMMERCE ERROR HANDLER
# ==================================================


@app.exception_handler(CommerceError)
async def commerce_exception_handler(
    request: Request,
    exc: CommerceError,
):

    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": {
                "code": exc.code,
                "message": exc.message,
                "violations": [
                    violation.model_dump(mode="json")
                    for violation in exc.violations
                ],
            },
        },
    )


# ==================================================
# REST API ROUTERS
# ==================================================


app.include_router(auth_router)

app.include_router(commerce_router)

app.include_router(orders_router)

app.include_router(chat_router)

# ==================================================
# SYSTEM ROUTES
# ==================================================


@app.get("/", tags=["System"])
def root():

    return {
        "name": "Twiggy Genie",
        "version": "1.0.0",
        "status": "running",
        "mcp_endpoint": "/mcp",
    }


@app.get("/api/health", tags=["System"])
def health_check():

    return {
        "status": "healthy",
        "service": "twiggy-commerce-api",
        "mcp_endpoint": "/mcp",
    }


# ==================================================
# MCP ASGI GATEWAY
# ==================================================


async def mcp_dispatch(
    scope,
    receive,
    send,
):

    mcp_app = getattr(
        app.state,
        "mcp_http_app",
        None,
    )

    if mcp_app is None:

        response = JSONResponse(
            status_code=503,
            content={
                "detail": "MCP server is not ready",
            },
        )

        await response(
            scope,
            receive,
            send,
        )

        return

    await mcp_app(
        scope,
        receive,
        send,
    )


# Important: this mount must remain after
# all FastAPI routes have been registered.
app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(orders_router)
app.include_router(chat_router)
app.include_router(tracking_router)
app.mount(
    "/",
    mcp_dispatch,
    name="mcp",
)