"""Registered receiving contracts and typed reference regressions; synthetic inputs only."""

import copy
import json
import sys
from functools import partial
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from comparison.deferral import failure_category
from design.catalog import DesignSchemaCatalog
from design.document import DesignIndex, model_reference_tables
from model.core import entries
from model.display import catalog_display_rows, display_rows, reference_rows
from model.identity import Resolver
from model.importing.approval import validate_reference_proposal
from model.projection import reference_display
from model.reference_nodes import nodes, parse, receiving_property, resolve
from model.render import generate_files, generate_markdown, markdown_for
from model.validations.full_inputs import check_model_inputs as validate_inputs
from model.validations.json_settings import validate_json_settings
from services.reference_engine import REFERENCES
from services.registry import REGISTRY
from support.model_design_fixtures import STACK_VALUES, collapsed_json, model
from support.model_reference_fixtures import (
    FRAMEWORK,
    comparison,
    project_configuration,
    reference,
    resource,
    resource_values,
    save,
    write,
)
from support.model_sources import write_model
from utils.aws_mappings import mapping_alias
from utils.cloudformation.inputs import Blocked
from utils.iac_values import Expression, ResourceReference

from model import dependency_index

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


POLICY_FORMATS = REGISTRY.design_tables.get("POLICY_FORMATS", {})
ARN_SHAPES = {
    kind: shape
    for kind in REGISTRY
    if (shape := REFERENCES.arn_shape(kind)) is not None
}
CONTEXT_PROPERTIES = {
    kind + "." + path: declaration
    for kind in REGISTRY
    if (receiver := REGISTRY.receiver(kind))
    for path, declaration in receiver.selectors.items()
}
GETATT_ATTRIBUTES = {
    kind: attributes
    for kind in REGISTRY
    if (attributes := REFERENCES.getatt_attributes(kind))
}
IMPORT_PROPERTIES = {
    kind + "." + path
    for kind in REGISTRY
    if (receiver := REGISTRY.receiver(kind))
    for path in receiver.import_properties
}
REF_ATTRIBUTES = {
    kind: attribute
    for kind in REGISTRY
    if (attribute := REFERENCES.ref_attribute(kind)) is not None
}


@pytest.fixture
def models(tmp_path):
    with mapping_alias(FRAMEWORK, tmp_path):
        project_configuration(tmp_path)
        yield tmp_path


def prepare(
    root, kind, prop, payload, context=None, producer="S3.Bucket", attribute="Arn"
):
    producer_scope, producer_values = resource_values(
        root, "producer", producer, attribute=attribute, observed="PENDING_DEPLOY"
    )
    write(producer_scope, producer_values)
    scope, values = resource_values(root, "receiver", kind, attribute="Name")
    values["desired.resource.001.cfn-logicalId"] = "consumer-Policy"
    values.update(
        {
            "desired.row.001-002.property": kind + "." + prop,
            "desired.row.001-002.value": "`" + json.dumps(payload) + "`",
            "desired.row.001-002.comment": "合成",
        }
    )
    save(scope, values)
    inputs = comparison(root, ("receiver", "producer"))
    inputs.stack = partial(cached_stack, inputs)
    row = dict(entries(values, "desired.row."))["001-002"]
    result = inputs.prepare_value(
        "receiver", row, kind, row_id="001-002", context=context
    )
    return inputs, result, scope, values


def cached_stack(inputs, unit):
    return inputs.root / (unit["name"] + ".yaml"), inputs.stack_inputs[unit["name"]]


@pytest.mark.parametrize(
    "kind,prop,payload,context,producer,attribute",
    [
        (
            "CloudTrail.Trail",
            "EventSelectors",
            [
                {
                    "DataResources": [
                        {
                            "Type": "AWS::S3::Object",
                            "Values": [reference("Lambda_Function_001", "Arn")],
                        }
                    ]
                }
            ],
            None,
            "Lambda.Function",
            "Arn",
        ),
        (
            "CloudTrail.Trail",
            "EventSelectors",
            [
                {
                    "DataResources": [
                        {"Values": [reference("Lambda_Function_001", "Arn")]}
                    ]
                }
            ],
            None,
            "Lambda.Function",
            "Arn",
        ),
        (
            "CodeBuild.Project",
            "Environment",
            {
                "EnvironmentVariables": [
                    {
                        "Name": "Bad",
                        "Type": "UNKNOWN",
                        "Value": reference("S3_Bucket_001", "Arn"),
                    }
                ]
            },
            None,
            "S3.Bucket",
            "Arn",
        ),
    ],
)
def test_context_never_guesses(
    models, kind, prop, payload, context, producer, attribute
):
    _, prepared, _, _ = prepare(
        models, kind, prop, payload, context, producer, attribute
    )
    desired = prepared.require_value()
    value = (
        desired[0]["DataResources"][0]["Values"][0]
        if kind == "CloudTrail.Trail"
        else desired["EnvironmentVariables"][0]["Value"]
    )
    TestCase().assertIsInstance(value, Expression)


def test_flowlog_nested_context(models):
    payload = {"ResourceType": "VPC", "ResourceId": reference("EC2_VPC_001", "VpcId")}
    resolver = Resolver(models)
    resource(models, "producer", "EC2.VPC", attribute="VpcId")
    scope, _ = resource(models, "receiver", "EC2.FlowLog", attribute="Id")
    assert (
        resolve(
            parse(payload["ResourceId"]),
            scope,
            resolver,
            field="EC2.FlowLog.ResourceId",
            context=payload,
        )[3]
        == "VpcId"
    )
    with pytest.raises(ValueError):
        resolve(
            parse(payload["ResourceId"]),
            scope,
            resolver,
            field="EC2.FlowLog.ResourceId",
            context={"ResourceType": "Subnet"},
        )


STATIC = [
    (prop, kind, attr)
    for prop in IMPORT_PROPERTIES
    for kind, attrs in (REFERENCES.import_targets(prop) or {}).items()
    for attr in attrs
]


@pytest.mark.parametrize("prop,producer,attribute", STATIC)
def test_registered_contract_route(models, prop, producer, attribute):
    consumer_kind = ".".join(prop.split(".")[:2])
    producer_scope, producer_values = resource_values(
        models, "producer", producer, attribute=attribute
    )
    write(producer_scope, producer_values)
    scope, authored = resource_values(
        models, "receiver", consumer_kind, attribute="Name"
    )
    authored["desired.resource.001.logicalId"] = (
        consumer_kind.replace(".", "_") + "_999"
    )
    authored["desired.service.identity.lastAllocated"] = json.dumps(
        {consumer_kind: 999}
    )
    resolver = Resolver(models)
    resolver.validate_attribute(producer, attribute, field=prop)
    # Whole arrays are receiving contracts for elements, never permission to replace the array by a scalar.
    schema = resolver.catalog
    path = prop.removeprefix(consumer_kind + ".")
    try:
        if schema.property_schema(consumer_kind, path).get("type") == "array":
            path += "[]"
    except KeyError:
        pass  # SecretsManager's VpcSubnetIds is a documented comma-separated string list.
    authored.update(
        {
            "desired.row.001-002.property": consumer_kind + "." + path,
            "desired.row.001-002.value": "`"
            + json.dumps(reference(producer.replace(".", "_") + "_001", attribute))
            + "`",
            "desired.row.001-002.comment": "contract",
        }
    )
    write(scope, authored)
    symbol = ResourceReference(
        {
            "$resource": ["producer", "001"],
            "$attribute": REFERENCES.formal_attribute(producer, attribute),
        }
    )
    inputs = comparison(models, ("producer", "receiver"))
    actual = inputs.desired_reference(
        "receiver", symbol, consumer_kind, path, symbol["$attribute"]
    )
    assert actual == symbol
    expected = (
        None
        if prop == "Route53.HostedZone.QueryLoggingConfig.CloudWatchLogsLogGroupArn"
        else True
    )
    assert (
        inputs.reference_same(actual, copy.deepcopy(symbol), consumer_kind, path)
        is expected
    )
    typed = inputs.normalize_model_reference(
        "receiver",
        "001-002",
        "value",
        reference(producer.replace(".", "_") + "_001", attribute),
    )
    assert typed == symbol, typed
    inputs.resources["producer"]["002"] = dict(inputs.resources["producer"]["001"])
    assert inputs.reference_same(
        typed,
        ResourceReference(dict(symbol, **{"$resource": ["producer", "002"]})),
        consumer_kind,
        path,
    ) is (False if expected else None)
    with pytest.raises(ValueError):
        resolver.validate_attribute(producer, "UnsupportedAttribute", field=prop)
    wrong = (
        "KMS.Key"
        if producer == "S3.Bucket" or prop == "LakeFormation.Resource.ResourceArn"
        else "S3.Bucket"
    )
    with pytest.raises(ValueError):
        resolver.validate_attribute(wrong, "Arn", field=prop)
    inputs.resources["wrong"] = {"001": {"resourceType": wrong}}
    invalid = ResourceReference({"$resource": ["wrong", "001"], "$attribute": "Arn"})
    assert inputs.reference_same(invalid, invalid, consumer_kind, path) is None
    inputs.resources["producer"]["001"]["resourceMode"] = "IMPORT"
    with pytest.raises(Blocked):
        inputs.desired_reference(
            "receiver", symbol, consumer_kind, path, symbol["$attribute"]
        )


