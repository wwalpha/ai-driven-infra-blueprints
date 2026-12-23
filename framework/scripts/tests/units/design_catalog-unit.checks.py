#!/usr/bin/env python3
"""Focused checks; test sources define the current verification responsibilities."""

import sys
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import design.catalog as catalog_module
import design.layout as _imports_design_layout
import pytest
from services.macie.display import job_bucket_tables
from support.design_catalog_fixtures import (
    MACIE_JOB,
    QUICKSIGHT_GROUP,
    ROOT,
    VALUES,
    CloudFormationSchemaCatalog,
    DesignSchemaCatalog,
    Path,
    api_snapshot_errors,
    json,
    markdown,
    quicksight_group_markdown,
    sys,
    tempfile,
)
from support.model_reference_fixtures import reference
from utils.json_format import AwsDocumentError, validate_aws_document
from validation.design_tables import check_api_design_rows as validate_api_rows

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


def test_intrinsic_schema():
    """Resolved JSON uses provider constraints, symbolic values retain known types."""

    catalog = DesignSchemaCatalog(ROOT)
    kind = "DataZone.EnvironmentBlueprintConfiguration"
    field = "RegionalParameters[].Parameters"
    join = {"Fn::Join": [",", ["a", "b"]]}
    sub = {"Fn::Sub": "s3://abc"}
    nested = {"Fn::Sub": ["s3://${Path}", {"Path": join}]}
    symbolic = {"Fn::Join": ["/", [sub, reference()]]}
    document = {
        "Subnets": join,
        "S3Location": sub,
        "Nested": nested,
        "Unknown": symbolic,
    }
    assert not catalog.literal_errors(kind, field, json.dumps(document))
    assert not catalog.typed_literal_errors(kind, field, document)
    with pytest.raises(AwsDocumentError):
        validate_aws_document({"Subnets": join})
    for expression in (join, sub, nested, symbolic, {"Fn::Sub": "${Missing}"}):
        assert catalog._item_errors({"type": "number"}, expression, kind, field)
        assert catalog.api_value_errors(
            "QuickSight.Group", {"type": "integer"}, expression, "Test"
        )
    constrained = {"type": "string", "pattern": "^ok$", "maxLength": 2}
    assert len(catalog._item_errors(constrained, nested, kind, field)) == 2
    assert not catalog._item_errors(constrained, symbolic, kind, field)
    assert not catalog._item_errors(
        constrained, {"Fn::Sub": ["${Id}", {"Id": reference()}]}, kind, field
    )
    assert catalog.typed_literal_errors(kind, field, {"Bad": {}, "Good": symbolic})
    for invalid in (
        {"Fn::Join": [1, ["a"]]},
        {"Fn::Join": ["", [reference(), {}]]},
        {"Fn::Join": ["", [{"Fn::Sub": "${bad"}]]},
        {"Fn::Sub": ["${x}", {"x": []}]},
        {"Fn::Sub": "bad", "extra": 1},
    ):
        with pytest.raises(AwsDocumentError):
            catalog.typed_literal_errors(kind, field, {"Invalid": invalid})


def check_api_schema():
    assert not api_snapshot_errors(ROOT)
    catalog = DesignSchemaCatalog(ROOT)
    assert catalog.cloudformation_type("Macie.Session") == "AWS::Macie::Session"
    assert catalog.cloudformation_type(QUICKSIGHT_GROUP) == "AWS::QuickSight::Group"
    group = catalog.schema(QUICKSIGHT_GROUP)
    assert group["identityProperties"] == ["AwsAccountId", "Namespace", "GroupName"]
    assert group["identifierOutputs"] == ["Arn", "PrincipalId"]
    assert group["source"]["readOperations"] == ["ListGroups", "DescribeGroup"]
    assert group["source"]["updateOperation"] == "UpdateGroup"
    assert group["source"]["deleteOperation"] == "DeleteGroup"
    assert catalog.required_design_properties(QUICKSIGHT_GROUP) == {
        "AwsAccountId",
        "Namespace",
        "GroupName",
    }
    for resource_type in (MACIE_JOB, "Macie.Unknown"):
        try:
            catalog.cloudformation_type(resource_type)
        except (ValueError, KeyError):
            pass
        else:
            raise AssertionError(f"unsupported CFn type accepted: {resource_type}")
    try:
        CloudFormationSchemaCatalog(ROOT).schema(MACIE_JOB)
    except KeyError:
        pass
    else:
        raise AssertionError("API design leaked into the CFn catalog")


