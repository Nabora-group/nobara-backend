"""Tests for the email one-time code (OTP) login flow."""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from nabora_crm.core.exceptions import EmailSendError
from nabora_crm.core.security import hash_password, verify_password
from nabora_crm.db.session import SessionLocal
from nabora_crm.modules.auth.models import EmailOTPCode
from nabora_crm.modules.roles.models import Role
from nabora_crm.modules.users.models import User

GENERIC_MESSAGE = (
    "If an account with that email exists, a login code has been sent."
)


def _create_user(
    *,
    password: str = "oldpassword123",
    is_pending: bool = False,
    is_active: bool = True,
):
    email = f"otp-{uuid.uuid4().hex}@test.example"
    db = SessionLocal()
    try:
        role = db.query(Role).filter(Role.name == "contributor").first()
        user = User(
            full_name="OTP User",
            email=email,
            hashed_password="!pending" if is_pending else hash_password(password),
            role_id=role.id,
            is_active=is_active,
            is_pending=is_pending,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return str(user.id), email
    finally:
        db.close()


def _get_otp(user_id: str):
    db = SessionLocal()
    try:
        return (
            db.query(EmailOTPCode)
            .filter(EmailOTPCode.user_id == uuid.UUID(user_id))
            .first()
        )
    finally:
        db.close()


@patch("nabora_crm.modules.auth.service.send_otp_email")
def test_request_sends_code_and_stores_only_hash(mock_send, client):
    user_id, email = _create_user()

    response = client.post("/v1/auth/otp/request", json={"email": email})

    assert response.status_code == 200, response.text
    assert response.json()["message"] == GENERIC_MESSAGE
    mock_send.assert_called_once()
    kwargs = mock_send.call_args.kwargs
    assert kwargs["to_email"] == email
    code = kwargs["otp_code"]
    assert len(code) == 6 and code.isdigit()

    otp = _get_otp(user_id)
    assert otp is not None
    assert otp.code_hash != code
    assert code not in otp.code_hash
    assert verify_password(code, otp.code_hash)


@patch("nabora_crm.modules.auth.service.send_otp_email")
def test_request_hides_unknown_email(mock_send, client):
    response = client.post(
        "/v1/auth/otp/request", json={"email": "nobody@test.example"}
    )

    assert response.status_code == 200, response.text
    assert response.json()["message"] == GENERIC_MESSAGE
    mock_send.assert_not_called()


@patch("nabora_crm.modules.auth.service.send_otp_email")
def test_request_skips_pending_and_inactive_users(mock_send, client):
    _, pending_email = _create_user(is_pending=True)
    _, inactive_email = _create_user(is_active=False)

    for email in (pending_email, inactive_email):
        response = client.post("/v1/auth/otp/request", json={"email": email})
        assert response.status_code == 200, response.text
        assert response.json()["message"] == GENERIC_MESSAGE

    mock_send.assert_not_called()


@patch("nabora_crm.modules.auth.service.send_otp_email")
def test_request_hides_email_send_failure(mock_send, client):
    user_id, email = _create_user()
    mock_send.side_effect = EmailSendError("Brevo down")

    response = client.post("/v1/auth/otp/request", json={"email": email})

    assert response.status_code == 200, response.text
    assert response.json()["message"] == GENERIC_MESSAGE
    assert _get_otp(user_id) is None


@patch("nabora_crm.modules.auth.service.send_otp_email")
def test_otp_login_success_and_code_is_single_use(mock_send, client):
    _, email = _create_user()
    client.post("/v1/auth/otp/request", json={"email": email})
    code = mock_send.call_args.kwargs["otp_code"]

    response = client.post(
        "/v1/auth/otp/login", json={"email": email, "code": code}
    )

    assert response.status_code == 200, response.text
    assert "access_token" in response.json()
    assert "refresh_token" in response.json()

    reused = client.post(
        "/v1/auth/otp/login", json={"email": email, "code": code}
    )
    assert reused.status_code == 401


@patch("nabora_crm.modules.auth.service.send_otp_email")
def test_new_code_invalidates_previous_code(mock_send, client):
    _, email = _create_user()
    client.post("/v1/auth/otp/request", json={"email": email})
    first_code = mock_send.call_args.kwargs["otp_code"]
    client.post("/v1/auth/otp/request", json={"email": email})
    second_code = mock_send.call_args.kwargs["otp_code"]

    first = client.post(
        "/v1/auth/otp/login", json={"email": email, "code": first_code}
    )
    assert first.status_code == 401

    second = client.post(
        "/v1/auth/otp/login", json={"email": email, "code": second_code}
    )
    assert second.status_code == 200, second.text


@patch("nabora_crm.modules.auth.service.send_otp_email")
def test_wrong_code_is_rejected_and_attempts_are_limited(mock_send, client):
    user_id, email = _create_user()
    client.post("/v1/auth/otp/request", json={"email": email})
    code = mock_send.call_args.kwargs["otp_code"]
    wrong = "000000" if code != "000000" else "111111"

    for _ in range(5):
        response = client.post(
            "/v1/auth/otp/login", json={"email": email, "code": wrong}
        )
        assert response.status_code == 401

    blocked = client.post(
        "/v1/auth/otp/login", json={"email": email, "code": wrong}
    )
    assert blocked.status_code == 401
    assert "Too many" in blocked.json()["detail"]
    assert _get_otp(user_id) is None


@patch("nabora_crm.modules.auth.service.send_otp_email")
def test_expired_code_is_rejected(mock_send, client):
    user_id, email = _create_user()
    client.post("/v1/auth/otp/request", json={"email": email})
    code = mock_send.call_args.kwargs["otp_code"]

    db = SessionLocal()
    try:
        otp = (
            db.query(EmailOTPCode)
            .filter(EmailOTPCode.user_id == uuid.UUID(user_id))
            .first()
        )
        otp.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
            minutes=1
        )
        db.commit()
    finally:
        db.close()

    response = client.post(
        "/v1/auth/otp/login", json={"email": email, "code": code}
    )
    assert response.status_code == 401
    assert _get_otp(user_id) is None


@patch("nabora_crm.modules.auth.service.send_otp_email")
def test_otp_login_rejects_inactive_user(mock_send, client):
    _, email = _create_user()
    client.post("/v1/auth/otp/request", json={"email": email})
    code = mock_send.call_args.kwargs["otp_code"]

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        user.is_active = False
        db.commit()
    finally:
        db.close()

    response = client.post(
        "/v1/auth/otp/login", json={"email": email, "code": code}
    )
    assert response.status_code == 401


def test_otp_login_rejects_malformed_code(client):
    response = client.post(
        "/v1/auth/otp/login",
        json={"email": "user@test.example", "code": "abc"},
    )
    assert response.status_code == 422
