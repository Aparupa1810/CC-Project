from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField
from wtforms.validators import (
    DataRequired,
    Email,
    EqualTo,
    Length,
    Regexp,
    ValidationError,
)

from app.models import User

DUPLICATE_EMAIL_MESSAGE = "An account with this email already exists."
OTP_FORMAT_MESSAGE = "Enter a 6-digit code."


def strip_text(value):
    return value.strip() if value else value


def normalize_email(value):
    if not value:
        return value
    return value.strip().lower()


def password_strength(form, field):
    password = field.data or ""
    if not any(char.isalpha() for char in password):
        raise ValidationError("Password must contain at least one letter.")
    if not any(char.isdigit() for char in password):
        raise ValidationError("Password must contain at least one number.")


PASSWORD_VALIDATORS = [
    DataRequired(message="Password is required."),
    Length(
        min=8,
        max=128,
        message="Password must be between 8 and 128 characters.",
    ),
    password_strength,
]


class RegistrationForm(FlaskForm):
    name = StringField(
        "Name",
        filters=[strip_text],
        validators=[
            DataRequired(message="Name is required."),
            Length(
                min=2,
                max=80,
                message="Name must be between 2 and 80 characters.",
            ),
        ],
    )
    email = StringField(
        "Email",
        filters=[normalize_email],
        validators=[
            DataRequired(message="Email is required."),
            Email(message="Enter a valid email address."),
            Length(max=255, message="Email must be 255 characters or fewer."),
        ],
    )
    password = PasswordField(
        "Password",
        validators=PASSWORD_VALIDATORS,
    )
    confirm_password = PasswordField(
        "Confirm password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords must match."),
        ],
    )

    def validate_email(self, field):
        if User.query.filter_by(email=field.data).first() is not None:
            raise ValidationError(DUPLICATE_EMAIL_MESSAGE)


class LoginForm(FlaskForm):
    email = StringField(
        "Email",
        filters=[normalize_email],
        validators=[
            DataRequired(message="Email is required."),
            Email(message="Enter a valid email address."),
            Length(max=255, message="Email must be 255 characters or fewer."),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(message="Password is required.")],
    )


class OTPForm(FlaskForm):
    code = StringField(
        "Verification code",
        filters=[strip_text],
        validators=[
            DataRequired(message=OTP_FORMAT_MESSAGE),
            Regexp(r"^\d{6}$", message=OTP_FORMAT_MESSAGE),
        ],
    )


class ForgotPasswordForm(FlaskForm):
    email = StringField(
        "Email",
        filters=[normalize_email],
        validators=[
            DataRequired(message="Email is required."),
            Email(message="Enter a valid email address."),
            Length(max=255, message="Email must be 255 characters or fewer."),
        ],
    )


class ResetPasswordForm(FlaskForm):
    password = PasswordField(
        "New password",
        validators=PASSWORD_VALIDATORS,
    )
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords must match."),
        ],
    )
