class DevMindError(Exception):
    def __init__(
        self,
        message: str,
        code: str = "APPLICATION_ERROR",
        status_code: int = 400,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class ResourceNotFound(DevMindError):
    def __init__(self, message: str = "Resource not found"):
        super().__init__(
            message,
            code="NOT_FOUND",
            status_code=404,
        )


class ProviderUnavailable(DevMindError):
    def __init__(self, message: str = "AI provider unavailable"):
        super().__init__(
            message,
            code="PROVIDER_UNAVAILABLE",
            status_code=503,
        )
