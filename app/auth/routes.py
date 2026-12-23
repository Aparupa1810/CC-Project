from urllib.parse import urlsplit

from flask import flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from app.auth import bp
from app.auth.forms import DUPLICATE_EMAIL_MESSAGE, LoginForm, RegistrationForm
from app.extensions import db, limiter
from app.models import User

INVALID_LOGIN_MESSAGE = "Invalid email or password."
DUMMY_PASSWORD_HASH = generate_password_hash("not-a-real-password")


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
            flash("Login successful.", "success")
            return redirect(safe_next_url(next_url) or url_for("main.dashboard"))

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
