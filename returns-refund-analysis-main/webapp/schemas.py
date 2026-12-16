"""
webapp/schemas.py
-----------------
Pydantic request/response schemas for the FastAPI analytics and DQ API.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = Field(..., examples=["ok"])
    project: str = Field(..., examples=["returns-refund-analysis"])


class FiltersResponse(BaseModel):
    categories: list[str]
    reasons: list[str]
    channels: list[str]
    months: list[str]


class DashboardKPIs(BaseModel):
    total_orders: int
    units_sold: int
    units_returned: int
    return_events: int
    return_rate_pct: float
    gross_revenue: float
    total_refund: float
    avg_refund: float
    refund_pct_rev: float
    top_reason: str
    orphan_count: int
    orphan_refund_exposure: float


class CategoryMetric(BaseModel):
    category: str
    product_count: int
    units_sold: int
    units_returned: int
    gross_revenue: float
    total_refund: float
    return_events: int
    return_rate_pct: float
    refund_pct_rev: float


class ProductMetric(BaseModel):
    product_id: str
    product_name: str
    category: str
    sub_category: Optional[str] = None
    brand: Optional[str] = None
    units_sold: int
    gross_revenue: float
    units_returned: int
    total_refund: float
    return_events: int
    return_rate_pct: float


class ReasonMetric(BaseModel):
    return_reason: str
    reason_category: str
    is_controllable: int
    return_events: int
    units_returned: int
    total_refund: float
    share_pct: float


class MonthlyMetric(BaseModel):
    year_month: str
    units_sold: int
    gross_revenue: float
    units_returned: int
    total_refund: float
    return_events: int
    return_rate_pct: float
    refund_mom_pct: Optional[float] = None


class ChannelMetric(BaseModel):
    channel: str
    units_sold: int
    gross_revenue: float
    units_returned: int
    total_refund: float
    return_rate_pct: float


class DashboardResponse(BaseModel):
    kpis: DashboardKPIs
    categories: list[CategoryMetric]
    top_products_rate: list[ProductMetric]
    top_products_refund: list[ProductMetric]
    all_products: list[ProductMetric]
    reasons: list[ReasonMetric]
    monthly: list[MonthlyMetric]
    channels: list[ChannelMetric]


class DQCheckItem(BaseModel):
    check: str
    status: str
    detail: str


class DQAuditResponse(BaseModel):
    summary: dict[str, Any]
    checks: list[DQCheckItem]
    all_passed: bool
    orphans: list[dict[str, Any]]


class PipelineRefreshResponse(BaseModel):
    status: str
    all_checks_passed: bool
    metrics: dict[str, Any]
