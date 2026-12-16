"""
webapp/app.py
-------------
FastAPI application factory and Uvicorn entrypoint for the Product Returns &
Refund Analysis interactive web dashboard.

Run locally:
    python webapp/app.py
    # or: uvicorn webapp.app:app --reload
Then open:
    http://127.0.0.1:8000
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from webapp.config import (  # noqa: E402
    APP_DESCRIPTION,
    APP_TITLE,
    APP_VERSION,
    DataValidationError,
    MissingDatasetError,
    ReturnsAnalysisError,
    get_logger,
)
from webapp.routers.dashboard import router as dashboard_router  # noqa: E402
from webapp.routers.pipeline import router as pipeline_router  # noqa: E402

logger = get_logger(__name__)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    application = FastAPI(
        title=APP_TITLE,
        description=APP_DESCRIPTION,
        version=APP_VERSION,
    )

    @application.exception_handler(MissingDatasetError)
    async def missing_dataset_handler(_request: Request, exc: MissingDatasetError) -> JSONResponse:
        logger.error("Missing dataset error: %s", exc)
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @application.exception_handler(DataValidationError)
    async def data_validation_handler(_request: Request, exc: DataValidationError) -> JSONResponse:
        logger.warning("Data validation error: %s", exc)
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @application.exception_handler(ReturnsAnalysisError)
    async def domain_error_handler(_request: Request, exc: ReturnsAnalysisError) -> JSONResponse:
        logger.error("Application error: %s", exc)
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    application.include_router(dashboard_router)
    application.include_router(pipeline_router)
    return application


app = create_app()


if __name__ == "__main__":
    host = os.getenv("DASHBOARD_HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
