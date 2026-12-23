#!/usr/bin/env python3
"""Real Issues boundaries; branch matrices live in the existing unit suites."""

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from comparison import Comparison
from issues.aggregate import aggregate, iac_dataset, iac_summary
from issues.artifact import detail_payload, summary
from issues.records import identifier
from issues.reports import iac_report
from support.issues_scan_fixtures import (
    ROOT,
    compare,
    fixture,
    forbid_report_text,
    mutate_template,
    review_for,
    save_scan,
    scan,
    snapshot_artifact,
    task,
    write,
)
from support.issues_scan_fixtures import (
    protected_sources as protected_sources,
)
from support.issues_scan_fixtures import pytestmark as pytestmark
from support.model_sources import allocate_fixture as allocate
from support.model_sources import write_model
from support.pytest_cli import run
from utils.function_wrapper import BoundCallback

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


def check_environment_only_in_output_condition(tmp_path):
    root = tmp_path / "project"
    _, template = fixture(root, services=["s3"])
    project = root / "project.json"
    settings = json.loads(project.read_text())
    settings["targets"][0]["envAlias"] = "dv"
    write(project, json.dumps(settings) + "\n")
    template["Resources"]["Bucket"]["Properties"]["BucketName"] = {
        "Fn::Sub": "bucket-app-dev-${Name}"
    }
    template["Conditions"]["UseAlias"] = {"Fn::Equals": [{"Ref": "Environment"}, "dv"]}
    template["Outputs"] = {
        "ForAlias": {"Condition": "UseAlias", "Value": {"Ref": "Bucket"}}
    }
    mutate_template(root, template)
    services = ["cloudformation-stacks", "s3"]
    artifact = scan(root, "dev", "123456789012", services, jobs=1)
    assert any(
        item["property"] == "S3.Bucket.BucketName" and item["category"] == "matched"
        for item in artifact["iac"]
    )
    assert artifact["validation_status"] == "FAIL"
    (issue,) = artifact["ordinary"]
    assert issue["diagnostic"]["check_id"] == "iac.environment"
    assert issue["service"] == "cloudformation-stacks"
    with task(root, services):
        paths, _, _ = save_scan(root, artifact, review_for(artifact))
    assert "stack-1.json" in paths[0].read_text(encoding="utf-8")
    assert "Environment parameter" not in paths[1].read_text(encoding="utf-8")

    parameters = root / "infra/cloudformation/parameters/dev/123456789012/stack-1.json"
    entries = json.loads(parameters.read_text())
    entries[1]["ParameterValue"] = "dv"
    write(parameters, json.dumps(entries))
    corrected = scan(root, "dev", "123456789012", services, jobs=1)
    assert corrected["validation_status"] == "CHECKED"


