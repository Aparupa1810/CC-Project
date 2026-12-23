import hashlib
import hmac
import logging
import secrets
import smtplib
from datetime import timedelta

from flask import current_app, url_for

from app.extensions import db
from app.mail import send_email
from app.models import User, utcnow

logger = logging.getLogger(__name__)


def generate_reset_token() -> str:
    return secrets.token_urlsafe(32)


def hash_reset_token(token: str) -> str:
    key = current_app.config["SECRET_KEY"].encode("utf-8")
    return hmac.new(key, token.encode("utf-8"), hashlib.sha256).hexdigest()


def find_user_by_reset_token(token: str):
    if not token:
        return None
    token_hash = hash_reset_token(token)
    return User.query.filter_by(reset_token_hash=token_hash).first()


def reset_token_expired(user) -> bool:
    if user.reset_token_expires_at is None:
        return True
    return utcnow() > user.reset_token_expires_at


def build_reset_link(token: str) -> str:
    base = current_app.config["APP_BASE_URL"].rstrip("/")
    path = url_for("auth.reset_password", token=token)
    return f"{base}{path}"


def send_reset_email(user, link: str) -> None:
    minutes = current_app.config["RESET_TOKEN_EXPIRY_MINUTES"]
    body = (
        f"Hello {user.name},\n\n"
        "Use this link to reset your password:\n\n"
        f"{link}\n\n"
        f"This link expires in {minutes} minutes and works only once.\n\n"
        "If you did not ask for a password reset, you can ignore this email.\n"
    )
    send_email(user.email, "Reset your password", body)


def request_password_reset(email: str) -> None:
    """Store a new token hash and send the link. Fail quietly and safely."""
    user = User.query.filter_by(email=email).first()
    if user is None:
        return

    token = generate_reset_token()
    link = build_reset_link(token)
    user.reset_token_hash = hash_reset_token(token)
    user.reset_token_expires_at = utcnow() + timedelta(
        minutes=current_app.config["RESET_TOKEN_EXPIRY_MINUTES"]
    )

    try:
        send_reset_email(user, link)
    except (OSError, smtplib.SMTPException):
        db.session.rollback()
        logger.warning("Could not send password reset email.")
        return

    db.session.commit()
