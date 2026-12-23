#!/usr/bin/env python3
"""Focused checks; test sources define the current verification responsibilities."""

import inspect
import sys
from copy import deepcopy
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import sys
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

import model.projection as model_projection
import model.render as model_design
import support.model_design_fixtures as _exports_support_model_design_fixtures
import sync_runtime
import sync_views
import validation.design as design_validation
import validation.design_tables as design_tables
from comparison.methods import compare_values
from comparison.values import desired_value
from design.array_display import compact_tag_rows, indexed_rows
from design.catalog import DesignSchemaCatalog
from design.common import catalog_property_order, cells, subnet_list_items
from design.document import DesignIndex
from design.layout import (
    catalog_order_errors,
    expanded_design,
    formal_property,
    resource_display_name,
    resource_display_selection,
    stack_deployment_policy,
    stack_design,
)
from design.layout_schema import resource_anchor as resource_anchor
from model.core import entries, stack_model, validate_model_keys
from model.display import ReferenceTable
from model.format import parse, serialize
from model.identity import address, resource_index
from model.projection import resource_rows
from model.render import markdown_for
from model.sources import scope_for
from model.validations.identity import validate_resource_identities
from model.validations.policies import validate_policy_accounts
from model.validations.schema import validate_required_properties
from services.config.display import is_import_role_arn
from services.registry import REGISTRY
from support.fixture_cases import materialize_files
from support.model_design_fixtures import (
    ALIGNMENT,
    CODEBUILD_VPC_PROPERTIES,
    HEADER,
    ROOT,
    STACK_VALUES,
    SUBNET_LIST_PROPERTIES,
    Diagnostics,
    Path,
    SimpleNamespace,
    catalog_display_rows,
    design_naming_errors,
    display_rows,
    expanded_display_rows,
    json,
    load,
    main,
    model,
    naming_errors,
    naming_rule_files,
    naming_targets,
    patch,
    properties,
    pytest,
    row_table,
    run,
    sys,
)
from support.model_design_fixtures import pytestmark as pytestmark
from support.model_reference_fixtures import reference as model_reference
from support.model_sources import write_model
from support.regression_cases import case_ids
from support.rotation_schedule_fixtures import fixture as rotation_fixture
from utils.iac_values import cfn_resource_identity
from utils.json_format import policy_json, validate_aws_document
from validation import runner as validation_runner
from validation.design_links import check_design_links as validate_design_links
from validation.diagnostics import InputValidationError
from validation.findings import Findings

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")

# Preserve shared fixtures and compatibility exports under their historical names.
text = _exports_support_model_design_fixtures.text


def array_model_case(tmp_path, case):
    data = case["data"]
    materialize_files(tmp_path, case["files"])
    raw = data["raw"]
    values = deepcopy(data["values"])
    before = dict(values)
    path = tmp_path / "docs/designs/dev/team/quicksight.md"
    markdown = model_design.generate_markdown(path, values, ROOT)
    TestCase().assertTrue("<!-- array-source:" not in markdown)
    TestCase().assertTrue("Permissions[1].Actions[2]" in markdown)
    assert "Permissions[2].Actions | `[]` |" in markdown
    assert "<details>" not in markdown
    document = DesignIndex(ROOT).get(path, text=markdown, values=values)
    semantic = "\n".join(document.raw.display_lines)
    TestCase().assertTrue(
        "QuickSight.DataSource.Permissions[].Actions | " + raw + " | 権限を付与"
        in semantic
    )
    TestCase().assertTrue(values == before)
    TestCase().assertTrue(
        model_design.generate_markdown(path, values, ROOT) == markdown
    )
    first = next(
        (
            line
            for line in markdown.splitlines()
            if "Permissions[1].Actions[1] |" in line
        )
    )
    second = next(
        (
            line
            for line in markdown.splitlines()
            if "Permissions[1].Actions[2] |" in line
        )
    )
    changes = [
        markdown.replace("Permissions[1]", "Permissions" + token, 1)
        for token in ("[0]", "[01]", "[2]", "[]")
    ]
    changes += [
        markdown.replace(second, ""),
        markdown.replace(second, second + "\n" + second),
        markdown.replace(first + "\n" + second, second + "\n" + first),
        markdown.replace("Permissions[1].Actions[2]", "Permissions[1].Actions[1]"),
        markdown.replace("Permissions[1].Actions[2]", "Permissions[1].Actions[3]"),
        markdown.replace("Permissions[1].Actions[2]", "Permissions[2].Actions[2]"),
        markdown.replace("`quicksight:PassDataSource`", "`changed`"),
        markdown.replace("権限を付与", "改変コメント", 1),
        markdown.replace("### QuickSight.DataSource:", "### QuickSight.Analysis:"),
    ]
    for changed in changes:
        TestCase().assertTrue(changed != markdown)
        with pytest.raises(ValueError):
            _ = (
                DesignIndex(ROOT)
                .get(path, text=changed, values=values)
                .raw.display_lines
            )
    with pytest.raises(ValueError, match="requires Model source rows"):
        _ = (
            DesignIndex(ROOT)
            .get(tmp_path / "standalone.md", text=markdown)
            .raw.display_lines
        )
    TestCase().assertTrue(values == before)
    return {"markdown": markdown, "restored": semantic}


@pytest.mark.parametrize("case_id", ["array-model"])
def check_array_model_projection(tmp_path, case_runner, case_id):
    case_runner.run("model_design", case_id, partial(array_model_case, tmp_path))


def check_empty_json_object_stays_in_value_cell():
    rows = [["001-001", "Configuration", "`{}`", "設定"]]
    cells = {}
    assert model_design.collapse_json_cells(rows, "resource", cells, {}, None) == rows
    assert not cells


def check_indexed_compact_variable_diagnostics():
    rows = [
        ["1", "Environment.Variables.ONE", "`first`", "設定"],
        ["2", "Environment.Variables.TWO", "`second`", "設定"],
    ]
    shown = indexed_rows(rows, "CodeBuild.Project")
    document = ["### CodeBuild.Project: raw", *row_table(shown)]
    semantic = "\n".join(expanded_display_rows(document))
    assert semantic.count("Environment.EnvironmentVariables[].Name") == 2
    assert "`ONE`" in semantic and "`first`" in semantic and "`TWO`" in semantic
    for token in ("[0]", "[01]", "[2]"):
        with pytest.raises(ValueError, match="indexes"):
            expanded_display_rows(
                [line.replace("Variables[1]", "Variables" + token) for line in document]
            )
    bad = [line.replace("`first`", "[bucket](s3.md#bucket)") for line in document]
    with pytest.raises(ValueError, match="PLAINTEXT"):
        expanded_display_rows(bad)


def check_design_naming_rules():
    for kind in (
        "S3.Bucket",
        "EC2.Instance",
        "EC2.VPCEndpoint",
        "EC2.VPC",
        "IAM.Role",
        "SecurityHub.Hub",
        "SecretsManager.Secret",
        "Macie.ClassificationJob",
        "SSM.Association",
        "Glue.Database",
        "Glue.Table",
        "Glue.Connection",
        "Glue.Job",
        "CloudFormation.Stack",
    ):
        assert not design_naming_errors(ROOT, kind), kind
    assert design_naming_errors(ROOT, "CloudFront.CachePolicy") == [
        "naming rule missing: CloudFront.CachePolicy: CachePolicyConfig.Name"
    ]
    assert not design_naming_errors(ROOT, "CloudFront.CachePolicy", "IMPORT")
    assert design_naming_errors(ROOT, "SecretsManager.Secret", name_tag=True) == [
        "naming rule missing: SecretsManager.Secret: Name tag"
    ]


def subnet_list_case(case):
    data = case["data"]
    if data["valid"]:
        return {"items": subnet_list_items(data["property"], data["value"])}
    with pytest.raises(ValueError) as caught:
        subnet_list_items(data["property"], data["value"])
    TestCase().assertEqual(
        str(caught.value),
        data["property"] + ": Subnet list must contain non-empty string elements",
    )
    return {"error": type(caught.value).__name__, "message": str(caught.value)}


@pytest.mark.parametrize("case_id", case_ids("model_design", prefix="subnet-"))
def check_subnet_list_literals(case_runner, case_id):
    case_runner.run("model_design", case_id, subnet_list_case)


def check_subnet_list_display():
    # Catalog coverage is explicit: single IDs and arrays of objects keep their format.
    catalog = {
        line.partition("=")[0]
        for path in (ROOT / "framework/materials/aws").glob("*.properties")
        for line in path.read_text(encoding="utf-8").splitlines()
        if "=" in line
    }
    subnet_lists = {
        prop
        for prop in catalog
        if prop.rsplit(".", 1)[-1].removesuffix("[]")
        in {"SubnetIds", "Subnets", "VpcSubnetIds"}
    }
    assert SUBNET_LIST_PROPERTIES == subnet_lists
    assert len(subnet_lists) == 16  # 15 arrays and Secrets Manager's string list.
    for prop in sorted(subnet_lists):
        kind = ".".join(prop.split(".")[:2])
        field = prop.removeprefix(kind + ".").removesuffix("[]")
        links = ["[subnet-a](vpc.md#subnet-a)", "[PENDING_DEPLOY](vpc.md#subnet-b)"]
        inputs = [[["1", prop, value, "配置先Subnet"] for value in links]]
        if prop not in CODEBUILD_VPC_PROPERTIES:
            raw = '`[ "subnet-a" , "subnet-b" ]`'
            if kind == "SecretsManager.RotationSchedule":
                raw = "`subnet-a, subnet-b`"
            inputs += [[["1", prop, raw, "配置先Subnet"]]]
            if prop.endswith("[]"):
                inputs += [
                    [
                        ["1", prop, "`subnet-a`", "配置先Subnet"],
                        ["2", prop, "`subnet-b`", "配置先Subnet"],
                    ]
                ]
            if kind != "SecretsManager.RotationSchedule":
                inputs += [[["1", prop, json.dumps(links), "参照先Subnet"]]]
        for rows in inputs:
            shown = display_rows(kind, rows)
            assert [row[1] for row in shown] == [field + "[1]", field + "[2]"], (
                prop,
                shown,
            )
            document = [
                '<a id="list-owner"></a>',
                f"### {kind}: list-owner",
                "",
                *row_table(shown),
            ]
            table = ReferenceTable(
                "list-owner",
                (),
                tuple(row_table(shown)),
                tuple(row_table(rows)),
                tuple(row_table(shown)),
            )
            with pytest.raises(ValueError, match="requires Model source rows"):
                expanded_display_rows(document)
            restored = expanded_display_rows(document, reference_tables=(table,))
            formal = [
                line
                for line in restored
                if line.startswith("|") and line not in {HEADER, ALIGNMENT}
            ]
            assert formal == [
                "| " + " | ".join([str(number), *row[1:]]) + " |"
                for number, row in enumerate(rows, 1)
            ], (prop, formal)
            assert display_rows(kind, rows) == shown  # Counts reset for every resource.
            for bad in (
                document[:-1],  # Missing second list element.
                [line.replace(field + "[2]", field + "[3]") for line in document],
                [line.replace(field + "[2]", field + "[1]") for line in document],
                [line.replace(field + "[1]", field + "[0]") for line in document],
                [line.replace(field + "[1]", field) for line in document],
            ):
                with pytest.raises(ValueError):
                    expanded_display_rows(bad, reference_tables=(table,))
            if len(rows) == 1:
                for bad in (
                    [
                        line.replace("| " + shown[0][2] + " |", "| `subnet-other` |")
                        for line in document
                    ],
                    [*document[:-1], document[-1].replace(shown[-1][3], "別の説明")],
                ):
                    with pytest.raises(ValueError):
                        expanded_display_rows(bad, reference_tables=(table,))
        if prop not in CODEBUILD_VPC_PROPERTIES:
            bad_values = ["[1]", "[null]", '[""]', "{}", '["a|b"]']
            if kind == "SecretsManager.RotationSchedule":
                bad_values = ["`subnet-a,,subnet-b`", "` `"]
            for value in bad_values:
                with pytest.raises(ValueError):
                    display_rows(kind, [["1", prop, value, "配置先Subnet"]])


