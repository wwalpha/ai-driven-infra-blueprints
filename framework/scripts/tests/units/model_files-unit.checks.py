#!/usr/bin/env python3
"""Focused checks; test sources define the current verification responsibilities."""

import subprocess
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import io
import json
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from functools import partial as _bind_framework_callback

import model.files as model_files
import pytest
import task_contract_core as tasks
from model.cli import main as cli_main
from model.files import load_model, resource_keys
from model.format import FORMAT, INDEX, owner, serialize, split
from model.importing.scope import reference_reader, restrict
from model.projection import bound_resource_anchors
from model.sources import list_models, source_scope
from support.model_files_fixtures import (
    Path,
    model_parts,
    properties,
    resource_reading_fixture,
    sync_files,
    sys,
    write_model,
)
from support.model_parameter_inputs_fixtures import fixture as parameter_fixture
from support.model_v2_fixtures import format_fixture
from support.pytest_cli import run
from utils.input_cache import input_context, memo_table

from model import sources

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


def check_cfn_selector():
    text = 'desired.resource.007.resourceType=EC2.VPC\ndesired.resource.007.logicalId=EC2_VPC_001\ndesired.service.identity.lastAllocated={"EC2.VPC":1}\ndesired.resource.007.cfn-logicalId=cfn-stack-app-dev-network-Vpc\n'
    assert resource_keys(text, "007") == resource_keys(text, "EC2_VPC_001")
    for selector in ("ec2-network", "cfn-stack-app-dev-network-Vpc"):
        with pytest.raises(ValueError):
            resource_keys(text, selector)


