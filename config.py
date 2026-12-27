import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.pool import NullPool

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _encode_password(url: str) -> str:
    """Percent-encode special characters in the password.

    A raw '@' or '#' in the password breaks URL parsing, so the host is read
    with part of the password in it. This keeps already-encoded values intact.
    """
    from urllib.parse import quote, urlsplit, urlunsplit

    parts = urlsplit(url)
    if "@" not in parts.netloc:
        return url
    userinfo, host = parts.netloc.rsplit("@", 1)
    if ":" not in userinfo:
        return url
    user, password = userinfo.split(":", 1)
    user = quote(user, safe="%")
    password = quote(password, safe="%")
    return urlunsplit(parts._replace(netloc=f"{user}:{password}@{host}"))


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///app.db")
    if url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    url = _encode_password(url)
    if url.startswith("postgresql+psycopg://") and "pgbouncer=" in url:
        # Supabase URLs for other clients can include ?pgbouncer=true.
        # psycopg does not know this option, so remove it.
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

        parts = urlsplit(url)
        query = [(k, v) for k, v in parse_qsl(parts.query) if k != "pgbouncer"]
        url = urlunsplit(parts._replace(query=urlencode(query)))
    return url


def engine_options(url: str) -> dict:
    options = {"pool_pre_ping": True}
    if url.startswith("postgresql"):
        # The Supabase transaction pooler (port 6543) does not support
        # prepared statements, so turn them off for psycopg.
        if ":6543" in url:
            options["connect_args"] = {"prepare_threshold": None}
        if os.getenv("VERCEL"):
            # Serverless functions must not keep a pool of open connections.
            options["poolclass"] = NullPool
    return options


def _base_url() -> str:
    """Site address used in email links (for example password reset).

    APP_BASE_URL wins. If it is not set on Vercel, use the Vercel system
    variables that hold the public site domain, so links are not localhost.
    """
    url = (os.getenv("APP_BASE_URL") or "").strip().rstrip("/")
    vercel_host = (
        os.getenv("VERCEL_PROJECT_PRODUCTION_URL") or os.getenv("VERCEL_URL") or ""
    ).strip()
    is_local = url.startswith("http://localhost") or url.startswith(
        "http://127.0.0.1"
    )
    if url and not (is_local and vercel_host):
        return url
    if vercel_host:
        if not vercel_host.startswith("http"):
            vercel_host = "https://" + vercel_host
        return vercel_host.rstrip("/")
    return url or "http://localhost:5000"


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-change-me")
    APP_BASE_URL = _base_url()

    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = SESSION_COOKIE_SECURE

    WTF_CSRF_ENABLED = True
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True

    OTP_EXPIRY_MINUTES = int(os.getenv("OTP_EXPIRY_MINUTES", "10"))
    OTP_MAX_ATTEMPTS = int(os.getenv("OTP_MAX_ATTEMPTS", "5"))
    OTP_RESEND_COOLDOWN_SECONDS = int(os.getenv("OTP_RESEND_COOLDOWN_SECONDS", "60"))
    RESET_TOKEN_EXPIRY_MINUTES = int(os.getenv("RESET_TOKEN_EXPIRY_MINUTES", "30"))

    # Email (SMTP: Gmail with an App Password, or local Mailpit).
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "no-reply@example.test")

    # SMTP settings.
    MAIL_SERVER = os.getenv("MAIL_SERVER", "localhost")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "1025"))
    MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "false").lower() == "true"
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")


class DevelopmentConfig(Config):
    DEBUG = True


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    RATELIMIT_ENABLED = False
    WTF_CSRF_ENABLED = False


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True


CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
