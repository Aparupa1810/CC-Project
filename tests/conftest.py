import pytest

from app import create_app
from app.extensions import db


@pytest.fixture
def app():
    application = create_app("testing")
    with application.app_context():
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def sent_emails(monkeypatch):
    from app.auth import otp as otp_module

    emails = []

    def fake_send_email(to, subject, body):
        emails.append({"to": to, "subject": subject, "body": body})

    monkeypatch.setattr(otp_module, "send_email", fake_send_email)
    return emails
