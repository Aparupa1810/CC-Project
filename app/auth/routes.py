from flask import flash, redirect, render_template, url_for
from sqlalchemy.exc import IntegrityError

from app.auth import bp
from app.auth.forms import DUPLICATE_EMAIL_MESSAGE, RegistrationForm
from app.extensions import db
from app.models import User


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
