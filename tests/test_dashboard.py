import re

import pytest

from app.extensions import db
from app.models import User

EMAIL = "test.user@example.com"
EMAIL2 = "second.user@example.com"
PASSWORD = "FictitiousPass123!"


def create_user(email=EMAIL, name="Test User", verified=True):
    user = User(name=name, email=email, is_verified=verified)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def extract_code(message):
    match = re.search(r"\b(\d{6})\b", message["body"])
    assert match is not None
    return match.group(0)


def test_dashboard_shows_user_details(app, client):
    with app.app_context():
        create_user()

    client.post("/login", data={"email": EMAIL, "password": PASSWORD})

    response = client.get("/dashboard")

    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Test User" in html
    assert EMAIL in html
    assert "Verified" in html
    assert "UTC" in html


def test_dashboard_shows_correct_user_for_each_account(app, client):
    with app.app_context():
        create_user(email=EMAIL, name="First User")
        create_user(email=EMAIL2, name="Second User")

    client.post("/login", data={"email": EMAIL, "password": PASSWORD})
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert b"First User" in response.data
    assert EMAIL.encode() in response.data
    assert b"Second User" not in response.data

    client.post("/logout")

    client.post("/login", data={"email": EMAIL2, "password": PASSWORD})
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert b"Second User" in response.data
    assert EMAIL2.encode() in response.data
    assert b"First User" not in response.data


def test_first_login_shows_first_login_message(app, client):
    with app.app_context():
        create_user(verified=True)

    client.post("/login", data={"email": EMAIL, "password": PASSWORD})

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert b"This is your first login" in response.data

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.last_login_at is not None
        assert user.previous_login_at is None


def test_later_login_shows_previous_login_time(app, client):
    with app.app_context():
        create_user(verified=True)

    client.post("/login", data={"email": EMAIL, "password": PASSWORD})
    client.post("/logout")
    client.post("/login", data={"email": EMAIL, "password": PASSWORD})

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert b"This is your first login" not in response.data
    assert b"UTC" in response.data

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.previous_login_at is not None


def test_unverified_user_is_redirected_from_dashboard(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    response = client.post("/login", data={"email": EMAIL, "password": PASSWORD})

    assert response.status_code == 302
    assert response.headers["Location"] == "/verify-email"

    response = client.get("/dashboard")

    assert response.status_code == 302
    assert response.headers["Location"] == "/verify-email"


def test_unverified_user_verifying_sets_last_login_only(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    client.post("/login", data={"email": EMAIL, "password": PASSWORD})

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.last_login_at is None
        assert user.previous_login_at is None

    code = extract_code(sent_emails[0])
    client.post("/verify-email", data={"code": code})

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.last_login_at is not None
        assert user.previous_login_at is None


def test_logged_out_user_is_blocked_from_dashboard(client):
    response = client.get("/dashboard")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_dashboard_has_no_store_cache_control(app, client):
    with app.app_context():
        create_user(verified=True)

    client.post("/login", data={"email": EMAIL, "password": PASSWORD})

    response = client.get("/dashboard")

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
