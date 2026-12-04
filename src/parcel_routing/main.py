from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from parcel_routing.batch_planning.router import router as batch_planning_router
from parcel_routing.batches.router import router as batches_router
from parcel_routing.cabinet.details import router as cabinet_details_router
from parcel_routing.cabinet.router import router as cabinet_router
from parcel_routing.db_helper import db_helper
from parcel_routing.delivery_drafts.router import router as delivery_drafts_router
from parcel_routing.error_handlers import register_error_handlers
from parcel_routing.partner_api.router import router as partner_orders_router
from parcel_routing.pickup_points.router import router as pickup_points_router
from parcel_routing.shipment_registration.router import (
    router as shipment_registration_router,
)
from parcel_routing.web.pages import ASSETS
from parcel_routing.web.router import router as web_router


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        await db_helper.engine.dispose()


app = FastAPI(lifespan=lifespan)
register_error_handlers(app)
app.include_router(pickup_points_router)
app.include_router(delivery_drafts_router)
app.include_router(partner_orders_router)
app.include_router(cabinet_router)
app.include_router(batches_router)
app.include_router(batch_planning_router)
app.include_router(shipment_registration_router)
app.include_router(cabinet_details_router)
app.include_router(web_router)
app.mount("/assets", StaticFiles(directory=ASSETS), name="assets")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
