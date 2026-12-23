import pytest

from app.auth.forms import RegistrationForm
from app.extensions import db
from app.models import User


VALID_FORM = {
    "name": "Test User",
    "email": "test.user@example.com",
    "password": "FictitiousPass123!",
    "confirm_password": "FictitiousPass123!",
}


def post_registration(client, **overrides):
    data = VALID_FORM.copy()
    data.update(overrides)
    return client.post("/register", data=data, follow_redirects=True)


def user_count():
    return db.session.query(User).count()


def test_registration_success(app, client):
    response = post_registration(
        client,
        name="  Test User  ",
        email="  Test.User@Example.com  ",
    )

    assert response.status_code == 200
    assert b"Registration successful." in response.data

    with app.app_context():
        user = db.session.query(User).one()
        assert user.name == "Test User"
        assert user.email == "test.user@example.com"
        assert user.is_verified is False
        assert user.password_hash != "FictitiousPass123!"
        assert "FictitiousPass123!" not in user.password_hash
        assert user.check_password("FictitiousPass123!")


@pytest.mark.parametrize(
    ("overrides", "expected_error"),
    [
        ({"name": ""}, b"Name is required."),
        ({"name": "   "}, b"Name is required."),
        ({"name": "A"}, b"Name must be between 2 and 80 characters."),
        ({"name": "A" * 81}, b"Name must be between 2 and 80 characters."),
        ({"email": ""}, b"Email is required."),
        ({"email": "not-an-email"}, b"Enter a valid email address."),
        ({"password": ""}, b"Password is required."),
        (
            {"password": "Ab1", "confirm_password": "Ab1"},
            b"Password must be between 8 and 128 characters.",
        ),
        (
            {
                "password": "Aa1" + "a" * 126,
                "confirm_password": "Aa1" + "a" * 126,
            },
            b"Password must be between 8 and 128 characters.",
        ),
        (
            {"password": "12345678", "confirm_password": "12345678"},
            b"Password must contain at least one letter.",
        ),
        (
            {"password": "abcdefgh", "confirm_password": "abcdefgh"},
            b"Password must contain at least one number.",
        ),
        ({"confirm_password": ""}, b"Please confirm your password."),
        (
            {"confirm_password": "DifferentPass123"},
            b"Passwords must match.",
        ),
    ],
)
def test_registration_validation_failures(
    app, client, overrides, expected_error
):
    response = post_registration(client, **overrides)

    assert response.status_code == 200
    assert expected_error in response.data

    with app.app_context():
        assert user_count() == 0


def test_registration_rejects_duplicate_email(app, client):
    with app.app_context():
        existing = User(
            name="Existing User",
            email="taken@example.com",
            is_verified=True,
        )
        existing.set_password("FictitiousPass123!")
        db.session.add(existing)
        db.session.commit()

    response = post_registration(client, email="  TAKEN@Example.com  ")

    assert response.status_code == 200
    assert b"An account with this email already exists." in response.data

    with app.app_context():
        assert user_count() == 1


def test_registration_handles_integrity_error(app, client, monkeypatch):
    with app.app_context():
        existing = User(
            name="Existing User",
            email="taken@example.com",
            is_verified=True,
        )
        existing.set_password("FictitiousPass123!")
        db.session.add(existing)
        db.session.commit()

    monkeypatch.setattr(
        RegistrationForm, "validate_email", lambda self, field: None
    )

    response = post_registration(client, email="taken@example.com")

    assert response.status_code == 200
    assert b"An account with this email already exists." in response.data

    with app.app_context():
        assert user_count() == 1
