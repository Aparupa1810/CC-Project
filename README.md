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
- SQLite by default; PostgreSQL is configurable through `DATABASE_URL` but is not tested
- Mailpit for local email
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
