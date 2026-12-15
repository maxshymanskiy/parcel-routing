"""Packing rules: the boxes of an order, and what changes when they are edited.

The functions work on in-memory :class:`Parcel` rows and do not touch the
database. A box is never edited in place: a changed box is retired and a new
one takes its place, so handed-over and batched history stays intact.
"""

from dataclasses import dataclass
from uuid import UUID

from .exceptions import InvalidCurrentParcel
from .models import Parcel, ShopOrder
from .schemas import PackingSnapshot, PackingUpdate, ParcelItem, ParcelMeasurements


@dataclass(frozen=True, slots=True)
class PackingChanges:
    """The outcome of a packing edit: the boxes now current, added, and retired."""

    result: list[Parcel]
    new: list[Parcel]
    retired: list[Parcel]


def _measurements(parcel: Parcel) -> ParcelMeasurements:
    return ParcelMeasurements(
        weight_g=parcel.weight_g,
        length_mm=parcel.length_mm,
        width_mm=parcel.width_mm,
        height_mm=parcel.height_mm,
    )


def packing_snapshot(order: ShopOrder, parcels: list[Parcel]) -> PackingSnapshot:
    """The order's boxes with its packing revision, as the client sees them."""
    return PackingSnapshot(
        order_id=order.id,
        packing_revision=order.packing_revision,
        parcels=[
            ParcelItem(
                id=parcel.id, number=parcel.number, **_measurements(parcel).model_dump()
            )
            for parcel in parcels
        ],
    )


def compare_packing(
    order_id: UUID, current: list[Parcel], update: PackingUpdate
) -> PackingChanges:
    """Compare the current boxes of ``order_id`` with the submitted ``update``.

    Boxes are numbered by their position in the update. A box keeps its row
    only if its id, number and measurements are all unchanged; otherwise it is
    retired and a new row is created. Current boxes missing from the update are
    retired too. An id that is not a current box of the order is invalid.
    """
    remaining = {parcel.id: parcel for parcel in current}
    result_parcels: list[Parcel] = []
    new_parcels: list[Parcel] = []
    retired_parcels: list[Parcel] = []
    for number, change in enumerate(update.parcels, start=1):
        measurements = change.model_dump(exclude={"id"})
        if change.id is not None:
            parcel = remaining.pop(change.id, None)
            if parcel is None:
                raise InvalidCurrentParcel
            if (
                parcel.number == number
                and _measurements(parcel).model_dump() == measurements
            ):
                result_parcels.append(parcel)
                continue
            retired_parcels.append(parcel)
        replacement = Parcel(order_id=order_id, number=number, **measurements)
        result_parcels.append(replacement)
        new_parcels.append(replacement)

    return PackingChanges(
        result_parcels, new_parcels, [*retired_parcels, *remaining.values()]
    )