def check_template_users(tmp_path, capsys):
    """A shared template resolves only its own alias and environment-specific parameters."""
    parameter_fixture(tmp_path)
    template = "infra/cloudformation/templates/team/fixture.yaml"
    args = ["template-users", "--repository-root", str(tmp_path)]
    assert cli_main([*args, template]) == 0
    consumers = json.loads(capsys.readouterr().out)
    assert [item["environment"] for item in consumers] == ["preview", "prod"]
    # Absolute paths inside the repository locate the same consumers without path escapes.
    assert cli_main([*args, str(tmp_path / template)]) == 0
    assert json.loads(capsys.readouterr().out) == consumers
    for bad in (tmp_path.parent / template, tmp_path / template / "../fixture.yaml"):
        assert cli_main([*args, str(bad)]) == 1
        assert not capsys.readouterr().out
    link = tmp_path / "infra"
    link.symlink_to(tmp_path.parent, target_is_directory=True)
    assert cli_main([*args, str(tmp_path / template)]) == 1
    assert not capsys.readouterr().out
    link.unlink()
    for item in consumers:
        env = item["environment"]
        assert item["parameters"] == f"infra/cloudformation/parameters/{env}/team/fixture.json"
        assert item["stack"] == "fixture" and item["template"] == template
        assert (tmp_path / item["file"]).read_text().splitlines()[item["line"] - 1].endswith("=fixture.yaml")
    assert cli_main([*args, template.replace("/team/", "/other/")]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert cli_main([*args, "../fixture.yaml"]) == 1
    assert not capsys.readouterr().out


def check_offline_query_selection(tmp_path, monkeypatch, capsys):
    """Concurrent ordinary tasks do not select a writer or relax IMPORT or explicit scopes."""
    monkeypatch.delenv(tasks.SELECTOR, raising=False)
    _, paths = parameter_fixture(tmp_path)
    first = tmp_path / "tasks/example.md"
    second = first.with_name("other.md")
    second.write_text(first.read_text().replace("example.md", "other.md"))
    source = str(paths["preview"])
    args = ["find", source, "EnableDnsSupport", "--property"]
    before = [path.read_bytes() for path in (first, second)]
    for command in (
        args, ["resource", source, "017", "--identity-only"],
        ["incoming", source, "017"], ["trace", source, "desired.resource.017.logicalId"],
        ["read", source],
        ["template-users", "infra/cloudformation/templates/team/fixture.yaml",
         "--repository-root", str(tmp_path)],
    ):
        assert cli_main(command) == 0, capsys.readouterr().err
        assert json.loads(capsys.readouterr().out)
    assert before == [path.read_bytes() for path in (first, second)]
    with pytest.raises(ValueError, match="multiple running"):
        tasks.task_path(tmp_path)
    with pytest.raises(ValueError, match="multiple running"):
        load_model(paths["preview"])
    monkeypatch.setenv(tasks.SELECTOR, "tasks/missing.md")
    assert cli_main(args) == 1
    assert "missing" in capsys.readouterr().err
    monkeypatch.delenv(tasks.SELECTOR)
    second.write_text(second.read_text().replace(
        "## Task contract", "## Task contract\n- Workflow: `import`\n- IMPORT target: `prod/team/vpc`"
    ))
    assert cli_main(args) == 1
    assert "IMPORT" in capsys.readouterr().err
    monkeypatch.setenv(tasks.SELECTOR, "tasks/other.md")
    assert cli_main(args) == 1
    assert "outside selected" in capsys.readouterr().err
    monkeypatch.setenv(tasks.SELECTOR, "tasks/example.md")
    assert cli_main(args) == 0
    assert capsys.readouterr().out


def check_ambiguous_short_field(tmp_path, capsys):
    """Never pool two distinct nested fields merely because they share a leaf name."""
    _, paths = parameter_fixture(tmp_path)
    model = paths["preview"]
    values = dict(load_model(model).authoritative)
    values["desired.resource.017.cfn-logicalId"] = "cfn-stack-app-dev-network-Vpc"
    values["desired.row.017-004.property"] = "EC2.VPC.Outer.Enabled"
    values["desired.row.017-005.property"] = "EC2.VPC.Other.Enabled"
    values["desired.row.017-005.value"] = "`false`"
    values["desired.row.017-005.comment"] = "Other"
    write_model(model, values)
    args = ["resource", str(model), "017", "--property"]
    assert cli_main([*args, "Enabled"]) == 1
    error = capsys.readouterr().err
    assert "ambiguous property" in error, error
    assert cli_main([*args, "EC2.VPC.Other.Enabled"]) == 0
    records = json.loads(capsys.readouterr().out)
    assert records["desired.row.017-005.value"][2] == "`false`"
    assert "desired.row.017-004.value" not in records
    for key in ("Vp", "VpcAlias", "vpc"):
        assert cli_main(["resource", str(model), f"cfn:{key}", "--identity-only"]) == 1
        assert "found 0" in capsys.readouterr().err
    assert cli_main(["resource", str(model), "cfn:Vpc", "--property", "EC2.VPC.Other.Enabled"]) == 0
    assert json.loads(capsys.readouterr().out) == records


def check_direct_and_reference_queries(tmp_path, capsys):
    _, paths = parameter_fixture(tmp_path)
    path = paths["preview"]
    values = dict(load_model(path).authoritative)
    values["desired.row.017-005.property"] = "EC2.VPC.Nested.EnableDnsSupport"
    values["desired.row.017-005.value"] = "`false`"
    values["desired.row.017-005.comment"] = "Nested"
    write_model(path, values)
    args = ["resource", str(path)]
    assert cli_main([*args, "type:EC2.VPC", "--property", ".EnableDnsSupport"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert "desired.row.017-004.value" in result and "desired.row.017-005.value" not in result
    for selector in ("type:AWS.EC2.VPC", "type:AWS::EC2::VPC"):
        assert cli_main([*args, selector, "--property", ".EnableDnsSupport"]) == 0
        assert json.loads(capsys.readouterr().out) == result
    assert cli_main([*args, "type:EC2.Subnet", "--identity-only"]) == 1
    assert "found 2" in capsys.readouterr().err
    assert cli_main([*args, "042", "--property", "VpcId", "--resolve-references"]) == 0
    producer = json.loads(capsys.readouterr().out)["targets"]["EC2_VPC_017"]
    assert producer["number"] == "017" and producer["model"] == "model/preview/team/vpc.properties"


def check_scoped_comparison(tmp_path, capsys):
    _, paths = parameter_fixture(tmp_path)
    base = tmp_path / "infra/cloudformation"
    template = base / "templates/team/fixture.yaml"
    template.parent.mkdir(parents=True)
    text = """Parameters:
  Network:
    Type: String
Resources:
  Vpc:
    Type: AWS::EC2::VPC
    Properties:
      CidrBlock: !Ref Network
      EnableDnsSupport: true
"""
    template.write_text(text)
    for env, path in paths.items():
        values = dict(load_model(path).authoritative)
        values["desired.resource.017.cfn-logicalId"] = "fixture-Vpc"
        write_model(path, values)
        params = base / "parameters" / env / "team/fixture.json"
        params.parent.mkdir(parents=True)
        params.write_text(json.dumps([{"ParameterKey": "Network", "ParameterValue": env}]))
    args = ["resource", str(paths["preview"]), "cfn:Vpc", "--property", "CidrBlock",
            "--property", "EnableDnsSupport", "--compare"]
    assert cli_main([*args, "../prod"]) == 1
    assert not capsys.readouterr().out
    assert cli_main([*args, "prod"]) == 0, capsys.readouterr().err
    result = json.loads(capsys.readouterr().out)
    for env, entry in result["environments"].items():
        assert entry["fields"]["EC2.VPC.CidrBlock"]["iac"]["value"] == env
        assert entry["fields"]["EC2.VPC.EnableDnsSupport"]["iac"]["value"] is True
    assert len(result["consumers"]["infra/cloudformation/templates/team/fixture.yaml"]) == 2
    template.write_text(text.replace("Type: String", "Type: String\n    NoEcho: true"))
    assert cli_main([*args, "prod"]) == 1
    assert "protected" in capsys.readouterr().err


def check_cli_entrypoints(capsys):
    with pytest.raises(SystemExit) as result:
        cli_main(["--help"])
    TestCase().assertEqual(result.value.code, 0)
    TestCase().assertIn("usage:", capsys.readouterr().out)


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["--environment", "dev"],
        ["--service", "vpc"],
        ["--environment", "dev", "--service", "vpc"],
    ],
)
def check_import_cli_preflight(arguments, capsys):
    with pytest.raises(SystemExit) as result:
        cli_main(["import", *arguments])
    TestCase().assertEqual(result.value.code, 2)
    TestCase().assertTrue(capsys.readouterr().err)


def check_journal_precedes_publication(tmp_path: Path) -> None:
    destination = tmp_path / "model.properties"
    destination.write_bytes(b"old\r\n")
    record = {
        "root": str(tmp_path.resolve()),
        "originals": {"model.properties": "b2xkDQo="},
    }
    calls = Mock()
    with sources.publication_lock(tmp_path) as journal:
        with (
            patch.object(
                sources, "atomic_replace_file", wraps=sources.atomic_replace_file
            ) as save,
            patch.object(
                sources.sync_files, "save_files", wraps=sources.sync_files.save_files
            ) as publish,
        ):
            calls.attach_mock(save, "journal")
            calls.attach_mock(publish, "model")
            sources._publish_transaction(tmp_path, {destination: "new\n"}, (), journal)
        save.assert_called_once_with(
            journal, sources.json_text(record), fsync=True, mode=0o666
        )
        assert [call[0] for call in calls.mock_calls] == ["journal", "model"]
        assert not journal.exists()

    with sources.publication_lock(tmp_path) as journal:
        with (
            patch.object(
                sources, "atomic_replace_file", side_effect=OSError("journal save")
            ),
            patch.object(sources.sync_files, "save_files") as publish,
            pytest.raises(OSError, match="journal save"),
        ):
            sources._publish_transaction(
                tmp_path, {destination: "unpublished"}, (), journal
            )
        publish.assert_not_called()
        assert not journal.exists()


def _partial_publication(output):
    path, text = next(iter(output.items()))
    path.write_text(text, encoding="utf-8")
    raise OSError("partial publication failure")


@pytest.mark.parametrize("failure", ["start", "model", "finish"])
def check_import_transaction_rolls_back_sources_and_views(tmp_path, failure):
    check = TestCase()
    root = tmp_path / "repository"
    source = root / "model/dev/team/logs.properties"
    view = root / "docs/designs/dev/team/logs.md"
    for path in (source, view):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"old bytes\r\n")
    owner = {
        "task": "tasks/import.md",
        "workflow": "import",
        "scope": ["dev", "team", "logs"],
    }
    with sources.publication_lock(root) as journal:
        with (
            patch.object(
                sources.sync_files,
                "save_files",
                side_effect=_partial_publication
                if failure == "model"
                else sources.sync_files.save_files,
            ),
            pytest.raises(OSError, match="failure"),
        ):
            sources._publish_transaction(
                root,
                {source: "new source", view: "new view"},
                (),
                journal,
                start=Mock(side_effect=OSError("start failure"))
                if failure == "start"
                else None,
                finish=Mock(side_effect=OSError("finish failure"))
                if failure == "finish"
                else None,
                import_owner=owner,
            )
        check.assertFalse(journal.exists())
    check.assertEqual(source.read_bytes(), b"old bytes\r\n")
    check.assertEqual(view.read_bytes(), b"old bytes\r\n")


