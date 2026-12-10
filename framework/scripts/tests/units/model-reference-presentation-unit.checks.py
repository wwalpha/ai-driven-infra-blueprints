"""Shared position-bound links through existing service displays; no AWS access."""

import copy
import html
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from design.common import code
from design.document import DesignIndex
from design.layout import expanded_display_rows
from design.policy_tables import (
    Policy,
    collapsed_policy_lines,
    policy_document_lines,
    policy_lines,
    policy_sub_resource,
    rendered_design,
    validate_policy_artifacts,
)
from model.core import (
    ModelNeedsFixError,
    ReferenceResolutionError,
    literal,
    validate_authority,
)
from model.identity import COUNTERS
from model.projection import (
    deployment_bucket,
    document_references,
    generated_document,
    reference_display,
    reference_resolver,
)
from model.reference_nodes import parse
from model.reference_presentation import Position, Presentation
from model.reference_values import ReferenceValue, reference_value
from model.render import generate_files, generate_markdown
from model.sources import Scope, load_model
from services.route53 import display as route53
from support.model_design_fixtures import collapsed_json
from support.model_reference_fixtures import (
    FRAMEWORK,
    project,
    reference,
    resource,
    resource_values,
    save,
    write,
)
from support.pytest_cli import run
from utils.aws_mappings import mapping_alias
from utils.input_cache import input_context

from model import dependency_index

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


def model_setup(tmp_path, *, build_index):
    with (
        mapping_alias(FRAMEWORK, tmp_path),
        patch("socket.socket", side_effect=AssertionError("network forbidden")),
    ):
        for service, kind, field, name in (
            ("s3", "S3.Bucket", "BucketName", "shared-name"),
            ("codebuild", "CodeBuild.Project", "Name", "shared-name"),
            ("codecommit", "CodeCommit.Repository", "RepositoryName", "repository"),
            ("ssm", "SSM.Parameter", "Name", "/build/parameter"),
            ("secretsmanager", "SecretsManager.Secret", "Name", "build-secret"),
        ):
            scope, values = resource_values(tmp_path, service, kind, attribute=field)
            values["desired.row.001-001.value"] = "`" + name + "`"
            values["desired.resource.001.anchor"] = service + "-saved-anchor"
            write(scope, values)
        if build_index:
            project(tmp_path)
        else:
            project(tmp_path, build_index=False)
        yield tmp_path


@pytest.fixture
def models(tmp_path):
    yield from model_setup(tmp_path, build_index=False)


def test_fixture_initialization_and_normal_save_are_independent(tmp_path):
    check = TestCase()
    context = model_setup(tmp_path, build_index=True)
    with patch.object(
        dependency_index, "rebuild", wraps=dependency_index.rebuild
    ) as rebuild:
        try:
            root = next(context)
            check.assertEqual(rebuild.call_count, 1)
            before = {
                path: path.read_bytes()
                for path in (root / "model").rglob("*.properties")
            }
            check.assertEqual(len(dependency_index.load(root)["models"]), 7)
            scope = Scope(root, "qa", "team", "s3")
            values = dict(load_model(scope).authoritative)
            values["desired.row.001-001.value"] = "`changed-bucket`"
            save(scope, values)
            check.assertEqual(rebuild.call_count, 2)
            check.assertEqual(
                load_model(scope).authoritative["desired.row.001-001.value"],
                "`changed-bucket`",
            )
            check.assertTrue(dependency_index.load(root)["models"])
            check.assertTrue(
                all(
                    path == scope.path or path.read_bytes() == raw
                    for path, raw in before.items()
                )
            )
        finally:
            context.close()


def consumer(root, service="glue", kind="Glue.Job"):
    scope, values = resource_values(root, service, kind, attribute="Name")
    values["desired.row.001-001.value"] = "`consumer`"
    return scope, values, root / "docs/designs/qa/team" / (service + ".md")


def add(values, kind, field, value, *, number=2, comment="参照元"):
    rid = f"001-{number:03d}"
    values[f"desired.row.{rid}.property"] = kind + "." + field
    values[f"desired.row.{rid}.value"] = (
        "`"
        + (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
        + "`"
    )
    values[f"desired.row.{rid}.comment"] = comment
    return rid


def restore(path, markdown, values, *, check_display=True):
    document = DesignIndex(FRAMEWORK, check_display=check_display).get(
        path, text=markdown, values=values
    )
    return "\n".join(document.raw.display_lines)


@pytest.mark.parametrize(
    ("service", "kind", "attribute", "resource_type", "logical_id", "label"),
    [
        (
            "s3",
            "S3.Bucket",
            "BucketName",
            "AWS::S3::Object",
            "S3_Bucket_001",
            "shared-name",
        ),
        (
            "lambda",
            "Lambda.Function",
            "FunctionName",
            "AWS::Lambda::Function",
            "Lambda_Function_001",
            "function-name",
        ),
    ],
)
def test_cloudtrail_reference_array_roundtrip(
    models, service, kind, attribute, resource_type, logical_id, label
):
    if service == "lambda":
        target, target_values = resource_values(
            models, service, kind, attribute=attribute
        )
        target_values["desired.row.001-001.value"] = "`function-name`"
        target_values["desired.resource.001.anchor"] = "lambda-saved-anchor"
        write(target, target_values)
    scope, values, path = consumer(models, "cloudtrail", "CloudTrail.Trail")
    values["desired.row.001-001.property"] = "CloudTrail.Trail.TrailName"
    add(
        values,
        "CloudTrail.Trail",
        "EventSelectors[].DataResources[].Type",
        resource_type,
    )
    add(
        values,
        "CloudTrail.Trail",
        "EventSelectors[].DataResources[].Values",
        [reference(logical_id, "ObjectArn" if service == "s3" else "Arn")],
        number=3,
    )
    write(scope, values)
    before = copy.deepcopy(values)
    tables = []
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK, reference_tables=tables)
        link = f"[{label}]({service}.md#{service}-saved-anchor)"
        assert f"| {link} |" in markdown, markdown
        assert '`["`' not in markdown and '`"]`' not in markdown
        assert "CloudTrail.Trail.EventSelectors[].DataResources[].Values" in restore(
            path, markdown, values
        )
        assert json.loads(literal(values["desired.row.001-003.value"])) == [
            reference(logical_id, "ObjectArn" if service == "s3" else "Arn")
        ]
        assert values == before
        with pytest.raises(ValueError, match="Model expected display"):
            restore(
                path,
                markdown.replace(f"{service}-saved-anchor", "wrong-anchor"),
                values,
            )


@pytest.mark.parametrize(
    "value",
    [
        [],
        [reference("S3_Bucket_001", "ObjectArn")] * 2,
        [reference("CodeBuild_Project_001", "Arn")],
        [reference("S3_Bucket_001", "InvalidAttribute")],
    ],
)
def test_cloudtrail_invalid_reference_array_is_not_silently_accepted(models, value):
    scope, values, path = consumer(models, "cloudtrail", "CloudTrail.Trail")
    values["desired.row.001-001.property"] = "CloudTrail.Trail.TrailName"
    add(
        values,
        "CloudTrail.Trail",
        "EventSelectors[].DataResources[].Type",
        "AWS::S3::Object",
    )
    add(
        values,
        "CloudTrail.Trail",
        "EventSelectors[].DataResources[].Values",
        value,
        number=3,
    )
    write(scope, values)
    with pytest.raises(ValueError):
        markdown = generate_markdown(path, values, FRAMEWORK)
        restore(path, markdown, values)


def test_cloudtrail_pending_reference_is_not_invalid_model(models):
    target, target_values = resource_values(
        models, "lambda", "Lambda.Function", attribute="Arn", observed="PENDING_DEPLOY"
    )
    add(target_values, "Lambda.Function", "FunctionName", "confirmed-label")
    write(target, target_values)
    validate_authority(target_values)
    scope, values, path = consumer(models, "cloudtrail", "CloudTrail.Trail")
    values["desired.row.001-001.property"] = "CloudTrail.Trail.TrailName"
    add(
        values,
        "CloudTrail.Trail",
        "EventSelectors[].DataResources[].Type",
        "AWS::Lambda::Function",
    )
    ref = reference("Lambda_Function_001", "Arn")
    add(
        values,
        "CloudTrail.Trail",
        "EventSelectors[].DataResources[].Values",
        [ref],
        number=3,
    )
    write(scope, values)
    before = copy.deepcopy(values)
    producer_before = target.path.read_bytes()
    with input_context(read_only=True):
        resolver = reference_resolver(values, scope, models)
        result = reference_value(resolver, scope, parse(ref))
        assert result.status == "resolved", result
        markdown = generate_markdown(path, values, FRAMEWORK)
        assert "[confirmed-label](lambda.md#saved-001)" in markdown
        assert "$modelRef" not in markdown
        assert "CloudTrail.Trail.EventSelectors[].DataResources[].Values" in restore(
            path, markdown, values
        )
        assert values == before and target.path.read_bytes() == producer_before
        with pytest.raises(ValueError, match="Model expected display"):
            restore(
                path, markdown.replace("lambda.md#saved-001", "lambda.md#wrong"), values
            )


