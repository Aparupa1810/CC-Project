import pytest

from app import create_app
from app.auth import routes as auth_routes
from app.extensions import db
from app.models import User
from config import TestingConfig

EMAIL = "test.user@example.com"
PASSWORD = "FictitiousPass123!"
INVALID_LOGIN_MESSAGE = "Invalid email or password."


def create_user(email=EMAIL, verified=True):
    user = User(name="Test User", email=email, is_verified=verified)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def post_login(client, email=EMAIL, password=PASSWORD, **extra):
    data = {"email": email, "password": password}
    data.update(extra)
    return client.post("/login", data=data)


def test_login_success_with_mixed_case_email(app, client):
    with app.app_context():
        create_user()

    with client.session_transaction() as sess:
        sess["stale_key"] = "old value"

    response = post_login(client, email="  Test.User@Example.com  ")

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"
    assert client.get_cookie("remember_token") is None

    with client.session_transaction() as sess:
        assert "stale_key" not in sess
        assert sess["_user_id"] == "1:0"

    response = client.get("/dashboard")
    assert response.status_code == 200
    assert b"Login successful." in response.data
    assert b"Welcome, Test User." in response.data

    with app.app_context():
        assert db.session.get(User, 1).session_version == 0


def test_unverified_user_must_verify_email(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    response = post_login(client)

    assert response.status_code == 302
    assert response.headers["Location"] == "/verify-email"
    assert len(sent_emails) == 1

    response = client.get("/dashboard")
    assert response.status_code == 302
    assert response.headers["Location"] == "/verify-email"


def test_login_rejects_wrong_password(app, client):
    with app.app_context():
        create_user()

    response = post_login(client, password="WrongPass123")

    assert response.status_code == 200
    assert INVALID_LOGIN_MESSAGE.encode() in response.data

    with client.session_transaction() as sess:
        assert "_user_id" not in sess


def test_unknown_email_uses_dummy_hash(app, client, monkeypatch):
    checked_hashes = []
    real_check = auth_routes.check_password_hash

    def spy(password_hash, password):
        checked_hashes.append(password_hash)
        return real_check(password_hash, password)

    monkeypatch.setattr(auth_routes, "check_password_hash", spy)

    response = post_login(client, email="nobody@example.com")

    assert response.status_code == 200
    assert INVALID_LOGIN_MESSAGE.encode() in response.data
    assert checked_hashes == [auth_routes.DUMMY_PASSWORD_HASH]

    with client.session_transaction() as sess:
        assert "_user_id" not in sess


def test_dashboard_requires_login(client):
    response = client.get("/dashboard")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]
    assert b"Please log in to continue." in client.get(
        response.headers["Location"]
    ).data


def test_logout_increments_session_version(app, client):
    with app.app_context():
        create_user()

    assert post_login(client).status_code == 302

    response = client.post("/logout")

    assert response.status_code == 302
    assert response.headers["Location"] == "/"

    with app.app_context():
        assert db.session.get(User, 1).session_version == 1

    response = client.get("/", follow_redirects=True)
    assert b"You have been logged out." in response.data

    response = client.get("/dashboard")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_logout_requires_post(app, client):
    with app.app_context():
        create_user()

    assert post_login(client).status_code == 302
    assert client.get("/logout").status_code == 405


def test_logout_requires_login(app, client):
    response = client.post("/logout")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_old_cookie_is_rejected_after_logout(app, client):
    with app.app_context():
        create_user()

    assert post_login(client).status_code == 302
    old_cookie = client.get_cookie("session").value
    assert client.post("/logout").status_code == 302

    old_client = app.test_client()
    old_client.set_cookie("session", old_cookie)

    response = old_client.get("/dashboard")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_login_redirects_to_safe_next(app, client):
    with app.app_context():
        create_user()

    response = post_login(client, next="/dashboard")

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"


def test_login_redirects_to_safe_query_next(app, client):
    with app.app_context():
        create_user()

    response = client.post(
        "/login?next=/dashboard",
        data={"email": EMAIL, "password": PASSWORD},
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"


def test_login_form_keeps_safe_next(app, client):
    response = client.get("/login?next=/dashboard")

    assert response.status_code == 200
    assert b'name="next" value="/dashboard"' in response.data


def test_login_form_drops_unsafe_next(app, client):
    response = client.get("/login?next=//evil.example")

    assert response.status_code == 200
    assert b"//evil.example" not in response.data


@pytest.mark.parametrize(
    "next_value",
    [
        "//evil.example",
        "https://evil.example",
        "http://evil.example",
        "/\\evil.example",
        "\\\\evil.example",
        "javascript:alert(1)",
        "dashboard",
        "/dash\nboard",
        "/dash\rboard",
        "/dash\tboard",
        "/dash\x7fboard",
    ],
)
def test_unsafe_next_falls_back_to_dashboard(app, client, next_value):
    with app.app_context():
        create_user()

    response = post_login(client, next=next_value)

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"


def test_login_rate_limit(monkeypatch):
    monkeypatch.setattr(TestingConfig, "RATELIMIT_ENABLED", True)
    rate_app = create_app("testing")
    with rate_app.app_context():
        db.create_all()
        create_user()

    rate_client = rate_app.test_client()
    wrong = {"email": EMAIL, "password": "WrongPass123"}

    for _ in range(10):
        assert rate_client.post("/login", data=wrong).status_code == 200

    assert rate_client.post("/login", data=wrong).status_code == 429
    assert rate_client.get("/login").status_code == 200

    with rate_app.app_context():
        db.session.remove()
        db.drop_all()
