from fastapi import FastAPI, Request

from fastapi.middleware.cors import CORSMiddleware

from fastapi.exceptions import RequestValidationError

from fastapi.responses import JSONResponse

from app.config import settings

from app.routes.auth import router as auth_router


app = FastAPI(
    title="Twiggy Genie API",
    description=(
        "AI-powered food ordering platform "
        "with secure MCP integration"
    ),
    version="1.0.0",
)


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


# Prevent validation errors from returning raw password inputs.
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


app.include_router(auth_router)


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