def test_cloudtrail_unconfirmed_name_does_not_emit_raw_reference(models):
    target, target_values = resource_values(
        models,
        "lambda",
        "Lambda.Function",
        attribute="FunctionName",
        observed="PENDING_DEPLOY",
    )
    write(target, target_values)
    validate_authority(target_values)
    scope, values, path = consumer(models, "cloudtrail", "CloudTrail.Trail")
    values["desired.row.001-001.property"] = "CloudTrail.Trail.TrailName"
    add(
        values,
        "CloudTrail.Trail",
        "EventSelectors[].DataResources[].Type",
        "AWS::Lambda::Function",
    )
    add(
        values,
        "CloudTrail.Trail",
        "EventSelectors[].DataResources[].Values",
        [reference("Lambda_Function_001", "Arn")],
        number=3,
    )
    write(scope, values)
    with pytest.raises(ReferenceResolutionError):
        generate_markdown(path, values, FRAMEWORK)


@pytest.mark.parametrize("fault", ["missing", "duplicate"])
def test_cloudtrail_invalid_target_rejected_during_generation(models, fault):
    logical_id = "S3_Bucket_999" if fault == "missing" else "S3_Bucket_001"
    if fault == "duplicate":
        resource(models, "duplicate", "S3.Bucket", attribute="BucketName")
    scope, values, path = consumer(models, "cloudtrail", "CloudTrail.Trail")
    values["desired.row.001-001.property"] = "CloudTrail.Trail.TrailName"
    add(
        values,
        "CloudTrail.Trail",
        "EventSelectors[].DataResources[].Type",
        "AWS::S3::Object",
    )
    add(
        values,
        "CloudTrail.Trail",
        "EventSelectors[].DataResources[].Values",
        [reference(logical_id, "ObjectArn")],
        number=3,
    )
    write(scope, values)
    with pytest.raises(ModelNeedsFixError):
        generate_markdown(path, values, FRAMEWORK)


def test_positions_glue_equal_names_escaping_and_roundtrip(models):
    scope, values, path = consumer(models)
    args = {
        "--bucket/~": reference("S3_Bucket_001", "BucketName"),
        "--project": reference("CodeBuild_Project_001", "Name"),
        "--literal": "shared-name",
    }
    rid = add(values, "Glue.Job", "DefaultArguments", args)
    exact_link = "[shared-name](s3.md#s3-saved-anchor)"
    add(values, "Glue.Job", "Description", exact_link, number=3, comment=exact_link)
    _, other = resource_values(
        models, "glue", "Glue.Job", attribute="Name", number="002"
    )
    other["desired.row.002-001.value"] = "`other-job`"
    other["desired.row.002-002.property"] = "Glue.Job.Description"
    other["desired.row.002-002.value"] = "`" + exact_link + "`"
    other["desired.row.002-002.comment"] = exact_link
    values.update(other)
    write(scope, values)
    before = copy.deepcopy(values)
    with input_context(read_only=True):
        presentation = Presentation(values, path, models)
        assert set(presentation.references) == {
            Position(rid, "value", "/--bucket~1~0"),
            Position(rid, "value", "/--project"),
        }
        markdown = generate_markdown(path, values, FRAMEWORK)
        assert "[shared-name](s3.md#s3-saved-anchor)" in markdown
        assert "[shared-name](codebuild.md#codebuild-saved-anchor)" in markdown
        literal_line = next(
            line
            for line in markdown.splitlines()
            if 'DefaultArguments["--literal"]' in line
        )
        assert "| `shared-name` |" in literal_line
        descriptions = [
            line
            for line in markdown.splitlines()
            if line.split(" | ")[1:2] == ["Description"]
        ]
        assert len(descriptions) == 2
        assert all(
            "| `" + exact_link + "` | " + exact_link + " |" in line
            for line in descriptions
        )
        assert "glue-arguments-source:" in markdown
        assert "$modelRef" not in markdown
        assert generate_markdown(path, values, FRAMEWORK) == markdown
        semantic = restore(path, markdown, values)
        assert json.dumps(args, ensure_ascii=False) in semantic
        assert "参照元" in semantic and values == before
        for target in ("s3.md#s3-saved-anchor", "codebuild.md#codebuild-saved-anchor"):
            changed = markdown.replace(target, "s3.md#wrong-anchor", 1)
            with pytest.raises(ValueError, match="Model expected display"):
                restore(path, changed, values)


@pytest.mark.parametrize("decorated", [False, True])
def test_exact_link_literals_and_typed_positions_in_shared_cell(models, decorated):
    scope, values, path = consumer(models, "lambda", "Lambda.Function")
    values["desired.row.001-001.property"] = "Lambda.Function.FunctionName"
    link = "[shared-name](s3.md#s3-saved-anchor)"
    args = {
        "typed": reference("S3_Bucket_001", "BucketName"),
        "literal": link,
        "other": reference("CodeBuild_Project_001", "Name"),
    }
    if decorated:
        args["decoration"] = "<tag>&`text`"
    rid = add(values, "Lambda.Function", "Environment.Variables", args, comment=link)
    before = copy.deepcopy(values)
    presentation = Presentation(values, path, models)
    assert set(presentation.references) == {
        Position(rid, "value", "/typed"),
        Position(rid, "value", "/other"),
    }
    # Exercise the shared display boundary directly: JSON authority validation
    # independently rejects Markdown links inside JSON and is not weakened here.
    projected = reference_display(values, path, models)
    baseline_row = [
        rid,
        values[f"desired.row.{rid}.property"],
        projected[f"desired.row.{rid}.value"],
        link,
    ]
    marked_row = presentation.rows([baseline_row])[0]
    baseline = ["| " + code(literal(baseline_row[2])) + " | " + link + " |"]
    marked = ["| " + code(literal(marked_row[2])) + " | " + link + " |"]
    displayed = presentation.lines(baseline, marked)
    mixed = displayed[0]
    opening, closing = ("<code>", "</code>") if decorated else ("`", "`")
    assert closing + link + opening in mixed
    assert opening + '", "literal": "' + link + '", "other": "' + closing in mixed
    assert (
        closing + "[shared-name](codebuild.md#codebuild-saved-anchor)" + opening
        in mixed
    )
    assert mixed.endswith(" | " + link + " |")
    if decorated:
        assert "&lt;tag&gt;&amp;`text`" in mixed
    assert not any(token in mixed for token in presentation.tokens)
    assert presentation.lines(baseline, marked) == displayed
    assert values == before


def test_marker_collision_and_comment_source_preservation(models):
    scope, values, path = consumer(models)
    collision = "[blueprint-reference-0](#blueprint-reference-0)"
    add(
        values,
        "Glue.Job",
        "DefaultArguments",
        {"--input": reference("S3_Bucket_001", "BucketName")},
    )
    add(values, "Glue.Job", "Description", collision, number=3)
    # Also cover a candidate marker authored with JSON Unicode escapes.
    values["desired.row.001-003.comment"] = (
        '{"collision": "\\u0062lueprint-reference-x0"}'
    )
    with input_context(read_only=True):
        link = "[source & <tag>](s3.md#s3-saved-anchor)"
        with patch.object(Presentation, "link", return_value=link):
            presentation = Presentation(values, path, models)
        assert all(
            "blueprint-reference-xx" in marker for marker in presentation.marker_links
        )
        marker = next(iter(presentation.marker_links))
        escaped = html.escape(marker, quote=False)
        assert escaped != marker
        token = presentation.tokens[0]
        similar = marker.replace("#s3-saved-anchor", "#different-anchor")
        unknown = marker.replace(token, token[:-1] + "0-")
        assert presentation.cell("baseline", similar) == "baseline"
        assert (
            presentation.fragment(f"`{similar}` `{unknown}`") == f"`{similar}` `{unknown}`"
        )
        assert (
            presentation.fragment(f"<code>{escaped} / {marker} / {unknown}</code>")
            == f"{link}<code> / </code>{link}<code> / {unknown}</code>"
        )
        assert presentation.unmark(f"{token} {unknown}") == f" {unknown}"
        baseline = [
            "| `ordinary` | <!-- source: " + link + " --> comment " + link + " |"
        ]
        marked = [
            "| `"
            + marker
            + "` | <!-- source: "
            + marker
            + " --> comment "
            + link
            + " |"
        ]
        assert presentation.lines(baseline, marked) == [
            "| " + link + " | <!-- source: " + link + " --> comment " + link + " |"
        ]
        markdown = generate_markdown(path, values, FRAMEWORK)
        assert "| `" + collision + "` |" in markdown
        assert "glue-arguments-source:" in markdown
        assert not any(token in markdown for token in presentation.tokens)
        assert (
            presentation.cell(
                "``<br><code>ordinary</code><br>`resolved`",
                "``<br><code>ordinary</code><br>`" + marker + "`",
            )
            == "``<br><code>ordinary</code><br>" + link
        )
        assert "$modelRef" in restore(path, markdown, values)


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "duplicate",
        "invalid-attribute",
        "ambiguous-anchor",
    ],
)
def test_no_guessed_destination(models, fault):
    scope, values, path = consumer(models)
    logical, attribute = "S3_Bucket_001", "BucketName"
    producer_path = models / "model/qa/team/s3.properties"
    # Each fault changes only the synthetic producer, never a live Model.
    if fault == "missing":
        logical = "S3_Bucket_999"
    elif fault == "duplicate":
        resource(models, "duplicate", "S3.Bucket", attribute="BucketName")
    elif fault == "invalid-attribute":
        attribute = "RoleName"
    else:
        from_values = dict(load_model(producer_path).authoritative)
        if fault == "pending":
            from_values["observed.row.001-001.value"] = "`PENDING_DEPLOY`"
        elif fault == "unconfirmed-name":
            from_values["desired.row.001-001.value"] = "`UNSET`"
        else:
            for key, value in list(from_values.items()):
                if ".resource.001." in key or ".row.001-" in key:
                    from_values[
                        key.replace(".001.", ".002.").replace(".001-", ".002-")
                    ] = value.replace("S3_Bucket_001", "S3_Bucket_002")
            from_values[COUNTERS] = json.dumps({"S3.Bucket": 2})
        write(Scope(models, "qa", "team", "s3"), from_values)
    rid = add(
        values,
        "Glue.Job",
        "DefaultArguments",
        {"--input": reference(logical, attribute)},
    )
    with input_context(read_only=True):
        presentation = Presentation(values, path, models)
        markdown = generate_markdown(path, values, FRAMEWORK)
        assert "[shared-name]" not in markdown
        if fault in {"missing", "duplicate", "invalid-attribute", "unconfirmed-name"}:
            assert "$modelRef" in markdown
        else:
            ref = presentation.references[Position(rid, "value", "/--input")]
            assert ref.link is None
            if fault == "pending":
                assert ref.value == "shared-name"


