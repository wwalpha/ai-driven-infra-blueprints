"""Endpoint DNS selection proof through real Model preparation and Export evaluation."""

import copy
import json
import sys
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from comparison.methods import compare_values
from comparison.runner import Settings
from design.catalog import DesignSchemaCatalog
from json_intrinsics import project_document
from model.core import entries
from model.projection import document_references, reference_resolver
from model.references import symbolic
from model.sources import Scope, load_model
from services.registry import REGISTRY
from services.route53 import comparison as route53
from support.model_reference_fixtures import (
    FRAMEWORK,
    comparison,
    project,
    reference,
    resource,
    save,
)
from utils.aws_mappings import mapping_alias
from utils.cloudformation.inputs import Blocked
from utils.iac_values import Expression, ResourceReference
from utils.json_format import AwsDocumentError

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


def cached_stack(inputs, unit):
    return inputs.root / "synthetic.yaml", inputs.stack_inputs[unit["name"]]


def extraction(
    logical="Resource001", entry=0, delimiter=":", field=1, attribute="DnsEntries"
):
    return {
        "Fn::Select": [
            field,
            {
                "Fn::Split": [
                    delimiter,
                    {"Fn::Select": [entry, {"Fn::GetAtt": [logical, attribute]}]},
                ]
            },
        ]
    }


def model_selection(entry=0):
    value = extraction(entry=entry)
    value["Fn::Select"][1]["Fn::Split"][1]["Fn::Select"][1] = reference(
        "EC2_VPCEndpoint_001", "DnsEntries"
    )
    return value


def test_model_selection_preserved_before_deploy():
    expression = model_selection()
    document = [expression, expression, {"Ref": "Missing"}]
    warnings = []
    assert project_document(document, warnings=warnings) == document
    assert [warning["pointer"] for warning in warnings] == ["/0", "/1", "/2"]
    for index, warning in enumerate(warnings[:2]):
        assert "EC2_VPCEndpoint_001.DnsEntries" in warning["message"]
        assert f"/{index}/Fn::Select/1/Fn::Split/1/Fn::Select/1" in warning["message"]


def resource_record_errors(catalog, *items):
    return catalog.literal_errors(
        "Route53.RecordSet", "ResourceRecords", json.dumps(items)
    )


def test_alias_hosted_zone_provider_schema():
    catalog = DesignSchemaCatalog(FRAMEWORK)
    kind, path = "Route53.RecordSet", "AliasTarget.HostedZoneId"
    expression = model_selection()
    assert catalog.literal_errors(kind, path, json.dumps(expression))
    expression["Fn::Select"][0] = 0
    assert not catalog.literal_errors(kind, path, json.dumps(expression))
    assert catalog.literal_errors(kind, path, "Z" * 45) == ["length must be <= 44"]


def test_resource_records_provider_schema():
    catalog = DesignSchemaCatalog(FRAMEWORK)
    assert not resource_record_errors(
        catalog, "example.com", model_selection(), model_selection(entry=2)
    )
    assert resource_record_errors(catalog, model_selection(), 123) == [
        "[1]: must be string"
    ]
    for entry in (-1, False):
        with pytest.raises(AwsDocumentError, match="invalid Fn::Select structure"):
            resource_record_errors(catalog, model_selection(entry=entry))
    wrong_attribute = model_selection()
    wrong_attribute["Fn::Select"][1]["Fn::Split"][1]["Fn::Select"][1] = reference(
        "EC2_VPCEndpoint_001", "NetworkInterfaceIds"
    )
    # Unresolved string expressions defer producer checks to document_references.
    assert not resource_record_errors(catalog, wrong_attribute)
    assert not catalog.literal_errors(
        "EC2.VPCEndpoint", "SubnetIds", json.dumps([model_selection()])
    )
    assert resource_record_errors(catalog, {"Fn::Split": [":", "a:b"]}) == [
        "[0]: must be string"
    ]


