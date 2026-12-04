from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from parcel_routing.config import get_settings
from parcel_routing.db import create_database_engine, session_factory


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    engine = create_database_engine(get_settings().db)
    session_factory.configure(bind=engine)
    try:
        yield
    finally:
        session_factory.configure(bind=None)
        await engine.dispose()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