def test_array_indexes_duplicates_and_generic_service(models):
    producer, first = resource_values(
        models, "subnet", "EC2.Subnet", attribute="SubnetId", observed="subnet-11111111"
    )
    _, second = resource_values(
        models,
        "subnet",
        "EC2.Subnet",
        attribute="SubnetId",
        observed="subnet-22222222",
        number="002",
    )
    first.update(second)
    for number in ("001", "002"):
        first[f"desired.resource.{number}.resourceMode"] = "IMPORT"
        first[f"desired.row.{number}-002.property"] = "EC2.Subnet.Name"
        first[f"desired.row.{number}-002.value"] = "`shared-subnet`"
        first[f"desired.row.{number}-002.comment"] = "名前"
    write(producer, first)
    scope, values, path = consumer(models, "lambda", "Lambda.Function")
    values["desired.row.001-001.property"] = "Lambda.Function.FunctionName"
    items = [
        reference("EC2_Subnet_001", "SubnetId"),
        "subnet-11111111",
        reference("EC2_Subnet_002", "SubnetId"),
        reference("EC2_Subnet_001", "SubnetId"),
    ]
    rid = add(values, "Lambda.Function", "VpcConfig.SubnetIds", items)
    with input_context(read_only=True):
        presentation = Presentation(values, path, models)
        assert [pos.pointer for pos in presentation.references] == ["/0", "/2", "/3"]
        markdown = generate_markdown(path, values, FRAMEWORK)
        lines = [
            line for line in markdown.splitlines() if "| VpcConfig.SubnetIds[" in line
        ]
        assert len(lines) == 4
        assert "[subnet-11111111](subnet.md#saved-001)" in lines[0]
        assert "| `subnet-11111111` |" in lines[1]
        assert "[subnet-22222222](subnet.md#saved-002)" in lines[2]
        assert "[subnet-11111111](subnet.md#saved-001)" in lines[3]
        assert json.dumps(items) in restore(path, markdown, values)
        assert Position(rid, "value", "/3") in presentation.references


def test_same_file_and_existing_link(models):
    scope, values, path = consumer(models)
    add(
        values,
        "Glue.Job",
        "DefaultArguments",
        {"--self": reference("Glue_Job_001", "Name")},
    )
    with input_context(read_only=True):
        presentation = Presentation(values, path, models)
        assert not presentation.tokens
        plain = "`blueprint-reference-0-`"
        assert presentation.fragment(plain) == presentation.unmark(plain) == plain
        assert presentation.cell(plain, plain) == plain
        markdown = generate_markdown(path, values, FRAMEWORK)
        assert "| `consumer` | <!-- glue-arguments-source:" in markdown
        assert "$modelRef" in restore(path, markdown, values)


@pytest.mark.parametrize(
    "case", ["single", "multiple", "literal", "empty", "empty_spaces", "split"]
)
@pytest.mark.parametrize("observed", ["subnet-11111111", "PENDING_DEPLOY"])
def test_linked_array_uses_model_rows_without_metadata(models, case, observed):
    producer, subnet = resource_values(
        models, "subnet", "EC2.Subnet", attribute="SubnetId", observed=observed
    )
    subnet["desired.resource.001.resourceMode"] = "IMPORT"
    write(producer, subnet)
    scope, values, path = consumer(models, "lambda", "Lambda.Function")
    values["desired.row.001-001.property"] = "Lambda.Function.FunctionName"
    ref = reference("EC2_Subnet_001", "SubnetId")
    items = {
        "single": [ref],
        "multiple": [ref, "subnet-literal", ref],
        "literal": ["subnet-a", "subnet-b"],
        "empty": [],
        "empty_spaces": [],
        "split": [ref, "subnet-literal"],
    }[case]
    add(values, "Lambda.Function", "VpcConfig.SubnetIds", items, comment="配置先")
    if case == "empty_spaces":
        values["desired.row.001-002.value"] = "`[ ]`"
    if case == "split":
        add(
            values,
            "Lambda.Function",
            "VpcConfig.SubnetIds",
            [ref],
            number=3,
            comment="追加先",
        )
    write(scope, values)
    before = scope.path.read_bytes()
    saved_values = copy.deepcopy(values)
    tables = []
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK, reference_tables=tables)
        assert "subnet-list-source" not in markdown
        lines = [
            line for line in markdown.splitlines() if "| VpcConfig.SubnetIds" in line
        ]
        assert len(lines) == (
            3 if case in {"multiple", "split"} else 2 if case == "literal" else 1
        )
        if case in {"empty", "empty_spaces"}:
            expected = values["desired.row.001-002.value"]
            assert f"| VpcConfig.SubnetIds | {expected} |" in lines[0]
            assert "<details>" not in markdown
        else:
            assert all(f"SubnetIds[{i}]" in line for i, line in enumerate(lines, 1))
        semantic = restore(path, markdown, values)
        assert values["desired.row.001-002.value"] in semantic
        if case == "split":
            assert values["desired.row.001-003.value"] in semantic
            assert "追加先" in semantic
        assert generate_markdown(path, values, FRAMEWORK) == markdown
        assert values == saved_values and scope.path.read_bytes() == before
        changes = [
            markdown.replace(lines[0], "", 1),
            markdown.replace(lines[0], lines[0] + "\n" + lines[0], 1),
            markdown.replace("配置先", "変更", 1),
        ]
        if case not in {"empty", "empty_spaces"}:
            changes.extend(
                [
                    markdown.replace("SubnetIds[1]", "SubnetIds[2]", 1),
                    markdown.replace(
                        lines[0], lines[0].replace("subnet", "changed", 1), 1
                    ),
                ]
            )
        if len(lines) > 1:
            changes.append(
                markdown.replace(
                    lines[0] + "\n" + lines[1], lines[1] + "\n" + lines[0], 1
                )
            )
        for changed in changes:
            assert changed != markdown
            with pytest.raises(ValueError):
                expanded_display_rows(
                    changed.splitlines(), FRAMEWORK, reference_tables=tables
                )
        for changed in (
            markdown.replace(
                "resource-logical-id: Lambda_Function_001",
                "resource-logical-id: Lambda_Function_002",
            ),
            markdown.replace('id="saved-001"', 'id="changed-anchor"'),
            markdown.replace("配置先", '<!-- subnet-list-source: "[]" --> 配置先', 1),
        ):
            assert changed != markdown
            with pytest.raises(ValueError):
                restore(path, changed, values)


def test_codebuild_empty_linked_array_uses_model(models):
    scope, values, path = consumer(models, "codebuild", "CodeBuild.Project")
    add(values, "CodeBuild.Project", "VpcConfig.Subnets", [])
    before = copy.deepcopy(values)
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK)
        assert "| VpcConfig.Subnets | `[]` |" in markdown
        assert "<details>" not in markdown
        assert "subnet-list-source" not in markdown
        assert values["desired.row.001-002.value"] in restore(path, markdown, values)
        assert values == before


@pytest.mark.parametrize("observed", [None, "PENDING_DEPLOY", "vpc-12345678"])
def test_vpc_self_and_other_reference_display(models, observed):
    scope, values = resource_values(
        models, "vpc", "EC2.VPC", attribute="VpcId", observed=observed
    )
    values["desired.resource.001.resourceMode"] = "IMPORT" if observed else "CREATE"
    add(values, "EC2.VPC", "CidrBlock", "10.0.0.0/16")
    _, other = resource_values(
        models, "vpc", "EC2.VPC", attribute="VpcId", number="002", observed=observed
    )
    other["desired.resource.002.resourceMode"] = "IMPORT"
    values.update(other)
    values["desired.row.002-002.property"] = "EC2.VPC.CidrBlock"
    values["desired.row.002-002.value"] = "`10.1.0.0/16`"
    values["desired.row.002-002.comment"] = "CIDR"
    write(scope, values)
    path = models / "docs/designs/qa/team/vpc.md"
    before = copy.deepcopy(values)
    with input_context(read_only=True):
        presentation = Presentation(values, path, models)
        own = presentation.references[Position("001-001", "value", "")]
        expected = observed or "PENDING_DEPLOY"
        TestCase().assertEqual(own.value, expected)
        TestCase().assertIsNone(own.link)
        markdown = generate_markdown(path, values, FRAMEWORK)
        TestCase().assertIn("`" + expected + "`", markdown)
        TestCase().assertNotIn("[" + expected + "](#saved-001)", markdown)
        TestCase().assertIn("10.0.0.0/16", markdown)
        TestCase().assertIn("$modelRef", restore(path, markdown, values))
        TestCase().assertEqual(generate_markdown(path, values, FRAMEWORK), markdown)
        TestCase().assertEqual(values, before)