@pytest.fixture
def models(tmp_path):
    with mapping_alias(FRAMEWORK, tmp_path):
        project(tmp_path)
        for service in ("iam", "kms"):
            (tmp_path / "model/qa/team" / (service + ".properties")).unlink()
        scope, values = resource(
            tmp_path, "endpoint", "EC2.VPCEndpoint", attribute="VpcEndpointType"
        )
        _, second = resource(
            tmp_path,
            "endpoint",
            "EC2.VPCEndpoint",
            attribute="VpcEndpointType",
            number="002",
        )
        values.update(second)
        values["desired.row.001-001.value"] = "`Interface`"
        values["desired.row.002-001.value"] = "`Interface`"
        save(scope, values)
        scope, values = resource(tmp_path, "dns", "Route53.RecordSet", attribute="Type")
        values["desired.resource.001.cfn-logicalId"] = "consumer-Policy"
        values["desired.row.001-001.value"] = "`CNAME`"
        values["desired.row.001-002.property"] = "Route53.RecordSet.ResourceRecords"
        values["desired.row.001-002.value"] = json.dumps([model_selection()])
        values["desired.row.001-002.comment"] = (
            "DNS selection is explicit in the Model expression"
        )
        save(scope, values)
        yield tmp_path, scope, values


@pytest.mark.parametrize(
    "attribute,valid",
    [
        ("DnsEntries", True),
        ("Id", False),
        ("NetworkInterfaceIds", False),
        ("Missing", False),
    ],
)
def test_dns_operand_type_and_attribute(models, attribute, valid):
    root, scope, values = models
    document = model_selection()
    document["Fn::Select"][1]["Fn::Split"][1]["Fn::Select"][1] = reference(
        "EC2_VPCEndpoint_001", attribute
    )
    _, diagnostics = document_references(
        document,
        resolver=reference_resolver(values, scope, root),
        scope=scope,
        property_name="Route53.RecordSet.ResourceRecords",
    )
    problems = [
        item for item in diagnostics if item.get("category") == "MODEL_NEEDS_FIX"
    ]
    TestCase().assertEqual(bool(problems), not valid, diagnostics)


def prepare(models, expression=None):
    root, scope, values = models
    save(scope, values)
    inputs = comparison(root, ("endpoint", "dns"))
    inputs.stack = partial(cached_stack, inputs)
    inputs.stack_inputs["producer"][0]["Resources"] = {
        "Resource" + number: {
            "Type": "AWS::EC2::VPCEndpoint",
            "Properties": {"VpcEndpointType": "Interface"},
        }
        for number in ("001", "002")
    }
    if expression is None:
        expression = extraction()
    inputs.stack_inputs["producer"][0]["Outputs"] = {
        "Dns": {
            "Value": expression,
            "Export": {"Name": {"Fn::Sub": "EndpointDns${Suffix}"}},
        }
    }
    inputs.stack_inputs["producer"][1]["Suffix"] = "Test"
    inputs.stack_inputs["consumer"][0]["Resources"]["Policy"] = {
        "Type": "AWS::Route53::RecordSet",
        "Properties": {"Type": "CNAME"},
    }
    row = dict(entries(values, "desired.row."))["001-002"]
    prepared = inputs.prepare_value(
        "dns", row, "Route53.RecordSet", stack="consumer", row_id="001-002"
    )
    return inputs, prepared


def imported(inputs):
    return inputs.evaluate("consumer", {"Fn::ImportValue": "EndpointDnsTest"})


def route_decision(inputs, left, right, path):
    return inputs.reference_decision(left, right, "Route53.RecordSet", path)


def without_expression_evidence(value):
    if isinstance(value, Expression):
        return Expression(value.operation, without_expression_evidence(value.operands))
    if isinstance(value, list):
        return [without_expression_evidence(item) for item in value]
    return copy.deepcopy(value)


