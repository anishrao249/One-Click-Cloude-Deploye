"""Unit and dashboard integration tests for EC2 & EBS cost estimation."""
from datetime import datetime, timedelta

import pytest

from app.extensions import db
from app.models import (Application, AwsConnection, DeploymentConfig, Environment, User, utcnow)
from app.services import cost
from app.services.crypto import encrypt

from .conftest import create_application, login, logout, register


def _seed_env(client, name="Demo", instance_type="t3.micro", status="running",
              size_gb=16, volume_type="gp3", hours_ago=10, destroyed=False):
    user = User.query.order_by(User.id.desc()).first()
    conn = AwsConnection.query.filter_by(user_id=user.id).first()
    if conn is None:
        conn = AwsConnection(user_id=user.id, name="c", access_key_id_enc=encrypt("AKIAIOSFODNN7EXAMPLE"),
                             secret_access_key_enc=encrypt("x" * 40), access_key_last4="MPLE",
                             default_region="ap-south-1", key_pair_name="k", pem_path="C:/k.pem")
        db.session.add(conn)
        db.session.commit()
    app_id = create_application(client, name)
    cfg = DeploymentConfig(
        application_id=app_id, version=1, validation_status="Passed", created_by=user.id,
        spec={"aws": {"instance_type": instance_type, "storage": {"size_gb": size_gb, "volume_type": volume_type}}},
    )
    db.session.add(cfg)
    now = datetime(2026, 12, 21, 12, 0, 0)
    env = Environment(
        application_id=app_id, aws_connection_id=conn.id, name="dev", region="ap-south-1",
        instance_id=f"i-{app_id:012d}", instance_type=instance_type, status=status,
        created_at=now - timedelta(hours=hours_ago), destroyed_at=now if destroyed else None,
    )
    db.session.add(env)
    db.session.commit()
    return env, now


def test_running_instance_compute_and_ebs_cost(logged_in):
    env, now = _seed_env(logged_in, "API", "t3.micro", "running", size_gb=16, volume_type="gp3", hours_ago=10)
    summary = cost.summarize_environments([env], now=now)
    # t3.micro = $0.0104/h * 730 = $7.592/mo; 16 GiB gp3 = $1.28/mo
    assert summary["running_count"] == 1
    assert summary["stopped_count"] == 0
    assert summary["compute_monthly_usd"] == pytest.approx(0.0104 * 730, rel=1e-6)
    assert summary["storage_monthly_usd"] == pytest.approx(16 * 0.08, rel=1e-6)
    assert summary["monthly_usd"] == pytest.approx(0.0104 * 730 + 1.28, rel=1e-6)
    assert summary["daily_usd"] == pytest.approx(summary["hourly_usd"] * 24, rel=1e-6)
    assert summary["accrued_usd"] == pytest.approx(summary["hourly_usd"] * 10, rel=1e-6)


def test_stopped_instance_charges_ebs_only(logged_in):
    env, now = _seed_env(logged_in, "Idle", "t3.small", "stopped", size_gb=20, volume_type="gp2", hours_ago=5)
    summary = cost.summarize_environments([env], now=now)
    assert summary["running_count"] == 0
    assert summary["stopped_count"] == 1
    assert summary["compute_hourly_usd"] == 0.0
    assert summary["storage_monthly_usd"] == pytest.approx(20 * 0.10, rel=1e-6)
    assert summary["monthly_usd"] == pytest.approx(2.00, rel=1e-6)


def test_destroyed_and_unpriced_instances(logged_in):
    destroyed_env, now = _seed_env(logged_in, "Gone", "t3.micro", "destroyed", destroyed=True)
    unknown_env, _ = _seed_env(logged_in, "Custom", "r7i.4xlarge", "running", size_gb=10, volume_type="gp3")
    summary = cost.summarize_environments([destroyed_env, unknown_env], now=now)
    assert len(summary["items"]) == 1
    assert summary["unpriced_count"] == 1
    assert summary["monthly_usd"] == pytest.approx(10 * 0.08, rel=1e-6)


def test_dashboard_renders_cost_and_scopes_users(client):
    register(client, "admin@example.com", "Admin")
    login(client, "admin@example.com")
    _seed_env(client, "Admin API", "t3.micro", "running", size_gb=16, volume_type="gp3")
    html = client.get("/").get_data(as_text=True)
    assert "Est. monthly cost" in html
    assert "$8.87/mo" in html
    assert "Estimated EC2 Cost Breakdown" in html
    assert "Admin API" in html

    # Another developer only sees their own cost ($0.00/mo)
    logout(client)
    register(client, "dev@example.com", "Dev")
    login(client, "dev@example.com")
    dev_html = client.get("/").get_data(as_text=True)
    assert "$0.00/mo" in dev_html
    assert "Admin API" not in dev_html
