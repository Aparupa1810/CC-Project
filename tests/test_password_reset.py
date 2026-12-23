import hashlib
import hmac
import logging
import re
import smtplib
from datetime import timedelta

import pytest

from app import create_app
from app.auth import reset as reset_module
from app.auth.routes import (
    RESET_INVALID_MESSAGE,
    RESET_REQUEST_MESSAGE,
    RESET_SUCCESS_MESSAGE,
)
from app.extensions import db
from app.models import User, utcnow
from config import TestingConfig

EMAIL = "test.user@example.com"
PASSWORD = "FictitiousPass123!"
NEW_PASSWORD = "AnotherPass456!"


@pytest.fixture(autouse=True)
def block_real_smtp(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("A test tried to connect to a real SMTP server.")

    monkeypatch.setattr(smtplib, "SMTP", fail)


@pytest.fixture
def reset_emails(monkeypatch):
    emails = []

    def fake_send_email(to, subject, body):
        emails.append({"to": to, "subject": subject, "body": body})

    monkeypatch.setattr(reset_module, "send_email", fake_send_email)
    return emails


def create_user(email=EMAIL, verified=True):
    user = User(name="Test User", email=email, is_verified=verified)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def extract_link(message):
    match = re.search(
        r"https?://\S+/reset-password/[A-Za-z0-9_-]+", message["body"]
    )
    assert match is not None, "Reset link was not found in the email body."
    return match.group(0)


def extract_token(message):
    return extract_link(message).rsplit("/", 1)[-1]


def reset_path(token):
    return f"/reset-password/{token}"


def post_forgot(client, email=EMAIL, **extra):
    return client.post("/forgot-password", data={"email": email}, **extra)


def post_reset(client, token, password=NEW_PASSWORD, confirm=None):
    if confirm is None:
        confirm = password
    return client.post(
        reset_path(token),
        data={"password": password, "confirm_password": confirm},
    )


def test_forgot_password_page_renders(client):
    response = client.get("/forgot-password")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'action="/forgot-password"' in html
    assert 'name="email"' in html


def test_unknown_email_gets_generic_response_and_no_email(
    app, client, reset_emails
):
    response = post_forgot(
        client, email="nobody@example.com", follow_redirects=True
    )

    assert response.status_code == 200
    assert RESET_REQUEST_MESSAGE in response.get_data(as_text=True)
    assert reset_emails == []


def test_known_email_gets_generic_response_and_reset_email(
    app, client, reset_emails
):
    with app.app_context():
        create_user()

    response = post_forgot(client, follow_redirects=True)

    assert response.status_code == 200
    assert RESET_REQUEST_MESSAGE in response.get_data(as_text=True)
    assert len(reset_emails) == 1
    assert reset_emails[0]["to"] == EMAIL
    assert reset_emails[0]["subject"] == "Reset your password"
    link = extract_link(reset_emails[0])
    assert link.startswith(app.config["APP_BASE_URL"] + "/reset-password/")


def test_forgot_password_normalizes_email(app, client, reset_emails):
    with app.app_context():
        create_user()

    response = post_forgot(client, email="  TEST.User@Example.COM  ")

    assert response.status_code == 302
    assert len(reset_emails) == 1
    assert reset_emails[0]["to"] == EMAIL


def test_reset_token_is_stored_as_hmac_hash(app, client, reset_emails):
    with app.app_context():
        create_user()

    before = utcnow()
    post_forgot(client)
    token = extract_token(reset_emails[0])
    expiry_minutes = app.config["RESET_TOKEN_EXPIRY_MINUTES"]

    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        expected_hash = hmac.new(
            app.config["SECRET_KEY"].encode("utf-8"),
            token.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        assert user.reset_token_hash == expected_hash
        assert user.reset_token_hash != token
        assert len(user.reset_token_hash) == 64
        assert abs(
            (
                user.reset_token_expires_at
                - (before + timedelta(minutes=expiry_minutes))
            ).total_seconds()
        ) < 5


def test_reset_link_ignores_spoofed_host_header(
    app, client, reset_emails
):
    with app.app_context():
        create_user()

    response = post_forgot(client, headers={"Host": "evil.example"})

    assert response.status_code == 302
    assert len(reset_emails) == 1
    body = reset_emails[0]["body"]
    link = extract_link(reset_emails[0])
    assert link.startswith(app.config["APP_BASE_URL"] + "/reset-password/")
    assert "evil.example" not in body
    assert "evil.example" not in link


def test_new_request_replaces_old_token(app, client, reset_emails):
    with app.app_context():
        create_user()

    post_forgot(client)
    old_token = extract_token(reset_emails[0])
    post_forgot(client)
    new_token = extract_token(reset_emails[1])

    assert old_token != new_token
    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        expected_hash = hmac.new(
            app.config["SECRET_KEY"].encode("utf-8"),
            new_token.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        assert user.reset_token_hash == expected_hash

    old_page = client.get(reset_path(old_token))
    assert RESET_INVALID_MESSAGE in old_page.get_data(as_text=True)
    assert post_reset(client, old_token).status_code == 200

    response = post_reset(client, new_token)
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


@pytest.mark.parametrize(
    "error",
    [OSError("connection refused"), smtplib.SMTPException("server error")],
)
def test_email_failure_does_not_keep_new_token(
    app, client, monkeypatch, caplog, error
):
    with app.app_context():
        create_user()

    captured = []

    def failing_send_email(to, subject, body):
        captured.append(body)
        raise error

    monkeypatch.setattr(reset_module, "send_email", failing_send_email)

    with caplog.at_level(logging.WARNING, logger="app.auth.reset"):
        response = post_forgot(client, follow_redirects=True)

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert RESET_REQUEST_MESSAGE in html
    assert len(captured) == 1
    token = re.search(
        r"/reset-password/([A-Za-z0-9_-]+)", captured[0]
    ).group(1)

    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        assert user.reset_token_hash is None
        assert user.reset_token_expires_at is None

    assert "Could not send password reset email." in caplog.text
    assert token not in caplog.text
    assert "reset-password" not in caplog.text
    assert token not in html


def test_email_failure_keeps_previous_token(
    app, client, reset_emails, monkeypatch
):
    with app.app_context():
        create_user()

    post_forgot(client)
    old_token = extract_token(reset_emails[0])
    with app.app_context():
        old_hash = User.query.filter_by(email=EMAIL).first().reset_token_hash

    def failing_send_email(to, subject, body):
        raise OSError("connection refused")

    monkeypatch.setattr(reset_module, "send_email", failing_send_email)

    response = post_forgot(client, follow_redirects=True)

    assert RESET_REQUEST_MESSAGE in response.get_data(as_text=True)
    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        assert user.reset_token_hash == old_hash

    assert post_reset(client, old_token).status_code == 302


def test_reset_page_has_no_store_and_referrer_policy_headers(
    app, client, reset_emails
):
    with app.app_context():
        create_user()

    post_forgot(client)
    token = extract_token(reset_emails[0])

    response = client.get(reset_path(token))
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Referrer-Policy"] == "same-origin"

    invalid_response = client.get("/reset-password/not-a-token")
    assert invalid_response.status_code == 200
    assert invalid_response.headers["Cache-Control"] == "no-store"
    assert invalid_response.headers["Referrer-Policy"] == "same-origin"

    reset_response = post_reset(client, token)
    assert reset_response.status_code == 302
    assert reset_response.headers["Cache-Control"] == "no-store"
    assert reset_response.headers["Referrer-Policy"] == "same-origin"


def test_valid_reset_changes_password_and_clears_token(
    app, client, reset_emails
):
    with app.app_context():
        create_user()

    post_forgot(client)
    token = extract_token(reset_emails[0])

    response = post_reset(client, token)

    assert response.status_code == 302
    assert response.headers["Location"] == "/login"

    login_page = client.get("/login")
    assert RESET_SUCCESS_MESSAGE in login_page.get_data(as_text=True)

    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        assert user.reset_token_hash is None
        assert user.reset_token_expires_at is None

    old_login = client.post(
        "/login", data={"email": EMAIL, "password": PASSWORD}
    )
    assert old_login.status_code == 200
    assert "Invalid email or password." in old_login.get_data(as_text=True)

    new_login = client.post(
        "/login", data={"email": EMAIL, "password": NEW_PASSWORD}
    )
    assert new_login.status_code == 302
    assert new_login.headers["Location"] == "/dashboard"


def test_reset_token_is_single_use(app, client, reset_emails):
    with app.app_context():
        create_user()

    post_forgot(client)
    token = extract_token(reset_emails[0])

    assert post_reset(client, token).status_code == 302

    page = client.get(reset_path(token))
    assert RESET_INVALID_MESSAGE in page.get_data(as_text=True)

    second = post_reset(client, token, password="ThirdPass789!")
    assert second.status_code == 200
    assert RESET_INVALID_MESSAGE in second.get_data(as_text=True)

    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        assert user.check_password(NEW_PASSWORD) is True
        assert user.check_password("ThirdPass789!") is False


def test_expired_token_is_rejected(app, client, reset_emails):
    with app.app_context():
        create_user()

    post_forgot(client)
    token = extract_token(reset_emails[0])

    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        user.reset_token_expires_at = utcnow() - timedelta(minutes=1)
        db.session.commit()

    page = client.get(reset_path(token))
    assert RESET_INVALID_MESSAGE in page.get_data(as_text=True)

    response = post_reset(client, token)
    assert response.status_code == 200
    assert RESET_INVALID_MESSAGE in response.get_data(as_text=True)

    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        assert user.reset_token_hash is None
        assert user.reset_token_expires_at is None
        assert user.check_password(PASSWORD) is True
        assert user.check_password(NEW_PASSWORD) is False


def test_unknown_token_is_rejected(app, client):
    with app.app_context():
        create_user()

    page = client.get("/reset-password/not-a-real-token")
    assert page.status_code == 200
    assert RESET_INVALID_MESSAGE in page.get_data(as_text=True)

    response = post_reset(client, "not-a-real-token")
    assert response.status_code == 200
    assert RESET_INVALID_MESSAGE in response.get_data(as_text=True)

    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        assert user.check_password(PASSWORD) is True
        assert user.check_password(NEW_PASSWORD) is False


@pytest.mark.parametrize(
    ("password", "confirm", "message"),
    [
        ("short1", "short1", "Password must be between 8 and 128 characters."),
        (
            "alllettersonly",
            "alllettersonly",
            "Password must contain at least one number.",
        ),
        ("12345678", "12345678", "Password must contain at least one letter."),
        (NEW_PASSWORD, "DifferentPass456!", "Passwords must match."),
    ],
)
def test_reset_password_uses_registration_rules(
    app, client, reset_emails, password, confirm, message
):
    with app.app_context():
        create_user()

    post_forgot(client)
    token = extract_token(reset_emails[0])

    response = post_reset(client, token, password=password, confirm=confirm)

    assert response.status_code == 200
    assert message in response.get_data(as_text=True)
    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        assert user.check_password(PASSWORD) is True


def test_reset_ends_existing_sessions(app, client, reset_emails):
    with app.app_context():
        create_user()

    login = client.post(
        "/login", data={"email": EMAIL, "password": PASSWORD}
    )
    assert login.status_code == 302
    assert client.get("/dashboard").status_code == 200

    post_forgot(client)
    token = extract_token(reset_emails[0])
    assert post_reset(client, token).status_code == 302

    response = client.get("/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    with app.app_context():
        user = User.query.filter_by(email=EMAIL).first()
        assert user.session_version == 1


def test_forgot_and_reset_forms_have_csrf_tokens(monkeypatch):
    monkeypatch.setattr(TestingConfig, "WTF_CSRF_ENABLED", True)
    csrf_app = create_app("testing")

    with csrf_app.app_context():
        db.create_all()
        user = create_user()
        token = reset_module.generate_reset_token()
        user.reset_token_hash = reset_module.hash_reset_token(token)
        user.reset_token_expires_at = utcnow() + timedelta(minutes=30)
        db.session.commit()

    csrf_client = csrf_app.test_client()

    forgot_page = csrf_client.get("/forgot-password")
    forgot_html = forgot_page.get_data(as_text=True)
    assert forgot_page.status_code == 200
    assert forgot_html.count('name="csrf_token"') == 1
    assert (
        csrf_client.post(
            "/forgot-password", data={"email": EMAIL}
        ).status_code
        == 400
    )

    reset_page = csrf_client.get(reset_path(token))
    reset_html = reset_page.get_data(as_text=True)
    assert reset_page.status_code == 200
    assert reset_html.count('name="csrf_token"') == 1
    assert 'action="/reset-password/' in reset_html
    assert (
        csrf_client.post(
            reset_path(token),
            data={
                "password": NEW_PASSWORD,
                "confirm_password": NEW_PASSWORD,
            },
        ).status_code
        == 400
    )

    with csrf_app.app_context():
        db.session.remove()
        db.drop_all()


def test_forgot_password_rate_limit(monkeypatch, reset_emails):
    monkeypatch.setattr(TestingConfig, "RATELIMIT_ENABLED", True)
    rate_app = create_app("testing")

    with rate_app.app_context():
        db.create_all()

    rate_client = rate_app.test_client()

    for _ in range(5):
        assert (
            rate_client.post(
                "/forgot-password", data={"email": "nobody@example.com"}
            ).status_code
            == 302
        )

    assert (
        rate_client.post(
            "/forgot-password", data={"email": "nobody@example.com"}
        ).status_code
        == 429
    )
    assert rate_client.get("/forgot-password").status_code == 200

    with rate_app.app_context():
        db.session.remove()
        db.drop_all()


def test_reset_password_rate_limit(monkeypatch):
    monkeypatch.setattr(TestingConfig, "RATELIMIT_ENABLED", True)
    rate_app = create_app("testing")

    with rate_app.app_context():
        db.create_all()

    rate_client = rate_app.test_client()
    data = {"password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD}

    for _ in range(10):
        assert (
            rate_client.post(
                "/reset-password/not-a-token", data=data
            ).status_code
            == 200
        )

    assert (
        rate_client.post(
            "/reset-password/not-a-token", data=data
        ).status_code
        == 429
    )
    assert rate_client.get("/reset-password/not-a-token").status_code == 200

    with rate_app.app_context():
        db.session.remove()
        db.drop_all()