def test_same_file_other_resource_link(models):
    scope, values, path = consumer(models)
    _, other = resource_values(
        models, "glue", "Glue.Job", attribute="Name", number="002"
    )
    other["desired.row.002-001.value"] = "`other-job`"
    values.update(other)
    add(
        values,
        "Glue.Job",
        "DefaultArguments",
        {
            "--self": reference("Glue_Job_001", "Name"),
            "--other": reference("Glue_Job_002", "Name"),
            "--literal": "other-job",
        },
    )
    write(scope, values)
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK)
        TestCase().assertIn("[other-job](#saved-002)", markdown)
        TestCase().assertIn("`consumer`", markdown)
        TestCase().assertNotIn(
            "[consumer](#saved-001) | <!-- glue-arguments-source:", markdown
        )
        TestCase().assertIn("$modelRef", restore(path, markdown, values))


def test_same_logical_id_in_other_scope_is_not_self(models):
    _, values, path = consumer(models)
    presentation = Presentation(values, path, models)
    other_scope = Scope(models, "qa", "other", "glue")
    resource_data = {
        "resourceType": "Glue.Job",
        "logicalId": "Glue_Job_001",
        "anchor": "saved-001",
    }
    snapshot = SimpleNamespace(scope=other_scope, authoritative=values)
    node = parse(reference("Glue_Job_001", "Name"))
    with (
        patch(
            "model.reference_presentation.resolve",
            return_value=(snapshot, "001", resource_data, "Name"),
        ),
        patch(
            "model.reference_presentation.render.resource_presentation",
            return_value=("consumer", None, None),
        ),
    ):
        link = presentation.link(
            node,
            position=Position("001-001", "value", ""),
            result=ReferenceValue("resolved", "consumer"),
        )
    TestCase().assertEqual(link, "[consumer](../other/glue.md#saved-001)")


@pytest.mark.parametrize(
    "variable_type,logical,attribute",
    [
        ("PARAMETER_STORE", "SSM_Parameter_001", "Name"),
        ("SECRETS_MANAGER", "SecretsManager_Secret_001", "Name"),
    ],
)
def test_codebuild_variable_connection(models, variable_type, logical, attribute):
    scope, values, path = consumer(models, "codebuild", "CodeBuild.Project")
    for number, field, value in (
        (2, "Name", "TOKEN"),
        (3, "Type", variable_type),
        (4, "Value", reference(logical, attribute)),
    ):
        add(
            values,
            "CodeBuild.Project",
            "Environment.EnvironmentVariables[]." + field,
            value,
            number=number,
        )
    markdown = generate_markdown(path, values, FRAMEWORK)
    line = next(
        line
        for line in markdown.splitlines()
        if "Environment.Variables[1].TOKEN" in line
    )
    assert "](" in line and "codebuild-variable-type:" in line
    assert "$modelRef" in restore(path, markdown, values)
    values["desired.row.001-003.value"] = "`PLAINTEXT`"
    with pytest.raises(ValueError, match="PLAINTEXT"):
        generate_markdown(path, values, FRAMEWORK)


@pytest.mark.parametrize(
    "key,logical,attribute,category,provider,service,label",
    [
        (
            "RepositoryName",
            "CodeCommit_Repository_001",
            "Name",
            "Source",
            "CodeCommit",
            "codecommit",
            "repository",
        ),
        (
            "ProjectName",
            "CodeBuild_Project_001",
            "Name",
            "Build",
            "CodeBuild",
            "codebuild",
            "shared-name",
        ),
        (
            "S3Bucket",
            "S3_Bucket_001",
            "BucketName",
            "Source",
            "S3",
            "s3",
            "shared-name",
        ),
    ],
)
def test_pipeline_configuration_positions(
    models, key, logical, attribute, category, provider, service, label
):
    scope, values, path = consumer(models, "codepipeline", "CodePipeline.Pipeline")
    number = 2
    for index in (1, 2):
        for field, value in (
            ("Name", f"action-{index}"),
            ("ActionTypeId.Category", category),
            ("ActionTypeId.Owner", "AWS"),
            ("ActionTypeId.Provider", provider),
            ("ActionTypeId.Version", "1"),
            ("Configuration", {key: reference(logical, attribute), "Literal": label}),
        ):
            add(
                values,
                "CodePipeline.Pipeline",
                "Stages[].Actions[]." + field,
                value,
                number=number,
                comment=f"{key}: 参照 / Literal: 通常"
                if field == "Configuration"
                else "アクション",
            )
            number += 1
    add(values, "CodePipeline.Pipeline", "Stages[].Name", "stage", number=number)
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK)
        for index in (1, 2):
            line = next(
                line
                for line in markdown.splitlines()
                if f"Actions[{index}].Configuration.{key} |" in line
            )
            assert f"[{label}]({service}.md#{service}-saved-anchor)" in line
            line = next(
                line
                for line in markdown.splitlines()
                if f"Actions[{index}].Configuration.Literal |" in line
            )
            assert f"| `{label}` |" in line
        semantic = restore(path, markdown, values)
        assert semantic.count("$modelRef") == 2


@pytest.mark.parametrize(
    "field,producer_kind,attribute",
    [
        ("VpcId", "EC2.VPC", "VpcId"),
        ("Subnets", "EC2.Subnet", "SubnetId"),
        ("SecurityGroupIds", "EC2.SecurityGroup", "GroupId"),
    ],
)
def test_codebuild_vpc_connection(models, field, producer_kind, attribute):
    producer, props = resource_values(
        models,
        "network",
        producer_kind,
        attribute=attribute,
        observed="vpc-11111111"
        if field == "VpcId"
        else "subnet-11111111"
        if field == "Subnets"
        else "sg-11111111",
    )
    props["desired.resource.001.resourceMode"] = "IMPORT"
    props["display.resource.001.label"] = "network-resource"
    write(producer, props)
    scope, values, path = consumer(models, "codebuild", "CodeBuild.Project")
    node = reference(producer_kind.replace(".", "_") + "_001", attribute)
    add(
        values,
        "CodeBuild.Project",
        "VpcConfig." + field,
        node if field == "VpcId" else [node],
    )
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK)
        line = next(
            line for line in markdown.splitlines() if f"| VpcConfig.{field}" in line
        )
        TestCase().assertIn(
            f"[{'vpc-11111111' if field == 'VpcId' else 'subnet-11111111' if field == 'Subnets' else 'sg-11111111'}](network.md#saved-001)",
            line,
        )
        assert "$modelRef" in restore(path, markdown, values)


@pytest.mark.parametrize(
    "consumer_service,consumer_kind,field,producer_service,producer_kind,name_field,name,attribute",
    [
        (
            "cloudtrail",
            "CloudTrail.Trail",
            "CloudWatchLogsLogGroupArn",
            "logs",
            "Logs.LogGroup",
            "LogGroupName",
            "/aws/cloudtrail/fixture",
            "Arn",
        ),
        (
            "cloudtrail",
            "CloudTrail.Trail",
            "CloudWatchLogsRoleArn",
            "iam",
            "IAM.Role",
            "RoleName",
            "fixture-role",
            "Arn",
        ),
        (
            "lambda",
            "Lambda.Function",
            "Role",
            "iam",
            "IAM.Role",
            "RoleName",
            "fixture-role",
            "Arn",
        ),
        (
            "lambda",
            "Lambda.Permission",
            "SourceArn",
            "s3",
            "S3.Bucket",
            "BucketName",
            "fixture-bucket",
            "Arn",
        ),
        (
            "lambda",
            "Lambda.Permission",
            "SourceArn",
            "events",
            "Events.Rule",
            "Name",
            "fixture-rule",
            "Arn",
        ),
        (
            "codebuild",
            "CodeBuild.Project",
            "ServiceRole",
            "iam",
            "IAM.Role",
            "RoleName",
            "fixture-role",
            "Arn",
        ),
        (
            "codepipeline",
            "CodePipeline.Pipeline",
            "RoleArn",
            "iam",
            "IAM.Role",
            "RoleName",
            "fixture-role",
            "Arn",
        ),
        (
            "s3",
            "S3.Bucket",
            "ReplicationConfiguration.Role",
            "iam",
            "IAM.Role",
            "RoleName",
            "fixture-role",
            "Arn",
        ),
        (
            "route53",
            "Route53.HostedZone",
            "QueryLoggingConfig.CloudWatchLogsLogGroupArn",
            "logs",
            "Logs.LogGroup",
            "LogGroupName",
            "/aws/cloudtrail/fixture",
            "Arn",
        ),
        (
            "firehose",
            "Firehose.DeliveryStream",
            "S3DestinationConfiguration.BucketARN",
            "s3",
            "S3.Bucket",
            "BucketName",
            "fixture-bucket",
            "Arn",
        ),
        (
            "firehose",
            "Firehose.DeliveryStream",
            "S3DestinationConfiguration.RoleARN",
            "iam",
            "IAM.Role",
            "RoleName",
            "fixture-role",
            "Arn",
        ),
        (
            "config",
            "Config.ConfigurationRecorder",
            "RoleARN",
            "iam",
            "IAM.Role",
            "RoleName",
            "fixture-role",
            "Arn",
        ),
        (
            "scheduler",
            "Scheduler.Schedule",
            "Target.RoleArn",
            "iam",
            "IAM.Role",
            "RoleName",
            "fixture-role",
            "Arn",
        ),
        (
            "ecs",
            "ECS.TaskDefinition",
            "TaskRoleArn",
            "iam",
            "IAM.Role",
            "RoleName",
            "fixture-role",
            "Arn",
        ),
    ],
)
def test_normal_resource_reference_labels(
    models,
    consumer_service,
    consumer_kind,
    field,
    producer_service,
    producer_kind,
    name_field,
    name,
    attribute,
):
    target, producer = resource_values(
        models, producer_service, producer_kind, attribute=name_field
    )
    producer["desired.row.001-001.value"] = f"`{name}`"
    write(target, producer)
    scope, values, path = consumer(models, consumer_service, consumer_kind)
    node = reference(producer_kind.replace(".", "_") + "_001", attribute)
    rid = add(values, consumer_kind, field, node)
    before = copy.deepcopy(values)
    presentation = Presentation(values, path, models)
    link = presentation.references[Position(rid, "value", "")].link
    assert link == f"[{name}]({producer_service}.md#saved-001)"
    execution = generated_document(
        node,
        models,
        resolver=reference_resolver(values, scope, models),
        scope=scope,
        property_name=consumer_kind + "." + field,
    )
    expected = {
        "Logs.LogGroup": "arn:aws:logs:ap-northeast-1:123456789012:log-group:/aws/cloudtrail/fixture:*",
        "IAM.Role": "arn:aws:iam::123456789012:role/fixture-role",
        "S3.Bucket": "arn:aws:s3:::fixture-bucket",
        "Events.Rule": "arn:aws:events:ap-northeast-1:123456789012:rule/fixture-rule",
    }
    assert execution == expected[producer_kind]
    if consumer_kind == "CloudTrail.Trail":
        values["desired.row.001-001.property"] = "CloudTrail.Trail.TrailName"
        before = copy.deepcopy(values)
        write(scope, values)
        with input_context(read_only=True):
            markdown = generate_markdown(path, values, FRAMEWORK)
            assert link in markdown
            assert "$modelRef" in restore(path, markdown, values)
            assert generate_markdown(path, values, FRAMEWORK) == markdown
    assert values == before


