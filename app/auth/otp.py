import hashlib
import hmac
import secrets
import smtplib
from datetime import timedelta

from flask import current_app

from app.extensions import db
from app.mail import send_email
from app.models import utcnow


class OTPEmailError(Exception):
    """Raised when the verification email cannot be sent."""


def generate_otp() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(otp: str) -> str:
    key = current_app.config["SECRET_KEY"].encode("utf-8")
    return hmac.new(key, otp.encode("utf-8"), hashlib.sha256).hexdigest()


def otp_matches(otp: str, otp_hash: str | None) -> bool:
    if not otp_hash:
        return False
    return hmac.compare_digest(hash_otp(otp), otp_hash)


def can_resend_otp(user) -> bool:
    if user.otp_last_sent_at is None:
        return True
    cooldown = current_app.config["OTP_RESEND_COOLDOWN_SECONDS"]
    return utcnow() >= user.otp_last_sent_at + timedelta(seconds=cooldown)


def send_otp_email(user, otp: str) -> None:
    minutes = current_app.config["OTP_EXPIRY_MINUTES"]
    body = (
        f"Hello {user.name},\n\n"
        f"Your verification code is {otp}.\n\n"
        f"This code expires in {minutes} minutes.\n\n"
        "If you did not try to log in, you can ignore this email.\n"
    )
    send_email(user.email, "Your verification code", body)


def issue_otp(user) -> bool:
    """Send a new OTP if the cooldown allows it. Return True when sent."""
    if not can_resend_otp(user):
        return False

    otp = generate_otp()
    now = utcnow()
    user.otp_hash = hash_otp(otp)
    user.otp_expires_at = now + timedelta(
        minutes=current_app.config["OTP_EXPIRY_MINUTES"]
    )
    user.otp_attempts = 0
    user.otp_last_sent_at = now

    try:
        send_otp_email(user, otp)
    except (OSError, smtplib.SMTPException) as exc:
        db.session.rollback()
        raise OTPEmailError from exc

    db.session.commit()
    return True
