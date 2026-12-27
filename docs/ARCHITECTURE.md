# Architecture

This document describes what is built in this repository.

## Request flow

```mermaid
flowchart LR
    Browser[Browser] -->|HTTPS| Vercel[Vercel: api/index.py]
    Vercel --> Flask[Flask app factory]
    Flask --> Main[main blueprint]
    Flask --> Auth[auth blueprint]
    Main --> DB[(Supabase PostgreSQL)]
    Auth --> DB
    Auth --> Mail[Gmail SMTP]
    Flask --> Limiter[Flask-Limiter]
    Flask --> CSRF[Flask-WTF CSRF]
    Flask --> Login[Flask-Login]
```

Vercel runs the Flask app as one Python function. For local runs, `run.py`
starts the same app on Flask's development server.

## Project layout

- `config.py`: configuration classes (`Config`, `DevelopmentConfig`,
  `TestingConfig`, `ProductionConfig`). Loads `.env`, converts database URLs
  to `postgresql+psycopg://`, and removes `pgbouncer=true`. Sets engine options
  for the transaction pooler (port 6543) and Vercel (`NullPool`).
- `app/__init__.py`: `create_app()`. Applies the config, runs the production
  start checks, starts extensions, registers blueprints, security headers,
  and error handlers.
- `app/extensions.py`: `db`, `migrate`, `login_manager`, `csrf`, `limiter`.
- `app/models.py`: `User` model.
- `app/mail.py`: `send_email()` sends one plain-text message with `smtplib`.
  Uses STARTTLS when `MAIL_USE_TLS` is true and logs in when `MAIL_USERNAME`
  is set. Timeout is 10 seconds. Errors are `OSError`.
- `app/auth/`: registration, login, logout, email verification, and password
  reset.
  - `forms.py`: WTForms forms and validation.
  - `otp.py`: 6-digit OTP generation, HMAC-SHA256 hash, expiry, attempts,
    resend cooldown, and OTP email text.
  - `reset.py`: reset token generation, HMAC-SHA256 hash, expiry, reset link
    from `APP_BASE_URL`, and reset email text.
  - `routes.py`: routes and rate limits.
- `app/main/`: home page (`/`) and dashboard (`/dashboard`).
- `app/static/css/style.css`: page styles.
- `app/templates/`: Jinja templates for `auth/`, `main/`, and `errors/`.
- `migrations/`: Alembic files and two migrations: initial schema and login
  timestamps.
- `tests/`: pytest tests. They use an in-memory SQLite database and replace
  `send_email` with a test double.
- `api/index.py`: Vercel entry file. Calls `create_app()` and exposes `app`.
- `vercel.json`: Vercel build and route settings. Sends every route to
  `api/index.py`.

## Routes

| Method | Path | Login needed | Rate limit (POST) |
|---|---|---|---|
| GET | `/` | No | — |
| GET, POST | `/register` | No | 5 per minute |
| GET, POST | `/login` | No | 10 per minute |
| POST | `/logout` | Yes | — |
| GET, POST | `/verify-email` | Yes | 10 per minute |
| POST | `/verify-email/resend` | Yes | 5 per minute |
| GET, POST | `/forgot-password` | No | 5 per minute |
| GET, POST | `/reset-password/<token>` | No | 10 per minute |
| GET | `/dashboard` | Yes | — |

Rate limits use the client IP (`get_remote_address`). The limit store is set by
`RATELIMIT_STORAGE_URI` (`memory://` by default).

## Main flows

- **Register**: check the form, hash the password, save the user with
  `is_verified=False`.
- **Login**: check the password. On success, clear the session and log the
  user in. If the user is verified, save login times and open the dashboard.
  If not verified, create and send an OTP, then open the OTP page.
- **Verify email**: check the hash of the code with `hmac.compare_digest`.
  A correct code sets `is_verified=True` and saves login times. A wrong code
  adds one attempt. After `OTP_MAX_ATTEMPTS` (5) wrong codes, the code is
  removed. Expired codes are removed.
- **Resend OTP**: send a new code only if `OTP_RESEND_COOLDOWN_SECONDS` (60)
  has passed since the last send.
- **Forgot password**: for a known email, save a hashed token and send a link
  with `APP_BASE_URL`. The page shows the same message for known and unknown
  emails.
- **Reset password**: check the token hash and expiry, set the new password,
  remove the token, and increase `session_version` so old sessions stop.
- **Logout**: log out, clear the session, increase `session_version`.

## Data

- One `users` table with: `id`, `name`, `email` (unique), `password_hash`,
  `is_verified`, `created_at`, `otp_hash`, `otp_expires_at`, `otp_attempts`,
  `otp_last_sent_at`, `reset_token_hash` (unique), `reset_token_expires_at`,
  `session_version`, `last_login_at`, `previous_login_at`.
- Passwords, OTPs, and reset tokens are stored only as hashes. Password hashes
  use Werkzeug scrypt. OTP and token hashes use HMAC-SHA256 with `SECRET_KEY`.
- The login session stores `id:session_version` from `User.get_id()`.
  `session_version` changes make old session cookies invalid.
- Local default and tests use SQLite. The deployed app uses Supabase
  PostgreSQL through `DATABASE_URL` (transaction pooler, port 6543,
  `sslmode=require`). Migrations run through the session pooler (port 5432).

## Configuration

`APP_ENV` picks the config: `development` (default), `testing`, or
`production`. `.env` is read in local runs. On Vercel, set values in the
project environment variables.

Production start checks fail with `RuntimeError` when:

- `SECRET_KEY` is shorter than 32 characters or is a template value.
- `APP_BASE_URL` is not an `https://` URL.
- `MAIL_SERVER` is empty or `localhost`.
- `MAIL_DEFAULT_SENDER` is empty or its address ends in `@example.test`.
- `MAIL_USERNAME` or `MAIL_PASSWORD` is empty.

## Security

- CSRF token on all POST forms (Flask-WTF).
- Session cookies: `HttpOnly`, `SameSite=Lax`, and `Secure` in production.
- Rate limits on register, login, verify, resend, forgot password, and reset.
- Login and reset messages do not say if an email exists.
- Security headers: `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`.
- `Cache-Control: no-store` on login, register, OTP, password, and dashboard
  responses.
- Friendly error pages for 400, 404, 429, and 500.

## Email delivery

- SMTP is the only email path. Gmail SMTP in production, Mailpit locally.
- Email is sent inside the request. A send failure in login or resend shows an
  error message. A send failure in forgot password is logged and hidden.
- Response time can show if an account exists, because only existing accounts
  get an email.

## Deployment

- `api/index.py` exposes the app to Vercel. `vercel.json` sends all routes to
  it. Vercel installs packages from `requirements.txt`.
- On Vercel, `VERCEL` is set, so the engine uses `NullPool` and opens a new
  connection for each request through the Supabase transaction pooler.
- Static CSS is served by Flask. Pages with CSRF tokens are never cached.

For the scaling plan, see [SCALING.md](SCALING.md).