"""End-to-end one-click deploy against mocked AWS (moto) and a fake SSH host."""
import boto3
import pytest
from moto import mock_aws

from app.extensions import db
from app.models import (AppStatus, Application, AwsConnection, Deployment, DeploymentLog, DeployStatus,
                        Environment, Job, ResourceTracking, User)
from app.services import jobs
from app.services.crypto import encrypt
from app.services.operations import destroy_environment
from app.services.packaging import sha256_file
from app.services.pipeline import DeploymentRunner
from app.services.remote import RemoteError

from .conftest import FLASK_FILES, create_application, make_zip, upload


class FakeRemote:
    """Stands in for RemoteHost: records commands, simulates uploads and the deploy script."""
    instances: list["FakeRemote"] = []
    fail_deploy = False

    def __init__(self, host, user, pem_path, expected_host_key=None):
        self.host, self.user = host, user
        self.files: dict[str, str] = {}
        self.commands: list[str] = []
        self.host_key = expected_host_key or "ssh-ed25519 AAAAfakehostkey"
        FakeRemote.instances.append(self)

    def connect(self, total_timeout=0, on_retry=None):
        pass

    def run(self, command, on_line=None, timeout=0):
        self.commands.append(command)
        emit = on_line or (lambda _: None)
        if command.startswith("sha256sum"):
            path = command.split()[1].strip("'")
            emit(f"{self.files[path]}  {path}")
        elif command.startswith("test -f"):
            return 1 if not any("bootstrap" in c for c in self.commands[:-1]) else 0
        elif "DE_ACTION=deploy" in command:
            emit("::stage::Installing requirements.txt")
            if FakeRemote.fail_deploy:
                emit("[deployease] ERROR: pip install failed")
                return 1
            emit("[deployease] Release is live")
        return 0

    def run_checked(self, command, on_line=None, timeout=0, what="Remote command"):
        if self.run(command, on_line, timeout) != 0:
            raise RemoteError(f"{what} failed with exit code 1.")

    def put_file(self, local, remote, on_progress=None):
        self.files[remote] = sha256_file(local)

    def put_text(self, content, remote, mode=0o600):
        self.files[remote] = content

    def close(self):
        pass


class OK:
    status_code = 200


def run(dep_id):
    DeploymentRunner(dep_id, remote_factory=FakeRemote, http_get=lambda *a, **k: OK(), sleep=lambda s: None,
                     egress_ips=lambda: ["198.51.100.7"]).run()


@pytest.fixture
def aws_account(tmp_path):
    with mock_aws():
        ec2 = boto3.client("ec2", region_name="us-east-1")
        key = ec2.create_key_pair(KeyName="deployease-key")
        pem = tmp_path / "deployease-key.pem"
        pem.write_text(key["KeyMaterial"])
        ami = ec2.describe_images(Owners=["amazon"])["Images"][0]["ImageId"]
        FakeRemote.instances = []
        FakeRemote.fail_deploy = False
        yield {"ec2": ec2, "pem": str(pem), "ami": ami}


@pytest.fixture
def ready_app(logged_in, aws_account):
    """A Flask app with a verified connection, an uploaded package and a saved (validated) config."""
    client = logged_in
    user = User.query.one()
    conn = AwsConnection(user_id=user.id, name="test", access_key_id_enc=encrypt("AKIAIOSFODNN7EXAMPLE"),
                         secret_access_key_enc=encrypt("wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"),
                         access_key_last4="MPLE", default_region="us-east-1", key_pair_name="deployease-key",
                         pem_path=aws_account["pem"], status="verified")
    db.session.add(conn)
    db.session.commit()
    app_id = create_application(client, "Demo API")
    client.post(f"/applications/{app_id}/env", data={"variable_name": "SECRET_KEY",
                                                     "variable_value": "super-secret-value", "is_sensitive": "y"})
    assert upload(client, app_id, make_zip(FLASK_FILES)).status_code == 201
    spec = {
        "application": {"entry_point": "app:app", "app_port": 8000, "health_check_path": "/"},
        "environment": "dev",
        "aws": {"connection_id": conn.id, "region": "us-east-1", "instance_type": "t3.micro", "os": "ubuntu-24.04",
                "ami_id": aws_account["ami"], "storage": {"size_gb": 16, "volume_type": "gp3"},
                "key_pair_name": "deployease-key",
                "network": {"vpc_id": "default", "subnet_id": None, "associate_public_ip": True},
                "security_group": {"mode": "create", "ingress": [
                    {"port": 22, "cidr": "auto-platform-ip/32"}, {"port": 80, "cidr": "0.0.0.0/0"}]}},
        "options": {"auto_rollback": True},
    }
    resp = client.post(f"/api/applications/{app_id}/config", json=spec)
    assert resp.status_code == 201, resp.json
    assert resp.json["validation_status"] in ("Passed", "Warning")
    return client, app_id, spec


