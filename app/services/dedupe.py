"""Duplicate project detection backed by MySQL (architecture §10).

Three checkpoints use this module: before upload (archive hash from the browser), after extraction
(content hash, enforced by the UNIQUE index on source_packages.dedupe_key) and before deploy.
"""
from flask import current_app, url_for

from ..models import Application, PackageStatus, SourcePackage


class DuplicatePackage(Exception):
    def __init__(self, existing: SourcePackage):
        super().__init__("Duplicate project")
        self.existing = existing


def enabled() -> bool:
    return bool(current_app.config.get("DEDUPE_ENABLED", True))


def scope() -> str:
    return current_app.config.get("DEDUPE_SCOPE", "global")


def dedupe_key(content_hash: str, owner_id: int) -> str:
    return f"{owner_id}:{content_hash}" if scope() == "per_user" else content_hash


def _active(query, owner_id: int):
    query = query.filter(SourcePackage.status.in_(PackageStatus.HOLDS_DEDUPE_SLOT))
    if scope() == "per_user":
        query = query.join(Application).filter(Application.created_by == owner_id)
    return query


def find_by_archive_hash(archive_sha256: str, owner_id: int) -> SourcePackage | None:
    if not enabled():
        return None
    return _active(SourcePackage.query.filter(SourcePackage.archive_sha256 == archive_sha256.lower()),
                   owner_id).first()


def find_by_content_hash(content_hash: str, owner_id: int, exclude_id: int | None = None) -> SourcePackage | None:
    if not enabled():
        return None
    q = SourcePackage.query.filter(SourcePackage.dedupe_key == dedupe_key(content_hash, owner_id))
    if exclude_id:
        q = q.filter(SourcePackage.id != exclude_id)
    return q.first()


def describe(existing: SourcePackage, viewer) -> dict:
    """User-facing description. Details are revealed only to the owner (or an admin)."""
    app = existing.application
    if viewer.is_admin or app.created_by == viewer.id:
        return {
            "code": "DUPLICATE_PACKAGE",
            "message": (f"This project was already uploaded as '{app.app_name}' on "
                        f"{existing.created_at:%Y-%m-%d %H:%M} UTC (package #{existing.id}). "
                        f"Redeploy the existing package instead of uploading it again."),
            "details": {"application_id": app.id, "application_name": app.app_name, "package_id": existing.id,
                        "application_url": url_for("applications.detail", app_id=app.id)},
        }
    return {"code": "DUPLICATE_PACKAGE",
            "message": "This project already exists on the platform. Contact an administrator if you need access.",
            "details": {}}
