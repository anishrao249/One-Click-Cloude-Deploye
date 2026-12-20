import re

from flask_wtf import FlaskForm
from wtforms import (BooleanField, EmailField, IntegerField, PasswordField, SelectField, StringField,
                     TextAreaField)
from wtforms.fields.choices import SelectChoice
from wtforms.validators import (DataRequired, Email, EqualTo, Length, NumberRange, Optional, Regexp,
                                ValidationError)

from .services.packaging import APP_TYPES

APP_TYPE_LABELS = {"php": "PHP", "laravel": "Laravel", "flask": "Python Flask", "nodejs": "Node.js",
                   "wordpress": "WordPress"}


def strong_password(form, field):
    pw = field.data or ""
    if len(pw) < 10 or not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        raise ValidationError("Use at least 10 characters including letters and numbers.")


class RegisterForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired(), Length(max=120)])
    email = EmailField("Email", validators=[DataRequired(), Email(), Length(max=255)])
    password = PasswordField("Password", validators=[DataRequired(), strong_password])
    confirm_password = PasswordField("Confirm password",
                                     validators=[DataRequired(), EqualTo("password", "Passwords do not match.")])


class LoginForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    remember = BooleanField("Keep me signed in")


class ResetRequestForm(FlaskForm):
    email = EmailField("Email", validators=[DataRequired(), Email()])


class ResetPasswordForm(FlaskForm):
    password = PasswordField("New password", validators=[DataRequired(), strong_password])
    confirm_password = PasswordField("Confirm password",
                                     validators=[DataRequired(), EqualTo("password", "Passwords do not match.")])


class AwsConnectionForm(FlaskForm):
    name = StringField("Connection name", validators=[DataRequired(), Length(max=120)],
                       default="My AWS account")
    access_key_id = StringField("Access key ID", validators=[
        Optional(), Regexp(r"^(AKIA|ASIA)[A-Z0-9]{16}$", message="Looks wrong — access key IDs start with AKIA.")])
    secret_access_key = PasswordField("Secret access key", validators=[
        Optional(), Length(min=40, max=40, message="Secret access keys are 40 characters.")])
    default_region = StringField("Region", validators=[DataRequired(), Regexp(r"^[a-z]{2}(-gov)?-[a-z]+-\d$")],
                                 default="ap-south-1")
    key_pair_name = StringField("EC2 key pair name", validators=[DataRequired(), Length(max=255)])
    pem_path = StringField("Absolute path of the .pem file on this server",
                           validators=[DataRequired(), Length(max=1024)])


class ApplicationForm(FlaskForm):
    app_name = StringField("Application name", validators=[
        DataRequired(), Length(max=120), Regexp(r"^[A-Za-z0-9][A-Za-z0-9 ._-]*$",
                                                message="Letters, numbers, spaces, dots, dashes, underscores.")])
    description = TextAreaField("Description", validators=[Optional(), Length(max=2000)])
    deployment_type = SelectField("Application type",
                                  choices=[SelectChoice(t, APP_TYPE_LABELS[t]) for t in APP_TYPES])
    application_port = IntegerField("Application port", validators=[Optional(), NumberRange(1024, 65535)],
                                    description="Port your Flask / Node.js app listens on (Nginx forwards :80 to it).")
    entry_point = StringField("Flask entry point", validators=[
        Optional(), Length(max=255),
        Regexp(r"^[A-Za-z_][A-Za-z0-9_.]*:[A-Za-z_][A-Za-z0-9_]*(\(\))?$", message="Format: module:app")],
        description="module:variable for Gunicorn, e.g. app:app or wsgi:application")
    health_check_path = StringField("Health check path", default="/",
                                    validators=[DataRequired(), Regexp(r"^/[A-Za-z0-9._~/?=&%-]*$")])


class EnvVarForm(FlaskForm):
    variable_name = StringField("Name", validators=[DataRequired(), Regexp(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$",
                                                                           message="Letters, digits, underscore.")])
    variable_value = StringField("Value", validators=[Length(max=4000)])
    is_sensitive = BooleanField("Sensitive (masked, redacted from logs)", default=True)

    def validate_variable_value(self, field):
        if any(ch in (field.data or "") for ch in ("'", "\n", "\r")):
            raise ValidationError("Single quotes and line breaks are not supported in values.")