@pytest.mark.parametrize(
    ("observed", "index"),
    [
        ("vpce-03de8390963d671da", 1),
        ("PENDING_DEPLOY", 1),
        (None, 1),
        ("vpce-03de8390963d671da", 0),
    ],
)
def test_route53_endpoint_alias_expression_display(models, observed, index):
    target, endpoint = resource_values(
        models, "vpc-endpoint", "EC2.VPCEndpoint", attribute="Id"
    )
    if observed:
        endpoint["observed.row.001-001.value"] = "`" + observed + "`"
    add(endpoint, "EC2.VPCEndpoint", "Tags[].Key", "Name", number=2)
    add(endpoint, "EC2.VPCEndpoint", "Tags[].Value", "endpoint-name", number=3)
    write(target, endpoint)
    scope, values, path = consumer(models, "route53", "Route53.RecordSet")
    values["desired.row.001-001.property"] = "Route53.RecordSet.Name"
    expression = {
        "Fn::Select": [
            index,
            {
                "Fn::Split": [
                    ":",
                    {"Fn::Select": [0, reference("EC2_VPCEndpoint_001", "DnsEntries")]},
                ]
            },
        ]
    }
    rid = add(values, "Route53.RecordSet", "AliasTarget.DNSName", expression)
    before = copy.deepcopy(values)
    write(scope, values)
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK)
        if observed and index == 1:
            assert f"[{observed}](vpc-endpoint.md#saved-001)" in markdown, markdown
            line = next(
                line for line in markdown.splitlines() if "AliasTarget.DNSName" in line
            )
            assert "Fn::Select" not in line
        else:
            assert "Fn::Select" in markdown
        assert json.loads(literal(values[f"desired.row.{rid}.value"])) == expression
        assert (
            generated_document(
                expression,
                models,
                resolver=reference_resolver(values, scope, models),
                scope=scope,
                property_name="Route53.RecordSet.AliasTarget.DNSName",
            )
            == expression
        )
        assert "$modelRef" in restore(path, markdown, values)
        assert values == before


@pytest.mark.parametrize(
    ("observed_id", "dns"),
    [
        ("vpce-02771914003dc1188", "confirmed.example.com"),
        ("PENDING_DEPLOY", None),
        (None, None),
    ],
)
def test_route53_endpoint_record_expression_display(models, observed_id, dns):
    target, endpoint = resource_values(
        models, "vpc-endpoint", "EC2.VPCEndpoint", attribute="Id"
    )
    if observed_id:
        endpoint["observed.row.001-001.value"] = "`" + observed_id + "`"
    add(endpoint, "EC2.VPCEndpoint", "Tags[].Key", "Name", number=2)
    add(endpoint, "EC2.VPCEndpoint", "Tags[].Value", "endpoint-name", number=3)
    write(target, endpoint)
    scope, values, path = consumer(models, "route53", "Route53.RecordSet")
    values["desired.row.001-001.property"] = "Route53.RecordSet.Name"
    add(values, "Route53.RecordSet", "Type", "CNAME", number=3)
    expression = {
        "Fn::Select": [
            1,
            {
                "Fn::Split": [
                    ":",
                    {"Fn::Select": [1, reference("EC2_VPCEndpoint_001", "DnsEntries")]},
                ]
            },
        ]
    }
    other_expression = copy.deepcopy(expression)
    other_expression["Fn::Select"][0] = 0
    records = [expression, "example.com", other_expression]
    rid = add(values, "Route53.RecordSet", "ResourceRecords", records)
    if dns:
        values[f"observed.row.{rid}.value"] = json.dumps([dns, "example.com", "Z1"])
    before = copy.deepcopy(values)
    write(scope, values)
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK)
        lines = [line for line in markdown.splitlines() if "ResourceRecords[" in line]
        assert len(lines) == 3, markdown
        assert lines[0].split("|")[3].strip() == f"`{dns or '未確認'}`"
        assert "[endpoint-name](vpc-endpoint.md#saved-001)" in lines[0].split("|")[4]
        assert "example.com" in lines[1]
        assert "Fn::Select" in lines[2]
        assert json.loads(literal(values[f"desired.row.{rid}.value"])) == records
        assert (
            generated_document(
                records,
                models,
                resolver=reference_resolver(values, scope, models),
                scope=scope,
                property_name="Route53.RecordSet.ResourceRecords",
            )
            == records
        )
        assert "$modelRef" in restore(path, markdown, values)
        assert values == before


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("logical_only", "PENDING_DEPLOY"),
        ("pending_deploy", "PENDING_DEPLOY"),
        ("unresolved", None),
    ],
)
def test_route53_endpoint_identifier_reference_states(status, expected):
    node = parse(reference("EC2_VPCEndpoint_001", "DnsEntries"))
    with patch.object(route53, "reference_value", return_value=ReferenceValue(status)):
        assert route53.endpoint_id(node, None, None) == expected


def test_route53_scalar_record_endpoint_node():
    expression = {
        "Fn::Select": [
            1,
            {
                "Fn::Split": [
                    ":",
                    {"Fn::Select": [0, reference("EC2_VPCEndpoint_001", "DnsEntries")]},
                ]
            },
        ]
    }
    values = {"desired.row.001-002.property": "Route53.RecordSet.ResourceRecords[]"}
    found = route53.endpoint_nodes(values, "001-002", "value", expression)
    assert len(found) == 1
    assert found[0][0] is None and found[0][1].pointer == route53.POINTER


def test_policy_sub_reference_shows_link_and_path_without_changing_json(models):
    scope, values, path = consumer(models, "iam", "IAM.ManagedPolicy")
    values["desired.row.001-001.property"] = "IAM.ManagedPolicy.ManagedPolicyName"
    expression = {
        "Fn::Sub": [
            "${BucketArn}/staging/release/*",
            {"BucketArn": reference("S3_Bucket_001", "Arn")},
        ]
    }
    complex_expression = {
        "Fn::Sub": [
            "${BucketArn}/${Other}",
            {"BucketArn": reference("S3_Bucket_001", "Arn"), "Other": "suffix"},
        ]
    }
    document = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "ReadVersions",
                "Effect": "Allow",
                "Action": "s3:GetObjectVersionForReplication",
                "Resource": [expression, complex_expression],
            }
        ],
    }
    rid = add(values, "IAM.ManagedPolicy", "PolicyDocument", "placeholder")
    values[f"desired.row.{rid}.value"] = "[Policy](iam/policy.json)"
    values[f"desired.row.{rid}.document"] = json.dumps(document)
    write(scope, values)
    before = copy.deepcopy(values)
    files = generate_files(path, values, models)
    path.with_suffix("") / "policy.json"
    saved = collapsed_json(files[path])["Statement"][0]["Resource"]
    assert saved == [
        "arn:aws:s3:::shared-name/staging/release/*",
        "arn:aws:s3:::shared-name/suffix",
    ]
    assert saved[0] in files[path]
    assert "**参照テーブル**" not in files[path]
    assert values == before
    for file, text in files.items():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
    assert rendered_design(path, definitions_root=FRAMEWORK) == files[path]
    restore(path, files[path], values)


