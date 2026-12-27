import os

from flask import Flask, render_template, request
from config import CONFIGS, engine_options
from app.extensions import csrf, db, limiter, login_manager, migrate


def create_app(config_name: str | None = None) -> Flask:
    app = Flask(__name__)
    name = config_name or os.getenv("APP_ENV", "development")

    if name not in CONFIGS:
        raise ValueError(f"Unknown APP_ENV: {name}")

    app.config.from_object(CONFIGS[name])
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = engine_options(
        app.config["SQLALCHEMY_DATABASE_URI"]
    )

    if name == "production":
        secret = app.config.get("SECRET_KEY", "")
        weak_secrets = {"dev-only-change-me", "replace-with-a-long-random-value"}
        if len(secret) < 32 or secret in weak_secrets:
            raise RuntimeError("Set a strong SECRET_KEY in .env before running in production.")
        base_url = app.config.get("APP_BASE_URL", "")
        if not base_url.startswith("https://") or len(base_url) <= len("https://"):
            raise RuntimeError(
                "Set APP_BASE_URL to your https site URL in .env before running in production."
            )
        mail_server = (app.config.get("MAIL_SERVER") or "").strip()
        mail_sender = (app.config.get("MAIL_DEFAULT_SENDER") or "").strip()
        sender_address = mail_sender.rsplit("<", 1)[-1].rstrip(">").strip()
        if not mail_server or mail_server.lower() == "localhost":
            raise RuntimeError(
                "Set MAIL_SERVER (not localhost) in .env before running in production."
            )
        if not sender_address or sender_address.lower().endswith("@example.test"):
            raise RuntimeError(
                "Set MAIL_DEFAULT_SENDER (not @example.test) in .env before running in production."
            )
        if not (app.config.get("MAIL_USERNAME") or "").strip() or not (
            app.config.get("MAIL_PASSWORD") or ""
        ).strip():
            raise RuntimeError(
                "Set MAIL_USERNAME and MAIL_PASSWORD in .env before running in production."
            )

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to continue."
    login_manager.login_message_category = "info"

    from app.auth import bp as auth_bp
    from app.main import bp as main_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)

    from app.models import User

    @login_manager.user_loader
    def load_user(user_key: str):
        try:
            user_id, session_version = user_key.split(":", 1)
            user = db.session.get(User, int(user_id))
            if user is not None and int(session_version) == user.session_version:
                return user
        except (ValueError, AttributeError):
            return None
        return None

    sensitive_endpoints = {
        "auth.login",
        "auth.register",
        "auth.verify_otp",
        "auth.forgot_password",
        "auth.reset_password",
        "main.dashboard",
    }

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.endpoint in sensitive_endpoints:
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(400)
    def bad_request(error):
        return render_template("errors/400.html"), 400

    @app.errorhandler(404)
    def not_found(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(429)
    def too_many_requests(error):
        return render_template("errors/429.html"), 429

    @app.errorhandler(500)
    def server_error(error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

    return app
