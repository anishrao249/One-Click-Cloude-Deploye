"""DeployEase — Smart AWS Application Deployment and Management Platform."""
from pathlib import Path

import click
from flask import Flask, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import OperationalError, ProgrammingError

from .config import Config
from .extensions import csrf, db, limiter, login_manager


def _ensure_sqlite_parent(uri: str) -> None:
    if uri.startswith("sqlite:///"):
        db_path = Path(uri.removeprefix("sqlite:///"))
        db_path.parent.mkdir(parents=True, exist_ok=True)


def create_app(config_object=None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_object or Config)
    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY is not set. Run `python scripts/init_env.py` to create a .env file.")

    storage = app.config["STORAGE_DIR"]
    for sub in ("incoming", "staging", "packages"):
        (storage / sub).mkdir(parents=True, exist_ok=True)
    app.config["DATABASE_DIR"].mkdir(parents=True, exist_ok=True)
    _ensure_sqlite_parent(app.config["SQLALCHEMY_DATABASE_URI"])

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message_category = "warning"
    csrf.init_app(app)
    limiter.init_app(app)

    from .blueprints import admin, applications, auth, aws_connections, deployments, main
    for bp in (auth.bp, main.bp, aws_connections.bp, applications.bp, deployments.bp, admin.bp):
        app.register_blueprint(bp)

    if not app.config.get("TESTING"):
        with app.app_context():
            db.create_all()
            from .services.templates import sync_to_db
            sync_to_db()

    _register_security_headers(app)
    _register_error_handlers(app)
    _register_context(app)
    _register_cli(app)
    return app


@login_manager.user_loader
def _load_user(user_id: str):
    from .models import User
    return db.session.get(User, int(user_id))


@login_manager.unauthorized_handler
def _unauthorized():
    if _wants_json():
        return jsonify({"error": {"code": "UNAUTHORIZED", "message": "Authentication required."}}), 401
    return redirect(url_for("auth.login", next=request.full_path if request.query_string else request.path))


def _wants_json() -> bool:
    return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"


def _register_security_headers(app: Flask) -> None:
    @app.after_request
    def headers(resp):
        resp.headers.setdefault("Content-Security-Policy",
                                "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                                "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; form-action 'self'")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(CSRFError)
    def handle_csrf(err):
        message = err.description or "The CSRF token is missing or invalid."
        if _wants_json():
            return jsonify({"error": {"code": "CSRF_ERROR", "message": message}}), 400
        return render_template("error.html", code=400, message=message), 400

    messages = {400: "Bad request", 403: "Access denied", 404: "Not found", 405: "Method not allowed",
                413: f"File too large (limit {app.config['MAX_UPLOAD_MB']} MB)", 429: "Too many requests",
                500: "Internal server error"}

    def handler(err):
        code = getattr(err, "code", 500) or 500
        message = messages.get(code, "Error")
        if code == 400 and getattr(err, "description", None):
            message = err.description
        if _wants_json():
            return jsonify({"error": {"code": f"HTTP_{code}", "message": message}}), code
        return render_template("error.html", code=code, message=message), code

    for code in messages:
        app.register_error_handler(code, handler)


def _register_context(app: Flask) -> None:
    @app.context_processor
    def inject():
        from .models import Notification
        from .services.jobs import LOADED_CODE_VERSION, disk_code_version, live_workers, stale_workers
        ctx = {"unread_notifications": 0, "worker_online": True, "worker_outdated": False, "web_outdated": False}
        if current_user.is_authenticated:
            try:
                ctx["unread_notifications"] = Notification.query.filter_by(user_id=current_user.id,
                                                                           is_read=False).count()
                ctx["worker_online"] = bool(live_workers())
                ctx["worker_outdated"] = bool(stale_workers())
                ctx["web_outdated"] = LOADED_CODE_VERSION != disk_code_version()
            except (OperationalError, ProgrammingError):
                pass
        return ctx


def _register_cli(app: Flask) -> None:
    @app.cli.command("init-db")
    def init_db():
        """Create all database tables in database/deployease.sqlite (or DATABASE_URL) and sync templates."""
        from .services.templates import sync_to_db
        db.create_all()
        count = sync_to_db()
        click.echo(f"Database ready ({app.config['SQLALCHEMY_DATABASE_URI']}). Synced {count} templates.")

    @app.cli.command("sync-templates")
    def sync_templates():
        """Load deploy_templates/*/template.json into the deployment_templates table."""
        from .services.templates import sync_to_db
        click.echo(f"Synced {sync_to_db()} deployment templates.")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt=True)
    @click.password_option()
    def create_admin(email, name, password):
        """Create an administrator account (or promote an existing user)."""
        from .models import Role, User
        user = User.query.filter_by(email=email.lower()).first()
        if user is None:
            user = User(email=email.lower(), name=name, role=Role.ADMIN)
            user.set_password(password)
            db.session.add(user)
        else:
            user.role = Role.ADMIN
        db.session.commit()
        click.echo(f"{email} is an administrator.")
