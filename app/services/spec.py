"""The deployment configuration JSON spec (architecture §6). Built by the browser, validated here."""
from __future__ import annotations

import ipaddress
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

AUTO_PLATFORM_IP = "auto-platform-ip/32"
RESERVED_TAGS = {"Project", "ManagedBy", "Application", "Environment", "Owner", "DeploymentId", "Name"}
ENV_VAR_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IngressRule(_Strict):
    port: int = Field(ge=1, le=65535)
    cidr: str
    description: str = Field(default="", max_length=200)

    @field_validator("cidr")
    @classmethod
    def _cidr(cls, v: str) -> str:
        v = v.strip()
        if v == AUTO_PLATFORM_IP:
            return v
        try:
            net = ipaddress.ip_network(v, strict=False)
        except ValueError as exc:
            raise ValueError(f"'{v}' is not a valid CIDR (e.g. 203.0.113.10/32)") from exc
        if net.version != 4:
            raise ValueError("Only IPv4 CIDRs are supported")
        return str(net)


class SecurityGroupSpec(_Strict):
    mode: Literal["create"] = "create"
    ingress: list[IngressRule] = Field(min_length=1, max_length=20)


class NetworkSpec(_Strict):
    vpc_id: str = "default"
    subnet_id: str | None = Field(default=None, pattern=r"^subnet-[0-9a-f]{8,17}$")
    associate_public_ip: bool = True


class StorageSpec(_Strict):
    size_gb: int = Field(default=16, ge=8, le=100)
    volume_type: Literal["gp3", "gp2"] = "gp3"


class AwsSpec(_Strict):
    connection_id: int
    region: str = Field(pattern=r"^[a-z]{2}(-gov)?-[a-z]+-\d$")
    instance_type: str = Field(pattern=r"^[a-z0-9]+\.[a-z0-9]+$")
    os: Literal["ubuntu-24.04"] = "ubuntu-24.04"
    ami_id: str | None = Field(default=None, pattern=r"^ami-[0-9a-f]{8,17}$")
    storage: StorageSpec = StorageSpec()
    key_pair_name: str = Field(min_length=1, max_length=255)
    network: NetworkSpec = NetworkSpec()
    security_group: SecurityGroupSpec
    extra_tags: dict[str, str] = Field(default_factory=dict, max_length=10)

    @field_validator("extra_tags")
    @classmethod
    def _tags(cls, v: dict[str, str]) -> dict[str, str]:
        for key, value in v.items():
            if key in RESERVED_TAGS or key.lower().startswith("aws:"):
                raise ValueError(f"Tag '{key}' is reserved")
            if not (0 < len(key) <= 128) or len(value) > 256:
                raise ValueError("Tag keys must be 1–128 chars and values ≤ 256 chars")
        return v


class ApplicationSpec(_Strict):
    app_id: int
    package_id: int | None = None
    type: Literal["php", "laravel", "flask", "nodejs", "wordpress"]
    template: str
    template_version: str
    entry_point: str | None = Field(default=None, max_length=255)
    app_port: int | None = Field(default=None, ge=1024, le=65535)
    health_check_path: str = Field(default="/", max_length=255, pattern=r"^/[A-Za-z0-9._~/?=&%-]*$")


class OptionsSpec(_Strict):
    on_failure: Literal["keep_instance", "terminate"] = "keep_instance"
    auto_rollback: bool = True
    keep_releases: int = Field(default=5, ge=1, le=20)
    install_local_mysql: bool = False


class DeploymentSpec(_Strict):
    spec_version: Literal["1.0"] = "1.0"
    application: ApplicationSpec
    environment: Literal["dev", "staging", "prod"] = "dev"
    aws: AwsSpec
    env_var_refs: list[str] = Field(default_factory=list, max_length=200)
    options: OptionsSpec = OptionsSpec()

    @field_validator("env_var_refs")
    @classmethod
    def _env_names(cls, v: list[str]) -> list[str]:
        for name in v:
            if not ENV_VAR_NAME.match(name):
                raise ValueError(f"Invalid environment variable name '{name}'")
        return v

    @model_validator(mode="after")
    def _rules(self) -> "DeploymentSpec":
        rules = self.aws.security_group.ingress
        ports = {r.port for r in rules}
        if 80 not in ports:
            raise ValueError("Port 80 (HTTP) must be open so the application can be reached")
        ssh = [r for r in rules if r.port == 22]
        if not any(r.cidr == AUTO_PLATFORM_IP for r in ssh):
            raise ValueError(f"Port 22 must be open to '{AUTO_PLATFORM_IP}' so DeployEase can deploy over SSH")
        if any(r.cidr == "0.0.0.0/0" for r in ssh):
            raise ValueError("SSH (22) must not be open to the whole internet (SRS §5.2)")
        app = self.application
        if app.type in ("flask", "nodejs") and not app.app_port:
            raise ValueError("An application port is required for Flask and Node.js apps")
        return self