def check_scan_publish_mismatch(tmp_path):
    root = tmp_path / "project"
    _, template = fixture(root, services=["s3"])
    template["Resources"]["Bucket"]["Properties"]["BucketName"] = "changed-bucket"
    mutate_template(root, template)
    write(root / "issues/dev/123456789012/issues.md", "obsolete malformed report")
    write(root / "issues/dev/123456789012/iac-issues.md", "obsolete comparison")
    with (
        patch("socket.socket", side_effect=AssertionError("network forbidden")),
        patch.object(
            Path, "read_text", BoundCallback(forbid_report_text, Path.read_text)
        ),
    ):
        artifact = json.loads(
            json.dumps(
                scan(
                    root,
                    "dev",
                    "123456789012",
                    ["cloudformation-stacks", "s3"],
                    fresh=True,
                    jobs=1,
                )
            )
        )
    mismatch = next(
        item for item in artifact["iac"] if item["reason"] == "value mismatch"
    )
    assert artifact["version"] == 6 and artifact["checks"] > 0
    assert artifact["cfn_lint"]["status"] == "checked"
    assert (
        len(artifact["cfn_lint"]["jobs"]) == 1
        and artifact["cfn_lint"]["jobs"][0]["completed"]
    )
    assert artifact["metrics"]["template_decodes"] == 1
    assert not artifact["ordinary"] and not artifact["processing_errors"]
    assert {item["service"] for item in artifact["naming"]["names"]} == {"s3"}
    with task(root, ["cloudformation-stacks", "s3"]):
        contract = (root / "tasks/save.md").read_bytes()
        with (
            patch.object(
                Comparison, "run", side_effect=AssertionError("save must not compare")
            ),
            patch(
                "issues.cfn_lint.run_lint",
                side_effect=AssertionError("save must not lint"),
            ),
            patch(
                "issues.aggregate.iac_dataset",
                side_effect=AssertionError("save must not aggregate"),
            ),
        ):
            paths, snapshot, _ = save_scan(root, artifact, review_for(artifact))
        assert all(path.is_file() for path in paths)
        assert (root / "tasks/save.md").read_bytes() == contract
        before = {path: path.read_bytes() for path in paths}
        template_path = root / "infra/cloudformation/templates/shared.yaml"
        template_path.write_bytes(template_path.read_bytes() + b"\n")
        save_scan(root, artifact, review_for(artifact))
        assert paths[1].read_bytes() == before[paths[1]]
    report = paths[1].read_text(encoding="utf-8")
    assert "BucketName" in report and "| 要修正 |" in report
    assert "changed-bucket" not in report and "bucket-app-dev-data1" not in report
    assert "<!-- iac-report-data:" not in report
    group = next(
        group for group in artifact["iac_issues"] if group["category"] == "要修正"
    )
    assert (
        detail_payload(artifact, "iac", issue_id=group["id"])["items"][0][
            "value_differences"
        ]
        == artifact["iac_display"][identifier(mismatch)]
    )
    assert summary(artifact)["iac_differences"] == 1

    # Extra saved prose has no design meaning and needs no regeneration.
    view = root / "docs/designs/dev/123456789012/s3.md"
    view.write_bytes(view.read_bytes() + b"\nExtra saved View prose.\n")
    unchanged = scan(
        root, "dev", "123456789012", ["cloudformation-stacks", "s3"], fresh=True, jobs=1
    )
    assert not unchanged["ordinary"] and not unchanged["processing_errors"]
    assert unchanged["unverified"] == artifact["unverified"]


def check_detail_cli(tmp_path):
    records = [
        dict(
            category="uncompared",
            service="s3",
            resource=str(i),
            property="Setting",
            reason="Export unresolved",
            cause={
                "kind": "import-unresolved",
                "export": "shared",
                "relationship": "import",
            },
        )
        for i in range(3)
    ]
    artifact = snapshot_artifact(tmp_path / "project", target="team", records=records)
    file = tmp_path / "artifact.json"
    write(file, json.dumps(artifact))
    group = artifact["iac_issues"][0]
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ROOT / "framework/scripts/issues_scan.py"),
            "detail",
            "--artifact",
            str(file),
            "--section",
            "iac",
            "--issue-id",
            group["id"],
            "--offset",
            "1",
            "--limit",
            "1",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == detail_payload(
        artifact, "iac", offset=1, limit=1, issue_id=group["id"]
    )