def start_deploy(client, app_id, **body):
    resp = client.post(f"/api/applications/{app_id}/deployments", json=body)
    assert resp.status_code == 202, resp.json
    return resp.json["deployment_id"]


def test_config_rejects_wrong_key_pair(ready_app):
    client, app_id, spec = ready_app
    spec["aws"]["key_pair_name"] = "someone-elses-key"
    resp = client.post(f"/api/applications/{app_id}/config", json=spec)
    assert resp.status_code == 422
    assert any(c["name"] == "Key pair" and c["status"] == "fail" for c in resp.json["checks"])


def test_one_click_deploy_success(ready_app, aws_account):
    client, app_id, _ = ready_app
    dep_id = start_deploy(client, app_id)
    assert Job.query.filter_by(job_type="deploy").count() == 1
    # A second click while the first is active is refused (duplicate request prevention).
    assert client.post(f"/api/applications/{app_id}/deployments", json={}).status_code == 409

    run(dep_id)

    dep = db.session.get(Deployment, dep_id)
    app = db.session.get(Application, app_id)
    env = Environment.query.one()
    assert dep.deployment_status == DeployStatus.RUNNING, dep.error_message
    assert app.status == AppStatus.RUNNING and app.active_deployment_id is None
    assert env.instance_id and env.public_ip and env.current_deployment_id == dep.id
    assert dep.app_url == f"http://{env.public_ip}/"
    types = {r.resource_type for r in ResourceTracking.query.all()}
    assert types == {"ec2-instance", "security-group"}
    tags = {t["Key"]: t["Value"] for t in aws_account["ec2"].describe_instances(
        InstanceIds=[env.instance_id])["Reservations"][0]["Instances"][0]["Tags"]}
    assert tags["Project"] == "DeployEase" and tags["DeploymentId"] == str(dep.id)

    remote = FakeRemote.instances[-1]
    deploy_cmd = next(c for c in remote.commands if "DE_ACTION=deploy" in c)
    assert "DE_ENTRY=app:app" in deploy_cmd and "DE_PORT=8000" in deploy_cmd
    env_file = next(v for k, v in remote.files.items() if "/env-" in k)
    assert "SECRET_KEY='super-secret-value'" in env_file and "PORT='8000'" in env_file
    # Secrets never reach the deployment log.
    logs = " ".join(r.log_content for r in DeploymentLog.query.filter_by(deployment_id=dep.id))
    assert "super-secret-value" not in logs and "wJalrXUtnFEMI" not in logs
    assert "Deployment successful" in logs


def test_redeploy_reuses_instance_and_rolls_back_on_failure(ready_app):
    client, app_id, _ = ready_app
    first = start_deploy(client, app_id)
    run(first)
    instance = Environment.query.one().instance_id

    upload(client, app_id, make_zip({**FLASK_FILES, "app.py": FLASK_FILES["app.py"] + "# v2\n"}))
    FakeRemote.fail_deploy = True
    second = start_deploy(client, app_id)
    run(second)

    dep = db.session.get(Deployment, second)
    assert dep.trigger == "redeploy"
    assert dep.deployment_status == DeployStatus.ROLLED_BACK
    assert "Deployment script failed" in dep.error_message
    assert Environment.query.one().instance_id == instance  # no new instance
    assert Environment.query.one().current_deployment_id == first
    assert db.session.get(Application, app_id).status == AppStatus.RUNNING
    rollback_cmd = FakeRemote.instances[-1].commands[-1]
    assert "DE_ACTION=activate" in rollback_cmd and f"DE_RELEASE={first}" in rollback_cmd