@pytest.mark.parametrize(
    "logical,entry,expected",
    [
        ("Resource001", 0, True),
        ("Resource002", 0, False),
        ("Resource001", 1, False),
    ],
)
def test_endpoint_selection_decision(models, logical, entry, expected):
    inputs, prepared = prepare(models, extraction(logical, entry))
    (desired,) = prepared.require_value()
    actual = imported(inputs)
    for left, right in ((desired, actual), (actual, desired)):
        result = inputs.reference_decision(
            left, right, "Route53.RecordSet", "ResourceRecords[]"
        )
        assert result.equal is expected, result
        (detail,) = result.diagnostics
        assert detail["current_aws_verified"] is False
        assert detail["runtime_bounds_verified"] is False
        assert detail["exports"][0]["export_stack"] == "producer"
        assert detail["exports"][0]["unproven"].startswith(
            "Select bounds are unproven:"
        )
    assert (
        load_model(models[1]).authoritative["desired.row.001-002.value"]
        == models[2]["desired.row.001-002.value"]
    )
    with pytest.raises(Blocked, match="Select bounds are unproven"):
        inputs.evaluate("producer", extraction())
    with pytest.raises(Blocked):
        inputs.reference_literal(actual)


@pytest.mark.parametrize("delimiter,field", [("|", 1), (":", 0), (":", 2)])
def test_other_split_does_not_claim_dns_difference(models, delimiter, field):
    inputs, prepared = prepare(models, extraction(delimiter=delimiter, field=field))
    (desired,) = prepared.require_value()
    result = inputs.reference_decision(
        desired, imported(inputs), "Route53.RecordSet", "ResourceRecords[]"
    )
    assert result.equal is False
    assert "differs" in result.diagnostics[0]["reason"]


def test_missing_selector_stays_uncompared(models):
    models[2]["desired.row.001-002.value"] = json.dumps(
        [reference("EC2_VPCEndpoint_001", "DnsEntries")]
    )
    inputs, prepared = prepare(models)
    TestCase().assertIsNone(
        inputs.reference_same(
            prepared.require_value()[0],
            imported(inputs),
            "Route53.RecordSet",
            "ResourceRecords[]",
        )
    )


@pytest.mark.parametrize(
    "prop,ticked,entry",
    [
        ("ResourceRecords", False, 1),
        ("ResourceRecords[1]", True, 0),
        ("ResourceRecords[]", False, 0),
    ],
)
def test_selected_row_shapes_and_container_comparison(models, prop, ticked, entry):
    values = models[2]
    values["desired.row.001-002.property"] = "Route53.RecordSet." + prop
    if ticked:
        values["desired.row.001-002.value"] = (
            "`" + values["desired.row.001-002.value"] + "`"
        )
    values["desired.row.001-002.value"] = (
        json.dumps([model_selection(entry)])
        if prop == "ResourceRecords"
        else json.dumps(model_selection(entry))
    )
    if ticked:
        values["desired.row.001-002.value"] = (
            "`" + values["desired.row.001-002.value"] + "`"
        )
    inputs, prepared = prepare(models, extraction(entry=entry))
    desired = prepared.require_value()
    actual = imported(inputs)
    if isinstance(desired, Expression):
        desired = [desired]
    result = compare_values(
        desired,
        [actual],
        "ResourceRecords",
        rules=REGISTRY.require_comparison("Route53.RecordSet"),
        reference=partial(route_decision, inputs),
    )
    assert result.equal is True
    assert result.equivalent is True
    assert result.diagnostics[0]["runtime_bounds_verified"] is False


def test_identity_wrapper_reuses_expression_parts(models):
    inputs, prepared = prepare(models)
    (desired,) = prepared.require_value()
    actual = inputs.evaluate(
        "consumer", {"Fn::Join": ["", [{"Fn::ImportValue": "EndpointDnsTest"}]]}
    )
    assert (
        inputs.reference_same(desired, actual, "Route53.RecordSet", "ResourceRecords[]")
        is True
    )
    prefixed = inputs.evaluate(
        "consumer",
        {"Fn::Join": ["", ["prefix.", {"Fn::ImportValue": "EndpointDnsTest"}]]},
    )
    assert (
        inputs.reference_same(
            desired, prefixed, "Route53.RecordSet", "ResourceRecords[]"
        )
        is None
    )


