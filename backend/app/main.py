import asyncio

from contextlib import (
    asynccontextmanager,
    suppress,
)

from fastapi import FastAPI, Request

from fastapi.middleware.cors import CORSMiddleware

from fastapi.exceptions import RequestValidationError

from fastapi.responses import JSONResponse

from app.config import settings

from app.routes.auth import router as auth_router

from app.routes.commerce import router as commerce_router

from app.routes.orders import router as orders_router

from app.services.commerce import CommerceError

from app.simulator.order_simulator import (
    run_order_simulator,
)


# ========================================================
# APPLICATION LIFESPAN
# ========================================================

@asynccontextmanager
async def lifespan(app: FastAPI):

    simulator_task = asyncio.create_task(
        run_order_simulator()
    )

    try:

        yield

    finally:

        simulator_task.cancel()

        with suppress(asyncio.CancelledError):

            await simulator_task


# ========================================================
# FASTAPI APPLICATION
# ========================================================

app = FastAPI(
    title="Twiggy Genie API",

    description=(
        "AI-powered food ordering platform "
        "with secure MCP integration"
    ),

    version="1.0.0",

    lifespan=lifespan,
)


# ========================================================
# CORS CONFIGURATION
# ========================================================

app.add_middleware(
    CORSMiddleware,

    allow_origins=list({
        "http://localhost:5173",

        "http://127.0.0.1:5173",

        settings.frontend_url.rstrip("/"),
    }),

    allow_credentials=False,

    allow_methods=["*"],

    allow_headers=["*"],
)


# ========================================================
# VALIDATION ERRORS
# ========================================================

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

        content={
            "detail": errors
        },
    )


# ========================================================
# COMMERCE ERRORS
# ========================================================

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
                    violation.model_dump(
                        mode="json"
                    )
                    for violation in exc.violations
                ],
            }
        },
    )


# ========================================================
# REGISTER ROUTERS
# ========================================================

app.include_router(auth_router)

app.include_router(commerce_router)

app.include_router(orders_router)


# ========================================================
# SYSTEM ENDPOINTS
# ========================================================

@app.get("/", tags=["System"])
def root():

    return {
        "name": "Twiggy Genie",

        "version": "1.0.0",

        "status": "running",

        "message": "Welcome to Twiggy Genie API",
    }


@app.get("/api/health", tags=["System"])
def health_check():

    return {
        "status": "healthy",

        "service": "twiggy-commerce-api",
    }