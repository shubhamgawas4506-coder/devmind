from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    application: str
    version: str
    environment: str
    timestamp: str
    uptime_seconds: float


class ProviderStatus(BaseModel):
    id: str
    capability: str
    name: str
    type: str
    configured: bool
    enabled: bool
    model: str | None = None
    status: str


class ProvidersResponse(BaseModel):
    preferred_provider: str
    providers: list[ProviderStatus]
