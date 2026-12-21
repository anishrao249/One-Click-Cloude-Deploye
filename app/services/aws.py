"""AWS operations through Boto3 (SRS Module 7; architecture §6.2, §11).

Flask-free: callers pass decrypted credentials. Credentials are only ever held in memory.
"""
from __future__ import annotations

import ipaddress
import time
from dataclasses import dataclass

import boto3
import requests
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError

from . import pemkeys

PROJECT_TAG_VALUE = "DeployEase"
BOTO_CONFIG = BotoConfig(retries={"max_attempts": 8, "mode": "adaptive"}, connect_timeout=10, read_timeout=60)

OS_IMAGES = {
    "ubuntu-24.04": {
        "label": "Ubuntu Server 24.04 LTS (x86_64)",
        "ssm_parameter": "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id",
        "ssh_user": "ubuntu",
    },
}

# Approximate us-east-1 Linux on-demand USD/hour, shown as a hint only (SRS Module 15: estimates, not billing).
INSTANCE_TYPE_HINTS = {
    "t2.micro": (1, 1, 0.0116), "t2.small": (1, 2, 0.023), "t2.medium": (2, 4, 0.0464),
    "t3.micro": (2, 1, 0.0104), "t3.small": (2, 2, 0.0208), "t3.medium": (2, 4, 0.0416), "t3.large": (2, 8, 0.0832),
    "t3a.micro": (2, 1, 0.0094), "t3a.small": (2, 2, 0.0188), "t3a.medium": (2, 4, 0.0376),
    "m5.large": (2, 8, 0.096), "c5.large": (2, 4, 0.085),
}


class AwsError(Exception):
    def __init__(self, message: str, code: str = "AWS_ERROR"):
        super().__init__(message)
        self.code = code


@dataclass
class Credentials:
    access_key_id: str
    secret_access_key: str


def explain(exc: Exception) -> AwsError:
    """Turn a Boto3 exception into a short, user-facing error."""
    if isinstance(exc, ClientError):
        err = exc.response.get("Error", {})
        code = err.get("Code", "ClientError")
        msg = err.get("Message", str(exc))
        if code in ("UnauthorizedOperation", "AccessDenied", "AccessDeniedException"):
            return AwsError(f"Permission denied by IAM: {msg.split('Encoded authorization')[0].strip()}", code)
        if code in ("AuthFailure", "InvalidClientTokenId", "SignatureDoesNotMatch"):
            return AwsError("AWS rejected the access key / secret key. Check them in AWS Connections.", code)
        return AwsError(f"{code}: {msg}", code)
    if isinstance(exc, BotoCoreError):
        return AwsError(f"Could not reach AWS: {exc}", "NETWORK")
    return AwsError(str(exc))


def session(creds: Credentials, region: str) -> boto3.session.Session:
    return boto3.session.Session(aws_access_key_id=creds.access_key_id,
                                 aws_secret_access_key=creds.secret_access_key, region_name=region)


def client(sess, service: str):
    return sess.client(service, config=BOTO_CONFIG)


def dry_run(fn, **kwargs) -> tuple[bool, str]:
    """Run an EC2 call with DryRun=True. DryRunOperation means it would have succeeded."""
    try:
        fn(DryRun=True, **kwargs)
        return True, "Allowed."
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code == "DryRunOperation":
            return True, "Allowed."
        return False, str(explain(exc))
    except BotoCoreError as exc:
        return False, str(explain(exc))


EGRESS_IP_SERVICES = ("https://checkip.amazonaws.com", "https://api.ipify.org", "https://icanhazip.com",
                      "https://ifconfig.me/ip")


def platform_egress_ips(rounds: int = 2) -> list[str]:
    """All public IPv4 addresses this server reaches the internet from (architecture §11.4).

    Many ISPs (and office networks) spread connections over several public IPs, so a single lookup is not
    enough: SSH may leave from a different address than the one detected. We ask several services, twice.
    """
    found: set[str] = set()
    for _ in range(rounds):
        for url in EGRESS_IP_SERVICES:
            try:
                ip = ipaddress.ip_address(requests.get(url, timeout=5).text.strip())
                if ip.version == 4:
                    found.add(str(ip))
            except (requests.RequestException, ValueError):
                continue
    if not found:
        raise AwsError("Could not detect this server's public IP address (needed for the SSH rule).",
                       "EGRESS_IP")
    return sorted(found)


def platform_egress_ip() -> str:
    return platform_egress_ips(rounds=1)[0]


# --------------------------------------------------------------------------- discovery
def caller_identity(sess) -> dict:
    try:
        return client(sess, "sts").get_caller_identity()
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc


