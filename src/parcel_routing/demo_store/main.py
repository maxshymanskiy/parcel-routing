from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from parcel_routing.modules.orders.schemas import OrderCancellation, OrderSubmission
from parcel_routing.web.pages import ASSETS, render_page

from .config import settings
from .dependencies import PartnerClientDep
from .schemas import CheckoutOrder

app = FastAPI(title="Demo bookstore", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/assets", StaticFiles(directory=ASSETS), name="assets")


@app.exception_handler(httpx.RequestError)
async def partner_unavailable(_request: Request, _error: Exception) -> JSONResponse:
    return JSONResponse(
        {"detail": "PARTNER_UNAVAILABLE"}, status_code=status.HTTP_502_BAD_GATEWAY
    )


@app.get("/", response_class=HTMLResponse)
async def storefront() -> HTMLResponse:
    origin = str(settings.parcel_routing_origin).rstrip("/")
    query = urlencode(
        {"shop_id": str(settings.shop_id), "city_katottg": settings.city_katottg}
    )
    return render_page(
        "store.html",
        widget_origin=origin,
        widget_url=f"{origin}/widget?{query}",
        payer_label=(
            "Доставку оплачує магазин."
            if settings.delivery_payer == "STORE"
            else "Доставку оплачує покупець."
        ),
    )


@app.get("/demo", response_class=HTMLResponse)
async def widget_demo() -> HTMLResponse:
    origin = str(settings.parcel_routing_origin).rstrip("/")
    query = urlencode(
        {"shop_id": str(settings.shop_id), "city_katottg": settings.city_katottg}
    )
    return render_page(
        "widget-demo.html", widget_origin=origin, widget_url=f"{origin}/widget?{query}"
    )


@app.post("/checkout")
async def checkout(order: CheckoutOrder, client: PartnerClientDep) -> JSONResponse:
    submission = OrderSubmission(
        **order.model_dump(), delivery_payer=settings.delivery_payer
    )
    response = await client.post(
        "/api/v1/orders", json=submission.model_dump(mode="json")
    )
    return partner_receipt(response)


@app.post("/checkout/cancel")
async def cancel(order: OrderCancellation, client: PartnerClientDep) -> JSONResponse:
    response = await client.post(
        "/api/v1/orders/cancellations", json=order.model_dump(mode="json")
    )
    return partner_receipt(response)


def partner_receipt(response: httpx.Response) -> JSONResponse:
    if "application/json" not in response.headers.get("content-type", ""):
        return JSONResponse(
            {"detail": "PARTNER_UNAVAILABLE"}, status_code=status.HTTP_502_BAD_GATEWAY
        )
    return JSONResponse(response.json(), status_code=response.status_code)
