"""Applications (SRS Module 3), ZIP upload (Module 4 replacement), configuration (Modules 6/7),
one-click deploy (Module 8), environment variables (Module 9), server controls (14) and destroy (19)."""
import re
import shutil
import uuid
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from pydantic import ValidationError
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from ..extensions import db, limiter
from ..forms import APP_TYPE_LABELS, ApplicationForm, EnvVarForm
from ..models import (AppStatus, Application, AwsConnection, Deployment, DeploymentConfig, DeploymentTemplate,
                      DeployStatus, EnvironmentVariable, PackageStatus, SourcePackage)
from ..security import api_error, owned_or_404
from ..services import activity, dedupe, jobs, packaging, templates
from ..services.config_check import check_spec
from ..services.crypto import decrypt, encrypt, mask
from ..services.packaging import summarize
from ..services.spec import AUTO_PLATFORM_IP, DeploymentSpec
from .aws_connections import credentials, visible_connections

bp = Blueprint("applications", __name__)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (slug or "app")[:40].strip("-")


def _owned_app(app_id: int) -> Application:
    return owned_or_404(Application, app_id)


# --------------------------------------------------------------------------- CRUD
@bp.get("/applications")
@login_required
def index():
    q = Application.query
    if not current_user.is_admin:
        q = q.filter(Application.created_by == current_user.id)
    return render_template("applications/list.html", apps=q.order_by(Application.id.desc()).all(),
                           labels=APP_TYPE_LABELS)


@bp.route("/applications/new", methods=["GET", "POST"])
@login_required
def new():
    form = ApplicationForm()
    if form.validate_on_submit():
        name = form.app_name.data.strip()
        template = DeploymentTemplate.query.filter_by(application_type=form.deployment_type.data,
                                                      status="enabled").first()
        if Application.query.filter_by(created_by=current_user.id, app_name=name).first():
            form.app_name.errors.append("You already have an application with this name.")
        elif template is None:
            form.deployment_type.errors.append("No enabled deployment template for this type.")
        elif template.needs_port and not form.application_port.data:
            form.application_port.errors.append(f"Required for {APP_TYPE_LABELS[template.application_type]} apps.")
        else:
            meta = templates.load_meta(template.slug)
            app = Application(app_name=name, slug="pending", description=form.description.data,
                              deployment_type=form.deployment_type.data, template_id=template.id,
                              application_port=form.application_port.data if template.needs_port else None,
                              entry_point=(form.entry_point.data or meta.get("default_entry_point"))
                              if form.deployment_type.data == "flask" else None,
                              health_check_path=form.health_check_path.data, created_by=current_user.id)
            db.session.add(app)
            db.session.flush()
            app.slug = f"{_slugify(name)}-{app.id}"  # globally unique: used in AWS names and server paths
            db.session.commit()
            activity.record(current_user.id, "application_created", f"Registered application {name}", app.id)
            flash("Application registered. Next: upload your project ZIP.", "success")
            return redirect(url_for("applications.detail", app_id=app.id))
    if request.method == "GET":
        form.application_port.data = 8000
        form.entry_point.data = "app:app"
    return render_template("applications/new.html", form=form)


@bp.route("/applications/<int:app_id>/edit", methods=["GET", "POST"])
@login_required
def edit(app_id):
    app = _owned_app(app_id)
    form = ApplicationForm(obj=app)
    form.deployment_type.render_kw = {"disabled": True}
    if request.method == "POST":
        form.deployment_type.data = app.deployment_type
    if form.validate_on_submit():
        name = form.app_name.data.strip()
        clash = Application.query.filter(Application.created_by == app.created_by, Application.app_name == name,
                                         Application.id != app.id).first()
        if clash:
            form.app_name.errors.append("You already have an application with this name.")
        else:
            app.app_name, app.description = name, form.description.data
            if app.template.needs_port:
                app.application_port = form.application_port.data or app.application_port
            if app.deployment_type == "flask":
                app.entry_point = form.entry_point.data or app.entry_point
            app.health_check_path = form.health_check_path.data
            db.session.commit()
            activity.record(current_user.id, "application_updated", f"Updated application {app.app_name}", app.id)
            flash("Application updated. Save the configuration again before the next deploy.", "success")
            return redirect(url_for("applications.detail", app_id=app.id))
    return render_template("applications/edit.html", form=form, app=app)


