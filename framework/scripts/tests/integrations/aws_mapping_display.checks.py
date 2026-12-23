#!/usr/bin/env python3
"""Focused checks; test sources define the current verification responsibilities."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from aws_mapping import registry
from aws_mapping_catalog import project
from design.catalog import DesignSchemaCatalog
from model.validations.full_inputs import check_model_inputs
from support.aws_mapping_display_fixtures import (
    Path,
    TemporaryDirectory,
    fixture,
    json,
    markdown_for,
    patch,
    shutil,
    snapshot_model,
    socket,
    sys,
    validate_views,
    write_model,
)
from support.it_case_receipt import it_case
from utils.comparison_rows import MISSING

from model import load_model

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


@it_case
def check(root):
    seed = root / "seed"
    seed.mkdir()
    (seed / "project.json").write_text(
        json.dumps(
            {
                "projectName": "fixture",
                "targets": [
                    {
                        "environment": "dev",
                        "awsAccountId": "123456789012",
                        "awsRegion": "ap-northeast-1",
                        "iacEngine": "cloudformation",
                    }
                ],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    values = fixture(
        "cloudwatch-logs",
        "Logs.LogGroup",
        "cwlogs-app-dev-flow",
        [
            ("LogGroupName", "`cwlogs-app-dev-flow`"),
            ("RetentionInDays", "`30`"),
            ("DeletionProtectionEnabled", "`false`"),
        ],
    )
    current = root / "baseline"
    shutil.copytree(seed, current)
    path = current / "docs/designs/dev/123456789012/cloudwatch-logs.md"
    source = current / "model/dev/123456789012/cloudwatch-logs.properties"
    write_model(source, values)
    saved = snapshot_model(source)
    path.parent.mkdir(parents=True, exist_ok=True)

    path.write_text(markdown_for(path, values, current), encoding="utf-8")
    assert path.read_text() == markdown_for(path, values, current)
    validate_views(current, current, [path], {path: values})
    assert snapshot_model(source) == saved

    # A grouped identity can suppress its display unit without deleting the Model child.
    current = root / "repository"
    shutil.copytree(seed, current)
    repository = fixture(
        "codecommit",
        "CodeCommit.Repository",
        "fixture-repo",
        [("RepositoryName", "`fixture-repo`"), ("RepositoryId", "`kept-hidden-id`")],
    )
    repository_path = current / "docs/designs/dev/123456789012/codecommit.md"
    repository_path.parent.mkdir(parents=True)
    repository_path.write_text(
        markdown_for(repository_path, repository, current), encoding="utf-8"
    )
    assert "kept-hidden-id" not in repository_path.read_text(encoding="utf-8")
    write_model(current / "model/dev/123456789012/codecommit.properties", repository)
    validate_views(current, current, [repository_path], {repository_path: repository})
    assert "RepositoryId" not in repository_path.read_text()
    assert repository["desired.row.007-012.value"] == "`kept-hidden-id`"
    # A hidden project identifier remains in the Model and passes view validation.
    project = fixture(
        "codebuild",
        "CodeBuild.Project",
        "fixture-build",
        [("Name", "`fixture-build`"), ("Id", "`kept-project-id`")],
    )
    project_path = current / "docs/designs/dev/123456789012/codebuild.md"
    project_path.write_text(
        markdown_for(project_path, project, current), encoding="utf-8"
    )
    write_model(current / "model/dev/123456789012/codebuild.properties", project)
    validate_views(current, current, [project_path], {project_path: project})
    assert "kept-project-id" not in project_path.read_text(encoding="utf-8")
    assert project["desired.row.007-012.value"] == "`kept-project-id`"
    # EC2 Instance and Subnet use distinct AZ display contracts.
    for kind, rows, expected in (
        (
            "EC2.Instance",
            [("InstanceType", "`t3.micro`"), ("SubnetId", "`subnet-12345678`")],
            False,
        ),
        ("EC2.Subnet", [("AvailabilityZone", "`ap-northeast-1a`")], True),
    ):
        values = fixture("ec2", kind, "fixture", rows)
        rendered = markdown_for(
            current / "docs/designs/dev/123456789012/ec2.md", values, current
        )
        assert ("AvailabilityZone" in rendered) is expected

    check_domain_home_efs(seed, root / "sagemaker")

    print(
        "P5 grouped displays: PASS (current CodeCommit projection; formal source retained)"
    )
    print(
        "P5 display: PASS (current Logs display, roundtrip, validation, unchanged Model)"
    )


@it_case
def check_domain_home_efs(seed, root):
    shutil.copytree(seed, root)
    definitions = Path(__file__).resolve().parents[4]
    kind = "SageMaker.Domain"
    property_name = "HomeEfsFileSystemCreation"
    auto_mount = "DefaultUserSettings.AutoMountHomeEFS"
    model = root / "model/dev/123456789012/sagemaker.properties"
    design = root / "docs/designs/dev/123456789012/sagemaker.md"
    design.parent.mkdir(parents=True)
    write_model(
        model.with_name("cloudformation-stacks.properties"),
        {
            "desired.stack.001.name": "fixture",
            "desired.stack.001.placementName": "fixture",
            "desired.stack.001.template": "fixture.yaml",
            "desired.stack.001.parameters": "fixture.json",
            "desired.stack.001.deployOrder": "1",
            "display.stack.001.comment": "テスト用のスタック",
        },
    )
    base_rows = [
        ("DomainName", "`fixture-domain`"),
        ("AuthMode", "`IAM`"),
        (
            "DefaultUserSettings.ExecutionRole",
            "`arn:aws:iam::123456789012:role/fixture-domain`",
        ),
    ]
    setting = registry(definitions, "sagemaker").properties[f"{kind}.{property_name}"]
    assert project(setting, {"HomeEfsFileSystemId": "fs-12345678"}) == MISSING
    assert project(setting, {}) == MISSING

    for value in (None, "Enabled", "Disabled", "Enable", "true"):
        rows = list(base_rows)
        if value in {None, "Disabled"}:
            rows.append((auto_mount, "`Enabled`"))
        if value is not None:
            rows.append((property_name, f"`{value}`"))
        values = fixture("sagemaker", kind, "fixture-domain", rows)
        values["desired.resource.007.resourceMode"] = "CREATE"
        values["desired.resource.007.cfn-logicalId"] = "fixture-Domain"
        write_model(model, values)
        saved = load_model(model)
        assert saved.authoritative == values
        findings = check_model_inputs(
            model, saved.authoritative, root, definitions_root=definitions
        )
        if value in {"Enable", "true"}:
            assert any(
                property_name in error and "must be one of" in error
                for error in findings.errors
            ), findings.errors
            continue
        assert not findings.errors, findings.errors

        rendered = markdown_for(
            design, saved.values, root, definitions_root=definitions
        )
        if value in {None, "Disabled"}:
            assert f"| {auto_mount} | `Enabled` |" in rendered
        else:
            assert auto_mount not in rendered
        if value is None:
            assert property_name not in rendered
        else:
            assert f"| {property_name} | `{value}` |" in rendered
            assert project(setting, {property_name: value}) == value
        design.write_text(rendered, encoding="utf-8")
        validate_views(
            root, root, [design], {design: saved.values}, definitions_root=definitions
        )

    schema = DesignSchemaCatalog(definitions)
    assert schema.typed_literal_errors(kind, property_name, False)
    print("SageMaker Domain home EFS: PASS (Model, View, provider field)")


if __name__ == "__main__":
    with patch.object(
        socket, "socket", side_effect=AssertionError("network forbidden")
    ):
        with TemporaryDirectory(prefix="mapping-display-") as directory:
            check(Path(directory))