@pytest.mark.parametrize(
    "template,variables",
    [
        ("${Bucket}/x/${Other}", {"Bucket": "marker"}),
        ("prefix/${Bucket}/x", {"Bucket": "marker"}),
        ("${Bucket}/x", {"Bucket": "unresolved"}),
        ("${Bucket}/x", {"Bucket": "marker", "Other": "value"}),
    ],
)
def test_policy_sub_does_not_guess_complex_or_unlinked_references(template, variables):
    expression = {"Fn::Sub": [template, variables]}
    assert policy_sub_resource(expression, {"marker"}) == expression


def test_s3_bucket_policy_self_reference_links_only_bucket_arn(models):
    scope = Scope(models, "qa", "team", "s3")
    values = dict(load_model(scope).authoritative)
    path = models / "docs/designs/qa/team/s3.md"
    document = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "DenyInsecureTransport",
                "Effect": "Deny",
                "Principal": "*",
                "Action": "s3:*",
                "Resource": [
                    reference("S3_Bucket_001", "Arn"),
                    "arn:aws:s3:::shared-name/*",
                ],
                "Condition": {"Bool": {"aws:SecureTransport": "false"}},
            }
        ],
    }
    rid = add(values, "S3.BucketPolicy", "PolicyDocument", "placeholder")
    values[f"desired.row.{rid}.value"] = "[Policy](s3/policy.json)"
    values[f"desired.row.{rid}.document"] = json.dumps(document)
    write(scope, values)
    before = copy.deepcopy(values)
    files = generate_files(path, values, models)
    path.with_suffix("") / "policy.json"
    assert collapsed_json(files[path])["Statement"][0]["Resource"] == [
        "arn:aws:s3:::shared-name",
        "arn:aws:s3:::shared-name/*",
    ]
    content = files[path].split("<details>\n", 1)[1].split("\n</details>", 1)[0]
    block = content.split("```json\n", 1)[1].split("\n```", 1)[0]
    assert json.loads(block)["Statement"][0]["Resource"] == [
        "arn:aws:s3:::shared-name",
        "arn:aws:s3:::shared-name/*",
    ]
    assert "**参照テーブル**" not in content
    assert values == before
    restore(path, files[path], values)


def test_s3_policy_kms_condition_uses_name_and_execution_arn(models):
    key_scope = Scope(models, "qa", "team", "kms")
    key = dict(load_model(key_scope).authoritative)
    key["desired.row.001-001.property"] = "KMS.Key.KeyId"
    key["desired.row.001-001.value"] = (
        "`" + json.dumps(reference("KMS_Key_001", "KeyId")) + "`"
    )
    key["observed.row.001-001.value"] = "`7c6b3f84-ede1-4f7b-a1e0-32cd6eed9295`"
    key["display.resource.001.label"] = "fixture-app-key"
    write(key_scope, key)
    scope = Scope(models, "qa", "team", "s3")
    values = dict(load_model(scope).authoritative)
    path = models / "docs/designs/qa/team/s3.md"
    document = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "DenyObjectsThatAreNotSSEKMSWithSpecificKey",
                "Effect": "Deny",
                "Principal": "*",
                "Action": "s3:PutObject",
                "Resource": "arn:aws:s3:::shared-name/*",
                "Condition": {
                    "StringNotEquals": {
                        "s3:x-amz-server-side-encryption-aws-kms-key-id": reference(
                            "KMS_Key_001", "Arn"
                        )
                    }
                },
            }
        ],
    }
    rid = add(values, "S3.BucketPolicy", "PolicyDocument", "placeholder")
    values[f"desired.row.{rid}.value"] = "[Policy](s3/policy.json)"
    values[f"desired.row.{rid}.document"] = json.dumps(document)
    write(scope, values)
    before = copy.deepcopy(values)
    files = generate_files(path, values, models)
    path.with_suffix("") / "policy.json"
    statement = collapsed_json(files[path])["Statement"][0]
    assert (
        statement["Condition"]["StringNotEquals"][
            "s3:x-amz-server-side-encryption-aws-kms-key-id"
        ]
        == "arn:aws:kms:ap-northeast-1:123456789012:key/7c6b3f84-ede1-4f7b-a1e0-32cd6eed9295"
    )
    assert statement["Resource"] == "arn:aws:s3:::shared-name/*"
    assert "**参照テーブル**" not in files[path]
    assert values == before
    restore(path, files[path], values)


def test_kms_policy_resource_uses_key_name_and_execution_arn(models):
    key_scope = Scope(models, "qa", "team", "kms")
    key = dict(load_model(key_scope).authoritative)
    key["desired.row.001-001.property"] = "KMS.Key.KeyId"
    key["desired.row.001-001.value"] = (
        "`" + json.dumps(reference("KMS_Key_001", "KeyId")) + "`"
    )
    key["observed.row.001-001.value"] = "`de6ef4b4-c7a2-489e-9355-feb9fb8f73cc`"
    key["display.resource.001.label"] = "fixture-app-key"
    write(key_scope, key)
    scope, values, path = consumer(models, "iam", "IAM.Role")
    values["desired.row.001-001.property"] = "IAM.Role.RoleName"
    document = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "s3.amazonaws.com"},
                "Action": ["kms:Decrypt", "kms:GenerateDataKey"],
                "Resource": reference("KMS_Key_001", "Arn"),
                "Condition": {
                    "StringEquals": {
                        "kms:EncryptionContext:aws:s3:arn": reference(
                            "S3_Bucket_001", "Arn"
                        )
                    }
                },
            }
        ],
    }
    rid = add(values, "IAM.Role", "AssumeRolePolicyDocument", "placeholder")
    values[f"desired.row.{rid}.value"] = "[Policy](iam/policy.json)"
    values[f"desired.row.{rid}.document"] = json.dumps(document)
    write(scope, values)
    before = copy.deepcopy(values)
    files = generate_files(path, values, models)
    path.with_suffix("") / "policy.json"
    statement = collapsed_json(files[path])["Statement"][0]
    assert (
        statement["Resource"]
        == "arn:aws:kms:ap-northeast-1:123456789012:key/de6ef4b4-c7a2-489e-9355-feb9fb8f73cc"
    )
    assert (
        statement["Condition"]["StringEquals"]["kms:EncryptionContext:aws:s3:arn"]
        == "arn:aws:s3:::shared-name"
    )
    assert "**参照テーブル**" not in files[path]
    assert values == before
    restore(path, files[path], values)


@pytest.mark.parametrize(
    ("kind", "field", "name_field"),
    [
        ("IAM.Role", "AssumeRolePolicyDocument", "RoleName"),
        ("IAM.Role", "Policies[].PolicyDocument", "RoleName"),
        ("IAM.User", "Policies[].PolicyDocument", "UserName"),
        ("IAM.ManagedPolicy", "PolicyDocument", "ManagedPolicyName"),
    ],
)
def test_iam_collapsed_json_matches_artifact(models, kind, field, name_field):
    scope, values, path = consumer(models, "iam", kind)
    values["desired.row.001-001.property"] = kind + "." + name_field
    number = 2
    if field.startswith("Policies[]"):
        add(values, kind, "Policies[].PolicyName", "Access", number=number)
        number += 1
    rid = add(values, kind, field, "placeholder", number=number)
    values[f"desired.row.{rid}.value"] = "[iam-role-002.access.json](iam/policy.json)"
    statement = {
        "Condition": {"StringEquals": {"aws:PrincipalAccount": "123456789012"}},
        "Resource": reference("S3_Bucket_001", "Arn"),
        "Action": "s3:GetObject",
        "Effect": "Allow",
        "Sid": "Read",
    }
    singleton = field == "AssumeRolePolicyDocument"
    values[f"desired.row.{rid}.document"] = json.dumps(
        {
            "Version": "2012-10-17",
            "Statement": statement if singleton else [statement],
        }
    )
    write(scope, values)
    files = generate_files(path, values, models)
    markdown = files[path]
    content = markdown.split("<details>\n", 1)[1].split("\n</details>", 1)[0]
    suffix = (
        "trust"
        if field == "AssumeRolePolicyDocument"
        else ("inline-access" if field.startswith("Policies[]") else "policy-policy")
    )
    assert f"[iam-role-002.access](#saved-001-{suffix})" in markdown
    assert f'<a id="saved-001-{suffix}"></a>' in markdown
    summary = "Access" if field.startswith("Policies[]") else "iam-role-002.access"
    assert f"<summary>{summary}</summary>" in content
    with pytest.raises(ValueError, match="Model expected display"):
        restore(path, markdown.replace(f"#saved-001-{suffix}", "#wrong", 1), values)
    block = content.split("```json\n", 1)[1].split("\n```", 1)[0]
    assert set(files) == {path}
    saved = json.loads(block)["Statement"]
    saved_statement = saved if singleton else saved[0]
    assert list(saved_statement) == ["Sid", "Effect", "Action", "Resource", "Condition"]
    assert saved_statement == {**statement, "Resource": "arn:aws:s3:::shared-name"}
    assert "](" not in block
    assert "**参照テーブル**" not in content
    assert markdown.index("#### ") < markdown.index("<details>")
    assert generate_files(path, values, models) == files
    for file, text in files.items():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
    assert rendered_design(path, definitions_root=FRAMEWORK) == markdown
    validate_policy_artifacts(path, definitions_root=FRAMEWORK)
    with pytest.raises(ValueError, match="Model expected display"):
        restore(path, markdown.replace("s3:GetObject", "s3:PutObject", 1), values)


