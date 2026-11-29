from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AnalysisSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    created_by: UUID
    status: str
    engine_version: str
    duration_ms: int
    summary: dict
    created_at: datetime


class AnalysisDetails(AnalysisSummary):
    result: dict
