"""Deployment pipeline — SRS Module 8, architecture §7.

    Pending -> Validating -> Provisioning -> Installing -> Deploying -> Health Checking -> Running
                                                   any failure -> Failed (-> Rolling Back -> Rolled Back)

Runs inside the worker (never in a web request). Every created AWS resource is recorded in resource_tracking
before the next step, and the EC2 launch uses a ClientToken, so a retried job never duplicates resources.
"""
from __future__ import annotations

import ipaddress
import shlex
import time
import traceback

import requests
from flask import current_app

from ..extensions import db
from ..models import (AppStatus, AwsConnection, Deployment, DeploymentLog, DeployStatus, Environment,
                      EnvironmentVariable, LogLevel, PackageStatus, ResourceTracking, utcnow)
from . import activity, aws, dedupe, templates
from .crypto import decrypt
from .redact import Redactor
from .remote import RemoteError, RemoteHost
from .spec import AUTO_PLATFORM_IP, DeploymentSpec

REMOTE_ROOT = "/opt/deployease"


class StageError(Exception):
    """Expected failure with a message that is safe and useful to show to the user."""


# --------------------------------------------------------------------------- logging
class DeployLogger:
    def __init__(self, deployment_id: int, redactor: Redactor):
        self.deployment_id = deployment_id
        self.redact = redactor
        self.stage: str | None = None
        self._buffer: list[DeploymentLog] = []
        self._last_flush = time.monotonic()

    def __call__(self, message: str, level: str = LogLevel.INFO, flush: bool = True) -> None:
        self._buffer.append(DeploymentLog(deployment_id=self.deployment_id, log_level=level, stage=self.stage,
                                          log_content=self.redact(str(message))[:60000], created_at=utcnow()))
        if flush or len(self._buffer) >= 50 or time.monotonic() - self._last_flush > 1.0:
            self.flush()

    def remote_line(self, text: str) -> None:
        if text.startswith("::stage::"):
            self(f"▸ {text[len('::stage::'):].strip()}", LogLevel.INFO)
        elif "[deployease] ERROR" in text:
            self(text, LogLevel.ERROR)
        else:
            self(text, LogLevel.INFO, flush=False)

    def flush(self) -> None:
        if self._buffer:
            db.session.add_all(self._buffer)
            db.session.commit()
            self._buffer = []
        self._last_flush = time.monotonic()


# --------------------------------------------------------------------------- helpers
def collect_env(application, template_meta: dict) -> tuple[dict[str, str], list[str]]:
    """Variables written to shared/.env on the server, plus the list of sensitive values to redact."""
    values = {k: str(v) for k, v in (template_meta.get("env_defaults") or {}).items()}
    secrets = []
    for row in EnvironmentVariable.query.filter_by(application_id=application.id).all():
        value = decrypt(row.encrypted_value)
        values[row.variable_name] = value
        if row.is_sensitive:
            secrets.append(value)
    if application.application_port:
        values.setdefault("PORT", str(application.application_port))
        values.setdefault("APP_PORT", str(application.application_port))
    return values, secrets


def render_env_file(values: dict[str, str]) -> str:
    lines = []
    for key in sorted(values):
        value = values[key]
        if any(ch in value for ch in ("'", "\n", "\r")):
            raise StageError(f"The value of {key} contains a single quote or a line break, which is not supported.")
        lines.append(f"{key}='{value}'")
    return "\n".join(lines) + "\n"


def http_health_check(url: str, timeout_total: int, log, http_get=requests.get, sleep=time.sleep):
    """Poll until HTTP 2xx/3xx. Returns (status_code, response_ms)."""
    deadline = time.monotonic() + timeout_total
    last = "no response"
    while True:
        started = time.monotonic()
        try:
            resp = http_get(url, timeout=5, allow_redirects=False)
            elapsed = (time.monotonic() - started) * 1000
            if resp.status_code < 400:
                log(f"Health check OK: HTTP {resp.status_code} in {elapsed:.0f} ms", LogLevel.SUCCESS)
                return resp.status_code, elapsed
            last = f"HTTP {resp.status_code}"
        except requests.RequestException as exc:
            last = type(exc).__name__
        if time.monotonic() >= deadline:
            raise StageError(f"Application did not become healthy at {url} within {timeout_total}s (last: {last}).")
        log(f"Waiting for the application to respond ({last})…", LogLevel.INFO)
        sleep(5)