@bp.post("/applications/<int:app_id>/delete")
@login_required
def delete(app_id):
    app = _owned_app(app_id)
    if app.active_deployment_id:
        flash("Wait for the running deployment to finish before deleting this application.", "danger")
        return redirect(request.referrer or url_for("applications.index"))
    if request.form.get("confirm_name") != app.app_name:
        flash("Type the application name to confirm deletion.", "danger")
        return redirect(url_for("applications.detail", app_id=app.id))

    from ..models import Environment
    from ..services import operations

    active_envs = (Environment.query.filter_by(application_id=app.id)
                   .filter(Environment.destroyed_at.is_(None)).order_by(Environment.id).all())
    if any(e.name == "prod" for e in active_envs) and not current_user.is_admin:
        flash("Only an administrator can delete a production application.", "danger")
        return redirect(url_for("applications.index"))

    # If the app has any live EC2 instance or security group, terminate AWS resources first in the worker,
    # then purge all history rows and package files (prevents orphaned billable instances).
    with_aws = [e for e in active_envs if e.instance_id or e.security_group_id]
    if with_aws:
        if all(e.status == "destroying" for e in with_aws):
            flash(f"Deletion of {app.app_name} is already in progress.", "info")
            return redirect(url_for("applications.index"))
        for env in with_aws:
            env.status = "destroying"
        jobs.enqueue("destroy_and_delete", {
            "environment_id": with_aws[0].id,
            "application_id": app.id,
            "user_id": current_user.id,
        })
        activity.record(current_user.id, "application_delete_requested",
                        f"Requested EC2 termination and deletion of {app.app_name}", app.id, commit=False)
        db.session.commit()
        if jobs.live_workers():
            flash(f"Deleting {app.app_name}: terminating EC2 instance(s) and removing deployment history.", "warning")
        else:
            flash(f"Deletion queued for {app.app_name}, but the background worker is not running. "
                  f"Start `python worker.py` to terminate the EC2 instance and clear history.", "warning")
        return redirect(url_for("applications.index"))

    name = operations.purge_application(app.id, user_id=current_user.id)
    flash(f"Application {name} and its deployment history were deleted.", "info")
    return redirect(url_for("applications.index"))


def _config_defaults(app: Application, conns: list[AwsConnection]) -> dict:
    cfg = app.latest_config()
    if cfg:
        return cfg.spec
    meta = templates.load_meta(app.template.slug)
    conn = next((c for c in conns if c.status == "verified"), conns[0] if conns else None)
    return {
        "spec_version": "1.0",
        "application": {"app_id": app.id, "type": app.deployment_type, "template": app.template.slug,
                        "template_version": app.template.version, "entry_point": app.entry_point,
                        "app_port": app.application_port, "health_check_path": app.health_check_path},
        "environment": "dev",
        "aws": {"connection_id": conn.id if conn else None, "region": conn.default_region if conn else "ap-south-1",
                "instance_type": "t3.micro", "os": "ubuntu-24.04", "ami_id": None,
                "storage": {"size_gb": 16, "volume_type": "gp3"},
                "key_pair_name": conn.key_pair_name if conn else "",
                "network": {"vpc_id": "default", "subnet_id": None, "associate_public_ip": True},
                "security_group": {"mode": "create", "ingress": [
                    {"port": 22, "cidr": AUTO_PLATFORM_IP, "description": "SSH from DeployEase"},
                    {"port": 80, "cidr": "0.0.0.0/0", "description": "HTTP"},
                    {"port": 443, "cidr": "0.0.0.0/0", "description": "HTTPS"}]},
                "extra_tags": {}},
        "env_var_refs": [],
        "options": {"on_failure": "keep_instance", "auto_rollback": True, "keep_releases": 5,
                    "install_local_mysql": bool(meta.get("local_mysql_default"))},
    }


