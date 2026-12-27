# Architecture

This document describes what is built in this repository and how it is
deployed now.

## Deployment view (current)

```mermaid
flowchart LR
    User[User browser] -->|HTTPS| Vercel[Vercel<br/>serverless Python function<br/>api/index.py]
    Vercel -->|transaction pooler, port 6543<br/>sslmode=require| Pooler[Supabase pooler<br/>aws-1-eu-west-1.pooler.supabase.com]
    Pooler --> PG[(Supabase PostgreSQL 17<br/>users, alembic_version)]
    Vercel -->|SMTP 587 STARTTLS| Gmail[Gmail SMTP<br/>App Password]
    Gmail --> Inbox[User inbox<br/>OTP and reset link]
    Dev[Local dev<br/>127.0.0.1:5000<br/>python -m flask run] -->|session pooler, port 5432| Pooler
    Dev -->|SMTP 587 STARTTLS| Gmail
```

- Local development runs on `127.0.0.1:5000` with the same Supabase
  PostgreSQL database through the session pooler (port 5432). Gmail SMTP
  sends verification codes and reset links in both local and deployed runs.
- Production runs as one Vercel serverless function (`api/index.py`). Every
  route goes to the Flask app (`vercel.json`). Each function instance opens a
  `NullPool` connection to the Supabase transaction pooler and closes it after
  the request.
- `config.py` turns `postgres://` / `postgresql://` (`DATABASE_URL`) into
  `postgresql+psycopg://`, percent-encodes the password, removes the
  `pgbouncer` query option, and disables prepared statements on port 6543.

## Request flow (inside the app)

```mermaid
flowchart LR
    Browser[Browser] --> Flask[Flask app factory<br/>app/__init__.py]
    Flask --> Main[main blueprint]
    Flask --> Auth[auth blueprint]
    Main --> DB[(Supabase PostgreSQL)]
    Auth --> DB
    Auth --> Mail[SMTP: Gmail]
    Flask --> Limiter[Flask-Limiter]
    Flask --> CSRF[Flask-WTF CSRF]
    Flask --> Login[Flask-Login]
```

## Project layout

```
user-management-system/
  run.py                 entry point for local Flask CLI
  config.py              loads .env, builds database URL, engine options, configs
  requirements.txt       Python dependencies
  vercel.json            routes all paths to api/index.py
  api/
    index.py             Vercel entry: create_app()
  app/
    __init__.py          app factory, blueprints, error handlers, security headers
    extensions.py        db, migrate, login_manager, csrf, limiter
    models.py            User model
    mail.py              send_email() with smtplib
    auth/
      routes.py          register, login, logout, verify, resend, forgot/reset
      forms.py           WTForms validators and fields
      otp.py             OTP create, hash, verify, expiry, cooldown
      reset.py           reset token helpers
    main/
      routes.py          home page and dashboard
    templates/           Jinja2 pages (base, auth, main, errors)
    static/css/          style.css
  migrations/            Alembic migrations (initial schema, login timestamps)
    versions/
  tests/                 pytest suite (SQLite in memory)
  docs/
    ARCHITECTURE.md      this file
    SCALING.md           proposal for 10,000 concurrent users
  .env                   local secrets (not committed)
  instance/app.db        SQLite file for local fallback only
```

## Main parts

- `app/__init__.py`: creates the app, checks production config, registers
  blueprints, extensions, and error handlers (400, 404, 429, 500).
- `app/auth`: registration with form validation, login and logout, email OTP
  verification, forgot password and password reset.
- `app/main`: home page and personalised dashboard.
- `app/models.py`: `User` model and helpers.
- `app/extensions.py`: database, migrations, login manager, CSRF, limiter.
- `migrations/`: Alembic migration files.
- `tests/`: pytest suite.

## Data

- One `users` table stores account data, OTP hash and expiry, reset token hash
  and expiry, session version, and login timestamps.
- Passwords, OTPs, and reset tokens are stored only as hashes.
- Deployed and local runs use Supabase PostgreSQL 17 through the Supabase
  pooler. Local tests use SQLite in memory. SQLite (`instance/app.db`) is only
  the fallback when `DATABASE_URL` is not set.
- `flask --app run.py db upgrade` applies the migrations. Use the session
  pooler (port 5432) for migrations.

## Sessions and security

- Login state is a signed session cookie plus `session_version` in the user
  row. Logout or password reset increases `session_version`, so old sessions
  stop working.
- CSRF tokens protect every form.
- Flask-Limiter limits login, registration, verify, resend, and password reset
  requests. The store is `memory://` by default, so limits apply per process
  or per serverless instance.
- Security headers: `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`, and `Cache-Control: no-store` on sensitive pages.
- Production startup fails if `SECRET_KEY`, `APP_BASE_URL`, or SMTP settings
  are weak or missing.

## Email

- `app/mail.py` sends plain-text email with `smtplib.SMTP` over STARTTLS on
  port 587 and logs in with the Gmail address and App Password.
- OTP and reset emails are sent inside the request. SMTP is synchronous, so
  email latency adds to response time.

## Known limitations

See [KNOWN_LIMITATIONS.md](../KNOWN_LIMITATIONS.md).
