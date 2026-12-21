"""Background operations other than deploy: environment destruction (SRS Module 19), full app deletion
(EC2 termination + history purge), EC2 start/stop/reboot (SRS Module 14), and the worker job dispatcher."""
from __future__ import annotations

import shutil
from pathlib import Path

from flask import current_app

from ..extensions import db
from ..models import (Application, AppStatus, Deployment, DeploymentConfig, DeploymentLog, DeployStatus,
                      Environment, EnvironmentVariable, Job, LogLevel, ResourceTracking, SourcePackage, utcnow)
from . import activity, aws
from .crypto import decrypt


def _session_for(env: Environment):
    conn = env.aws_connection
    creds = aws.Credentials(decrypt(conn.access_key_id_enc), decrypt(conn.secret_access_key_enc))
    return aws.session(creds, env.region)


def _mark_deleted(env: Environment, resource_id: str) -> None:
    for row in ResourceTracking.query.filter_by(environment_id=env.id, resource_id=resource_id,
                                                deleted_at=None).all():
        row.resource_status, row.deleted_at = "deleted", utcnow()


def destroy_environment(env_id: int, log=None, user_id: int | None = None, *, notify: bool = True) -> None:
    """Terminate the instance and delete the security group only if DeployEase created it and nothing else uses it."""
    say = log or (lambda message, level=LogLevel.INFO, **_: None)
    env = db.session.get(Environment, env_id)
    if env is None or env.destroyed_at:
        return
    app = env.application
    env.status = "destroying"
    db.session.commit()
    ec2 = aws.client(_session_for(env), "ec2")

    if env.instance_id:
        try:
            state = aws.describe_instance(ec2, env.instance_id)["state"]
        except aws.AwsError as exc:
            if exc.code not in ("INSTANCE_NOT_FOUND", "InvalidInstanceID.NotFound"):
                raise
            state = "terminated"
        if state != "terminated":
            say(f"Terminating instance {env.instance_id}…", LogLevel.WARNING)
            aws.instance_action(ec2, env.instance_id, "terminate")
            aws.wait_for_state(ec2, env.instance_id, "terminated", timeout=900)
        _mark_deleted(env, env.instance_id)
        say(f"Instance {env.instance_id} terminated.", LogLevel.SUCCESS)

    sg_id = env.security_group_id
    if sg_id:
        created_by_us = ResourceTracking.query.filter_by(environment_id=env.id, resource_id=sg_id).first()
        shared = Environment.query.filter(Environment.security_group_id == sg_id, Environment.id != env.id,
                                          Environment.destroyed_at.is_(None)).count()
        if created_by_us and not shared:
            if aws.delete_security_group(ec2, sg_id):
                _mark_deleted(env, sg_id)
                say(f"Security group {sg_id} deleted.", LogLevel.SUCCESS)
            else:
                say(f"Security group {sg_id} is still in use and was kept.", LogLevel.WARNING)
        else:
            say(f"Security group {sg_id} kept (shared or not created by DeployEase).", LogLevel.INFO)

    env.status, env.destroyed_at = "destroyed", utcnow()
    if app.current_environment() is None:
        app.status = AppStatus.NOT_DEPLOYED
    db.session.commit()
    activity.record(user_id or app.created_by, "environment_destroyed",
                    f"Destroyed environment of {app.app_name} ({env.instance_id or 'no instance'})", app.id)
    if notify:
        activity.notify(app.created_by, f"{app.app_name} environment destroyed",
                        "The EC2 instance and DeployEase-created security group were removed.", "warning",
                        f"/applications/{app.id}")


def purge_application(app_id: int, user_id: int | None = None, *, storage_dir: Path | None = None,
                      notify: bool = False) -> str | None:
    """Remove an application, all of its deployment history/logs/configs/packages, and its stored artifacts.

    Call only after all live EC2 environments for the app have been destroyed.
    """
    app = db.session.get(Application, app_id)
    if app is None:
        return None
    name = app.app_name
    owner_id = app.created_by
    storage = Path(storage_dir or current_app.config["STORAGE_DIR"])
    pkg_ids = [p.id for p in SourcePackage.query.filter_by(application_id=app.id).all()]
    dep_ids = [d.id for d in Deployment.query.filter_by(application_id=app.id).all()]

    if dep_ids:
        DeploymentLog.query.filter(DeploymentLog.deployment_id.in_(dep_ids)).delete(synchronize_session=False)
    for model in (Deployment, ResourceTracking, Environment, DeploymentConfig, EnvironmentVariable, SourcePackage):
        model.query.filter_by(application_id=app.id).delete(synchronize_session=False)
    db.session.delete(app)
    db.session.commit()

    # Delete package artifacts from disk after DB commit so a DB failure never orphans DB rows from files.
    for pkg_id in pkg_ids:
        shutil.rmtree(storage / "packages" / str(pkg_id), ignore_errors=True)

    activity.record(user_id or owner_id, "application_deleted",
                    f"Deleted application {name} and its deployment history")
    if notify:
        activity.notify(owner_id, f"{name} deleted",
                        "The EC2 instance was terminated and all deployment history was removed.", "info",
                        "/applications")
    return name


