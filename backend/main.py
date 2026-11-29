import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from backend.api.router import api_router
from backend.core.body_limit import RepositoryBodyLimitMiddleware
from backend.core.config import settings
from backend.core.exceptions import DevMindError
from backend.core.logging import configure_logging, get_logger
from backend.core.middleware import RequestMiddleware
from backend.services.system_service import get_health

logger = get_logger("application")


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()

    settings.storage_dir.mkdir(parents=True, exist_ok=True)

    logger.info("DevMind application started")

    task = None
    if settings.app_env != "testing":
        from backend.services.continuous_monitoring import monitor

        task = asyncio.create_task(monitor())

    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

        logger.info("DevMind application stopped")


def create_app() -> FastAPI:
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=("AI Software Reliability and Engineering Platform"),
        lifespan=lifespan,
        debug=False,
        docs_url=("/docs" if settings.app_env != "production" else None),
        redoc_url=("/redoc" if settings.app_env != "production" else None),
        openapi_url=("/openapi.json" if settings.app_env != "production" else None),
    )

    application.add_middleware(RepositoryBodyLimitMiddleware)
    application.add_middleware(RequestMiddleware)
    application.include_router(api_router)

    @application.exception_handler(DevMindError)
    async def application_error(request: Request, exc: DevMindError):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "request_id": getattr(request.state, "request_id", None),
                }
            },
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc):
        errors = [
            {
                "field": ".".join(map(str, error["loc"])),
                "type": error["type"],
            }
            for error in exc.errors()
        ]

        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed.",
                    "details": errors,
                    "request_id": getattr(request.state, "request_id", None),
                }
            },
        )

    @application.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        message = (
            "Resource not found"
            if exc.status_code == 404
            else "Request could not be completed"
        )

        safe_github_errors = {
            "Invalid GitHub URL",
            "Only HTTPS GitHub repository URLs are supported",
            "Expected a GitHub repository URL",
            "Invalid GitHub repository name",
            "Invalid branch name",
            "GitHub credentials are invalid",
            "GitHub access denied or rate limit reached",
            "Repository or branch not found",
            "GitHub request failed",
            "Unsafe GitHub download redirect",
            "Invalid archive size",
            "GitHub archive exceeds size limit",
            "Unsupported archive transfer encoding",
            "Unable to communicate with GitHub",
            "Invalid GitHub repository response",
        }

        if (
            exc.status_code == 422
            and request.url.path.endswith("/repositories/import/github")
            and isinstance(exc.detail, str)
            and exc.detail in safe_github_errors
        ):
            message = exc.detail

        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content={
                "error": {
                    "code": f"HTTP_{exc.status_code}",
                    "message": message,
                    "request_id": getattr(request.state, "request_id", None),
                }
            },
        )

    @application.get("/health", include_in_schema=False)
    async def health():
        return get_health()

    @application.get("/", include_in_schema=False)
    async def landing():
        return FileResponse(settings.frontend_dir / "index.html")

    @application.get("/auth", include_in_schema=False)
    async def auth_page():
        return FileResponse(
            settings.frontend_dir / "auth.html",
            headers={"Cache-Control": "no-store"},
        )

    @application.get("/workspace", include_in_schema=False)
    async def workspace():
        return FileResponse(
            settings.frontend_dir / "app.html",
            headers={"Cache-Control": "no-store"},
        )

    for directory in ("css", "js", "assets"):
        application.mount(
            f"/{directory}",
            StaticFiles(directory=settings.frontend_dir / directory),
            name=directory,
        )

    return application


app = create_app()