def check_loader_rejects_corrupt_and_unreadable_sources(tmp_path):
    scope, _ = format_fixture(tmp_path)
    path = scope.path
    for text, phrase in [
        ("# model-format: 99\n", "unsupported Model format"),
        ("# model-format: 2\ndesired.extra=unknown\n", "invalid Model key"),
        (
            "# model-format: 2\ndesired.note.a.text=one\ndesired.note.a.text=two\n",
            "duplicate",
        ),
    ]:
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match=phrase):
            sources.load_model(path)
    with patch.object(Path, "read_bytes", side_effect=PermissionError("denied")):
        with pytest.raises(PermissionError, match="denied"):
            sources.load_model(path)


@pytest.mark.parametrize(
    "anchor", ['bad"anchor', "bad<anchor", "bad/anchor", "", "s3-../unsafe"]
)
def check_saved_anchor_inputs(tmp_path, anchor):
    scope, values = format_fixture(tmp_path)
    values["desired.resource.007.anchor"] = anchor
    scope.path.write_text(serialize(values), encoding="utf-8")
    with pytest.raises(ValueError, match="anchor"):
        bound_resource_anchors(scope.path)


def _callback_check_resource_reading_invoke(path, command, selector):
    stdout, stderr = io.StringIO(), io.StringIO()
    with (
        patch.object(sources, "_read_model", wraps=sources._read_model) as body,
        redirect_stdout(stdout),
        redirect_stderr(stderr),
    ):
        code = cli_main([command, str(path), selector])
    return (code, stdout.getvalue(), stderr.getvalue()), body.call_count


