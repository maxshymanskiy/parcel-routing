"""HTTP routes for calculating, reviewing and confirming the plan of a batch."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel

from parcel_routing.modules.auth.dependencies import CabinetShopDep, StaffDep
from parcel_routing.modules.planning.schemas import PlanResult, PlanTotals

from .dependencies import BatchPlanServiceDep
from .schemas import (
    CalculateRequest,
    ConfirmPlanRequest,
    DecisionRequest,
    MapPoint,
    ReviewedPlanRequest,
    RevisionRequest,
    SuggestionPage,
    VersionDetail,
    VersionSummary,
)
from .service import plan_token

router = APIRouter(prefix="/api/v1/cabinet/batches", tags=["planning"])


class PlanCalculation(BaseModel):
    revision: int
    token: str
    locked_order_ids: list[UUID]
    plan: PlanResult
    map_points: list[MapPoint]
    initial_tariffs_kop: dict[UUID, int | None]
    initial_totals: PlanTotals | None


class BatchRevision(BaseModel):
    revision: int


@router.post("/{batch_id}/calculate")
async def calculate(
    batch_id: UUID,
    request: CalculateRequest,
    shop_id: CabinetShopDep,
    service: BatchPlanServiceDep,
) -> PlanCalculation:
    result = await service.calculate(
        shop_id, batch_id, request.revision, request.order_id, include_display=True
    )
    return PlanCalculation(
        revision=request.revision,
        token=plan_token(result.plan),
        locked_order_ids=result.locked_order_ids,
        plan=result.plan,
        map_points=result.map_points,
        initial_tariffs_kop=result.initial_tariffs_kop,
        initial_totals=result.initial_totals,
    )


@router.post("/{batch_id}/suggestions")
async def suggest(
    batch_id: UUID,
    request: RevisionRequest,
    shop_id: CabinetShopDep,
    service: BatchPlanServiceDep,
) -> SuggestionPage:
    return await service.suggest(shop_id, batch_id, request.revision)


@router.post("/{batch_id}/orders/{order_id}/decisions")
async def record_decision(
    batch_id: UUID,
    order_id: UUID,
    request: DecisionRequest,
    shop_id: CabinetShopDep,
    staff: StaffDep,
    service: BatchPlanServiceDep,
) -> BatchRevision:
    return BatchRevision(
        revision=await service.record_decision(
            shop_id, staff.id, batch_id, order_id, request
        )
    )


@router.post("/{batch_id}/orders/{order_id}/route-lock")
async def lock_route(
    batch_id: UUID,
    order_id: UUID,
    request: ReviewedPlanRequest,
    shop_id: CabinetShopDep,
    staff: StaffDep,
    service: BatchPlanServiceDep,
) -> BatchRevision:
    return BatchRevision(
        revision=await service.lock_route(
            shop_id, staff.id, batch_id, order_id, request
        )
    )


@router.delete("/{batch_id}/orders/{order_id}/route-lock")
async def release_route(
    batch_id: UUID,
    order_id: UUID,
    revision: Annotated[int, Query(ge=0, le=2**31 - 1)],
    shop_id: CabinetShopDep,
    service: BatchPlanServiceDep,
) -> BatchRevision:
    return BatchRevision(
        revision=await service.release_route(shop_id, batch_id, order_id, revision)
    )


@router.get("/{batch_id}/plan-versions")
async def list_versions(
    batch_id: UUID, shop_id: CabinetShopDep, service: BatchPlanServiceDep
) -> list[VersionSummary]:
    return await service.list_versions(shop_id, batch_id)


@router.get("/{batch_id}/plan-versions/{version_id}")
async def read_version(
    batch_id: UUID,
    version_id: UUID,
    shop_id: CabinetShopDep,
    service: BatchPlanServiceDep,
) -> VersionDetail:
    return await service.read_version(shop_id, batch_id, version_id)


@router.post("/{batch_id}/plan-versions")
async def confirm_plan(
    batch_id: UUID,
    request: ConfirmPlanRequest,
    shop_id: CabinetShopDep,
    staff: StaffDep,
    service: BatchPlanServiceDep,
) -> VersionDetail:
    return await service.confirm_plan(shop_id, staff.id, batch_id, request)