def check_security_naming():
    schema = DesignSchemaCatalog(ROOT)
    text = "\n".join(
        path.read_text(encoding="utf-8") for path in naming_rule_files(ROOT)
    )
    patterns = {}
    for line in text.splitlines():
        cells = [cell.strip().strip("`") for cell in line.strip("|").split("|")]
        if (
            len(cells) == 5
            and cells[2]
            and cells[4].startswith(
                (
                    "waf",
                    "nfw",
                    "scp",
                    "fmsp",
                    "sspb",
                    "ssma",
                    "ssmw",
                    "mwtg",
                    "mwts",
                    "cfgr",
                    "vbpe",
                )
            )
        ):
            patterns[cells[2]] = (cells[3], cells[4])
    assert len(patterns) == 17
    for kind, (field, pattern) in patterns.items():
        if kind.startswith("WAFv2."):
            assert pattern.startswith("waf")
        variants = (False,)
        if kind == "Organizations.Policy":
            variants = (False, True)
        for shared in variants:
            environment = "-dev"
            if shared:
                environment = ""
            name = pattern.replace("[-{{environment}}]", environment)
            for key, value in (
                ("application", "app"),
                ("environment", "dev"),
                ("purpose", "patching"),
            ):
                name = name.replace("{{" + key + "}}", value)
            assert "{{" not in name
            fields = [(field, name)]
            if field == "Name tag":
                fields = [("Tags[].Key", "Name"), ("Tags[].Value", name)]
            rows = [
                [str(number), prop, f"`{value}`", "名称"]
                for number, (prop, value) in enumerate(fields, 1)
            ]
            assert not naming_errors(ROOT, kind, rows), kind
            assert not naming_errors(
                ROOT, kind, [[row[0], kind + "." + row[1], *row[2:]] for row in rows]
            ), kind
            for prop, value in fields:
                assert schema.literal_errors(kind, prop, value) == [], (kind, prop)
                selected = (
                    ROOT
                    / "framework/materials/aws"
                    / (kind.replace(".", "_", 1) + ".properties")
                ).read_text(encoding="utf-8")
                assert f"{kind}.{prop}=" in selected
    for kind in (
        "EC2.TransitGateway",
        "EC2.TransitGatewayVpcAttachment",
        "EC2.TransitGatewayRouteTable",
    ):
        assert not naming_errors(
            ROOT,
            kind,
            [
                ["1", "Tags[].Key", "`Name`", "タグ"],
                ["2", "Tags[].Value", "`tgw-app-dev-patching-01`", "名称"],
            ],
        )
    assert not naming_errors(
        ROOT,
        "SSM.Association",
        [["1", "Name", "`AWS-RunPatchBaseline`", "参照document"]],
    )
    assert not naming_errors(
        ROOT,
        "EC2.VPCBlockPublicAccessOptions",
        [["1", "InternetGatewayBlockMode", "`block-ingress`", "遮断設定"]],
    )
    assert not naming_errors(
        ROOT,
        "EC2.VPCBlockPublicAccessExclusion",
        [["1", "InternetGatewayExclusionMode", "`allow-egress`", "除外設定"]],
    )
    print(
        f"Security naming: PASS ({len(patterns)} patterns, catalog/schema, formal/short properties, TGW and optional names)"
    )


def check_security_group_and_glue_catalog_naming():
    for kind, fields in (
        ("EC2.SecurityGroup", [("GroupName", "app-dev-glue-data-sg")]),
        ("EC2.SecurityGroup", [("GroupName", "app-dev-glue-data-01-sg")]),
        (
            "EC2.SecurityGroup",
            [("Tags[].Key", "Name"), ("Tags[].Value", "app-dev-glue-data-sg")],
        ),
        (
            "EC2.SecurityGroup",
            [("Tags[].Key", "Name"), ("Tags[].Value", "app-dev-glue-data-01-sg")],
        ),
        ("Glue.Catalog", [("Name", "glct-app-dev-data")]),
    ):
        for prefix in ("", kind + "."):
            rows = [
                [str(number), prefix + field, f"`{value}`", "名称"]
                for number, (field, value) in enumerate(fields, 1)
            ]
            assert not naming_errors(ROOT, kind, rows), kind
    assert not naming_errors(ROOT, "EC2.SecurityGroup", [])
    print(
        "Security Group and Glue Catalog naming: PASS (exact patterns, optional number, formal/short properties, optional Name tag)"
    )


@pytest.mark.parametrize("invalid", ["x=1\nx=2\n", "missing-separator\n"])
def check_invalid_model(invalid):
    with pytest.raises(ValueError):
        properties(invalid)


def check_temporary_roots(tmp_path, monkeypatch):
    monkeypatch.delenv("BLUEPRINT_UT_TIMING_DIR", raising=False)
    configure = load("conftest").pytest_configure
    cleanup = []
    configs = [
        SimpleNamespace(
            option=SimpleNamespace(basetemp=None),
            add_cleanup=cleanup.append,
            getoption=Mock(return_value=False),
        )
        for _ in range(2)
    ]
    try:
        for config in configs:
            configure(config)
        paths = [Path(config.option.basetemp) for config in configs]
        assert paths[0] != paths[1] and all(path.is_dir() for path in paths)
    finally:
        for callback in cleanup:
            callback()
    explicit = SimpleNamespace(
        option=SimpleNamespace(basetemp=tmp_path),
        getoption=Mock(return_value=False),
        add_cleanup=lambda _: pytest.fail("explicit temporary root replaced"),
    )
    configure(explicit)
    assert explicit.option.basetemp == tmp_path and tmp_path.is_dir()


@pytest.mark.parametrize("result", [0, 1, 2])
def check_cli_result(result, monkeypatch, capsys):
    monkeypatch.setattr(pytest, "main", lambda *args, **kwargs: result)
    assert main() == int(result != 0)
    assert ("model_design: PASS" in capsys.readouterr().out) == (result == 0)
    report = SimpleNamespace(failed=result != 0, longrepr="pytest failure")
    Diagnostics().pytest_runtest_logreport(report)
    Diagnostics().pytest_collectreport(report)
    expected = ""
    if result:
        expected = "pytest failure\n" * 2
    assert capsys.readouterr().err == expected


def check_indexed_display():
    for kind, field in (
        ("CodePipeline.Pipeline", "Stages[1].Name"),
        ("CloudTrail.Trail", "EventSelectors[1].ReadWriteType"),
        ("Route53.RecordSet", "ResourceRecords[1]"),
    ):
        rows = [["001-001", kind + "." + field, "`value`", ""]]
        result = display_rows(kind, rows)
        assert "[1]" in result[0][1], result


def check_one_way_model_contract():
    prop = "Config.ConfigurationRecorder.RoleARN"
    arn = "arn:aws:iam::123456789012:role/service-role/path/ConfigRecorderRole"
    values = {
        "desired.resource.001.resourceType": "Config.ConfigurationRecorder",
        "desired.resource.001.logicalId": "Config_ConfigurationRecorder_001",
        "desired.service.identity.lastAllocated": '{"Config.ConfigurationRecorder":1}',
        "desired.resource.001.resourceMode": "IMPORT",
        "desired.row.001-001.property": prop,
        "desired.row.001-001.value": "`" + arn + "`",
        "desired.row.001-001.comment": "記録用IAM Role",
    }
    validate_required_properties(values, ROOT)
    with pytest.raises(ValueError, match="unknown Model field"):
        validate_required_properties(values | {"desired.extra": "stale"}, ROOT)
    assert validate_required_properties(
        values | {"desired.resource.001.resourceMode": "CREATE"}, ROOT
    )
    for invalid in (
        "arn:aws:iam::123:role/test",
        "arn:aws:iam::123456789012:user/test",
        "arn:aws:iam::123456789012:role/",
        "arn:aws:iam::123456789012:role/a b",
        "`" + arn,
        arn + "`",
    ):
        assert not is_import_role_arn(prop, invalid, "IMPORT")
        assert validate_required_properties(
            values | {"desired.row.001-001.value": invalid}, ROOT
        )
    assert is_import_role_arn(
        prop, "arn:aws:iam::123456789012:role/path!special/Role", "IMPORT"
    )
    shown = display_rows(
        "Config.ConfigurationRecorder",
        [["001-001", prop, "`" + arn + "`", "記録用IAM Role"]],
        mode="IMPORT",
    )
    assert shown == [["001-001", "RoleARN", "`" + arn + "`", "記録用IAM Role"]]
    for value in ("[role](iam.md#iam-role)", "`AWSServiceRoleForConfig`"):
        assert (
            display_rows(
                "Config.ConfigurationRecorder",
                [["001-001", prop, value, "記録用IAM Role"]],
                mode="IMPORT",
            )[0][1]
            == "RoleName"
        )
    validate_model_keys(
        values
        | {
            "observed.row.001-001.value": "current",
            "display.resource.001.label": "表示名",
            "desired.resource.001.cfn-logicalId": "stack-Recorder",
        }
    )
    assert "design.projection" not in inspect.getsource(
        sync_runtime.validate_generation
    )
    for value in ("value", "`value`", "010", '  quoted "text" '):
        assert (
            parse(serialize({"desired.row.001-001.value": value})).values[
                "desired.row.001-001.value"
            ]
            == value
        )


def check_pending_reference_is_required_input():
    values = {
        "desired.resource.001.resourceType": "EC2.Subnet",
        "desired.resource.001.logicalId": "EC2_Subnet_001",
        "desired.resource.001.resourceMode": "IMPORT",
        "desired.service.identity.lastAllocated": '{"EC2.Subnet":1}',
        "desired.row.001-001.property": "EC2.Subnet.VpcId",
        "desired.row.001-001.value": '`{"$modelRef":{"logicalId":"EC2_VPC_001","attribute":"VpcId"}}`',
        "desired.row.001-001.comment": "所属するVPC",
        "desired.row.001-002.property": "EC2.Subnet.CidrBlock",
        "desired.row.001-002.value": "`10.0.0.0/24`",
        "desired.row.001-002.comment": "Subnet範囲",
    }
    for observation in ("PENDING_DEPLOY", "`PENDING_DEPLOY`", "`vpc-current`"):
        candidate = {**values, "observed.row.001-001.value": observation}
        before = dict(candidate)
        assert validate_required_properties(candidate, ROOT) == []
        assert candidate == before
    for missing in ("", "`PENDING_DEPLOY`"):
        with pytest.raises(
            ValueError,
            match="required provider schema property missing: EC2.Subnet.VpcId",
        ):
            validate_required_properties(
                {**values, "desired.row.001-001.value": missing}, ROOT
            )


def _check_selected_model_row_consumption_duplicated(*args, **kwargs):
    kwargs["consumed"].extend(["001-001", "001-001"])
    return [["001-001", "RoleName", "`AWSServiceRoleForConfig`", "記録用IAM Role"]]


def row_consumption_case(monkeypatch, case):
    data = case["data"]
    resource = deepcopy(data["resource"])
    rows = deepcopy(data["rows"])
    output = model_design.resource_table_lines(resource, "default", rows, [], ROOT)
    TestCase().assertTrue(
        any(("| RoleName | `AWSServiceRoleForConfig` |" in line for line in output))
    )
    with pytest.raises(ValueError, match="duplicate selected"):
        model_design.resource_table_lines(resource, "default", rows * 2, [], ROOT)
    monkeypatch.setattr(model_design, "display_rows", lambda *args, **kwargs: [])
    with pytest.raises(ValueError, match="omitted or consumed more than once"):
        model_design.resource_table_lines(resource, "default", rows, [], ROOT)
    duplicated = _check_selected_model_row_consumption_duplicated
    monkeypatch.setattr(model_design, "display_rows", duplicated)
    with pytest.raises(ValueError, match="omitted or consumed more than once"):
        model_design.resource_table_lines(resource, "default", rows, [], ROOT)
    return {"lines": output}


@pytest.mark.parametrize("case_id", ["row-consumption"])
def check_selected_model_row_consumption(monkeypatch, case_runner, case_id):
    case_runner.run("model_design", case_id, partial(row_consumption_case, monkeypatch))


def glue_arguments_case(case):
    data = case["data"]
    arguments = data["arguments"]
    values = deepcopy(data["values"])
    output = "\n".join(
        [
            "### Glue.Job: resource",
            *row_table(
                display_rows(
                    "Glue.Job",
                    resource_rows(values, "001", "Glue.Job", ROOT),
                    mode=values.get("desired.resource.001.resourceMode", "CREATE"),
                )
            ),
        ]
    )
    restored = expanded_display_rows(output.splitlines())
    TestCase().assertEqual(values, data["values"])
    for key, item in json.loads(arguments).items():
        TestCase().assertTrue(f'DefaultArguments["{key}"] | `{item}` |' in output)
    TestCase().assertTrue('NonOverridableArguments["--LOCKED"] | `false` |' in output)
    TestCase().assertTrue('NonOverridableArguments["--empty"] | `""` |' in output)
    TestCase().assertTrue(
        "&#124;" in output and "<code>line&#10;&#124;&lt;&gt;&amp;`</code>" in output
    )
    TestCase().assertTrue(
        output.index('--job-language"]')
        < output.index('--job-bookmark-option"]')
        < output.index('--custom-logStream-prefix"]')
    )
    invalid = [
        output.replace(
            'DefaultArguments["--job-language"]', 'DefaultArguments["--missing"]'
        ),
        output.replace(
            'DefaultArguments["--job-bookmark-option"]',
            'DefaultArguments["--job-language"]',
        ),
        output.replace(" | `python` |", " | `scala` |"),
        output.replace(" | ジョブの既定引数 |", " | 変更された引数 |", 1),
        output.replace("glue-arguments-source:", "missing-source:"),
        output.replace(", 9] -->", ", 8] -->"),
        "\n".join(
            (
                line
                for line in output.splitlines()
                if 'DefaultArguments["--ENVIRONMENT"]' not in line
            )
        ),
        output.replace("### Glue.Job:", "### Glue.Connection:"),
    ]
    for bad in invalid:
        TestCase().assertTrue(bad != output)
        with pytest.raises(ValueError):
            expanded_display_rows(bad.splitlines())
    for value in ("`{}`", '`{"--one":"one"}`'):
        values["desired.row.001-002.value"] = value
        display_rows("Glue.Job", resource_rows(values, "001", "Glue.Job", ROOT))
    for value in ("`[]`", '`{"--one":true}`', '`{"--one":"first","--one":"second"}`'):
        values["desired.row.001-002.value"] = value
        with pytest.raises(ValueError):
            display_rows("Glue.Job", resource_rows(values, "001", "Glue.Job", ROOT))
    print(
        "Glue Job arguments: PASS (key rows, exact JSON round trip, invalid displays)"
    )
    return {"markdown": output, "restored": restored}


