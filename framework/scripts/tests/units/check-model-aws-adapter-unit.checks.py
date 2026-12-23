#!/usr/bin/env python3
"""Focused checks; test sources define the current verification responsibilities."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import aws_mapping_compare as _imports_aws_mapping_compare
import aws_read_access as access
import support.check_model_aws_fixtures as _retained_fixture_offline_network
from model.identity import Resolver
from model.reference_nodes import parse
from model.reference_values import reference_value
from support.check_model_aws_fixtures import (
    ACCOUNT,
    PATCHES,
    REPRESENTATIVES,
    FakeResource,
    Path,
    SchemaOffline,
    acquired,
    boto3,
    check,
    expect,
    m,
    patch,
    pytest,
    run,
    sys,
)
from support.model_reference_fixtures import FRAMEWORK, project, reference, resource
from utils.aws_mappings import mapping_alias

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")

offline_network = _retained_fixture_offline_network.offline_network


@pytest.fixture
def no_sdk_clients():
    with patch.object(
        boto3,
        "Session",
        side_effect=AssertionError("adapter UT must not create boto3 Session"),
    ):
        yield


@pytest.mark.usefixtures("no_sdk_clients")
def check_service_adapters(tmp_path, monkeypatch):
    monkeypatch.setitem(PATCHES, ("ec2", "describe_security_groups"), {"SecurityGroups.OwnerId": ACCOUNT, "SecurityGroups.GroupId": "sg-12345678"})
    monkeypatch.setitem(PATCHES[("ec2", "describe_security_group_rules")],
                        "SecurityGroupRules.SecurityGroupRuleId", "sgr-12345678")
    root = tmp_path
    # Every supported field is extracted from a real botocore-validated SDK
    # response after executing the service's fetch adapter. These are not stubs
    # that simply echo comparator mappings. Unknown SDK paths fail here.
    type_count, field_count = 0, 0
    for service in m.SERVICES:
        module = m.service_module(service)
        if service == "cloudformation-stacks":
            continue
        comparison = _imports_aws_mapping_compare.comparison
        mapping, definitions = comparison(m.ROOT, service)
        for kind in sorted(mapping.adapter_resource_types):
            relevant = {
                prop: item.field
                for prop, item in definitions.items()
                if prop.startswith(kind + ".")
                and item.field.classification == "supported"
                and mapping.getters.get(item.field.getter, {}).get("kind") == "adapter"
            }
            relevant.update(getattr(module, "MODEL_FIELDS", {}))
            relevant = {
                key: field
                for key, field in relevant.items()
                if key.startswith(kind + ".")
            }
            if (
                not relevant
            ):  # Inline types still must have their actual getter exercised below.
                raise AssertionError("resource type without acquisition: " + kind)
            owner = {
                "S3.BucketPolicy": "S3.Bucket",
                "EC2.SubnetRouteTableAssociation": "EC2.Subnet",
            }.get(kind, kind)
            ctx = SchemaOffline(root)
            ctx.egress = False
            ctx.verify()
            resource = FakeResource(ctx, service, owner)
            if kind == "EC2.SecurityGroup":
                resource.current = lambda prop: "sg-12345678"
            if kind == "QuickSight.Group":
                original_value = resource.value
                resource.value = (
                    lambda prop, norm="typed", original_value=original_value: "default"
                    if prop == "Namespace"
                    else original_value(prop, norm)
                )
            if kind in {"EC2.SecurityGroupEgress", "EC2.SecurityGroupIngress"}:
                resource.rows.extend(
                    (name, {"property": kind + "." + name, "value": "fixture"})
                    for name in ("IpProtocol", "CidrIp")
                )
            if kind in {"QuickSight.DataSource", "QuickSight.VPCConnection"}:
                resource.rows.append(
                    (
                        "001-001",
                        {"property": kind + ".AwsAccountId", "value": "fixture"},
                    )
                )
            if service == "data-firehose":
                http_ctx = SchemaOffline(root)
                http_ctx.firehose_http = True
                http_ctx.verify()
                http_resource = FakeResource(http_ctx, service, owner)
            for prop, field in relevant.items():
                if service == "data-firehose" and field.path.startswith(
                    "HttpEndpointDestinationConfiguration"
                ):
                    response = http_ctx.fetch(http_resource, field.getter)
                else:
                    response = ctx.fetch(resource, field.getter)
                value = m.select(response, field.path)
                check(
                    acquired(value), "unreadable mapping " + prop + " -> " + field.path
                )
                field_count += 1
            identity = mapping.identities.get(kind)
            if identity is not None:
                response = ctx.fetch(resource, identity.getter)
                for path in (identity.id_path, identity.arn_path):
                    if path is not None:
                        check(
                            acquired(m.select(response, path)),
                            "unreadable identity " + kind + " -> " + path,
                        )
                getter, id_path, arn_path, name_property = (
                    identity.getter,
                    identity.id_path,
                    identity.arn_path,
                    identity.name_property,
                )
                for mode in ("id", "arn", "name"):
                    start = len(ctx.trace)
                    if mode == "name" and name_property:
                        ctx.fetch(resource, getter)
                        expected = resource.value(name_property, "string")
                    elif path := arn_path if mode == "arn" else id_path:
                        expected = m.select(ctx.fetch(resource, getter), path)
                    else:
                        expect(
                            m.Unresolved,
                            lambda *, mode=mode, resource=resource: m.Resource.identity(
                                resource, mode
                            ),
                        )
                        continue
                    expected_trace = ctx.trace[start:]
                    start = len(ctx.trace)
                    check(
                        m.Resource.identity(resource, mode) == expected,
                        kind + ": Registry " + mode,
                    )
                    check(
                        ctx.trace[start:] == expected_trace,
                        kind + ": identity API trace/cache unchanged",
                    )
            type_count += 1
        kind, prop, expected = REPRESENTATIVES[service]
        for state in ("match", "difference", "missing", "failed"):
            ctx = SchemaOffline(root)
            ctx.egress = False
            ctx.verified = True
            ctx.fault = state if state in {"missing", "failed"} else None
            different = (
                not expected
                if type(expected) is bool
                else expected + 1
                if type(expected) is int
                else "deliberately different"
            )
            resource = FakeResource(
                ctx,
                service,
                kind,
                kind + "." + prop,
                expected if state != "difference" else different,
            )
            if kind == "EC2.SecurityGroup":
                resource.current = lambda prop: "sg-12345678"
            results = m.compare_resource(ctx, resource)
            wanted = {
                "missing": "resource_missing",
                "failed": "acquisition_failed",
            }.get(state, state)
            check(
                any(item["status"] == wanted for item in results),
                service + ": " + state + ": " + repr(results),
            )
    check(type_count == 53, "all adapter types exercised")
    print(
        f"Service acquisition/field extraction: {type_count} resource types, {field_count} supported mappings, {len(REPRESENTATIVES)} × 4 comparison cases"
    )


@pytest.mark.parametrize("case", ["found", "missing", "ambiguous", "denied", "known"])
def test_datazone_domain_selector(tmp_path, case):
    module = m.service_module("datazone")
    account = "123456789012"
    resource = SimpleNamespace(
        current=lambda _: "dzd-known" if case == "known" else None,
        value=lambda _: "domain",
    )
    candidates = [{"name": "domain", "managedAccountId": account, "id": "dzd-found"}]
    if case == "missing":
        candidates = [
            {"name": "domain", "managedAccountId": "999999999999", "id": "other"}
        ]
    if case == "ambiguous":
        candidates *= 2
    ctx = SimpleNamespace(
        target={"awsAccountId": account},
        pages=Mock(return_value={"items": candidates}),
        call=Mock(return_value={"id": "dzd-found"}),
    )
    if case == "denied":
        ctx.pages.side_effect = m.AcquisitionError(
            "datazone.list_domains", "AccessDeniedException", "acquisition_failed"
        )
    if case in {"missing", "ambiguous", "denied"}:
        with pytest.raises((m.AcquisitionError, m.Unresolved)):
            module.fetch_sdk(ctx, resource, "get_domain")
        ctx.call.assert_not_called()
    else:
        module.fetch_sdk(ctx, resource, "get_domain")
        ctx.call.assert_called_once_with(
            "datazone",
            "get_domain",
            identifier="dzd-known" if case == "known" else "dzd-found",
        )
        if case == "known":
            ctx.pages.assert_not_called()


def test_datazone_pagination(tmp_path):
    target = {"awsAccountId": "123456789012", "awsRegion": "ap-northeast-1"}
    ctx = m.Context(tmp_path, target, services=["datazone"], import_mode=True)
    ctx.verified = True
    ctx.call = Mock(
        side_effect=[
            {"items": [], "nextToken": "next"},
            {
                "items": [
                    {
                        "name": "domain",
                        "managedAccountId": target["awsAccountId"],
                        "id": "dzd-found",
                    }
                ]
            },
            {"id": "dzd-found"},
        ]
    )
    resource = SimpleNamespace(current=lambda _: None, value=lambda _: "domain")
    assert (
        m.service_module("datazone").fetch_sdk(ctx, resource, "get_domain")["id"]
        == "dzd-found"
    )
    assert ctx.call.call_args_list[1].kwargs == {"nextToken": "next"}


def test_datazone_pending_producer_remains_unresolved(tmp_path):
    with mapping_alias(FRAMEWORK, tmp_path):
        _, _, consumer, _ = project(tmp_path)
        resource(
            tmp_path,
            "datazone",
            "DataZone.Domain",
            attribute="Id",
            observed="PENDING_DEPLOY",
        )
        ctx = SimpleNamespace(
            target={"awsAccountId": "123456789012"},
            pages=Mock(
                return_value={
                    "items": [
                        {
                            "name": "domain",
                            "managedAccountId": "123456789012",
                            "id": "dzd-found",
                        }
                    ]
                }
            ),
            call=Mock(return_value={"id": "dzd-found"}),
        )
        selected = SimpleNamespace(current=lambda _: None, value=lambda _: "domain")
        assert (
            m.service_module("datazone").fetch_sdk(ctx, selected, "get_domain")["id"]
            == "dzd-found"
        )
        value = reference_value(
            Resolver(tmp_path), consumer, parse(reference("DataZone_Domain_001", "Id"))
        )
        assert value.status == "pending_deploy" and value.value != "dzd-found"


def test_datazone_id_mapping_uses_get_domain(tmp_path):
    ctx = m.Context(
        tmp_path,
        {
            "awsAccountId": "123456789012",
            "awsRegion": "ap-northeast-1",
            "environment": "dev",
            "directory": "123456789012",
        },
        services=["datazone"],
    )
    ctx.verified = True
    ctx.pages = Mock(
        return_value={
            "items": [
                {
                    "name": "fixture",
                    "managedAccountId": "123456789012",
                    "id": "dzd-found",
                }
            ]
        }
    )
    ctx.call = Mock(return_value={"id": "dzd-found"})
    resource = FakeResource(ctx, "datazone", "DataZone.Domain")
    resource.current = lambda _: None
    mapping, properties = _imports_aws_mapping_compare.comparison(m.ROOT, "datazone")
    prop = properties["DataZone.Domain.Id"]
    assert prop.field.classification == "supported"
    assert (
        _imports_aws_mapping_compare.value(
            ctx, resource, mapping, prop, "DataZone.Domain.Id"
        )[1]
        == "dzd-found"
    )
    assert ("cloudcontrol", "get_resource") in ctx.allowed
    ctx.call.assert_called_once_with("datazone", "get_domain", identifier="dzd-found")


def test_cross_service_read_gate(tmp_path):
    """All entry points reject mutations, credentials and unknown operations before transport."""
    runner = Mock(return_value=SimpleNamespace(returncode=0, stdout="{}", stderr=""))
    ctx = m.Context(
        tmp_path,
        {"awsRegion": "ap-northeast-1", "awsAccountId": "123456789012"},
        services=["datazone"],
        cli_runner=runner,
    )
    with pytest.raises(ValueError):
        ctx.call("ec2", "describe_regions")
    ctx.verified = True
    assert ctx.call("ec2", "describe_regions") == {}
    assert ctx.pages("s3", "list_buckets") == {}
    for service, operation, args in [
        ("iam", "attach_role_policy", {}),
        ("ec2", "run_instances", {}),
        ("s3", "delete_bucket", {}),
        ("lambda", "invoke", {}),
        ("cloudcontrol", "update_resource", {}),
        ("datazone", "get_unknown_resource", {}),
        ("ssm", "get_parameter", {}),
        ("secretsmanager", "batch_get_secret_value", {}),
        ("ecr", "get_authorization_token", {}),
        ("sts", "assume_role", {}),
        ("datazone", "get_connection", {"withSecret": True}),
        ("glue", "get_connection", {}),
        ("cloudcontrol", "get_resource", {"RoleArn": "other"}),
    ]:
        for call in (ctx.call, ctx.pages, ctx._call, ctx._pages):
            with pytest.raises(ValueError):
                call(service, operation, **args)
        with pytest.raises(ValueError):
            ctx.cli(service, operation, args)
    assert runner.call_count == len(ctx.trace) == 2
    ctx.target["awsRegion"] = "us-west-2"
    for read in (ctx.call, ctx.fresh_pages):
        with pytest.raises(ValueError, match="connection changed"):
            read("ec2", "describe_regions")
    assert runner.call_count == 2


def test_reference_classification(monkeypatch):
    """An apparent Get must have complete, non-conflicting AWS access annotations."""
    monkeypatch.setattr(access, "sensitive_operations", lambda: ())
    flags = dict(
        IsWrite=False, IsList=False, IsTaggingOnly=False, IsPermissionManagement=False
    )
    action = {"Name": "GetThing", "Annotations": {"Properties": flags}}
    op = {
        "Name": "GetThing",
        "SDK": [dict(Package="Boto3", Name="example", Method="get_thing")],
        "AuthorizedActions": [{"Service": "example", "Name": "GetThing"}],
    }
    service = dict(Name="example", Actions=[action], Operations=[op])
    assert access.compile_reference([service])["example.get_thing"] == "Read"
    for key in ("IsWrite", "IsTaggingOnly", "IsPermissionManagement"):
        with monkeypatch.context() as change:
            change.setitem(flags, key, True)
            assert access.compile_reference([service])["example.get_thing"] == "Denied"
            change.delitem(flags, key)
            assert access.compile_reference([service])["example.get_thing"] == "Denied"
    op["AuthorizedActions"].append({"Service": "unknown", "Name": "GetThing"})
    assert access.compile_reference([service])["example.get_thing"] == "Denied"


def test_no_secrets_in_cache_or_projection(tmp_path):
    """Unexpected credentials must be removed even inside serialized provider properties."""
    secret = "do-not-store"
    payload = {
        "Id": "real",
        "SecretString": secret,
        "IdToken": secret,
        "configuration": json.dumps({"client_secret": secret}),
        "variables": [{"name": "AUTH_TOKEN", "value": secret}],
        "connectionCredentials": {"password": secret},
        "nested": [{"accessToken": secret, "PrivateKey": secret}],
    }
    runner = Mock(
        return_value=SimpleNamespace(
            returncode=0,
            stderr="",
            stdout=json.dumps(
                {
                    "ResourceDescription": {
                        "Identifier": "real",
                        "Properties": json.dumps(payload),
                    }
                }
            ),
        )
    )
    ctx = m.Context(tmp_path, {"awsRegion": "ap-northeast-1"}, cli_runner=runner)
    ctx.verified = True
    result = ctx.call(
        "cloudcontrol",
        "get_resource",
        TypeName="AWS::DataZone::Project",
        Identifier="real",
    )
    assert json.loads(result["ResourceDescription"]["Properties"])["Id"] == "real"
    assert secret not in repr((result, ctx.cache, ctx.trace))
    with pytest.raises(AttributeError):
        ctx.allowed.add(("ec2", "run_instances"))
    with pytest.raises(ValueError):
        ctx.call("ec2", "run_instances")
    assert runner.call_count == 1


if __name__ == "__main__":
    raise SystemExit(run(__file__))
