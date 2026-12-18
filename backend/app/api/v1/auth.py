from fastapi import APIRouter, Request, Response, status

from app.api.deps import ACCESS_COOKIE, DB, REFRESH_COOKIE, CurrentUser, client_ip
from app.core.config import get_settings
from app.schemas.account import (
    ForgotPasswordIn,
    LoginIn,
    MeOut,
    ResetPasswordIn,
    SignupIn,
    VerifyEmailIn,
)
from app.services import auth as auth_service
from app.services.account import me_payload

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookies(response: Response, issued: auth_service.IssuedSession) -> None:
    settings = get_settings()
    max_age = int((issued.expires_at - auth_service.now()).total_seconds()) if issued.persistent else None
    common = {"httponly": True, "secure": settings.is_production, "samesite": "lax"}
    # The access cookie lives as long as the session; the token inside expires after 15 minutes
    # and the app refreshes it. The refresh cookie is only ever sent to /auth endpoints.
    response.set_cookie(ACCESS_COOKIE, issued.access_token, max_age=max_age, path="/api", **common)
    response.set_cookie(REFRESH_COOKIE, issued.refresh_token, max_age=max_age, path="/api/v1/auth", **common)


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/api")
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")


@router.post("/signup", response_model=MeOut, status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, request: Request, response: Response, db: DB) -> MeOut:
    """Create an account, email a 6-digit code, and sign the user in (unverified)."""
    ip = client_ip(request)
    user = auth_service.signup(db, name=body.name, email_addr=body.email, password=body.password, ip=ip)
    issued = auth_service.start_session(db, user, user_agent=request.headers.get("user-agent"), ip=ip)
    db.commit()
    _set_session_cookies(response, issued)
    return me_payload(db, user)


@router.post("/verify-email", response_model=MeOut)
def verify_email(body: VerifyEmailIn, request: Request, user: CurrentUser, db: DB) -> MeOut:
    auth_service.verify_email(db, user, body.code, client_ip(request))
    db.commit()
    return me_payload(db, user)


@router.post("/resend-code", status_code=status.HTTP_202_ACCEPTED)
def resend_code(user: CurrentUser, db: DB) -> dict:
    auth_service.send_verification_code(db, user)
    db.commit()
    return {"retry_after": auth_service.RESEND_COOLDOWN_SECONDS}


@router.post("/login", response_model=MeOut)
def login(body: LoginIn, request: Request, response: Response, db: DB) -> MeOut:
    user, issued = auth_service.login(
        db,
        email_addr=body.email,
        password=body.password,
        remember=body.remember,
        user_agent=request.headers.get("user-agent"),
        ip=client_ip(request),
    )
    db.commit()
    _set_session_cookies(response, issued)
    return me_payload(db, user)


@router.post("/refresh", status_code=status.HTTP_204_NO_CONTENT)
def refresh(request: Request, response: Response, db: DB) -> Response:
    issued = auth_service.refresh(
        db,
        request.cookies.get(REFRESH_COOKIE),
        user_agent=request.headers.get("user-agent"),
        ip=client_ip(request),
    )
    db.commit()
    _set_session_cookies(response, issued)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: DB) -> Response:
    auth_service.logout(db, request.cookies.get(REFRESH_COOKIE))
    db.commit()
    _clear_session_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
def forgot_password(body: ForgotPasswordIn, request: Request, db: DB) -> dict:
    auth_service.forgot_password(db, body.email, client_ip(request))
    db.commit()
    return {"message": "If an account exists for that email, a reset link is on its way."}


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(body: ResetPasswordIn, request: Request, response: Response, db: DB) -> Response:
    auth_service.reset_password(db, body.token, body.password, client_ip(request))
    db.commit()
    _clear_session_cookies(response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