@pytest.mark.parametrize(
    "fault", ["missing", "ambiguous", "scope", "same-stack", "incomplete"]
)
def test_export_proof_required(models, fault):
    inputs, _ = prepare(models)
    if fault == "missing":
        inputs.stack_inputs["producer"][0]["Outputs"] = {}
    elif fault == "ambiguous":
        inputs.stack_inputs["consumer"][0]["Outputs"] = copy.deepcopy(
            inputs.stack_inputs["producer"][0]["Outputs"]
        )
        inputs.stack_inputs["consumer"][1]["Suffix"] = "Test"
    elif fault == "scope":
        document, parameters, pseudo = inputs.stack_inputs["consumer"]
        inputs.stack_inputs["consumer"] = (
            document,
            parameters,
            dict(pseudo, **{"AWS::AccountId": "999999999999"}),
        )
    elif fault == "same-stack":
        inputs.stack_inputs["consumer"][0]["Outputs"] = inputs.stack_inputs["producer"][
            0
        ].pop("Outputs")
        inputs.stack_inputs["consumer"][1]["Suffix"] = "Test"
    else:
        inputs.stack_inputs["producer"][0]["Transform"] = "Unresolved"
    with pytest.raises(Blocked, match="ImportValue"):
        imported(inputs)


@pytest.mark.parametrize("record_type", ["A", "TXT", "MX"])
def test_cname_only(models, record_type):
    models[2]["desired.row.001-001.value"] = "`" + record_type + "`"
    inputs, prepared = prepare(models)
    TestCase().assertIsNone(
        inputs.reference_same(
            prepared.require_value()[0],
            imported(inputs),
            "Route53.RecordSet",
            "ResourceRecords[]",
        )
    )
    assert (
        route53.selected_decision(
            inputs,
            "literal",
            "literal",
            "ResourceRecords[]",
            export_origins=lambda *args: [],
        )
        is NotImplemented
    )


@pytest.mark.parametrize(
    "fault",
    [
        "record-type",
        "endpoint-type",
        "model-endpoint-type",
        "unproven-provenance",
        "attribute",
    ],
)
def test_runtime_contract_failures_stay_uncompared(models, fault):
    inputs, prepared = prepare(models)
    (desired,) = prepared.require_value()
    actual = imported(inputs)
    if fault == "record-type":
        inputs.stack_inputs["consumer"][0]["Resources"]["Policy"]["Properties"][
            "Type"
        ] = "A"
    elif fault == "endpoint-type":
        inputs.stack_inputs["producer"][0]["Resources"]["Resource001"]["Properties"][
            "VpcEndpointType"
        ] = "Gateway"
    elif fault == "model-endpoint-type":
        snapshot = inputs.models["endpoint"]
        inputs.models["endpoint"] = SimpleNamespace(
            authoritative=dict(
                snapshot.authoritative, **{"desired.row.001-001.value": "`Gateway`"}
            )
        )
    elif fault == "unproven-provenance":
        inputs.export_provenance.clear()
        actual = without_expression_evidence(actual)
    else:
        actual = Expression(
            "Select",
            [
                1,
                Expression(
                    "Split",
                    [
                        ":",
                        Expression(
                            "Select",
                            [0, inputs.symbol("producer", "Resource001", "Id")],
                        ),
                    ],
                ),
            ],
        )
    assert (
        inputs.reference_same(desired, actual, "Route53.RecordSet", "ResourceRecords[]")
        is None
    )


def test_selector_is_preserved_in_symbolic_meaning(models):
    root, scope, values = models
    before = symbolic(load_model(scope))
    values["desired.row.001-002.value"] = json.dumps([model_selection(1)])
    save(scope, values)
    after = symbolic(load_model(scope))
    assert before["desired.row.001-002.value"] != after["desired.row.001-002.value"]