def list_regions(sess) -> list[str]:
    try:
        regions = client(sess, "ec2").describe_regions(AllRegions=False)["Regions"]
        return sorted(r["RegionName"] for r in regions)
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc


def list_instance_types(sess) -> list[dict]:
    ec2 = client(sess, "ec2")
    try:
        offered = set()
        pages = ec2.get_paginator("describe_instance_type_offerings").paginate(
            LocationType="region", Filters=[{"Name": "instance-type", "Values": list(INSTANCE_TYPE_HINTS)}])
        for page in pages:
            offered.update(o["InstanceType"] for o in page["InstanceTypeOfferings"])
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc
    return [{"name": t, "vcpu": v, "memory_gib": m, "approx_hourly_usd": p}
            for t, (v, m, p) in INSTANCE_TYPE_HINTS.items() if t in offered]


def list_key_pairs(sess) -> list[str]:
    try:
        return sorted(k["KeyName"] for k in client(sess, "ec2").describe_key_pairs()["KeyPairs"])
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc


def default_vpc_id(ec2) -> str | None:
    vpcs = ec2.describe_vpcs(Filters=[{"Name": "is-default", "Values": ["true"]}])["Vpcs"]
    return vpcs[0]["VpcId"] if vpcs else None


def list_subnets(sess, vpc_id: str | None = None) -> list[dict]:
    ec2 = client(sess, "ec2")
    try:
        vpc_id = vpc_id or default_vpc_id(ec2)
        if not vpc_id:
            return []
        subnets = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc_id]}])["Subnets"]
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc
    return sorted(({"id": s["SubnetId"], "az": s["AvailabilityZone"], "cidr": s["CidrBlock"],
                    "public": s.get("MapPublicIpOnLaunch", False), "vpc_id": s["VpcId"]} for s in subnets),
                  key=lambda s: s["az"])


def resolve_ami(sess, os_key: str, ami_id: str | None = None) -> dict:
    ec2 = client(sess, "ec2")
    try:
        if not ami_id:
            param = OS_IMAGES[os_key]["ssm_parameter"]
            ami_id = client(sess, "ssm").get_parameter(Name=param)["Parameter"]["Value"]
        images = ec2.describe_images(ImageIds=[ami_id])["Images"]
    except KeyError as exc:
        raise AwsError(f"Unsupported operating system {os_key!r}.", "BAD_OS") from exc
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc
    if not images:
        raise AwsError(f"AMI {ami_id} was not found in this region.", "AMI_NOT_FOUND")
    img = images[0]
    return {"image_id": ami_id, "root_device_name": img.get("RootDeviceName", "/dev/sda1"),
            "name": img.get("Name", ami_id)}


# --------------------------------------------------------------------------- connection verification
def verify_connection(creds: Credentials, region: str, key_pair_name: str, pem_path: str) -> dict:
    """Checklist shown on the AWS Connection page (SRS Module 6: connectivity, region, IAM permission checks)."""
    checks: list[dict] = []
    result = {"status": "failed", "account_id": None, "iam_arn": None, "checks": checks}

    def add(name, ok, message, level=None):
        checks.append({"name": name, "status": level or ("pass" if ok else "fail"), "message": message})
        return ok

    sess = session(creds, region)
    try:
        ident = caller_identity(sess)
        result["account_id"], result["iam_arn"] = ident["Account"], ident["Arn"]
        add("Credentials (STS)", True, f"Authenticated as {ident['Arn']}")
        if ident["Arn"].endswith(":root"):
            add("Not root", False, "These are root account keys. Create a dedicated IAM user instead.", "warn")
    except AwsError as exc:
        add("Credentials (STS)", False, str(exc))
        return result

    ec2 = client(sess, "ec2")
    try:
        regions = list_regions(sess)
        add("Region", region in regions, f"{region} is enabled." if region in regions
            else f"{region} is not enabled for this account.")
    except AwsError as exc:
        add("Region", False, str(exc))

    aws_fp = None
    try:
        kp = ec2.describe_key_pairs(KeyNames=[key_pair_name])["KeyPairs"][0]
        aws_fp = kp.get("KeyFingerprint")
        add("Key pair", True, f"Key pair '{key_pair_name}' exists in {region}.")
    except (ClientError, BotoCoreError) as exc:
        add("Key pair", False, f"Key pair '{key_pair_name}' not found in {region}: {explain(exc)}")

    try:
        key = pemkeys.load_private_key(pem_path)
        add("PEM file", True, "Private key loaded.")
        if aws_fp:
            ok = pemkeys.matches_aws_fingerprint(key, aws_fp)
            add("PEM matches key pair", ok, "Fingerprint matches." if ok
                else "This .pem file does not belong to the selected key pair.")
    except pemkeys.PemError as exc:
        add("PEM file", False, str(exc))

    image = None
    try:
        image = resolve_ami(sess, "ubuntu-24.04")
        add("Resolve AMI (SSM)", True, f"Ubuntu 24.04 AMI: {image['image_id']}")
    except AwsError as exc:
        add("Resolve AMI (SSM)", False, str(exc))

    ok, msg = dry_run(ec2.describe_instances)
    add("ec2:DescribeInstances", ok, msg)

    tags = [{"Key": "Project", "Value": PROJECT_TAG_VALUE}, {"Key": "ManagedBy", "Value": PROJECT_TAG_VALUE}]
    if image:
        ok, msg = dry_run(ec2.run_instances, ImageId=image["image_id"], InstanceType="t3.micro",
                          KeyName=key_pair_name, MinCount=1, MaxCount=1,
                          TagSpecifications=[{"ResourceType": "instance", "Tags": tags},
                                             {"ResourceType": "volume", "Tags": tags}])
        add("ec2:RunInstances", ok, msg)
    vpc_id = None
    try:
        vpc_id = default_vpc_id(ec2)
    except (ClientError, BotoCoreError):
        pass
    if vpc_id:
        ok, msg = dry_run(ec2.create_security_group, GroupName="deployease-permission-check",
                          Description="DeployEase dry run", VpcId=vpc_id,
                          TagSpecifications=[{"ResourceType": "security-group", "Tags": tags}])
        add("ec2:CreateSecurityGroup", ok, msg)
    else:
        add("Default VPC", False, "No default VPC in this region; choose a subnet in the deployment config.", "warn")

    try:
        ips = platform_egress_ips()
        note = " (your network uses several public IPs; all of them will be allowed)" if len(ips) > 1 else ""
        add("Platform public IP", True, f"SSH will be allowed only from {', '.join(ips)}{note}.")
    except AwsError as exc:
        add("Platform public IP", False, str(exc), "warn")

    result["status"] = "failed" if any(c["status"] == "fail" for c in checks) else "verified"
    return result