def _callback_resource_inputs_cli(source, /, command, selector, *extra):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = cli_main([command, str(source), selector, *extra])
        except SystemExit as error:
            code = error.code
    return subprocess.CompletedProcess([], code, stdout.getvalue(), stderr.getvalue())


def check_resource_reading_inputs(tmp_path):
    root = tmp_path
    (root / "project.json").write_text(
        json.dumps(
            {
                "targets": [
                    {
                        "environment": "dev",
                        "awsAccountId": "123456789012",
                        "awsRegion": "ap-northeast-1",
                        "iacEngine": "cloudformation",
                    }
                ]
            }
        )
    )
    source, values = resource_reading_fixture(root)
    cli = _bind_framework_callback(_callback_resource_inputs_cli, source)

    invoke = _callback_check_resource_reading_invoke

    write_model(source, values)
    authority = dict(load_model(source).authoritative)
    prefixes = ("desired.service.", "display.service.", "desired.note.") + tuple(
        prefix
        for identity in ("001", "002", "003")
        for prefix in (
            f"desired.resource.{identity}.",
            f"display.resource.{identity}.",
            f"desired.row.{identity}-",
            f"observed.row.{identity}-",
        )
    )
    expected = {
        key: value for key, value in authority.items() if key.startswith(prefixes)
    }
    # Exercise both a single source and Resource-aligned parts with identical values.
    for limit in (600, 100):
        old = set(model_parts(source))
        output = split(source, authority, limit=limit)
        sync_files.save_files(output)
        for obsolete in old - output.keys():
            obsolete.unlink()
        loaded = load_model(source)
        snapshot = {path: path.read_bytes() for path in loaded.files}
        assert len(loaded.parts) == 1 if limit == 600 else len(loaded.parts) > 1
        for command, selector in (
            ("find", "KMS_Key_060"),
            ("find", "見つからない"),
            ("resource", "001"),
            ("trace", "desired.row.001-001.value"),
            ("trace", "observed.row.001-002.value"),
            ("trace", "observed.row.001-002.property"),
        ):
            result, count = invoke(source, command, selector)
            assert result[0] == 0 and not result[2], result
            assert count == 2, (command, count)
            answer = json.loads(result[1])
            if command == "trace":
                assert answer == model_files.trace_model(source, selector)
                if selector.endswith(".property") and selector.startswith("observed."):
                    assert answer["derivedFrom"] == selector.replace(
                        "observed.", "desired."
                    )
            else:
                selected = (
                    model_files.read_resource(source, selector)
                    if command == "resource"
                    else model_files.find_model(source, selector)
                )
                assert answer == {
                    key: [str(origin[0]), *origin[1:]]
                    for key, origin in selected.items()
                }
        for selector in ("001", "KMS_Key_001", "KMS_Alias_002", "003"):
            result = cli("resource", selector)
            assert result.returncode == 0, result.stderr
            extracted = json.loads(result.stdout)
            assert {key: origin[2] for key, origin in extracted.items()} == expected
            assert len(extracted) < len(authority) // 5
            for key, (filename, number, value) in extracted.items():
                file = Path(filename)
                assert file.is_absolute() and file in loaded.parts and number > 0
                assert (
                    file.read_text(encoding="utf-8").splitlines()[number - 1]
                    == key + "=" + value
                )
            assert "desired.resource.004." not in result.stdout
            assert (
                '"$modelRef"'
                in json.loads(result.stdout)["desired.row.001-003.document"][2]
            )
        # Short names expand only the selected rows, including exact value source lines.
        first = json.loads(cli("find", "Description", "--property", "--limit", "1").stdout)
        assert first["total"] == 60
        hit = first["matches"]
        assert hit["desired.row.001-001.value"] == extracted["desired.row.001-001.value"]
        assert hit["desired.resource.001.logicalId"][2] == "KMS_Key_001"
        assert not any(".002" in key for key in hit)
        assert json.loads(cli("find", "KMS.Alias.Description", "--property").stdout)["total"] == 2
        assert json.loads(cli("find", "Descrip", "--property").stdout)["total"] == 0
        identity = json.loads(cli("resource", "KMS_Key_001", "--identity-only").stdout)
        assert identity and all(key.startswith("desired.resource.001.") for key in identity)
        assert cli("resource", "001", "--identity-only", "--property", "KMS.Key.KeyId").returncode == 2
        # Pages preserve full search order across parts and always disclose the total.
        all_hits = json.loads(cli("find", "Description").stdout)
        assert len(all_hits) > 2
        for offset in (0, 2, len(all_hits)):
            page = cli("find", "Description", "--limit", "2", "--offset", str(offset))
            assert json.loads(page.stdout) == {
                "total": len(all_hits), "offset": offset,
                "matches": dict(list(all_hits.items())[offset:offset + 2]),
            }
        for option in (("--limit", "0"), ("--offset", "1"), ("--limit", "2", "--offset", "-1")):
            invalid = cli("find", "Description", *option)
            assert invalid.returncode == 1 and not invalid.stdout
        # A short field resolves to the exact canonical records, preserving their source.
        short = cli("resource", "001", "--property", "Description")
        formal = cli("resource", "001", "--property", "KMS.Key.Description")
        assert short.returncode == formal.returncode == 0
        assert json.loads(short.stdout) == json.loads(formal.stdout)
        # A projection retains source evidence and observations, excluding sibling aliases.
        compact = cli("resource", "KMS_Key_001", "--property", "KMS.Key.KeyId",
                      "--property", "KMS.Key.Description")
        assert compact.returncode == 0, compact.stderr
        assert json.loads(compact.stdout) == {
            key: origin for key, origin in extracted.items()
            if key.startswith(("desired.resource.001.", "desired.row.001-001.",
                               "desired.row.001-002.", "observed.row.001-002."))
        }
        missing = cli("resource", "001", "002", "--property", "KMS.Key.Description")
        assert missing.returncode == 1 and not missing.stdout and "002" in missing.stderr
        result = cli("resource", "KMS_Key_060")
        assert (
            result.returncode == 0
            and json.loads(result.stdout)["desired.row.060-001.value"][2] == "設定60=値"
        )
        assert (
            "desired.resource.006." not in result.stdout
            and "desired.resource.001." not in result.stdout
        )
        expected_union = {
            **model_files.read_resource(source, "001"),
            **model_files.read_resource(source, "060"),
        }
        with patch.object(
            model_files, "load_model", wraps=model_files.load_model
        ) as load:
            result = cli("resource", "001", "060", "KMS_Key_001")
            assert load.call_count == 1
        assert result.returncode == 0 and not result.stderr
        assert json.loads(result.stdout) == {
            key: [str(origin[0]), *origin[1:]] for key, origin in expected_union.items()
        }
        result = cli("resource", "001", "999")
        assert result.returncode == 1 and not result.stdout and "999" in result.stderr
        for selector in ("", "Resource", "kms-resource-001", "999", "KMS_Key_061"):
            result = cli("resource", selector)
            assert result.returncode == 1 and not result.stdout
        assert cli("resource", "001", "--split").returncode == 2
        assert all(path.read_bytes() == raw for path, raw in snapshot.items())

    for command, selector in (
        ("find", "KMS_Key_001"),
        ("resource", "001"),
        ("trace", "desired.row.001-001.value"),
    ):
        for invalid_path in (
            root / "invalid.properties",
            source.with_name("missing.properties"),
        ):
            result, count = invoke(invalid_path, command, selector)
            assert (
                result[0] == 1
                and not result[1]
                and json.loads(result[2])["status"] == "failed"
            )
        with restrict(("stg", "123456789012", "kms")):
            result, count = invoke(source, command, selector)
            assert result[0] == 1 and "outside selected" in result[2] and count == 0
        first = load_model(source).parts[0]
        for file, bad in (
            (source, "# model-format: 99\n"),
            (first, "# model-format: 2\ninvalid\n"),
            (root / "project.json", "{"),
        ):
            saved = file.read_bytes()
            try:
                file.write_text(bad, encoding="utf-8")
                result, count = invoke(source, command, selector)
                assert (
                    result[0] == 1
                    and not result[1]
                    and json.loads(result[2])["status"] == "failed"
                )
            finally:
                file.write_bytes(saved)
        result, count = invoke(source, command, "missing-key-or-resource")
        assert result[0] == (0 if command == "find" else 1) and count == 2
        if command == "find":
            assert json.loads(result[1]) == {}
        else:
            assert not result[1]

    text = serialize(authority)
    for invalid in (
        text.replace(
            "desired.resource.002.logicalId=KMS_Alias_002",
            "desired.resource.002.logicalId=KMS_Key_001",
        ),
        text.replace(
            '"logicalId": "KMS_Key_001"',
            '"logicalId": "KMS_Key_999"',
        ),
        text.replace(
            '"attribute": "KeyId"',
            '"attribute": "MissingAttribute"',
        ),
        text.replace("desired.resource.002.parentProperty=KMS.Alias.TargetKeyId\n", ""),
        text.replace(
            '"logicalId": "KMS_Key_001"',
            '"logicalId": "KMS_Alias_002"',
        ),
    ):
        try:
            resource_keys(invalid, "KMS_Key_001", scope=load_model(source).scope)
        except ValueError:
            pass
        else:
            raise AssertionError(
                "ambiguous selector or invalid grouped parent accepted"
            )

    producer = source.with_name("iam.properties")
    write_model(
        producer,
        {
            "desired.resource.001.resourceType": "IAM.Role",
            "desired.service.identity.lastAllocated": '{"IAM.Role":1}',
            "desired.resource.001.logicalId": "IAM_Role_001",
            "desired.resource.001.anchor": "resource-IAM_Role_001",
            "desired.resource.001.resourceMode": "CREATE",
            "desired.row.001-001.property": "IAM.Role.RoleName",
            "desired.row.001-001.value": "`shared-role`",
            "desired.row.001-001.comment": "Role name",
        },
    )
    with input_context(read_only=True):
        memo = memo_table()
        with patch.object(sources, "_read_model", wraps=sources._read_model) as body:
            original = load_model(source)
            for _ in range(3):
                model_files.find_model(source, "KMS_Key_001")
                model_files.read_resource(source, "001")
                model_files.trace_model(source, "desired.row.001-001.value")
                assert load_model(source) is original
            # Typed reference lookup indexes both service Models once in this target.
            assert body.call_count == 2 and memo_table() is memo, body.call_args_list
        with restrict(("dev", "123456789012", "kms")):
            with reference_reader(producer):
                load_model(producer)
            try:
                load_model(producer)
            except ValueError as error:
                assert "outside selected" in str(error)
            else:
                raise AssertionError(
                    "cached producer bypassed current IMPORT permission"
                )
    assert memo_table() is None

    first = load_model(source).parts[0]
    for file, bad in (
        (source, "# model-format: 99\n"),
        (first, first.read_text() + "invalid\n"),
        (root / "project.json", "{"),
    ):
        saved = file.read_bytes()
        try:
            file.write_text(bad, encoding="utf-8")
            result, _ = invoke(source, "resource", "001")
            assert result[0] == 1 and not result[1]
        finally:
            file.write_bytes(saved)
        assert invoke(source, "resource", "001")[0][0] == 0

    with patch.object(sources, "_read_model", side_effect=RuntimeError("injected")):
        try:
            invoke(source, "find", "KMS_Key_001")
        except RuntimeError as error:
            assert str(error) == "injected"
        else:
            raise AssertionError("unexpected exception swallowed")
    assert memo_table() is None
    try:
        with redirect_stderr(io.StringIO()):
            cli_main([])
    except SystemExit as error:
        assert error.code == 2
    else:
        raise AssertionError("argparse error accepted")
    assert memo_table() is None


