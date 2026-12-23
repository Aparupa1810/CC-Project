from flask import make_response, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.main import bp


@bp.route("/")
def index():
    return render_template("main/index.html")


@bp.route("/dashboard")
@login_required
def dashboard():
    if not current_user.is_verified:
        return redirect(url_for("auth.verify_otp"))
    response = make_response(render_template("main/dashboard.html"))
    response.headers["Cache-Control"] = "no-store"
    return response
