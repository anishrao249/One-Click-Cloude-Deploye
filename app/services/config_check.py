"""Validates a DeploymentSpec against the real AWS account without creating anything (DryRun).
This is how "send the configuration JSON to AWS" is checked before the Deploy button is enabled."""
from botocore.exceptions import BotoCoreError, ClientError

from . import aws
from .spec import DeploymentSpec


def check_spec(spec: DeploymentSpec, conn, creds: aws.Credentials) -> list[dict]:
    checks: list[dict] = []

    def add(name, status, message):
        checks.append({"name": name, "status": status, "message": message})

    if spec.aws.key_pair_name != conn.key_pair_name:
        add("Key pair", "fail", f"Use the key pair of the AWS connection ('{conn.key_pair_name}'); DeployEase "
                                f"connects with that key's .pem file.")
    if conn.status != "verified":
        add("AWS connection", "warn", "This AWS connection has not passed verification yet.")

    sess = aws.session(creds, spec.aws.region)
    ec2 = aws.client(sess, "ec2")
    try:
        regions = aws.list_regions(sess)
    except aws.AwsError as exc:
        add("AWS access", "fail", str(exc))
        return checks
    if spec.aws.region not in regions:
        add("Region", "fail", f"{spec.aws.region} is not enabled for this account.")
        return checks
    add("Region", "pass", f"{spec.aws.region} is enabled.")

    try:
        offered = ec2.describe_instance_type_offerings(
            LocationType="region", Filters=[{"Name": "instance-type", "Values": [spec.aws.instance_type]}]
        )["InstanceTypeOfferings"]
        add("Instance type", "pass" if offered else "fail",
            f"{spec.aws.instance_type} is available." if offered
            else f"{spec.aws.instance_type} is not offered in {spec.aws.region}.")
    except (ClientError, BotoCoreError) as exc:
        add("Instance type", "fail", str(aws.explain(exc)))

    try:
        names = aws.list_key_pairs(sess)
        ok = spec.aws.key_pair_name in names
        add("Key pair in region", "pass" if ok else "fail",
            f"'{spec.aws.key_pair_name}' exists in {spec.aws.region}." if ok
            else f"'{spec.aws.key_pair_name}' does not exist in {spec.aws.region}. Key pairs are per region.")
    except aws.AwsError as exc:
        add("Key pair in region", "fail", str(exc))

    subnet_id = spec.aws.network.subnet_id
    if subnet_id:
        try:
            subnet = ec2.describe_subnets(SubnetIds=[subnet_id])["Subnets"][0]
            public = subnet.get("MapPublicIpOnLaunch") or spec.aws.network.associate_public_ip
            add("Subnet", "pass" if public else "fail",
                f"{subnet_id} in {subnet['AvailabilityZone']}." if public
                else f"{subnet_id} does not assign public IPs; enable 'associate public IP'.")
        except (ClientError, BotoCoreError) as exc:
            add("Subnet", "fail", str(aws.explain(exc)))
    else:
        try:
            vpc = aws.default_vpc_id(ec2)
            add("Network", "pass" if vpc else "fail",
                f"Default VPC {vpc}." if vpc else "No default VPC in this region; choose a subnet.")
        except (ClientError, BotoCoreError) as exc:
            add("Network", "fail", str(aws.explain(exc)))

    try:
        image = aws.resolve_ami(sess, spec.aws.os, spec.aws.ami_id)
        add("Operating system image", "pass", f"{image['name']} ({image['image_id']}).")
    except aws.AwsError as exc:
        add("Operating system image", "fail", str(exc))
        return checks

    tags = [{"Key": "Project", "Value": aws.PROJECT_TAG_VALUE}, {"Key": "ManagedBy", "Value": aws.PROJECT_TAG_VALUE}]
    params = dict(ImageId=image["image_id"], InstanceType=spec.aws.instance_type, KeyName=spec.aws.key_pair_name,
                  MinCount=1, MaxCount=1,
                  BlockDeviceMappings=[{"DeviceName": image["root_device_name"],
                                        "Ebs": {"VolumeSize": spec.aws.storage.size_gb,
                                                "VolumeType": spec.aws.storage.volume_type, "Encrypted": True}}],
                  TagSpecifications=[{"ResourceType": "instance", "Tags": tags},
                                     {"ResourceType": "volume", "Tags": tags}])
    if subnet_id:
        params["SubnetId"] = subnet_id
    ok, msg = aws.dry_run(ec2.run_instances, **params)
    add("Launch permission (dry run)", "pass" if ok else "fail",
        "AWS accepted the launch request (nothing was created)." if ok else msg)
    return checks