@bp.get("/applications/<int:app_id>")
@login_required
def detail(app_id):
    app = _owned_app(app_id)
    conns = [c for c in visible_connections() if c.user_id == app.created_by or current_user.is_admin]
    latest_pkg = app.latest_package()
    cfg = app.latest_config()
    env = app.current_environment()
    current_dep = db.session.get(Deployment, env.current_deployment_id) if env and env.current_deployment_id else None
    active_dep = db.session.get(Deployment, app.active_deployment_id) if app.active_deployment_id else None
    env_vars = [{"id": v.id, "name": v.variable_name, "sensitive": v.is_sensitive,
                 "value": mask(decrypt(v.encrypted_value)) if v.is_sensitive else decrypt(v.encrypted_value)}
                for v in EnvironmentVariable.query.filter_by(application_id=app.id)
                .order_by(EnvironmentVariable.variable_name)]
    readiness = {
        "connection": any(c.status == "verified" for c in conns),
        "package": bool(latest_pkg and latest_pkg.validation_status != "Failed"),
        "config": bool(cfg and cfg.validation_status != "Failed"),
        "idle": app.active_deployment_id is None,
    }
    config_client = {
        "defaults": _config_defaults(app, conns),
        "connections": {str(c.id): {"key_pair": c.key_pair_name, "region": c.default_region} for c in conns},
        "meta_url": url_for("aws_connections.meta", conn_id=0).replace("/0/meta", "/__ID__/meta"),
        "save_url": url_for("applications.save_config", app_id=app.id),
        "needs_port": app.template.needs_port,
        "app_type": app.deployment_type,
    }
    return render_template(
        "applications/detail.html", app=app, labels=APP_TYPE_LABELS, conns=conns, latest_pkg=latest_pkg,
        packages=app.packages.limit(10).all(), cfg=cfg, env=env, current_dep=current_dep, active_dep=active_dep,
        deployments=app.deployments.limit(10).all(), env_vars=env_vars, env_form=EnvVarForm(),
        readiness=readiness, config_client=config_client, max_upload_mb=current_app.config["MAX_UPLOAD_MB"])


# --------------------------------------------------------------------------- environment variables (Module 9)
@bp.post("/applications/<int:app_id>/env")
@login_required
def set_env_var(app_id):
    app = _owned_app(app_id)
    form = EnvVarForm()
    if not form.validate_on_submit():
        for field, errors in form.errors.items():
            flash(f"{field}: {'; '.join(errors)}", "danger")
        return redirect(url_for("applications.detail", app_id=app.id, _anchor="env"))
    name = form.variable_name.data.strip()
    row = EnvironmentVariable.query.filter_by(application_id=app.id, variable_name=name).first()
    created = row is None
    if created:
        row = EnvironmentVariable(application_id=app.id, variable_name=name)
        db.session.add(row)
    row.encrypted_value = encrypt(form.variable_value.data or "")
    row.is_sensitive = bool(form.is_sensitive.data)
    db.session.commit()
    activity.record(current_user.id, "env_config", f"{'Added' if created else 'Updated'} variable {name}", app.id)
    flash(f"Variable {name} saved. It is applied on the next deployment.", "success")
    return redirect(url_for("applications.detail", app_id=app.id, _anchor="env"))


@bp.post("/applications/<int:app_id>/env/<int:var_id>/delete")
@login_required
def delete_env_var(app_id, var_id):
    app = _owned_app(app_id)
    row = EnvironmentVariable.query.filter_by(id=var_id, application_id=app.id).first_or_404()
    db.session.delete(row)
    db.session.commit()
    activity.record(current_user.id, "env_config", f"Deleted variable {row.variable_name}", app.id)
    flash(f"Variable {row.variable_name} deleted.", "info")
    return redirect(url_for("applications.detail", app_id=app.id, _anchor="env"))


# --------------------------------------------------------------------------- ZIP upload (Module 4) + dedupe
@bp.post("/api/packages/precheck")
@login_required
@limiter.limit("60 per minute")
def precheck():
    """Checkpoint 1: the browser sends the file's SHA-256 before uploading; duplicates are blocked here."""
    data = request.get_json(silent=True) or {}
    sha = str(data.get("archive_sha256", "")).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        return api_error("BAD_REQUEST", "archive_sha256 must be a SHA-256 hex digest.", 400)
    try:
        size = int(data.get("size") or 0)
        app_id = int(data.get("application_id") or 0)
    except (TypeError, ValueError):
        return api_error("BAD_REQUEST", "size and application_id must be integers.", 400)
    if size < 0 or app_id <= 0:
        return api_error("BAD_REQUEST", "size must be non-negative and application_id must be positive.", 400)
    if size > current_app.config["MAX_UPLOAD_MB"] * 1024 * 1024:
        return api_error("TOO_LARGE", f"The file is larger than {current_app.config['MAX_UPLOAD_MB']} MB.", 413)
    app = _owned_app(app_id)
    existing = dedupe.find_by_archive_hash(sha, app.created_by)
    if existing:
        activity.record(current_user.id, "duplicate_blocked", "Blocked duplicate upload before transfer",
                        app.id, status="failed")
        info = dedupe.describe(existing, current_user)
        return api_error(info["code"], info["message"], 409, info["details"])
    return jsonify({"ok": True})


