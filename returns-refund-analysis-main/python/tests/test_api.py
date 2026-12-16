"""
test_api.py
-----------
End-to-end tests for the refactored FastAPI backend routes, request validation,
filtering logic, DQ audit endpoint, and error handlers.
"""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from webapp.app import app  # noqa: E402
from webapp.config import MissingDatasetError  # noqa: E402
from webapp.services import warehouse  # noqa: E402

client = TestClient(app)


def test_health_and_home_page() -> None:
    """GET /api/health and GET / return expected status and dashboard HTML."""
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "project": "returns-refund-analysis"}

    home = client.get("/")
    assert home.status_code == 200
    assert "Product Returns &amp; Refund Analysis" in home.text
    assert "Executive Overview" in home.text


def test_filters_endpoint() -> None:
    """GET /api/filters returns sorted categories, reasons, channels, and months."""
    resp = client.get("/api/filters")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["categories"]) == 7
    assert "Apparel & Footwear" in data["categories"]
    assert len(data["reasons"]) == 8
    assert set(data["channels"]) == {"Marketplace", "Mobile App", "Web"}
    assert data["months"][0] == "2024-01"


def test_dashboard_unfiltered_kpis_match_baseline() -> None:
    """Unfiltered /api/dashboard preserves exact project headline KPIs."""
    resp = client.get("/api/dashboard")
    assert resp.status_code == 200
    payload = resp.json()
    kpis = payload["kpis"]

    assert kpis["total_orders"] == 5000
    assert kpis["units_sold"] == 19094
    assert kpis["units_returned"] == 1735
    assert kpis["return_events"] == 1329
    assert kpis["return_rate_pct"] == 9.09
    assert kpis["gross_revenue"] == 166973998.65
    assert kpis["total_refund"] == 17833780.26
    assert kpis["avg_refund"] == 13418.95
    assert kpis["refund_pct_rev"] == 10.68
    assert kpis["top_reason"] == "Size/Fit"
    assert kpis["orphan_count"] == 34
    assert kpis["orphan_refund_exposure"] == 350468.60

    assert len(payload["categories"]) == 7
    assert len(payload["top_products_rate"]) == 10
    assert len(payload["top_products_refund"]) == 5
    assert len(payload["all_products"]) == 50


def test_dashboard_filtered_and_empty_slices() -> None:
    """Slicers by category, channel, reason, and month range behave accurately."""
    cat_resp = client.get("/api/dashboard?category=Apparel%20%26%20Footwear")
    assert cat_resp.status_code == 200
    cat_data = cat_resp.json()
    assert len(cat_data["categories"]) == 1
    assert cat_data["categories"][0]["category"] == "Apparel & Footwear"
    assert cat_data["kpis"]["return_rate_pct"] == 17.18

    # Inverted date range returns zeroed KPIs gracefully instead of crashing
    empty_resp = client.get("/api/dashboard?start_month=2025-12&end_month=2024-01")
    assert empty_resp.status_code == 200
    empty_data = empty_resp.json()
    assert empty_data["kpis"]["units_sold"] == 0
    assert empty_data["kpis"]["return_rate_pct"] == 0.0
    assert empty_data["kpis"]["top_reason"] == "N/A"


def test_dashboard_invalid_month_validation() -> None:
    """Malformed start_month or end_month query parameter returns HTTP 422."""
    bad_resp = client.get("/api/dashboard?start_month=2024/01")
    assert bad_resp.status_code == 422


def test_dq_audit_endpoint() -> None:
    """GET /api/dq returns passing invariant checks and 34 quarantined orphans."""
    resp = client.get("/api/dq")
    assert resp.status_code == 200
    data = resp.json()
    assert data["all_passed"] is True
    assert len(data["checks"]) == 10
    assert len(data["orphans"]) == 34
    assert data["summary"]["matched_returns_rows"] == 1329


def test_missing_dataset_returns_503(monkeypatch) -> None:
    """MissingDatasetError propagates cleanly to HTTP 503 JSON error handler."""
    def _raise_missing(*_args, **_kwargs):
        raise MissingDatasetError("Simulated missing cleaned data")

    monkeypatch.setattr("webapp.services.dashboard_service.load_warehouse", _raise_missing)
    warehouse.clear_warehouse_cache()
    resp = client.get("/api/filters")
    assert resp.status_code == 503
    assert "Simulated missing cleaned data" in resp.json()["detail"]
