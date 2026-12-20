"""Database models. See docs/architecture.md §12 for the data model and its differences from the SRS."""
from datetime import datetime, timezone

from flask_login import UserMixin
from sqlalchemy.dialects import mysql
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db

LongText = db.Text().with_variant(mysql.LONGTEXT(), "mysql")


def utcnow() -> datetime:
    """Naive UTC timestamp (MySQL DATETIME has no timezone)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# --------------------------------------------------------------------------- status vocabularies
class Role:
    ADMIN = "admin"
    DEVELOPER = "developer"
    ALL = (ADMIN, DEVELOPER)


class AppStatus:
    REGISTERED = "Registered"
    NOT_DEPLOYED = "Not Deployed"
    DEPLOYING = "Deploying"
    RUNNING = "Running"
    FAILED = "Failed"
    STOPPED = "Stopped"


class DeployStatus:
    PENDING = "Pending"
    VALIDATING = "Validating"
    PROVISIONING = "Provisioning"
    INSTALLING = "Installing"
    DEPLOYING = "Deploying"
    HEALTH_CHECKING = "Health Checking"
    RUNNING = "Running"
    FAILED = "Failed"
    ROLLING_BACK = "Rolling Back"
    ROLLED_BACK = "Rolled Back"

    PIPELINE = (PENDING, VALIDATING, PROVISIONING, INSTALLING, DEPLOYING, HEALTH_CHECKING, RUNNING)
    TERMINAL = (RUNNING, FAILED, ROLLED_BACK)
    ACTIVE = (PENDING, VALIDATING, PROVISIONING, INSTALLING, DEPLOYING, HEALTH_CHECKING, ROLLING_BACK)


class PackageStatus:
    ACCEPTED = "accepted"
    DEPLOYED = "deployed"
    REJECTED = "rejected"
    ARCHIVED = "archived"
    HOLDS_DEDUPE_SLOT = (ACCEPTED, DEPLOYED)


class LogLevel:
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    SUCCESS = "SUCCESS"


# --------------------------------------------------------------------------- users & access
class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default=Role.DEVELOPER)
    is_active_flag = db.Column(db.Boolean, nullable=False, default=True)
    last_login_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self) -> bool:  # used by Flask-Login
        return bool(self.is_active_flag)

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN


class AwsConnection(db.Model):
    """An IAM user's credentials + EC2 key pair used to deploy into the user's AWS account."""
    __tablename__ = "aws_connections"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    access_key_id_enc = db.Column(db.Text, nullable=False)
    secret_access_key_enc = db.Column(db.Text, nullable=False)
    access_key_last4 = db.Column(db.String(4), nullable=False)
    default_region = db.Column(db.String(32), nullable=False)
    key_pair_name = db.Column(db.String(255), nullable=False)
    pem_path = db.Column(db.String(1024), nullable=False)
    account_id = db.Column(db.String(32))
    iam_arn = db.Column(db.String(512))
    status = db.Column(db.String(20), nullable=False, default="unverified")  # unverified|verified|failed
    verify_report = db.Column(db.JSON)
    last_verified_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User")


# --------------------------------------------------------------------------- applications & sources
class DeploymentTemplate(db.Model):
    __tablename__ = "deployment_templates"
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(50), nullable=False, unique=True)
    template_name = db.Column(db.String(120), nullable=False)
    application_type = db.Column(db.String(30), nullable=False)
    description = db.Column(db.Text)
    script_path = db.Column(db.String(255), nullable=False)
    version = db.Column(db.String(20), nullable=False)
    default_port = db.Column(db.Integer)
    needs_port = db.Column(db.Boolean, nullable=False, default=False)
    status = db.Column(db.String(20), nullable=False, default="enabled")  # enabled|disabled
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class Application(db.Model):
    __tablename__ = "applications"
    __table_args__ = (db.UniqueConstraint("created_by", "app_name", name="uq_applications_owner_name"),)
    id = db.Column(db.Integer, primary_key=True)
    app_name = db.Column(db.String(120), nullable=False)
    slug = db.Column(db.String(60), nullable=False)
    description = db.Column(db.Text)
    source_type = db.Column(db.String(20), nullable=False, default="zip")
    deployment_type = db.Column(db.String(30), nullable=False)  # php|laravel|flask|nodejs|wordpress
    template_id = db.Column(db.Integer, db.ForeignKey("deployment_templates.id"), nullable=False)
    application_port = db.Column(db.Integer)
    entry_point = db.Column(db.String(255))
    health_check_path = db.Column(db.String(255), nullable=False, default="/")
    status = db.Column(db.String(20), nullable=False, default=AppStatus.REGISTERED)
    # Concurrency guard: set atomically while a deployment is active (architecture §7.2).
    active_deployment_id = db.Column(db.Integer)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    template = db.relationship("DeploymentTemplate")
    owner = db.relationship("User")
    packages = db.relationship("SourcePackage", back_populates="application",
                               order_by="desc(SourcePackage.id)", lazy="dynamic")
    deployments = db.relationship("Deployment", back_populates="application",
                                  order_by="desc(Deployment.id)", lazy="dynamic")

    def latest_package(self):
        return self.packages.filter(SourcePackage.status.in_(PackageStatus.HOLDS_DEDUPE_SLOT)).first()

    def latest_config(self):
        return DeploymentConfig.query.filter_by(application_id=self.id).order_by(DeploymentConfig.version.desc()).first()

    def current_environment(self):
        return (Environment.query.filter_by(application_id=self.id)
                .filter(Environment.destroyed_at.is_(None)).order_by(Environment.id.desc()).first())


class SourcePackage(db.Model):
    """An uploaded ZIP project after validation (replaces the SRS GitHub repository source)."""
    __tablename__ = "source_packages"
    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=False, index=True)
    uploaded_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    size_bytes = db.Column(db.BigInteger, nullable=False)
    archive_sha256 = db.Column(db.String(64), nullable=False, index=True)
    content_hash = db.Column(db.String(64), nullable=False, index=True)
    # Holds the duplicate-detection key while the package is accepted/deployed, NULL otherwise.
    # The UNIQUE index is what enforces "no duplicate projects" (architecture §10.3).
    dedupe_key = db.Column(db.String(80), unique=True)
    file_count = db.Column(db.Integer, nullable=False, default=0)
    total_bytes = db.Column(db.BigInteger, nullable=False, default=0)
    detected_type = db.Column(db.String(30))
    validation_status = db.Column(db.String(20), nullable=False)  # Passed|Warning|Failed
    validation_report = db.Column(db.JSON)
    artifact_path = db.Column(db.String(1024))
    artifact_sha256 = db.Column(db.String(64))
    status = db.Column(db.String(20), nullable=False, default=PackageStatus.ACCEPTED)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    application = db.relationship("Application", back_populates="packages")
    uploader = db.relationship("User")


class DeploymentConfig(db.Model):
    """Versioned JSON deployment spec (architecture §6)."""
    __tablename__ = "deployment_configs"
    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=False, index=True)
    version = db.Column(db.Integer, nullable=False)
    spec = db.Column(db.JSON, nullable=False)
    validation_status = db.Column(db.String(20), nullable=False)  # Passed|Warning|Failed
    validation_report = db.Column(db.JSON)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class EnvironmentVariable(db.Model):
    """SRS 6.6 Environment Configurations table."""
    __tablename__ = "environment_configurations"
    __table_args__ = (db.UniqueConstraint("application_id", "variable_name", name="uq_envvar_app_name"),)
    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=False, index=True)
    variable_name = db.Column(db.String(128), nullable=False)
    encrypted_value = db.Column(db.Text, nullable=False)
    is_sensitive = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)


# --------------------------------------------------------------------------- infrastructure & deployments
class Environment(db.Model):
    """Application <-> EC2 instance mapping."""
    __tablename__ = "environments"
    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=False, index=True)
    aws_connection_id = db.Column(db.Integer, db.ForeignKey("aws_connections.id"), nullable=False)
    name = db.Column(db.String(20), nullable=False, default="dev")
    region = db.Column(db.String(32), nullable=False)
    instance_id = db.Column(db.String(32))
    instance_type = db.Column(db.String(32))
    public_ip = db.Column(db.String(64))
    security_group_id = db.Column(db.String(32))
    ssh_host_key = db.Column(db.Text)
    current_deployment_id = db.Column(db.Integer)
    status = db.Column(db.String(20), nullable=False, default="provisioning")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    destroyed_at = db.Column(db.DateTime)

    application = db.relationship("Application")
    aws_connection = db.relationship("AwsConnection")


class Deployment(db.Model):
    __tablename__ = "deployments"
    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=False, index=True)
    environment_id = db.Column(db.Integer, db.ForeignKey("environments.id"))
    package_id = db.Column(db.Integer, db.ForeignKey("source_packages.id"), nullable=False)
    config_id = db.Column(db.Integer, db.ForeignKey("deployment_configs.id"), nullable=False)
    package_hash = db.Column(db.String(64), nullable=False)
    trigger = db.Column(db.String(20), nullable=False, default="deploy")  # deploy|redeploy|rollback
    deployment_status = db.Column(db.String(20), nullable=False, default=DeployStatus.PENDING, index=True)
    # Snapshot of the infrastructure used (SRS 6.4), kept for history/compare even after destroy.
    instance_id = db.Column(db.String(32))
    public_ip = db.Column(db.String(64))
    region = db.Column(db.String(32))
    instance_type = db.Column(db.String(32))
    template_version = db.Column(db.String(20))
    release_path = db.Column(db.String(512))
    app_url = db.Column(db.String(512))
    error_message = db.Column(db.Text)
    deployed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    deployed_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    completed_at = db.Column(db.DateTime)
    deployment_duration = db.Column(db.Integer)  # seconds

    application = db.relationship("Application", back_populates="deployments")
    package = db.relationship("SourcePackage")
    config = db.relationship("DeploymentConfig")
    environment = db.relationship("Environment")
    deployer = db.relationship("User")

    @property
    def is_active(self) -> bool:
        return self.deployment_status in DeployStatus.ACTIVE


class DeploymentLog(db.Model):
    __tablename__ = "deployment_logs"
    id = db.Column(db.Integer, primary_key=True)
    deployment_id = db.Column(db.Integer, db.ForeignKey("deployments.id"), nullable=False, index=True)
    log_level = db.Column(db.String(10), nullable=False, default=LogLevel.INFO)
    stage = db.Column(db.String(30))
    log_content = db.Column(LongText, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class ResourceTracking(db.Model):
    """SRS 6.10 — every AWS resource the platform creates is recorded before the next step runs."""
    __tablename__ = "resource_tracking"
    id = db.Column(db.Integer, primary_key=True)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"), nullable=False, index=True)
    environment_id = db.Column(db.Integer, db.ForeignKey("environments.id"))
    aws_connection_id = db.Column(db.Integer, db.ForeignKey("aws_connections.id"))
    resource_id = db.Column(db.String(64), nullable=False)
    resource_type = db.Column(db.String(40), nullable=False)  # ec2-instance|security-group
    region = db.Column(db.String(32), nullable=False)
    resource_status = db.Column(db.String(30), nullable=False, default="active")
    tags = db.Column(db.JSON)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    deleted_at = db.Column(db.DateTime)


# --------------------------------------------------------------------------- notifications, activity, jobs
class Notification(db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    title = db.Column(db.String(255), nullable=False)
    message = db.Column(db.Text)
    notification_type = db.Column(db.String(30), nullable=False, default="info")
    link = db.Column(db.String(512))
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class ActivityLog(db.Model):
    __tablename__ = "activity_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    activity = db.Column(db.String(255), nullable=False)
    activity_type = db.Column(db.String(50), nullable=False, index=True)
    application_id = db.Column(db.Integer, nullable=True)
    activity_status = db.Column(db.String(20), nullable=False, default="success")
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    user = db.relationship("User")


class Job(db.Model):
    """MySQL-backed background job queue (architecture §3.3, §13)."""
    __tablename__ = "jobs"
    __table_args__ = (db.Index("ix_jobs_status_run_after", "status", "run_after"),)
    id = db.Column(db.Integer, primary_key=True)
    job_type = db.Column(db.String(40), nullable=False)
    payload = db.Column(db.JSON, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="queued")  # queued|running|done|failed
    attempts = db.Column(db.Integer, nullable=False, default=0)
    max_attempts = db.Column(db.Integer, nullable=False, default=1)
    run_after = db.Column(db.DateTime, nullable=False, default=utcnow)
    locked_by = db.Column(db.String(64))
    locked_at = db.Column(db.DateTime)
    last_error = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    finished_at = db.Column(db.DateTime)


class PlatformSetting(db.Model):
    __tablename__ = "platform_settings"
    key = db.Column(db.String(100), primary_key=True)
    value = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
