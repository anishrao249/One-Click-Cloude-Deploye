import copy

import pytest
from pydantic import ValidationError

from app.services.spec import AUTO_PLATFORM_IP, DeploymentSpec

BASE = {
    "spec_version": "1.0",
    "application": {"app_id": 1, "type": "flask", "template": "flask", "template_version": "1.0.0",
                    "entry_point": "app:app", "app_port": 8000, "health_check_path": "/"},
    "environment": "dev",
    "aws": {"connection_id": 1, "region": "ap-south-1", "instance_type": "t3.micro", "os": "ubuntu-24.04",
            "storage": {"size_gb": 16, "volume_type": "gp3"}, "key_pair_name": "deployease-key",
            "network": {"vpc_id": "default", "subnet_id": None, "associate_public_ip": True},
            "security_group": {"mode": "create", "ingress": [
                {"port": 22, "cidr": AUTO_PLATFORM_IP}, {"port": 80, "cidr": "0.0.0.0/0"}]}},
    "options": {},
}


def spec(**changes):
    data = copy.deepcopy(BASE)
    for path, value in changes.items():
        node = data
        keys = path.split("__")
        for k in keys[:-1]:
            node = node[k]
        node[keys[-1]] = value
    return data


def test_valid_spec():
    s = DeploymentSpec.model_validate(BASE)
    assert s.options.auto_rollback is True and s.aws.storage.size_gb == 16


def test_ssh_open_to_world_rejected():
    rules = [{"port": 22, "cidr": AUTO_PLATFORM_IP}, {"port": 22, "cidr": "0.0.0.0/0"}, {"port": 80, "cidr": "0.0.0.0/0"}]
    with pytest.raises(ValidationError, match="SSH"):
        DeploymentSpec.model_validate(spec(aws__security_group__ingress=rules))


def test_http_required():
    with pytest.raises(ValidationError, match="Port 80"):
        DeploymentSpec.model_validate(spec(aws__security_group__ingress=[{"port": 22, "cidr": AUTO_PLATFORM_IP}]))


def test_port_required_for_flask():
    with pytest.raises(ValidationError, match="port is required"):
        DeploymentSpec.model_validate(spec(application__app_port=None))


@pytest.mark.parametrize("field,value", [("aws__region", "mars-1"), ("aws__instance_type", "t3 micro"),
                                         ("aws__storage__size_gb", 2), ("aws__extra_tags", {"Project": "x"}),
                                         ("application__health_check_path", "health"),
                                         ("aws__security_group__ingress", [{"port": 80, "cidr": "not-a-cidr"}])])
def test_invalid_values(field, value):
    with pytest.raises(ValidationError):
        DeploymentSpec.model_validate(spec(**{field: value}))


def test_unknown_fields_rejected():
    with pytest.raises(ValidationError):
        DeploymentSpec.model_validate(spec(aws__instance_profile="admin"))
