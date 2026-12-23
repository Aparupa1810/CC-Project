from urllib.parse import urlsplit

from flask import (
    after_this_request,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app.auth import bp
from app.auth.forms import (
    DUPLICATE_EMAIL_MESSAGE,
    ForgotPasswordForm,
    LoginForm,
    OTPForm,
    RegistrationForm,
    ResetPasswordForm,
)
from app.auth.otp import OTPEmailError, issue_otp, otp_matches
from app.auth.reset import (
    find_user_by_reset_token,
    request_password_reset,
    reset_token_expired,
)
from app.extensions import db, limiter
from app.models import User, utcnow

INVALID_LOGIN_MESSAGE = "Invalid email or password."
DUMMY_PASSWORD_HASH = generate_password_hash("not-a-real-password")
OTP_SENT_MESSAGE = "We sent a verification code to your email."
OTP_ALREADY_SENT_MESSAGE = "A verification code was already sent. Check your email."
OTP_RESEND_COOLDOWN_MESSAGE = "Please wait before requesting a new code."
OTP_RESEND_SENT_MESSAGE = "A new verification code was sent to your email."
OTP_SEND_FAILED_MESSAGE = "Could not send the verification code. Try again later."
OTP_INCORRECT_MESSAGE = "Incorrect code. Attempts left: {remaining}."
OTP_TOO_MANY_MESSAGE = "Too many failed attempts. Request a new code."
OTP_EXPIRED_MESSAGE = "This verification code has expired. Request a new code."
OTP_MISSING_MESSAGE = "No active verification code. Request a new code."
RESET_REQUEST_MESSAGE = (
    "If an account exists for that email, we sent a password reset link."
)
RESET_INVALID_MESSAGE = "This password reset link is invalid or has expired."
RESET_SUCCESS_MESSAGE = "Your password was reset. Please log in."


def safe_next_url(target):
    if not target:
        return None
    candidate = target.strip()
    if not candidate.startswith("/"):
        return None
    if candidate.startswith("//") or "\\" in candidate:
        return None
    parts = urlsplit(candidate)
    if parts.scheme or parts.netloc:
        return None
    if any(ord(char) < 32 or ord(char) == 127 for char in candidate):
        return None
    return candidate


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def register():
    form = RegistrationForm()

    if form.validate_on_submit():
        user = User(
            name=form.name.data,
            email=form.email.data,
            is_verified=False,
        )
        user.set_password(form.password.data)

        try:
            db.session.add(user)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            form.email.errors = list(form.email.errors) + [
                DUPLICATE_EMAIL_MESSAGE
            ]
        else:
            flash("Registration successful.", "success")
            return redirect(url_for("main.index"))

    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    form = LoginForm()
    next_url = request.args.get("next") or request.form.get("next")

    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()

        if user is None:
            check_password_hash(DUMMY_PASSWORD_HASH, form.password.data)
            form.password.errors = list(form.password.errors) + [
                INVALID_LOGIN_MESSAGE
            ]
        elif not user.check_password(form.password.data):
            form.password.errors = list(form.password.errors) + [
                INVALID_LOGIN_MESSAGE
            ]
        else:
            session.clear()
            login_user(user, remember=False)
            if user.is_verified:
                user.previous_login_at = user.last_login_at
                user.last_login_at = utcnow()
                db.session.commit()
                flash("Login successful.", "success")
                return redirect(
                    safe_next_url(next_url) or url_for("main.dashboard")
                )

            try:
                sent = issue_otp(user)
            except OTPEmailError:
                flash(OTP_SEND_FAILED_MESSAGE, "error")
            else:
                flash(
                    OTP_SENT_MESSAGE if sent else OTP_ALREADY_SENT_MESSAGE,
                    "info",
                )

            target = url_for("auth.verify_otp")
            safe_next = safe_next_url(next_url)
            if safe_next:
                target = url_for("auth.verify_otp", next=safe_next)
            return redirect(target)

    return render_template(
        "auth/login.html",
        form=form,
        next=safe_next_url(next_url) or "",
    )


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    user = current_user
    user.session_version = (user.session_version or 0) + 1
    db.session.commit()
    logout_user()
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("main.index"))


