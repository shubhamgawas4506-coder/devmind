"""Validated code review request contracts."""

from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class ReviewRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
    )

    scope: Literal["repository", "files", "diff"] = "repository"

    allow_cloud: bool = False

    paths: list[str] = Field(
        default_factory=list,
        max_length=100,
    )

    before_sources: dict[str, str] = Field(
        default_factory=dict,
        max_length=20,
        repr=False,
    )

    expected_source_hash: str | None = Field(
        default=None,
        pattern=r"^[a-f0-9]{64}$",
    )

    @field_validator("paths")
    @classmethod
    def validate_paths(cls, paths):
        if len(paths) != len(set(paths)):
            raise ValueError("Duplicate source paths")

        for path in paths:
            if (
                not path
                or len(path) > 1024
                or path.startswith("/")
                or chr(92) in path
                or ":" in path
                or any(ord(char) < 32 for char in path)
                or any(part in {"", ".", ".."} for part in path.split("/"))
            ):
                raise ValueError("Invalid repository source path")

        return paths

    @model_validator(mode="after")
    def validate_scope(self):
        if self.scope == "files" and not self.paths:
            raise ValueError("Selected files are required")

        if self.scope == "repository" and self.paths:
            raise ValueError("Repository scope cannot include paths")

        if self.scope == "diff":
            if not self.paths or len(self.paths) > 20:
                raise ValueError("Diff requires 1 to 20 source files")

            if set(self.paths) != set(self.before_sources):
                raise ValueError("Diff baseline must match selected paths")

            if self.expected_source_hash is None:
                raise ValueError("Current source hash is required")

            total = 0

            for content in self.before_sources.values():
                size = len(content.encode("utf-8"))
                total += size

                if size > 512 * 1024:
                    raise ValueError("Diff baseline file is too large")

                if len(content.splitlines()) > 5000:
                    raise ValueError("Diff baseline line limit exceeded")

            if total > 1024 * 1024:
                raise ValueError("Diff baseline exceeds total size limit")

        elif self.before_sources or self.expected_source_hash is not None:
            raise ValueError("Diff parameters require diff scope")

        return self
