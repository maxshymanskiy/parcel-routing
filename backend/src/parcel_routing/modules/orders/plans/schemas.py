"""Request and response bodies of the batch planning API.

Every request that changes or confirms a plan carries the batch ``revision`` it was
based on, and most also the ``token`` of the reviewed plan.
"""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, StrictBool, model_validator

from parcel_routing.modules.planning.schemas import TrialOption

type Revision = Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]
type DecisionKind = Literal["approved", "required", "declined"]
type TrialChoice = Literal["best_single_point", "best_split"]


class RevisionRequest(BaseModel):
    revision: Revision


class CalculateRequest(RevisionRequest):
    order_id: UUID | None = None


class MapPoint(BaseModel):
    id: UUID
    carrier_code: str
    address: str | None
    latitude: float | None
    longitude: float | None


class ReviewedPlanRequest(RevisionRequest):
    token: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class DecisionRequest(ReviewedPlanRequest):
    kind: DecisionKind
    choice: TrialChoice | None = None
    point_id: UUID | None = None

    @model_validator(mode="after")
    def validate_choice(self) -> DecisionRequest:
        if (self.kind == "declined") != (self.choice is None):
            raise ValueError("A trial choice is required for an approval")
        if self.kind == "required" and self.choice != "best_single_point":
            raise ValueError("A required point must be a single location")
        if self.point_id is not None and self.choice != "best_single_point":
            raise ValueError("A named point requires a single-location approval")
        return self


class ConfirmPlanRequest(ReviewedPlanRequest):
    acknowledge_coverage: StrictBool = False


class VersionSummary(BaseModel):
    id: UUID
    revision: int
    created_at: datetime


class VersionDetail(VersionSummary):
    plan: dict[str, Any]
    cancelled_order_ids: list[UUID]


class Suggestion(BaseModel):
    order_id: UUID
    external_order_id: str
    reason: Literal["SAVING", "INITIAL_UNAVAILABLE"]
    choice: TrialChoice
    token: str
    current: TrialOption
    proposed: TrialOption
    customer_saving_kop: int
    store_saving_kop: int | None


class SkippedOrder(BaseModel):
    order_id: UUID
    external_order_id: str
    reason: Literal["LOCKED", "NOT_ALLOWED", "DECIDED", "DECLINED"]


class SuggestionPage(BaseModel):
    revision: int
    checked_count: int
    items: list[Suggestion]
    skipped: list[SkippedOrder]
