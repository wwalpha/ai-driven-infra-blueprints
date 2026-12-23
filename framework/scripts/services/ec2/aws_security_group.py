"""security-group: selected properties -> read-only SDK responses; inputs in fetch()."""

import re

from contracts.target import AWS_ACCOUNT_ID_KEY, AWS_REGION_KEY
from model.adapters.aws import MISSING, AcquisitionError, Unresolved, one, select
from utils.aws.identity import execution_account

APIS = {("ec2", "describe_security_groups"), ("ec2", "describe_security_group_rules")}


# Fields otherwise mapped to Cloud Control can be read on the selected EC2 rule.
RULE_PATHS = {
    "GroupId": "GroupId",
    "CidrIpv6": "CidrIpv6",
    "SourcePrefixListId": "PrefixListId",
    "DestinationPrefixListId": "PrefixListId",
    "SourceSecurityGroupOwnerId": "ReferencedGroupInfo.UserId",
}


def sensitive(prop):
    return False


def _fetch_permissions(items, egress):
    result = []
    for item in items:
        base = {k: item[k] for k in ("IpProtocol", "FromPort", "ToPort") if k in item}
        for entry in item.get("IpRanges", []):
            result.append(dict(base, **entry))
        for entry in item.get("UserIdGroupPairs", []):
            result.append(
                dict(
                    base,
                    **{
                        "DestinationSecurityGroupId"
                        if egress
                        else "SourceSecurityGroupId": entry["GroupId"]
                    },
                    **{"Description": entry["Description"]}
                    if "Description" in entry
                    else {},
                )
            )
    return result


def rule_candidates(records, group, egress, expected):
    """Match only complete, independently specified rule identities."""
    sources = (
        "CidrIp",
        "CidrIpv6",
        "SourcePrefixListId",
        "DestinationPrefixListId",
        "SourceSecurityGroupId",
        "DestinationSecurityGroupId",
    )
    selected = [key for key in sources if expected.get(key)]
    protocol = str(expected.get("IpProtocol", "")).lower()
    if not group or not protocol or len(selected) != 1:
        raise Unresolved("security group rule identity is incomplete")
    if protocol in {"tcp", "udp", "icmp", "icmpv6", "6", "17", "1", "58"} and any(
        key not in expected for key in ("FromPort", "ToPort")
    ):
        raise Unresolved("security group rule ports are incomplete")
    aliases = {"6": "tcp", "17": "udp", "1": "icmp", "58": "icmpv6"}
    rename = {
        "CidrIp": "CidrIpv4",
        **RULE_PATHS,
        "SourceSecurityGroupId": "ReferencedGroupInfo.GroupId",
        "DestinationSecurityGroupId": "ReferencedGroupInfo.GroupId",
    }
    fields = [selected[0], *[key for key in ("FromPort", "ToPort") if key in expected]]
    return [
        record
        for record in records
        if record.get("GroupId") == group
        and record.get("IsEgress") is egress
        and aliases.get(
            str(record.get("IpProtocol", "")).lower(),
            str(record.get("IpProtocol", "")).lower(),
        )
        == aliases.get(protocol, protocol)
        and all(select(record, rename.get(key, key)) == expected[key] for key in fields)
    ]


def _records(response, key, api):
    items = response.get(key) if isinstance(response, dict) else None
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise AcquisitionError(api, "InvalidResponse")
    return items


def _group(ctx, r, create):
    api = "ec2.describe_security_groups"
    current = r.current("Id")
    if create and (
        ctx.verified is not True
        or not ctx.target.get(AWS_REGION_KEY)
        or not ctx.target.get(AWS_ACCOUNT_ID_KEY)
    ):
        raise Unresolved("security group scope is unverified")
    record = None
    if current:
        try:
            groups = ctx.pages("ec2", "describe_security_groups", GroupIds=[current])
        except AcquisitionError as error:
            if not create or error.code != "InvalidGroup.NotFound":
                raise
        else:
            record = one(_records(groups, "SecurityGroups", api), api)
            if create and (
                record.get("GroupId") != current
                or any(
                    r.rows_for(key) and record.get(key) != r.value(key, norm)
                    for key, norm in (("GroupName", "typed"), ("VpcId", "id"))
                )
            ):
                raise Unresolved("security group identity mismatch")
    if record is None:
        name, vpc = r.value("GroupName"), r.value("VpcId", "id")
        if create and (
            not name or not isinstance(vpc, str) or not vpc.startswith("vpc-")
        ):
            raise Unresolved("security group selector is incomplete")
        groups = ctx.pages(
            "ec2",
            "describe_security_groups",
            Filters=[
                {"Name": "group-name", "Values": [name]},
                {"Name": "vpc-id", "Values": [vpc]},
            ],
        )
        record = one(_records(groups, "SecurityGroups", api), api)
        if create and (
            record.get("GroupName") != name
            or record.get("VpcId") != vpc
            or record.get("GroupId") == current
        ):
            raise Unresolved("security group selector mismatch")
    if create and (
        not re.fullmatch(r"sg-[0-9a-f]+", str(record.get("GroupId")))
        or record.get("OwnerId") != execution_account(ctx.target)
    ):
        raise Unresolved("unconfirmed security group identifier or owner")
    return dict(record)


