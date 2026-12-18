import hashlib
import hmac
import secrets
from contextlib import contextmanager
from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from .config import settings
from .db import Session, database, now
from .models import LoginSession, RateBucket, User
from .notifications import provider_for
from .schemas import Credentials

router = APIRouter(prefix="/auth", tags=["Authentication"])
passwords = PasswordHasher(memory_cost=32768, time_cost=3, parallelism=2)
password_slots = BoundedSemaphore(2)
dummy_hash = passwords.hash(secrets.token_urlsafe(32))
COOKIE = "uptimeguard_session"
SESSION_SECONDS = 7 * 86400


@contextmanager
def password_slot():
    if not password_slots.acquire(blocking=False):
        raise HTTPException(503, "Authentication is busy. Try again shortly.")
    try:
        yield
    finally:
        password_slots.release()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def limit(scope, identity, maximum, seconds):
    timestamp = now()
    bucket = timestamp // seconds
    key = digest(f"{scope}:{identity}:{bucket}")
    with Session.begin() as db:
        insert = sqlite_insert if db.bind.dialect.name == "sqlite" else pg_insert
        statement = insert(RateBucket).values(key=key, count=1, expires=(bucket + 1) * seconds)
        count = db.scalar(
            statement.on_conflict_do_update(
                index_elements=[RateBucket.key],
                set_={"count": RateBucket.count + 1},
                where=RateBucket.count < maximum,
            ).returning(RateBucket.count)
        )
    if count is None:
        raise HTTPException(
            429, "Too many requests", headers={"Retry-After": str((bucket + 1) * seconds - timestamp)}
        )


def client_ip(request):
    return request.client.host if request.client else "unknown"


def check_origin(request):
    origin = request.headers.get("origin")
    if origin and origin not in {*settings.origins, settings.app_url.rstrip("/")}:
        raise HTTPException(403, "Origin is not allowed")
    if request.headers.get("sec-fetch-site") == "cross-site" and not origin:
        raise HTTPException(403, "Origin is required")


def require_user(request: Request, db=Depends(database)):
    token = request.cookies.get(COOKIE, "")
    login = db.get(LoginSession, digest(token)) if token else None
    if not login or login.expires <= now():
        raise HTTPException(401, "Sign in to continue")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_origin(request)
        if not hmac.compare_digest(login.csrf, request.headers.get("x-csrf-token", "")):
            raise HTTPException(403, "Invalid CSRF token")
    limit("user", login.user_id, 240, 60)
    request.state.login = login
    return db.get(User, login.user_id)


def profile(user, login):
    return {
        "id": user.id,
        "email": user.email,
        "slug": user.slug,
        "preferences": {key: value for key, value in user.preferences.items() if key != "theme"},
        "csrf": login.csrf,
        "demo_enabled": settings.demo_enabled,
        "min_interval": settings.min_interval,
        "default_interval": settings.default_interval,
        "default_timeout": settings.default_timeout,
        "retention_days": settings.retention_days,
        "provider": provider_for(user.email, user.preferences.get("demo")),
    }


def start_session(db, user, response, request):
    _ = settings.cipher
    old = request.cookies.get(COOKIE)
    if old:
        existing = db.get(LoginSession, digest(old))
        if existing:
            db.delete(existing)
    raw = secrets.token_urlsafe(32)
    session = LoginSession(
        token=digest(raw), user_id=user.id, csrf=secrets.token_urlsafe(32), expires=now() + SESSION_SECONDS
    )
    db.add(session)
    db.commit()
    response.set_cookie(
        COOKIE, raw, max_age=SESSION_SECONDS, httponly=True, secure=settings.secure, samesite="lax"
    )
    return profile(user, session)


@router.get("/options")
def auth_options():
    return {"registration_enabled": settings.registration_enabled}


@router.post("/register", status_code=201)
def register(body: Credentials, request: Request, response: Response, db=Depends(database)):
    check_origin(request)
    if not settings.registration_enabled:
        raise HTTPException(403, "Registration is disabled")
    limit("register", client_ip(request), 5, 3600)
    with password_slot():
        password_hash = passwords.hash(body.password)
    user = User(email=body.email.lower(), password=password_hash)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "Account could not be created") from None
    return start_session(db, user, response, request)


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, db=Depends(database)):
    check_origin(request)
    limit("login.ip", client_ip(request), 20, 900)
    limit("login.account", body.email.lower(), 10, 900)
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    with password_slot():
        try:
            passwords.verify(user.password if user else dummy_hash, body.password)
        except VerificationError:
            raise HTTPException(401, "Invalid email or password") from None
        if not user:
            raise HTTPException(401, "Invalid email or password")
        if passwords.check_needs_rehash(user.password):
            user.password = passwords.hash(body.password)
    return start_session(db, user, response, request)


@router.get("/me")
def me(request: Request, user=Depends(require_user)):
    return profile(user, request.state.login)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, _=Depends(require_user), db=Depends(database)):
    db.delete(request.state.login)
    db.commit()
    response.delete_cookie(COOKIE, httponly=True, secure=settings.secure, samesite="lax")
