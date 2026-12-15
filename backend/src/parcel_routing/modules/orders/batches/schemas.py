"""Request and response bodies of the batch API."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from parcel_routing.modules.orders.schemas import NewOrderItem, ParcelItem

type BatchStrategy = Literal["MIN_COST", "FASTEST"]
type BatchRevision = Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]


class BatchOrders(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_ids: Annotated[list[UUID], Field(min_length=1)]

    @field_validator("order_ids")
    @classmethod
    def unique_orders(cls, order_ids: list[UUID]) -> list[UUID]:
        if len(set(order_ids)) != len(order_ids):
            raise ValueError("Order IDs must be unique")
        return order_ids


class CreateBatch(BatchOrders):
    strategy: BatchStrategy = "MIN_COST"


class AddBatchOrders(BatchOrders):
    revision: BatchRevision


class ChangeBatchStrategy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: BatchRevision
    strategy: BatchStrategy


class BatchParcelItem(ParcelItem):
    handed_over_at: datetime | None


class BatchOrderItem(NewOrderItem):
    packing_revision: int
    parcels: list[BatchParcelItem]


class BatchSummary(BaseModel):
    id: UUID
    number: int
    strategy: BatchStrategy
    revision: int
    created_at: datetime
    order_count: int


class BatchListItem(BatchSummary):
    locked_count: int
    parcel_count: int
    handed_over_count: int


class BatchPage(BaseModel):
    items: list[BatchListItem]


class BatchSnapshot(BatchSummary):
    is_open: bool
    orders: list[BatchOrderItem]
