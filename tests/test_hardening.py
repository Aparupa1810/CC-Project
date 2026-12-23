import re

import pytest
import smtplib

from app import create_app
from app.extensions import db
from app.models import User
from config import TestingConfig

EMAIL = "hardening.user@example.com"
PASSWORD = "FictitiousPass123!"


def create_user(email=EMAIL, verified=True):
    user = User(name="Hardening User", email=email, is_verified=verified)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def extract_csrf(html):
    match = re.search(r'csrf_token.*?value="([^"]+)"', html, re.S)
    assert match is not None
    return match.group(1)


@pytest.fixture
def csrf_app():
    application = create_app("testing")
    application.config["WTF_CSRF_ENABLED"] = True
    with application.app_context():
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


def test_register_csrf_rejected_without_token(csrf_app):
    client = csrf_app.test_client()
    response = client.post(
        "/register",
        data={
            "name": "Hardening User",
            "email": EMAIL,
            "password": PASSWORD,
            "confirm_password": PASSWORD,
        },
    )
    assert response.status_code == 400


def test_register_csrf_accepted_with_token(csrf_app):
    client = csrf_app.test_client()
    page = client.get("/register")
    token = extract_csrf(page.get_data(as_text=True))
    response = client.post(
        "/register",
        data={
            "csrf_token": token,
            "name": "Hardening User",
            "email": EMAIL,
            "password": PASSWORD,
            "confirm_password": PASSWORD,
        },
    )
    assert response.status_code == 302


def test_login_csrf_rejected_without_token(csrf_app):
    with csrf_app.app_context():
        create_user()

    client = csrf_app.test_client()
    response = client.post(
        "/login",
        data={"email": EMAIL, "password": PASSWORD},
    )
    assert response.status_code == 400


def test_login_csrf_accepted_with_token(csrf_app):
    with csrf_app.app_context():
        create_user()

    client = csrf_app.test_client()
    page = client.get("/login")
    token = extract_csrf(page.get_data(as_text=True))
    response = client.post(
        "/login",
        data={"csrf_token": token, "email": EMAIL, "password": PASSWORD},
    )
    assert response.status_code == 302


def test_logout_csrf_rejected_without_token(csrf_app):
    with csrf_app.app_context():
        create_user()

    client = csrf_app.test_client()
    page = client.get("/login")
    token = extract_csrf(page.get_data(as_text=True))
    client.post(
        "/login",
        data={"csrf_token": token, "email": EMAIL, "password": PASSWORD},
    )

    response = client.post("/logout")
    assert response.status_code == 400


def test_logout_csrf_accepted_with_token(csrf_app):
    with csrf_app.app_context():
        create_user()

    client = csrf_app.test_client()
    page = client.get("/login")
    token = extract_csrf(page.get_data(as_text=True))
    client.post(
        "/login",
        data={"csrf_token": token, "email": EMAIL, "password": PASSWORD},
    )

    dashboard = client.get("/dashboard")
    token = extract_csrf(dashboard.get_data(as_text=True))
    response = client.post("/logout", data={"csrf_token": token})
    assert response.status_code == 302


def test_registration_rate_limit(monkeypatch):
    monkeypatch.setattr(TestingConfig, "RATELIMIT_ENABLED", True)
    rate_app = create_app("testing")
    with rate_app.app_context():
        db.create_all()

    rate_client = rate_app.test_client()
    data = {
        "name": "Rate User",
        "email": "rate.user@example.com",
        "password": PASSWORD,
        "confirm_password": PASSWORD,
    }

    for _ in range(5):
        assert rate_client.post("/register", data=data).status_code in (200, 302)

    assert rate_client.post("/register", data=data).status_code == 429
    assert rate_client.get("/register").status_code == 200

    with rate_app.app_context():
        db.session.remove()
        db.drop_all()


def test_security_headers_present(client):
    response = client.get("/")
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("Referrer-Policy") == "same-origin"


def test_no_store_on_auth_pages(client):
    for path in ("/login", "/register", "/forgot-password"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers.get("Cache-Control") == "no-store", path


def test_not_found_page_is_friendly(client):
    response = client.get("/this-page-does-not-exist")
    assert response.status_code == 404
    assert b"Page not found" in response.data
    assert b"Something went wrong" not in response.data


def test_rate_limit_page_is_friendly(monkeypatch):
    monkeypatch.setattr(TestingConfig, "RATELIMIT_ENABLED", True)
    rate_app = create_app("testing")
    with rate_app.app_context():
        db.create_all()

    rate_client = rate_app.test_client()
    data = {"email": "nobody@example.com", "password": PASSWORD}

    for _ in range(5):
        rate_client.post("/forgot-password", data=data)

    response = rate_client.post("/forgot-password", data=data)
    assert response.status_code == 429
    assert b"Too many requests" in response.data

    with rate_app.app_context():
        db.session.remove()
        db.drop_all()


def test_server_error_returns_friendly_page_without_details(app, client):
    app.config["PROPAGATE_EXCEPTIONS"] = False
    @app.route("/__boom")
    def boom():
        raise RuntimeError("secret exception details")

    response = client.get("/__boom")
    assert response.status_code == 500
    html = response.get_data(as_text=True)
    assert "Something went wrong" in html
    assert "secret exception details" not in html