@pytest.mark.parametrize(
    "kind,path,producer,attribute",
    [
        (
            "EC2.VPCEndpointService",
            "NetworkLoadBalancerArns[]",
            "ElasticLoadBalancingV2.LoadBalancer",
            "LoadBalancerArn",
        ),
        (
            "EC2.VPCEndpointService",
            "GatewayLoadBalancerArns[]",
            "ElasticLoadBalancingV2.LoadBalancer",
            "LoadBalancerArn",
        ),
        (
            "EC2.VPCEndpointServicePermissions",
            "ServiceId",
            "EC2.VPCEndpointService",
            "ServiceId",
        ),
        ("EC2.VPCEndpointServicePermissions", "AllowedPrincipals[]", "IAM.Role", "Arn"),
        (
            "ElasticLoadBalancingV2.Listener",
            "DefaultActions[].TargetGroupArn",
            "ElasticLoadBalancingV2.TargetGroup",
            "TargetGroupArn",
        ),
        (
            "ECS.Service",
            "NetworkConfiguration.AwsvpcConfiguration.SecurityGroups[]",
            "EC2.SecurityGroup",
            "GroupId",
        ),
        (
            "S3.Bucket",
            "NotificationConfiguration.QueueConfigurations[].Queue",
            "SQS.Queue",
            "Arn",
        ),
        (
            "IAM.ManagedPolicy",
            "PolicyDocument.Statement[].Condition.StringEquals.aws:SourceVpc",
            "EC2.VPC",
            "VpcId",
        ),
    ],
)
def test_typed_reference_comparison(models, kind, path, producer, attribute):
    resource(models, "good", producer, attribute=attribute)
    resource(models, "bad", "KMS.Key", attribute="Arn")
    resource(models, "other", "KMS.Key", attribute="Arn")
    resource(models, "receiver", kind, attribute="Name")
    inputs = comparison(models, ("good", "bad", "other", "receiver"))
    good = ResourceReference(
        {
            "$resource": ["good", "001"],
            "$attribute": REFERENCES.formal_attribute(producer, attribute),
        }
    )
    bad = ResourceReference({"$resource": ["bad", "001"], "$attribute": "Arn"})
    other = ResourceReference({"$resource": ["other", "001"], "$attribute": "Arn"})
    missing = ResourceReference({"$resource": ["missing", "001"], "$attribute": "Arn"})
    wrong_attribute = ResourceReference(dict(good, **{"$attribute": "Unknown"}))
    assert (REFERENCES.import_targets(kind + "." + path) or {})[producer] == (
        attribute,
    )
    good_join = Expression("Join", ["", [good]])
    good_sub = Expression("Sub", ["${Value}", {"Value": good}])
    bad_join = Expression("Join", ["", [bad]])
    bad_sub = Expression("Sub", ["${Value}", {"Value": bad}])
    mixed_join = Expression("Join", ["", [good, bad]])
    mixed_sub = Expression("Sub", ["${Good}${Bad}", {"Good": good, "Bad": bad}])
    for value in (good, good_join, good_sub):
        assert inputs.reference_same(value, value, kind, path) is True
        assert inputs.reference_decision(value, value, kind, path).equal is True
    for left, right in (
        (bad, bad),
        (bad, other),
        (missing, missing),
        (wrong_attribute, wrong_attribute),
        (bad_join, bad_join),
        (bad_sub, bad_sub),
        (mixed_join, mixed_join),
        (mixed_sub, mixed_sub),
        (bad_join, good_join),
        (bad_sub, good_sub),
        (mixed_join, good_join),
        (mixed_sub, good_sub),
        (mixed_join, Expression("Sub", ["${Value}", {"Value": other}])),
        (Expression("Join", ["", [good, wrong_attribute]]), good),
    ):
        for first, second in ((left, right), (right, left)):
            assert inputs.reference_same(first, second, kind, path) is None
            assert inputs.reference_decision(first, second, kind, path).equal is None


@pytest.mark.parametrize(
    "logical,expected", [("Resource001", True), ("Resource002", False)]
)
def test_glue_catalog_connection_ref(models, logical, expected):
    scope, values = resource(
        models, "producer", "Glue.Connection", attribute="ConnectionInput.Name"
    )
    _, second = resource(
        models,
        "producer",
        "Glue.Connection",
        attribute="ConnectionInput.Name",
        number="002",
    )
    values.update(second)
    values["desired.row.001-001.value"] = "`first`"
    values["desired.row.002-001.value"] = "`second`"
    save(scope, values)
    scope, receiver = resource(models, "receiver", "Glue.Catalog", attribute="Name")
    receiver["desired.resource.001.cfn-logicalId"] = "consumer-Policy"
    receiver["desired.row.001-001.value"] = "`catalog`"
    receiver.update(
        {
            "desired.row.001-002.property": "Glue.Catalog.FederatedCatalog.ConnectionName",
            "desired.row.001-002.value": "`"
            + json.dumps(reference("Glue_Connection_001", "Name"))
            + "`",
            "desired.row.001-002.comment": "合成",
        }
    )
    save(scope, receiver)
    inputs = comparison(models, ("producer", "receiver"))
    inputs.stack = partial(cached_stack, inputs)
    inputs.stack_inputs["producer"][0]["Resources"] = {
        "Resource" + number: {
            "Type": "AWS::Glue::Connection",
            "Properties": {"ConnectionInput": {"Name": name}},
        }
        for number, name in [("001", "first"), ("002", "second")]
    }
    desired = inputs.prepare_value(
        "receiver",
        dict(entries(receiver, "desired.row."))["001-002"],
        "Glue.Catalog",
        row_id="001-002",
    ).require_value()
    actual = inputs.evaluate("producer", {"Ref": logical})
    assert actual["$attribute"] == "Name"
    assert (
        inputs.reference_same(
            desired, actual, "Glue.Catalog", "FederatedCatalog.ConnectionName"
        )
        is expected
    )
    assert (
        inputs.reference_same(
            desired, "unproven-name", "Glue.Catalog", "FederatedCatalog.ConnectionName"
        )
        is False
    )
    inputs._templates = []
    assert (
        inputs.reference_same(
            desired, "first", "Glue.Catalog", "FederatedCatalog.ConnectionName"
        )
        is None
    )


def test_catalog_and_context_boundaries(models):
    catalog = DesignSchemaCatalog(models)
    for kind in catalog.resource_types:
        assert catalog.schema(kind)["typeName"] == kind
    assert "AWS::SSM::Parameter" in catalog.resource_types
    for prop, (selector, choices) in CONTEXT_PROPERTIES.items():
        assert (REFERENCES.import_targets(prop, {}) or {}) == {}
        for value, (producer, _) in choices.items():
            assert producer in (
                REFERENCES.import_targets(prop, {selector: value}) or {}
            )