def test_first_deploy_failure_is_recorded(ready_app):
    client, app_id, _ = ready_app
    FakeRemote.fail_deploy = True
    dep_id = start_deploy(client, app_id)
    run(dep_id)
    dep = db.session.get(Deployment, dep_id)
    assert dep.deployment_status == DeployStatus.FAILED
    assert db.session.get(Application, app_id).status == AppStatus.FAILED
    assert db.session.get(Application, app_id).active_deployment_id is None


def test_unhealthy_app_collects_server_diagnostics(ready_app):
    class Bad:
        status_code = 502

    client, app_id, _ = ready_app
    dep_id = start_deploy(client, app_id)
    DeploymentRunner(dep_id, remote_factory=FakeRemote, http_get=lambda *a, **k: Bad(), sleep=lambda s: None,
                     egress_ips=lambda: ["198.51.100.7"]).run()
    dep = db.session.get(Deployment, dep_id)
    assert dep.deployment_status == DeployStatus.FAILED
    assert "did not become healthy" in dep.error_message
    assert any("DE_ACTION=diagnose" in c for c in FakeRemote.instances[-1].commands)


def test_config_save_checks_entry_point_against_package(ready_app):
    client, app_id, spec = ready_app
    spec["application"]["entry_point"] = "app:create_app()"
    resp = client.post(f"/api/applications/{app_id}/config", json=spec)
    assert resp.status_code == 422
    check = next(c for c in resp.json["checks"] if c["name"].startswith("Gunicorn entry point"))
    assert check["status"] == "fail" and "create_app" in check["message"]


def test_deploy_blocked_for_duplicate_package(ready_app):
    """Checkpoint 3: a package that duplicates another project's package cannot be deployed."""
    client, app_id, _ = ready_app
    from app.models import SourcePackage
    pkg = SourcePackage.query.one()
    other = create_application(client, "Other")
    db.session.add(SourcePackage(application_id=other, uploaded_by=pkg.uploaded_by, original_filename="x.zip",
                                 size_bytes=1, archive_sha256="c" * 64, content_hash=pkg.content_hash,
                                 dedupe_key=None, validation_status="Passed", status="accepted"))
    pkg.dedupe_key = None
    db.session.commit()
    # Simulate the other copy holding the slot
    copy = SourcePackage.query.filter_by(application_id=other).one()
    copy.dedupe_key = pkg.content_hash
    db.session.commit()
    resp = client.post(f"/api/applications/{app_id}/deployments", json={})
    assert resp.status_code == 409 and resp.json["error"]["code"] == "DUPLICATE_PACKAGE"


def test_destroy_removes_everything(ready_app, aws_account):
    client, app_id, _ = ready_app
    run(start_deploy(client, app_id))
    env = Environment.query.one()
    destroy_environment(env.id)
    env = Environment.query.one()
    assert env.destroyed_at is not None
    assert db.session.get(Application, app_id).status == AppStatus.NOT_DEPLOYED
    state = aws_account["ec2"].describe_instances(InstanceIds=[env.instance_id])[
        "Reservations"][0]["Instances"][0]["State"]["Name"]
    assert state == "terminated"
    assert all(r.deleted_at for r in ResourceTracking.query.all())


def test_job_claim_is_exclusive(app):
    job = jobs.enqueue("deploy", {"deployment_id": 1})
    db.session.commit()
    assert jobs.claim("worker-a", 5) == [job.id]
    assert jobs.claim("worker-b", 5) == []


