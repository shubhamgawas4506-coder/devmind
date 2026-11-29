from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.security.tokens import verify_token
from backend.services.auth_service import find_session

SESSION_COOKIE = "devmind_session"
CSRF_COOKIE = "devmind_csrf"

Database = Annotated[Session, Depends(get_db)]


def require_auth(request: Request, db: Database):
    token = request.cookies.get(SESSION_COOKIE, "")
    result = find_session(db, token)

    if not result:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
        )

    return result


def require_csrf(
    request: Request,
    auth=Depends(require_auth),
):
    _, session = auth

    token = request.headers.get("X-CSRF-Token", "")
    cookie = request.cookies.get(CSRF_COOKIE, "")

    if (
        not token
        or not cookie
        or len(token) > 128
        or not verify_token(token, session.csrf_token_hash)
        or not verify_token(cookie, session.csrf_token_hash)
    ):
        raise HTTPException(
            status_code=403,
            detail="Invalid CSRF token",
        )

    return auth
