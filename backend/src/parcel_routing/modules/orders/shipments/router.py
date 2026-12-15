"""Cabinet routes to see and request carrier registrations of a batch."""

from uuid import UUID

from fastapi import APIRouter

from .dependencies import ShipmentServiceDep
from .schemas import RegisterShipments, RegistrationPage

router = APIRouter(prefix="/api/v1/cabinet/batches", tags=["cabinet"])


@router.get("/{batch_id}/shipment-registrations")
async def list_shipment_registrations(
    batch_id: UUID, service: ShipmentServiceDep
) -> RegistrationPage:
    return await service.read_page(batch_id)


@router.post("/{batch_id}/shipment-registrations")
async def register_shipments(
    batch_id: UUID, request: RegisterShipments, service: ShipmentServiceDep
) -> RegistrationPage:
    return await service.register(batch_id, request)
