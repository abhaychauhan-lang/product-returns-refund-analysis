"""
webapp/routers/dashboard.py
---------------------------
HTTP endpoints for serving the dashboard HTML UI, health check, filter metadata,
and sliced analytics payloads.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse

from webapp.config import TEMPLATE_PATH
from webapp.schemas import DashboardResponse, FiltersResponse, HealthResponse
from webapp.services.dashboard_service import get_dashboard_payload, get_filter_options

router = APIRouter(tags=["dashboard"])

_MONTH_PATTERN = r"^\d{4}-\d{2}$"


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def index() -> HTMLResponse:
    """Serve the interactive web dashboard HTML page."""
    if not TEMPLATE_PATH.exists():
        raise HTTPException(status_code=500, detail="Dashboard template not found.")
    return HTMLResponse(TEMPLATE_PATH.read_text(encoding="utf-8"))


@router.get("/api/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness check endpoint."""
    return HealthResponse(status="ok", project="returns-refund-analysis")


@router.get("/api/filters", response_model=FiltersResponse)
def get_filters() -> dict[str, list[str]]:
    """Return sorted slicer options derived from the cleaned warehouse."""
    return get_filter_options()


@router.get("/api/dashboard", response_model=DashboardResponse)
def get_dashboard(
    category: str = Query("All", min_length=1, max_length=100),
    reason: str = Query("All", min_length=1, max_length=100),
    channel: str = Query("All", min_length=1, max_length=100),
    start_month: Optional[str] = Query(None, pattern=_MONTH_PATTERN),
    end_month: Optional[str] = Query(None, pattern=_MONTH_PATTERN),
) -> dict:
    """Return KPI cards and analytical aggregations for the requested slice."""
    return get_dashboard_payload(
        category=category,
        reason=reason,
        channel=channel,
        start_month=start_month,
        end_month=end_month,
    )
