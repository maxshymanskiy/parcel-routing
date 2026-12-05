from dataclasses import dataclass
from uuid import UUID

from .exceptions import InvalidCurrentParcel
from .models import Parcel, ShopOrder
from .schemas import PackingSnapshot, PackingUpdate, ParcelItem, ParcelMeasurements


@dataclass(frozen=True, slots=True)
class PackingChanges:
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