@pytest.mark.parametrize(
    "kind,rows",
    [
        (
            "Glue.Job",
            [
                [
                    "001-002",
                    "Glue.Job.DefaultArguments",
                    "`"
                    + json.dumps(
                        {
                            "--bucket": reference("S3_Bucket_001", "BucketName"),
                            "--ordinary": "keep",
                        }
                    )
                    + "`",
                    "arguments",
                ],
                [
                    "001-003",
                    "Glue.Job.NonOverridableArguments",
                    "`"
                    + json.dumps({"--bucket": reference("S3_Bucket_001", "BucketName")})
                    + "`",
                    "fixed",
                ],
            ],
        ),
        (
            "CodeBuild.Project",
            [
                [
                    "001-002",
                    "CodeBuild.Project.Environment.EnvironmentVariables[].Name",
                    "`SECRET`",
                    "variable",
                ],
                [
                    "001-003",
                    "CodeBuild.Project.Environment.EnvironmentVariables[].Type",
                    "`SECRETS_MANAGER`",
                    "variable",
                ],
                [
                    "001-004",
                    "CodeBuild.Project.Environment.EnvironmentVariables[].Value",
                    "`"
                    + json.dumps(reference("SecretsManager_Secret_001", "Id"))
                    + "`",
                    "variable",
                ],
            ],
        ),
        (
            "Lambda.Function",
            [
                [
                    "001-002",
                    "Lambda.Function.VpcConfig.SubnetIds",
                    "`"
                    + json.dumps(
                        [
                            reference("EC2_Subnet_001", "SubnetId"),
                            reference("EC2_Subnet_002", "SubnetId"),
                        ]
                    )
                    + "`",
                    "subnets",
                ],
                [
                    "001-003",
                    "Lambda.Function.VpcConfig.SecurityGroupIds",
                    "`"
                    + json.dumps([reference("EC2_SecurityGroup_001", "GroupId")])
                    + "`",
                    "groups",
                ],
            ],
        ),
    ],
)
@pytest.mark.parametrize(
    "observed,expected",
    [
        (None, "unresolved"),
        ("PENDING_DEPLOY", "PENDING_DEPLOY"),
        ("confirmed-value", "confirmed-value"),
    ],
)
def test_common_markdown_projection_and_restoration(
    models, kind, rows, observed, expected
):
    scope, values = resource_values(
        models, "s3", "S3.Bucket", attribute="BucketName", observed=observed
    )
    write(scope, values)
    secret_observed = (
        "arn:aws:secretsmanager:ap-northeast-1:123456789012:secret:fixture-AbCdEf"
        if observed == "confirmed-value"
        else observed
    )
    scope, values = resource_values(
        models,
        "secret",
        "SecretsManager.Secret",
        attribute="Id",
        observed=secret_observed,
    )
    write(scope, values)
    scope, first = resource_values(
        models, "subnet", "EC2.Subnet", attribute="SubnetId", observed=observed
    )
    _, second = resource_values(
        models,
        "subnet",
        "EC2.Subnet",
        attribute="SubnetId",
        observed=observed,
        number="002",
    )
    first.update(second)
    write(scope, first)
    scope, values = resource_values(
        models, "groups", "EC2.SecurityGroup", attribute="GroupId", observed=observed
    )
    write(scope, values)
    scope, values = resource_values(
        models,
        "receiver",
        kind,
        attribute="FunctionName" if kind == "Lambda.Function" else "Name",
    )
    values["desired.row.001-001.value"] = "`fixture`"
    for rid, prop, value, comment in rows:
        values.update(
            {
                f"desired.row.{rid}.property": prop,
                f"desired.row.{rid}.value": value,
                f"desired.row.{rid}.comment": comment,
            }
        )
    save(scope, values)
    original = copy.deepcopy(values)
    shown = reference_display(values, scope.path, models)
    rendered = display_rows(
        kind,
        [
            [rid, row["property"], row["value"], row["comment"]]
            for rid, row in entries(shown, "desired.row.")
        ],
        models,
        references=reference_rows(values)[
            values["desired.resource.001.logicalId"]
        ].reference_ids,
    )
    if observed is None or (observed == "PENDING_DEPLOY" and kind == "Glue.Job"):
        assert "$modelRef" in str(rendered) and expected not in str(rendered)
    else:
        rendered_expected = secret_observed if kind == "CodeBuild.Project" else expected
        assert rendered_expected in str(rendered) and "$modelRef" not in str(rendered)
    path = models / "docs/designs/qa/team/receiver.md"
    markdown = generate_markdown(path, values, models)
    assert "reference-rows" not in markdown and "reference-value" not in markdown
    assert markdown == generate_markdown(path, values, models)
    document = DesignIndex(models).get(path, text=markdown, values=values)
    expanded, _ = document.raw.expanded
    restored = [
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in expanded
        if line.startswith("|") and " | " in line
    ]
    restored = [row for row in restored if len(row) == 4 and row[0].isdigit()]
    assert [row[1:] for row in restored] == [
        row[1:]
        for row in catalog_display_rows(
            [
                [rid, row["property"], row["value"], row["comment"]]
                for rid, row in entries(values, "desired.row.")
            ],
            kind,
            models,
        )
    ]
    assert values == original
    tampered = markdown.replace("`fixture`", "`tampered`", 1)
    assert tampered != markdown
    with pytest.raises(ValueError, match="Model expected display"):
        model_reference_tables(path, tampered, tuple(values.items()), models)


@pytest.mark.parametrize(
    "suffix,equal", [("/", True), ("/prefix/", False), ("", False)]
)
def test_cloudtrail_object_prefix_semantics(models, suffix, equal):
    payload = [
        {
            "DataResources": [
                {
                    "Type": "AWS::S3::Object",
                    "Values": [reference("S3_Bucket_001", "ObjectArn")],
                },
                {
                    "Type": "AWS::Lambda::Function",
                    "Values": [reference("Lambda_Function_001", "Arn")],
                },
            ]
        }
    ]
    resource(models, "lambda", "Lambda.Function", attribute="Arn")
    inputs, prepared, _, _ = prepare(
        models, "CloudTrail.Trail", "EventSelectors", payload
    )
    desired = prepared.require_value()[0]["DataResources"]
    bucket = ResourceReference({"$resource": ["producer", "001"], "$attribute": "Arn"})
    actual = Expression("Sub", ["${Bucket}" + suffix, {"Bucket": bucket}])
    assert (
        inputs.reference_same(
            desired[0]["Values"][0],
            actual,
            "CloudTrail.Trail",
            "EventSelectors[].DataResources[].Values[]",
        )
        is equal
    )
    function = ResourceReference({"$resource": ["lambda", "001"], "$attribute": "Arn"})
    assert (
        inputs.reference_same(
            desired[1]["Values"][0],
            function,
            "CloudTrail.Trail",
            "EventSelectors[].DataResources[].Values[]",
        )
        is True
    )
    assert prepared.warnings == []


@pytest.mark.parametrize(
    "producer,attribute,consumer,prop",
    [
        (
            "SecretsManager.Secret",
            "Name",
            "SecretsManager.RotationSchedule",
            "SecretId",
        ),
        ("SecretsManager.Secret", "Id", "SecretsManager.RotationSchedule", "SecretId"),
        ("Events.Rule", "Name", "Glue.Job", "DefaultArguments"),
        ("KMS.Alias", "Arn", "CodePipeline.Pipeline", "ArtifactStore.EncryptionKey.Id"),
    ],
)
def test_setting_attributes_and_consumers(models, producer, attribute, consumer, prop):
    node = reference(producer.replace(".", "_") + "_001", attribute)
    payload = {"--rule": node} if prop == "DefaultArguments" else node
    inputs, prepared, scope, _ = prepare(
        models, consumer, prop, payload, producer=producer, attribute=attribute
    )
    desired = prepared.require_value()
    symbol = desired["--rule"] if prop == "DefaultArguments" else desired
    assert isinstance(symbol, ResourceReference), symbol
    assert inputs.reference_same(symbol, copy.deepcopy(symbol), consumer, prop) is True
    assert prepared.warnings == []
    resolver = Resolver(models)
    with pytest.raises(ValueError):
        resolve(parse(node), scope, resolver, field="Lambda.Function.Role")
    if producer == "Events.Rule":
        inputs.stack_inputs["producer"][0]["Resources"]["Resource001"] = {
            "Type": "AWS::Events::Rule",
            "Properties": {"Name": "synthetic-rule"},
        }
        # One producer mapping per stack/logical ID.
        inputs.resources["receiver"]["001"]["cfn-logicalId"] = "consumer-Policy"
        actual = inputs.evaluate(
            "producer", {"Fn::GetAtt": ["Resource001", "RuleName"]}
        )
        assert inputs.reference_same(symbol, actual, consumer, prop) is True
        assert inputs.reference_same(symbol, "synthetic-rule", consumer, prop) is True


@pytest.mark.parametrize("resource_type", ["VPC", "Subnet", "UNKNOWN", None])
def test_flowlog_comparison_and_validation(models, resource_type):
    node = reference("EC2_VPC_001", "VpcId")
    resource(models, "producer", "EC2.VPC", attribute="VpcId")
    scope, authored = resource(
        models, "receiver", "EC2.FlowLog", attribute="ResourceType"
    )
    authored["desired.row.001-001.value"] = "`" + str(resource_type) + "`"
    authored.update(
        {
            "desired.row.001-002.property": "EC2.FlowLog.ResourceId",
            "desired.row.001-002.value": "`" + json.dumps(node) + "`",
            "desired.row.001-002.comment": "flow",
        }
    )
    save(scope, authored)
    inputs = comparison(models, ("producer", "receiver"))
    row = dict(entries(authored, "desired.row."))["001-002"]
    prepared = inputs.prepare_value("receiver", row, "EC2.FlowLog", row_id="001-002")
    if resource_type == "VPC":
        desired = prepared.require_value()
        assert isinstance(desired, ResourceReference), desired
        validate_json_settings(authored, scope.path)
        assert (
            inputs.reference_same(
                desired, ResourceReference(dict(desired)), "EC2.FlowLog", "ResourceId"
            )
            is True
        )
    else:
        TestCase().assertIsInstance(prepared.require_value(), Expression)
        with pytest.raises(ValueError):
            validate_json_settings(authored, scope.path)