def test_direct_same_stack_selection(models):
    root, _, values = models
    endpoint = load_model(root / "model/qa/team/endpoint.properties").authoritative
    endpoint = dict(endpoint)
    endpoint["desired.resource.001.cfn-logicalId"] = "consumer-Resource001"
    save(Scope(root, "qa", "team", "endpoint"), endpoint)
    inputs, prepared = prepare(models)
    inputs.stack_inputs["consumer"][0]["Resources"]["Resource001"] = {
        "Type": "AWS::EC2::VPCEndpoint",
        "Properties": {"VpcEndpointType": "Interface"},
    }
    desired = prepared.require_value()[0]
    actual = inputs.evaluate_for_comparison("consumer", extraction())
    decision = inputs.reference_decision(
        desired, actual, "Route53.RecordSet", "ResourceRecords[]"
    )
    assert decision.equal is True
    assert (
        inputs.reference_decision(
            copy.deepcopy(desired),
            copy.deepcopy(actual),
            "Route53.RecordSet",
            "ResourceRecords[]",
        ).equal
        is True
    )
    settings = Settings(
        desired={"ResourceRecords": [desired]}, sources={"ResourceRecords": [{}]}
    )
    owner = inputs.stack_inputs["consumer"][0]["Resources"]["Policy"]
    owner["Properties"]["ResourceRecords"] = [extraction()]
    result = inputs.compare_setting(
        "dns",
        "001",
        "Route53.RecordSet",
        "ResourceRecords",
        [desired],
        settings,
        "consumer",
        owner,
        root / "synthetic.yaml",
    )
    assert [row["category"] for row in result.records] == ["matched"], result.records
    assert decision.diagnostics[0]["runtime_bounds_verified"] is False
    assert decision.diagnostics[0]["current_aws_verified"] is False
    assert decision.diagnostics[0]["structural_equivalence"] is True
    assert decision.diagnostics[0]["direct"][0]["stack"] == "consumer"


def test_compare_setting_without_selection_contract_is_uncompared(models):
    root, _, _ = models
    endpoint = dict(
        load_model(root / "model/qa/team/endpoint.properties").authoritative
    )
    endpoint["desired.resource.001.cfn-logicalId"] = "consumer-Resource001"
    save(Scope(root, "qa", "team", "endpoint"), endpoint)
    inputs, _ = prepare(models)
    resources = inputs.stack_inputs["consumer"][0]["Resources"]
    resources["Resource001"] = {
        "Type": "AWS::EC2::VPCEndpoint",
        "Properties": {"VpcEndpointType": "Interface"},
    }
    desired = copy.deepcopy(inputs.evaluate_for_comparison("consumer", extraction()))
    owner = resources["Policy"]
    owner["Properties"]["ResourceRecords"] = [extraction()]
    settings = Settings(
        desired={"ResourceRecords": [desired]}, sources={"ResourceRecords": [{}]}
    )
    result = inputs.compare_setting(
        "dns",
        "001",
        "Route53.RecordSet",
        "ResourceRecords",
        [desired],
        settings,
        "consumer",
        owner,
        root / "synthetic.yaml",
    )
    assert [row["category"] for row in result.records] == ["uncompared"]