@bp.post("/api/applications/<int:app_id>/packages")
@login_required
@limiter.limit("20 per hour")
def upload_package(app_id):
    app = _owned_app(app_id)
    if app.active_deployment_id:
        return api_error("BUSY", "A deployment is in progress for this application.", 409)
    upload = request.files.get("file")
    if not upload or not upload.filename or not upload.filename.lower().endswith(".zip"):
        return api_error("BAD_REQUEST", "Choose a .zip file.", 400)

    storage: Path = current_app.config["STORAGE_DIR"]
    token = uuid.uuid4().hex
    incoming = storage / "incoming" / f"{token}.zip"
    staging = storage / "staging" / token
    upload.save(incoming)
    limits = packaging.Limits(max_entries=current_app.config["MAX_ZIP_ENTRIES"],
                              max_uncompressed_bytes=current_app.config["MAX_UNCOMPRESSED_MB"] * 1024 * 1024,
                              max_ratio=current_app.config["MAX_COMPRESSION_RATIO"])
    try:
        try:
            analysis = packaging.analyze(incoming, staging, app.deployment_type, app.entry_point, limits)
        except packaging.PackageError as exc:
            activity.record(current_user.id, "package_rejected", f"Rejected upload: {exc}", app.id, status="failed")
            return api_error(exc.code, str(exc), 400)
        finally:
            incoming.unlink(missing_ok=True)

        # Checkpoint 2: same content (even if re-zipped) — enforced again by the UNIQUE index below.
        existing = dedupe.find_by_archive_hash(analysis.archive_sha256, app.created_by) or \
            dedupe.find_by_content_hash(analysis.content_hash, app.created_by)
        if existing:
            activity.record(current_user.id, "duplicate_blocked", "Blocked duplicate project after extraction",
                            app.id, status="failed")
            info = dedupe.describe(existing, current_user)
            return api_error(info["code"], info["message"], 409, info["details"])

        failed = analysis.validation_status == "Failed"
        pkg = SourcePackage(application_id=app.id, uploaded_by=current_user.id,
                            original_filename=Path(upload.filename).name[:255], size_bytes=analysis.size_bytes,
                            archive_sha256=analysis.archive_sha256, content_hash=analysis.content_hash,
                            file_count=analysis.file_count, total_bytes=analysis.total_bytes,
                            detected_type=analysis.detected_type, validation_status=analysis.validation_status,
                            validation_report=analysis.report,
                            status=PackageStatus.REJECTED if failed else PackageStatus.ACCEPTED,
                            dedupe_key=None if failed or not dedupe.enabled()
                            else dedupe.dedupe_key(analysis.content_hash, app.created_by))
        db.session.add(pkg)
        try:
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            existing = dedupe.find_by_content_hash(analysis.content_hash, app.created_by)
            info = dedupe.describe(existing, current_user) if existing else {
                "code": "DUPLICATE_PACKAGE", "message": "This project was uploaded at the same moment.", "details": {}}
            return api_error(info["code"], info["message"], 409, info["details"])
        if not failed:
            artifact = storage / "packages" / str(pkg.id) / "release.tar.gz"
            pkg.artifact_sha256 = packaging.build_artifact(analysis, artifact)
            pkg.artifact_path = str(artifact)
            if app.status == AppStatus.REGISTERED:
                app.status = AppStatus.NOT_DEPLOYED
        db.session.commit()
        activity.record(current_user.id, "package_uploaded",
                        f"Uploaded {pkg.original_filename} ({pkg.validation_status})", app.id,
                        status="failed" if failed else "success")
        body = {"package_id": pkg.id, "validation_status": pkg.validation_status, "report": pkg.validation_report,
                "content_hash": pkg.content_hash, "file_count": pkg.file_count}
        return jsonify(body), (422 if failed else 201)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


