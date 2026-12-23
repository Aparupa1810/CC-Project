import os

from flask import Flask
from config import CONFIGS
from app.extensions import csrf, db, limiter, login_manager, migrate


def create_app(config_name: str | None = None) -> Flask:
    app = Flask(__name__)
    name = config_name or os.getenv("APP_ENV", "development")

    if name not in CONFIGS:
        raise ValueError(f"Unknown APP_ENV: {name}")

    app.config.from_object(CONFIGS[name])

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

    return app
