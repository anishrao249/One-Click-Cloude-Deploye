"""User activity tracking (SRS Module 18) and in-app notifications (SRS Module 12)."""
from ..extensions import db
from ..models import ActivityLog, Notification


def record(user_id, activity_type: str, activity: str, application_id=None, status: str = "success",
           commit: bool = True) -> None:
    db.session.add(ActivityLog(user_id=user_id, activity_type=activity_type, activity=activity[:255],
                               application_id=application_id, activity_status=status))
    if commit:
        db.session.commit()


def notify(user_id: int, title: str, message: str = "", kind: str = "info", link: str | None = None,
           commit: bool = True) -> None:
    db.session.add(Notification(user_id=user_id, title=title[:255], message=message,
                                notification_type=kind, link=link))
    if commit:
        db.session.commit()
