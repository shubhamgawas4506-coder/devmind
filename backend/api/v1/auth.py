from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    Response,
)

from backend.core.config import settings
from backend.schemas.auth import (
    AuthResponse,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    UserResponse,
)
from backend.security.dependencies import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    Database,
    require_auth,
    require_csrf,
)
from backend.security.rate_limit import auth_limiter
from backend.services.auth_service import (
    SESSION_SECONDS,
    DuplicateAccountError,
    authenticate_user,
    create_session,
    register_user,
    revoke_session,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def protect_auth_request(request: Request):
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()

    if content_type != "application/json":
        raise HTTPException(status_code=415)

    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(status_code=403)

    origin = request.headers.get("origin")

    if origin and origin != str(request.base_url).rstrip("/"):
        raise HTTPException(status_code=403)


def set_auth_cookies(
    response: Response,
    token: str,
    csrf_token: str,
):
    secure = settings.app_env == "production"

    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_SECONDS,
        httponly=True,
        secure=secure,
        samesite="strict",
        path="/",
    )

    response.set_cookie(
        CSRF_COOKIE,
        csrf_token,
        max_age=SESSION_SECONDS,
        httponly=False,
        secure=secure,
        samesite="strict",
        path="/",
    )


def auth_response(response, db, user):
    token, csrf_token = create_session(db, user)

    set_auth_cookies(response, token, csrf_token)

    return AuthResponse(
        user=UserResponse.model_validate(user),
        csrf_token=csrf_token,
        expires_in=SESSION_SECONDS,
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=201,
)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Database,
):
    protect_auth_request(request)

    ip = request.client.host if request.client else "unknown"

    auth_limiter.check(
        f"register:{ip}",
        limit=5,
        window=60,
    )

    if len(payload.display_name.strip()) < 2:
        raise HTTPException(status_code=422)

    try:
        user = register_user(
            db,
            str(payload.email),
            payload.display_name,
            payload.password,
        )
    except DuplicateAccountError:
        raise HTTPException(status_code=409) from None

    return auth_response(response, db, user)


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Database,
):
    protect_auth_request(request)

    ip = request.client.host if request.client else "unknown"

    auth_limiter.check(
        f"login:{ip}",
        limit=10,
        window=60,
    )

    auth_limiter.check(
        f"account:{str(payload.email).lower()}",
        limit=5,
        window=60,
    )

    user = authenticate_user(
        db,
        str(payload.email),
        payload.password,
    )

    if not user:
        raise HTTPException(status_code=401)

    return auth_response(response, db, user)


@router.get("/me", response_model=UserResponse)
def me(auth=Depends(require_auth)):
    user, _ = auth
    return UserResponse.model_validate(user)


@router.post("/logout", response_model=MessageResponse)
def logout(
    response: Response,
    db: Database,
    auth=Depends(require_csrf),
):
    _, session = auth

    revoke_session(db, session)

    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")

    return MessageResponse(message="Logged out successfully")
