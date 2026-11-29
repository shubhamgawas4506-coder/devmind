from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RepositoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    created_by: UUID
    name: str
    description: str
    source_type: str
    source_url: str | None
    branch: str | None
    status: str
    file_count: int
    total_lines: int
    total_bytes: int
    created_at: datetime
    updated_at: datetime


class RepositoryUpdate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    name: str | None = Field(default=None, min_length=2, max_length=150)

    description: str | None = Field(default=None, max_length=2000)


class RepositoryFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    repository_id: UUID
    path: str
    language: str
    size_bytes: int
    line_count: int
    sha256: str


class RepositoryFileContent(RepositoryFileResponse):
    content: str


class LanguageStatistics(BaseModel):
    language: str
    files: int
    lines: int
    bytes: int


class RepositoryStatistics(BaseModel):
    repository_id: UUID
    file_count: int
    total_lines: int
    total_bytes: int
    languages: list[LanguageStatistics]


class RepositoryImportResponse(BaseModel):
    repository: RepositoryResponse
    skipped_files: int
