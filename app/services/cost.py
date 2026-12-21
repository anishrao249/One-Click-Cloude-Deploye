"""Estimated EC2 & EBS cost calculation from stored environment and deployment configuration data.

Uses the approximate us-east-1 Linux on-demand rates already shown in the EC2 configuration selector
(aws.INSTANCE_TYPE_HINTS) plus standard gp3/gp2 EBS rates. These are transparent estimates, not AWS billing.
"""
from __future__ import annotations

from ..extensions import db
from ..models import Deployment, utcnow
from .aws import INSTANCE_TYPE_HINTS

HOURS_PER_MONTH = 730
EBS_MONTHLY_PER_GIB = {
    "gp3": 0.08,
    "gp2": 0.10,
}


def _storage_for(env) -> tuple[int, str]:
    """Read (size_gb, volume_type) from the environment's current deployment config, or latest app config."""
    cfg = None
    if env.current_deployment_id:
        dep = db.session.get(Deployment, env.current_deployment_id)
        if dep is not None:
            cfg = dep.config
    if cfg is None and env.application is not None:
        cfg = env.application.latest_config()
    if cfg and isinstance(cfg.spec, dict):
        storage = (cfg.spec.get("aws") or {}).get("storage") or {}
        try:
            size_gb = max(0, int(storage.get("size_gb") or 16))
        except (TypeError, ValueError):
            size_gb = 16
        volume_type = str(storage.get("volume_type") or "gp3").lower()
        if volume_type not in EBS_MONTHLY_PER_GIB:
            volume_type = "gp3"
        return size_gb, volume_type
    return 16, "gp3"


def estimate_environment(env, now=None) -> dict:
    now = now or utcnow()
    instance_type = env.instance_type or "unknown"
    hint = INSTANCE_TYPE_HINTS.get(instance_type)
    vcpu, memory_gib, base_hourly = hint if hint else (None, None, None)
    size_gb, volume_type = _storage_for(env)
    storage_monthly = size_gb * EBS_MONTHLY_PER_GIB[volume_type]
    storage_hourly = storage_monthly / HOURS_PER_MONTH

    is_running = env.status == "running" and bool(env.instance_id)
    compute_hourly = (base_hourly or 0.0) if is_running else 0.0
    compute_monthly = compute_hourly * HOURS_PER_MONTH
    total_hourly = compute_hourly + storage_hourly
    total_monthly = compute_monthly + storage_monthly

    uptime_hours = max(0.0, (now - env.created_at).total_seconds() / 3600.0) if env.created_at else 0.0
    accrued = total_hourly * uptime_hours if is_running else storage_hourly * uptime_hours

    return {
        "environment_id": env.id,
        "app_id": env.application_id,
        "app_name": env.application.app_name if env.application else f"App #{env.application_id}",
        "env_name": env.name,
        "instance_id": env.instance_id or "—",
        "instance_type": instance_type,
        "region": env.region,
        "status": env.status,
        "is_running": is_running,
        "vcpu": vcpu,
        "memory_gib": memory_gib,
        "storage_gb": size_gb,
        "volume_type": volume_type,
        "priced": base_hourly is not None,
        "unit_hourly_usd": base_hourly,
        "compute_hourly_usd": compute_hourly,
        "compute_monthly_usd": compute_monthly,
        "storage_hourly_usd": storage_hourly,
        "storage_monthly_usd": storage_monthly,
        "total_hourly_usd": total_hourly,
        "total_monthly_usd": total_monthly,
        "uptime_hours": uptime_hours,
        "accrued_usd": accrued,
    }


def summarize_environments(envs, now=None) -> dict:
    now = now or utcnow()
    items = [estimate_environment(e, now=now) for e in envs if e.destroyed_at is None and (e.instance_id or e.status == "running")]
    compute_hourly = sum(i["compute_hourly_usd"] for i in items)
    compute_monthly = sum(i["compute_monthly_usd"] for i in items)
    storage_hourly = sum(i["storage_hourly_usd"] for i in items)
    storage_monthly = sum(i["storage_monthly_usd"] for i in items)
    hourly_total = compute_hourly + storage_hourly
    monthly_total = compute_monthly + storage_monthly
    accrued_total = sum(i["accrued_usd"] for i in items)
    return {
        "items": items,
        "hourly_usd": hourly_total,
        "daily_usd": hourly_total * 24.0,
        "monthly_usd": monthly_total,
        "compute_hourly_usd": compute_hourly,
        "compute_monthly_usd": compute_monthly,
        "storage_hourly_usd": storage_hourly,
        "storage_monthly_usd": storage_monthly,
        "accrued_usd": accrued_total,
        "running_count": sum(1 for i in items if i["is_running"]),
        "stopped_count": sum(1 for i in items if not i["is_running"]),
        "unpriced_count": sum(1 for i in items if not i["priced"]),
    }