# --------------------------------------------------------------------------- configuration (JSON spec)
@bp.post("/api/applications/<int:app_id>/config")
@login_required
@limiter.limit("20 per minute")
def save_config(app_id):
    app = _owned_app(app_id)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return api_error("BAD_REQUEST", "Expected a JSON object.", 400)
    # Server-authoritative fields: never trust the browser for identity/template data.
    application = dict(data.get("application") or {})
    application.update({"app_id": app.id, "type": app.deployment_type, "template": app.template.slug,
                        "template_version": app.template.version})
    application.pop("package_id", None)
    data["application"] = application
    data["env_var_refs"] = [v.variable_name for v in EnvironmentVariable.query.filter_by(application_id=app.id)]
    try:
        spec = DeploymentSpec.model_validate(data)
    except ValidationError as exc:
        errors = [{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"].removeprefix("Value error, ")}
                  for e in exc.errors()]
        return api_error("INVALID_CONFIG", "The configuration is not valid.", 400, {"errors": errors})
    conn = db.session.get(AwsConnection, spec.aws.connection_id)
    if conn is None or (conn.user_id != app.created_by and not current_user.is_admin):
        return api_error("NOT_FOUND", "AWS connection not found.", 404)
    env = app.current_environment()
    checks = []
    if env and env.instance_id and (env.region != spec.aws.region or env.instance_type != spec.aws.instance_type):
        checks.append({"name": "Existing environment", "status": "fail",
                       "message": f"The running environment uses {env.instance_type} in {env.region}. "
                                  f"Destroy it first to change region or instance type."})
    pkg = app.latest_package()
    if app.deployment_type == "flask" and pkg and pkg.artifact_path and Path(pkg.artifact_path).exists():
        entry = spec.application.entry_point or "app:app"
        result = packaging.check_flask_entry_in_artifact(pkg.artifact_path, entry)
        result["name"] = f"Gunicorn entry point {entry} (package #{pkg.id})"
        checks.append(result)
    checks += check_spec(spec, conn, credentials(conn))
    status = summarize(checks)
    last = app.latest_config()
    cfg = DeploymentConfig(application_id=app.id, version=(last.version + 1) if last else 1,
                           spec=spec.model_dump(mode="json"), validation_status=status,
                           validation_report={"status": status, "checks": checks}, created_by=current_user.id)
    db.session.add(cfg)
    app.application_port = spec.application.app_port or app.application_port
    app.entry_point = spec.application.entry_point or app.entry_point
    app.health_check_path = spec.application.health_check_path
    db.session.commit()
    activity.record(current_user.id, "config_saved", f"Saved configuration v{cfg.version} ({status})", app.id,
                    status="failed" if status == "Failed" else "success")
    return jsonify({"config_id": cfg.id, "version": cfg.version, "validation_status": status, "checks": checks,
                    "spec": cfg.spec}), (422 if status == "Failed" else 201)


# --------------------------------------------------------------------------- one-click deploy
@bp.post("/api/applications/<int:app_id>/deployments")
@login_required
@limiter.limit("10 per minute")
def deploy(app_id):
    app = _owned_app(app_id)
    data = request.get_json(silent=True) or {}
    if data.get("package_id") is not None:
        try:
            pkg_id = int(data["package_id"])
        except (TypeError, ValueError):
            return api_error("BAD_REQUEST", "package_id must be an integer.", 400)
        pkg = SourcePackage.query.filter_by(id=pkg_id, application_id=app.id).first()
    else:
        pkg = app.latest_package()
    cfg = app.latest_config()
    if pkg is None or pkg.status not in PackageStatus.HOLDS_DEDUPE_SLOT:
        return api_error("NO_PACKAGE", "Upload a valid project ZIP first.", 400)
    if cfg is None or cfg.validation_status == "Failed":
        return api_error("NO_CONFIG", "Save a valid EC2 configuration first.", 400)
    conn = db.session.get(AwsConnection, cfg.spec["aws"]["connection_id"])
    if conn is None or conn.status != "verified":
        return api_error("CONNECTION_NOT_VERIFIED", "Verify the AWS connection used by the configuration.", 400)
    # Checkpoint 3: never deploy a duplicate of another project.
    dup = dedupe.find_by_content_hash(pkg.content_hash, app.created_by, exclude_id=pkg.id)
    if dup:
        info = dedupe.describe(dup, current_user)
        return api_error(info["code"], info["message"], 409, info["details"])
    env = app.current_environment()
    if env and env.name == "prod" and not current_user.is_admin and data.get("confirm") != app.app_name:
        return api_error("CONFIRM_REQUIRED", "Production deployments require typing the application name.", 400)

    # Atomic guard: only one active deployment per application (NFR 5.6, duplicate request prevention).
    claimed = db.session.execute(update(Application).where(Application.id == app.id,
                                                           Application.active_deployment_id.is_(None))
                                 .values(active_deployment_id=-1)).rowcount
    if claimed != 1:
        db.session.rollback()
        return api_error("DEPLOYMENT_IN_PROGRESS", "A deployment is already in progress for this application.", 409)
    dep = Deployment(application_id=app.id, package_id=pkg.id, config_id=cfg.id, package_hash=pkg.content_hash,
                     trigger="redeploy" if env and env.current_deployment_id else "deploy",
                     deployment_status=DeployStatus.PENDING, deployed_by=current_user.id,
                     region=cfg.spec["aws"]["region"], instance_type=cfg.spec["aws"]["instance_type"])
    db.session.add(dep)
    db.session.flush()
    app.active_deployment_id = dep.id
    app.status = AppStatus.DEPLOYING
    jobs.enqueue("deploy", {"deployment_id": dep.id}, max_attempts=1)
    activity.record(current_user.id, "deployment_requested", f"Deploy requested for {app.app_name} (#{dep.id})",
                    app.id, commit=False)
    activity.notify(app.created_by, f"Deployment of {app.app_name} started", f"Deployment #{dep.id}", "info",
                    f"/deployments/{dep.id}", commit=False)
    db.session.commit()
    warning = None if jobs.live_workers() else "The background worker is not running. Start it with `python worker.py`."
    return jsonify({"deployment_id": dep.id, "url": url_for("deployments.detail", dep_id=dep.id),
                    "warning": warning}), 202


# --------------------------------------------------------------------------- server controls & destroy
@bp.post("/applications/<int:app_id>/environment/<action>")
@login_required
def environment_action(app_id, action):
    app = _owned_app(app_id)
    if action not in ("start", "stop", "reboot"):
        abort(404)
    env = app.current_environment()
    if env is None or not env.instance_id:
        flash("This application has no environment.", "warning")
    elif app.active_deployment_id:
        flash("Wait for the running deployment to finish.", "warning")
    elif action == "stop" and env.name == "prod" and not current_user.is_admin:
        flash("Only an administrator can stop a production server.", "danger")
    else:
        jobs.enqueue("instance_action", {"environment_id": env.id, "action": action, "user_id": current_user.id})
        db.session.commit()
        activity.record(current_user.id, "ec2_operation", f"Requested EC2 {action} for {app.app_name}", app.id)
        flash(f"Server {action} requested. You will get a notification when it is done.", "info")
    return redirect(url_for("applications.detail", app_id=app.id))


@bp.post("/applications/<int:app_id>/environment/destroy")
@login_required
def destroy(app_id):
    app = _owned_app(app_id)
    env = app.current_environment()
    if env is None:
        flash("Nothing to destroy.", "info")
    elif app.active_deployment_id:
        flash("Wait for the running deployment to finish.", "warning")
    elif request.form.get("confirm_name") != app.app_name:
        flash("Type the application name exactly to confirm destruction.", "danger")
    elif env.name == "prod" and not current_user.is_admin:
        flash("Only an administrator can destroy a production environment.", "danger")
    else:
        jobs.enqueue("destroy", {"environment_id": env.id, "user_id": current_user.id})
        env.status = "destroying"
        db.session.commit()
        activity.record(current_user.id, "environment_destroy_requested", f"Destroy requested for {app.app_name}",
                        app.id)
        flash("Destroy requested: the EC2 instance and DeployEase security group will be removed.", "warning")
    return redirect(url_for("applications.detail", app_id=app.id))