@pytest.mark.parametrize(
    "field,producer,attribute",
    [
        ("Lambda.Function.VpcConfig.SubnetIds", "EC2.Subnet", "SubnetId"),
        ("Lambda.Function.VpcConfig.SecurityGroupIds", "EC2.SecurityGroup", "GroupId"),
    ],
)
def test_array_elements_and_scalar_array_boundary(models, field, producer, attribute):
    node = reference(producer.replace(".", "_") + "_001", attribute)
    resource(models, "producer", producer, attribute=attribute)
    scope, _ = resource(models, "receiver", "Lambda.Function", attribute="FunctionName")
    resolver = Resolver(models)
    resolve(parse(node), scope, resolver, field=field + "[]")
    with pytest.raises(ValueError, match="type"):
        resolve(parse(node), scope, resolver, field=field)
    with pytest.raises(ValueError):
        resolve(
            parse(reference(producer.replace(".", "_") + "_001", "Arn")),
            scope,
            resolver,
            field=field + "[]",
        )


@pytest.mark.parametrize(
    "kind,field,value",
    [
        ("Glue.Job", "Glue.Job.DefaultArguments", {"--bad": {}}),
        (
            "Glue.Job",
            "Glue.Job.NonOverridableArguments",
            {"--bad": reference(attribute="")},
        ),
        ("Lambda.Function", "Lambda.Function.VpcConfig.SubnetIds", [{}]),
    ],
)
def test_malformed_display_objects(models, kind, field, value):
    with pytest.raises(ValueError):
        display_rows(
            kind, [["001-001", field, "`" + json.dumps(value) + "`", "bad"]], models
        )


def test_unknown_expression_operand_never_matches(models):
    inputs = comparison(models, ())
    value = Expression(
        "Sub", ["${Unknown}/", {"Unknown": Expression("Unverified", ["missing"])}]
    )
    assert (
        inputs.reference_same(
            value, copy.deepcopy(value), "Glue.Job", "DefaultArguments"
        )
        is None
    )


def test_ssm_parameter_reference_and_name_id_equivalence(models):
    resource(models, "producer", "SSM.Parameter", attribute="Name")
    scope, _ = resource(models, "receiver", "CodeBuild.Project", attribute="Name")
    _, _, producer, attribute = resolve(
        parse(reference("SSM_Parameter_001", "Name")),
        scope,
        Resolver(models),
        field="CodeBuild.Project.Environment.EnvironmentVariables[].Value",
        context={"Type": "PARAMETER_STORE"},
    )
    assert producer["resourceType"] == "SSM.Parameter"
    assert attribute == "Name"
    inputs, prepared, _, _ = prepare(
        models,
        "SecretsManager.RotationSchedule",
        "SecretId",
        reference("SecretsManager_Secret_001", "Name"),
        producer="SecretsManager.Secret",
        attribute="Name",
    )
    symbol = prepared.require_value()
    arn = ResourceReference(dict(symbol, **{"$attribute": "Id"}))
    assert (
        inputs.reference_same(
            symbol, arn, "SecretsManager.RotationSchedule", "SecretId"
        )
        is not True
    )


@pytest.mark.parametrize(
    "producer,attribute,data_type",
    [
        ("S3.Bucket", "ObjectArn", "AWS::S3::Object"),
        ("Lambda.Function", "Arn", "AWS::Lambda::Function"),
    ],
)
def test_cloudtrail_split_context(models, producer, attribute, data_type):
    resource(models, "producer", producer, attribute=attribute)
    scope, authored = resource(
        models, "receiver", "CloudTrail.Trail", attribute="TrailName"
    )
    prefix = "CloudTrail.Trail.EventSelectors[].DataResources[]."
    authored.update(
        {
            "desired.row.001-001.value": "`fixture`",
            "desired.row.001-002.property": prefix + "Type",
            "desired.row.001-002.value": "`" + data_type + "`",
            "desired.row.001-002.comment": "type",
            "desired.row.001-003.property": prefix + "Values",
            "desired.row.001-003.value": "`"
            + json.dumps([reference(producer.replace(".", "_") + "_001", attribute)])
            + "`",
            "desired.row.001-003.comment": "values",
        }
    )
    save(scope, authored)
    validate_json_settings(authored, scope.path)
    authored["desired.row.001-002.value"] = "`UNKNOWN`"
    with pytest.raises(ValueError, match="context"):
        validate_json_settings(authored, scope.path)


def test_codebuild_plaintext_and_missing_sibling_type(models):
    node = reference("S3_Bucket_001", "BucketName")
    payload = {
        "EnvironmentVariables": [
            {"Name": "Good", "Type": "PLAINTEXT", "Value": node},
            {"Name": "Missing", "Value": node},
        ]
    }
    _, prepared, _, _ = prepare(
        models, "CodeBuild.Project", "Environment", payload, attribute="BucketName"
    )
    with pytest.raises(Blocked, match="PLAINTEXT"):
        prepared.require_value()
    TestCase().assertEqual(len(prepared.failures), 2)


def test_all_aws_return_contracts_are_explicit_and_schema_supported(models):
    catalog = DesignSchemaCatalog(models)
    resolver = Resolver(models)
    for aws_kind in catalog.resource_types:
        kind = aws_kind.removeprefix("AWS::").replace("::", ".")
        schema = catalog.schema(kind)
        for pointer in schema.get("readOnlyProperties", ()):
            if "*" not in pointer:
                attribute = pointer.removeprefix("/properties/").replace("/", ".")
                resolver.validate_attribute(kind, attribute)
        for attribute in GETATT_ATTRIBUTES.get(kind, ()):
            resolver.validate_attribute(kind, attribute)
        if kind in ARN_SHAPES:
            resolver.validate_attribute(kind, "Arn")
        if kind in REF_ATTRIBUTES:
            attribute = REF_ATTRIBUTES[kind]
            resolver.validate_attribute(kind, attribute)
            setting = REFERENCES.return_property(kind, attribute, attribute)
            if attribute not in {"Ref", "ClusterName"}:
                assert catalog.property_schema(kind, setting)["type"] == "string", (
                    kind,
                    attribute,
                )


INVENTORY = json.loads(
    (
        Path(__file__).resolve().parents[1]
        / "fixtures/reference-contract-inventory.json"
    ).read_text(encoding="utf-8")
)["resources"]


