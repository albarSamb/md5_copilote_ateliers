"""API input and output models."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, computed_field


class HealthStatus(BaseModel):
    postgres: bool
    neo4j: bool

    @computed_field
    @property
    def status(self) -> Literal["ok", "degraded"]:
        return "ok" if self.postgres and self.neo4j else "degraded"


class KeepaliveResult(BaseModel):
    heartbeat_at: str


class ProductOut(BaseModel):
    ref: str
    designation: str | None
    dimensions: str | None
    category: str
    supplier: str
    purchase_price_ht: float | None
    margin_coef: float | None
    base_sale_price_ht: float | None
    install_hours: float | None
    hourly_rate_ht: float | None
    perf_value: float | None
    perf_indicator: str | None
    source: str | None


class VatOut(BaseModel):
    product_ref: str
    category: str
    perf_indicator: str | None
    perf_value: float | None
    rate: float
    rule_code: str
    rule_label: str | None
    mention: str | None
    source: str | None
    warnings: list[str]


class AgreementOut(BaseModel):
    supplier: str
    active: bool
    discount_pct: float
    end_date: date
    in_force: bool
