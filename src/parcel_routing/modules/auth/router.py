from fastapi import APIRouter

from .dependencies import cabinet_backend, fastapi_users

router = APIRouter(prefix="/api/v1/cabinet", tags=["cabinet"])
router.include_router(fastapi_users.get_auth_router(cabinet_backend), prefix="/auth")
