"""Input and result types of the planning calculation.

Prices are integer kopiyky, weights are grams, dimensions millimetres and days are whole
days. An :class:`Assignment` is one parcel at one point under one service; an
:class:`OrderOption` is a full set of assignments for an order. ``customer_kop`` is what the
customer pays (zero for store-paid orders). All models are frozen.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from parcel_routing.shared.delivery import DeliveryPayer

type Strategy = Literal["MIN_COST", "FASTEST"]
type IssueCode = Literal[
    "POINT_MISSING",
    "POINT_INACTIVE",
    "MISSING_COORDINATES",
    "MISSING_MEASUREMENTS",
    "UNKNOWN_POINT_LIMIT",
    "POINT_LIMIT_EXCEEDED",
    "NO_TARIFF_DATA",
    "NO_SERVICE",
    "NO_TARIFF_CATEGORY",
    "NO_TARIFF_PRICE",
    "NO_HANDOVER_FEE",
    "NO_ALLOWED_ASSIGNMENT",
    "DECISION_REQUIRES_REVIEW",
    "NO_COMPARABLE_TIME",
    "ALTERNATIVES_NOT_ALLOWED",
]


class PlanningModel(BaseModel):
    """Base of the planning value objects: immutable."""

    model_config = ConfigDict(frozen=True)


class ParcelInput(PlanningModel):
    id: UUID
    number: int
    weight_g: int | None = None
    length_mm: int | None = None
    width_mm: int | None = None
    height_mm: int | None = None


class Assignment(PlanningModel):
    parcel_id: UUID
    number: int
    point_id: UUID
    point_address: str | None = None
    distance_m: int | None = None
    carrier_code: str
    service_code: str
    category: str
    price_kop: int
    days: int | None
    weight_g: int | None = None
    length_mm: int | None = None
    width_mm: int | None = None
    height_mm: int | None = None
    simulated: bool = True


class OrderInput(PlanningModel):
    id: UUID
    external_order_id: str
    initial_point_id: UUID
    payer: DeliveryPayer
    allow_alternatives: bool
    parcels: tuple[ParcelInput, ...]
    allowed_point_ids: tuple[UUID, ...] | None = None
    required_point_by_parcel: dict[UUID, UUID] | None = None
    approved_customer_kop: int | None = None
    approved_days: int | None = None
    decision_needs_revalidation: bool = False
    locked_assignments: tuple[Assignment, ...] = ()


class PlanningIssue(PlanningModel):
    code: IssueCode
    parcel_id: UUID | None = None
    point_id: UUID | None = None
    carrier_code: str | None = None
    fields: tuple[str, ...] = ()


class OrderOption(PlanningModel):
    assignments: tuple[Assignment, ...]
    customer_kop: int
    days: int | None


class OrderPlan(OrderOption):
    order_id: UUID
    external_order_id: str
    options: tuple[OrderOption, ...]
    offers: tuple[Assignment, ...] = ()
    issues: tuple[PlanningIssue, ...]


class PlanTotals(PlanningModel):
    store_delivery_kop: int
    handover_kop: int
    handover_by_carrier_kop: dict[str, int]
    store_total_kop: int
    customer_total_kop: int
    complete: bool


class Baseline(PlanningModel):
    orders: tuple[OrderPlan, ...]
    totals: PlanTotals
    delta_store_kop: int | None


class TrialOption(OrderOption):
    store_batch_kop: int
    store_delta_kop: int | None
    recommendation: Literal[
        "RECOMMENDED", "MANAGER_DECISION", "NO_IMPROVEMENT", "INCOMPLETE"
    ]


class SinglePointTrialOption(TrialOption):
    point_id: UUID


class TrialResult(PlanningModel):
    order_id: UUID
    current: TrialOption
    best_single_point: TrialOption | None = None
    best_split: TrialOption | None = None
    single_point_options: tuple[SinglePointTrialOption, ...] = ()
    issues: tuple[PlanningIssue, ...] = ()


class PlanResult(PlanningModel):
    strategy: Strategy
    tariff_version: str
    orders: tuple[OrderPlan, ...]
    totals: PlanTotals
    baseline: Baseline
    coverage_warnings: tuple[PlanningIssue, ...]
    trial: TrialResult | None = None
