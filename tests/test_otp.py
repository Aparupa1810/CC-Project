import hashlib
import hmac
import re
import smtplib
from datetime import timedelta

import pytest

from app import create_app
from app.auth import otp as otp_module
from app.auth.forms import OTP_FORMAT_MESSAGE
from app.extensions import db
from app.models import User, utcnow
from config import TestingConfig

EMAIL = "test.user@example.com"
PASSWORD = "FictitiousPass123!"
COOLDOWN_SECONDS = TestingConfig.OTP_RESEND_COOLDOWN_SECONDS
MAX_ATTEMPTS = TestingConfig.OTP_MAX_ATTEMPTS


@pytest.fixture(autouse=True)
def block_real_smtp(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("A test tried to connect to a real SMTP server.")

    monkeypatch.setattr(smtplib, "SMTP", fail)


def create_user(email=EMAIL, verified=False):
    user = User(name="Test User", email=email, is_verified=verified)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user


def post_login(client, email=EMAIL, password=PASSWORD, **extra):
    data = {"email": email, "password": password}
    data.update(extra)
    return client.post("/login", data=data)


def extract_code(message):
    match = re.search(r"\b(\d{6})\b", message["body"])
    assert match is not None, "OTP was not found in the email body."
    return match.group(0)


def make_logged_in_client(rate_app):
    with rate_app.app_context():
        user = create_user(verified=False)
        session_id = f"{user.id}:{user.session_version or 0}"

    rate_client = rate_app.test_client()
    with rate_client.session_transaction() as sess:
        sess["_user_id"] = session_id
        sess["_fresh"] = True
    return rate_client


def test_generate_otp_returns_six_digits():
    for _ in range(200):
        code = otp_module.generate_otp()
        assert re.fullmatch(r"\d{6}", code)


def test_hash_otp_uses_hmac_sha256_keyed_by_secret_key(app, monkeypatch):
    with app.app_context():
        digest = otp_module.hash_otp("123456")
        expected = hmac.new(
            app.config["SECRET_KEY"].encode("utf-8"),
            b"123456",
            hashlib.sha256,
        ).hexdigest()
        assert digest == expected
        assert digest != otp_module.hash_otp("654321")

        monkeypatch.setitem(app.config, "SECRET_KEY", "another-secret")
        assert otp_module.hash_otp("123456") != digest


def test_login_sends_hashed_otp_with_ten_minute_expiry(
    app, client, sent_emails
):
    with app.app_context():
        create_user(verified=False)

    before = utcnow()
    response = post_login(client)

    assert response.status_code == 302
    assert response.headers["Location"] == "/verify-email"
    assert len(sent_emails) == 1
    assert sent_emails[0]["to"] == EMAIL
    assert sent_emails[0]["subject"] == "Your verification code"

    code = extract_code(sent_emails[0])
    assert re.fullmatch(r"\d{6}", code)

    with app.app_context():
        user = db.session.get(User, 1)
        expected_hash = hmac.new(
            app.config["SECRET_KEY"].encode("utf-8"),
            code.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        assert user.otp_hash == expected_hash
        assert user.otp_hash != code
        assert len(user.otp_hash) == 64
        assert user.otp_attempts == 0
        assert user.otp_last_sent_at is not None
        assert abs(
            (user.otp_expires_at - (before + timedelta(minutes=10))).total_seconds()
        ) < 5


def test_verified_user_skips_otp_and_opens_dashboard(
    app, client, sent_emails
):
    with app.app_context():
        create_user(verified=True)

    response = post_login(client)

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"
    assert sent_emails == []
    assert client.get("/dashboard").status_code == 200


def test_login_respects_otp_cooldown(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    assert len(sent_emails) == 1

    assert client.post("/logout").status_code == 302

    response = client.post(
        "/login",
        data={"email": EMAIL, "password": PASSWORD},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert len(sent_emails) == 1
    assert b"A verification code was already sent. Check your email." in response.data


def test_correct_code_verifies_email_and_opens_dashboard(
    app, client, sent_emails
):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    code = extract_code(sent_emails[0])

    response = client.post("/verify-email", data={"code": code})

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.is_verified is True
        assert user.otp_hash is None
        assert user.otp_expires_at is None
        assert user.otp_attempts == 0

    page = client.get("/dashboard")
    assert page.status_code == 200
    assert b"Email verified successfully." in page.data
    assert b"Welcome, Test User." in page.data


def test_verification_code_is_single_use(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    code = extract_code(sent_emails[0])

    response = client.post("/verify-email", data={"code": code})
    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"

    response = client.post("/verify-email", data={"code": code})
    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.is_verified is True
        assert user.otp_hash is None


def test_wrong_code_shows_attempts_left(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    code = extract_code(sent_emails[0])
    wrong = "000000" if code != "000000" else "111111"

    response = client.post("/verify-email", data={"code": wrong})

    assert response.status_code == 200
    assert b"Incorrect code. Attempts left: 4." in response.data

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.is_verified is False
        assert user.otp_attempts == 1
        assert user.otp_hash is not None


def test_five_wrong_attempts_clear_otp(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    code = extract_code(sent_emails[0])
    wrong = "000000" if code != "000000" else "111111"

    for remaining in (4, 3, 2, 1):
        response = client.post("/verify-email", data={"code": wrong})
        assert response.status_code == 200
        assert f"Incorrect code. Attempts left: {remaining}.".encode() in response.data

    response = client.post("/verify-email", data={"code": wrong})
    assert response.status_code == 200
    assert b"Too many failed attempts. Request a new code." in response.data

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.is_verified is False
        assert user.otp_hash is None
        assert user.otp_expires_at is None
        assert user.otp_attempts == 0


def test_success_on_fifth_attempt(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    code = extract_code(sent_emails[0])
    wrong = "000000" if code != "000000" else "111111"

    for _ in range(4):
        assert client.post("/verify-email", data={"code": wrong}).status_code == 200

    response = client.post("/verify-email", data={"code": code})

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.is_verified is True
        assert user.otp_hash is None


def test_expired_code_is_rejected(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    code = extract_code(sent_emails[0])

    with app.app_context():
        user = db.session.get(User, 1)
        user.otp_expires_at = utcnow() - timedelta(minutes=1)
        db.session.commit()

    response = client.post("/verify-email", data={"code": code})

    assert response.status_code == 200
    assert b"This verification code has expired. Request a new code." in response.data

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.is_verified is False
        assert user.otp_hash is None
        assert user.otp_expires_at is None
        assert user.otp_attempts == 0


@pytest.mark.parametrize("value", ["", "12345", "1234567", "abcdef", "12 34 56"])
def test_bad_otp_format_is_rejected(app, client, sent_emails, value):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    original_hash = None
    with app.app_context():
        original_hash = db.session.get(User, 1).otp_hash

    response = client.post("/verify-email", data={"code": value})

    assert response.status_code == 200
    assert OTP_FORMAT_MESSAGE.encode() in response.data

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.is_verified is False
        assert user.otp_attempts == 0
        assert user.otp_hash == original_hash


def test_resend_respects_cooldown(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    with app.app_context():
        original_hash = db.session.get(User, 1).otp_hash

    response = client.post("/verify-email/resend", follow_redirects=True)

    assert response.status_code == 200
    assert b"Please wait before requesting a new code." in response.data
    assert len(sent_emails) == 1

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.otp_hash == original_hash


def test_resend_after_cooldown_sends_new_code(
    app, client, sent_emails, monkeypatch
):
    codes = iter(["111111", "222222"])
    monkeypatch.setattr(otp_module, "generate_otp", lambda: next(codes))

    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    assert len(sent_emails) == 1
    assert "111111" in sent_emails[0]["body"]

    assert client.post("/verify-email", data={"code": "000000"}).status_code == 200

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.otp_attempts == 1
        user.otp_last_sent_at = utcnow() - timedelta(seconds=COOLDOWN_SECONDS + 1)
        db.session.commit()

    response = client.post("/verify-email/resend", follow_redirects=True)

    assert response.status_code == 200
    assert b"A new verification code was sent to your email." in response.data
    assert len(sent_emails) == 2
    assert "222222" in sent_emails[1]["body"]

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.otp_hash == otp_module.hash_otp("222222")
        assert user.otp_attempts == 0
        assert user.is_verified is False

    response = client.post("/verify-email", data={"code": "111111"})
    assert response.status_code == 200
    assert b"Incorrect code. Attempts left: 4." in response.data

    response = client.post("/verify-email", data={"code": "222222"})
    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"

    with app.app_context():
        assert db.session.get(User, 1).is_verified is True


def test_verify_email_requires_login(client):
    response = client.get("/verify-email")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    response = client.post("/verify-email", data={"code": "123456"})
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_resend_requires_login(client):
    response = client.post("/verify-email/resend")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_verified_user_cannot_resend(app, client, sent_emails):
    with app.app_context():
        create_user(verified=True)

    assert post_login(client).status_code == 302
    assert sent_emails == []

    response = client.post("/verify-email/resend")

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"
    assert sent_emails == []


def test_verified_user_is_redirected_from_verify_page(
    app, client, sent_emails
):
    with app.app_context():
        create_user(verified=True)

    assert post_login(client).status_code == 302

    response = client.get("/verify-email")

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"


def test_verify_redirects_to_safe_next(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    response = post_login(client, next="/dashboard")
    assert response.status_code == 302
    assert response.headers["Location"].startswith("/verify-email")

    page = client.get("/verify-email?next=/dashboard")
    assert b'name="next" value="/dashboard"' in page.data

    code = extract_code(sent_emails[0])
    response = client.post(
        "/verify-email",
        data={"code": code, "next": "/dashboard"},
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"


def test_verify_drops_unsafe_next(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    code = extract_code(sent_emails[0])

    page = client.get("/verify-email?next=//evil.example")
    assert b"evil.example" not in page.data

    response = client.post(
        "/verify-email",
        data={"code": code, "next": "//evil.example"},
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"


def test_otp_check_uses_compare_digest(app, client, sent_emails, monkeypatch):
    with app.app_context():
        create_user(verified=False)

    assert post_login(client).status_code == 302
    code = extract_code(sent_emails[0])

    calls = []
    real_compare = hmac.compare_digest

    def spy(left, right):
        if isinstance(left, str) and isinstance(right, str):
            calls.append((left, right))
        return real_compare(left, right)

    monkeypatch.setattr(otp_module.hmac, "compare_digest", spy)

    response = client.post("/verify-email", data={"code": code})

    assert response.status_code == 302
    assert response.headers["Location"] == "/dashboard"
    with app.app_context():
        expected_hash = otp_module.hash_otp(code)
    assert calls == [(expected_hash, expected_hash)]


def test_unverified_user_is_blocked_from_dashboard(app, client, sent_emails):
    with app.app_context():
        create_user(verified=False)

    response = post_login(client)
    assert response.status_code == 302
    assert response.headers["Location"] == "/verify-email"

    response = client.get("/dashboard")

    assert response.status_code == 302
    assert response.headers["Location"] == "/verify-email"


@pytest.mark.parametrize(
    "error",
    [OSError("connection refused"), smtplib.SMTPException("server error")],
)
def test_email_send_failure_leaves_no_otp(
    app, client, sent_emails, monkeypatch, error
):
    def failing_send_email(to, subject, body):
        raise error

    with app.app_context():
        create_user(verified=False)

    monkeypatch.setattr(otp_module, "send_email", failing_send_email)

    response = client.post(
        "/login",
        data={"email": EMAIL, "password": PASSWORD},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Could not send the verification code. Try again later." in response.data
    assert sent_emails == []

    with app.app_context():
        user = db.session.get(User, 1)
        assert user.is_verified is False
        assert user.otp_hash is None
        assert user.otp_expires_at is None
        assert user.otp_attempts == 0
        assert user.otp_last_sent_at is None


def test_verify_template_has_csrf_tokens(monkeypatch):
    monkeypatch.setattr(TestingConfig, "WTF_CSRF_ENABLED", True)
    csrf_app = create_app("testing")

    with csrf_app.app_context():
        db.create_all()
        user = create_user(verified=False)
        session_id = f"{user.id}:{user.session_version or 0}"

    csrf_client = csrf_app.test_client()
    with csrf_client.session_transaction() as sess:
        sess["_user_id"] = session_id
        sess["_fresh"] = True

    response = csrf_client.get("/verify-email")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert html.count('name="csrf_token"') == 2
    assert 'action="/verify-email"' in html
    assert 'action="/verify-email/resend"' in html
    assert csrf_client.post("/verify-email/resend").status_code == 400

    with csrf_app.app_context():
        db.session.remove()
        db.drop_all()


def test_verify_email_rate_limit(monkeypatch):
    monkeypatch.setattr(TestingConfig, "RATELIMIT_ENABLED", True)
    rate_app = create_app("testing")

    with rate_app.app_context():
        db.create_all()

    rate_client = make_logged_in_client(rate_app)
    wrong = {"code": "000000"}

    for _ in range(10):
        assert rate_client.post("/verify-email", data=wrong).status_code == 200

    assert rate_client.post("/verify-email", data=wrong).status_code == 429
    assert rate_client.get("/verify-email").status_code == 200

    with rate_app.app_context():
        db.session.remove()
        db.drop_all()


def test_resend_otp_rate_limit(monkeypatch, sent_emails):
    monkeypatch.setattr(TestingConfig, "RATELIMIT_ENABLED", True)
    rate_app = create_app("testing")

    with rate_app.app_context():
        db.create_all()

    rate_client = make_logged_in_client(rate_app)

    for _ in range(5):
        assert rate_client.post("/verify-email/resend").status_code == 302

    assert rate_client.post("/verify-email/resend").status_code == 429

    with rate_app.app_context():
        db.session.remove()
        db.drop_all()