def test_privatelink_model_chain(models):
    """Validate CREATE placement and render linked ELB and EC2 properties without physical ARNs."""
    elb = "elastic-load-balancing-v2"
    lb = "ElasticLoadBalancingV2.LoadBalancer"
    tg = "ElasticLoadBalancingV2.TargetGroup"
    listener = "ElasticLoadBalancingV2.Listener"
    service = "EC2.VPCEndpointService"
    permissions = service + "Permissions"
    directory = models / "model/qa/team"
    write_model(directory / "cloudformation-stacks.properties", STACK_VALUES)

    def ref(kind, attribute):
        return reference(kind.replace(".", "_") + "_001", attribute)

    def create(owner, resources):
        values = {}
        for index, (kind, fields) in enumerate(resources.items(), 1):
            rows = [
                (
                    key,
                    "`"
                    + (value if isinstance(value, str) else json.dumps(value))
                    + "`",
                    "設定値",
                )
                for key, value in fields.items()
            ]
            item = model(
                owner,
                kind,
                fields.get("Name", kind),
                rows,
                logical_id=kind.split(".")[1],
            )
            for key, value in item.items():
                if key.startswith(
                    ("desired.resource.", "desired.row.", "display.resource.")
                ):
                    key = key.replace(".001.", f".{index:03d}.").replace(
                        ".001-", f".{index:03d}-"
                    )
                values[key] = value
        values["desired.service.identity.lastAllocated"] = json.dumps(
            dict.fromkeys(resources, 1)
        )
        values[f"desired.service.{owner}.ownedCatalogResourceTypes"] = ",".join(
            resources
        )
        return values

    balancer = ref(lb, "LoadBalancerArn")
    network = create(
        elb,
        {
            lb: dict(
                Name="nlb-app-qa-web-01",
                Type="network",
                Scheme="internal",
                EnforceSecurityGroupInboundRulesOnPrivateLinkTraffic="on",
            ),
            tg: dict(
                Name="tgp-app-qa-web-01", TargetType="ip", Protocol="TCP", Port=443
            ),
            listener: dict(
                LoadBalancerArn=balancer,
                Protocol="TCP",
                Port=443,
                DefaultActions=[
                    {"Type": "forward", "TargetGroupArn": ref(tg, "TargetGroupArn")}
                ],
            ),
        },
    )
    endpoint = ref(service, "ServiceId")
    access = create(
        "ec2",
        {
            service: dict(
                ServiceId=endpoint,
                AcceptanceRequired=True,
                NetworkLoadBalancerArns=[balancer],
            ),
            permissions: dict(
                ServiceId=endpoint, AllowedPrincipals=["arn:aws:iam::123456789012:root"]
            ),
        },
    )
    access["observed.row.001-001.value"] = "`PENDING_DEPLOY`"
    services = {elb: network, "ec2": access}
    for owner, values in services.items():
        write_model(directory / f"{owner}.properties", values)
    dependency_index.rebuild(models)
    for owner, values in services.items():
        path = directory / f"{owner}.properties"
        findings = validate_inputs(path, values, models, definitions_root=FRAMEWORK)
        assert not findings.errors
        before = path.read_bytes()
        view = markdown_for(models / f"docs/designs/qa/team/{owner}.md", values, models)
        assert path.read_bytes() == before
        assert "#" + network["desired.resource.001.anchor"] in view
        if owner == "ec2":
            assert "#" + access["desired.resource.001.anchor"] in view


def test_endpoint_permissions_mixed_references(models):
    """Combine a Role reference with an account context inside one JSON array."""
    kind = "EC2.VPCEndpointServicePermissions"
    role = reference("IAM_Role_001", "Arn")
    root = "arn:aws:iam::123456789012:root"
    scope, values = resource_values(models, "iam", "IAM.Role", attribute="RoleName")
    values["desired.row.001-001.value"] = "`reader`"
    write(scope, values)
    scope, values = resource_values(models, "ec2", kind, attribute="ServiceId")
    values["desired.row.001-001.value"] = "`vpce-svc-0123456789abcdef0`"
    key = "desired.row.001-002.value"
    values[key] = "`" + json.dumps([role, root]) + "`"
    values["desired.row.001-002.property"] = kind + ".AllowedPrincipals"
    values["desired.row.001-002.comment"] = "接続許可先"
    values = validate_reference_proposal(
        {
            "account": {
                "consumerKey": key,
                "text": "123456789012",
                "occurrence": "1",
                "producerKind": "context",
                "producerScope": "qa/team",
                "pointer": "/1",
                "contextProperty": "executionAccountId",
                "format": "literal",
                "labelPolicy": "none",
            }
        },
        values,
    )
    save(scope, values)
    original = scope.path.read_bytes()
    shown = reference_display(values, scope.path, models)
    assert json.loads(shown[key].strip("`")) == [
        "arn:aws:iam::123456789012:role/reader",
        root,
    ]
    assert scope.path.read_bytes() == original and b":role/reader" not in original
    with pytest.raises(ValueError):
        Resolver(models).validate_attribute(
            "EC2.VPCEndpoint", "Id", field=kind + ".ServiceId"
        )


def test_inventory_is_exactly_the_supported_framework_types():
    catalog = DesignSchemaCatalog(FRAMEWORK)
    types = {
        kind.removeprefix("AWS::").replace("::", ".") for kind in catalog.resource_types
    }
    assert set(INVENTORY) == types | set(catalog.api_schemas)
    assert (len(types), len(catalog.api_schemas)) == (203, 2)


@pytest.mark.parametrize("kind", sorted(INVENTORY))
def test_inventory_return_and_arn_contracts(kind):
    record = INVENTORY[kind]
    catalog = DesignSchemaCatalog(FRAMEWORK)
    resolver = Resolver(FRAMEWORK)
    assert record["ref"] == REF_ATTRIBUTES.get(kind)
    if record["ref"]:
        resolver.validate_attribute(kind, record["ref"])
    for attribute in record["getatt"]:
        assert REFERENCES.has_getatt(
            kind, attribute, catalog.schema(kind).get("readOnlyProperties", ())
        ), (
            kind,
            attribute,
        )
        resolver.validate_attribute(kind, attribute)
    assert bool(record["logicalArn"]) == bool(record["arn"])
    if record["arn"]:
        assert REFERENCES.formal_attribute(kind, "Arn") == record["arn"]
        resolver.validate_attribute(kind, "Arn")
        if kind not in catalog.api_schemas:
            assert (
                REFERENCES.has_getatt(
                    kind,
                    record["arn"],
                    catalog.schema(kind).get("readOnlyProperties", ()),
                )
                == record["arnFormal"]
            )
    if (
        record["localArn"] in {"named", "generated-id"}
        and kind not in catalog.api_schemas
    ):
        fields, template, _ = ARN_SHAPES[kind]
        fields = list(fields) if isinstance(fields, dict) else [fields]
        assert set(fields) <= set(record["identifiers"])
        assert record["scope"] == [
            name
            for name in ("partition", "account", "region")
            if "{" + name + "}" in template
        ]
        generated = any(
            "/properties/" + field.replace(".", "/")
            in catalog.schema(kind).get("readOnlyProperties", ())
            for field in fields
        )
        assert generated == (record["localArn"] == "generated-id")
    assert record["reason"] and record["refStatus"]


@pytest.mark.parametrize(
    "root,style",
    [
        (root, style)
        for root, style in POLICY_FORMATS.items()
        if style in {"statement", "wrapped-statement"}
    ],
)
def test_source_vpc_policy_contracts(root, style):
    wrapper = "/PolicyDocument" if style == "wrapped-statement" else ""
    for statement in ("Statement", "Statement/0"):
        for value in ("", "/0"):
            pointer = (
                wrapper
                + "/"
                + statement
                + "/Condition/StringEquals/aws:SourceVpc"
                + value
            )
            field = receiving_property(root, pointer)
            assert (REFERENCES.import_targets(field) or {}) == {"EC2.VPC": ("VpcId",)}
            assert not (
                REFERENCES.import_targets(
                    field.replace("aws:SourceVpc", "aws:SourceArn")
                )
                or {}
            )
            assert not (
                REFERENCES.import_targets(field.replace("StringEquals", "StringLike"))
                or {}
            )


@pytest.mark.parametrize(
    "producer,attribute,valid",
    [
        ("EC2.VPC", "VpcId", True),
        ("KMS.Key", "Arn", False),
        ("EC2.Subnet", "SubnetId", False),
        ("EC2.VPC", "UnknownAttribute", False),
    ],
)
def test_source_vpc_type_and_comparison(models, producer, attribute, valid):
    resource(models, "producer", producer, attribute=attribute)
    resource(models, "receiver", "IAM.ManagedPolicy", attribute="Name")
    field = "IAM.ManagedPolicy.PolicyDocument.Statement[].Condition.StringEquals.aws:SourceVpc"
    path = field.removeprefix("IAM.ManagedPolicy.")
    resolver = Resolver(models)
    symbol = ResourceReference(
        {"$resource": ["producer", "001"], "$attribute": attribute}
    )
    inputs = comparison(models, ("producer", "receiver"))
    if valid:
        resolver.validate_attribute(producer, attribute, field=field)
        assert (
            inputs.desired_reference("receiver", symbol, "IAM.ManagedPolicy", path)
            == symbol
        )
        assert inputs.reference_same(symbol, symbol, "IAM.ManagedPolicy", path) is True
    else:
        with pytest.raises(ValueError):
            resolver.validate_attribute(producer, attribute, field=field)
        with pytest.raises(Blocked):
            inputs.desired_reference("receiver", symbol, "IAM.ManagedPolicy", path)
        assert inputs.reference_same(symbol, symbol, "IAM.ManagedPolicy", path) is None


def test_missing_policy_producer_is_uncompared(models):
    resource(models, "receiver", "IAM.ManagedPolicy", attribute="Name")
    inputs = comparison(models, ("receiver",))
    symbol = ResourceReference({"$resource": ["missing", "001"], "$attribute": "VpcId"})
    path = "PolicyDocument.Statement[].Condition.StringEquals.aws:SourceVpc"
    assert inputs.reference_same(symbol, symbol, "IAM.ManagedPolicy", path) is None


