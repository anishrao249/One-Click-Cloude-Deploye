"""Configuration, read from environment variables (loaded from .env by run.py / worker.py)."""
import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY")

    # MySQL in normal use: mysql+pymysql://user:pass@localhost:3306/deployease
    # Falls back to a local SQLite file in database/ so the app runs cleanly before MySQL is configured.
    DATABASE_DIR = BASE_DIR / "database"
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or (
        f"sqlite:///{(DATABASE_DIR / 'deployease.sqlite').as_posix()}"
    )
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Comma-separated Fernet keys; the first encrypts, all decrypt (key rotation).
    FERNET_KEYS = os.environ.get("DEPLOYEASE_FERNET_KEYS", "")

    STORAGE_DIR = Path(os.environ.get("DEPLOYEASE_STORAGE_DIR", BASE_DIR / "storage"))
    DEPLOY_TEMPLATES_DIR = BASE_DIR / "deploy_templates"

    # Upload limits (architecture §5)
    MAX_UPLOAD_MB = int(os.environ.get("DEPLOYEASE_MAX_UPLOAD_MB", "200"))
    MAX_CONTENT_LENGTH = (MAX_UPLOAD_MB + 1) * 1024 * 1024
    MAX_UNCOMPRESSED_MB = int(os.environ.get("DEPLOYEASE_MAX_UNCOMPRESSED_MB", "1024"))
    MAX_ZIP_ENTRIES = int(os.environ.get("DEPLOYEASE_MAX_ZIP_ENTRIES", "20000"))
    MAX_COMPRESSION_RATIO = 200

    # Duplicate detection (architecture §10): "global" or "per_user"
    DEDUPE_ENABLED = _bool("DEPLOYEASE_DEDUPE_ENABLED", True)
    DEDUPE_SCOPE = os.environ.get("DEPLOYEASE_DEDUPE_SCOPE", "global")

    # Worker
    WORKER_CONCURRENCY = int(os.environ.get("DEPLOYEASE_WORKER_CONCURRENCY", "3"))
    WORKER_POLL_SECONDS = 2
    HEALTH_CHECK_TIMEOUT_SECONDS = 120
    SSH_CONNECT_TIMEOUT_SECONDS = 300

    # Sessions / security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
    REMEMBER_COOKIE_HTTPONLY = True
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    WTF_CSRF_TIME_LIMIT = None
    RATELIMIT_STORAGE_URI = "memory://"
    RATELIMIT_ENABLED = True

    # Extra CIDRs always allowed to SSH, in addition to the auto-detected public IPs of this server.
    # Use when your ISP rotates through an IP range, e.g. "103.171.121.0/24,36.255.84.0/24".
    SSH_EXTRA_CIDRS = [c.strip() for c in os.environ.get("DEPLOYEASE_SSH_ALLOWED_CIDRS", "").split(",") if c.strip()]

    # Defaults pre-filled on the "Connect AWS account" form (the values are still saved per connection).
    DEFAULT_PEM_PATH = os.environ.get("DEPLOYEASE_PEM_PATH", "")
    DEFAULT_KEY_PAIR_NAME = os.environ.get("DEPLOYEASE_KEY_PAIR_NAME", "")
    DEFAULT_AWS_REGION = os.environ.get("DEPLOYEASE_AWS_REGION", "ap-south-1")

    # Allows the very first registered account to become administrator.
    FIRST_USER_IS_ADMIN = _bool("DEPLOYEASE_FIRST_USER_IS_ADMIN", True)


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key"
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    FERNET_KEYS = "ZmDfcTF7_60GrrY167zsiPd67pEvs0aGOv2oasOM1Pg="
    DEDUPE_ENABLED = True
    DEDUPE_SCOPE = "global"
