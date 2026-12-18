"""API input and output models."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, computed_field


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


class AskContextIn(BaseModel):
    dwelling_over_2_years: bool | None = None
    usage: Literal["residential", "professional"] | None = None


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    context: AskContextIn = Field(default_factory=AskContextIn)


class SourceOut(BaseModel):
    kind: str
    ref: str
    label: str
    detail: str | None = None


class ToolCallOut(BaseModel):
    name: str
    arguments: dict


class AskResponse(BaseModel):
    answer: str
    sources: list[SourceOut]
    warnings: list[str]
    missing_context: list[str]
    grounded: bool
    tool_calls: list[ToolCallOut]
    model: str
    tokens: int
    latency_ms: int


class AgreementOut(BaseModel):
    supplier: str
    active: bool
    discount_pct: float
    end_date: date
    in_force: bool


class QuoteLineOut(BaseModel):
    position: int
    designation: str
    tariff_ref: str | None


class QuoteOut(BaseModel):
    number: str
    number_source: str
    date: date | None
    date_source: str | None
    client: str
    client_kind: str
    city: str | None
    amount_ht: float | None
    amount_source: str | None
    vat_rate: float | None
    vat_source: str | None
    rge_mentioned: bool
    status: str | None
    status_source: str | None
    reminders: int
    remark: str | None
    excel_row: int
    lines: list[QuoteLineOut]
    anomalies: list[str]


class QuoteListOut(BaseModel):
    total: int
    items: list[QuoteOut]


class AnomalyCountOut(BaseModel):
    code: str
    count: int
    quotes: list[str]


class ExcludedRowOut(BaseModel):
    excel_row: int
    number: str
    kind: Literal["doublon", "rejet"]
    reason: str


class QuoteGroupOut(BaseModel):
    count: int
    amount_ht: float


class RateOut(BaseModel):
    rate: float | None
    signed: int
    base: int


class KpisOut(BaseModel):
    quotes: int
    signed: QuoteGroupOut
    lost: QuoteGroupOut
    open: QuoteGroupOut
    to_qualify: QuoteGroupOut
    signature_rate_decided: RateOut
    signature_rate_with_status: RateOut
    suspected_duplicates: int
    quotes_without_amount: int


class MonthOut(BaseModel):
    month: int
    label: str
    quotes: int
    signed: int
    signed_amount_ht: float


class MonthlyRevenueOut(BaseModel):
    year: int
    months: list[MonthOut]
    quotes_without_date: int


class InstallOut(BaseModel):
    date: date
    day_source: str
    team: list[str]
    client: str
    city: str | None
    work: str | None
    tariff_ref: str | None
    planned_hours: float
    actual_hours: float | None
    note: str | None
    excel_row: int


class WeekInstallsOut(BaseModel):
    year: int
    week: int
    start: date
    end: date
    installs: list[InstallOut]
    planned_hours: float


class ClientReconciliationOut(BaseModel):
    client: str
    signed_ht: float
    invoiced: float
    invoices: int
    gap: float


class ReconciliationOut(BaseModel):
    signed_ht: float
    invoiced: float
    invoices: int
    collected: float
    collected_entries: int
    clients: list[ClientReconciliationOut]


class InstallHoursOut(BaseModel):
    installs: int
    planned_hours: float
    with_actual: int
    missing_actual: int
    planned_hours_with_actual: float
    actual_hours: float
    gap_hours: float
    overruns: int
    overrun_hours: float


class FlaggedEntryOut(BaseModel):
    line: int
    journal: str
    piece_ref: str | None
    label: str
    debit: float | None
    credit: float | None


class EntryAnomalyOut(BaseModel):
    code: str
    count: int
    entries: list[FlaggedEntryOut]


class RejectedEntryOut(BaseModel):
    line: int
    reason: str


class AccountingQualityOut(BaseModel):
    entries: int
    entries_with_anomaly: int
    anomalies: list[EntryAnomalyOut]
    rejected: list[RejectedEntryOut]


class AlertOut(BaseModel):
    rule: str
    ref: str
    message: str
    facts: dict[str, Any]


class AlertGroupOut(BaseModel):
    rule: str
    label: str
    count: int
    alerts: list[AlertOut]


class AlertsOut(BaseModel):
    date: date
    total: int
    groups: list[AlertGroupOut]
    unavailable_sources: list[str]


class QuoteQualityOut(BaseModel):
    quotes: int
    quotes_without_anomaly: int
    anomalies: list[AnomalyCountOut]
    excluded_rows: list[ExcludedRowOut]


class InvoiceLineOut(BaseModel):
    position: int
    ref: str
    designation: str | None
    quantity: float | None
    unit_price_ht: float | None
    line_total: float | None
    tariff_ref: str | None
    tariff_price: float | None
    gap_pct: float | None


class InvoiceAnomalyOut(BaseModel):
    code: str
    detail: str


class InvoiceOut(BaseModel):
    file_id: str
    reader: str
    supplier: str | None
    number: str | None
    date: date | None
    total_ht: float | None
    vat_rate: float | None
    vat: float | None
    total_ttc: float | None
    computed_total_ht: float | None
    notes: list[str]
    lines: list[InvoiceLineOut]
    anomalies: list[InvoiceAnomalyOut]


class ReaderScoreOut(BaseModel):
    family: str
    correct: int
    fields: int


class ReaderComparisonOut(BaseModel):
    reader: str
    correct: int
    fields: int
    mean_seconds: float | None
    families: list[ReaderScoreOut]


class InvoicesOut(BaseModel):
    invoices: list[InvoiceOut]
    comparison: list[ReaderComparisonOut]


class OldQuoteLineOut(BaseModel):
    position: int
    quantity: float | None
    label: str
    amount_ht: float | None


class OldQuoteOut(BaseModel):
    file_name: str
    number: str | None
    canonical_number: str | None
    client: str | None
    city: str | None
    total_ht: float | None
    vat_rate: float | None
    vat: float | None
    total_ttc: float | None
    computed_total_ht: float
    install_label: str | None
    install_amount: float | None
    certificate_missing: bool
    lines: list[OldQuoteLineOut]
    anomalies: list[InvoiceAnomalyOut]


class OldQuotesOut(BaseModel):
    quotes: list[OldQuoteOut]


class PreQuoteCreate(BaseModel):
    note: str = Field(min_length=1, max_length=3000)


class PreQuoteContextIn(BaseModel):
    dwelling_over_2_years: bool | None = None
    usage: Literal["residential", "professional"] | None = None
    floor_without_lift: bool = False
    full_removal: bool = False
    city_centre: bool = False


class PreQuoteLineIn(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    ref: str | None = Field(default=None, max_length=50)
    quantity: float | None = None


class PreQuoteInput(BaseModel):
    client: str | None = Field(default=None, max_length=200)
    context: PreQuoteContextIn
    lines: list[PreQuoteLineIn] = Field(default_factory=list, max_length=30)
    questions: list[str] = Field(default_factory=list, max_length=30)


class PreQuoteOut(BaseModel):
    id: int
    created_at: datetime
    status: Literal["brouillon", "valide"]
    client: str | None
    note: str
    input: PreQuoteInput
    pricing: dict[str, Any]
    model: str | None
    duration_ms: int | None
    validated_at: datetime | None


class PreQuoteSummaryOut(BaseModel):
    id: int
    created_at: datetime
    status: Literal["brouillon", "valide"]
    client: str | None
    total_ht: float | None
    total_ttc: float | None
    complete: bool


class LoginRequest(BaseModel):
    user: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class TranscriptionOut(BaseModel):
    text: str


class SessionOut(BaseModel):
    user: str