def track(application, env, conn, resource_id: str, resource_type: str, region: str, tags: dict) -> None:
    db.session.add(ResourceTracking(application_id=application.id, environment_id=env.id if env else None,
                                    aws_connection_id=conn.id, resource_id=resource_id,
                                    resource_type=resource_type, region=region, tags=tags,
                                    owner_id=application.created_by))
    db.session.commit()


# --------------------------------------------------------------------------- runner
class DeploymentRunner:
    def __init__(self, deployment_id: int, *, remote_factory=RemoteHost, http_get=requests.get, sleep=time.sleep,
                 egress_ips=aws.platform_egress_ips):
        self.deployment_id = deployment_id
        self.remote_factory = remote_factory
        self.http_get = http_get
        self.sleep = sleep
        self.egress_ips = egress_ips
        self.ssh_cidrs: list[str] = []
        self._ssh_retries = 0
        self.remote: RemoteHost | None = None
        self.activated = False
        self.created_env = False
        self.spec: DeploymentSpec | None = None
        self.env: Environment | None = None
        self.deploy_script: str | None = None

    # -- state helpers
    def _stage(self, status: str) -> None:
        self.dep.deployment_status = status
        db.session.commit()
        self.log.stage = status
        self.log(f"=== {status} ===")

    def _ec2(self):
        return aws.client(self.sess, "ec2")

    def _detect_ssh_cidrs(self) -> list[str]:
        """This server's public IPs (/32 each) plus any ranges configured in DEPLOYEASE_SSH_ALLOWED_CIDRS."""
        ips = self.egress_ips()
        ips = [ips] if isinstance(ips, str) else list(ips)
        extra = set()
        for cidr in current_app.config.get("SSH_EXTRA_CIDRS", []):
            try:
                net = ipaddress.ip_network(cidr, strict=False)
            except ValueError:
                raise StageError(f"DEPLOYEASE_SSH_ALLOWED_CIDRS contains an invalid CIDR: {cidr!r}") from None
            if net.version != 4 or net.prefixlen < 16:
                raise StageError(f"DEPLOYEASE_SSH_ALLOWED_CIDRS entry {cidr!r} must be IPv4 and /16 or narrower.")
            extra.add(str(net))
        return sorted({f"{ip}/32" for ip in ips} | extra)

    def _on_ssh_retry(self, message: str) -> None:
        """While SSH is not reachable, look for newly used public IPs (multi-IP ISPs) and allow them too."""
        self.log(message, LogLevel.INFO)
        self._ssh_retries += 1
        if self._ssh_retries % 2:
            return
        try:
            new = sorted(set(self._detect_ssh_cidrs()) - set(self.ssh_cidrs))
            if new:
                aws.sync_ssh_rule(self._ec2(), self.env.security_group_id, self.ssh_cidrs + new, keep_existing=True)
                self.ssh_cidrs += new
                self.log(f"This network also uses {', '.join(new)}; allowed it for SSH.", LogLevel.WARNING)
        except aws.AwsError as exc:
            self.log(f"Could not update the SSH rule: {exc}", LogLevel.WARNING)

    def run(self) -> None:
        dep = self.dep = db.session.get(Deployment, self.deployment_id)
        if dep is None or dep.deployment_status in DeployStatus.TERMINAL:
            return
        app = self.app = dep.application
        redactor = Redactor()
        self.log = DeployLogger(dep.id, redactor)
        started = time.monotonic()
        previous_good = None
        try:
            spec = self.spec = DeploymentSpec.model_validate(dep.config.spec)
            conn = self.conn = db.session.get(AwsConnection, spec.aws.connection_id)
            self.meta = templates.load_meta(app.template.slug)
            if conn is None or (conn.user_id != app.created_by and not conn.user.is_admin):
                raise StageError("The AWS connection in this configuration is missing or not yours.")
            creds = aws.Credentials(decrypt(conn.access_key_id_enc), decrypt(conn.secret_access_key_enc))
            redactor.add(creds.access_key_id, creds.secret_access_key)
            env_values, env_secrets = collect_env(app, self.meta)
            redactor.add(*env_secrets)
            env_file = render_env_file(env_values)

            # ---------------------------------------------------------------- Validating
            self._stage(DeployStatus.VALIDATING)
            pkg = dep.package
            if pkg.status not in PackageStatus.HOLDS_DEDUPE_SLOT or not pkg.artifact_path:
                raise StageError(f"Package #{pkg.id} is not available for deployment (status: {pkg.status}).")
            dup = dedupe.find_by_content_hash(pkg.content_hash, app.created_by, exclude_id=pkg.id)
            if dup:
                raise StageError(f"Duplicate project: identical to package #{dup.id}. Deployment blocked.")
            self.sess = aws.session(creds, spec.aws.region)
            ident = aws.caller_identity(self.sess)
            self.log(f"AWS account {ident['Account']} as {ident['Arn']} in {spec.aws.region}")
            self.ssh_cidrs = self._detect_ssh_cidrs()
            self.log(f"SSH will be allowed only from this platform: {', '.join(self.ssh_cidrs)}")

            env = app.current_environment()
            if env and env.instance_id and (env.region != spec.aws.region or env.instance_type != spec.aws.instance_type
                                            or env.aws_connection_id != conn.id):
                raise StageError("This configuration changes the region, instance type or AWS connection of the "
                                 "existing environment. Destroy the environment first, then deploy again.")
            if env:
                previous_good = env.current_deployment_id

            # ---------------------------------------------------------------- Provisioning
            if env is None or not env.instance_id:
                self._stage(DeployStatus.PROVISIONING)
                env = self._provision(env, self.ssh_cidrs)
            else:
                env = self._ensure_running(env)
            self.env = env
            dep.environment_id, dep.instance_id, dep.public_ip = env.id, env.instance_id, env.public_ip
            dep.region, dep.instance_type = env.region, env.instance_type
            dep.template_version = self.meta["version"]
            db.session.commit()
            if aws.sync_ssh_rule(self._ec2(), env.security_group_id, self.ssh_cidrs):
                self.log(f"Updated the SSH rule on {env.security_group_id} to {', '.join(self.ssh_cidrs)}")

            # ---------------------------------------------------------------- Installing
            self._stage(DeployStatus.INSTALLING)
            ssh_user = aws.OS_IMAGES[spec.aws.os]["ssh_user"]
            work_dir = f"/home/{ssh_user}/.deployease"
            self.remote = self.remote_factory(env.public_ip, ssh_user, conn.pem_path, env.ssh_host_key)
            self.log(f"Connecting over SSH to {ssh_user}@{env.public_ip}…")
            self.remote.connect(current_app.config["SSH_CONNECT_TIMEOUT_SECONDS"], on_retry=self._on_ssh_retry)
            if not env.ssh_host_key and self.remote.host_key:
                env.ssh_host_key = self.remote.host_key
                db.session.commit()
            self.log("SSH connected.", LogLevel.SUCCESS)
            self.log("Waiting for cloud-init (first-boot setup) to finish…")
            self.remote.run("cloud-init status --wait >/dev/null 2>&1; echo cloud-init finished with code $?",
                            on_line=self.log.remote_line, timeout=1800)
            slug, version = self.meta["slug"], self.meta["version"]
            self.remote.run_checked(f"mkdir -p {work_dir} && chmod 700 {work_dir}", what="Preparing work dir")
            marker = f"{REMOTE_ROOT}/.bootstrap-{slug}-{version}"
            if self.remote.run(f"test -f {shlex.quote(marker)}") != 0:
                self.log(f"Installing the {self.meta['name']} stack (this takes a few minutes the first time)…")
                bootstrap_path = f"{work_dir}/bootstrap.sh"
                self.remote.put_text(templates.build_script(slug, "bootstrap", version), bootstrap_path, 0o700)
                self.remote.run_checked(f"sudo bash {bootstrap_path}", on_line=self.log.remote_line,
                                        timeout=2400, what="Server bootstrap")
            else:
                self.log("Server software already installed for this template version.", LogLevel.SUCCESS)

            # ---------------------------------------------------------------- Deploying
            self._stage(DeployStatus.DEPLOYING)
            artifact_remote = f"{work_dir}/release-{dep.id}.tar.gz"
            env_remote = f"{work_dir}/env-{dep.id}"
            deploy_remote = f"{work_dir}/deploy-{dep.id}.sh"
            self.log(f"Uploading package #{pkg.id} ({pkg.size_bytes / 1048576:.1f} MB ZIP)…")
            self.remote.put_file(pkg.artifact_path, artifact_remote)
            self._verify_checksum(artifact_remote, pkg.artifact_sha256)
            self.remote.put_text(env_file, env_remote, 0o600)
            self.remote.put_text(templates.build_script(slug, "deploy", version), deploy_remote, 0o700)
            dep_env = self._script_env("deploy", dep.id)
            dep_env.update({"DE_ARTIFACT": artifact_remote, "DE_ENV_FILE": env_remote,
                            "DE_KEEP": str(spec.options.keep_releases),
                            "DE_LOCAL_MYSQL": "1" if spec.options.install_local_mysql else "0"})
            self.deploy_script = deploy_remote
            self.activated = True
            self.remote.run_checked(self._sudo_env(dep_env, deploy_remote), on_line=self.log.remote_line,
                                    timeout=3600, what="Deployment script")
            self.log.flush()
            dep.release_path = f"{REMOTE_ROOT}/apps/{app.slug}/releases/{dep.id}"
            db.session.commit()

            # ---------------------------------------------------------------- Health Checking
            self._stage(DeployStatus.HEALTH_CHECKING)
            url = f"http://{env.public_ip}{spec.application.health_check_path}"
            http_health_check(url, current_app.config["HEALTH_CHECK_TIMEOUT_SECONDS"], self.log,
                              self.http_get, self.sleep)

            # ---------------------------------------------------------------- Running
            dep.deployment_status = DeployStatus.RUNNING
            dep.app_url = f"http://{env.public_ip}/"
            env.current_deployment_id, env.status = dep.id, "running"
            app.status = AppStatus.RUNNING
            pkg.status = PackageStatus.DEPLOYED
            self.log.stage = DeployStatus.RUNNING
            self.log(f"Deployment successful. Application URL: {dep.app_url}", LogLevel.SUCCESS)
            activity.notify(app.created_by, f"{app.app_name} deployed", f"Running at {dep.app_url}",
                            "success", f"/deployments/{dep.id}", commit=False)
            activity.record(dep.deployed_by, "deployment_success", f"Deployed {app.app_name} (#{dep.id})", app.id,
                            commit=False)
        except Exception as exc:  # noqa: BLE001 — every failure must be recorded on the deployment
            self._handle_failure(exc, previous_good)
        finally:
            dep.completed_at = utcnow()
            dep.deployment_duration = int(time.monotonic() - started)
            app.active_deployment_id = None
            self.log.flush()
            db.session.commit()
            if self.remote:
                self.remote.close()

    # -- stages
    def _provision(self, env, ssh_cidrs: list[str]):
        spec, app, conn, dep = self.spec, self.app, self.conn, self.dep
        ec2 = self._ec2()
        subnet_id = spec.aws.network.subnet_id
        if subnet_id:
            vpc_id = ec2.describe_subnets(SubnetIds=[subnet_id])["Subnets"][0]["VpcId"]
        elif spec.aws.network.vpc_id == "default":
            vpc_id = aws.default_vpc_id(ec2)
            if not vpc_id:
                raise StageError("This region has no default VPC. Choose a subnet in the configuration.")
        else:
            vpc_id = spec.aws.network.vpc_id
        tags = {"Project": aws.PROJECT_TAG_VALUE, "ManagedBy": aws.PROJECT_TAG_VALUE, "Application": app.slug,
                "Environment": spec.environment, "Owner": f"user-{app.created_by}", "DeploymentId": str(dep.id),
                **spec.aws.extra_tags}
        rules = []
        for rule in spec.aws.security_group.ingress:
            if rule.cidr == AUTO_PLATFORM_IP:
                rules += [{"port": rule.port, "cidr": c, "description": aws.SSH_RULE_DESCRIPTION} for c in ssh_cidrs]
            else:
                rules.append({"port": rule.port, "cidr": rule.cidr, "description": rule.description})
        sg_name = f"deployease-{app.slug}-{spec.environment}"
        self.log(f"Ensuring security group {sg_name} in {vpc_id}…")
        sg_id, created = aws.ensure_security_group(ec2, sg_name, vpc_id, rules, tags)
        if env is None:
            env = Environment(application_id=app.id, aws_connection_id=conn.id, name=spec.environment,
                              region=spec.aws.region, instance_type=spec.aws.instance_type, status="provisioning")
            db.session.add(env)
            self.created_env = True
        env.security_group_id = sg_id
        db.session.commit()
        self.env = env
        if created:
            track(app, env, conn, sg_id, "security-group", spec.aws.region, tags)
        self.log(f"Security group {sg_id} {'created' if created else 'reused'} "
                 f"(ports {', '.join(str(r['port']) for r in rules)}).", LogLevel.SUCCESS)

        image = aws.resolve_ami(self.sess, spec.aws.os, spec.aws.ami_id)
        self.log(f"Using AMI {image['image_id']} ({image['name']}).")
        user_data = templates.build_script(self.meta["slug"], "bootstrap", self.meta["version"])
        instance_id = aws.launch_instance(
            ec2, client_token=f"deployease-env{env.id}-dep{dep.id}", image=image,
            instance_type=spec.aws.instance_type, key_name=spec.aws.key_pair_name, subnet_id=subnet_id,
            sg_id=sg_id, storage_gb=spec.aws.storage.size_gb, volume_type=spec.aws.storage.volume_type,
            user_data=user_data, tags={**tags, "Name": f"deployease-{app.slug}-{spec.environment}"},
            associate_public_ip=spec.aws.network.associate_public_ip)
        env.instance_id = instance_id
        db.session.commit()
        track(app, env, conn, instance_id, "ec2-instance", spec.aws.region, tags)
        self.log(f"Launched {spec.aws.instance_type} instance {instance_id}; waiting until it is running…")
        info = aws.wait_for_state(ec2, instance_id, "running")
        if not info["public_ip"]:
            raise StageError("The instance has no public IP. Use a public subnet or enable 'associate public IP'.")
        env.public_ip, env.status = info["public_ip"], "running"
        db.session.commit()
        self.log(f"Instance {instance_id} is running at {env.public_ip}.", LogLevel.SUCCESS)
        return env

    def _ensure_running(self, env):
        ec2 = self._ec2()
        info = aws.describe_instance(ec2, env.instance_id)
        state = info["state"]
        if state in ("terminated", "shutting-down"):
            raise StageError(f"Instance {env.instance_id} was terminated outside DeployEase. "
                             "Destroy this environment and deploy again.")
        if state in ("stopped", "stopping"):
            self.log(f"Instance {env.instance_id} is {state}; starting it…")
            if state == "stopping":
                aws.wait_for_state(ec2, env.instance_id, "stopped")
            aws.instance_action(ec2, env.instance_id, "start")
            info = aws.wait_for_state(ec2, env.instance_id, "running")
        if info["public_ip"] != env.public_ip:
            self.log(f"Public IP changed from {env.public_ip} to {info['public_ip']}.", LogLevel.WARNING)
        env.public_ip, env.status = info["public_ip"], "running"
        db.session.commit()
        self.log(f"Reusing instance {env.instance_id} at {env.public_ip}.", LogLevel.SUCCESS)
        return env

    def _verify_checksum(self, remote_path: str, expected: str) -> None:
        out: list[str] = []
        self.remote.run(f"sha256sum {shlex.quote(remote_path)}", on_line=out.append, timeout=300)
        actual = out[0].split()[0] if out else ""
        if actual != expected:
            raise StageError("Uploaded package checksum mismatch; the transfer was corrupted.")
        self.log("Package uploaded and checksum verified.", LogLevel.SUCCESS)

    def _script_env(self, action: str, release_id: int) -> dict[str, str]:
        env = {"DE_ACTION": action, "DE_APP": self.app.slug, "DE_RELEASE": str(release_id)}
        if self.spec.application.app_port:
            env["DE_PORT"] = str(self.spec.application.app_port)
        if self.app.deployment_type == "flask":
            env["DE_ENTRY"] = self.spec.application.entry_point or "app:app"
        return env

    def _collect_diagnostics(self) -> None:
        """After a failure on the server, pull the app's service log into the deployment log."""
        try:
            self.log("Collecting diagnostics from the server…", LogLevel.WARNING)
            self.remote.run(self._sudo_env(self._script_env("diagnose", self.dep.id), self.deploy_script),
                            on_line=self.log.remote_line, timeout=120)
            self.log.flush()
        except Exception as exc:  # noqa: BLE001 — diagnostics must never hide the original error
            self.log(f"Could not collect diagnostics: {exc}", LogLevel.WARNING)

    @staticmethod
    def _sudo_env(variables: dict[str, str], script: str) -> str:
        assignments = " ".join(f"{k}={shlex.quote(v)}" for k, v in variables.items())
        return f"sudo env {assignments} bash {shlex.quote(script)}"

    # -- failure handling
    def _handle_failure(self, exc: Exception, previous_good: int | None) -> None:
        db.session.rollback()
        dep, app = self.dep, self.app
        if isinstance(exc, (StageError, aws.AwsError, RemoteError, dedupe.DuplicatePackage)):
            message = str(exc)
        else:
            message = f"Unexpected error: {type(exc).__name__}: {exc}"
            self.log(traceback.format_exc(), LogLevel.ERROR)
        self.log.stage = DeployStatus.FAILED
        self.log(message, LogLevel.ERROR)
        dep.deployment_status = DeployStatus.FAILED
        dep.error_message = self.log.redact(message)[:4000]
        db.session.commit()

        if self.activated and self.remote and isinstance(exc, StageError):
            self._collect_diagnostics()  # e.g. health check failed: show why the app is not answering

        rolled_back = False
        if self.activated and previous_good and self.spec and self.spec.options.auto_rollback and self.remote:
            rolled_back = self._rollback(previous_good)
        if rolled_back:
            app.status = AppStatus.RUNNING
        elif previous_good and not self.activated:
            app.status = AppStatus.RUNNING  # the previous release was never touched
            self.log("The previously deployed version is still running.", LogLevel.INFO)
        else:
            app.status = AppStatus.FAILED
        if self.created_env and self.env and self.spec.options.on_failure == "terminate":
            self._cleanup_new_environment()
        activity.notify(app.created_by, f"Deployment of {app.app_name} failed", dep.error_message, "error",
                        f"/deployments/{dep.id}", commit=False)
        activity.record(dep.deployed_by, "deployment_failed", f"Deployment #{dep.id} of {app.app_name} failed",
                        app.id, status="failed", commit=False)
        db.session.commit()

    def _rollback(self, previous_id: int) -> bool:
        dep, app = self.dep, self.app
        try:
            dep.deployment_status = DeployStatus.ROLLING_BACK
            self.log.stage = DeployStatus.ROLLING_BACK
            db.session.commit()
            self.log(f"Rolling back to deployment #{previous_id}…", LogLevel.WARNING)
            self.remote.run_checked(self._sudo_env(self._script_env("activate", previous_id), self.deploy_script),
                                    on_line=self.log.remote_line, timeout=900, what="Rollback")
            http_health_check(f"http://{self.env.public_ip}{self.spec.application.health_check_path}",
                              current_app.config["HEALTH_CHECK_TIMEOUT_SECONDS"], self.log, self.http_get,
                              self.sleep)
            dep.deployment_status = DeployStatus.ROLLED_BACK
            self.log(f"Rolled back to deployment #{previous_id}.", LogLevel.SUCCESS)
            activity.notify(app.created_by, f"{app.app_name} rolled back",
                            f"Deployment #{dep.id} failed; release #{previous_id} restored.", "warning",
                            f"/deployments/{dep.id}", commit=False)
            db.session.commit()
            return True
        except Exception as exc:  # noqa: BLE001
            db.session.rollback()
            dep.deployment_status = DeployStatus.FAILED
            self.log(f"Rollback failed: {exc}", LogLevel.ERROR)
            db.session.commit()
            return False

    def _cleanup_new_environment(self) -> None:
        from .operations import destroy_environment
        try:
            self.log("on_failure=terminate: removing the resources created by this deployment…", LogLevel.WARNING)
            destroy_environment(self.env.id, log=self.log)
        except Exception as exc:  # noqa: BLE001
            self.log(f"Cleanup failed; remove the resources from the Resources page: {exc}", LogLevel.ERROR)


def run_deployment(deployment_id: int) -> None:
    DeploymentRunner(deployment_id).run()