def test_unknown_policy_condition_is_not_matched(models):
    resource(models, "producer", "EC2.VPC", attribute="VpcId")
    resource(models, "receiver", "IAM.ManagedPolicy", attribute="Name")
    inputs = comparison(models, ("producer", "receiver"))
    symbol = ResourceReference(
        {"$resource": ["producer", "001"], "$attribute": "VpcId"}
    )
    for path in (
        "PolicyDocument.Statement[].Condition.StringEquals.aws:SourceArn",
        "PolicyDocument.Statement[].Condition.StringLike.aws:SourceVpc",
    ):
        with pytest.raises(Blocked):
            inputs.desired_reference("receiver", symbol, "IAM.ManagedPolicy", path)
        assert inputs.reference_same(symbol, symbol, "IAM.ManagedPolicy", path) is None


@pytest.mark.parametrize(
    "observed,category", [("vpc-12345678", "deferred"), ("PENDING_DEPLOY", "excluded")]
)
@pytest.mark.parametrize("receiver_kind", ["IAM.ManagedPolicy", "EC2.VPCEndpoint"])
def test_source_vpc_policy_document_import(models, observed, category, receiver_kind):
    scope, source = resource(
        models, "producer", "EC2.VPC", attribute="VpcId", observed=observed
    )
    source["desired.resource.001.resourceMode"] = "IMPORT"
    save(scope, source)
    scope, receiver = resource(models, "receiver", receiver_kind, attribute="Name")
    document = {
        "Statement": [
            {
                "Condition": {
                    "StringEquals": {"aws:SourceVpc": reference("EC2_VPC_001", "VpcId")}
                }
            }
        ]
    }
    receiver.update(
        {
            "desired.row.001-002.property": receiver_kind + ".PolicyDocument",
            "desired.row.001-002.value": "`" + json.dumps(document) + "`",
            "desired.row.001-002.comment": "policy",
        }
    )
    save(scope, receiver)
    inputs = comparison(models, ("producer", "receiver"))
    row = dict(entries(receiver, "desired.row."))["001-002"]
    prepared = inputs.prepare_value("receiver", row, receiver_kind, row_id="001-002")
    assert len(prepared.failures) == 1
    path, pointer, error = prepared.failures[0]
    assert path == "PolicyDocument.Statement[].Condition.StringEquals.aws:SourceVpc"
    assert pointer == "/Statement/0/Condition/StringEquals/aws:SourceVpc"
    assert failure_category(error) == category
    assert error.iac_cause["phase"] == (
        "awaiting_handoff" if category == "deferred" else "pending_deploy"
    )


@pytest.mark.parametrize(
    "kind,path",
    [
        ("ECS.TaskDefinition", "ContainerDefinitions[].Secrets[].ValueFrom"),
        ("Organizations.Policy", "Content.Service.Resource"),
    ],
)
def test_unproven_documents_are_not_matched(models, kind, path):
    resource(models, "producer", "SecretsManager.Secret", attribute="Id")
    resource(models, "receiver", kind, attribute="Name")
    inputs = comparison(models, ("producer", "receiver"))
    symbol = ResourceReference({"$resource": ["producer", "001"], "$attribute": "Id"})
    with pytest.raises(Blocked):
        inputs.desired_reference("receiver", symbol, kind, path)
    assert inputs.reference_same(symbol, symbol, kind, path) is None


@pytest.mark.parametrize(
    "observed,category,phase",
    [
        ("vpc-12345678", "deferred", "awaiting_handoff"),
        ("PENDING_DEPLOY", "excluded", "pending_deploy"),
    ],
)
@pytest.mark.parametrize("receiver_kind", ["IAM.ManagedPolicy", "EC2.VPCEndpoint"])
def test_source_vpc_import_waits(models, observed, category, phase, receiver_kind):
    scope, values = resource(
        models, "producer", "EC2.VPC", attribute="VpcId", observed=observed
    )
    values["desired.resource.001.resourceMode"] = "IMPORT"
    save(scope, values)
    resource(models, "receiver", receiver_kind, attribute="Name")
    inputs = comparison(models, ("producer", "receiver"))
    symbol = ResourceReference(
        {"$resource": ["producer", "001"], "$attribute": "VpcId"}
    )
    path = "PolicyDocument.Statement[].Condition.StringEquals.aws:SourceVpc"
    with pytest.raises(Blocked) as caught:
        inputs.desired_reference("receiver", symbol, receiver_kind, path)
    assert failure_category(caught.value) == category
    assert caught.value.iac_cause["phase"] == phase


@pytest.mark.parametrize(
    "kind,path",
    [
        ("ECS.TaskDefinition", "TaskRoleArn"),
        ("ECS.TaskDefinition", "ExecutionRoleArn"),
        ("Route53.HostedZone", "QueryLoggingConfig.CloudWatchLogsLogGroupArn"),
        ("Scheduler.Schedule", "Target.RoleArn"),
        ("ApiGatewayV2.Stage", "AccessLogSettings.DestinationArn"),
        ("Lambda.Function", "Role"),
    ],
)
def test_invalid_producer_cannot_match_itself(models, kind, path):
    resource(models, "producer", "S3.Bucket", attribute="Arn")
    resource(models, "receiver", kind, attribute="Name")
    inputs = comparison(models, ("producer", "receiver"))
    symbol = ResourceReference({"$resource": ["producer", "001"], "$attribute": "Arn"})
    for value in (symbol, Expression("Join", ["", [symbol]])):
        assert inputs.reference_decision(value, value, kind, path).equal is None


@pytest.mark.parametrize(
    "prop,producer,attribute",
    [
        ("S3.Bucket.ReplicationConfiguration.Role", "IAM.Role", "Arn"),
        (
            "S3.Bucket.ReplicationConfiguration.Rules[].Destination.Bucket",
            "S3.Bucket",
            "Arn",
        ),
        (
            "S3.Bucket.ReplicationConfiguration.Rules[].Destination.EncryptionConfiguration.ReplicaKmsKeyID",
            "KMS.Key",
            "Arn",
        ),
        ("Glue.Crawler.Role", "IAM.Role", "RoleName"),
        ("RDS.DBInstance.DBSubnetGroupName", "RDS.DBSubnetGroup", "DBSubnetGroupName"),
        ("SageMaker.Domain.VpcId", "EC2.VPC", "VpcId"),
        ("NetworkFirewall.Firewall.VpcId", "EC2.VPC", "VpcId"),
        ("ECS.TaskDefinition.TaskRoleArn", "IAM.Role", "Arn"),
        ("ECS.TaskDefinition.ExecutionRoleArn", "IAM.Role", "Arn"),
        (
            "Route53.HostedZone.QueryLoggingConfig.CloudWatchLogsLogGroupArn",
            "Logs.LogGroup",
            "Arn",
        ),
        ("Scheduler.Schedule.Target.RoleArn", "IAM.Role", "Arn"),
        ("ApiGatewayV2.Stage.AccessLogSettings.DestinationArn", "Logs.LogGroup", "Arn"),
        ("CodeBuild.Project.EncryptionKey", "KMS.Key", "Arn"),
    ],
)
def test_missing_receiving_contracts(prop, producer, attribute):
    assert attribute in (REFERENCES.import_targets(prop) or {}).get(producer, ())


def test_uncontracted_scalar_reference_is_unproven(models):
    resource(models, "producer", "S3.Bucket", attribute="Arn")
    resource(models, "receiver", "Lambda.Function", attribute="Name")
    inputs = comparison(models, ("producer", "receiver"))
    symbol = ResourceReference({"$resource": ["producer", "001"], "$attribute": "Arn"})
    for value in (
        symbol,
        Expression("Join", ["", [symbol]]),
        Expression("Sub", ["${Value}", {"Value": symbol}]),
        Expression("Select", [0, [symbol]]),
    ):
        assert (
            inputs.reference_decision(
                value, value, "Lambda.Function", "Description"
            ).equal
            is not True
        )


def test_kms_expression_respects_producer_contract(models):
    resource(models, "producer", "KMS.Key", attribute="Arn")
    resource(models, "receiver", "Glue.SecurityConfiguration", attribute="Name")
    inputs = comparison(models, ("producer", "receiver"))
    symbol = ResourceReference({"$resource": ["producer", "001"], "$attribute": "Arn"})
    path = "EncryptionConfiguration.CloudWatchEncryption.KmsKeyArn"
    for value in (symbol, Expression("Join", ["", [symbol]])):
        assert (
            inputs.reference_decision(
                value, value, "Glue.SecurityConfiguration", path
            ).equal
            is not True
        )


