"""FastAPI application factory for the Alpha Research Dashboard.

Phase 1.0 — Task 1.11: Alpha Research Dashboard.

Creates and configures the FastAPI app with all API routes, CORS,
and exception handling. The API is a thin layer over the existing
Research Engine components — it does not rewrite execution, accounting,
or registry logic.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .deps import get_catalog, get_registry
from .routes import health, overview, datasets, runs, backtest, compare, run_detail
from .schemas import ErrorResponse
from vexora.quant.backtest.research.registry import RunNotFoundError


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title="Vexora Lab — Alpha Research Dashboard",
        version="1.0.0",
        description=(
            "Local historical research workflow: backtesting, "
            "walk-forward validation, experiment registry, and "
            "performance analytics for USD-M futures."
        ),
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )

    # --- CORS: allow only the local Vite dev origin ---
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    # --- Global exception handler for clean error responses ---
    @app.exception_handler(ValueError)
    async def value_error_handler(request, exc: ValueError):
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=400,
            content=ErrorResponse(
                error="invalid_request",
                message=str(exc),
            ).model_dump(),
        )

    @app.exception_handler(FileNotFoundError)
    async def not_found_handler(request, exc: FileNotFoundError):
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=404,
            content=ErrorResponse(
                error="not_found",
                message=str(exc),
            ).model_dump(),
        )

    @app.exception_handler(FileExistsError)
    async def conflict_handler(request, exc: FileExistsError):
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=409,
            content=ErrorResponse(
                error="conflict",
                message=str(exc),
            ).model_dump(),
        )

    @app.exception_handler(RunNotFoundError)
    async def run_not_found_handler(request, exc: RunNotFoundError):
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=404,
            content=ErrorResponse(
                error="not_found",
                message=str(exc),
            ).model_dump(),
        )

    # --- Routers ---
    app.include_router(health.router, prefix="/api")
    app.include_router(overview.router, prefix="/api")
    app.include_router(datasets.router, prefix="/api")
    app.include_router(runs.router, prefix="/api")
    app.include_router(backtest.router, prefix="/api")
    app.include_router(compare.router, prefix="/api")
    app.include_router(run_detail.router, prefix="/api")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000, reload=True)
