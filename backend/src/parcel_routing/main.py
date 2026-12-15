"""The ASGI application: routers, error handlers and the database lifecycle."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from parcel_routing.core.exceptions import register_error_handlers
from parcel_routing.db_helper import db_helper
from parcel_routing.modules.auth.router import router as auth_router
from parcel_routing.modules.catalog.router import router as pickup_points_router
from parcel_routing.modules.orders.batches.router import router as batches_router
from parcel_routing.modules.orders.details_router import (
    router as cabinet_details_router,
)
from parcel_routing.modules.orders.drafts_router import router as delivery_drafts_router
from parcel_routing.modules.orders.partner_router import router as partner_orders_router
from parcel_routing.modules.orders.plans.router import router as batch_planning_router
from parcel_routing.modules.orders.router import router as cabinet_router
from parcel_routing.modules.orders.shipments.router import (
    router as shipment_registration_router,
)
from parcel_routing.modules.partner_applications.router import (
    review_router as partner_review_router,
)
from parcel_routing.modules.partner_applications.router import (
    router as partner_applications_router,
)
from parcel_routing.web.router import register_web


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        await db_helper.engine.dispose()


app = FastAPI(
    lifespan=lifespan,
    docs_url="/api/docs",
    swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect",
)
register_error_handlers(app)
app.include_router(pickup_points_router)
app.include_router(delivery_drafts_router)
app.include_router(partner_orders_router)
app.include_router(auth_router)
app.include_router(cabinet_router)
app.include_router(batches_router)
app.include_router(batch_planning_router)
app.include_router(shipment_registration_router)
app.include_router(cabinet_details_router)
app.include_router(partner_applications_router)
app.include_router(partner_review_router)
register_web(app)
