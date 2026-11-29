from fastapi import APIRouter

from backend.schemas.system import (
    HealthResponse,
    ProvidersResponse,
)
from backend.services.system_service import (
    get_health,
    get_provider_configuration,
)

router = APIRouter(tags=["System"])


@router.get("/health", response_model=HealthResponse)
async def health():
    return get_health()


@router.get("/providers", response_model=ProvidersResponse)
async def providers():
    return get_provider_configuration()