@pytest.mark.parametrize("case_id", ["glue-arguments"])
def check_glue_argument_display(case_runner, case_id):
    case_runner.run("model_design", case_id, glue_arguments_case)


def compact_ec2_restored(values, rows, expected, actual):
    table = ReferenceTable(
        "",
        (),
        tuple(expected.splitlines()[1:]),
        tuple(row_table(resource_rows(values, "001", "EC2.Instance", ROOT))),
        tuple(row_table(rows)),
    )
    return expanded_display_rows(
        actual.splitlines(),
        reference_tables=(table,),
        modes={"": values.get("desired.resource.001.resourceMode", "CREATE")},
    )


@pytest.mark.parametrize("kind", ["IAM.Role", "EC2.Instance"])
@pytest.mark.parametrize("packed", [False, True])
def test_tag_table_rows(kind, packed):
    tags = (
        [("Key", '`["owner","project"]`'), ("Value", '`["team","data"]`')]
        if packed
        else [
            ("Key", "`owner`"),
            ("Value", "`team`"),
            ("Key", "`project`"),
            ("Value", "`data`"),
        ]
    )
    source = [
        [str(i), f"{kind}.Tags[].{field}", value, field]
        for i, (field, value) in enumerate(tags, 1)
    ]
    resource = {"resourceType": kind, "resourceMode": "IMPORT" if packed else "CREATE"}
    rendered = model_design.resource_table_lines(resource, "fixture", source, [], ROOT)
    assert rendered[2:] == [
        "| 1 | Tags.owner | `team` | Key<br>Value |",
        "| 2 | Tags.project | `data` | Key<br>Value |",
    ]
    semantic = tuple(row_table(source))
    baseline = model_design.resource_table_lines(
        resource, "fixture", source, [], ROOT, indexed=False
    )
    table = ReferenceTable("", (), tuple(rendered), semantic, tuple(baseline))
    heading = f"### {kind}: fixture"
    assert expanded_display_rows([heading, *rendered], reference_tables=(table,)) == [
        heading,
        *semantic,
    ]
    changed = [line.replace("`team`", "`wrong`") for line in rendered]
    with pytest.raises(ValueError, match="differs from Model expected display"):
        expanded_display_rows([heading, *changed], reference_tables=(table,))


@pytest.mark.parametrize(
    "prop, value",
    [
        ("Tags", '`{"owner":"team"}`'),
        ("Target.EcsParameters.Tags[]", '`[{"Key":"owner","Value":"team"}]`'),
    ],
)
def test_tag_collection_rows(prop, value):
    assert compact_tag_rows([["1", prop, value, "tag"]]) == [
        ["1", prop.removesuffix("[]") + ".owner", "`team`", "tag"]
    ]


def ec2_compact_case(case):
    data = case["data"]
    name = data["name"]
    displays = []
    for sample in data["models"]:
        count = sample["count"]
        values = deepcopy(sample["values"])
        rows = display_rows(
            "EC2.Instance",
            resource_rows(values, "001", "EC2.Instance", ROOT),
            mode=values.get("desired.resource.001.resourceMode", "CREATE"),
        )
        output = "\n".join(
            [
                "### EC2.Instance: resource",
                *row_table(indexed_rows(rows, "EC2.Instance")),
            ]
        )
        TestCase().assertTrue("BlockDeviceMappings[]" not in output)
        for number in range(1, count + 1):
            TestCase().assertTrue(
                f"BlockDeviceMappings[{number}].DeviceName |" in output
            )
            TestCase().assertTrue(
                f"BlockDeviceMappings[{number}].Ebs.VolumeSize | `{number * 10}`"
                in output
            )
            TestCase().assertTrue(
                (f"BlockDeviceMappings[{number}].Ebs.VolumeType |" in output)
                == bool(number % 2)
            )
        TestCase().assertTrue(f"| Name | `{name}` |" in output)
        TestCase().assertTrue('| Tags[].Key | "Name" |' not in output)
        TestCase().assertTrue(
            "| Tags[1].Key | `purpose` |" in output
            and "| Tags[3].Key | `owner` |" in output
        )
        invalid = [
            output.replace("BlockDeviceMappings[1]", "BlockDeviceMappings[0]"),
            output.replace("BlockDeviceMappings[1]", "BlockDeviceMappings[2]"),
            output.replace("BlockDeviceMappings[1]", "BlockDeviceMappings[01]"),
            output.replace(
                "BlockDeviceMappings[1].DeviceName",
                "BlockDeviceMappings[1].Ebs.VolumeSize",
            ),
            output.replace("ec2-name-tag:", "missing-name-tag:"),
            output.replace('["\\"Name\\""', '["\\"name\\""'),
            output.replace("| Name |", "| Tenancy |"),
        ]
        if count > 1:
            invalid.append(
                output.replace("BlockDeviceMappings[2]", "BlockDeviceMappings[3]")
            )
        for bad in invalid:
            TestCase().assertTrue(bad != output)
            with pytest.raises(ValueError):
                compact_ec2_restored(values, rows, output, bad)
        with pytest.raises(ValueError, match="requires Model source rows"):
            expanded_display_rows(output.splitlines())
        TestCase().assertEqual(values, sample["values"])
        displays.append(
            {
                "count": count,
                "markdown": output,
                "restored": compact_ec2_restored(values, rows, output, output),
            }
        )
    values = deepcopy(data["importModel"])
    rows = display_rows(
        "EC2.Instance",
        resource_rows(values, "001", "EC2.Instance", ROOT),
        mode=values.get("desired.resource.001.resourceMode", "CREATE"),
    )
    output = "\n".join(
        ["### EC2.Instance: resource", *row_table(indexed_rows(rows, "EC2.Instance"))]
    )
    TestCase().assertTrue("| Name |" not in output and "ec2-name-tag:" not in output)
    print(
        "EC2 block device indexes and compact Name tag: PASS (lossless round trip and invalid displays)"
    )
    return {
        "create": displays,
        "import": {
            "markdown": output,
            "restored": compact_ec2_restored(values, rows, output, output),
        },
    }


@pytest.mark.parametrize("case_id", ["ec2-compact"])
def check_ec2_compact_display(case_runner, case_id):
    case_runner.run("model_design", case_id, ec2_compact_case)


def check_vpc_endpoint_name_display():
    kind, name = "EC2.VPCEndpoint", "vpce-app-dev-s3"
    values = model(
        "vpc",
        kind,
        name,
        [
            ("ServiceName", "`com.amazonaws.ap-northeast-1.s3`", "接続先サービス"),
            ("Tags[].Key", "`purpose`", "用途タグのキー"),
            ("Tags[].Value", "`data`", "用途タグの値"),
            ("Tags[].Key", '"Name"', "名前タグのキー <識別>"),
            ("Tags[].Value", f"`{name}`", "エンドポイント名"),
            ("Tags[].Key", "`owner`", "所有者タグのキー"),
            ("Tags[].Value", "`team`", "所有者タグの値"),
            ("VpcId", "[VPC](#vpc-vpc-app-dev)", "所属するVPC"),
        ],
        "Endpoint",
    )
    for mode in ("CREATE", "IMPORT"):
        values["desired.resource.001.resourceMode"] = mode
        if mode == "IMPORT":
            values.pop("desired.resource.001.cfn-logicalId", None)
        rows = display_rows(
            "EC2.VPCEndpoint",
            resource_rows(values, "001", "EC2.VPCEndpoint", ROOT),
            mode=values.get("desired.resource.001.resourceMode", "CREATE"),
        )
        output = "\n".join(
            [
                "### EC2.VPCEndpoint: resource",
                *row_table(indexed_rows(rows, "EC2.VPCEndpoint")),
            ]
        )
        assert output.count(f"| Name | `{name}` |") == 1
        assert "--> エンドポイント名 |" in output
        assert '| Tags[2].Key | "Name" |' not in output
        assert "| Tags[1].Key | `purpose` |" in output
        assert "| Tags[3].Key | `owner` |" in output
        for bad in (
            output.replace("ec2-name-tag:", "missing-name-tag:"),
            output.replace('["\\"Name\\""', '["\\"name\\""'),
            output.replace("| Name |", "| ServiceName |"),
        ):
            assert bad != output
            with pytest.raises(ValueError):
                expanded_display_rows(bad.splitlines())
    values = model(
        "vpc",
        kind,
        kind,
        [
            ("ServiceName", "`com.amazonaws.ap-northeast-1.s3`", "接続先サービス"),
            ("VpcId", "[VPC](#vpc-vpc-app-dev)", "所属するVPC"),
        ],
    )
    values["desired.resource.001.resourceMode"] = "IMPORT"
    values.pop("desired.resource.001.cfn-logicalId", None)
    rows = display_rows(
        "EC2.VPCEndpoint",
        resource_rows(values, "001", "EC2.VPCEndpoint", ROOT),
        mode=values.get("desired.resource.001.resourceMode", "CREATE"),
    )
    output = "\n".join(
        [
            "### EC2.VPCEndpoint: resource",
            *row_table(indexed_rows(rows, "EC2.VPCEndpoint")),
        ]
    )
    assert "| Name |" not in output and "ec2-name-tag:" not in output
    print(
        "VPCEndpoint Name tag: PASS (one row, mixed tags, exact round trip, IMPORT and invalid metadata)"
    )


