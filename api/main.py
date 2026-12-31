"""Create the API application.

Usage: uvicorn api.main:create_app --factory
"""

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from analytics.kpi_calculations import AnalyticsError
from api.routes import health_router, kpi_router
from retailpulse.config import load_settings
from retailpulse.logging_config import configure_logging

logger = logging.getLogger("retailpulse.api")


def _warehouse_unavailable(request: Request, error: Exception) -> JSONResponse:
    # The error can contain local paths, so it is logged and not returned.
    logger.error(
        "Warehouse unavailable",
        extra={"path": request.url.path, "reason": str(error)},
    )
    return JSONResponse(
        {"detail": "The sales data is not available right now."}, status_code=503
    )


def create_app(database: Path | None = None) -> FastAPI:
    """Create the application for ``database``, or for the configured warehouse."""
    settings = load_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="RETAILPULSE",
        summary="Read-only retail sales KPIs",
        version="0.1.0",
    )
    app.state.database = database or settings.data_dir / "retailpulse.duckdb"
    app.add_exception_handler(AnalyticsError, _warehouse_unavailable)
    app.include_router(health_router)
    app.include_router(kpi_router)
    return app
