"""Deployment history (SRS Module 10), live status and logs (Modules 8, 12)."""
from flask import Blueprint, Response, abort, jsonify, render_template, request
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Application, Deployment, DeploymentLog, DeployStatus

bp = Blueprint("deployments", __name__)

STAGES = [DeployStatus.PENDING, DeployStatus.VALIDATING, DeployStatus.PROVISIONING, DeployStatus.INSTALLING,
          DeployStatus.DEPLOYING, DeployStatus.HEALTH_CHECKING, DeployStatus.RUNNING]


def _owned_deployment(dep_id: int) -> Deployment:
    dep = db.session.get(Deployment, dep_id)
    if dep is None or (not current_user.is_admin and dep.application.created_by != current_user.id):
        abort(404)
    return dep


@bp.get("/deployments")
@login_required
def index():
    q = Deployment.query.join(Application)
    if not current_user.is_admin:
        q = q.filter(Application.created_by == current_user.id)
    status = request.args.get("status")
    app_id = request.args.get("app", type=int)
    if status:
        q = q.filter(Deployment.deployment_status == status)
    if app_id:
        q = q.filter(Deployment.application_id == app_id)
    items = q.order_by(Deployment.id.desc()).limit(200).all()
    return render_template("deployments/list.html", items=items, status=status,
                           statuses=STAGES + [DeployStatus.FAILED, DeployStatus.ROLLED_BACK])


@bp.get("/deployments/<int:dep_id>")
@login_required
def detail(dep_id):
    dep = _owned_deployment(dep_id)
    return render_template("deployments/detail.html", dep=dep, stages=STAGES)


def _status_payload(dep: Deployment) -> dict:
    return {
        "id": dep.id, "status": dep.deployment_status, "active": dep.is_active,
        "error": dep.error_message, "app_url": dep.app_url, "instance_id": dep.instance_id,
        "public_ip": dep.public_ip, "region": dep.region, "instance_type": dep.instance_type,
        "duration": dep.deployment_duration, "application_status": dep.application.status,
    }


@bp.get("/api/deployments/<int:dep_id>")
@login_required
def status(dep_id):
    return jsonify(_status_payload(_owned_deployment(dep_id)))


@bp.get("/api/deployments/<int:dep_id>/logs")
@login_required
def logs(dep_id):
    dep = _owned_deployment(dep_id)
    after = request.args.get("after", 0, type=int)
    rows = (DeploymentLog.query.filter(DeploymentLog.deployment_id == dep.id, DeploymentLog.id > after)
            .order_by(DeploymentLog.id).limit(500).all())
    return jsonify({"status": _status_payload(dep),
                    "logs": [{"id": r.id, "level": r.log_level, "stage": r.stage, "message": r.log_content,
                              "time": r.created_at.strftime("%H:%M:%S")} for r in rows]})


@bp.get("/deployments/<int:dep_id>/logs.txt")
@login_required
def download_logs(dep_id):
    dep = _owned_deployment(dep_id)
    rows = DeploymentLog.query.filter_by(deployment_id=dep.id).order_by(DeploymentLog.id).all()
    body = "\n".join(f"{r.created_at:%Y-%m-%d %H:%M:%S} [{r.log_level}] [{r.stage or '-'}] {r.log_content}"
                     for r in rows)
    return Response(body, mimetype="text/plain",
                    headers={"Content-Disposition": f"attachment; filename=deployment-{dep.id}.log"})