# --------------------------------------------------------------------------- provisioning
def tag_list(tags: dict) -> list[dict]:
    return [{"Key": k, "Value": str(v)[:255]} for k, v in tags.items()]


def ensure_security_group(ec2, name: str, vpc_id: str, rules: list[dict], tags: dict) -> tuple[str, bool]:
    """Create (or reuse our own) security group. Returns (group_id, created)."""
    try:
        existing = ec2.describe_security_groups(Filters=[{"Name": "group-name", "Values": [name]},
                                                         {"Name": "vpc-id", "Values": [vpc_id]}])["SecurityGroups"]
        if existing:
            sg = existing[0]
            sg_tags = {t["Key"]: t["Value"] for t in sg.get("Tags", [])}
            if sg_tags.get("Project") != PROJECT_TAG_VALUE:
                raise AwsError(f"Security group '{name}' exists but was not created by DeployEase.", "SG_CONFLICT")
            _authorize(ec2, sg["GroupId"], rules)
            return sg["GroupId"], False
        sg_id = ec2.create_security_group(
            GroupName=name, Description="Managed by DeployEase", VpcId=vpc_id,
            TagSpecifications=[{"ResourceType": "security-group", "Tags": tag_list(tags)}])["GroupId"]
        _authorize(ec2, sg_id, rules)
        return sg_id, True
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc


def _authorize(ec2, sg_id: str, rules: list[dict]) -> None:
    for rule in rules:
        try:
            ec2.authorize_security_group_ingress(GroupId=sg_id, IpPermissions=[{
                "IpProtocol": "tcp", "FromPort": rule["port"], "ToPort": rule["port"],
                "IpRanges": [{"CidrIp": rule["cidr"], "Description": rule.get("description", "")[:255]}]}])
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "InvalidPermission.Duplicate":
                raise


SSH_RULE_DESCRIPTION = "DeployEase platform SSH"


def sync_ssh_rule(ec2, sg_id: str, cidrs: str | list[str], keep_existing: bool = False) -> bool:
    """Open port 22 to exactly the platform's current CIDRs (rules DeployEase manages; others are untouched).

    keep_existing=True only adds (used while retrying SSH, when a newly seen IP must not remove a working one).
    Returns True if a change was made.
    """
    wanted = {cidrs} if isinstance(cidrs, str) else set(cidrs)
    try:
        sg = ec2.describe_security_groups(GroupIds=[sg_id])["SecurityGroups"][0]
        present, stale = set(), []
        for perm in sg.get("IpPermissions", []):
            if perm.get("FromPort") != 22:
                continue
            for rng in perm.get("IpRanges", []):
                if rng.get("CidrIp") in wanted:
                    present.add(rng["CidrIp"])
                elif rng.get("Description") == SSH_RULE_DESCRIPTION and not keep_existing:
                    stale.append(rng["CidrIp"])
        for old in stale:
            ec2.revoke_security_group_ingress(GroupId=sg_id, IpPermissions=[{
                "IpProtocol": "tcp", "FromPort": 22, "ToPort": 22, "IpRanges": [{"CidrIp": old}]}])
        missing = sorted(wanted - present)
        if missing:
            _authorize(ec2, sg_id, [{"port": 22, "cidr": c, "description": SSH_RULE_DESCRIPTION} for c in missing])
        return bool(stale or missing)
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc


