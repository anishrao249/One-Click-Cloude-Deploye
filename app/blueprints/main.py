"""Dashboard (SRS Module 2), notifications (Module 12) and activity log (Module 18)."""
from datetime import timedelta

from flask import Blueprint, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import (ActivityLog, Application, Deployment, DeployStatus, Environment, Notification,
                      ResourceTracking, utcnow)
from ..services import cost

bp = Blueprint("main", __name__)

RANGES = {"today": 1, "7d": 7, "30d": 30}


def _scoped(query, model, owner_col):
    return query if current_user.is_admin else query.filter(owner_col == current_user.id)


@bp.get("/")
@login_required
def dashboard():
    rng = request.args.get("range", "30d")
    since = utcnow() - timedelta(days=RANGES[rng]) if rng in RANGES else None

    apps = _scoped(Application.query, Application, Application.created_by)
    deps = _scoped(Deployment.query.join(Application), Deployment, Application.created_by)
    if since:
        deps = deps.filter(Deployment.deployed_at >= since)
    envs = _scoped(Environment.query.join(Application), Environment, Application.created_by) \
        .filter(Environment.destroyed_at.is_(None))

    total = deps.count()
    successful = deps.filter(Deployment.deployment_status == DeployStatus.RUNNING).count()
    failed = deps.filter(Deployment.deployment_status.in_([DeployStatus.FAILED, DeployStatus.ROLLED_BACK])).count()
    completed = successful + failed
    stats = {
        "applications": apps.count(),
        "deployments": total,
        "successful": successful,
        "failed": failed,
        "active": deps.filter(Deployment.deployment_status.in_(DeployStatus.ACTIVE)).count(),
        "success_rate": round(successful / completed * 100, 1) if completed else None,
        "running_instances": envs.filter(Environment.status == "running").count(),
        "stopped_instances": envs.filter(Environment.status == "stopped").count(),
        "managed_resources": _scoped(ResourceTracking.query, ResourceTracking, ResourceTracking.owner_id)
        .filter(ResourceTracking.deleted_at.is_(None)).count(),
    }
    active_envs = envs.order_by(Environment.id.desc()).all()
    cost_summary = cost.summarize_environments(active_envs)
    recent = deps.order_by(Deployment.id.desc()).limit(8).all()
    activities = _scoped(ActivityLog.query, ActivityLog, ActivityLog.user_id) \
        .order_by(ActivityLog.id.desc()).limit(8).all()
    return render_template("dashboard.html", stats=stats, cost=cost_summary, recent=recent,
                           activities=activities, range=rng)


@bp.get("/notifications")
@login_required
def notifications():
    items = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.id.desc()).limit(100).all()
    return render_template("notifications.html", items=items)


@bp.post("/notifications/<int:notification_id>/read")
@login_required
def read_notification(notification_id):
    note = Notification.query.filter_by(id=notification_id, user_id=current_user.id).first_or_404()
    note.is_read = True
    db.session.commit()
    if note.link and note.link.startswith("/") and not note.link.startswith("//"):
        return redirect(note.link)
    return redirect(url_for("main.notifications"))


@bp.post("/notifications/read-all")
@login_required
def read_all_notifications():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    return redirect(url_for("main.notifications"))


@bp.get("/activity")
@login_required
def activity_log():
    q = ActivityLog.query
    if not current_user.is_admin:
        q = q.filter(ActivityLog.user_id == current_user.id)
    activity_type = request.args.get("type")
    if activity_type:
        q = q.filter(ActivityLog.activity_type == activity_type)
    items = q.order_by(ActivityLog.id.desc()).limit(300).all()
    types = [t for (t,) in db.session.query(ActivityLog.activity_type).distinct().order_by(ActivityLog.activity_type)]
    return render_template("activity.html", items=items, types=types, selected=activity_type)
