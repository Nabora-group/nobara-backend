from fastapi import APIRouter, Depends, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from nabora_crm.core.rate_limit import (
    FORGOT_PASSWORD_LIMIT,
    LOGIN_LIMIT,
    OTP_LOGIN_LIMIT,
    OTP_REQUEST_LIMIT,
    REFRESH_LIMIT,
    RESET_PASSWORD_LIMIT,
    limiter,
)
from nabora_crm.db.session import get_db
from nabora_crm.modules.audit.models import AuditAction
from nabora_crm.modules.audit.service import log_action
from nabora_crm.modules.auth.dependencies import get_current_user, oauth2_scheme
from nabora_crm.modules.auth.schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    OtpLoginRequest,
    OtpRequest,
    ResetPasswordRequest,
    TokenRequest,
    UserProfile,
)
from nabora_crm.modules.auth.service import (
    authenticate_user,
    change_password,
    create_token_pair,
    login_with_email_otp,
    refresh_access_token,
    request_email_otp,
    request_password_reset,
    reset_password,
)
from nabora_crm.modules.users.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
@limiter.limit(LOGIN_LIMIT)
def login(
    request: Request,
    response: Response,
    credentials: LoginRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Authenticate a user and return access and refresh tokens."""
    user = authenticate_user(db, credentials.email, credentials.password)
    return create_token_pair(user)


@router.post("/otp/request")
@limiter.limit(OTP_REQUEST_LIMIT)
def request_otp_endpoint(
    request: Request,
    response: Response,
    payload: OtpRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Email a one-time login code if the account exists and is active."""
    request_email_otp(db, str(payload.email))
    return {
        "message": (
            "If an account with that email exists, a login code has been sent."
        )
    }


@router.post("/otp/login")
@limiter.limit(OTP_LOGIN_LIMIT)
def otp_login_endpoint(
    request: Request,
    response: Response,
    payload: OtpLoginRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Authenticate a user with an emailed one-time code and return tokens."""
    user = login_with_email_otp(
        db, email=str(payload.email), code=payload.code
    )
    return create_token_pair(user)


@router.post("/logout")
def logout(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Logout the current user. Client should discard both tokens."""
    log_action(
        db,
        action=AuditAction.LOGOUT,
        actor_id=current_user.id,
        actor_email=current_user.email,
        resource_type="user",
        resource_id=str(current_user.id),
        detail=f"User '{current_user.email}' logged out.",
    )
    return {"message": "Successfully logged out"}


@router.post("/refresh")
@limiter.limit(REFRESH_LIMIT)
def refresh_token(
    request: Request,
    response: Response,
    payload: TokenRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Issue a new access token using a valid refresh token."""
    return refresh_access_token(db, payload.refresh_token)


@router.post("/change-password")
def change_password_endpoint(
    payload: ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Change the current authenticated user's password."""
    change_password(
        db,
        current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    return {"message": "Password updated successfully"}


@router.post("/forgot-password")
@limiter.limit(FORGOT_PASSWORD_LIMIT)
def forgot_password_endpoint(
    request: Request,
    response: Response,
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Send a password reset link if the email belongs to an active account."""
    request_password_reset(db, str(payload.email))
    return {
        "message": (
            "If an account with that email exists, a password reset link "
            "has been sent."
        )
    }


@router.post("/reset-password")
@limiter.limit(RESET_PASSWORD_LIMIT)
def reset_password_endpoint(
    request: Request,
    response: Response,
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Set a new password using a valid reset token."""
    reset_password(db, token=payload.token, new_password=payload.new_password)
    return {"message": "Password reset successfully"}


@router.get("/me", response_model=UserProfile)
def get_profile(
    current_user: User = Depends(get_current_user),
) -> UserProfile:
    """Return the current authenticated user's profile."""
    return UserProfile(
        id=current_user.id,
        email=current_user.email,
        role=current_user.role.name,
        permissions=current_user.permissions,
        is_active=current_user.is_active,
        is_email_pending=current_user.is_email_pending,
    )