def launch_instance(ec2, *, client_token: str, image: dict, instance_type: str, key_name: str, subnet_id: str | None,
                    sg_id: str, storage_gb: int, volume_type: str, user_data: str, tags: dict,
                    associate_public_ip: bool = True) -> str:
    if len(user_data.encode()) > 16 * 1024:
        raise AwsError("Bootstrap script exceeds the 16 KB EC2 user-data limit.", "USER_DATA_TOO_LARGE")
    nic = {"DeviceIndex": 0, "Groups": [sg_id], "AssociatePublicIpAddress": associate_public_ip,
           "DeleteOnTermination": True}
    if subnet_id:
        nic["SubnetId"] = subnet_id
    try:
        resp = ec2.run_instances(
            ClientToken=client_token,  # idempotent: a retried deployment never launches a second instance
            ImageId=image["image_id"], InstanceType=instance_type, KeyName=key_name, MinCount=1, MaxCount=1,
            BlockDeviceMappings=[{"DeviceName": image["root_device_name"],
                                  "Ebs": {"VolumeSize": storage_gb, "VolumeType": volume_type,
                                          "DeleteOnTermination": True, "Encrypted": True}}],
            NetworkInterfaces=[nic], UserData=user_data,
            MetadataOptions={"HttpTokens": "required", "HttpEndpoint": "enabled"},
            TagSpecifications=[{"ResourceType": "instance", "Tags": tag_list(tags)},
                               {"ResourceType": "volume", "Tags": tag_list(tags)}])
        return resp["Instances"][0]["InstanceId"]
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc


def describe_instance(ec2, instance_id: str) -> dict:
    try:
        res = ec2.describe_instances(InstanceIds=[instance_id])["Reservations"]
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc
    if not res or not res[0]["Instances"]:
        raise AwsError(f"Instance {instance_id} not found.", "INSTANCE_NOT_FOUND")
    inst = res[0]["Instances"][0]
    return {"instance_id": instance_id, "state": inst["State"]["Name"], "public_ip": inst.get("PublicIpAddress"),
            "public_dns": inst.get("PublicDnsName"), "private_ip": inst.get("PrivateIpAddress"),
            "instance_type": inst.get("InstanceType"), "launch_time": inst.get("LaunchTime"),
            "security_groups": [g["GroupId"] for g in inst.get("SecurityGroups", [])],
            "vpc_id": inst.get("VpcId"), "subnet_id": inst.get("SubnetId")}


def wait_for_state(ec2, instance_id: str, state: str, timeout: int = 600) -> dict:
    waiter = {"running": "instance_running", "stopped": "instance_stopped",
              "terminated": "instance_terminated"}[state]
    try:
        ec2.get_waiter(waiter).wait(InstanceIds=[instance_id],
                                    WaiterConfig={"Delay": 5, "MaxAttempts": max(1, timeout // 5)})
    except Exception as exc:  # WaiterError or ClientError
        raise AwsError(f"Instance {instance_id} did not reach '{state}': {exc}", "WAIT_TIMEOUT") from exc
    info = describe_instance(ec2, instance_id)
    if state == "running" and not info["public_ip"]:
        # A public IP can appear a moment after the state flips to running.
        for _ in range(12):
            time.sleep(5)
            info = describe_instance(ec2, instance_id)
            if info["public_ip"]:
                break
    return info


def instance_action(ec2, instance_id: str, action: str) -> None:
    fn = {"start": ec2.start_instances, "stop": ec2.stop_instances, "reboot": ec2.reboot_instances,
          "terminate": ec2.terminate_instances}[action]
    try:
        fn(InstanceIds=[instance_id])
    except (ClientError, BotoCoreError) as exc:
        raise explain(exc) from exc


def delete_security_group(ec2, sg_id: str, attempts: int = 12) -> bool:
    """Delete a security group, waiting while an instance is still detaching. False if still in use."""
    for _ in range(attempts):
        try:
            ec2.delete_security_group(GroupId=sg_id)
            return True
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code == "InvalidGroup.NotFound":
                return True
            if code != "DependencyViolation":
                raise explain(exc) from exc
            time.sleep(10)
    return False
