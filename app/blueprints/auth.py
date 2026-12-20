"""SRS Module 1 — registration, login/logout, password reset, sessions."""
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from ..extensions import db, limiter
from ..forms import LoginForm, RegisterForm, ResetPasswordForm, ResetRequestForm
from ..models import Role, User, utcnow
from ..services import activity

bp = Blueprint("auth", __name__)


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="password-reset")


def _safe_next(target: str | None) -> str:
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("main.dashboard")


@bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        if User.query.filter_by(email=email).first():
            form.email.errors.append("An account with this email already exists.")
        else:
            first_user = User.query.count() == 0
            role = Role.ADMIN if first_user and current_app.config["FIRST_USER_IS_ADMIN"] else Role.DEVELOPER
            user = User(name=form.name.data.strip(), email=email, role=role)
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.commit()
            activity.record(user.id, "register", f"Registered as {role}")
            flash("Registration successful. Please sign in.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/register.html", form=form)


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.strip().lower()).first()
        if user and user.is_active and user.check_password(form.password.data):
            session.clear()  # prevent session fixation
            login_user(user, remember=form.remember.data)
            session.permanent = True
            user.last_login_at = utcnow()
            db.session.commit()
            activity.record(user.id, "login", "Logged in")
            flash("Login successful.", "success")
            return redirect(_safe_next(request.args.get("next")))
        if user:
            activity.record(user.id, "login", "Failed login attempt", status="failed")
        flash("Invalid credentials.", "danger")
    return render_template("auth/login.html", form=form)


@bp.post("/logout")
@login_required
def logout():
    activity.record(current_user.id, "logout", "Logged out")
    logout_user()
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/reset", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def reset_request():
    form = ResetRequestForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.strip().lower()).first()
        if user:
            token = _serializer().dumps({"uid": user.id, "ph": user.password_hash[-16:]})
            link = url_for("auth.reset_password", token=token, _external=True)
            # No mail server yet: the link is written to the server console (dev). Never shown in the page.
            current_app.logger.warning("Password reset link for %s: %s", user.email, link)
        flash("If an account exists for that email, a reset link has been sent.", "info")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset_request.html", form=form)


@bp.route("/reset/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        data = _serializer().loads(token, max_age=3600)
    except (SignatureExpired, BadSignature):
        flash("This reset link is invalid or has expired.", "danger")
        return redirect(url_for("auth.reset_request"))
    user = db.session.get(User, data.get("uid"))
    # Token is single-use: it is tied to the current password hash.
    if user is None or user.password_hash[-16:] != data.get("ph"):
        flash("This reset link is invalid or has expired.", "danger")
        return redirect(url_for("auth.reset_request"))
    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        db.session.commit()
        activity.record(user.id, "password_reset", "Password reset")
        flash("Password reset confirmation: your password has been changed.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html", form=form)
