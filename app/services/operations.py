"""Background operations other than deploy: environment destruction (SRS Module 19), EC2 start/stop/reboot
(SRS Module 14), and the job dispatcher used by the worker."""
from __future__ import annotations

from ..extensions import db
from ..models import (AppStatus, Deployment, DeployStatus, Environment, Job, LogLevel, ResourceTracking, utcnow)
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


def destroy_environment(env_id: int, log=None, user_id: int | None = None) -> None:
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
    activity.notify(app.created_by, f"{app.app_name} environment destroyed",
                    "The EC2 instance and DeployEase-created security group were removed.", "warning",
                    f"/applications/{app.id}")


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
    elif job.job_type == "instance_action":
        instance_action(payload["environment_id"], payload["action"], payload["user_id"])
    else:
        raise ValueError(f"Unknown job type {job.job_type!r}")


def fail_orphaned_deployment(job: Job, reason: str) -> None:
    """A worker died mid-deployment: record it instead of leaving the deployment 'in progress' forever."""
    if job.job_type != "deploy":
        return
    dep = db.session.get(Deployment, (job.payload or {}).get("deployment_id"))
    if dep and dep.deployment_status in DeployStatus.ACTIVE:
        dep.deployment_status, dep.error_message, dep.completed_at = DeployStatus.FAILED, reason, utcnow()
        dep.application.active_deployment_id = None
        dep.application.status = AppStatus.FAILED
        db.session.commit()