@pytest.mark.parametrize("with_lambda", [False, True])
def check_cloudtrail_comparison(tmp_path, with_lambda):
    root = tmp_path / "project"
    _, template = fixture(root, services=[])
    kind = "CloudTrail.Trail"
    model = {
        "desired.service.cloudtrail.serviceId": "cloudtrail",
        "desired.resource.001.resourceType": kind,
        "desired.resource.001.cfn-logicalId": "cfn-stack-app-dev-data1-Trail",
    }
    model.update(allocate(model, ["001"]))
    s3_values = ["arn:aws:s3"] if with_lambda else ["arn:aws:s3:::fixture/"] * 2
    fields = [
        ("IsLogging", "`true`"),
        ("EventSelectors[].IncludeManagementEvents", "`false`"),
        ("EventSelectors[].DataResources[].Type", "`AWS::S3::Object`"),
        (
            "EventSelectors[].DataResources[].Values",
            f"`{json.dumps(s3_values)}`",
        ),
    ]
    functions = {}
    data_resources = [{"Type": "AWS::S3::Object", "Values": s3_values}]
    if with_lambda:
        fields.extend(
            [
                ("EventSelectors[].DataResources[].Type", "`AWS::Lambda::Function`"),
                (
                    "EventSelectors[].DataResources[].Values",
                    '`[{"$modelRef":{"logicalId":"Lambda_Function_001","attribute":"Arn"}}]`',
                ),
            ]
        )
        lambda_model = {"desired.service.lambda.serviceId": "lambda"}
        for identity, logical in (("001", "Handler"), ("002", "OtherHandler")):
            prefix = f"desired.resource.{identity}."
            lambda_model[prefix + "resourceType"] = "Lambda.Function"
            lambda_model[prefix + "cfn-logicalId"] = (
                f"cfn-stack-app-dev-data1-{logical}"
            )
            functions[logical] = {
                "Type": "AWS::Lambda::Function",
                "Properties": {"FunctionName": logical},
            }
        lambda_model.update(allocate(lambda_model, ["001", "002"]))
        write_model(root / "model/dev/123456789012/lambda.properties", lambda_model)
        lambda_values = [{"Fn::GetAtt": ["Handler", "Arn"]}]
        data_resources.append(
            {"Type": "AWS::Lambda::Function", "Values": lambda_values}
        )
    for number, (prop, value) in enumerate(fields, 1):
        model.update(
            {
                f"desired.row.001-{number:03d}.property": kind + "." + prop,
                f"desired.row.001-{number:03d}.value": value,
                f"desired.row.001-{number:03d}.comment": "合成Trailの設定",
            }
        )
    write_model(root / "model/dev/123456789012/cloudtrail.properties", model)
    template["Resources"] = {
        **functions,
        "Trail": {
            "Type": "AWS::CloudTrail::Trail",
            "Properties": {
                "IsLogging": True,
                "EventSelectors": [
                    {
                        "IncludeManagementEvents": False,
                        "DataResources": data_resources,
                    }
                ],
            },
        },
    }
    mutate_template(root, template)
    _, records = compare(root, ["cloudtrail"])
    assert len(records) == 2 and all(
        item["category"] == "matched" for item in records
    ), records
    assert {item["property"] for item in records} == {
        kind + ".IsLogging",
        kind + ".EventSelectors",
    }
    if with_lambda:
        lambda_values[0] = {"Fn::GetAtt": ["OtherHandler", "Arn"]}
        mutate_template(root, template)
        _, records = compare(root, ["cloudtrail"])
        selectors = next(
            item for item in records if item["property"] == kind + ".EventSelectors"
        )
        assert selectors["category"] == "difference", records


@pytest.mark.parametrize(
    "case,expected",
    [
        ("valid", "matched"),
        ("other", "difference"),
        ("arn", "difference"),
        ("duplicate", "uncompared"),
        ("inactive", "uncompared"),
        ("missing", "uncompared"),
    ],
)
def check_sqs_key_export(tmp_path, case, expected):
    """Read the Queue Model and prove a unique active cross-stack output before aggregation."""
    root = tmp_path / "project"
    values, template = fixture(root, stacks=2, services=["sqs"])
    folder = root / "model/dev/123456789012"
    model = values["sqs"]
    model.update(
        {
            "desired.row.001-010.property": "SQS.Queue.KmsMasterKeyId",
            "desired.row.001-010.value": '`{"$modelRef":{"logicalId":"KMS_Key_001","attribute":"KeyId"}}`',
            "desired.row.001-010.comment": "暗号化キー",
        }
    )
    write_model(folder / "sqs.properties", model)
    kms = {"desired.service.kms.serviceId": "kms"}
    for number, name in [("001", "Key"), ("002", "SecondKey")]:
        kms[f"desired.resource.{number}.resourceType"] = "KMS.Key"
        kms[f"desired.resource.{number}.cfn-logicalId"] = (
            "cfn-stack-app-dev-data2-" + name
        )
        template["Resources"][name] = {"Type": "AWS::KMS::Key", "Properties": {}}
    kms.update(allocate(kms, ["001", "002"]))
    write_model(folder / "kms.properties", kms)
    template["Conditions"]["Producer"] = {
        "Fn::Equals": [{"Ref": "Name"}, "disabled" if case == "inactive" else "data2"]
    }
    output = {
        "Condition": "Producer",
        "Value": {"Ref": "SecondKey" if case == "other" else "Key"},
        "Export": {"Name": {"Fn::Sub": "key-${Environment}-${Name}"}},
    }
    if case == "arn":
        output["Value"] = {"Fn::GetAtt": ["Key", "Arn"]}
    template["Outputs"] = {} if case == "missing" else {"KeyId": output}
    if case == "duplicate":
        template["Outputs"]["Duplicate"] = output
    template["Resources"]["Queue"]["Properties"]["KmsMasterKeyId"] = {
        "Fn::ImportValue": {"Fn::Sub": "key-${Environment}-data2"}
    }
    mutate_template(root, template)
    _, records = compare(root, ["sqs"])
    item = next(x for x in records if x["property"] == "SQS.Queue.KmsMasterKeyId")
    assert item["category"] == expected, item
    data = aggregate(records, "dev", "123456789012", ["sqs"])
    report = iac_report("dev", "123456789012", ["sqs"], records)
    assert data["overview"]["issue_count"] == int(expected != "matched")
    assert f"{expected} {data['overview']['records'][expected]}件" in report