def check_athena_configuration_display():
    kind = "Athena.WorkGroup"
    prefix = kind + ".WorkGroupConfiguration."
    fields = [
        line.partition("=")[0]
        for line in (ROOT / "framework/materials/aws/Athena_WorkGroup.properties")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    rows = [
        [str(index), field, "値", "設定の説明"] for index, field in enumerate(fields, 1)
    ]
    displayed = display_rows(kind, rows)
    encryption_labels = {
        prefix
        + "ResultConfiguration.EncryptionConfiguration.EncryptionOption": "ResultConfiguration.Encryption.Option",
        prefix
        + "ResultConfiguration.EncryptionConfiguration.KmsKey": "ResultConfiguration.Encryption.KmsKey",
    }
    for original, shown in zip(rows, displayed, strict=False):
        ancestor = kind + "."
        if original[1].startswith(prefix):
            ancestor = prefix
        expected = encryption_labels.get(
            original[1], original[1].removeprefix(ancestor)
        )
        assert shown == [original[0], expected, *original[2:]], (original, shown)
        restored = formal_property(shown[1], kind)
        assert restored == original[1]


def test_catalog_order_preserves_numbered_array_membership():
    kind = "S3.Bucket"
    encryption = "BucketEncryption.ServerSideEncryptionConfiguration[]."
    rules = "LifecycleConfiguration.Rules[]."
    transitions = rules + "Transitions[]."
    kms_link = "[alias/test-key](kms.md#kms-test-key)"
    fields = [
        ("BucketName", "`fixture`"),
        ("Region", "`ap-northeast-1`"),
        (encryption + "ServerSideEncryptionByDefault.SSEAlgorithm", "`aws:kms`"),
        ("VersioningConfiguration.Status", "`Enabled`"),
        (encryption + "ServerSideEncryptionByDefault.KMSMasterKeyID", kms_link),
        (encryption + "BucketKeyEnabled", "`true`"),
        (rules + "Status", "`Enabled`"),
        (transitions + "TransitionInDays", "`30`"),
        (transitions + "StorageClass", "`STANDARD_IA`"),
        (transitions + "TransitionInDays", "`60`"),
        (rules + "Status", "`Disabled`"),
        (rules + "Id", "`next-rule`"),
    ]
    source = [
        [str(number), kind + "." + field, value, "設定 " + str(number)]
        for number, (field, value) in enumerate(fields, 1)
    ]
    ordered = catalog_display_rows(source, kind, ROOT)
    resource = {"resourceType": kind}
    shown = model_design.resource_table_lines(resource, "fixture", ordered, [], ROOT)
    expected = [
        ("BucketName", 1),
        ("Region", 2),
        ("BucketEncryption[1].BucketKeyEnabled", 6),
        ("BucketEncryption[1].KMSMasterKeyID", 5),
        ("BucketEncryption[1].SSEAlgorithm", 3),
        ("LifecycleConfiguration.Rules[1].Status", 7),
        ("LifecycleConfiguration.Rules[1].Transitions[1].StorageClass", 9),
        ("LifecycleConfiguration.Rules[1].Transitions[1].TransitionInDays", 8),
        ("LifecycleConfiguration.Rules[1].Transitions[2].TransitionInDays", 10),
        ("LifecycleConfiguration.Rules[2].Id", 12),
        ("LifecycleConfiguration.Rules[2].Status", 11),
        ("VersioningConfiguration.Status", 4),
    ]
    assert shown == row_table(
        [[str(number), prop, *source[number - 1][2:]] for prop, number in expected]
    )
    baseline = model_design.resource_table_lines(
        resource, "fixture", ordered, [], ROOT, indexed=False
    )
    semantic = tuple(row_table(ordered))
    table = ReferenceTable("", (), tuple(shown), semantic, tuple(baseline))
    heading = f"### {kind}: fixture"
    assert expanded_display_rows([heading, *shown], reference_tables=(table,)) == [
        heading,
        *semantic,
    ]
    assert catalog_order_errors(kind, ordered, ROOT)
    assert not catalog_order_errors(kind, ordered, ROOT, verified_display=True)
    wrong = list(shown)
    wrong[4], wrong[6] = wrong[6], wrong[4]
    with pytest.raises(ValueError, match="differs from Model expected display"):
        expanded_display_rows([heading, *wrong], reference_tables=(table,))


def catalog_order_case(case):
    data = case["data"]
    values = deepcopy(data["values"])
    original = dict(values)
    shown = catalog_display_rows(
        resource_rows(values, "001", "EC2.VPC", ROOT), "EC2.VPC", ROOT
    )
    TestCase().assertTrue(
        [row[0] for row in shown]
        == [
            "001-002",
            "001-008",
            "001-007",
            "001-009",
            "001-001",
            "001-003",
            "001-004",
            "001-005",
            "001-006",
        ]
    )
    TestCase().assertTrue(not catalog_order_errors("EC2.VPC", shown, ROOT))
    TestCase().assertTrue(values == original)
    displays = [{"kind": "EC2.VPC", "rows": shown}]
    for kind, fields in (
        (
            "QuickSight.DataSource",
            [
                "Type",
                "Name",
                "DataSourceParameters.AthenaParameters.WorkGroup",
                "AwsAccountId",
                "DataSourceId",
            ],
        ),
        ("S3.Bucket", ["Tags[].Key", "Tags[].Value", "Region", "BucketName"]),
        (
            "CodeBuild.Project",
            [
                "VpcConfig.VpcId",
                "VpcConfig.SecurityGroupIds",
                "VpcConfig.Subnets",
                "Name",
            ],
        ),
    ):
        rows = [
            [str(number), kind + "." + field, "値", "説明"]
            for number, field in enumerate(fields)
        ]
        catalog_order = catalog_property_order(ROOT, kind)
        original_order = dict(catalog_order)
        shown = catalog_display_rows(rows, kind, ROOT)
        displays.append({"kind": kind, "rows": shown})
        TestCase().assertTrue(not catalog_order_errors(kind, shown, ROOT))
        TestCase().assertTrue(catalog_order == original_order)
        TestCase().assertTrue(
            sorted((row[0] for row in shown)) == sorted((row[0] for row in rows))
        )
        if kind == "S3.Bucket":
            TestCase().assertTrue(
                [row[1] for row in shown[:2]]
                == [kind + ".BucketName", kind + ".Region"]
            )
        if kind == "CodeBuild.Project":
            TestCase().assertTrue(
                [row[1] for row in shown]
                == [
                    kind + "." + field
                    for field in (
                        "Name",
                        "VpcConfig.Subnets",
                        "VpcConfig.SecurityGroupIds",
                        "VpcConfig.VpcId",
                    )
                ]
            )
            TestCase().assertTrue(
                catalog_order_errors(kind, rows, ROOT)
                == [
                    "resource rows must follow catalog file order: CodeBuild.Project: CodeBuild.Project.VpcConfig.SecurityGroupIds"
                ]
            )
            TestCase().assertTrue(catalog_order == original_order)
    sg = [["1", "EC2.SecurityGroup.GroupDescription", "値", "説明"]]
    TestCase().assertTrue(catalog_display_rows(sg, "EC2.SecurityGroup", ROOT) is sg)
    print(
        "Catalog display order: PASS (original row IDs, arrays and special positions)"
    )
    return {"displays": displays}


@pytest.mark.parametrize("case_id", ["catalog-order"])
def check_catalog_display_order(case_runner, case_id):
    case_runner.run("model_design", case_id, catalog_order_case)


def check_optional_naming_suffix():
    targets = (
        ("CloudFormation.Stack", "StackName"),
        ("CodeCommit.Repository", "RepositoryName"),
        ("S3.Bucket", "BucketName"),
        ("IAM.Role", "RoleName"),
        ("Athena.WorkGroup", "Name"),
        ("Glue.SecurityConfiguration", "Name"),
        ("CodeBuild.Project", "Name"),
        ("CodePipeline.Pipeline", "Name"),
        ("CloudTrail.Trail", "TrailName"),
        ("Macie.ClassificationJob", "name"),
    )
    for kind, field in targets:
        assert field in naming_targets(ROOT, kind.partition(".")[0])[kind], kind
    schema = DesignSchemaCatalog(ROOT)
    for suffix in ("", "-aaaaaa"):
        name = "venusinf-dev-DataManagementRole" + suffix
        assert not schema.literal_errors("IAM.Role", "RoleName", name)
        rows = [["1", "RoleName", f"`{name}`", "データ管理のロール名"]]
        assert resource_display_selection(
            ROOT, "IAM.Role", rows, None, "CREATE", 1
        ) == (name, name)


def check_secret_naming_values():
    schema = DesignSchemaCatalog(ROOT)
    for name in (
        "sample/dev/db-credentials",
        "app/dev/credentials",
        "app/dev/snowflake/keypair",
        "app/dev/snowflake/keypair/lambda",
        "app/dev/snowflake/keypair/lambda/rotation",
        "app/dev/snowflake/keypair/lambda/rotation/credentials",
        "app/dev/snowflake/keypair/lambda-skbm1r",
    ):
        for field in ("Name", "SecretsManager.Secret.Name"):
            assert not naming_errors(
                ROOT,
                "SecretsManager.Secret",
                [["1", field, f"`{name}`", "認証情報の名前"]],
            )
        assert not schema.literal_errors("SecretsManager.Secret", "Name", name)
        assert resource_display_selection(
            ROOT,
            "SecretsManager.Secret",
            [["1", "Name", f"`{name}`", "名前"]],
            None,
            "CREATE",
            1,
        ) == (name, name)
    for invalid in ("", "UNSET", "PENDING_DEPLOY"):
        with pytest.raises(ValueError):
            resource_display_selection(
                ROOT,
                "SecretsManager.Secret",
                [["1", "Name", f"`{invalid}`", "名前"]],
                None,
                "CREATE",
                1,
            )
    name = "Legacy_Secret.Name"
    rows = [["1", "Name", f"`{name}`", "既存の名前"]]
    with patch("model.validations.naming.naming_targets", return_value={}):
        assert naming_errors(ROOT, "SecretsManager.Secret", rows) == [
            "naming rule missing: SecretsManager.Secret: Name"
        ]
        assert not naming_errors(ROOT, "SecretsManager.Secret", rows, "IMPORT")
    assert resource_display_selection(
        ROOT, "SecretsManager.Secret", rows, None, "IMPORT", 1
    ) == (name, name)


def check_kms_policy_accounts():
    identity, execution = "111111111111", "222222222222"
    target = {
        "environment": "dev",
        "awsAccountId": identity,
        "awsExecutionAccountId": execution,
        "awsRegion": "ap-northeast-1",
        "iacEngine": "cloudformation",
    }
    root_arn = f"arn:aws:iam::{execution}:root"
    macie_arn = f"arn:aws:iam::{execution}:role/aws-service-role/macie.amazonaws.com/AWSServiceRoleForAmazonMacie"
    policy = {
        "Version": "2012-10-17",
        "Id": "key-default",
        "Statement": [
            {
                "Sid": "EnableIamUserPermissions",
                "Effect": "Allow",
                "Principal": {"AWS": root_arn},
                "Action": "kms:*",
                "Resource": "*",
            },
            {
                "Sid": "AllowMacieToDecryptObjects",
                "Effect": "Allow",
                "Principal": {"AWS": macie_arn},
                "Action": "kms:Decrypt",
                "Resource": "*",
            },
        ],
    }
    values = model(
        "kms",
        "KMS.Key",
        "test-key",
        [
            ("KeyId", "[Key](#kms-test-key)", "キーを識別するID"),
            ("KeyPolicy", "[Policy](kms/test-key-policy.json)", "キーの利用権限"),
        ],
        "Key",
        "test-key",
    )
    values.update(
        {
            "observed.row.001-001.property": "KMS.Key.KeyId",
            "observed.row.001-001.value": "`PENDING_DEPLOY`",
            "observed.row.001-001.comment": "キーを識別するID",
        }
    )
    document_key, comment_key = (
        "desired.row.001-002.document",
        "desired.row.001-002.comment",
    )
    values[document_key] = json.dumps(policy, separators=(",", ":"))
    original = dict(values)
    validate_policy_accounts(values, target)
    assert values == original and all(s["Resource"] == "*" for s in policy["Statement"])

    for number in (0, 1):
        invalid = json.loads(values[document_key])
        invalid["Statement"][number]["Principal"]["AWS"] = invalid["Statement"][number][
            "Principal"
        ]["AWS"].replace(execution, identity)
        for array in (False, True):
            wrong = json.loads(json.dumps(invalid))
            arn = wrong["Statement"][number]["Principal"]["AWS"]
            if array:
                wrong["Statement"][number]["Principal"]["AWS"] = [root_arn, arn]
            candidate = {**values, document_key: json.dumps(wrong)}
            for comment in (
                "キーの利用権限",
                f"cross-account:{root_arn}",
                f"cross-account:{arn}extra",
            ):
                with pytest.raises(ValueError) as error:
                    validate_policy_accounts(
                        {**candidate, comment_key: comment}, target
                    )
                assert f"Statement[{number + 1}]" in str(
                    error.value
                ) and execution in str(error.value)
            validate_policy_accounts(
                {
                    **candidate,
                    comment_key: f"外部アカウントへ復号を許可 cross-account:{arn}",
                },
                target,
            )
            validate_policy_accounts(
                {**candidate, "desired.resource.001.resourceMode": "IMPORT"}, target
            )
    fallback = {
        key: value for key, value in target.items() if key != "awsExecutionAccountId"
    }
    validate_policy_accounts(
        {**values, document_key: values[document_key].replace(execution, identity)},
        fallback,
    )
    other = json.loads(values[document_key])
    other["Statement"] = {
        "Effect": "Allow",
        "Principal": {"Service": "logs.ap-northeast-1.amazonaws.com"},
        "Action": "kms:Decrypt",
        "Resource": "*",
    }
    validate_policy_accounts({**values, document_key: json.dumps(other)}, target)
    other["Statement"]["Principal"] = {
        "AWS": macie_arn.replace(
            "macie.amazonaws.com", "macie.me-south-1.amazonaws.com"
        )
    }
    validate_policy_accounts({**values, document_key: json.dumps(other)}, target)


@pytest.mark.parametrize(
    "kind, field", [("CodeBuild.Project", "Name"), ("IAM.Role", "RoleName")]
)
def check_required_resource_names(kind, field):
    name = "app-dev-worker"
    named = (field, f"`{name}`")
    invalid = [
        [],
        [named, named],
        [("name", f"`{name}`")],
        [("Tags[].Key", "`Name`"), ("Tags[].Value", f"`{name}`")],
    ]
    invalid += [
        [(field, value)]
        for value in (
            "",
            "``",
            "`   `",
            "`UNSET`",
            "` UNSET `",
            "`PENDING_DEPLOY`",
            "`Pending`",
            "`TBD`",
            "`none`",
            "`未確定`",
            "`{{application}}`",
            "[worker](#resource-worker)",
        )
    ]
    for fields in invalid:
        for prefix in ("", kind + "."):
            rows = [
                [str(n), prefix + prop, value, "名前"]
                for n, (prop, value) in enumerate(fields, 1)
            ]
            assert naming_errors(ROOT, kind, rows), (kind, rows)


@pytest.mark.parametrize("kind", ["EC2.VPCEndpoint", "EC2.Instance"])
def check_required_name_tag(kind):
    tags = [("Tags[].Key", "`Name`"), ("Tags[].Value", "`app-dev-worker`")]
    confirmed = [
        [str(number), kind + "." + prop, value, "名前"]
        for number, (prop, value) in enumerate(tags, 1)
    ]
    assert resource_display_name(kind, confirmed) == "app-dev-worker"
    assert resource_display_selection(
        ROOT, kind, confirmed, "fallback-label", "CREATE", 1
    ) == ("app-dev-worker", "app-dev-worker")
    valid_findings = Findings(ROOT)
    design_tables.check_required_name_tag(
        ROOT / "docs/designs/dev/123456789012/ec2.md",
        kind,
        "app-dev-worker",
        confirmed,
        findings=valid_findings,
        schema_catalog=DesignSchemaCatalog(ROOT),
    )
    assert not valid_findings.errors, valid_findings.errors
    invalid = [
        [],
        tags[:1],
        [("Tags[].Key", "`name`"), tags[1]],
        [("Tags[].Key", "`NAME`"), tags[1]],
        tags * 2,
        [("Name", "`app-dev-worker`")],
        [("Name", "`app-dev-worker`"), *tags],
        [("Tags", '`{"Name":"app-dev-worker"}`')],
        [tags[0], ("ImageId", "`ami-example`"), tags[1]],
    ]
    invalid += [
        [tags[0], ("Tags[].Value", value)]
        for value in (
            "",
            "``",
            "`   `",
            "`UNSET`",
            "` UNSET `",
            "`PENDING_DEPLOY`",
            "`Pending`",
            "`TBD`",
            "`none`",
            "`not-used`",
            "`{{application}}`",
            "[worker](#worker)",
        )
    ]
    path = ROOT / "docs/designs/dev/123456789012/ec2.md"
    for fields in invalid:
        rows = [
            [str(n), kind + "." + prop, value, "名前"]
            for n, (prop, value) in enumerate(fields, 1)
        ]
        findings = Findings(ROOT)
        design_tables.check_required_name_tag(
            path,
            kind,
            "app-dev-worker",
            rows,
            findings=findings,
            schema_catalog=DesignSchemaCatalog(ROOT),
        )
        assert findings.errors, fields
        with pytest.raises(ValueError) as error:
            resource_display_name(kind, rows)
        assert str(error.value) in findings.errors[0]


@pytest.mark.parametrize("mode", ["CREATE", "IMPORT"])
@pytest.mark.parametrize("value", [None, "``", "`UNSET`", "`PENDING_DEPLOY`"])
def check_glue_database_required_name(mode, value):
    rows = [] if value is None else [["1", "DatabaseInput.Name", value, "name"]]
    with pytest.raises(ValueError):
        resource_display_selection(ROOT, "Glue.Database", rows, None, mode, 1)
    assert DesignSchemaCatalog(ROOT).literal_errors(
        "Glue.Database", "DatabaseInput.Name", "UNSET"
    )


def check_naming_exclusions():
    schema = DesignSchemaCatalog(ROOT)
    for kind, field in (
        ("IAM.ManagedPolicy", "ManagedPolicyName"),
        ("IAM.User", "UserName"),
        ("IAM.InstanceProfile", "InstanceProfileName"),
        ("Config.ConfigurationRecorder", "Name"),
        ("Config.DeliveryChannel", "Name"),
        ("Glue.Connection", "ConnectionInput.Name"),
        ("GuardDuty.Detector", "Name"),
        ("Glue.Database", "DatabaseInput.Name"),
        ("Glue.Table", "TableInput.Name"),
        ("Route53.HostedZone", "Name"),
        ("Route53.RecordSet", "Name"),
    ):
        for prefix in ("", kind + "."):
            rows = [["1", prefix + field, "`example`", "名前"]]
            assert not naming_errors(ROOT, kind, rows)
            if kind == "GuardDuty.Detector":
                with pytest.raises(
                    ValueError, match="display Mapping property missing"
                ):
                    display_rows(kind, [["1", kind + ".Name", "`example`", "名前"]])
                continue
            assert resource_display_selection(ROOT, kind, rows, None, "CREATE", 1) == (
                "example",
                "example",
            )
            for invalid in ("", "UNSET", "PENDING_DEPLOY"):
                with pytest.raises(ValueError, match="must be confirmed"):
                    resource_display_selection(
                        ROOT,
                        kind,
                        [["1", prefix + field, f"`{invalid}`", "名前"]],
                        None,
                        "CREATE",
                        1,
                    )
        assert naming_errors(
            ROOT,
            kind,
            [
                ["1", "Tags[].Key", '"Name"', "タグ"],
                ["2", "Tags[].Value", '"example"', "名前"],
            ],
        ) == [f"naming rule missing: {kind}: Name tag"]
    assert naming_errors(
        ROOT, "IAM.Group", [["1", "GroupName", "`example`", "名前"]]
    ) == ["naming rule missing: IAM.Group: GroupName"]
    assert naming_errors(ROOT, "Glue.Job", [["1", "name", "`example`", "名前"]]) == [
        "naming rule missing: Glue.Job: name"
    ]
    assert schema.literal_errors("Route53.HostedZone", "Name", "x" * 1025)
    for kind, field in (
        ("Config.ConfigurationRecorder", "Name"),
        ("SecretsManager.Secret", "Name"),
        ("Glue.Database", "DatabaseInput.Name"),
        ("Glue.Table", "TableInput.Name"),
    ):
        assert schema.literal_errors(kind, field, "UNSET")
    with pytest.raises(KeyError):
        schema.property_schema("GuardDuty.Detector", "Name")


@pytest.mark.parametrize(
    "kind, rows",
    [
        (
            "KinesisFirehose.DeliveryStream",
            [
                ("DeliveryStreamName", "`dummy`"),
                ("DeliveryStreamType", "`DirectPut`"),
                ("S3DestinationConfiguration.BucketARN", "Pending"),
                ("S3DestinationConfiguration.RoleARN", "Pending"),
            ],
        ),
        (
            "Config.ConfigurationRecorder",
            [("Name", "`default`"), ("RoleARN", "Pending")],
        ),
    ],
)
def check_import_pending_properties(kind, rows):
    values = model(
        "service", kind, "name", [(prop, value, "設定値") for prop, value in rows]
    )
    values["desired.resource.001.resourceMode"] = "IMPORT"
    before = dict(values)
    assert not validate_required_properties(values, ROOT)
    assert values == before
    create = values | {"desired.resource.001.resourceMode": "CREATE"}
    if kind == "Config.ConfigurationRecorder":
        with pytest.raises(
            ValueError, match="required provider schema property missing.*RoleARN"
        ):
            validate_required_properties(create, ROOT)
    else:
        assert validate_required_properties(create, ROOT)
    shown = display_rows(kind, resource_rows(values, "001", kind, ROOT), mode="IMPORT")
    assert any(row[2] == "Pending" for row in shown)


def check_stack_policy():
    values = {"desired.deployment.maxConcurrentStacks": "3"}
    for i, (name, order, template) in enumerate(
        (
            ("app-b-01", "20", "app.yaml"),
            ("network", "10", "network.yaml"),
            ("app-a", "20", "app.yaml"),
        ),
        1,
    ):
        values.update(
            {
                f"desired.stack.{i:03d}.{field}": value
                for field, value in {
                    "name": "cfn-stack-app-dev-" + name,
                    "template": template,
                    "parameters": name + ".json",
                    "deployOrder": order,
                    "placementName": name,
                }.items()
            }
        )
        values[f"display.stack.{i:03d}.comment"] = name + "を配置するstack"
    before = dict(values)
    limit, stacks = stack_model(values)
    assert limit == 3 and values == before
    assert [entry["name"] for _, entry in stacks] == [
        "cfn-stack-app-dev-network",
        "cfn-stack-app-dev-app-a",
        "cfn-stack-app-dev-app-b-01",
    ]
    path = ROOT / "docs/designs/dev/123456789012/cloudformation-stacks.md"
    rendered = model_design.stack_markdown(path, values, ROOT)
    assert (
        "## Deployment設定" not in rendered
        and "| MaxConcurrentStacks |" not in rendered
    )
    assert (
        "<!-- max-concurrent-stacks: 3 -->" in rendered
        and "| Deploy<br>Order |" in rendered
    )
    assert "dependsOn" not in rendered
    with patch("design.layout.input_text", return_value=rendered):
        assert stack_deployment_policy(path) == limit
        restored = stack_design(path)
    assert [
        {key: value for key, value in entry.items() if key != "comment"}
        for entry in restored
    ] == [entry for _, entry in stacks]
    assert [entry["comment"] for entry in restored] == [
        "networkを配置するstack",
        "app-aを配置するstack",
        "app-b-01を配置するstack",
    ]
    assert (
        stack_model(
            {
                key: value
                for key, value in values.items()
                if key != "desired.deployment.maxConcurrentStacks"
            }
        )[0]
        == 1
    )
    for field, value in (
        ("desired.stack.001.deployOrder", "0"),
        ("desired.stack.001.deployOrder", "-1"),
        ("desired.stack.001.deployOrder", "abc"),
        ("desired.deployment.maxConcurrentStacks", "0"),
        ("desired.deployment.maxConcurrentStacks", "-1"),
        ("desired.deployment.maxConcurrentStacks", "1.5"),
    ):
        with pytest.raises(ValueError, match="integer >= 1"):
            stack_model(values | {field: value})
    with pytest.raises(ValueError, match="requires only"):
        stack_model(
            {
                key: value
                for key, value in values.items()
                if key != "desired.stack.001.deployOrder"
            }
        )
    with pytest.raises(ValueError, match="unknown stack design"):
        stack_model(values | {"desired.mapping.001.stack": "cfn-stack-app-dev-network"})
    for invalid in (
        "",
        "invalid",
        "stack-resource",
        "stack-Bad_Id",
        " stack-Resource",
        "stack-Resource ",
        "missing",
        "stack-lowercase",
        "stack-Resource-with-hyphen",
    ):
        with pytest.raises(ValueError):
            cfn_resource_identity(invalid)
    assert cfn_resource_identity("stack-Resource-With-Hyphens") == (
        "stack-Resource-With",
        "Hyphens",
    )
    assert cfn_resource_identity("cfn-stack-app-dev-ism-DepartmentVpc") == (
        "cfn-stack-app-dev-ism",
        "DepartmentVpc",
    )


def check_observed_arn_authority():
    path = ROOT / "model/dev/123456789012/secrets-manager.properties"
    view = ROOT / "docs/designs/dev/123456789012/secrets-manager.md"
    arn = "arn:aws:secretsmanager:ap-northeast-1:123456789012:secret:actual-id"
    values = model(
        "secrets-manager",
        "SecretsManager.Secret",
        "secret",
        [("Id", "[SecretsManager_Secret_001](#secret)", "actual ID")],
    )
    values["observed.row.001-001.value"] = "`" + arn + "`"
    for mode in ("IMPORT", "CREATE"):
        candidate = values | {"desired.resource.001.resourceMode": mode}
        findings = Findings(ROOT)
        with patch("model.sources.model_exists", return_value=True):
            design_validation.check_observed_values(
                [path],
                findings=findings,
                root=ROOT,
                scope=None,
                design_sources={view: candidate},
            )
        assert any("generated ARN persisted" in error for error in findings.errors) == (
            mode == "CREATE"
        )
        with patch("validation.design_tables.catalog_order_errors", return_value=[]):
            design_tables.check_generated_identifier(
                view,
                "SecretsManager.Secret",
                "SecretsManager_Secret_001",
                [["1", "SecretsManager.Secret.Id", "`" + arn + "`", "actual"]],
                {"SecretsManager.Secret": {"SecretsManager.Secret.Id"}},
                findings=findings,
                values=candidate,
            )
        assert any(
            "generated ARN is forbidden" in error for error in findings.errors
        ) == (mode == "CREATE")


def check_desired_only_identifier_reference():
    values = model(
        "quicksight",
        "QuickSight.DataSource",
        "source",
        [
            (
                "Permissions[].Principal",
                '`{"$modelRef":{"logicalId":"QuickSight_Group_001","attribute":"Arn"}}`',
                "分析グループへの権限",
            )
        ],
    )
    expected = values["desired.row.001-001.value"]
    assert resource_rows(values, "001", "QuickSight.DataSource", ROOT)[0][2] == expected
    values["observed.row.001-001.value"] = "gr-dev-finance"
    before = dict(values)
    assert resource_rows(values, "001", "QuickSight.DataSource", ROOT)[0][2] == expected
    assert values == before


def check_loggroup_invalid_values():
    schema = DesignSchemaCatalog(ROOT)
    for value in ("31", "not-a-number"):
        assert schema.literal_errors("Logs.LogGroup", "RetentionInDays", value)
    with pytest.raises(ValueError, match="must be confirmed"):
        resource_display_selection(
            ROOT,
            "Logs.LogGroup",
            [["1", "LogGroupName", "``", "名前"]],
            None,
            "CREATE",
            1,
        )


def check_authoritative_display_identity(tmp_path):
    detector = model(
        "guardduty",
        "GuardDuty.Detector",
        "guardduty.detector",
        [
            (
                "Id",
                '`{"$modelRef":{"logicalId":"GuardDuty_Detector_001","attribute":"Id"}}`',
                "識別子",
            )
        ],
    )
    detector["observed.row.001-001.value"] = "`0123456789abcdef0123456789abcdef`"
    before = dict(detector)
    rows = resource_rows(detector, "001", "GuardDuty.Detector", ROOT)
    resource = dict(entries(detector, "desired.resource."))["001"]
    assert model_design.display_name(detector, "001", resource, rows, ROOT) == (
        "GuardDuty.Detector",
        None,
    )
    assert model_design.display_name(
        detector | {"display.resource.001.label": "primary-detector"},
        "001",
        resource,
        rows,
        ROOT,
    ) == ("primary-detector", None)
    assert detector == before
    kind = "GuardDuty.MalwareProtectionPlan"
    values = {}
    lines = []
    for number, label in enumerate(
        ("BuildProtectionPlan", "QuarantineProtectionPlan"), 1
    ):
        identity = f"{number:03d}"
        logical = f"GuardDuty_MalwareProtectionPlan_{identity}"
        anchor = "resource-" + logical
        values.update(
            {
                f"desired.resource.{identity}.resourceType": kind,
                f"desired.resource.{identity}.logicalId": logical,
                f"desired.resource.{identity}.anchor": anchor,
                f"display.resource.{identity}.label": label,
                "desired.service.identity.lastAllocated": '{"GuardDuty.MalwareProtectionPlan":2}',
            }
        )
        lines.extend(
            [
                f"<!-- resource-logical-id: {logical} -->",
                f'<a id="{anchor}"></a>',
                f"### {kind}: {label}",
            ]
        )
    document = "\n".join(lines)
    path = tmp_path / "docs/designs/dev/team/guardduty.md"
    metadata = {path: ("guardduty", (kind,))}
    candidates = [(values, document, None)]
    for identity in ("001", "002"):
        key = f"display.resource.{identity}.label"
        candidates.append(
            (
                {name: value for name, value in values.items() if name != key},
                document,
                "display",
            )
        )
        for label in ("", "UNSET", "PENDING_DEPLOY", "wrong-label"):
            candidates.append((values | {key: label}, document, "display"))
        logical = f"GuardDuty_MalwareProtectionPlan_{identity}"
        candidates.append(
            (
                values,
                document.replace(f"<!-- resource-logical-id: {logical} -->", ""),
                "hidden logical ID",
            )
        )
        for field, value in (
            ("resourceType", "GuardDuty.Detector"),
            ("logicalId", "OtherPlan"),
        ):
            invalid = values | {f"desired.resource.{identity}.{field}": value}
            with pytest.raises(ValueError, match="logicalId"):
                resource_index(invalid)
            candidates.append((invalid, document, "hidden logical ID"))
    renumbered = {
        key.replace(".001", ".007", 1): value for key, value in values.items()
    }
    candidates.append((renumbered, document, None))
    for candidate, markdown, diagnostic in candidates:
        before = dict(candidate)
        findings = Findings(tmp_path)
        with (
            patch.object(design_validation, "input_text", return_value=markdown),
            patch("model.projection.bound_resource_anchors", return_value={}),
        ):
            design_validation.check_resource_names(
                metadata,
                [path],
                design_sources={path: candidate},
                findings=findings,
                root=tmp_path,
                scope=None,
                definitions_root=ROOT,
            )
        if diagnostic is None:
            assert not findings.errors, findings.errors
        else:
            assert any(diagnostic in error for error in findings.errors), (
                findings.errors
            )
        assert candidate == before


@pytest.mark.parametrize(
    "kind, name, field, diagnostic",
    [
        ("IAM.Role", "app-dev-worker-role", "RoleName", "RoleName"),
        ("EC2.Instance", "app-dev-worker", "InstanceId", "Name tag"),
        ("EC2.VPCEndpoint", "vpce-app-dev-s3", "Id", "Name tag"),
        ("GuardDuty.Detector", "GuardDuty.Detector", "Id", "nameless resource link"),
    ],
)
def check_navigation_display_labels(tmp_path, kind, name, field, diagnostic):
    path = tmp_path / "docs/designs/dev/team/resource.md"
    logical = kind.replace(".", "_") + "_001"
    rows = [["1", kind + "." + field, "`physical-id`", "識別子"]]
    if kind == "IAM.Role":
        rows = [["1", kind + ".RoleName", f"`{name}`", "名前"]]
    lines = [
        f"<!-- resource-logical-id: {logical} -->",
        '<a id="resource"></a>',
        f"### {kind}: {name}",
        *row_table(rows),
    ]
    for label in (name, logical, "wrong-label", "physical-id", "/service-role/" + name):
        index = DesignIndex(ROOT)
        index.get(path, text="\n".join([*lines, f"参照: [{label}](#resource)"]))
        findings = Findings(tmp_path)
        with (
            patch("model.projection.bound_resource_anchors", return_value={}),
            patch("model.sources.model_exists", return_value=False),
            patch(
                "validation.design_links.input_is_file",
                side_effect=lambda target: target == path,
            ),
        ):
            validate_design_links(
                {kind: {kind + "." + field}},
                [path],
                design_index=index,
                design_sources={path: {}},
                findings=findings,
                root=tmp_path,
                scope=None,
                definitions_root=ROOT,
            )
        assert not findings.errors, findings.errors
        messages = [warning["message"] for warning in findings.warnings]
        if label == name:
            assert not messages, messages
        else:
            assert any(diagnostic in message for message in messages), messages

    if kind != "IAM.Role":
        source = path.with_name("references.md")
        index = DesignIndex(ROOT)
        index.get(path, text="\n".join(lines))
        index.get(
            source,
            text="\n".join(
                row_table(
                    [
                        [
                            "1",
                            kind + "." + field,
                            "[physical-id](resource.md#resource)",
                            "参照するID",
                        ]
                    ]
                )
            ),
        )
        findings = Findings(tmp_path)
        with (
            patch("model.projection.bound_resource_anchors", return_value={}),
            patch("model.sources.model_exists", return_value=False),
            patch(
                "validation.design_links.input_is_file",
                side_effect=lambda target: target in {path, source},
            ),
        ):
            validate_design_links(
                {kind: {kind + "." + field}},
                [path, source],
                design_index=index,
                design_sources={path: {}, source: {}},
                findings=findings,
                root=tmp_path,
                scope=None,
                definitions_root=ROOT,
            )
        assert not findings.errors and not findings.warnings, (
            findings.errors,
            findings.warnings,
        )


def check_cfn_identity_inputs(tmp_path):
    values = model("vpc", "EC2.VPC", "vpc", [])
    values["desired.resource.001.cfn-logicalId"] = "existing-stack-Vpc"
    path = tmp_path / "docs/designs/dev/team/vpc.md"
    resources = list(entries(values, "desired.resource."))
    with patch(
        "model.validations.identity.design_target",
        return_value={"iacEngine": "terraform", "awsAccountId": "123456789012"},
    ):
        with pytest.raises(ValueError, match="forbidden for Terraform"):
            validate_resource_identities(
                path, values, tmp_path, resources, definitions_root=ROOT
            )
        without = {
            key: value
            for key, value in values.items()
            if not key.endswith(".cfn-logicalId")
        }
        validate_resource_identities(
            path,
            without,
            tmp_path,
            list(entries(without, "desired.resource.")),
            definitions_root=ROOT,
        )
    stacks = {
        "desired.stack.001.name": "existing-stack",
        "desired.stack.001.template": "network.yaml",
        "desired.stack.001.parameters": "network.json",
        "desired.stack.001.deployOrder": "1",
    }
    with (
        patch(
            "model.validations.identity.design_target",
            return_value={
                "iacEngine": "cloudformation",
                "awsAccountId": "123456789012",
            },
        ),
        patch("model.validations.identity.input_is_file", return_value=True),
        patch("model.files.read_model", return_value=serialize(stacks)),
        patch("model.projection.bound_stack_names", return_value={"existing-stack"}),
    ):
        validate_resource_identities(
            path, values, tmp_path, resources, definitions_root=ROOT
        )
        for invalid, message in (
            ("invalid", "invalid cfn-logicalId"),
            ("absent-Vpc", "undeclared stack"),
        ):
            candidate = values | {"desired.resource.001.cfn-logicalId": invalid}
            with pytest.raises(ValueError, match=message):
                validate_resource_identities(
                    path,
                    candidate,
                    tmp_path,
                    list(entries(candidate, "desired.resource.")),
                    definitions_root=ROOT,
                )


def check_cfn_identity_unresolved_engine(tmp_path) -> None:
    """エンジン未解決時も分割前の Identity 判定を維持する。"""
    values = model("vpc", "EC2.VPC", "vpc", [])
    path = tmp_path / "docs/designs/dev/team/vpc.md"
    create = dict(list(entries(values, "desired.resource."))[0][1])
    create.pop("cfn-logicalId", None)
    imported = create | {"resourceMode": "IMPORT", "cfn-logicalId": "stack-Vpc"}
    with patch("model.validations.identity.design_target", return_value={}):
        with pytest.raises(
            InputValidationError,
            match="cfn-logicalId requires CREATE with a formal CFn type",
        ):
            validate_resource_identities(
                path, values, tmp_path, [("001", imported)], definitions_root=ROOT
            )
        validate_resource_identities(
            path, values, tmp_path, [("001", create)], definitions_root=ROOT
        )
        validate_resource_identities(
            path,
            values,
            tmp_path,
            [("001", create | {"cfn-logicalId": "stack-Vpc"})],
            definitions_root=ROOT,
        )
    with patch(
        "model.validations.identity.design_target",
        return_value={"iacEngine": "unknown", "awsAccountId": "123456789012"},
    ):
        with pytest.raises(
            InputValidationError,
            match="cfn-logicalId requires CREATE with a formal CFn type",
        ):
            validate_resource_identities(
                path, values, tmp_path, [("001", imported)], definitions_root=ROOT
            )
        validate_resource_identities(
            path, values, tmp_path, [("001", create)], definitions_root=ROOT
        )
        with (
            patch("model.validations.identity.input_is_file", return_value=True),
            patch("model.files.read_model", return_value=serialize(STACK_VALUES)),
            patch("model.projection.bound_stack_names", return_value={"other"}),
            pytest.raises(ValueError, match="undeclared stack"),
        ):
            validate_resource_identities(
                path,
                values,
                tmp_path,
                [("001", create | {"cfn-logicalId": "stack-Vpc"})],
                definitions_root=ROOT,
            )
    with patch(
        "model.validations.identity.design_target",
        return_value={"iacEngine": "cloudformation", "awsAccountId": "123456789012"},
    ):
        with pytest.raises(
            InputValidationError,
            match="cfn-logicalId required for CloudFormation CREATE resource",
        ):
            validate_resource_identities(
                path, values, tmp_path, [("001", create)], definitions_root=ROOT
            )
        with pytest.raises(
            InputValidationError,
            match="cfn-logicalId requires CREATE with a formal CFn type",
        ):
            validate_resource_identities(
                path, values, tmp_path, [("001", imported)], definitions_root=ROOT
            )


def check_expanded_design_and_json_digest(tmp_path) -> None:
    root = tmp_path
    design = root / "docs" / "designs" / "dev" / "123456789012" / "vpc.md"
    artifact = design.parent / "vpc" / "vpc01-policy.json"
    artifact.parent.mkdir(parents=True)
    artifact.write_text(
        '{"Version":"2012-10-17","Action":["s3:GetObject"]}\n',
        encoding="utf-8",
    )
    design.write_text(
        """# Amazon VPC 詳細設計

- Design service ID: `vpc`
- Owned catalog resource types: `EC2.VPC`, `EC2.Subnet`

## リソース詳細

<a id="vpc-vpc-app-dev"></a>

### EC2.VPC: vpc-app-dev

| No. | Property | Value | Description |
| ---: | --- | --- | --- |
| 1 | VpcId | PENDING_DEPLOY | VPCを一意に識別するID |
| 2 | CidrBlock | 10.1.0.0/16 | VPCで使用するIPv4アドレス範囲 |
| 3 | Name | vpc-app-dev | VPCを識別するNameタグの値 |
| 4 | PolicyDocument | [policy](vpc/vpc01-policy.json) | VPCに適用するpolicy文書 |

<a id="vpc-sbnt-app-dev-private-01"></a>

### EC2.Subnet: sbnt-app-dev-private-01

| No. | Property | Value | Description |
| ---: | --- | --- | --- |
| 1 | SubnetId | PENDING_DEPLOY | Subnetを一意に識別するID |
| 2 | VpcId | [PENDING_DEPLOY](#vpc-vpc-app-dev) | Subnetが所属するVPC |
| 3 | Name | sbnt-app-dev-private-01 | Subnetを識別するNameタグの値 |
""",
        encoding="utf-8",
    )
    model = "\n".join(expanded_design(design.read_text().splitlines())[0])
    assert "- Owned catalog resource types: `EC2.VPC`, `EC2.Subnet`" in model
    assert "### EC2.VPC: vpc-app-dev" in model
    assert "| EC2.VPC.VpcId | PENDING_DEPLOY |" in model
    assert "| EC2.VPC.CidrBlock | 10.1.0.0/16 |" in model
    assert "| EC2.VPC.Name | vpc-app-dev |" in model
    validate_aws_document(policy_json(artifact.read_text(encoding="utf-8")))
    assert "| EC2.Subnet.SubnetId | PENDING_DEPLOY |" in model
    assert "| EC2.Subnet.VpcId | [PENDING_DEPLOY](#vpc-vpc-app-dev) |" in model
    assert "| EC2.Subnet.Name | sbnt-app-dev-private-01 |" in model
    assert "\n".join(expanded_design(design.read_text().splitlines())[0]) == model

    s3_design = design.with_name("s3.md")
    s3_artifact = s3_design.parent / "s3" / "app-data-bucket-policy.json"
    s3_artifact.parent.mkdir(parents=True)
    s3_artifact.write_text(
        '{"Version":"2012-10-17","Statement":[]}\n', encoding="utf-8"
    )
    s3_design.write_text(
        """# Amazon S3 詳細設計

- Design service ID: `s3`
- Owned catalog resource types: `S3.Bucket`, `S3.BucketPolicy`

## リソース一覧

### S3.Bucket

| No. | ResourceName | Comment |
| ---: | --- | --- |
| 1 | [app-dev-data-123456789012](#s3-app-dev-data-123456789012) | アプリケーションのデータを保管するbucket |

## リソース詳細

<a id="s3-app-dev-data-123456789012"></a>

### S3.Bucket: app-dev-data-123456789012

| No. | Property | Value | Description |
| ---: | --- | --- | --- |
| 1 | BucketName | app-dev-data-123456789012 | application dataを格納するbucketの名前 |
| 2 | Region | us-east-1 | bucketを配置するAWS region |
| 3 | BucketEncryption[].KMSMasterKeyID | [alias/app-data](kms.md#kms-appdatakeyalias) | 新規objectのdefault暗号化に使用するKMS key alias |
| 4 | BucketEncryption[].SSEAlgorithm | aws:kms | 暗号化方式 |
| 5 | VersioningConfiguration.Status | Enabled | objectのversion保持状態 |
| 6 | S3.BucketPolicy.PolicyDocument | [app-data-bucket-policy.json](s3/app-data-bucket-policy.json) | bucketへのaccessを制御するpolicy document |
""",
        encoding="utf-8",
    )
    lines, children = expanded_design(s3_design.read_text().splitlines())
    s3_model = "\n".join(lines)
    assert "### S3.Bucket: app-dev-data-123456789012" in s3_model
    assert not children  # BucketPolicy is an identity-free configuration.
    assert "| S3.Bucket.BucketName | app-dev-data-123456789012 |" in s3_model
    assert "| S3.Bucket.Region | us-east-1 |" in s3_model
    assert (
        "| S3.Bucket.BucketEncryption.ServerSideEncryptionConfiguration[].ServerSideEncryptionByDefault.KMSMasterKeyID | [alias/app-data](kms.md#kms-appdatakeyalias) |"
        in s3_model
    )
    assert (
        "| S3.Bucket.BucketEncryption.ServerSideEncryptionConfiguration[].ServerSideEncryptionByDefault.SSEAlgorithm |"
        in s3_model
    )
    assert "S3.BucketPolicy.Bucket |" not in s3_model
    assert "| S3.BucketPolicy.PolicyDocument |" in s3_model
    validate_aws_document(policy_json(s3_artifact.read_text(encoding="utf-8")))
    assert len([line for line in lines if line.startswith("### S3.Bucket:")]) == 1
    artifact.write_text(
        '{"Version":"2012-10-17","Action":["s3:GetObject"]}\n',
        encoding="utf-8",
    )
    design.write_text(
        design.read_text(encoding="utf-8")
        .replace("VpcId | PENDING_DEPLOY", "VpcId | vpc-0123456789abcdef0")
        .replace(
            "[PENDING_DEPLOY](#vpc-vpc-app-dev)",
            "[vpc-0123456789abcdef0](#vpc-vpc-app-dev)",
        )
        .replace("SubnetId | PENDING_DEPLOY", "SubnetId | subnet-0123456789abcdef0"),
        encoding="utf-8",
    )
    deployed = "\n".join(expanded_design(design.read_text().splitlines())[0])
    assert "| EC2.VPC.VpcId | vpc-0123456789abcdef0 |" in deployed
    assert "| EC2.Subnet.SubnetId | subnet-0123456789abcdef0 |" in deployed
    assert (
        "| EC2.Subnet.VpcId | [vpc-0123456789abcdef0](#vpc-vpc-app-dev) |" in deployed
    )


@pytest.mark.parametrize("value", ["", "``", '`""`', "`UNSET`", "`ATHENA`"])
def check_required_datasource_type(value):
    values = model(
        "quicksight",
        "QuickSight.DataSource",
        "source",
        [
            ("Name", "`qs-app-dev-athena`", "名前"),
            (
                "Credentials.KeyPairCredentials",
                "[設定](quicksight/credentials.json)",
                "認証設定",
            ),
        ],
    )
    before = dict(values)
    with pytest.raises(ValueError, match="QuickSight.DataSource.Type"):
        validate_required_properties(values, ROOT)
    complete = values | {
        "desired.row.001-003.property": "QuickSight.DataSource.Type",
        "desired.row.001-003.value": value,
        "desired.row.001-003.comment": "接続方式",
    }
    if value == "`ATHENA`":
        validate_required_properties(complete, ROOT)
    else:
        with pytest.raises(ValueError, match="QuickSight.DataSource.Type"):
            validate_required_properties(complete, ROOT)
    assert values == before


def check_implicit_grouped_required_property():
    grouped = model(
        "s3",
        "S3.Bucket",
        "bucket",
        [
            ("BucketName", "`app-dev-data-123456789012`", "名前"),
            ("S3.BucketPolicy.PolicyDocument", "", "ポリシー"),
        ],
    )
    with pytest.raises(ValueError) as error:
        validate_required_properties(grouped, ROOT)
    assert "S3.BucketPolicy.PolicyDocument" in str(error.value)
    assert "S3.BucketPolicy.Bucket" not in str(error.value)


@pytest.mark.parametrize("missing", [None, "ConnectionInput", "CatalogId", "boolean"])
def check_required_property_parents(tmp_path, missing):
    fields = [
        ("ConnectionInput.Name", "`sample`", "接続名"),
        (
            "Name",
            '`{"$modelRef":{"logicalId":"Glue_Connection_001","attribute":"Name"}}`',
            "一意に識別するID",
        ),
        ("CatalogId", "`123456789012`", "CatalogのID"),
        ("ConnectionInput.ConnectionType", "`JDBC`", "接続方式"),
        (
            "ConnectionInput.PhysicalConnectionRequirements.AvailabilityZone",
            "`ap-northeast-1a`",
            "配置先",
        ),
        ("ConnectionInput.ValidateCredentials", "`true`", "認証確認"),
    ]
    values = model("glue", "Glue.Connection", "sample", fields)
    path = tmp_path / "docs/designs/dev/team/glue.md"
    metadata = {path: ("glue", ("Glue.Connection",))}
    rows = [
        [str(n), field, value, comment]
        for n, (field, value, comment) in enumerate(fields, 1)
    ]
    if missing in {"ConnectionInput", "CatalogId"}:
        removed = {
            key.rsplit(".", 1)[0]
            for key, value in values.items()
            if key.endswith(".property")
            and (
                value == "Glue.Connection." + missing
                or value.startswith("Glue.Connection." + missing + ".")
            )
        }
        values = {
            key: value
            for key, value in values.items()
            if key.rsplit(".", 1)[0] not in removed
        }
        rows = [
            row
            for row in rows
            if row[1] != missing and not row[1].startswith(missing + ".")
        ]
    elif missing == "boolean":
        rows[-1][2] = "`not-a-boolean`"
        values["desired.row.001-006.value"] = "`not-a-boolean`"
    document = markdown_for(path, values, ROOT)
    validator = validation_runner.Validator(tmp_path, definitions_root=ROOT)
    validator.design_sources = {path: values}
    validator.schema_catalog = DesignSchemaCatalog(ROOT)
    with (
        patch("validation.design_tables.input_text", return_value=document),
        patch("model.projection.bound_resource_anchors", return_value={}),
    ):
        validator.check_design_tables(
            metadata, *validator.catalog_design_properties(), [path]
        )
    if missing in {"ConnectionInput", "CatalogId"}:
        with pytest.raises(
            ValueError,
            match="required provider schema property missing: Glue.Connection."
            + missing,
        ):
            validate_required_properties(values, ROOT)
        assert any(
            "required provider schema property missing" in error
            and "Glue.Connection." + missing in error
            for error in validator.errors
        ), validator.errors
    elif missing == "boolean":
        assert any(
            "provider schema violation" in error for error in validator.errors
        ), validator.errors
    else:
        validate_required_properties(values, ROOT)
        assert not validator.errors, validator.errors


def check_candidate_model_metadata(tmp_path):
    findings = Findings(tmp_path)
    values = {
        "desired.service.iam.serviceId": "s3",
        "desired.service.iam.ownedCatalogResourceTypes": "IAM.Role",
    }
    design_validation.model_service_metadata(
        tmp_path / "iam.properties", {"IAM.Role"}, findings=findings, values=values
    )
    assert any(
        "inconsistent model service metadata key" in error for error in findings.errors
    )


def check_candidate_design_diagnostics(tmp_path):
    path = tmp_path / "docs/designs/dev/team/iam.md"
    values = model(
        "iam", "IAM.Role", "app-dev-role", [("RoleName", "`app-dev-role`", "名前")]
    )
    anchor = values["desired.resource.001.anchor"]
    metadata = {path: ("iam", ("IAM.Role",))}
    document = "\n".join(
        [
            "<!-- resource-logical-id: IAM_Role_001 -->",
            f'<a id="{anchor}"></a>',
            "### IAM.Role: other-role",
            *row_table([["1", "RoleName", "`app-dev-role`", "名前"]]),
        ]
    )
    findings = Findings(tmp_path)
    with (
        patch.object(design_validation, "input_text", return_value=document),
        patch("model.projection.bound_resource_anchors", return_value={}),
    ):
        design_validation.check_resource_names(
            metadata,
            [path],
            findings=findings,
            root=tmp_path,
            scope=None,
            definitions_root=ROOT,
            design_sources={path: values},
        )
    assert any(
        "resource heading must display resource name" in error
        for error in findings.errors
    ), findings.errors
    path.parent.mkdir(parents=True)
    path.write_text(document, encoding="utf-8")
    validator = validation_runner.Validator(tmp_path, definitions_root=ROOT)
    validator.design_sources = {path: values}
    validator.schema_catalog = DesignSchemaCatalog(ROOT)
    with (
        patch.object(
            design_tables,
            "input_text",
            return_value=document.replace("| RoleName |", "| MaxSessionDuration |"),
        ),
        patch("model.projection.bound_resource_anchors", return_value={}),
    ):
        validator.check_design_tables(
            metadata, *validator.catalog_design_properties(), [path]
        )
    assert any(
        "provider schema violation" in error and "IAM.Role.MaxSessionDuration" in error
        for error in validator.errors
    ), validator.errors
    validator.check_design_overviews([path])
    assert any(
        "resource overview must appear exactly once" in error
        for error in validator.errors
    ), validator.errors


def rejects(action, *messages):
    try:
        action()
    except ValueError as error:
        assert all(message in str(error) for message in messages), str(error)
        return str(error)
    raise AssertionError(f"invalid input accepted: {messages}")


def check_rotation_inputs():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "project.json").write_text(
            json.dumps(
                {
                    "projectName": "test",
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
            + "\n"
        )
        path = root / "docs/designs/dev/123456789012/secretsmanager.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        write_model(
            root / "model/dev/123456789012/cloudformation-stacks.properties",
            STACK_VALUES,
        )
        for count in (1, 2):
            values = rotation_fixture(count)
            output = markdown_for(path, values, root)
            path.write_text(output)
            _, children = expanded_design(output.splitlines())
            assert len(children) == count
            sync_views.validate_views(root, root, [path], {path: values})
            assert "### SecretsManager.RotationSchedule" not in output
            assert "| RotationSchedule.SecretId |" not in output
            assert "| RotationSchedule.AutomaticallyAfterDays | `30` |" in output
            assert "app-dev-secret-1_rotate：属性の設定値" in output
            sync_views.validate_views(root, root, [path], {path: values})
            source = root / "model/dev/123456789012/secretsmanager.properties"
            resolver = model_projection.reference_resolver(
                values, scope_for(source), root
            )
            snapshot, _, producer = resolver.resolve(
                model_reference("SecretsManager_RotationSchedule_001", "Id"),
                scope_for(source),
            )
            assert (producer["resourceType"], producer["logicalId"]) == (
                "SecretsManager.RotationSchedule",
                "SecretsManager_RotationSchedule_001",
            )
            TestCase().assertEqual(
                address(
                    snapshot.scope,
                    producer,
                    consumer_scope=snapshot.scope,
                    label="PENDING_DEPLOY",
                ),
                "[PENDING_DEPLOY](#" + values["desired.resource.002.anchor"] + ")",
            )

        comments = dict(values)
        comments["desired.row.002-001.comment"] = "属性：設定値"
        path.write_text(markdown_for(path, comments, root))
        path.write_text(output)

        hidden_only = {
            key: value
            for key, value in rotation_fixture().items()
            if not key.startswith(("desired.row.002-001.", "desired.row.002-002."))
        }
        rejects(
            lambda: markdown_for(path, hidden_only, root), "requires a visible property"
        )

        metadata = rotation_fixture()
        for key in list(metadata):
            if key.startswith("desired.row.002-"):
                row, field = key.removeprefix("desired.row.002-").split(".", 1)
                metadata[f"desired.row.002-{int(row) + 4:03d}.{field}"] = metadata.pop(
                    key
                )
        for index, (field, value) in enumerate(
            (
                ("Key", "cryptographicAlgorithm"),
                ("Value", "RS256"),
                ("Key", "Key"),
                ("Value", "true"),
            ),
            1,
        ):
            prefix = f"desired.row.002-{index:03d}."
            metadata.update(
                {
                    prefix + "property": "SecretsManager.RotationSchedule"
                    + ".ExternalSecretRotationMetadata[]."
                    + field,
                    prefix + "value": f"`{value}`",
                    prefix + "comment": "外部ローテーションの設定値",
                }
            )
        metadata_output = markdown_for(path, metadata, root)
        path.write_text(metadata_output)
        for index, (field, value) in enumerate(
            (("cryptographicAlgorithm", "RS256"), ("Key", "true")), 1
        ):
            assert (
                f"| RotationSchedule.Metadata[{index}].{field} | `{value}` |"
                in metadata_output
            )
        assert (
            "| SecretsManager.RotationSchedule.ExternalSecretRotationMetadata"
            not in metadata_output
        )
        sync_views.validate_views(root, root, [path], {path: metadata})
        validator = validation_runner.Validator(root, definitions_root=ROOT)
        validator.design_sources = {path: metadata}
        validator.schema_catalog = DesignSchemaCatalog(ROOT)
        validator.check_design_tables(
            {
                path: (
                    "secretsmanager",
                    ("SecretsManager.Secret", "SecretsManager.RotationSchedule"),
                )
            },
            *validator.catalog_design_properties(),
            [path],
        )
        assert not validator.errors, validator.errors
        path.write_text(output)

        # Both desired metadata and the formal property are authoritative.
        for field in ("parentReference", "parentProperty"):
            bad = dict(values)
            del bad[f"desired.resource.002.{field}"]
            rejects(
                lambda *, bad=bad: markdown_for(path, bad, root),
                "SecretsManager_RotationSchedule_001",
                field,
                "SecretsManager.RotationSchedule" + ".SecretId",
            )
        for target, attribute, diagnostic in (
            ("SecretsManager_Secret_999", "Id", "producer logicalId is absent"),
            (
                "SecretsManager_Secret_001",
                "Missing",
                "unsupported JSON Resource attribute",
            ),
            (
                "SecretsManager_RotationSchedule_001",
                "Id",
                "JSON Resource reference type differs",
            ),
        ):
            bad = {
                **values,
                "desired.resource.002.parentReference": json.dumps(
                    model_reference(target, attribute)
                ),
            }
            rejects(lambda *, bad=bad: markdown_for(path, bad, root), diagnostic)
        for key, value in (
            (
                "desired.resource.002.parentProperty",
                "SecretsManager.RotationSchedule" + ".Id",
            ),
            (
                "desired.row.002-003.value",
                '`{"$modelRef":{"logicalId":"SecretsManager_Secret_002","attribute":"Id"}}`',
            ),
        ):
            bad = {**values, key: value}
            rejects(
                lambda *, bad=bad: markdown_for(path, bad, root),
                "invalid grouped parentProperty"
                if key.endswith("parentProperty")
                else "grouped formal row does not match parentReference",
            )
        for row in ("002-003",):
            bad = {
                key: value
                for key, value in values.items()
                if not key.startswith((f"desired.row.{row}.", f"observed.row.{row}."))
            }
            rejects(
                lambda *, bad=bad: markdown_for(path, bad, root),
                "SecretsManager_RotationSchedule_001",
                ".SecretId",
            )
        bad = dict(values)
        for key, value in list(values.items()):
            if key.startswith("desired.row.002-003."):
                bad[key.replace("002-003", "002-004")] = value
        rejects(
            lambda: markdown_for(path, bad, root),
            "SecretsManager_RotationSchedule_001",
            "exactly one formal row",
        )
        bad = {
            **values,
            "desired.resource.004.parentReference": values[
                "desired.resource.002.parentReference"
            ],
            "desired.row.004-003.value": values["desired.row.002-003.value"],
        }
        rejects(
            lambda: markdown_for(path, bad, root),
            "SecretsManager_RotationSchedule_002",
            "too many grouped children",
            "SecretsManager_Secret_001",
        )

        # Parsing must reject edits independently of model generation.
        invalid_views = [
            (
                output.replace(
                    "<!-- logical-id: SecretsManager_RotationSchedule_001 -->", ""
                ),
                "require anchor and logical ID",
            ),
            (
                output.replace("app-dev-secret-1_rotate：", ""),
                "confirmed display name required",
            ),
            (
                output.replace("SecretsManager.Secret:", "S3.Bucket:").replace(
                    "| RotationSchedule.", "| SecretsManager.RotationSchedule."
                ),
                "wrong parent",
            ),
            (
                output.replace(
                    "<!-- logical-id: SecretsManager_RotationSchedule_002 -->",
                    "<!-- logical-id: SecretsManager_RotationSchedule_001 -->",
                ),
                "duplicate grouped logical ID",
            ),
        ]
        for invalid, message in invalid_views:
            rejects(
                lambda *, invalid=invalid: expanded_design(invalid.splitlines()),
                message,
            )
        lines = output.splitlines()
        child_rows = [line for line in lines if "| RotationSchedule." in line][:2]
        second_child = [
            line.replace("secret-1_rotate", "secret-3_rotate").replace(
                "SecretsManager_RotationSchedule_001",
                "SecretsManager_RotationSchedule_003",
            )
            for line in child_rows
        ]
        insertion = lines.index(child_rows[-1]) + 1
        rejects(
            lambda: expanded_design(
                lines[:insertion] + second_child + lines[insertion:]
            ),
            "too many grouped children",
        )
        path.write_text(output)
        mismatch = {
            **values,
            "desired.resource.002.parentReference": '`{"$modelRef":{"logicalId":"SecretsManager_Secret_002","attribute":"Id"}}`',
        }
        rejects(
            lambda: markdown_for(path, mismatch, root),
            "grouped formal row does not match parentReference",
        )


def test_pipeline_action_catalog_order_and_event_target_display():
    kind = "CodePipeline.Pipeline"
    fields = [
        ("ActionTypeId.Category", "Source"),
        ("Name", "source"),
        ("OutputArtifacts[].Name", "out-a"),
        ("Namespace", "Vars"),
        ("RunOrder", "1"),
        ("ActionTypeId.Category", "Deploy"),
        ("Name", "deploy"),
        ("InputArtifacts[].Name", "in-a"),
        ("InputArtifacts[].Name", "in-b"),
        ("Configuration", '{"Key":"value"}'),
        ("RunOrder", "2"),
    ]
    rows = [
        [
            str(i),
            kind + ".Stages[].Actions[]." + field,
            "`" + value + "`",
            "Key: comment" if field == "Configuration" else "",
        ]
        for i, (field, value) in enumerate(fields)
    ]
    rows.append(["stage", kind + ".Stages[].Name", "`stage`", ""])
    rows.extend(
        [
            [
                "next-category",
                kind + ".Stages[].Actions[].ActionTypeId.Category",
                "`Source`",
                "",
            ],
            ["next-name", kind + ".Stages[].Actions[].Name", "`next`", ""],
            ["next-stage", kind + ".Stages[].Name", "`next-stage`", ""],
        ]
    )
    assert catalog_order_errors(kind, rows, ROOT)
    ordered = catalog_display_rows(rows, kind, ROOT)
    assert not catalog_order_errors(kind, ordered, ROOT, verified_display=True)
    table = model_design.resource_table_lines(
        {"resourceType": kind}, "fixture", ordered, [], ROOT
    )
    shown = [cells(line) for line in table[2:]]
    names = [row[1] for row in shown]
    assert any(
        row[1] == "Stages[2].Actions[1].Name" and row[2] == "`next`" for row in shown
    )
    assert (
        names.index("Stages[1].Actions[1].Name")
        < names.index("Stages[1].Actions[1].Namespace")
        < names.index("Stages[1].Actions[1].OutputArtifacts[1].Name")
    )
    assert names.index("Stages[1].Actions[2].InputArtifacts[1].Name") < names.index(
        "Stages[1].Actions[2].Name"
    )
    assert [row[2] for row in shown if ".InputArtifacts[" in row[1]] == [
        "`in-a`",
        "`in-b`",
    ]
    assert any(
        row[1].endswith("Configuration.Key") and row[2] == "`value`" for row in shown
    )

    kind = "Events.Rule"
    fields = [
        "Targets[].Arn",
        "Targets[].Id",
        "Targets[].RoleArn",
        "Targets[].InputTransformer.InputPathsMap",
        "Targets[].InputTransformer.InputTemplate",
    ]
    rows = [
        [str(i), kind + "." + field, "`value`", ""] for i, field in enumerate(fields)
    ]
    ordered = catalog_display_rows(rows, kind, ROOT)
    table = model_design.resource_table_lines(
        {"resourceType": kind}, "fixture", ordered, [], ROOT
    )
    assert [cells(line)[1] for line in table[2:]] == [
        fields[index].replace("[]", "[1]") for index in (0, 1, 3, 4, 2)
    ]


@pytest.mark.parametrize("acceptance", [True, False])
def test_endpoint_service_design(tmp_path, acceptance):
    """Render provider settings and compare native booleans and principal sets."""
    catalog = DesignSchemaCatalog(ROOT)
    service = "EC2.VPCEndpointService"
    permissions = service + "Permissions"
    principals = [
        "arn:aws:iam::123456789012:root",
        "arn:aws:iam::123456789012:role/reader",
    ]
    for kind, fields in (
        (
            service,
            [
                ("AcceptanceRequired", "`" + json.dumps(acceptance) + "`", "承認要否"),
                ("SupportedIpAddressTypes", '`["ipv4"]`', "対応形式"),
            ],
        ),
        (
            permissions,
            [
                ("ServiceId", "`vpce-svc-0123456789abcdef0`", "サービス"),
                ("AllowedPrincipals", "`" + json.dumps(principals) + "`", "許可先"),
            ],
        ),
    ):
        values = model("ec2", kind, kind, fields)
        assert validate_required_properties(values, ROOT) == []
        markdown = markdown_for(tmp_path / "docs/designs/dev/team/ec2.md", values, ROOT)
        assert values["desired.resource.001.anchor"] in markdown
        assert all(field in markdown for field, _, _ in fields)
    with pytest.raises(KeyError):
        catalog.property_schema(service, "ServiceName")
    assert catalog.required_properties(permissions) == {"ServiceId"}
    assert catalog.typed_literal_errors(service, "AcceptanceRequired", 1)
    assert catalog.typed_literal_errors(permissions, "AllowedPrincipals", principals[0])
    assert catalog.typed_literal_errors(service, "SupportedIpAddressTypes", ["other"])
    assert not compare_values(
        acceptance,
        not acceptance,
        "AcceptanceRequired",
        rules=REGISTRY.require_comparison(service),
    ).equal
    assert compare_values(
        principals,
        principals[::-1],
        "AllowedPrincipals",
        rules=REGISTRY.require_comparison(permissions),
    ).equal


def test_logs_account_policy_string(tmp_path):
    """Keep the masking JSON as one string through design and IaC comparison."""
    kind = "Logs.AccountPolicy"
    catalog = DesignSchemaCatalog(ROOT)
    assert catalog.cloudformation_type(kind) == "AWS::Logs::AccountPolicy"
    assert catalog.property_schema(kind, "PolicyDocument")["type"] == "string"
    identifiers = [
        "arn:aws:dataprotection::aws:data-identifier/" + name
        for name in (
            "CreditCardNumber",
            "CreditCardExpiration",
            "CreditCardSecurityCode",
        )
    ]
    document = json.dumps(
        {
            "Name": "mask-cards",
            "Version": "2021-06-01",
            "Statement": [
                {"Sid": sid, "DataIdentifier": identifiers, "Operation": operation}
                for sid, operation in (
                    ("audit", {"Audit": {"FindingsDestination": {}}}),
                    ("mask", {"Deidentify": {"MaskConfig": {}}}),
                )
            ],
        },
        separators=(",", ":"),
    )
    fields = [
        ("PolicyName", "`mask-cards`", "ポリシー名"),
        ("PolicyType", "`DATA_PROTECTION_POLICY`", "種類"),
        ("PolicyDocument", f"`{document}`", "マスキング設定"),
        ("Scope", "`ALL`", "対象範囲"),
    ]
    path = tmp_path / "docs/designs/dev/team/cloudwatch-logs.md"
    for rows in (fields, fields[:-1]):
        values = model("cloudwatch-logs", kind, "mask-cards", rows)
        assert validate_required_properties(values, ROOT) == []
        markdown = markdown_for(path, values, ROOT)
        rendered = markdown.split("```json", 1)[1].split("```", 1)[0]
        assert json.loads(rendered) == json.loads(document)
    desired = desired_value(
        "cloudwatch-logs",
        dict(entries(values, "desired.row."))["001-003"],
        kind,
        local_comparison=True,
        desired_reference=None,
        property_schema=catalog.property_schema,
        evaluate=None,
        model_path=path,
        catalog=catalog,
    ).require_value()
    assert desired == document
    rules = REGISTRY.require_comparison(kind)
    for actual in (
        document,
        document.replace("mask-cards", "other"),
        json.loads(document),
    ):
        result = compare_values(desired, actual, "PolicyDocument", rules=rules)
        assert result.equal is (actual == document)


if __name__ == "__main__":
    raise SystemExit(run(__file__))
