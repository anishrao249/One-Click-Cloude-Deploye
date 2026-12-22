"""Background worker: runs deployments, EC2 actions and environment destruction (architecture §3.3).

    python worker.py

Claims jobs from the MySQL `jobs` table, runs up to DEPLOYEASE_WORKER_CONCURRENCY at a time, and writes a
heartbeat so the web UI can tell whether a worker is online.
"""
import logging
import os
import signal
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv

load_dotenv()

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Job  # noqa: E402
from app.services import jobs  # noqa: E402
from app.services.operations import execute_job, fail_orphaned_deployment  # noqa: E402
from app.services.templates import sync_to_db  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [worker] %(message)s")
log = logging.getLogger("deployease.worker")
logging.getLogger("paramiko").setLevel(logging.WARNING)

app = create_app()
WORKER_ID = f"{socket.gethostname()}-{os.getpid()}"
stop = threading.Event()


def run_job(job_id: int) -> None:
    with app.app_context():
        job = db.session.get(Job, job_id)
        log.info("Job %s (%s) started: %s", job.id, job.job_type, job.payload)
        try:
            execute_job(job)
            jobs.finish(job_id)
            log.info("Job %s finished", job_id)
        except Exception as exc:  # noqa: BLE001
            log.exception("Job %s failed", job_id)
            db.session.rollback()
            jobs.finish(job_id, error=f"{type(exc).__name__}: {exc}")


def recover_orphans() -> None:
    for job in jobs.orphaned_jobs(WORKER_ID):
        log.warning("Job %s was left running by worker %s; marking it failed", job.id, job.locked_by)
        fail_orphaned_deployment(job, "The worker stopped while this deployment was running. Deploy again.")
        jobs.finish(job.id, error="Worker stopped during the job")


def main() -> None:
    concurrency = app.config["WORKER_CONCURRENCY"]
    poll = app.config["WORKER_POLL_SECONDS"]
    with app.app_context():
        log.info("Synced %s deployment templates", sync_to_db())
        jobs.heartbeat(WORKER_ID)
        recover_orphans()
    log.info("Worker %s ready (concurrency %s, code version %s, python %s, db %s)", WORKER_ID, concurrency,
             jobs.LOADED_CODE_VERSION, sys.executable, app.config["SQLALCHEMY_DATABASE_URI"])
    if ".venv" not in sys.executable:
        log.warning("Not running from the project's .venv. Use: .\\.venv\\Scripts\\python.exe worker.py")

    running = set()
    last_recovery = time.monotonic()
    with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="job") as pool:
        while not stop.is_set():
            running = {f for f in running if not f.done()}
            try:
                with app.app_context():
                    jobs.heartbeat(WORKER_ID)
                    for job_id in jobs.claim(WORKER_ID, concurrency - len(running)):
                        running.add(pool.submit(run_job, job_id))
                    if time.monotonic() - last_recovery > 300:
                        recover_orphans()
                        last_recovery = time.monotonic()
            except Exception:  # noqa: BLE001 — e.g. database briefly unavailable
                log.exception("Worker loop error; retrying")
            stop.wait(poll)
        log.info("Stopping: waiting for %s running job(s)…", len(running))


def _signal(*_):
    stop.set()


if __name__ == "__main__":
    signal.signal(signal.SIGINT, _signal)
    signal.signal(signal.SIGTERM, _signal)
    main()
