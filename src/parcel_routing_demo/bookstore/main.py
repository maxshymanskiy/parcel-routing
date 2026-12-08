import json
from collections import Counter
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, Request, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .catalog import BOOKS, BOOKS_BY_ID
from .config import settings
from .dependencies import PartnerClientDep
from .pages import ASSETS, render_page
from .schemas import CheckoutOrder, OrderCancellation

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
        catalog=json.dumps(
            [
                {
                    "id": book.id,
                    "title": book.title,
                    "author": book.author,
                    "price": book.price_uah,
                    "cover": book.cover,
                }
                for book in BOOKS
            ],
            ensure_ascii=False,
        ),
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
    quantities = Counter[str]()
    for line in order.cart:
        if line.book_id not in BOOKS_BY_ID:
            return JSONResponse(
                {"detail": "UNKNOWN_BOOK"},
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        quantities[line.book_id] += line.quantity
    # Names and prices come from the shop catalog, never from the browser.
    items = [
        {
            "name": f"{BOOKS_BY_ID[book_id].title} — {BOOKS_BY_ID[book_id].author}",
            "quantity": quantity,
            "unit_price_kop": BOOKS_BY_ID[book_id].price_uah * 100,
        }
        for book_id, quantity in quantities.items()
    ]
    response = await client.post(
        "/api/v1/orders",
        json=order.model_dump(mode="json", exclude={"cart"})
        | {"delivery_payer": settings.delivery_payer, "items": items},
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
