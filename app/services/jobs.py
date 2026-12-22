"""MySQL-backed job queue (architecture §3.3, §13). Claiming uses a conditional UPDATE, which is atomic on
both MySQL and SQLite, so two workers can never run the same job."""
import hashlib
import time
from datetime import timedelta
from pathlib import Path

from sqlalchemy import update

from ..extensions import db
from ..models import Job, PlatformSetting, utcnow

HEARTBEAT_PREFIX = "worker_heartbeat:"
_ROOT = Path(__file__).resolve().parents[2]


def _fingerprint() -> str:
    """Short hash of the code that runs deployments (app/*.py, deploy_templates/, worker.py)."""
    h = hashlib.sha1(usedforsecurity=False)
    files = [p for p in (_ROOT / "app").rglob("*.py") if "__pycache__" not in p.parts]
    files += [p for p in (_ROOT / "deploy_templates").rglob("*") if p.is_file()]
    files.append(_ROOT / "worker.py")
    for path in sorted(files):
        try:
            h.update(path.relative_to(_ROOT).as_posix().encode() + b"\0" + path.read_bytes())
        except OSError:
            continue
    return h.hexdigest()[:12]


# The code this process loaded when it started. A worker that keeps running after the code changes still
# executes the old version — the dashboard warns about that (stale_workers).
LOADED_CODE_VERSION = _fingerprint()
_disk_cache: tuple[float, str] = (0.0, LOADED_CODE_VERSION)


def disk_code_version(max_age: float = 15.0) -> str:
    global _disk_cache
    if time.monotonic() - _disk_cache[0] > max_age:
        _disk_cache = (time.monotonic(), _fingerprint())
    return _disk_cache[1]


def enqueue(job_type: str, payload: dict, max_attempts: int = 1, delay_seconds: int = 0) -> Job:
    job = Job(job_type=job_type, payload=payload, max_attempts=max_attempts,
              run_after=utcnow() + timedelta(seconds=delay_seconds))
    db.session.add(job)
    return job


def claim(worker_id: str, limit: int) -> list[int]:
    if limit <= 0:
        return []
    now = utcnow()
    candidates = [row.id for row in db.session.query(Job.id)
                  .filter(Job.status == "queued", Job.run_after <= now).order_by(Job.id).limit(limit)]
    claimed = []
    for job_id in candidates:
        result = db.session.execute(
            update(Job).where(Job.id == job_id, Job.status == "queued")
            .values(status="running", locked_by=worker_id, locked_at=now, attempts=Job.attempts + 1))
        if result.rowcount == 1:
            claimed.append(job_id)
    db.session.commit()
    return claimed


def finish(job_id: int, error: str | None = None, retry_in: int | None = None) -> None:
    job = db.session.get(Job, job_id)
    if job is None:
        return
    if error and retry_in is not None and job.attempts < job.max_attempts:
        job.status, job.run_after, job.locked_by = "queued", utcnow() + timedelta(seconds=retry_in), None
    else:
        job.status = "failed" if error else "done"
        job.finished_at = utcnow()
    job.last_error = (error or None) and error[:4000]
    db.session.commit()


def heartbeat(worker_id: str) -> None:
    key = HEARTBEAT_PREFIX + worker_id
    value = f"{utcnow().isoformat()}|{LOADED_CODE_VERSION}"
    row = db.session.get(PlatformSetting, key)
    if row is None:
        db.session.add(PlatformSetting(key=key, value=value))
    else:
        row.value = value
        row.updated_at = utcnow()
    db.session.commit()


def stale_workers(max_age_seconds: int = 30) -> list[str]:
    """Live workers still running code older than what is on disk now (they need a restart)."""
    cutoff = utcnow() - timedelta(seconds=max_age_seconds)
    current = disk_code_version()
    rows = PlatformSetting.query.filter(PlatformSetting.key.like(HEARTBEAT_PREFIX + "%"),
                                        PlatformSetting.updated_at >= cutoff).all()
    return [r.key[len(HEARTBEAT_PREFIX):] for r in rows if (r.value or "").partition("|")[2] != current]


def live_workers(max_age_seconds: int = 30) -> list[str]:
    cutoff = utcnow() - timedelta(seconds=max_age_seconds)
    rows = PlatformSetting.query.filter(PlatformSetting.key.like(HEARTBEAT_PREFIX + "%"),
                                        PlatformSetting.updated_at >= cutoff).all()
    return [r.key[len(HEARTBEAT_PREFIX):] for r in rows]


def orphaned_jobs(worker_id: str) -> list[Job]:
    """Jobs marked running by a worker that is no longer sending heartbeats."""
    alive = set(live_workers(60)) | {worker_id}
    return [j for j in Job.query.filter_by(status="running").all() if j.locked_by not in alive]
