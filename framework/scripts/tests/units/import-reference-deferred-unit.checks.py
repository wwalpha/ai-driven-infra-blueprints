"""The shared exception/cause/category contract; callers test their own propagation."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from unittest import TestCase

import pytest
from comparison.deferral import (
    CATEGORIES,
    DesiredPendingDeployExcluded,
    ImportReferenceDeferred,
    defer_import_reference,
    failure_category,
    validate_cause,
)
from comparison.values import desired_value
from issues.aggregate import iac_summary
from support.model_reference_fixtures import reference
from support.pytest_cli import run
from support.reference_evidence_shared import fixture, resource, setting
from support.reference_evidence_shared import offline as offline
from support.regression_cases import case_ids
from utils.cloudformation.inputs import Blocked

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


def normal_wait_case(case):
    data = case["data"]
    error = ImportReferenceDeferred(data["phase"], **data["producer"])
    TestCase().assertIsInstance(error, Blocked)
    TestCase().assertEqual(failure_category(error), data["category"])
    validate_cause(error.iac_cause)
    return {
        "category": failure_category(error),
        "cause": error.iac_cause,
        "message": str(error),
    }


@pytest.mark.parametrize("case_id", case_ids("import_reference_deferred"))
def test_normal_wait(case_runner, case_id):
    case_runner.run("import_reference_deferred", case_id, normal_wait_case)


def test_other_failures_are_not_normal_waits():
    for error in (Blocked("comparison deferred"), KeyError("IMPORT reference")):
        assert failure_category(error) == "uncompared"
    for error in (ValueError(), TypeError(), OSError(), ImportError(), IndexError()):
        assert failure_category(error) == "error"
    assert len(CATEGORIES) == len(set(CATEGORIES)) == 6
    with pytest.raises(ValueError, match="phase"):
        ImportReferenceDeferred(
            "unknown", "vpc", "004", "EC2.Subnet", "SubnetId", "consumer"
        )
    for cause in (
        None,
        {},
        {"kind": "import-reference-deferred", "phase": "unobserved"},
    ):
        with pytest.raises(ValueError, match="cause"):
            validate_cause(cause)


@pytest.mark.parametrize("raw", ["PENDING_DEPLOY", "`PENDING_DEPLOY`"])
def test_direct_pending_deploy_cause(raw):
    prop = "Route53.RecordSet.AliasTarget.DNSName"
    prepared = desired_value(
        "route53",
        {"property": prop, "value": raw},
        "Route53.RecordSet",
        local_comparison=True,
        desired_reference=Mock(),
        property_schema=Mock(),
        evaluate=Mock(),
        model_path=Path("synthetic.properties"),
    )
    error = prepared.error
    assert isinstance(error, DesiredPendingDeployExcluded)
    assert isinstance(error, Blocked) and not isinstance(error, ImportReferenceDeferred)
    assert failure_category(error) == "excluded"
    assert error.iac_cause == dict(
        kind="desired-value-excluded",
        phase="pending_deploy",
        consumer_property=prop,
    )
    validate_cause(error.iac_cause)


@pytest.mark.parametrize("fault", ["phase", "missing", "empty", "type", "extra"])
def test_direct_pending_deploy_cause_schema(fault):
    cause = DesiredPendingDeployExcluded(
        "Route53.RecordSet.AliasTarget.DNSName"
    ).iac_cause
    if fault == "phase":
        cause["phase"] = "unobserved"
    elif fault == "missing":
        del cause["consumer_property"]
    elif fault == "empty":
        cause["consumer_property"] = " "
    elif fault == "type":
        cause["consumer_property"] = []
    else:
        cause["producer"] = {}
    with pytest.raises(ValueError, match="cause"):
        validate_cause(cause)


def test_pending_deploy_in_document_is_unchanged():
    prepared = desired_value(
        "route53",
        {
            "property": "Route53.RecordSet.AliasTarget",
            "value": "ignored",
            "document": '{"DNSName":"PENDING_DEPLOY"}',
        },
        "Route53.RecordSet",
        local_comparison=True,
        desired_reference=Mock(),
        property_schema=Mock(),
        evaluate=Mock(),
        model_path=Path("/synthetic/model/dev/team/route53.properties"),
    )
    assert prepared.require_value() == {"DNSName": "PENDING_DEPLOY"}


@pytest.mark.parametrize(
    "observed,phase",
    [
        (None, "unobserved"),
        ("PENDING_DEPLOY", "pending_deploy"),
        ("valid-id", "awaiting_handoff"),
    ],
)
def test_phase_selection_uses_authoritative_observations(observed, phase):
    authority = (
        {} if observed is None else {"observed.row.004-001.value": "`" + observed + "`"}
    )
    inputs = SimpleNamespace(
        local_comparison=True,
        rows={"vpc": {"004": [("004-001", {"property": "Test.Resource.Id"})]}},
        models={"vpc": SimpleNamespace(authoritative=authority)},
        catalog=Mock(),
    )
    inputs.catalog.property_schema.return_value = {"type": "string"}
    inputs.catalog.literal_errors.return_value = []
    symbol = {"$resource": ["vpc", "004"], "$attribute": "Id"}
    producer = {"resourceType": "Test.Resource", "resourceMode": "IMPORT"}
    consumer_property = "Consumer.Resource.Reference"
    with pytest.raises(ImportReferenceDeferred) as failure:
        defer_import_reference(inputs, symbol, producer, consumer_property)
    assert failure.value.iac_cause["phase"] == phase
    assert inputs.catalog.literal_errors.call_count == (
        1 if phase == "awaiting_handoff" else 0
    )

    for identifier_rows in ([], inputs.rows["vpc"]["004"] * 2):
        inputs.rows["vpc"]["004"] = [
            ("004-002", {"property": "Test.Resource.Name"})
        ] + identifier_rows
        with pytest.raises(Blocked) as failure:
            defer_import_reference(inputs, symbol, producer, consumer_property)
        category = failure_category(failure.value)
        assert category == "uncompared"
        report = iac_summary(
            [
                dict(
                    category=category,
                    service="consumer",
                    resource="001",
                    property=consumer_property,
                    reason=str(failure.value),
                )
            ],
            "fixture",
            "team",
            ["consumer"],
        )
        assert report["records"]["deferred"] == 0
        assert report["records"]["uncompared"] == 1
        assert report["categories"]["比較未完了"] == 1
        assert report["issue_count"] == 1


@pytest.mark.parametrize(
    "kind,attribute",
    [("SecretsManager.Secret", "Id"), ("CodeCommit.Repository", "RepositoryId")],
)
def test_hidden_generated_output_defers_without_identifier_row(kind, attribute):
    inputs = SimpleNamespace(
        local_comparison=True,
        rows={"producer": {"001": []}},
        models={"producer": SimpleNamespace(authoritative={})},
        catalog=Mock(),
    )
    inputs.catalog.schema.return_value = {
        "readOnlyProperties": ["/properties/" + attribute]
    }
    symbol = {"$resource": ["producer", "001"], "$attribute": attribute}
    with pytest.raises(ImportReferenceDeferred) as failure:
        defer_import_reference(
            inputs, symbol, {"resourceType": kind}, "Consumer.Resource.Value"
        )
    assert failure.value.iac_cause["phase"] == "unobserved"
    inputs.catalog.schema.return_value = {"readOnlyProperties": []}
    with pytest.raises(Blocked) as failure:
        defer_import_reference(
            inputs, symbol, {"resourceType": kind}, "Consumer.Resource.Value"
        )
    assert failure_category(failure.value) == "uncompared"


def import_network(kind, attribute, identifiers):
    """Formal receivers with unrelated Parameter names and distinct IMPORT producers."""
    comparison = fixture()
    document, parameters, pseudo = comparison.stack_inputs["producer"]
    document["Parameters"] = {}
    document["Conditions"] = {"Skip": {"Fn::Equals": ["x", "y"]}}
    pseudo["AWS::NoValue"] = {"$noValue": True}
    desired = []
    for index, value in enumerate(identifiers, 1):
        identity = f"{index:03}"
        resource(
            comparison,
            "network",
            identity,
            kind,
            "External" + identity,
            [(attribute, "PENDING_DEPLOY", value)],
        )
        comparison.resources["network"][identity]["resourceMode"] = "IMPORT"
        model = comparison.models["network"]
        for mapping in (model.values, model.authoritative):
            mapping["desired.resource." + identity + ".resourceMode"] = "IMPORT"
        desired.append(reference(kind.replace(".", "_") + "_" + identity, attribute))
        document["Parameters"]["P" + str(index)] = {"Type": "String"}
        parameters["P" + str(index)] = value
    return comparison, desired


@pytest.mark.parametrize(
    "kind,attribute,prop,prefix",
    [
        ("EC2.Subnet", "SubnetId", "SubnetIds", "subnet"),
        ("EC2.RouteTable", "RouteTableId", "RouteTableIds", "rtb"),
    ],
)
@pytest.mark.parametrize(
    "keys,expected",
    [
        (["P1", "P2"], "matched"),
        (["P2", "P1"], "difference"),
        (["P1", "P1"], "difference"),
        (["P1"], "difference"),
        (["P1", "P2", "P2"], "difference"),
    ],
)
def test_active_array_parameters(kind, attribute, prop, prefix, keys, expected):
    """NoValue is removed before ordered membership and multiplicity checks."""
    comparison, desired = import_network(
        kind, attribute, [prefix + "-12345678", prefix + "-87654321"]
    )
    actual = [
        {"Fn::If": ["Skip", {"Ref": "P2"}, {"Ref": "AWS::NoValue"}]},
        *[{"Ref": key} for key in keys],
    ]
    records = setting(comparison, "EC2.VPCEndpoint", prop, desired, actual)
    assert [r["category"] for r in records] == [expected], records


@pytest.mark.parametrize(
    "first,expected",
    [
        ("subnet-12345678", ["difference", "deferred"]),
        ({"Ref": "P1"}, ["difference"]),
        ({"Ref": "Absent"}, ["uncompared"]),
    ],
)
def test_independent_parameter_difference(first, expected):
    """A literal equal to the observation cannot prove a handoff or hide another mismatch."""
    comparison, desired = import_network(
        "EC2.Subnet", "SubnetId", ["subnet-12345678", "subnet-87654321"]
    )
    records = setting(
        comparison, "EC2.VPCEndpoint", "SubnetIds", desired, [first, {"Ref": "P1"}]
    )
    assert sorted(r["category"] for r in records) == sorted(expected), records


@pytest.mark.parametrize(
    "fault,expected",
    [
        ("ok", "matched"),
        ("wrong", "difference"),
        ("literal", "deferred"),
        ("absent", "uncompared"),
        ("duplicate", "uncompared"),
        ("inactive", "uncompared"),
        ("cycle", "uncompared"),
        ("AWS::Region", "uncompared"),
        ("AWS::AccountId", "uncompared"),
        ("unknown", "uncompared"),
    ],
)
def test_parameter_export_proof(fault, expected):
    """Only one active in-scope Output may supply the actual parameter value."""
    comparison, desired = import_network("EC2.Subnet", "SubnetId", ["subnet-12345678"])
    document, params, pseudo = comparison.stack_inputs["consumer"]
    if fault in ("AWS::AccountId", "AWS::Region"):
        comparison.stack_inputs["consumer"] = (
            document,
            params,
            dict(
                pseudo,
                **{fault: "us-east-1" if fault == "AWS::Region" else "111111111111"},
            ),
        )
    document["Parameters"] = {"P1": {"Type": "String"}}
    params["P1"] = "subnet-87654321" if fault == "wrong" else "subnet-12345678"
    import_value = {"Fn::ImportValue": "network"}
    output = {"Export": {"Name": "network"}, "Value": {"Ref": "P1"}}
    if fault == "literal":
        output["Value"] = params["P1"]
    if fault == "cycle":
        output["Value"] = import_value
    if fault in ("inactive", "unknown"):
        document["Conditions"] = {"Off": {"Fn::Equals": ["x", "y"]}}
        output["Condition"] = "Off" if fault == "inactive" else "Unknown"
    if fault != "absent":
        document["Outputs"]["One"] = output
    if fault == "duplicate":
        document["Outputs"]["Two"] = output
    records = setting(comparison, "EC2.Instance", "SubnetId", desired[0], import_value)
    assert [r["category"] for r in records] == [expected], records


@pytest.mark.parametrize(
    "second,expected",
    [("subnet-87654321", "deferred"), ({"Ref": "Missing"}, "uncompared")],
)
def test_unproven_sibling(second, expected):
    """A matched prefix must not promote the whole array or add a second Issue."""
    comparison, desired = import_network(
        "EC2.Subnet", "SubnetId", ["subnet-12345678", "subnet-87654321"]
    )
    records = setting(
        comparison, "EC2.VPCEndpoint", "SubnetIds", desired, [{"Ref": "P1"}, second]
    )
    assert [r["category"] for r in records] == [expected], records


@pytest.mark.parametrize(
    "observed,expected",
    [
        (None, "deferred"),
        ("PENDING_DEPLOY", "excluded"),
        ("vpc-12345678", "uncompared"),
    ],
)
def test_parameter_does_not_override_observation(observed, expected):
    """Even an active Parameter cannot replace missing, pending or invalid authority."""
    comparison, desired = import_network("EC2.Subnet", "SubnetId", [observed])
    comparison.stack_inputs["producer"][1]["P1"] = "subnet-12345678"
    records = setting(comparison, "EC2.Instance", "SubnetId", desired[0], {"Ref": "P1"})
    assert [r["category"] for r in records] == [expected], records


@pytest.mark.parametrize("selected,expected", [("P1", "difference"), ("P2", "matched")])
def test_active_model_and_template_branches(selected, expected):
    """Both selectors use the Stack condition. An inactive reference proves nothing."""
    comparison, desired = import_network(
        "EC2.Subnet", "SubnetId", ["subnet-12345678", "subnet-87654321"]
    )
    model = {"Fn::If": ["Skip", *desired]}
    actual = {"Fn::If": ["Skip", {"Ref": "Missing"}, {"Ref": selected}]}
    records = setting(comparison, "EC2.Instance", "SubnetId", model, actual)
    assert [r["category"] for r in records] == [expected], records


if __name__ == "__main__":
    raise SystemExit(run(__file__))