@pytest.mark.parametrize(
    "property_name",
    [
        "S3.BucketPolicy.PolicyDocument",
        "EC2.VPCEndpoint.PolicyDocument",
        "KMS.Key.KeyPolicy",
        "SQS.QueuePolicy.PolicyDocument",
    ],
)
@pytest.mark.parametrize("fallback", [False, True])
def test_service_policy_collapsed_json(property_name, fallback):
    document = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Principal": "*",
                "Condition": {"StringEquals": {"aws:PrincipalAccount": "123456789012"}},
                "Resource": "*",
                "Action": ["s3:GetObject", "s3:PutObject"],
                "Effect": "Allow",
                "Sid": "ReadWrite",
            }
        ],
    }
    if fallback:
        document["Other"] = "retained"
    policy = Policy("ResourcePolicy", "Policy", "policy.json", "policy", property_name)
    lines = collapsed_policy_lines(
        document, policy, policy_document_lines(document, policy)
    )
    content = "\n".join(lines).split("<details>\n", 1)[1].split("\n</details>", 1)[0]
    block = content.split("```json\n", 1)[1].split("\n```", 1)[0]
    saved = json.loads(block)
    assert saved == document
    assert list(saved["Statement"][0]) == [
        "Sid",
        "Effect",
        "Action",
        "Resource",
        "Condition",
        "Principal",
    ]
    assert "**参照テーブル**" not in content
    assert "s3:GetObject" in content


def test_policy_display_artifact_regeneration_and_raw_fallback(models):
    scope, values, path = consumer(models, "iam", "IAM.ManagedPolicy")
    values["desired.row.001-001.property"] = "IAM.ManagedPolicy.ManagedPolicyName"
    document = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Action": "s3:GetObject",
                "Resource": reference("S3_Bucket_001", "Arn"),
            }
        ],
    }
    rid = add(values, "IAM.ManagedPolicy", "PolicyDocument", "placeholder")
    values[f"desired.row.{rid}.value"] = "[Policy](iam/policy.json)"
    values[f"desired.row.{rid}.document"] = json.dumps(document)
    write(scope, values)
    before = copy.deepcopy(values)
    files = generate_files(path, values, models)
    artifact = path.with_suffix("") / "policy.json"
    assert collapsed_json(files[path])["Statement"][0]["Resource"] == (
        "arn:aws:s3:::shared-name"
    )
    assert "arn:aws:s3:::shared-name" in files[path]
    assert set(files) == {path} and "$modelRef" not in files[path]
    for file, text in files.items():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
    assert rendered_design(path, definitions_root=FRAMEWORK) == files[path]
    restore(path, files[path], values)
    with pytest.raises(ValueError, match="Model expected display"):
        restore(
            path,
            files[path].replace("arn:aws:s3:::shared-name", "arn:aws:s3:::wrong-name"),
            values,
        )
    assert values == before
    policy = Policy(
        "Policy",
        "iam/policy.json",
        "raw",
        "ポリシー",
        "IAM.ManagedPolicy.PolicyDocument",
    )
    presentation = Presentation(values, path, models)
    rows = {
        (policy.property_name, policy.link): [
            (rid, {"property": policy.property_name, "document": json.dumps(document)})
        ]
    }
    artifact.parent.mkdir()
    artifact.write_text(json.dumps(collapsed_json(files[path])), encoding="utf-8")
    assert "arn:aws:s3:::shared-name" in "\n".join(
        policy_lines(path, policy, presentation=presentation, policy_rows=rows)
    )
    artifact.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="differs from authoritative Model"):
        policy_lines(path, policy, presentation=presentation, policy_rows=rows)
    artifact.write_text(json.dumps(collapsed_json(files[path])), encoding="utf-8")
    original = {"Unsupported": reference("S3_Bucket_001", "Arn")}
    values[f"desired.row.{rid}.document"] = json.dumps(original)
    presentation = Presentation(values, path, models)
    baseline = policy_document_lines(
        {"Unsupported": "arn:aws:s3:::shared-name"}, policy
    )
    marked = policy_document_lines(
        {"Unsupported": "[shared-name](s3.md#s3-saved-anchor)"}, policy
    )
    assert presentation.lines(baseline, marked) == baseline
    assert "```json" in baseline and not any("](" in line for line in baseline)
    fallback = generate_files(path, values, models)[path]
    assert fallback.count("```json") == 1
    assert json.loads(fallback.split("```json\n", 1)[1].split("\n```", 1)[0]) == {
        "Unsupported": "arn:aws:s3:::shared-name"
    }
    path.unlink()
    assert "[shared-name](s3.md#s3-saved-anchor)" not in files[path]


@pytest.mark.parametrize(
    ("service", "kind", "attribute", "fields"),
    [
        ("s3", "S3.Bucket", "BucketName", ["LifecycleConfiguration.Rules[1].Status"]),
        (
            "cloudtrail",
            "CloudTrail.Trail",
            "TrailName",
            ["EventSelectors[1].ReadWriteType"],
        ),
        ("quicksight", "QuickSight.DataSource", "Name", ["Permissions[1].Principal"]),
        ("codepipeline", "CodePipeline.Pipeline", "Name", ["Stages[1].Name"]),
        (
            "codepipeline",
            "CodePipeline.Pipeline",
            "Name",
            ["Stages[1].Actions[1].Name", "Stages[1].Actions[2].Name"],
        ),
        (
            "s3",
            "S3.Bucket",
            "BucketName",
            [
                "BucketEncryption.ServerSideEncryptionConfiguration[1].BucketKeyEnabled",
                "BucketEncryption.ServerSideEncryptionConfiguration[2].BucketKeyEnabled",
            ],
        ),
    ],
)
def test_indexed_model_reference_tables(models, service, kind, attribute, fields):
    scope, values = resource_values(models, service, kind, attribute=attribute)
    values["desired.row.001-001.value"] = "`example`"
    for number, field in enumerate(fields, 2):
        add(values, kind, field, "value-" + str(number), number=number)
    if kind == "CodePipeline.Pipeline" and ".Actions" in fields[0]:
        add(values, kind, "Stages[1].Name", "stage", number=99)
    write(scope, values)
    path = models / "docs/designs/qa/team" / (service + ".md")
    tables = []
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK, reference_tables=tables)
        assert len(tables) == 1
        if "BucketEncryption" in fields[0]:
            assert any(
                "BucketEncryption[1].BucketKeyEnabled" in line
                for line in tables[0].expected
            )
            assert any(
                "BucketEncryption[2].BucketKeyEnabled" in line
                for line in tables[0].expected
            )
        semantic = "\n".join(tables[0].semantic)
        for number, field in enumerate(fields, 2):
            assert kind + "." + field in semantic
            assert "value-" + str(number) in semantic
        expanded = "\n".join(
            expanded_display_rows(
                markdown.splitlines(), FRAMEWORK, reference_tables=tables
            )
        )
        assert semantic in expanded
        assert semantic in restore(path, markdown, values)
        expected_row = next(line for line in tables[0].expected if "value-2" in line)
        for changed in (
            expected_row.replace("value-2", "changed"),
            expected_row.replace(expected_row.split(" | ")[1], "Altered.Property", 1),
            "",
            expected_row + "\n" + expected_row,
        ):
            with pytest.raises(ValueError, match="Model expected display"):
                expanded_display_rows(
                    markdown.replace(expected_row, changed, 1).splitlines(),
                    FRAMEWORK,
                    reference_tables=tables,
                )
        if service == "s3" and len(fields) == 1:
            indexed = [
                "### " + kind + ": example",
                *tables[0].baseline[:2],
                "| 1 | " + kind + "." + fields[0] + " | `value` | |",
            ]
            with pytest.raises(
                ValueError, match="indexed array display requires Model source rows"
            ):
                expanded_display_rows(indexed, FRAMEWORK)


@pytest.mark.parametrize("check_display", [True, False])
def test_quicksight_principal_group_reference_roundtrip(models, check_display):
    scope, values, path = consumer(models, "quicksight", "QuickSight.DataSource")
    _, group = resource_values(
        models, "quicksight", "QuickSight.Group", attribute="GroupName", number="002"
    )
    values.update({key: value for key, value in group.items() if ".002" in key})
    values[COUNTERS] = '{"QuickSight.DataSource":1,"QuickSight.Group":2}'
    values["desired.service.quicksight.ownedCatalogResourceTypes"] += (
        ",QuickSight.Group"
    )
    values["desired.resource.002.resourceMode"] = "IMPORT"
    values.pop("desired.resource.002.cfn-logicalId")
    values.update(
        {
            "desired.row.002-001.value": "`reader-group`",
            "desired.row.002-002.property": "QuickSight.Group.Namespace",
            "desired.row.002-002.value": "`default`",
            "desired.row.002-002.comment": "名前空間",
            "desired.row.002-003.property": "QuickSight.Group.AwsAccountId",
            "desired.row.002-003.value": "`123456789012`",
            "desired.row.002-003.comment": "アカウント",
        }
    )
    principal = reference("QuickSight_Group_002", "Arn")
    add(values, "QuickSight.DataSource", "Permissions[].Principal", principal)
    write(scope, values)
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK)
        principal_cell = "Permissions[1].Principal | "
        link = principal_cell + "[reader-group](#saved-002)"
        assert link in markdown
        assert json.dumps(principal) in restore(
            path, markdown, values, check_display=check_display
        )
        reason = "differs from Model" if check_display else "indexed array display"
        for altered_value in (
            "[reader-group](#saved-001)",
            "`arn:aws:quicksight:ap-northeast-1:123456789012:group/default/reader-group`",
        ):
            with pytest.raises(ValueError, match=reason):
                restore(
                    path,
                    markdown.replace(link, principal_cell + altered_value),
                    values,
                    check_display=check_display,
                )