@pytest.mark.parametrize(
    "observed,category",
    [
        (None, "deferred"),
        ("PENDING_DEPLOY", "excluded"),
        ("subnet-12345678", "deferred"),
    ],
)
def check_connection_handoff_and_sibling_difference(tmp_path, observed, category):
    """A validated IMPORT wait preserves a sibling mismatch and masks secret selectors."""
    root = tmp_path / "project"
    _, template = fixture(root, services=[])
    folder = root / "model/dev/123456789012"
    subnet = {
        "desired.service.vpc.serviceId": "vpc",
        "desired.resource.001.resourceType": "EC2.Subnet",
        "desired.resource.001.resourceMode": "IMPORT",
        "desired.row.001-001.property": "EC2.Subnet.SubnetId",
        "desired.row.001-001.value": "`PENDING_DEPLOY`",
        "desired.row.001-001.comment": "fixture",
    }
    if observed:
        subnet.update(
            {
                "observed.row.001-001.property": "EC2.Subnet.SubnetId",
                "observed.row.001-001.value": f"`{observed}`",
                "observed.row.001-001.comment": "fixture",
            }
        )
    subnet.update(allocate(subnet, ["001"]))
    write_model(folder / "vpc.properties", subnet)
    secret = "{{resolve:secretsmanager:private-selector:SecretString:password}}"
    params = {
        "ConnectionProperties": {"PORT": "443"},
        "AuthenticationConfiguration": {
            "BasicAuthenticationCredentials": {"Password": secret}
        },
        "PhysicalConnectionRequirements": {
            "SubnetId": {
                "$modelRef": {"logicalId": "EC2_Subnet_001", "attribute": "SubnetId"}
            }
        },
    }
    props = {"GlueProperties": {"GlueConnectionInput": params}}
    model = {
        "desired.service.datazone.serviceId": "datazone",
        "desired.resource.001.resourceType": "DataZone.Connection",
        "desired.resource.001.cfn-logicalId": "cfn-stack-app-dev-data1-Connection",
    }
    fields = [
        ("ConnectionProperties", json.dumps(params["ConnectionProperties"])),
        ("AuthenticationConfiguration.BasicAuthenticationCredentials.Password", secret),
        (
            "PhysicalConnectionRequirements.SubnetId",
            json.dumps(params["PhysicalConnectionRequirements"]["SubnetId"]),
        ),
    ]
    for n, (field, value) in enumerate(fields, 1):
        prefix = f"desired.row.001-{n:03d}."
        model[prefix + "property"] = (
            "DataZone.Connection.Props.GlueProperties.GlueConnectionInput." + field
        )
        model[prefix + "value"] = f"`{value}`"
        model[prefix + "comment"] = "fixture"
    model.update(allocate(model, ["001"]))
    write_model(folder / "datazone.properties", model)
    params["PhysicalConnectionRequirements"]["SubnetId"] = "subnet-12345678"
    params["ConnectionProperties"]["PORT"] = "80"
    template["Resources"]["Connection"] = {
        "Type": "AWS::DataZone::Connection",
        "Properties": {"Props": props},
    }
    mutate_template(root, template)
    comparison, records = compare(root, ["datazone"])
    assert sorted(x["category"] for x in records) == sorted([category, "difference"]), (
        records
    )
    wait = next(x for x in records if x["category"] == category)
    assert wait["property"].endswith("PhysicalConnectionRequirements.SubnetId")
    data = aggregate(
        records, "dev", "123456789012", ["datazone"], comparison.display_differences
    )
    assert data["overview"]["issue_count"] == 1
    assert "private-selector" not in json.dumps(data)
    assert "PORT" in json.dumps(data["iac_display"])


