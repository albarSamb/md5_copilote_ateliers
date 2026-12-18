"""Login, logout and session check for Bruno's single account (#37).

The session is a signed token in an HttpOnly cookie; every /api route except health, keep-alive
and these ones depends on ``require_session``.
"""

import time
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.config import Settings, get_settings
from app.domain.auth import SESSION_SECONDS, check_login, make_session_token, read_session_token
from app.rate_limit import RateLimiter
from app.routers.ask import RATE_LIMIT_WINDOW_SECONDS, client_key
from app.schemas import LoginRequest, SessionOut

SESSION_COOKIE = "session"
LOGIN_REQUIRED = "Connexion requise"
BAD_CREDENTIALS = "Identifiant ou mot de passe incorrect"
NOT_CONFIGURED = "Connexion non configurée"
TOO_MANY_ATTEMPTS = "Trop d'essais, réessayez dans une minute"

router = APIRouter(prefix="/auth", tags=["connexion"])


def get_auth_settings() -> Settings:
    return get_settings()


def get_now() -> int:
    return int(time.time())


@lru_cache
def get_login_limiter() -> RateLimiter:
    return RateLimiter(get_settings().login_limit_per_client, RATE_LIMIT_WINDOW_SECONDS)


def require_session(
    request: Request, settings: Settings = Depends(get_auth_settings), now: int = Depends(get_now)
) -> str:
    """The logged-in user, or 401."""
    user = read_session_token(request.cookies.get(SESSION_COOKIE), settings.session_secret or "", now=now)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=LOGIN_REQUIRED)
    return user


@router.post("/login", response_model=SessionOut)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_auth_settings),
    limiter: RateLimiter = Depends(get_login_limiter),
    now: int = Depends(get_now),
) -> SessionOut:
    """Check the credentials and set the session cookie (5 attempts per minute and per client)."""
    if not limiter.allow(client_key(request)):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail=TOO_MANY_ATTEMPTS,
                            headers={"Retry-After": str(RATE_LIMIT_WINDOW_SECONDS)})
    if not (settings.app_user and settings.app_password_hash and settings.session_secret):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=NOT_CONFIGURED)
    if not check_login(body.user, body.password, expected_user=settings.app_user,
                       stored_hash=settings.app_password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=BAD_CREDENTIALS)
    response.set_cookie(
        SESSION_COOKIE, make_session_token(settings.app_user, settings.session_secret, now=now),
        max_age=SESSION_SECONDS, path="/", httponly=True, secure=settings.session_cookie_secure, samesite="lax",
    )
    return SessionOut(user=settings.app_user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, settings: Settings = Depends(get_auth_settings)) -> Response:
    """Remove the session cookie."""
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=settings.session_cookie_secure,
                           samesite="lax")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/me", response_model=SessionOut)
def me(user: str = Depends(require_session)) -> SessionOut:
    """The logged-in user (401 without a valid session): lets the front decide to show the login page."""
    return SessionOut(user=user)