@bp.route("/verify-email", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
@login_required
def verify_otp():
    if current_user.is_verified:
        return redirect(url_for("main.dashboard"))

    form = OTPForm()
    next_url = safe_next_url(request.args.get("next") or request.form.get("next"))

    if form.validate_on_submit():
        user = db.session.get(User, current_user.id)
        max_attempts = current_app.config["OTP_MAX_ATTEMPTS"]

        if not user.otp_hash or user.otp_expires_at is None:
            form.code.errors = list(form.code.errors) + [OTP_MISSING_MESSAGE]
        elif utcnow() > user.otp_expires_at:
            user.otp_hash = None
            user.otp_expires_at = None
            user.otp_attempts = 0
            db.session.commit()
            form.code.errors = list(form.code.errors) + [OTP_EXPIRED_MESSAGE]
        elif otp_matches(form.code.data, user.otp_hash):
            user.is_verified = True
            user.otp_hash = None
            user.otp_expires_at = None
            user.otp_attempts = 0
            user.previous_login_at = user.last_login_at
            user.last_login_at = utcnow()
            db.session.commit()
            flash("Email verified successfully.", "success")
            return redirect(next_url or url_for("main.dashboard"))
        else:
            user.otp_attempts = (user.otp_attempts or 0) + 1
            if user.otp_attempts >= max_attempts:
                user.otp_hash = None
                user.otp_expires_at = None
                user.otp_attempts = 0
                db.session.commit()
                form.code.errors = list(form.code.errors) + [
                    OTP_TOO_MANY_MESSAGE
                ]
            else:
                db.session.commit()
                remaining = max_attempts - user.otp_attempts
                form.code.errors = list(form.code.errors) + [
                    OTP_INCORRECT_MESSAGE.format(remaining=remaining)
                ]

    return render_template("auth/verify_otp.html", form=form, next=next_url or "")


@bp.route("/verify-email/resend", methods=["POST"])
@limiter.limit("5 per minute", methods=["POST"])
@login_required
def resend_otp():
    if current_user.is_verified:
        return redirect(url_for("main.dashboard"))

    next_url = safe_next_url(request.form.get("next"))
    user = db.session.get(User, current_user.id)

    try:
        sent = issue_otp(user)
    except OTPEmailError:
        flash(OTP_SEND_FAILED_MESSAGE, "error")
    else:
        if sent:
            flash(OTP_RESEND_SENT_MESSAGE, "success")
        else:
            flash(OTP_RESEND_COOLDOWN_MESSAGE, "error")

    target = url_for("auth.verify_otp")
    if next_url:
        target = url_for("auth.verify_otp", next=next_url)
    return redirect(target)


@bp.route("/forgot-password", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def forgot_password():
    form = ForgotPasswordForm()

    if form.validate_on_submit():
        request_password_reset(form.email.data)
        flash(RESET_REQUEST_MESSAGE, "info")
        return redirect(url_for("auth.forgot_password"))

    return render_template("auth/forgot_password.html", form=form)


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def reset_password(token):
    @after_this_request
    def add_reset_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    user = find_user_by_reset_token(token)
    if user is None:
        return render_template(
            "auth/reset_password.html",
            form=None,
            token=token,
            invalid=True,
            message=RESET_INVALID_MESSAGE,
        )

    if reset_token_expired(user):
        user.reset_token_hash = None
        user.reset_token_expires_at = None
        db.session.commit()
        return render_template(
            "auth/reset_password.html",
            form=None,
            token=token,
            invalid=True,
            message=RESET_INVALID_MESSAGE,
        )

    form = ResetPasswordForm()

    if form.validate_on_submit():
        user.set_password(form.password.data)
        user.reset_token_hash = None
        user.reset_token_expires_at = None
        user.session_version = (user.session_version or 0) + 1
        db.session.commit()
        flash(RESET_SUCCESS_MESSAGE, "success")
        return redirect(url_for("auth.login"))

    return render_template(
        "auth/reset_password.html", form=form, token=token, invalid=False
    )
