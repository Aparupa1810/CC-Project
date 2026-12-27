# Architecture

This document describes what is built in this repository.

## Request flow

```mermaid
flowchart LR
    Browser[Browser] --> Flask[Flask app factory]
    Flask --> Main[main blueprint]
    Flask --> Auth[auth blueprint]
    Main --> DB[(SQLite or PostgreSQL)]
    Auth --> DB
    Auth --> Mail[SMTP: Gmail or Mailpit]
    Flask --> Limiter[Flask-Limiter]
    Flask --> CSRF[Flask-WTF CSRF]
    Flask --> Login[Flask-Login]
```

## Main parts

- `app/__init__.py`: creates the Flask app, registers blueprints, extensions, and error handlers.
- `app/auth`: registration, login, logout, email verification, password reset.
- `app/main`: home page and dashboard.
- `app/models.py`: `User` model and helpers.
- `app/extensions.py`: database, migrations, login manager, CSRF, limiter.
- `migrations/`: Alembic migration files.
- `tests/`: pytest test suite.

## Data

- One `users` table stores account data, OTP hash and expiry, reset token hash and expiry, session version, and login timestamps.
- Passwords, OTPs, and reset tokens are stored only as hashes.
- SQLite is used by default for local tests. Supabase PostgreSQL is used through
  `DATABASE_URL`; on Vercel, connect with the transaction pooler (port 6543).
- Email is sent with SMTP: Gmail SMTP in production and Mailpit SMTP locally.
  Email is sent inside the request. Response time can reveal whether an account exists.
