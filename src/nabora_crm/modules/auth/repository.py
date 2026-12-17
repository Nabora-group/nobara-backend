import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from nabora_crm.modules.auth.models import EmailOTPCode


def get_otp_by_user_id(db: Session, user_id: uuid.UUID) -> EmailOTPCode | None:
    """Fetch the active one-time code row for a user, if any."""
    return db.query(EmailOTPCode).filter(EmailOTPCode.user_id == user_id).first()


def upsert_otp(
    db: Session,
    *,
    user_id: uuid.UUID,
    code_hash: str,
    expires_at: datetime,
) -> EmailOTPCode:
    """Replace any existing code for the user with a freshly issued one."""
    otp = get_otp_by_user_id(db, user_id)
    if otp is None:
        otp = EmailOTPCode(
            user_id=user_id,
            code_hash=code_hash,
            expires_at=expires_at,
            attempts=0,
        )
        db.add(otp)
    else:
        otp.code_hash = code_hash
        otp.expires_at = expires_at
        otp.attempts = 0
    db.commit()
    db.refresh(otp)
    return otp


def delete_otp(db: Session, otp: EmailOTPCode) -> None:
    """Delete a one-time code row."""
    db.delete(otp)
    db.commit()