def _create_rule(ctx, r, group):
    egress = r.kind.endswith("Egress")
    expected = {}
    for _, row in r.rows:
        name = row["property"].removeprefix(r.kind + ".")
        if name in {"Id", "Description"}:
            continue
        if name in expected:
            raise Unresolved("security group rule identity has duplicate properties")
        expected[name] = r.parse(row, "id" if name.endswith("GroupId") else "typed")
    if expected.pop("GroupId", group) != group:
        raise Unresolved("security group rule parent mismatch")
    if any(key.startswith("Source" if egress else "Destination") for key in expected):
        raise Unresolved("security group rule endpoint direction mismatch")
    if "SourceSecurityGroupOwnerId" in expected and not expected.get(
        "SourceSecurityGroupId"
    ):
        raise Unresolved("security group rule owner requires a source group")
    if str(expected.get("IpProtocol")) == "-1":
        expected.pop("FromPort", None)
        expected.pop("ToPort", None)
    response = ctx.pages(
        "ec2",
        "describe_security_group_rules",
        Filters=[{"Name": "group-id", "Values": [group]}],
    )
    records = _records(response, "SecurityGroupRules", "ec2.describe_security_group_rules")
    if any(record.get("GroupId") != group for record in records):
        raise Unresolved("security group rule parent mismatch")
    candidates = rule_candidates(records, group, egress, expected)
    if "SourceSecurityGroupOwnerId" in expected:
        candidates = [
            item
            for item in candidates
            if select(item, "ReferencedGroupInfo.UserId")
            == expected["SourceSecurityGroupOwnerId"]
        ]
    record = one(candidates, "ec2.describe_security_group_rules")
    if not re.fullmatch(r"sgr-[0-9a-f]+", str(record.get("SecurityGroupRuleId"))):
        raise Unresolved("security group rule identifier is absent")
    return record


def fetch(ctx, r, getter):
    create = (
        getattr(ctx, "import_mode", False) is not True
        and r.spec.get("resourceMode", "CREATE") == "CREATE"
    )
    if getter == "group":
        record = _group(ctx, r, create)
        record["SecurityGroupIngress"] = _fetch_permissions(
            record.get("IpPermissions", []), False
        )
        record["SecurityGroupEgress"] = _fetch_permissions(
            record.get("IpPermissionsEgress", []), True
        )
        return record
    parent = r.parent()
    group = parent.identity()
    if create:
        return _create_rule(ctx, r, group)
    # IMPORT retains physical-ID selection and its strict fallback.
    current = r.current("Id")
    inputs = (
        {"SecurityGroupRuleIds": [current]}
        if current
        else {"Filters": [{"Name": "group-id", "Values": [group]}]}
    )
    try:
        records = ctx.pages("ec2", "describe_security_group_rules", **inputs).get(
            "SecurityGroupRules", []
        )
    except AcquisitionError as error:
        if not current or error.code != "InvalidSecurityGroupRuleId.NotFound":
            raise
        current = None
        records = ctx.pages(
            "ec2",
            "describe_security_group_rules",
            Filters=[{"Name": "group-id", "Values": [group]}],
        ).get("SecurityGroupRules", [])
    if any(v["GroupId"] != group for v in records):
        raise Unresolved("security group rule parent mismatch")
    egress = r.kind.endswith("Egress")
    candidates = [
        v for v in records if v["GroupId"] == group and v["IsEgress"] == egress
    ]
    if not current:
        expected = {
            row["property"].removeprefix(r.kind + "."): r.parse(
                row, "id" if row["property"].endswith("SecurityGroupId") else "typed"
            )
            for _, row in r.rows
            if not row["property"].endswith(".Id")
        }
        rename = {
            "CidrIp": "CidrIpv4",
            "SourceSecurityGroupId": "ReferencedGroupInfo.GroupId",
            "DestinationSecurityGroupId": "ReferencedGroupInfo.GroupId",
            "SourceSecurityGroupOwnerId": "ReferencedGroupInfo.UserId",
        }
        fields = (
            "IpProtocol",
            "FromPort",
            "ToPort",
            "CidrIpv4",
            "CidrIpv6",
            "PrefixListId",
            "ReferencedGroupInfo.GroupId",
            "Description",
        )
        rename["DestinationPrefixListId"] = "PrefixListId"
        rename["SourcePrefixListId"] = "PrefixListId"
        expected_paths = {rename.get(k, k) for k in expected}
        candidates = rule_candidates(candidates, group, egress, expected)
        candidates = [
            v
            for v in candidates
            if all(
                select(v, field) in (MISSING, None) or field in expected_paths
                for field in fields
            )
            and all(
                select(v, rename.get(k, k)) == value for k, value in expected.items()
            )
        ]
    return one(candidates, "ec2.describe_security_group_rules")
