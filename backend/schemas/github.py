from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
)


class GitHubImportRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    url: str = Field(min_length=10, max_length=2048)

    branch: str | None = Field(default=None, max_length=255)

    name: str | None = Field(default=None, min_length=2, max_length=150)

    token: SecretStr | None = Field(default=None, max_length=512)
