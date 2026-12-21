"""AWS provisioning against a mocked AWS account (moto) — nothing real is created."""
import hashlib

import boto3
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
from moto import mock_aws

from app.services import aws, pemkeys


@pytest.fixture
def ec2():
    with mock_aws():
        yield boto3.client("ec2", region_name="us-east-1")


def test_security_group_created_then_reused(ec2):
    vpc = aws.default_vpc_id(ec2)
    rules = [{"port": 22, "cidr": "198.51.100.7/32", "description": aws.SSH_RULE_DESCRIPTION},
             {"port": 80, "cidr": "0.0.0.0/0", "description": "HTTP"}]
    tags = {"Project": "DeployEase", "Application": "demo-1"}
    sg_id, created = aws.ensure_security_group(ec2, "deployease-demo-1-dev", vpc, rules, tags)
    assert created
    again, created_again = aws.ensure_security_group(ec2, "deployease-demo-1-dev", vpc, rules, tags)
    assert again == sg_id and not created_again
    perms = ec2.describe_security_groups(GroupIds=[sg_id])["SecurityGroups"][0]["IpPermissions"]
    assert {p["FromPort"] for p in perms} == {22, 80}


def test_foreign_security_group_is_not_hijacked(ec2):
    vpc = aws.default_vpc_id(ec2)
    ec2.create_security_group(GroupName="deployease-x-dev", Description="someone else's", VpcId=vpc)
    with pytest.raises(aws.AwsError) as err:
        aws.ensure_security_group(ec2, "deployease-x-dev", vpc, [], {"Project": "DeployEase"})
    assert err.value.code == "SG_CONFLICT"


def test_ssh_rule_follows_platform_ip(ec2):
    vpc = aws.default_vpc_id(ec2)
    sg_id, _ = aws.ensure_security_group(
        ec2, "deployease-ip-dev", vpc,
        [{"port": 22, "cidr": "198.51.100.7/32", "description": aws.SSH_RULE_DESCRIPTION}], {"Project": "DeployEase"})
    assert aws.sync_ssh_rule(ec2, sg_id, "203.0.113.9/32") is True
    ranges = [r["CidrIp"] for p in ec2.describe_security_groups(GroupIds=[sg_id])["SecurityGroups"][0]["IpPermissions"]
              if p["FromPort"] == 22 for r in p["IpRanges"]]
    assert ranges == ["203.0.113.9/32"]
    assert aws.sync_ssh_rule(ec2, sg_id, "203.0.113.9/32") is False


def test_ssh_rule_allows_every_ip_of_a_multi_ip_network(ec2):
    vpc = aws.default_vpc_id(ec2)
    sg_id, _ = aws.ensure_security_group(
        ec2, "deployease-multi-dev", vpc,
        [{"port": 22, "cidr": "36.255.84.94/32", "description": aws.SSH_RULE_DESCRIPTION}], {"Project": "DeployEase"})

    def ssh_cidrs():
        perms = ec2.describe_security_groups(GroupIds=[sg_id])["SecurityGroups"][0]["IpPermissions"]
        return sorted(r["CidrIp"] for p in perms if p["FromPort"] == 22 for r in p["IpRanges"])

    assert aws.sync_ssh_rule(ec2, sg_id, ["36.255.84.94/32", "103.171.121.38/32"])
    assert ssh_cidrs() == ["103.171.121.38/32", "36.255.84.94/32"]
    # keep_existing only adds
    aws.sync_ssh_rule(ec2, sg_id, ["198.51.100.1/32"], keep_existing=True)
    assert len(ssh_cidrs()) == 3
    # a normal sync removes IPs the platform no longer uses
    aws.sync_ssh_rule(ec2, sg_id, ["198.51.100.1/32"])
    assert ssh_cidrs() == ["198.51.100.1/32"]


def test_launch_tagged_instance_and_terminate(ec2):
    ami = ec2.describe_images(Owners=["amazon"])["Images"][0]["ImageId"]
    sess = boto3.session.Session(region_name="us-east-1")
    image = aws.resolve_ami(sess, "ubuntu-24.04", ami)
    ec2.create_key_pair(KeyName="k")
    vpc = aws.default_vpc_id(ec2)
    sg_id, _ = aws.ensure_security_group(ec2, "deployease-l-dev", vpc, [], {"Project": "DeployEase"})
    iid = aws.launch_instance(ec2, client_token="t1", image=image, instance_type="t3.micro", key_name="k",
                              subnet_id=None, sg_id=sg_id, storage_gb=16, volume_type="gp3",
                              user_data="#!/bin/bash\necho hi", tags={"Project": "DeployEase", "Name": "x"})
    info = aws.wait_for_state(ec2, iid, "running", timeout=30)
    assert info["state"] == "running"
    tags = {t["Key"]: t["Value"] for t in
            ec2.describe_instances(InstanceIds=[iid])["Reservations"][0]["Instances"][0]["Tags"]}
    assert tags["Project"] == "DeployEase"
    aws.instance_action(ec2, iid, "terminate")
    assert aws.wait_for_state(ec2, iid, "terminated", timeout=30)["state"] == "terminated"
    assert aws.delete_security_group(ec2, sg_id)


def test_user_data_limit(ec2):
    with pytest.raises(aws.AwsError) as err:
        aws.launch_instance(ec2, client_token="t", image={"image_id": "ami-12345678", "root_device_name": "/dev/sda1"},
                            instance_type="t3.micro", key_name="k", subnet_id=None, sg_id="sg-1", storage_gb=8,
                            volume_type="gp3", user_data="x" * 20000, tags={})
    assert err.value.code == "USER_DATA_TOO_LARGE"


def test_dry_run_detects_allowed_call(ec2):
    ok, _ = aws.dry_run(ec2.describe_instances)
    assert ok


# --------------------------------------------------------------------------- PEM fingerprints
def _write(tmp_path, key, fmt=serialization.PrivateFormat.TraditionalOpenSSL):
    path = tmp_path / "key.pem"
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, fmt, serialization.NoEncryption()))
    return str(path)


def test_rsa_pem_matches_aws_created_and_imported_fingerprints(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    loaded = pemkeys.load_private_key(_write(tmp_path, key))
    der_private = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption())
    created = ":".join(f"{b:02x}" for b in hashlib.sha1(der_private).digest())
    der_public = key.public_key().public_bytes(serialization.Encoding.DER,
                                               serialization.PublicFormat.SubjectPublicKeyInfo)
    imported = ":".join(f"{b:02x}" for b in hashlib.md5(der_public).digest())
    assert pemkeys.matches_aws_fingerprint(loaded, created)
    assert pemkeys.matches_aws_fingerprint(loaded, imported)
    assert not pemkeys.matches_aws_fingerprint(loaded, "00:11:22")


def test_ed25519_pem(tmp_path):
    key = ed25519.Ed25519PrivateKey.generate()
    loaded = pemkeys.load_private_key(_write(tmp_path, key, serialization.PrivateFormat.OpenSSH))
    (fp,) = pemkeys.aws_fingerprints(loaded)
    assert pemkeys.matches_aws_fingerprint(loaded, fp + "=")


def test_pem_errors(tmp_path):
    with pytest.raises(pemkeys.PemError):
        pemkeys.load_private_key(str(tmp_path / "missing.pem"))
    bad = tmp_path / "bad.pem"
    bad.write_text("not a key")
    with pytest.raises(pemkeys.PemError):
        pemkeys.load_private_key(str(bad))
    with pytest.raises(pemkeys.PemError):
        pemkeys.load_private_key("relative/key.pem")
