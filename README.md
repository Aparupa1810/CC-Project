# User Management System

A small web app for user registration, email verification, login, logout, and
password reset. It uses fictitious test data only.

## Features

- Register with name, email, and password.
- Store users in a database with hashed passwords.
- Log in and log out with session protection.
- Verify email with a 6-digit code sent by email.
- Reset a forgotten password with a single-use link.
- Personal dashboard with account details and login history.
- CSRF protection on all forms.
- Rate limits on login, verification, resend, registration, and password reset.

## Stack

- Python 3.11+
- Flask with blueprints and app factory
- SQLAlchemy and Flask-Migrate (Alembic)
- Flask-Login, Flask-WTF, Flask-Limiter
- SQLite by default for local tests; Supabase PostgreSQL through `DATABASE_URL`
- SMTP for email: Gmail in production, Mailpit for local development
- pytest for tests

## Setup on Windows (PowerShell)

These steps use PowerShell. Run them from the project folder.

1. Clone the repository and enter it:

   ```powershell
   git clone <repository-url>
   cd user-management-system
   ```

2. Create and activate a virtual environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install dependencies:

   ```powershell
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. Create your local environment file:

   ```powershell
   Copy-Item .env.example .env
   ```

   Edit `.env` and set a strong `SECRET_KEY`. Keep `APP_ENV=development`.

5. Apply database migrations:

   ```powershell
   flask --app run.py db upgrade
   ```

6. Start Mailpit for local email in its own terminal:

   ```powershell
   docker run --rm -p 1025:1025 -p 8025:8025 axllent/mailpit
   ```

   If you do not use Docker, download `mailpit.exe` and run it in its own
   terminal instead.

   Open http://localhost:8025 to read emails.

7. Run the app:

   ```powershell
   python -m flask --app run.py run --debug
   ```

   Open http://localhost:5000.

8. Run the tests:

   ```powershell
   python -m pytest -q
   ```

## Email (SMTP) and database (Supabase)

Set these values in `.env` locally and in the Vercel project settings.

- `MAIL_SERVER`: `smtp.gmail.com`.
- `MAIL_PORT`: `587`.
- `MAIL_USE_TLS`: `true` (STARTTLS).
- `MAIL_USERNAME`: your full Gmail address.
- `MAIL_PASSWORD`: a Google App Password (16 characters). Turn on 2-Step
  Verification first, then create one at https://myaccount.google.com/apppasswords.
- `MAIL_DEFAULT_SENDER`: the same Gmail address, for example
  `Student Portal <you@gmail.com>`. Gmail sends the mail from the account
  address.
- `DATABASE_URL`: Supabase connection string from Dashboard > Connect. Use the
  shared pooler in transaction mode (port 6543) with `?sslmode=require`. The app
  turns off prepared statements for port 6543.
- The direct host `db.<project-ref>.supabase.co` works only on IPv6 networks, and
  Vercel does not support IPv6 for outbound connections. Use the shared pooler
  host `aws-<n>-<region>.pooler.supabase.com` instead (IPv4).
- Run `flask --app run.py db upgrade` once to create the tables in Supabase. Use
  the session pooler (port 5432) for migrations.

Local Mailpit still works: set `MAIL_SERVER=localhost`, `MAIL_PORT=1025`,
`MAIL_USE_TLS=false`, leave `MAIL_USERNAME` and `MAIL_PASSWORD` empty, and
start Mailpit as shown in the setup steps.

## Deploy to Vercel

This repository has files for Vercel: `api/index.py` (the app entry) and
`vercel.json` (sends every route to the app). Vercel installs the packages from
`requirements.txt` and runs the Flask app as a serverless function.

1. Push the repository to GitHub and import it in Vercel.
2. Add these environment variables in Vercel > Project > Settings > Environment
   Variables. Do not upload your local `.env` file.

   - `APP_ENV=production`
   - `SECRET_KEY`: a random value with 32 or more characters. Make one with
     `python -c "import secrets; print(secrets.token_hex(32))"`.
   - `APP_BASE_URL=https://<your-site>.vercel.app` (no trailing slash).
   - `COOKIE_SECURE=true`
   - `DATABASE_URL`: the Supabase transaction pooler URL (port 6543) with
     `?sslmode=require`.
   - `MAIL_SERVER=smtp.gmail.com`
   - `MAIL_PORT=587`
   - `MAIL_USE_TLS=true`
   - `MAIL_USERNAME`: your Gmail address.
   - `MAIL_PASSWORD`: your Google App Password.
   - `MAIL_DEFAULT_SENDER`: `Student Portal <you@gmail.com>`
   - `RATELIMIT_STORAGE_URI=memory://` (rate limits apply per function
     instance; use a shared store such as Redis for exact limits across
     instances).

3. Deploy. Vercel shows the site URL. If the URL is not the one you set in
   `APP_BASE_URL`, update that variable and deploy again.
4. The database tables must already exist in Supabase. If you have not created
   them, run `flask --app run.py db upgrade` on your computer with the session
   pooler URL (port 5432).

In production the app refuses to start if `SECRET_KEY`, `APP_BASE_URL`, or the
SMTP settings are missing or still use local values. Check the function logs in
Vercel if a deploy shows an error page.

## Screenshot checklist

- Home page with Register and Log in links.
- Registration form with validation errors.
- Login page.
- Logout action.
- Mailpit inbox showing the verification email.
- Verification page and success message.
- Dashboard showing account details and "This is your first login".
- Dashboard after a second login showing previous login time.
- Forgot password page and reset email in Mailpit.
- Successful password reset.
- 404 and 429 friendly error pages.

Keep reset tokens and real personal data out of screenshots.

## Known limitations

See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## More documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Scaling proposal](docs/SCALING.md)