@pytest.mark.parametrize(
    "fault,category",
    [
        ("index", "difference"),
        ("delimiter", "difference"),
        ("field", "difference"),
        ("attribute", "difference"),
        ("producer", "difference"),
        ("endpoint-type", "uncompared"),
        ("missing-producer", "uncompared"),
    ],
)
def test_direct_comparison_setting_failures(models, fault, category):
    root, _, _ = models
    endpoint = dict(
        load_model(root / "model/qa/team/endpoint.properties").authoritative
    )
    endpoint["desired.resource.001.cfn-logicalId"] = "consumer-Resource001"
    endpoint["desired.resource.002.cfn-logicalId"] = "consumer-Resource002"
    save(Scope(root, "qa", "team", "endpoint"), endpoint)
    inputs, prepared = prepare(models)
    resources = inputs.stack_inputs["consumer"][0]["Resources"]
    resources["Resource001"] = {
        "Type": "AWS::EC2::VPCEndpoint",
        "Properties": {"VpcEndpointType": "Interface"},
    }
    resources["Resource002"] = copy.deepcopy(resources["Resource001"])
    desired = prepared.require_value()[0]
    expression = extraction(
        entry=1 if fault == "index" else 0,
        delimiter="|" if fault == "delimiter" else ":",
        field=0 if fault == "field" else 1,
        logical="Absent"
        if fault == "missing-producer"
        else "Resource002"
        if fault == "producer"
        else "Resource001",
        attribute="NetworkInterfaceIds" if fault == "attribute" else "DnsEntries",
    )
    if fault == "endpoint-type":
        resources["Resource001"]["Properties"]["VpcEndpointType"] = "Gateway"
    owner = resources["Policy"]
    owner["Properties"]["ResourceRecords"] = [expression]
    settings = Settings(
        desired={"ResourceRecords": [desired]}, sources={"ResourceRecords": [{}]}
    )
    result = inputs.compare_setting(
        "dns",
        "001",
        "Route53.RecordSet",
        "ResourceRecords",
        [desired],
        settings,
        "consumer",
        owner,
        root / "synthetic.yaml",
    )
    assert [row["category"] for row in result.records] == [category], result.records


@pytest.mark.parametrize(
    "model_export, fault",
    [
        (False, None),
        (False, "actual_index"),
        (True, None),
        (True, "actual_index"),
        (True, "missing"),
        (True, "duplicate"),
        (True, "inactive"),
        (True, "export_index"),
        (True, "export_field"),
        (True, "other_endpoint"),
        (True, "dns_index"),
        (True, "same_stack_import"),
    ],
)
def test_alias_dns_selection(models, model_export, fault):
    root, _, values = models
    values["desired.row.001-001.value"] = "`A`"
    values["desired.row.001-002.property"] = "Route53.RecordSet.AliasTarget.DNSName"
    values["desired.row.001-002.value"] = json.dumps(model_selection())
    zone = model_selection()
    zone["Fn::Select"][0] = 0
    values["desired.row.001-003.property"] = (
        "Route53.RecordSet.AliasTarget.HostedZoneId"
    )
    values["desired.row.001-003.value"] = (
        "[Fn::ImportValue: EndpointZone${Suffix}](endpoint.md)"
        if model_export
        else json.dumps(zone)
    )
    values["desired.row.001-003.comment"] = "Endpoint zone"
    endpoint = dict(
        load_model(root / "model/qa/team/endpoint.properties").authoritative
    )
    endpoint["desired.resource.001.cfn-logicalId"] = "consumer-Resource001"
    endpoint["desired.resource.002.cfn-logicalId"] = "consumer-Resource002"
    save(Scope(root, "qa", "team", "endpoint"), endpoint)
    inputs, prepared = prepare(models)
    document, parameters, _ = inputs.stack_inputs["consumer"]
    resources = document["Resources"]
    resources["Resource001"] = {
        "Type": "AWS::EC2::VPCEndpoint",
        "Properties": {"VpcEndpointType": "Interface"},
    }
    resources["Resource002"] = copy.deepcopy(resources["Resource001"])
    zone_value = extraction(entry=int(fault == "actual_index"), field=0)
    if fault == "same_stack_import":
        zone_value = {"Fn::ImportValue": "EndpointZoneTest"}
    actual_dns = extraction(entry=int(fault == "dns_index"))
    resources["Policy"]["Properties"] = {
        "Type": "A",
        "AliasTarget": {
            "DNSName": actual_dns,
            "HostedZoneId": zone_value,
        },
    }
    if model_export:
        parameters["Suffix"] = "Test"
        output = {
            "Value": extraction(
                logical="Resource002" if fault == "other_endpoint" else "Resource001",
                entry=int(fault == "export_index"),
                field=int(fault == "export_field"),
            ),
            "Export": {"Name": {"Fn::Sub": "EndpointZone${Suffix}"}},
        }
        document["Outputs"] = {} if fault == "missing" else {"Zone": output}
        if fault == "duplicate":
            document["Outputs"]["OtherZone"] = copy.deepcopy(output)
        if fault == "inactive":
            document["Conditions"] = {"Disabled": {"Fn::Equals": ["a", "b"]}}
            output["Condition"] = "Disabled"
        if fault is None or fault == "same_stack_import":
            with pytest.raises(Blocked, match="same-stack export"):
                inputs.evaluate("consumer", {"Fn::ImportValue": "EndpointZoneTest"})
    desired = prepared.require_value()
    actual = inputs.evaluate_for_comparison("consumer", actual_dns)
    result = inputs.reference_decision(
        desired, actual, "Route53.RecordSet", "AliasTarget.DNSName"
    )
    assert result.equal is (True if fault is None else None), result
    row = dict(entries(values, "desired.row."))["001-003"]
    zone = inputs.prepare_value(
        "dns", row, "Route53.RecordSet", stack="consumer", row_id="001-003"
    )
    if fault in {"missing", "duplicate", "inactive", "export_index", "export_field"}:
        assert isinstance(zone.error, Blocked), zone
    elif fault != "same_stack_import":
        result = inputs.reference_decision(
            zone.require_value(),
            inputs.evaluate_for_comparison("consumer", zone_value),
            "Route53.RecordSet",
            "AliasTarget.HostedZoneId",
        )
        assert result.equal is (True if fault is None else None), result
        if model_export and fault is None:
            assert result.diagnostics[0]["evidence_type"] == "export_expression"
            assert (
                result.diagnostics[0]["exports"][0]["export_name"] == "EndpointZoneTest"
            )
            assert result.diagnostics[0]["current_aws_verified"] is False
            assert result.diagnostics[0]["runtime_bounds_verified"] is False