pytestmark = pytest.mark.usefixtures("catalog_display_fixture")


def test_catalog_cli_batch_and_single(monkeypatch, capsys):
    create_catalog = Mock(wraps=catalog_module.DesignSchemaCatalog)
    monkeypatch.setattr(catalog_module, "DesignSchemaCatalog", create_catalog)
    monkeypatch.setattr(
        sys, "argv", ["catalog", "--cloudformation-type", "Macie.Session"]
    )
    assert catalog_module.main() == 0
    assert capsys.readouterr().out == "AWS::Macie::Session\nAPI design catalog: PASS\n"
    assert create_catalog.call_count == 1

    create_catalog.reset_mock()
    monkeypatch.setattr(
        sys, "argv", ["catalog", "--cloudformation-type", "Macie.ClassificationJob"]
    )
    assert catalog_module.main() == 1
    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == (
        "API design catalog: FAIL\n- Macie.ClassificationJob: CloudFormation unsupported; "
        "implementation remains incomplete if this resource is in scope\n"
    )
    assert create_catalog.call_count == 1

    create_catalog.reset_mock()
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "catalog",
            "--cloudformation-type",
            "Macie.Session",
            "QuickSight.Group",
            "Macie.ClassificationJob",
            "Macie.Unknown",
            "Macie.Session",
        ],
    )
    assert catalog_module.main() == 1
    output = capsys.readouterr().out
    assert output.count("Macie.Session: AWS::Macie::Session") == 2
    assert "QuickSight.Group: AWS::QuickSight::Group" in output
    assert (
        "- Macie.ClassificationJob: CloudFormation unsupported; implementation remains incomplete if this resource is in scope\n"
        in output
    )
    assert "- Macie.Unknown: 'AWS::Macie::Unknown'\n" in output
    assert "API design catalog: FAIL" in output
    assert create_catalog.call_count == 1

    monkeypatch.setattr(
        catalog_module,
        "api_snapshot_errors",
        lambda *args, **kwargs: ["snapshot broken"],
    )
    assert catalog_module.main() == 1
    output = capsys.readouterr().out
    assert output == "API design catalog: FAIL\n- snapshot broken\n"