def check_cross_service_reference(tmp_path):
    root = tmp_path / "project"
    values, template = fixture(root, stacks=2, services=["cloudwatch-logs"])
    model = values["cloudwatch-logs"]
    model.update(
        {
            "desired.row.001-010.property": "Logs.LogGroup.KmsKeyId",
            "desired.row.001-010.value": '`{"$modelRef":{"logicalId":"KMS_Key_001","attribute":"Arn"}}`',
            "desired.row.001-010.comment": "暗号化に使用するKMS Key",
        }
    )
    write_model(root / "model/dev/123456789012/cloudwatch-logs.properties", model)
    kms = {
        "desired.service.kms.serviceId": "kms",
        "desired.resource.001.resourceType": "KMS.Key",
        "desired.resource.001.cfn-logicalId": "cfn-stack-app-dev-data2-Key",
    }
    kms.update(allocate(kms, ["001"]))
    write_model(root / "model/dev/123456789012/kms.properties", kms)
    template["Resources"]["Key"] = {"Type": "AWS::KMS::Key", "Properties": {}}
    template["Outputs"] = {
        "KeyArn": {
            "Value": {"Fn::GetAtt": ["Key", "Arn"]},
            "Export": {"Name": {"Fn::Sub": "app-${Environment}-${Name}-KeyArn"}},
        }
    }
    template["Resources"]["Log"]["Properties"]["KmsKeyId"] = {
        "Fn::ImportValue": "app-dev-data2-KeyArn"
    }
    mutate_template(root, template)
    source = root / "model/dev/123456789012/kms.properties"
    before = source.read_bytes()
    comparison, records = compare(root, ["cloudwatch-logs"])
    record = next(
        item for item in records if item["property"] == "Logs.LogGroup.KmsKeyId"
    )
    assert record["category"] == "matched", records
    assert not any(
        item["category"] in {"difference", "uncompared", "error"} for item in records
    ), records
    assert comparison.metrics["model_parses"] == 3
    assert comparison.evaluate(
        "cfn-stack-app-dev-data1", {"Fn::ImportValue": "app-dev-data2-KeyArn"}
    ) == comparison.reference(
        "cloudwatch-logs",
        json.loads(model["desired.row.001-010.value"].strip("`")),
        "Arn",
    )
    assert (
        comparison.metrics["template_decodes"] == 1
        and comparison.metrics["stack_evaluations"] == 2
    )
    assert source.read_bytes() == before


def check_condition_provenance(tmp_path):
    root = tmp_path / "project"
    _, template = fixture(root, services=["s3"])
    template["Parameters"]["Enable"] = {"Type": "String", "Default": "true"}
    template["Conditions"]["IsEnabled"] = {"Fn::Equals": [{"Ref": "Enable"}, "true"]}
    template["Resources"]["Bucket"]["Condition"] = "IsEnabled"
    mutate_template(root, template)
    parameters = root / "infra/cloudformation/parameters/dev/123456789012/stack-1.json"
    write(
        parameters,
        json.dumps(
            [
                {"ParameterKey": "Name", "ParameterValue": "data1"},
                {"ParameterKey": "Environment", "ParameterValue": "dev"},
                {"ParameterKey": "Enable", "ParameterValue": "false"},
            ]
        ),
    )
    _, records = compare(root, ["s3"])
    assert len(records) == 1 and records[0]["category"] == "difference", records
    record = records[0]
    cause = record["cause"]
    assert cause["kind"] == "condition-disabled" and cause["result"] is False
    assert (
        cause["stack"] == record["stack"] == "cfn-stack-app-dev-data1"
        and cause["logical"] == "Bucket"
    )
    assert (
        record["iac"]["line"] > 0
        and record["iac"]["key"] == "Resources.Bucket.Condition"
    )
    assert cause["inputs"] == [
        {
            "name": "Enable",
            "value": "false",
            "source": {
                "kind": "parameter-file",
                "path": parameters.relative_to(root).as_posix(),
                "key": "ParameterKey=Enable",
            },
        }
    ]
    stats = iac_summary(records, "dev", "123456789012", ["s3"])
    assert (
        stats["issue_count"] == stats["proven_causes"] == 1
        and stats["categories"]["要判断"] == 1
    )
    report = iac_report("dev", "123456789012", ["s3"], records)
    assert (
        "Condition" in report
        and "| 要判断 |" in report
        and "parameter-file" not in report
        and "stack-1.json" not in report
    )
    _, actions, _ = iac_dataset(records, "dev", "123456789012", ["s3"])
    assert actions[0]["classification"] == "ConditionによるCREATE無効化"
    artifact = dict(
        version=6,
        environment="dev",
        target="123456789012",
        services=["s3"],
        **aggregate(records, "dev", "123456789012", ["s3"]),
    )
    assert (
        detail_payload(artifact, "iac", issue_id=actions[0]["id"])["items"][0]["cause"]
        == cause
    )


if __name__ == "__main__":
    raise SystemExit(run(__file__))
