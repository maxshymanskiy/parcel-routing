from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from parcel_routing.modules.auth.models import Shop
from parcel_routing.modules.partner_applications.models import PartnerApplication

pytestmark = pytest.mark.anyio

APPLICATION_URL = "/api/v1/partner-applications"
APPLICATION_DATA = {
    "shop_name": "  Приклад книгарні  ",
    "website_url": " https://bookshop.example.com ",
    "email": "contact@example.com",
}


@pytest.mark.parametrize(
    "comment", [{"comment": "  Потрібна інтеграція\nз віджетом.  "}, {}]
)
async def test_submit_partner_application_persists_pending_request(
    transactional_client: httpx.AsyncClient,
    session: AsyncSession,
    comment: dict[str, str],
) -> None:
    shop_count = await session.scalar(select(func.count()).select_from(Shop))
    response = await transactional_client.post(
        APPLICATION_URL, json=APPLICATION_DATA | comment
    )

    assert response.status_code == 201
    application_id = UUID(response.json()["id"])
    assert response.json() == {"id": str(application_id), "status": "pending"}
    application = await session.get(PartnerApplication, application_id)
    assert application is not None
    assert application.shop_name == "Приклад книгарні"
    assert application.website_url == "https://bookshop.example.com/"
    assert application.email == "contact@example.com"
    assert application.comment == (
        "Потрібна інтеграція\nз віджетом." if comment else None
    )
    assert application.status == "pending"
    assert application.created_at.tzinfo is not None
    assert await session.scalar(select(func.count()).select_from(Shop)) == shop_count


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("shop_name", "  "),
        ("shop_name", "x" * 256),
        ("shop_name", "Shop\u0000Name"),
        ("website_url", "ftp://bookshop.example.com"),
        ("website_url", "https://user@example.com"),
        ("website_url", "https://bookshop.example.com/" + "x" * 2083),
        ("email", "no-email"),
        ("comment", "x" * 2001),
        ("comment", "Bad\u0000Comment"),
    ],
)
async def test_submit_partner_application_rejects_invalid_input(
    app: FastAPI, field: str, value: str
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="https://test"
    ) as client:
        response = await client.post(
            APPLICATION_URL, json=APPLICATION_DATA | {field: value}
        )

    assert response.status_code == 422
    assert any(error["loc"] == ["body", field] for error in response.json()["detail"])