def check_macie_inputs_and_tables():
    with tempfile.TemporaryDirectory() as directory:
        group_path = Path(directory) / "quicksight.md"
        group_path.write_text(quicksight_group_markdown(), encoding="utf-8")
        expanded_display_rows = _imports_design_layout.expanded_display_rows
        group_model = "\n".join(
            expanded_display_rows(group_path.read_text().splitlines())
        )
        assert "### QuickSight.Group: reader-group" in group_model
        assert "| QuickSight.Group.PrincipalId | `PENDING_DEPLOY` |" in group_model
        assert "QuickSight.Group.Arn" not in group_model and "arn:" not in group_model

    schema = DesignSchemaCatalog(ROOT)
    bad_values = [
        {key: value for key, value in VALUES.items() if key != "name"},
        {key: value for key, value in VALUES.items() if key != "scheduleFrequency"},
        {**VALUES, "jobType": "ONE_TIME"},
        {**VALUES, "jobType": "OTHER"},
        {**VALUES, "name": "x" * 501},
        {**VALUES, "name": "UNSET"},
        {**VALUES, "samplingPercentage": 101},
        {**VALUES, "samplingPercentage": True},
        {**VALUES, "initialRun": "yes"},
        {**VALUES, "scheduleFrequency": {}},
        {
            **VALUES,
            "scheduleFrequency": {
                "dailySchedule": {},
                "weeklySchedule": {"dayOfWeek": "MONDAY"},
            },
        },
        {**VALUES, "scheduleFrequency": {"monthlySchedule": {"dayOfMonth": 32}}},
        {**VALUES, "s3JobDefinition": {}},
        {**VALUES, "s3JobDefinition": {"bucketDefinitions": [], "bucketCriteria": {}}},
        {
            **VALUES,
            "s3JobDefinition": {
                "bucketDefinitions": [{"accountId": "bad", "buckets": [1]}]
            },
        },
        {
            **VALUES,
            "s3JobDefinition": {"bucketDefinitions": [{"accountId": "123456789012"}]},
        },
        {**VALUES, "s3JobDefinition": {"bucketCriteria": {"typo": True}}},
        {**VALUES, "managedDataIdentifierSelector": "NONE"},
        {**VALUES, "managedDataIdentifierSelector": "INCLUDE"},
        {**VALUES, "managedDataIdentifierIds": ["id"]},
        {**VALUES, "tags": {"team": 3}},
        {**VALUES, "clientToken": "runtime-token"},
        {
            **VALUES,
            "jobArn": "arn:aws:macie2:ap-northeast-1:123456789012:classification-job/example",
        },
    ]
    expected_errors = [
        (".name: required property missing",),
        ("SCHEDULED requires scheduleFrequency",),
        ("ONE_TIME must omit scheduleFrequency", "ONE_TIME must omit initialRun"),
        ("jobType: must be one of",),
        ("name: maxLength must be <= 500",),
        ("name: omit unused optional properties",),
        ("samplingPercentage: maximum must be <= 100",),
        ("samplingPercentage: must be integer",),
        ("initialRun: must be boolean",),
        ("scheduleFrequency: minProperties must be >= 1",),
        ("scheduleFrequency: maxProperties must be <= 1",),
        ("scheduleFrequency.monthlySchedule.dayOfMonth: maximum must be <= 31",),
        ("s3JobDefinition: must satisfy exactly one alternative",),
        (
            "s3JobDefinition: must satisfy exactly one alternative",
            "s3JobDefinition.bucketDefinitions: minItems must be >= 1",
        ),
        (
            "s3JobDefinition.bucketDefinitions[0].accountId: must match",
            "s3JobDefinition.bucketDefinitions[0].buckets[0]: must be string",
        ),
        ("s3JobDefinition.bucketDefinitions[0].buckets: required property missing",),
        ("s3JobDefinition.bucketCriteria.typo: unknown property",),
        ("NONE requires customDataIdentifierIds",),
        ("INCLUDE requires managedDataIdentifierIds",),
        ("RECOMMENDED must omit managedDataIdentifierIds",),
        ("tags.team: must be string",),
        (".clientToken: unknown property",),
        (".jobArn: unknown property",),
    ]
    assert len(bad_values) == len(expected_errors) == 23
    job_schema = schema.schema(MACIE_JOB)
    # Root schema covers required/unknown keys; property paths also check sentinels.
    assert not schema.api_value_errors(MACIE_JOB, job_schema, VALUES, "")
    assert not schema.job_errors(VALUES)
    for values, expected in zip(bad_values, expected_errors, strict=True):
        errors = schema.api_value_errors(MACIE_JOB, job_schema, values, "")
        for key, value in values.items():
            if key in job_schema["properties"]:
                errors.extend(
                    schema.api_value_errors(
                        MACIE_JOB, job_schema["properties"][key], value, key
                    )
                )
        errors.extend(schema.job_errors(values))
        assert all(any(message in error for error in errors) for message in expected), (
            values,
            expected,
            errors,
        )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        design = root / "docs/designs/dev/123456789012/macie.md"
        artifact = design.with_suffix("") / "job-scope.json"
        artifact.parent.mkdir(parents=True)
        text = markdown(VALUES)
        design.write_text(text, encoding="utf-8")
        s3 = design.with_name("s3.md")
        s3.write_text(
            '<a id="s3-app-data"></a>\n\n### S3.Bucket: app-data\n', encoding="utf-8"
        )
        design.write_text(
            text.replace("`app-data` |", "[wrong](s3.md#s3-app-data) |"),
            encoding="utf-8",
        )
        try:
            job_bucket_tables(design)
        except ValueError as error:
            assert "label must match its S3 Bucket" in str(error)
        else:
            raise AssertionError("wrong S3 link label accepted")
        s3.unlink()
        design.write_text(text, encoding="utf-8")
        findings = Mock(errors=[], canonical_root=root)
        validate_api_rows(
            design,
            MACIE_JOB,
            "daily-data-scan",
            [["", f"{MACIE_JOB}.s3JobDefinition", "scope"]],
            findings=findings,
            schema_catalog=schema,
            model_documents={"scope": json.dumps({"bucketCriteria": {}})},
        )
        assert any(
            call.args[0] is False
            and "bucket table requires bucketDefinitions" in call.args[1]
            for call in findings.check.call_args_list
        )
    print(
        "design-catalog: PASS (QuickSight display, current Macie schema, 23 invalid inputs, bucket link and JSON conflict guards)"
    )


if __name__ == "__main__":
    from support.pytest_cli import run

    raise SystemExit(run(__file__))