def destroy_and_delete(env_id: int | None, app_id: int, user_id: int) -> None:
    """Terminate every active EC2 environment for an app, then delete all DB history and artifacts."""
    app = db.session.get(Application, app_id)
    if app is None:
        return
    envs = (Environment.query.filter_by(application_id=app.id)
            .filter(Environment.destroyed_at.is_(None)).order_by(Environment.id).all())
    if env_id and all(e.id != env_id for e in envs):
        extra = db.session.get(Environment, env_id)
        if extra and extra.destroyed_at is None:
            envs.insert(0, extra)

    for env in envs:
        try:
            destroy_environment(env.id, user_id=user_id, notify=False)
        except Exception as exc:
            # Keep DB rows intact so the user never loses track of a live EC2 instance; allow retry.
            db.session.rollback()
            env = db.session.get(Environment, env.id)
            if env and env.destroyed_at is None:
                env.status = "failed"
            activity.record(user_id, "application_delete_failed",
                            f"Failed to terminate EC2 for {app.app_name}: {exc}", app.id, status="failed", commit=False)
            activity.notify(app.created_by, f"Could not delete {app.app_name}",
                            f"EC2 termination failed so history was kept: {exc}", "error",
                            f"/applications/{app.id}", commit=False)
            db.session.commit()
            raise

    purge_application(app_id, user_id=user_id, notify=True)


def instance_action(env_id: int, action: str, user_id: int) -> None:
    env = db.session.get(Environment, env_id)
    if env is None or env.destroyed_at or not env.instance_id:
        return
    app = env.application
    ec2 = aws.client(_session_for(env), "ec2")
    aws.instance_action(ec2, env.instance_id, action)
    if action == "stop":
        aws.wait_for_state(ec2, env.instance_id, "stopped")
        env.status, app.status = "stopped", AppStatus.STOPPED
    else:
        info = aws.wait_for_state(ec2, env.instance_id, "running")
        old_ip, env.public_ip, env.status = env.public_ip, info["public_ip"], "running"
        if env.current_deployment_id:
            app.status = AppStatus.RUNNING
        if old_ip and old_ip != env.public_ip:
            activity.notify(app.created_by, f"{app.app_name} has a new public IP",
                            f"After {action}, the instance moved from {old_ip} to {env.public_ip}. "
                            f"New URL: http://{env.public_ip}/", "warning", f"/applications/{app.id}", commit=False)
            dep = db.session.get(Deployment, env.current_deployment_id) if env.current_deployment_id else None
            if dep:
                dep.app_url = f"http://{env.public_ip}/"
    db.session.commit()
    activity.record(user_id, "ec2_operation", f"EC2 {action} on {env.instance_id} ({app.app_name})", app.id)
    activity.notify(app.created_by, f"{app.app_name}: server {action} completed", env.instance_id, "info",
                    f"/applications/{app.id}")


def execute_job(job: Job) -> None:
    payload = job.payload or {}
    if job.job_type == "deploy":
        from .pipeline import run_deployment
        run_deployment(payload["deployment_id"])
    elif job.job_type == "destroy":
        destroy_environment(payload["environment_id"], user_id=payload.get("user_id"))
    elif job.job_type == "destroy_and_delete":
        destroy_and_delete(payload.get("environment_id"), payload["application_id"], payload["user_id"])
    elif job.job_type == "instance_action":
        instance_action(payload["environment_id"], payload["action"], payload["user_id"])
    else:
        raise ValueError(f"Unknown job type {job.job_type!r}")


def fail_orphaned_deployment(job: Job, reason: str) -> None:
    """A worker died mid-deployment or deletion: reset state instead of leaving it stuck forever."""
    payload = job.payload or {}
    if job.job_type == "deploy":
        dep = db.session.get(Deployment, payload.get("deployment_id"))
        if dep and dep.deployment_status in DeployStatus.ACTIVE:
            dep.deployment_status, dep.error_message, dep.completed_at = DeployStatus.FAILED, reason, utcnow()
            dep.application.active_deployment_id = None
            dep.application.status = AppStatus.FAILED
            db.session.commit()
    elif job.job_type in ("destroy", "destroy_and_delete"):
        env = db.session.get(Environment, payload.get("environment_id"))
        if env and env.destroyed_at is None and env.status == "destroying":
            env.status = "failed"
            db.session.commit()
