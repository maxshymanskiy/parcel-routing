from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from parcel_routing.config import Settings
from parcel_routing.db import DatabaseHelper


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    database = DatabaseHelper(Settings().db)
    app.state.database = database
    try:
        yield
    finally:
        await database.dispose()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
