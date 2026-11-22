"""Tests for API rate limiting."""

from starlette.requests import Request

from nabora_crm.core.config import settings
from nabora_crm.core.rate_limit import (
    LOGIN_LIMIT,
    RATE_LIMIT_EXCEEDED_DETAIL,
    get_client_ip,
)


def _request(*, forwarded_for: str | None = None) -> Request:
    headers = []
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode()))
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": headers,
            "client": ("198.51.100.9", 1234),
            "server": ("testserver", 80),
            "scheme": "http",
            "query_string": b"",
        }
    )


def test_client_ip_uses_first_forwarded_hop(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_TRUST_X_FORWARDED_FOR", True)
    request = _request(forwarded_for="203.0.113.5, 10.0.0.1")
    assert get_client_ip(request) == "203.0.113.5"


def test_client_ip_can_ignore_forwarded_header(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_TRUST_X_FORWARDED_FOR", False)
    request = _request(forwarded_for="203.0.113.5")
    assert get_client_ip(request) == "198.51.100.9"


def test_successful_response_includes_rate_limit_headers(client):
    response = client.post(
        "/v1/auth/login",
        json={"email": "admin@test.example", "password": "testpass123"},
    )
    assert response.status_code == 200, response.text
    assert response.headers["X-RateLimit-Limit"] == "10"
    assert "X-RateLimit-Remaining" in response.headers
    assert "X-RateLimit-Reset" in response.headers


def test_login_is_rate_limited(client):
    attempts = int(LOGIN_LIMIT.split("/", 1)[0])

    for _ in range(attempts):
        response = client.post(
            "/v1/auth/login",
            json={"email": "admin@test.example", "password": "wrong-password"},
        )
        assert response.status_code == 401, response.text

    blocked = client.post(
        "/v1/auth/login",
        json={"email": "admin@test.example", "password": "wrong-password"},
    )
    assert blocked.status_code == 429, blocked.text
    assert blocked.json()["detail"] == RATE_LIMIT_EXCEEDED_DETAIL
    assert "Retry-After" in blocked.headers
    assert blocked.headers["X-RateLimit-Limit"] == str(attempts)


def test_contact_form_is_rate_limited(client):
    payload = {
        "name": "Rate Limited Visitor",
        "email": "rate-limit@test.example",
        "subject": "Hello",
        "message": "Testing the contact form rate limit.",
    }

    for _ in range(5):
        response = client.post("/v1/contact-messages", json=payload)
        assert response.status_code == 201, response.text

    blocked = client.post("/v1/contact-messages", json=payload)
    assert blocked.status_code == 429, blocked.text
    assert blocked.json()["detail"] == RATE_LIMIT_EXCEEDED_DETAIL