def test_undefined_indexed_property_is_rejected(models):
    scope, values = resource(models, "s3", "S3.Bucket", attribute="BucketName")
    add(values, "S3.Bucket", "LifecycleConfiguration.Rules[1].Missing", "value")
    with pytest.raises(ValueError):
        generate_markdown(models / "docs/designs/qa/team/s3.md", values, FRAMEWORK)


def test_security_group_horizontal_display_and_restoration(models):
    producer, network = resource_values(
        models, "network", "EC2.VPC", attribute="VpcId", observed="vpc-11111111"
    )
    network["desired.resource.001.resourceMode"] = "IMPORT"
    network["display.resource.001.label"] = "network"
    write(producer, network)
    scope, values = resource_values(
        models,
        "security-group",
        "EC2.SecurityGroup",
        attribute="Id",
        observed="sg-11111111",
    )
    write(scope, values)
    values["desired.resource.001.resourceMode"] = "IMPORT"
    add(values, "EC2.SecurityGroup", "GroupDescription", "description")
    add(values, "EC2.SecurityGroup", "GroupName", "consumer-group", number=3)
    add(
        values,
        "EC2.SecurityGroup",
        "VpcId",
        reference("EC2_VPC_001", "VpcId"),
        number=4,
    )
    path = models / "docs/designs/qa/team/security-group.md"
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK)
        TestCase().assertIn("[vpc-11111111](network.md#saved-001)", markdown)
        assert "$modelRef" in restore(path, markdown, values)
        with pytest.raises(ValueError, match="Model expected display"):
            restore(
                path,
                markdown.replace("network.md#saved-001", "network.md#wrong"),
                values,
            )


def test_policy_enum_reference_is_validated_before_presentation(models):
    producer = Scope(models, "qa", "team", "codebuild")
    source = dict(load_model(producer).authoritative)
    source["desired.resource.001.resourceMode"] = "IMPORT"
    source["desired.row.001-001.value"] = "`Allow`"
    write(producer, source)
    scope, values, path = consumer(models, "iam", "IAM.ManagedPolicy")
    values["desired.row.001-001.property"] = "IAM.ManagedPolicy.ManagedPolicyName"
    add(values, "IAM.ManagedPolicy", "PolicyDocument", "placeholder")
    values["desired.row.001-002.value"] = "[Policy](iam/policy.json)"
    values["desired.row.001-002.document"] = json.dumps(
        {
            "Statement": [
                {
                    "Effect": reference("CodeBuild_Project_001", "Name"),
                    "Action": "s3:GetObject",
                    "Resource": "*",
                }
            ]
        }
    )
    files = generate_files(path, values, models)
    assert '"Effect": "Allow"' in files[path]
    assert collapsed_json(files[path])["Statement"][0]["Effect"] == "Allow"


@pytest.mark.parametrize("observed", [None, "PENDING_DEPLOY", "sg-0dd5df87e10362d7f"])
def test_security_group_logical_link_and_confirmed_label(models, observed):
    producer, target = resource_values(
        models, "security-group", "EC2.SecurityGroup", attribute="Id", observed=observed
    )
    target["desired.resource.001.resourceMode"] = "IMPORT"
    target["desired.resource.001.anchor"] = "security-group-saved"
    add(target, "EC2.SecurityGroup", "GroupName", "VULNERABILITYSCANSECURITYGROUP01")
    write(producer, target)
    scope, values, path = consumer(models, "lambda", "Lambda.Function")
    values["desired.row.001-001.property"] = "Lambda.Function.FunctionName"
    node = reference("EC2_SecurityGroup_001", "GroupId")
    add(values, "Lambda.Function", "VpcConfig.SecurityGroupIds", [node])
    before = copy.deepcopy(values)
    original = producer.path.read_bytes()
    with input_context(read_only=True):
        markdown = generate_markdown(path, values, FRAMEWORK)
        label = observed if observed is not None else "VULNERABILITYSCANSECURITYGROUP01"
        TestCase().assertIn(
            f"[{label}](security-group.md#security-group-saved)", markdown
        )
        TestCase().assertNotIn("$modelRef", markdown)
        result = reference_value(
            reference_resolver(values, scope, models), scope, parse(node)
        )
        TestCase().assertEqual(
            result.status,
            "resolved"
            if observed not in (None, "PENDING_DEPLOY")
            else "pending_deploy"
            if observed
            else "unresolved",
        )
        TestCase().assertEqual(values, before)
        TestCase().assertEqual(producer.path.read_bytes(), original)


@pytest.mark.parametrize(
    "fault", ["physical", "attribute", "type", "anchor", "duplicate-anchor"]
)
def test_logical_contract_is_separate_from_physical_diagnostics(models, fault):
    producer, target = resource_values(
        models, "invalid-bucket", "S3.Bucket", attribute="BucketName"
    )
    target["desired.row.001-001.value"] = "`invalid bucket`"
    if fault == "anchor":
        target["desired.resource.001.anchor"] = "invalid anchor"
    elif fault == "duplicate-anchor":
        _, other = resource_values(
            models, "invalid-bucket", "S3.Bucket", attribute="BucketName", number="002"
        )
        other["desired.resource.002.anchor"] = target["desired.resource.001.anchor"]
        target.update(other)
    (models / "model/qa/team/s3.properties").unlink()
    write(producer, target)
    scope, values, path = consumer(models, "lambda", "Lambda.Function")
    values["desired.row.001-001.property"] = "Lambda.Function.FunctionName"
    node = reference(
        "S3_Bucket_001", "Missing" if fault == "attribute" else "BucketName"
    )
    prop = (
        "Lambda.Function.Role"
        if fault == "type"
        else "Lambda.Function.Environment.Variables"
    )
    raw = node if fault == "type" else {"BUCKET": node}
    rid = add(values, "Lambda.Function", prop.removeprefix("Lambda.Function."), raw)
    presentation = Presentation(values, path, models)
    TestCase().assertEqual(
        any(ref.link for ref in presentation.references.values()), fault == "physical"
    )
    _, diagnostics = document_references(
        raw, resolver=presentation.resolver, scope=scope, property_name=prop
    )
    TestCase().assertTrue(diagnostics)
    TestCase().assertEqual(
        diagnostics[0]["code"],
        "MODEL_REF_INVALID_ATTRIBUTE"
        if fault == "attribute"
        else "MODEL_REF_TYPE_MISMATCH"
        if fault == "type"
        else "MODEL_REF_INVALID_VALUE",
    )
    TestCase().assertIn("$modelRef", values[f"desired.row.{rid}.value"])


def test_producer_chain_cycle_and_drift(models):
    scope, target = resource_values(
        models, "buckets", "S3.Bucket", attribute="BucketName"
    )
    _, other = resource_values(
        models, "buckets", "S3.Bucket", attribute="BucketName", number="002"
    )
    target.update(other)
    target["desired.row.001-001.value"] = (
        "`" + json.dumps(reference("S3_Bucket_002", "BucketName")) + "`"
    )
    target["desired.row.002-001.value"] = "`chain-bucket`"
    # The fixture's independent s3 service must not duplicate these logical IDs.
    (models / "model/qa/team/s3.properties").unlink()
    write(scope, target)
    resolver = reference_resolver(target, scope, models)
    result = reference_value(
        resolver, scope, parse(reference("S3_Bucket_001", "BucketName"))
    )
    TestCase().assertEqual(result.value, "chain-bucket")
    target["observed.row.001-001.value"] = "`different-bucket`"
    write(scope, target)
    with pytest.raises(ModelNeedsFixError, match="MODEL_REF_VALUE_CONFLICT"):
        reference_value(
            reference_resolver(target, scope, models),
            scope,
            parse(reference("S3_Bucket_001", "BucketName")),
        )
    target.pop("observed.row.001-001.value")
    target["desired.row.002-001.value"] = (
        "`" + json.dumps(reference("S3_Bucket_001", "BucketName")) + "`"
    )
    write(scope, target)
    with pytest.raises(ModelNeedsFixError, match="MODEL_REF_CYCLE"):
        reference_value(
            reference_resolver(target, scope, models),
            scope,
            parse(reference("S3_Bucket_001", "BucketName")),
        )


def test_legacy_authority_rejected_and_deployment_bucket_is_typed(models):
    scope, values, _ = consumer(models)
    values["desired.row.001-001.value"] = "[old](glue.md#saved-001)"
    with pytest.raises(ValueError, match=r"requires \$modelRef"):
        validate_authority(values)
    bucket = json.dumps(reference("S3_Bucket_001", "BucketName"))
    stack_path = models / "model/qa/team/cloudformation-stacks.properties"
    TestCase().assertEqual(deployment_bucket(bucket, stack_path, models), "shared-name")
    with pytest.raises(ValueError, match="modelRef"):
        deployment_bucket("[old](s3.md#s3-saved-anchor)", stack_path, models)
    document = {"Bucket": reference("S3_Bucket_001", "BucketName")}
    execution = generated_document(
        document,
        models,
        resolver=reference_resolver({}, scope, models),
        scope=scope,
        property_name="S3.BucketPolicy.PolicyDocument",
    )
    TestCase().assertEqual(execution, {"Bucket": "shared-name"})
    TestCase().assertNotIn("](", json.dumps(execution))


if __name__ == "__main__":
    raise SystemExit(run(__file__))
