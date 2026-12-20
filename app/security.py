"""Authorization helpers: RBAC decorator and ownership checks (prevents IDOR)."""
from functools import wraps

from flask import abort, jsonify
from flask_login import current_user, login_required

from .extensions import db


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def owned_or_404(model, object_id: int, owner_attr: str = "created_by"):
    """Load an object the current user owns; admins can see everything. Others get 404, not 403."""
    obj = db.session.get(model, object_id)
    if obj is None or (not current_user.is_admin and getattr(obj, owner_attr) != current_user.id):
        abort(404)
    return obj


def api_error(code: str, message: str, status: int, details: dict | None = None):
    return jsonify({"error": {"code": code, "message": message, "details": details or {}}}), status