def test_delete_deployed_app_terminates_ec2_and_clears_history(ready_app, aws_account):
    from pathlib import Path
    from app.models import (ActivityLog, DeploymentConfig, DeploymentLog, Job, SourcePackage)
    from app.services.operations import execute_job

    client, app_id, _ = ready_app
    app_obj = db.session.get(Application, app_id)
    app_name = app_obj.app_name
    dep_id = start_deploy(client, app_id)
    run(dep_id)

    env = Environment.query.one()
    instance_id, sg_id = env.instance_id, env.security_group_id
    pkg = SourcePackage.query.one()
    artifact_dir = Path(pkg.artifact_path).parent
    assert artifact_dir.exists()
    assert Deployment.query.count() == 1
    assert DeploymentLog.query.count() > 0

    # /applications shows the Delete button for the deployed app
    list_html = client.get("/applications").get_data(as_text=True)
    assert f"/applications/{app_id}/delete" in list_html
    assert "Delete" in list_html

    # Clicking Delete queues destroy_and_delete and marks the environment destroying
    resp = client.post(f"/applications/{app_id}/delete", data={"confirm_name": app_name}, follow_redirects=False)
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/applications")
    job = Job.query.filter_by(job_type="destroy_and_delete").one()
    assert db.session.get(Environment, env.id).status == "destroying"
    assert "Deleting…" in client.get("/applications").get_data(as_text=True)

    # Worker runs the job: EC2 terminated, SG deleted, ALL history & files purged
    execute_job(job)
    state = aws_account["ec2"].describe_instances(InstanceIds=[instance_id])[
        "Reservations"][0]["Instances"][0]["State"]["Name"]
    assert state == "terminated"
    sgs = aws_account["ec2"].describe_security_groups()["SecurityGroups"]
    assert all(g["GroupId"] != sg_id for g in sgs)

    assert db.session.get(Application, app_id) is None
    assert Deployment.query.count() == 0
    assert DeploymentLog.query.count() == 0
    assert Environment.query.count() == 0
    assert ResourceTracking.query.count() == 0
    assert DeploymentConfig.query.count() == 0
    assert SourcePackage.query.count() == 0
    assert not artifact_dir.exists()
    assert ActivityLog.query.filter_by(activity_type="application_deleted").count() == 1


def test_delete_deployed_app_failure_keeps_db_records(ready_app, monkeypatch):
    from app.models import Job
    from app.services import operations

    client, app_id, _ = ready_app
    app_name = db.session.get(Application, app_id).app_name
    run(start_deploy(client, app_id))
    env_id = Environment.query.one().id

    client.post(f"/applications/{app_id}/delete", data={"confirm_name": app_name})
    job = Job.query.filter_by(job_type="destroy_and_delete").one()

    def boom(*args, **kwargs):
        raise RuntimeError("AWS API unreachable")

    monkeypatch.setattr(operations, "destroy_environment", boom)
    with pytest.raises(RuntimeError, match="AWS API unreachable"):
        operations.execute_job(job)

    assert db.session.get(Application, app_id) is not None
    assert db.session.get(Environment, env_id).status == "failed"
    assert Deployment.query.count() == 1


def test_delete_undeployed_app_purges_immediately(logged_in):
    app_id = create_application(logged_in, "Scratch App")
    resp = logged_in.post(f"/applications/{app_id}/delete", data={"confirm_name": "Scratch App"})
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/applications")
    assert db.session.get(Application, app_id) is None


def test_delete_blocked_while_deploying(ready_app):
    from app.models import Job

    client, app_id, _ = ready_app
    app_name = db.session.get(Application, app_id).app_name
    start_deploy(client, app_id)
    client.post(f"/applications/{app_id}/delete", data={"confirm_name": app_name})
    assert db.session.get(Application, app_id) is not None
    assert Job.query.filter_by(job_type="destroy_and_delete").count() == 0



def test_worker_running_old_code_is_detected(app):
    jobs.heartbeat("worker-current")
    assert jobs.stale_workers() == []
    from app.models import PlatformSetting
    row = db.session.get(PlatformSetting, jobs.HEARTBEAT_PREFIX + "worker-current")
    row.value = row.value.partition("|")[0] + "|0123456789ab"  # simulate a worker started before a code change
    db.session.commit()
    assert jobs.stale_workers() == ["worker-current"]