@pytest.mark.parametrize(
    "producer,attribute", [("S3.Bucket", "Arn"), ("EC2.VPCEndpoint", "VpcEndpointId")]
)
def test_route53_export_cannot_authorize_wrong_producer(models, producer, attribute):
    resource(models, "producer", producer, attribute=attribute)
    resource(models, "receiver", "Route53.RecordSet", attribute="Name")
    inputs = comparison(models, ("producer", "receiver"))
    symbol = ResourceReference(
        {"$resource": ["producer", "001"], "$attribute": attribute}
    )
    origin = {
        "export_name": "Dns",
        "export_stack": "producer",
        "unproven": "Select bounds are unproven",
    }
    value = Expression("Join", ["", [symbol]], export_origins=(origin,))
    assert (
        inputs.reference_decision(
            value, value, "Route53.RecordSet", "AliasTarget.DNSName"
        ).equal
        is not True
    )


@pytest.mark.parametrize("producer_kind", ["Glue.Connection", "S3.Bucket"])
def test_lakeformation_typed_producer_arn(models, producer_kind):
    resource(models, "producer", producer_kind, attribute="Name")
    scope, receiver = resource(
        models, "receiver", "LakeFormation.Resource", attribute="Name"
    )
    receiver.update(
        {
            "desired.row.001-002.property": "LakeFormation.Resource.ResourceArn",
            "desired.row.001-002.value": "`"
            + json.dumps(reference(producer_kind.replace(".", "_") + "_001", "Arn"))
            + "`",
            "desired.row.001-002.comment": "synthetic",
        }
    )
    save(scope, receiver)
    inputs = comparison(models, ("producer", "receiver"))
    row = dict(entries(receiver, "desired.row."))["001-002"]
    value = inputs.prepare_value(
        "receiver", row, "LakeFormation.Resource", row_id="001-002"
    ).require_value()
    assert value["$attribute"] == REFERENCES.formal_attribute(producer_kind, "Arn")


def test_invalid_expression_producer_cannot_match(models):
    resource(models, "producer", "S3.Bucket", attribute="BucketName")
    inputs = comparison(models, ("producer",))
    symbol = ResourceReference({"$resource": ["producer", "001"], "$attribute": "Arn"})
    expression = Expression("Join", ["", [symbol]])
    assert (
        inputs.reference_decision(
            expression, expression, "Lambda.Function", "Role"
        ).equal
        is not True
    )


ELEMENT_CONTRACTS = [
    "DynamoDB.Table.SSESpecification.KMSMasterKeyId",
    "KMS.Alias.TargetKeyId",
    "CloudTrail.Trail.KMSKeyId",
    "CloudTrail.Trail.CloudWatchLogsRoleArn",
    "CloudTrail.Trail.CloudWatchLogsLogGroupArn",
    "Athena.WorkGroup.WorkGroupConfiguration.ResultConfiguration.EncryptionConfiguration.KmsKey",
    "ECR.Repository.EncryptionConfiguration.KmsKey",
    "S3.Bucket.BucketEncryption.ServerSideEncryptionConfiguration[].ServerSideEncryptionByDefault.KMSMasterKeyID",
    "Config.ConfigurationRecorder.RoleARN",
    "GuardDuty.MalwareProtectionPlan.Role",
    "KinesisFirehose.DeliveryStream.DeliveryStreamEncryptionConfigurationInput.KeyARN",
    "KinesisFirehose.DeliveryStream.S3DestinationConfiguration.BucketARN",
    "KinesisFirehose.DeliveryStream.S3DestinationConfiguration.RoleARN",
    "KinesisFirehose.DeliveryStream.ExtendedS3DestinationConfiguration.BucketARN",
    "KinesisFirehose.DeliveryStream.ExtendedS3DestinationConfiguration.RoleARN",
    "LakeFormation.Resource.ResourceArn",
    "LakeFormation.Resource.RoleArn",
    "Lambda.Function.Role",
    "Lambda.Function.KmsKeyArn",
    "CodeBuild.Project.ServiceRole",
    "CodePipeline.Pipeline.RoleArn",
    "Logs.LogGroup.KmsKeyId",
    "Glue.SecurityConfiguration.EncryptionConfiguration.S3Encryptions[].KmsKeyArn",
    "Glue.SecurityConfiguration.EncryptionConfiguration.CloudWatchEncryption.KmsKeyArn",
    "ApiGatewayV2.VpcLink.SubnetIds[]",
    "CodeBuild.Project.VpcConfig.Subnets",
    "EC2.TransitGatewayVpcAttachment.SubnetIds",
    "EC2.VPCEndpoint.SubnetIds",
    "ECS.CapacityProvider.ManagedInstancesProvider.InstanceLaunchTemplate.NetworkConfiguration.Subnets[]",
    "ECS.Service.NetworkConfiguration.AwsvpcConfiguration.Subnets[]",
    "ElasticLoadBalancingV2.LoadBalancer.Subnets[]",
    "Lambda.Function.VpcConfig.SubnetIds",
    "MWAA.Environment.NetworkConfiguration.SubnetIds",
    "QuickSight.VPCConnection.SubnetIds",
    "RDS.DBProxy.VpcSubnetIds[]",
    "RDS.DBProxyEndpoint.VpcSubnetIds[]",
    "RDS.DBSubnetGroup.SubnetIds[]",
    "SageMaker.Domain.SubnetIds[]",
    "Scheduler.Schedule.Target.EcsParameters.NetworkConfiguration.AwsvpcConfiguration.Subnets[]",
    "SecretsManager.RotationSchedule.HostedRotationLambda.VpcSubnetIds",
    "CodeBuild.Project.VpcConfig.SecurityGroupIds",
]


@pytest.mark.parametrize("prop", ELEMENT_CONTRACTS)
def test_explicit_contract_preparation(models, prop):
    declared = REFERENCES.import_targets(prop) or {}
    producer = next(iter(declared))
    forms = declared[producer]
    producer_scope, producer_values = resource_values(
        models, "producer", producer, attribute=forms[0]
    )
    write(producer_scope, producer_values)
    kind = ".".join(prop.split(".")[:2])
    scope, receiver = resource_values(models, "receiver", kind, attribute="Name")
    receiver.update(
        {
            "desired.row.001-002.property": prop,
            "desired.row.001-002.value": "`"
            + json.dumps(
                [reference(producer.replace(".", "_") + "_001", forms[0])]
                if DesignSchemaCatalog(models)
                .property_schema(kind, prop.removeprefix(kind + "."))
                .get("type")
                == "array"
                else reference(producer.replace(".", "_") + "_001", forms[0])
            )
            + "`",
            "desired.row.001-002.comment": "synthetic",
        }
    )
    write(scope, receiver)
    inputs = comparison(models, ("producer", "receiver"))
    row = dict(entries(receiver, "desired.row."))["001-002"]
    prepared = inputs.prepare_value("receiver", row, kind, row_id="001-002")
    if prepared.error is not None:
        assert len(forms) > 1 and "selection is unproven" in str(prepared.error)
        return
    value = prepared.require_value()
    if isinstance(value, list):
        value = value[0]
    if isinstance(value, Expression):
        value = value.operands[1][0]
    assert value["$attribute"] in {
        REFERENCES.formal_attribute(producer, form) for form in forms
    }


@pytest.mark.parametrize("prop", ELEMENT_CONTRACTS)
def test_explicit_contract_rejects_wrong_producer(models, prop):
    declared = REFERENCES.import_targets(prop) or {}
    wrong = next(
        kind for kind in ("S3.Bucket", "IAM.Role", "EC2.VPC") if kind not in declared
    )
    producer_scope, producer_values = resource_values(
        models, "producer", wrong, attribute="Name"
    )
    write(producer_scope, producer_values)
    kind = ".".join(prop.split(".")[:2])
    scope, receiver = resource_values(models, "receiver", kind, attribute="Name")
    receiver.update(
        {
            "desired.row.001-002.property": prop,
            "desired.row.001-002.value": "`"
            + json.dumps(reference(wrong.replace(".", "_") + "_001", "Arn"))
            + "`",
            "desired.row.001-002.comment": "synthetic",
        }
    )
    write(scope, receiver)
    inputs = comparison(models, ("producer", "receiver"))
    row = dict(entries(receiver, "desired.row."))["001-002"]
    value = inputs.prepare_value(
        "receiver", row, kind, row_id="001-002"
    ).require_value()
    TestCase().assertIsNot(
        inputs.reference_decision(
            value, value, kind, prop.removeprefix(kind + ".")
        ).equal,
        True,
    )


