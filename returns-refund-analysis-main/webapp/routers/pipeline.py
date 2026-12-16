"""
webapp/routers/pipeline.py
--------------------------
HTTP endpoints for Data Quality auditing and on-demand ETL pipeline refresh.
"""

from __future__ import annotations

from fastapi import APIRouter

from webapp.schemas import DQAuditResponse, PipelineRefreshResponse
from webapp.services.dashboard_service import get_dq_audit_payload, refresh_etl_pipeline

router = APIRouter(prefix="/api", tags=["pipeline"])


@router.get("/dq", response_model=DQAuditResponse)
def get_dq_audit() -> dict:
    """Return data-quality summary metrics, invariant checks, and orphan returns."""
    return get_dq_audit_payload()


@router.post("/pipeline/refresh", response_model=PipelineRefreshResponse)
def refresh_pipeline() -> dict:
    """Re-run the ETL cleaning pipeline and refresh cached warehouse data."""
    return refresh_etl_pipeline()