def check_part_boundaries(tmp_path):
    root = tmp_path
    scope, _ = format_fixture(root)
    source = scope.path.with_name("config.properties")
    # The header counts toward the approximate 600-line initial packing target.
    for count in (0, 600, 601, 1700):
        values = {
            f"desired.note.{number:04d}.text": f"日本語の説明{number}"
            for number in range(count)
        }
        old = set(model_parts(source)) if source.exists() else set()
        output = split(source, values)
        sync_files.save_files(output)
        for path in old - output.keys():
            path.unlink()
        assembled = {
            key: value
            for part in model_parts(source)
            for key, value in properties(part.read_text()).items()
        }
        assert list(assembled.items()) == list(values.items())
        assert all(
            content.startswith(FORMAT + "\n") and len(content.splitlines()) <= 600
            for content in output.values()
        )
        assert len(output) == (1 if count < 600 else 1 + (count + 598) // 599)
    for part in model_parts(source):
        part.unlink()
    source.unlink()


def check_discovery_alias_and_account():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        first, _ = format_fixture(root)
        assert [scope.target for scope in list_models(root)] == ["one"]
        second, _ = format_fixture(root, target="two")
        third, _ = format_fixture(root, target="222222222222")
        assert {scope.target for scope in list_models(root)} == {
            "one",
            "two",
            "222222222222",
        }
        assert {scope.environment for scope in list_models(root)} == {
            "qa-custom",
            "qa-custom-single",
        }
        assert load_model(first).scope.path != load_model(second).scope.path
        assert all("999999999999" not in str(scope.path) for scope in list_models(root))
        assert load_model(third).scope.target == "222222222222"
        for scope in (first, second, third):
            scope.path.unlink()
        assert list_models(root) == []
    for environment in ("templates", "parameters"):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scope, values = format_fixture(
                root, environment=environment, service="network.v1"
            )
            part = scope.path.with_suffix("") / "part-001.properties"
            part.parent.mkdir()
            part.write_text(serialize(values), encoding="utf-8")
            scope.path.write_text(
                FORMAT + "\n" + INDEX + "\n# part: network.v1/part-001.properties\n",
                encoding="utf-8",
            )
            assert source_scope(root, part) == scope
            assert load_model(scope).authoritative == values
            assert [item.environment for item in list_models(root)] == [environment]
            project = root / "project.json"
            retained = root / "project-original.json"
            project.rename(retained)
            project.symlink_to(retained)
            with patch.object(
                Path, "read_bytes", side_effect=AssertionError("symlink input was read")
            ):
                with pytest.raises(ValueError, match="unsafe"):
                    load_model(scope)


def check_parts_and_large_resource():
    assert owner("desired.service.network.serviceId", {}) == owner(
        "display.service.title", {}
    )
    assert owner("desired.deployment.templateBucket", {}) == owner(
        "desired.deployment.templateKeyPrefix", {}
    )
    with tempfile.TemporaryDirectory() as directory:
        scope, values = format_fixture(Path(directory))
        for index in range(3, 220):
            values.update(
                {
                    f"desired.row.007-{index:03d}.{field}": value
                    for field, value in (
                        ("property", "EC2.VPC.Name"),
                        ("value", "example"),
                        ("comment", "合成行"),
                    )
                }
            )
        values.update(
            {
                "desired.resource.008.resourceType": "EC2.VPC",
                "desired.resource.008.logicalId": "EC2_VPC_002",
                "desired.resource.008.anchor": "resource-EC2_VPC_002",
                "desired.service.identity.lastAllocated": '{"EC2.VPC":2}',
            }
        )
        output = split(scope.path, values)
        assert output[scope.path].splitlines()[1] == INDEX
        assert (
            len(
                next(
                    text for path, text in output.items() if path != scope.path
                ).splitlines()
            )
            > 600
        )
        for path, text in output.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        assert load_model(scope).authoritative == values
        part = scope.path.with_suffix("") / "part-002.properties"
        renamed = part.with_name("part-003.properties")
        part.rename(renamed)
        scope.path.write_text(
            output[scope.path].replace("part-002", "part-003"), encoding="utf-8"
        )
        assert load_model(scope).authoritative == values


def check_interrupted_journal_restores_before_next_publication(tmp_path):
    check = TestCase()
    original, created = tmp_path / "model.properties", tmp_path / "view.json"
    original.write_bytes(b"original\r\n")
    with sources.publication_lock(tmp_path) as journal:
        with (
            patch.object(
                sources.sync_files, "save_files", side_effect=KeyboardInterrupt
            ),
            pytest.raises(KeyboardInterrupt),
        ):
            sources._publish_transaction(
                tmp_path, {original: "changed", created: "{}"}, (), journal
            )
        check.assertTrue(journal.is_file())
        original.write_bytes(b"partial child bytes")
        created.write_bytes(b"partial")
    with sources.publication_lock(tmp_path) as journal:
        check.assertEqual(original.read_bytes(), b"original\r\n")
        check.assertFalse(created.exists())
        check.assertFalse(journal.exists())


if __name__ == "__main__":
    raise SystemExit(run(__file__))