def test_role_formats_and_expression_producer(models):
    resource(models, "producer", "IAM.Role", attribute="RoleName")
    inputs = comparison(models, ("producer",))
    name = ResourceReference(
        {"$resource": ["producer", "001"], "$attribute": "RoleName"}
    )
    arn = ResourceReference({"$resource": ["producer", "001"], "$attribute": "Arn"})
    for value in (name, Expression("Join", ["", [name]])):
        assert (
            inputs.reference_decision(
                value, value, "ECS.TaskDefinition", "TaskRoleArn"
            ).equal
            is True
        )
        assert (
            inputs.reference_decision(
                value, value, "ECS.TaskDefinition", "ExecutionRoleArn"
            ).equal
            is not True
        )
        assert (
            inputs.reference_decision(
                value, value, "S3.Bucket", "ReplicationConfiguration.Role"
            ).equal
            is not True
        )
    for value in (arn, Expression("Join", ["", [arn]])):
        assert (
            inputs.reference_decision(value, value, "Lambda.Function", "Role").equal
            is True
        )


def test_route53_query_logging_rejects_log_group_getatt_with_suffix(models):
    resource(models, "producer", "Logs.LogGroup", attribute="LogGroupName")
    inputs = comparison(models, ("producer",))
    symbol = ResourceReference({"$resource": ["producer", "001"], "$attribute": "Arn"})
    assert (
        inputs.reference_decision(
            symbol,
            symbol,
            "Route53.HostedZone",
            "QueryLoggingConfig.CloudWatchLogsLogGroupArn",
        ).equal
        is not True
    )


@pytest.mark.parametrize(
    "prefix", ["AssumeRolePolicyDocument", "Policies[].PolicyDocument"]
)
@pytest.mark.parametrize(
    "operator,key,producer",
    [
        ("ArnEquals", "aws:SourceArn", "S3.Bucket"),
        ("ArnEquals", "aws:SourceArn", "SecretsManager.Secret"),
        ("ArnEquals", "aws:SourceArn", "DataZone.Domain"),
        ("ArnLike", "aws:SourceArn", "S3.Bucket"),
        ("ArnLike", "aws:SourceArn", "SecretsManager.Secret"),
        ("StringEquals", "kms:EncryptionContext:aws:s3:arn", "S3.Bucket"),
        ("StringEquals", "kms:EncryptionContext:SecretARN", "SecretsManager.Secret"),
        ("StringLike", "kms:EncryptionContext:SecretARN", "SecretsManager.Secret"),
    ],
)
def test_iam_condition_arn_contract_and_comparison(
    models, prefix, operator, key, producer
):
    resource(models, "producer", producer, attribute="Arn")
    resource(models, "receiver", "IAM.Role", attribute="Name")
    value = reference(producer.replace(".", "_") + "_001", "Arn")
    resolver = Resolver(models)
    inputs = comparison(models, ("producer", "receiver"))
    symbol = ResourceReference(
        {
            "$resource": ["producer", "001"],
            "$attribute": REFERENCES.formal_attribute(producer, "Arn"),
        }
    )
    for statement in ("Statement", "Statement[]"):
        for suffix in ("", "[]"):
            condition = {operator: {key: [value] if suffix else value}}
            statement_value = {"Condition": condition}
            document = {
                "Statement": [statement_value] if "[]" in statement else statement_value
            }
            root = "IAM.Role.Policies" if "[]" in prefix else "IAM.Role." + prefix
            payload = [{"PolicyDocument": document}] if "[]" in prefix else document
            (node,) = nodes(payload)
            pointer = node.pointer
            field = receiving_property(root, pointer)
            path = field.removeprefix("IAM.Role.")
            expected = (
                {"S3.Bucket": ("Arn",), "SecretsManager.Secret": ("Arn",)}
                if operator.startswith("Arn")
                else {producer: ("Arn",)}
            )
            if operator == "ArnEquals":
                expected["DataZone.Domain"] = ("Arn",)
            assert (REFERENCES.import_targets(field) or {}) == expected
            resolver.validate_attribute(producer, "Arn", field=field)
            assert (
                inputs.desired_reference("receiver", symbol, "IAM.Role", path) == symbol
            )
            assert inputs.reference_same(symbol, symbol, "IAM.Role", path) is True
            for bad_kind, bad_attribute in (("EC2.VPC", "VpcId"), (producer, "Name")):
                with pytest.raises(ValueError):
                    resolver.validate_attribute(bad_kind, bad_attribute, field=field)
            assert not (REFERENCES.import_targets(field.replace(key, "unknown")) or {})
            assert not (
                REFERENCES.import_targets(field.replace(key, key.rsplit(":", 1)[0]))
                or {}
            )
            assert not (
                REFERENCES.import_targets(field.replace(key, key + ":extra")) or {}
            )
            assert not (
                REFERENCES.import_targets(field.replace(operator, "UnknownOperator"))
                or {}
            )


@pytest.mark.parametrize("operator", ["StringEquals", "StringLike"])
def test_kms_key_policy_secret_arn_contract_and_comparison(models, operator):
    kind = "KMS.Key"
    producer = "SecretsManager.Secret"
    resource(models, "producer", producer, attribute="Id")
    resolver = Resolver(models)
    inputs = comparison(models, ("producer",))
    secret = ResourceReference({"$resource": ["producer", "001"], "$attribute": "Id"})
    key = f"Condition.{operator}.kms:EncryptionContext:SecretARN"
    for statement in ("Statement", "Statement[]"):
        for values in ("", "[]"):
            path = f"KeyPolicy.{statement}.{key}{values}"
            field = f"{kind}.{path}"
            assert REFERENCES.import_targets(field) == {producer: ("Arn",)}
            resolver.validate_attribute(producer, "Id", field=field)
            assert inputs.reference_same(secret, secret, kind, path) is True
            for bad_kind, bad_attribute in (("S3.Bucket", "Arn"), (producer, "Name")):
                with pytest.raises(ValueError):
                    resolver.validate_attribute(bad_kind, bad_attribute, field=field)
            assert (
                REFERENCES.import_targets(field.replace("SecretARN", "SecretVersionId"))
                is None
            )


def test_sqs_eventbridge_source_arn_contract_is_narrow(models):
    resolver = Resolver(models)
    prefix = "SQS.QueuePolicy.PolicyDocument.Statement"
    for statement in ("", "[]"):
        for values in ("", "[]"):
            field = prefix + statement + ".Condition.ArnEquals.aws:SourceArn" + values
            assert (REFERENCES.import_targets(field) or {}) == {"Events.Rule": ("Arn",)}
            resolver.validate_attribute("Events.Rule", "Arn", field=field)
            for kind, attribute in (("S3.Bucket", "Arn"), ("Events.Rule", "Name")):
                with pytest.raises(ValueError):
                    resolver.validate_attribute(kind, attribute, field=field)
            assert not (
                REFERENCES.import_targets(field.replace("ArnEquals", "ArnLike")) or {}
            )
            assert not (
                REFERENCES.import_targets(
                    field.replace("aws:SourceArn", "aws:SourceAccount")
                )
                or {}
            )
            assert not (
                REFERENCES.import_targets(field.replace("SQS.QueuePolicy", "SQS.Queue"))
                or {}
            )


def test_iam_condition_document_generation(models):
    key = "aws:SourceArn"
    payload = {
        "Statement": [
            {"Condition": {"ArnEquals": {key: [reference("S3_Bucket_001", "Arn")]}}}
        ]
    }
    _, _, scope, values = prepare(
        models, "IAM.Role", "AssumeRolePolicyDocument", payload
    )
    resource(
        models,
        "producer",
        "S3.Bucket",
        attribute="BucketName",
        observed="fixture-bucket",
    )
    values["desired.row.001-001.property"] = "IAM.Role.RoleName"
    values["desired.row.001-001.value"] = "`fixture`"
    values["desired.row.001-002.value"] = "[Policy](receiver/policy.json)"
    values["desired.row.001-002.document"] = json.dumps(payload)
    save(scope, values)
    warnings = []
    path = models / "docs/designs/qa/team/receiver.md"
    artifacts = generate_files(path, values, models, warnings=warnings)
    assert not warnings, warnings
    document = collapsed_json(artifacts[path])
    assert document["Statement"][0]["Condition"]["ArnEquals"][key] == [
        "arn:aws:s3:::fixture-bucket"
    ]
    field = receiving_property(
        "IAM.Role.AssumeRolePolicyDocument",
        "/Statement/0/Condition/ArnEquals/" + key + "/0",
    )
    resolved = resolve(
        parse(payload["Statement"][0]["Condition"]["ArnEquals"][key][0]),
        scope,
        Resolver(models),
        field=field,
    )
    assert resolved[3] == "Arn"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
