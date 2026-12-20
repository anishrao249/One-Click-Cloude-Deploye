"""Administrator pages: users/roles and deployment templates (SRS §3.1, Module 5.6)."""
from flask import Blueprint, flash, redirect, render_template, url_for
from flask_login import current_user

from ..extensions import db
from ..models import DeploymentTemplate, Role, User
from ..security import role_required
from ..services import activity

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.get("/users")
@role_required(Role.ADMIN)
def users():
    return render_template("admin/users.html", users=User.query.order_by(User.id).all())


@bp.post("/users/<int:user_id>/role")
@role_required(Role.ADMIN)
def toggle_role(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("You cannot change your own role.", "warning")
    else:
        user.role = Role.DEVELOPER if user.role == Role.ADMIN else Role.ADMIN
        db.session.commit()
        activity.record(current_user.id, "permission_change", f"Set role of {user.email} to {user.role}")
        flash(f"{user.email} is now {user.role}.", "success")
    return redirect(url_for("admin.users"))


@bp.post("/users/<int:user_id>/active")
@role_required(Role.ADMIN)
def toggle_active(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        flash("You cannot deactivate yourself.", "warning")
    else:
        user.is_active_flag = not user.is_active_flag
        db.session.commit()
        activity.record(current_user.id, "permission_change",
                        f"{'Activated' if user.is_active_flag else 'Deactivated'} {user.email}")
        flash(f"{user.email} {'activated' if user.is_active_flag else 'deactivated'}.", "success")
    return redirect(url_for("admin.users"))


@bp.get("/templates")
@role_required(Role.ADMIN)
def templates():
    return render_template("admin/templates.html",
                           templates=DeploymentTemplate.query.order_by(DeploymentTemplate.id).all())


@bp.post("/templates/<int:template_id>/toggle")
@role_required(Role.ADMIN)
def toggle_template(template_id):
    tmpl = db.get_or_404(DeploymentTemplate, template_id)
    tmpl.status = "disabled" if tmpl.status == "enabled" else "enabled"
    db.session.commit()
    activity.record(current_user.id, "template_change", f"Template {tmpl.slug} {tmpl.status}")
    flash(f"Template {tmpl.template_name} {tmpl.status}.", "success")
    return redirect(url_for("admin.templates"))