def test_alias_without_consumer_proof_is_uncompared():
    symbol = ResourceReference(
        {"$resource": ["endpoint", "001"], "$attribute": "DnsEntries"}
    )
    value = Expression("Select", [0, symbol])
    outcome = route53.selected_decision(
        SimpleNamespace(), value, value, "AliasTarget.DNSName", export_origins=None
    )
    TestCase().assertIsNone(outcome[0])


def test_direct_cross_stack_is_unproven(models):
    inputs, prepared = prepare(models)
    desired = prepared.require_value()[0]
    actual = inputs.evaluate_for_comparison("producer", extraction())
    result = inputs.reference_decision(
        desired, actual, "Route53.RecordSet", "ResourceRecords[]"
    )
    assert result.equal is None
    assert "stack is unproven" in result.diagnostics[0]["reason"]


def test_direct_missing_evidence_and_scope_are_unproven(models):
    root, _, _ = models
    endpoint = dict(
        load_model(root / "model/qa/team/endpoint.properties").authoritative
    )
    endpoint["desired.resource.001.cfn-logicalId"] = "consumer-Resource001"
    save(Scope(root, "qa", "team", "endpoint"), endpoint)
    inputs, prepared = prepare(models)
    inputs.stack_inputs["consumer"][0]["Resources"]["Resource001"] = {
        "Type": "AWS::EC2::VPCEndpoint",
        "Properties": {"VpcEndpointType": "Interface"},
    }
    desired = prepared.require_value()[0]
    actual = inputs.evaluate_for_comparison("consumer", extraction())
    missing = without_expression_evidence(actual)
    assert route_decision(inputs, desired, missing, "ResourceRecords[]").equal is None
    document, parameters, pseudo = inputs.stack_inputs["consumer"]
    inputs.stack_inputs["consumer"] = (
        document,
        parameters,
        dict(pseudo, **{"AWS::Region": "us-east-1"}),
    )
    assert (
        route_decision(
            inputs, desired, copy.deepcopy(actual), "ResourceRecords[]"
        ).equal
        is None
    )


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
