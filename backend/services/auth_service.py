from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import User, UserSession
from backend.security.passwords import (
    hash_password,
    needs_rehash,
    verify_password,
)
from backend.security.tokens import generate_token, hash_token

SESSION_SECONDS = 7 * 24 * 60 * 60

DUMMY_HASH = hash_password("devmind-invalid-account-placeholder")


class DuplicateAccountError(Exception):
    pass


def register_user(
    db: Session,
    email: str,
    display_name: str,
    password: str,
) -> User:
    user = User(
        email=email.strip().lower(),
        display_name=display_name.strip(),
        password_hash=hash_password(password),
        is_active=True,
    )

    db.add(user)

    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateAccountError from exc

    return user


def authenticate_user(
    db: Session,
    email: str,
    password: str,
) -> User | None:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))

    encoded = user.password_hash if user else DUMMY_HASH
    valid = verify_password(password, encoded)

    if not user or not valid or not user.is_active:
        return None

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    return user


def create_session(db: Session, user: User):
    token = generate_token()
    csrf_token = generate_token()

    session = UserSession(
        user_id=user.id,
        token_hash=hash_token(token),
        csrf_token_hash=hash_token(csrf_token),
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS),
    )

    db.add(session)
    db.commit()

    return token, csrf_token


def find_session(db: Session, token: str):
    if not token or len(token) > 128:
        return None

    session = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == hash_token(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(timezone.utc),
        )
    )

    if not session:
        return None

    user = db.get(User, session.user_id)

    if not user or not user.is_active:
        return None

    return user, session


def revoke_session(db: Session, session: UserSession):
    session.revoked_at = datetime.now(timezone.utc)
    db.commit()
