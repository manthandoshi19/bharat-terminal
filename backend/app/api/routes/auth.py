from __future__ import annotations

from fastapi import APIRouter, Request, Response, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.api.storage import StorageRoute
from app.core.config import settings
from app.core.security import create_access_token
from app.core.rate_limit import auth_rate_limit
from app.models.user import User
from app.schemas.auth import TokenResponse, UserLogin, UserRegister, UserResponse
from app.services import session_service as sessions
from app.services.auth_service import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    login_user,
    register_user,
)

router = APIRouter(prefix="/auth", tags=["auth"], route_class=StorageRoute)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(auth_rate_limit)],
)
def register(
    payload: UserRegister,
    db: Session = Depends(get_db),
) -> UserResponse:
    try:
        user = register_user(
            db,
            email=payload.email,
            full_name=payload.full_name,
            password=payload.password,
        )
    except EmailAlreadyRegisteredError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        ) from None
    return UserResponse.model_validate(user)


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(auth_rate_limit)],
)
def login(
    request: Request,
    response: Response,
    payload: UserLogin,
    db: Session = Depends(get_db),
) -> TokenResponse:
    if "origin" in request.headers:
        _csrf(request)
    try:
        user, access_token, issued = login_user(
            db,
            email=payload.email,
            password=payload.password,
        )
    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    return _issue(request, response, user, issued, access_token)


COOKIE = "bt_refresh"
PATH = "/api/auth"


def _csrf(request: Request) -> None:
    origins = request.app.state.config.allowed_origins_list
    supplied = request.headers.getlist("origin")
    if (len(supplied) != 1 or supplied[0] not in origins
            or request.headers.getlist("x-csrf") != ["1"]):
        raise HTTPException(403, "Request verification failed")


def _secure(request: Request) -> bool:
    config = request.app.state.config
    return not config.is_development or config.session_cookie_secure


def _issue(request: Request, response: Response, user: User,
           issued: sessions.IssuedSession | sessions.RotatedSession,
           access_token: str) -> TokenResponse:
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        COOKIE, issued.refresh_token, path=PATH, httponly=True,
        secure=_secure(request), samesite="strict",
        expires=issued.refresh_token_expires_at,
    )
    return TokenResponse(
        session_id=str(issued.session.id),
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.access_token_expire_minutes * 60,
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)


@router.post("/refresh", dependencies=[Depends(_csrf)])
def refresh(request: Request, response: Response, db: Session = Depends(get_db)) -> TokenResponse:
    try:
        issued = sessions.rotate_refresh_token(
            db, raw_token=request.cookies.get(COOKIE, ""),
            expected_session=request.headers.get("x-session-id"),
        )
    except sessions.SessionServiceError:
        raise HTTPException(401, "Could not validate credentials") from None
    access = create_access_token(issued.user.id, session_id=str(issued.session.id))
    return _issue(request, response, issued.user, issued, access)


def _logout(request: Request, db: Session, *, everywhere: bool) -> Response:
    try:
        sessions.logout_by_cookie(
            db, raw_token=request.cookies.get(COOKIE, ""),
            expected_session=request.headers.get("x-session-id"),
            everywhere=everywhere,
        )
    except sessions.SessionServiceError:
        raise HTTPException(401, "Could not validate credentials") from None
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    response.delete_cookie(COOKIE, path=PATH, secure=_secure(request),
                           httponly=True, samesite="strict")
    return response


@router.post("/logout", dependencies=[Depends(_csrf)], status_code=204)
def logout(request: Request, db: Session = Depends(get_db)) -> Response:
    return _logout(request, db, everywhere=False)


@router.post("/logout-all", dependencies=[Depends(_csrf)], status_code=204)
def logout_all(request: Request, db: Session = Depends(get_db)) -> Response:
    return _logout(request, db, everywhere=True)
