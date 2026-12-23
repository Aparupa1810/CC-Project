import re

import pytest

from app.auth import reset as reset_module
from app.extensions import db
from app.models import User

@pytest.fixture
def reset_emails(monkeypatch):
    emails = []

    def fake_send_email(to, subject, body):
        emails.append({"to": to, "subject": subject, "body": body})

    monkeypatch.setattr(reset_module, "send_email", fake_send_email)
    return emails


EMAIL = "flow.user@example.com"
PASSWORD = "FictitiousPass123!"
NEW_PASSWORD = "AnotherPass456!"


def extract_code(message):
    match = re.search(r"\b(\d{6})\b", message["body"])
    assert match is not None
    return match.group(1)


def extract_token(message):
    match = re.search(r"/reset-password/([A-Za-z0-9_-]+)", message["body"])
    assert match is not None
    return match.group(1)


def test_full_user_flow(app, client, sent_emails, reset_emails):
    response = client.post(
        "/register",
        data={
            "name": "Flow User",
            "email": EMAIL,
            "password": PASSWORD,
            "confirm_password": PASSWORD,
        },
    )
    assert response.status_code == 302

    response = client.post(
        "/login", data={"email": EMAIL, "password": PASSWORD}
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/verify-email"
    assert len(sent_emails) == 1

    code = extract_code(sent_emails[0])
    response = client.post("/verify-email", data={"code": code})
    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"
    assert client.get("/dashboard").status_code == 200

    assert client.post("/logout").status_code == 302

    response = client.post(
        "/login", data={"email": EMAIL, "password": PASSWORD}
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"
    assert client.get("/dashboard").status_code == 200

    client.post("/logout")

    response = client.post("/forgot-password", data={"email": EMAIL})
    assert response.status_code == 302
    assert len(reset_emails) == 1

    token = extract_token(reset_emails[0])
    response = client.post(
        f"/reset-password/{token}",
        data={"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"

    response = client.post(
        "/login", data={"email": EMAIL, "password": NEW_PASSWORD}
    )
    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"
    assert client.get("/dashboard").status_code == 200

    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        assert user is not None
        assert user.is_verified is True
