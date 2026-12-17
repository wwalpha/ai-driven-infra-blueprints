#!/usr/bin/env python3
"""Offline integration through the official IT runner."""

import sys
import tempfile
from functools import partial as _bind_framework_callback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import socket
import subprocess
from unittest.mock import patch as mock_patch

import model.importing.repository as _imports_model_importing_repository
import model.sources as model_sources
import pytest
import support.import_model_fixtures as _imports_support_import_model_fixtures
import sync_files
import validation.change as change_validation
from model.adapters import task as task_adapter
from model.adapters.task import edit_write_context, source_write_context
from model.cli import main
from model.format import owner, parse, patch, serialize, split
from model.operations import delete_resources, verify_model_operation
from model.sources import load_model, raw_model
from support.import_model_fixtures import (
    TARGET,
    batch_operation_fixture,
    operation_contract,
    operation_fixture,
    reference_fields,
    resource_values,
    service_values,
)
from support.import_repository_fixtures import fixture, repositories, start
from support.model_sources import write_model
from support.resource_delete_fixtures import contract as delete_contract
from task_contract_core import model_operation, status

from model import prepare_edit, publish_edit

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


def _offline_no_subprocess(*args, **kwargs):
    raise AssertionError("Model value/save IT must not start subprocesses")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("BLUEPRINT_TASK_FILE", raising=False)
    monkeypatch.setattr(
        socket.socket,
        "connect",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("live network forbidden")),
    )
    no_subprocess = _offline_no_subprocess
    monkeypatch.setattr(subprocess, "Popen", no_subprocess)
    with repositories(monkeypatch):
        yield
    assert "support.worktree_task_fixtures" not in sys.modules


def source_files(root):
    return {
        p.relative_to(root): p.read_bytes()
        for p in (root / "model").rglob("*")
        if p.is_file()
    }


def _callback_check_model_only_publication_save(
    context, failure, output, path, snapshot, /
):
    plan = prepare_edit(snapshot, output, context)
    return publish_edit(plan, context)


@pytest.mark.parametrize(
    "failure",
    [
        "none",
        "ordinary",
        "ordinary-delete",
        "canonical-delete",
    ],
)
def check_model_only_publication(tmp_path, monkeypatch, failure):
    operation_candidate = _imports_support_import_model_fixtures.operation_candidate
    operation_contract = _imports_support_import_model_fixtures.operation_contract
    operation_fixture = _imports_support_import_model_fixtures.operation_fixture

    action = (
        "model-delete"
        if failure in {"ordinary-delete", "canonical-delete"}
        else "import-merge"
    )
    with fixture() as root:
        operation_fixture(root)
        sources = operation_candidate(root, tmp_path / "edited", action)
        candidate = {name: (tmp_path / "edited" / name).read_text() for name in sources}
        target, state = start(root)
        name = state["task_file"]
        contract = operation_contract(destination="stg/cde/vpc/001")
        if failure == "canonical-delete":
            contract = operation_contract(action)
        if failure in {"ordinary", "ordinary-delete"}:
            contract = (
                "## Task contract\n- Task type: `design`\n- Task status: `running`\n"
            )
        contract += "\n## Required changes\n- [R1] Synthetic source candidate\n## Acceptance checks\n- [R1] `exists:project.json`\n"
        for heading in ("Modified files", "Allowed paths"):
            contract += (
                "\n## "
                + heading
                + "\n"
                + "".join("- `" + item + "`\n" for item in sorted(sources | {name}))
            )
        contract += "\n## Validation scope\n- `dev/cde/vpc`\n- `stg/cde/vpc`\n"
        (target / name).write_text(contract)
        before = source_files(target)
        path = target / "model/stg/cde/vpc.properties"
        authority = (
            edit_write_context(target, {("stg", TARGET, "vpc")}, name)
            if failure in {"ordinary", "ordinary-delete"}
            else source_write_context(target, name)
        )
        with authority as context:
            snapshot = load_model(path, context.snapshot)
            output = {target / relative: text for relative, text in candidate.items()}
            save = _bind_framework_callback(
                _callback_check_model_only_publication_save,
                context,
                failure,
                output,
                path,
                snapshot,
            )
            assert set(save()) == set(output)
            expected_id = "vpc-source"
            if action == "model-delete":
                expected_id = "vpc-stg"
            assert (
                load_model(path).authoritative["observed.row.001-001.value"]
                == expected_id
            )
            if failure in {"none", "canonical-delete"}:
                verify_model_operation(root, target, model_operation(contract), sources)
            assert status((target / name).read_text()) == "running"
        assert source_files(root) == before


def check_intermediate_model_sources(monkeypatch):
    with fixture() as root:
        operation_fixture(root)
        relative = "model/stg/cde/vpc.properties"
        target, state = start(root)
        name = state["task_file"]
        text = operation_contract() + "\n## Validation scope\n- `stg/cde/vpc`\n"
        for heading in ("Modified files", "Allowed paths"):
            text += "\n## " + heading + "\n- `" + name + "`\n- `" + relative + "`\n"
        (target / name).write_text(text)
        path = target / relative
        values = dict(load_model(path).authoritative)
        values["desired.row.001-002.comment"] = "中間保存は最終設計検証を実行しない"
        intermediate = serialize(values)
        with source_write_context(target, name) as context:
            publish_edit(
                prepare_edit(
                    load_model(path, context.snapshot), {path: intermediate}, context
                ),
                context,
            )
        assert path.read_text() == intermediate


def check_batch_leaf_saves(monkeypatch):
    with fixture() as root, tempfile.TemporaryDirectory() as temporary:
        candidate = Path(temporary) / "candidate"
        contract, sources = batch_operation_fixture(root, candidate)
        target, state = start(root)
        name = state["task_file"]
        for heading in ("Modified files", "Allowed paths"):
            contract += (
                "\n## "
                + heading
                + "\n"
                + "".join("- `" + item + "`\n" for item in sorted(sources | {name}))
            )
        contract += "\n## Validation scope\n- `dev/cde/vpc`\n- `stg/cde/vpc`\n"
        (target / name).write_text(contract)
        path = target / "model/stg/cde/vpc.properties"
        before = dict(load_model(path).authoritative)
        final = parse((candidate / "model/stg/cde/vpc.properties").read_text()).values
        operation = model_operation(contract)
        deleted = {pair.source.rsplit("/", 1)[1] for pair in operation.pairs}
        transferred = dict(final)
        transferred.update(
            {
                key: value
                for key, value in before.items()
                if owner(key, before) in {("resource", rid) for rid in deleted}
            }
        )
        # Keep original Resource/Row order while retaining the pending source deletions.
        transferred = {key: transferred[key] for key in before if key in transferred}
        with source_write_context(target, name) as context:
            publish_edit(
                prepare_edit(
                    load_model(path, context.snapshot),
                    {path: serialize(transferred)},
                    context,
                ),
                context,
            )
        for rid in deleted:
            assert (
                f"desired.resource.{rid}.resourceType" in load_model(path).authoritative
            )
        with source_write_context(target, name) as context:
            assert (
                publish_edit(
                    prepare_edit(load_model(path, context.snapshot), {}, context),
                    context,
                )
                == ()
            )
        with source_write_context(target, name) as context:
            publish_edit(
                prepare_edit(
                    load_model(path, context.snapshot),
                    {path: serialize(final)},
                    context,
                ),
                context,
            )
        for rid in deleted:
            assert (
                f"desired.resource.{rid}.resourceType"
                not in load_model(path).authoritative
            )
        verify_model_operation(root, target, operation, sources)
        working_revision = _imports_model_importing_repository.working_revision
        assert working_revision(root) == state["start"]


def delete_batch_fixture(root):
    operation_fixture(root)
    a = root / "model/stg/cde/service-a.properties"
    b = a.with_name("service-b.properties")
    bucket = "S3.Bucket"
    queue = "SQS.Queue"
    name = "same-name-stg"
    a_values = service_values("service-a", [bucket])
    for rid, mode, value in (
        ("001", "CREATE", name),
        ("003", "IMPORT", name),
        ("004", "CREATE", "extra"),
    ):
        a_values.update(
            resource_values(rid, bucket, "bucket-" + rid, mode, [("BucketName", value)])
        )
    a_values.pop("desired.resource.004.resourceMode")
    a_values.update(
        reference_fields(
            "peer",
            "desired.row.001-001.value",
            name,
            "stg/cde/service-b/002",
            kind=queue,
            prop="SQS.Queue.QueueName",
        )
    )
    write_model(a, a_values)

    b_values = service_values("service-b", [queue])
    for rid in ("002", "004"):
        b_values.update(
            resource_values(rid, queue, "queue-" + rid, "IMPORT", [("QueueName", name)])
        )
        b_values.update(
            reference_fields(
                "origin-" + rid,
                "desired.row." + rid + "-001.value",
                name,
                "stg/cde/service-a/001",
                kind=bucket,
                prop="S3.Bucket.BucketName",
            )
        )
    b_values["observed.row.004-001.value"] = name
    write_model(b, b_values)
    return a.relative_to(root), b.relative_to(root)


def _callback_delete_batch_rollback(save_files, /, writes):
    first = next(iter(writes))
    save_files({first: writes[first]})
    raise OSError("injected failure after first service write")


def external_delete_batch(directory, root, selection, *, repair=None):
    for relative, ids in selection.items():
        path = root / relative
        before = raw_model(path)
        edits = delete_resources(before, ids) if ids else {}
        if relative == repair:
            edits[path] = patch(
                parse(edits.get(path, before.files[path])),
                {
                    "desired.reference.origin-004.producerLogicalId": "S3_Bucket_003",
                },
            )
        for source, original in before.files.items():
            output = directory / source.relative_to(root)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(edits.get(source, original).encode("utf-8"))


def edit_batch(root, candidate, name, *relative):
    return main(
        [
            "edit",
            *(str(root / path) for path in relative),
            "--candidate",
            str(candidate),
            "--task-file",
            name,
        ]
    )


@pytest.mark.parametrize("case", ["unchanged", "modify", "delete", "foreign"])
def check_split_model_candidate_requires_registration_only_for_changes(
    tmp_path, capsys, case
):
    with fixture() as root:
        operation_fixture(root)
        relative = Path("model/stg/cde/vpc.properties")
        entry = root / relative
        sources = split(entry, load_model(entry).authoritative, limit=20)
        sync_files.save_files(sources)
        snapshot = raw_model(entry)
        key = "desired.row.001-002.comment"
        changed = next(
            path
            for path, doc in snapshot.documents.items()
            if "desired.row.001-002.value" in doc.values
        )
        other_part = next(path for path in sources if path not in {entry, changed})

        target, state = start(root)
        name = state["task_file"]
        registered = [changed.relative_to(root).as_posix(), name]
        if case == "delete":
            registered.append(relative.as_posix())
        paths = "".join(f"- `{path}`\n" for path in registered)
        (target / name).write_text(
            "## Task contract\n- Task type: `design`\n- Task status: `running`\n"
            "## Required changes\n- [R1] Edit one split Model part\n"
            "## Acceptance checks\n- [R1] `exists:project.json`\n"
            "## Validation scope\n- `stg/cde/vpc`\n"
            f"## Modified files\n{paths}## Allowed paths\n{paths}",
            encoding="utf-8",
        )
        before = source_files(target)
        proposal = dict(snapshot.files)
        proposal[changed] = patch(snapshot.documents[changed], {key: "更新"})
        if case == "modify":
            proposal[other_part] += "# unregistered change\n"
        if case == "delete":
            del proposal[other_part]
            part = other_part.relative_to(entry.parent).as_posix()
            proposal[entry] = proposal[entry].replace(f"# part: {part}\n", "")
        if case == "foreign":
            foreign = target / "model/dev/cde/vpc.properties"
            output = {
                target / path.relative_to(root): text for path, text in proposal.items()
            }
            output[foreign] = foreign.read_bytes().decode("utf-8")
            with (
                edit_write_context(target, {("stg", TARGET, "vpc")}, name) as context,
                pytest.raises(
                    ValueError, match="unregistered Model candidate path"
                ) as error,
            ):
                prepare_edit(target / relative, output, context)
            assert str(error.value).endswith(str(foreign))
            assert source_files(target) == before
            return

        candidate = tmp_path / "split-proposal"
        sync_files.save_files(
            {candidate / path.relative_to(root): text for path, text in proposal.items()}
        )
        if case == "unchanged":
            assert edit_batch(target, candidate, name, relative) == 0
            before[changed.relative_to(root)] = proposal[changed].encode("utf-8")
        else:
            assert edit_batch(target, candidate, name, relative) == 1
            diagnostic = capsys.readouterr().err
            assert "unregistered Model candidate path" in diagnostic
            assert other_part.name in diagnostic
        assert source_files(target) == before


@pytest.mark.parametrize(
    "case", ["all", "partial-rollback", "resource", "scope", "paths", "allowed"]
)
def check_model_delete_batch_publication(tmp_path, capsys, case):
    with fixture() as root:
        a, b = delete_batch_fixture(root)
        target, state = start(root)
        name = state["task_file"]
        operation_text = delete_contract(
            ["stg/cde/service-a/001", "stg/cde/service-a/004", "stg/cde/service-b/002"],
            references=[
                {
                    "consumer": "stg/cde/service-b/004",
                    "source": "stg/cde/service-a/001",
                    "destination": "stg/cde/service-a/003",
                    "field": "value",
                    "property": "SQS.Queue.QueueName",
                }
            ],
        )
        contract = operation_text + (
            "## Required changes\n- [R1] Synthetic batch candidate\n"
            "## Acceptance checks\n- [R1] `exists:project.json`\n"
            "## Validation scope\n- `stg/cde/service-a`\n- `stg/cde/service-b`\n"
        )
        for heading in ("Modified files", "Allowed paths"):
            paths = [name, a, b]
            if case == "paths" or (case == "allowed" and heading == "Allowed paths"):
                paths = [name, a]
            contract += (
                "## " + heading + "\n" + "".join(f"- `{path}`\n" for path in paths)
            )
        (target / name).write_text(contract)
        initial = source_files(target)
        operation = model_operation(contract)
        if case == "partial-rollback":
            partial = tmp_path / "partial"
            external_delete_batch(partial, target, {a: ("004",)})
            assert edit_batch(target, partial, name, a) == 0
            assert (target / b).read_bytes() == initial[b]
            with pytest.raises(ValueError, match="exactly the declared"):
                verify_model_operation(root, target, operation, {str(a), str(b)})
        saved = source_files(target)
        candidate = tmp_path / "candidate"
        ids = ("001",) if case == "partial-rollback" else ("001", "004")
        if case == "resource":
            ids += ("003",)
        baseline = root if case == "allowed" else target
        external_delete_batch(candidate, baseline, {a: ids, b: ("002",)}, repair=b)
        if case in {"resource", "scope", "paths", "allowed"}:
            selected = (
                Path("model/dev/cde/service-b.properties") if case == "scope" else b
            )
            assert edit_batch(target, candidate, name, a, selected) == 1
            diagnostic = capsys.readouterr().err
            expected = {
                "resource": "undeclared Resource composition",
                "scope": "outside the authorized service set",
                "paths": "unregistered Model candidate path",
                "allowed": "Allowed paths",
            }
            assert expected[case] in diagnostic
            assert source_files(target) == initial
            return

        if case == "partial-rollback":
            failure = _bind_framework_callback(
                _callback_delete_batch_rollback, sync_files.save_files
            )
            with mock_patch.object(sync_files, "save_files", failure):
                assert edit_batch(target, candidate, name, a, b) == 1
            assert "after first service write" in capsys.readouterr().err
            assert source_files(target) == saved

        with (
            mock_patch.object(
                task_adapter, "source_write_context", wraps=source_write_context
            ) as contexts,
            mock_patch.object(
                change_validation,
                "validate_saves",
                wraps=change_validation.validate_saves,
            ) as validations,
            mock_patch.object(
                model_sources,
                "_publish_transaction",
                wraps=model_sources._publish_transaction,
            ) as transactions,
            mock_patch(
                "model.operations.verify_model_operation",
                side_effect=AssertionError("parent final validation during batch"),
            ),
        ):
            assert edit_batch(target, candidate, name, a, b) == 0
        assert (
            contexts.call_count,
            validations.call_count,
            transactions.call_count,
        ) == (1, 1, 1)
        assert status((target / name).read_text()) == "running"
        assert source_files(root) == initial
        assert (
            raw_model(target / b).authoritative["observed.row.004-001.value"]
            == "same-name-stg"
        )
        warnings = verify_model_operation(root, target, operation, {str(a), str(b)})
        assert any(
            warning.get("source") == "stg/cde/service-a/001"
            and warning.get("destination") == "stg/cde/service-a/003"
            for warning in warnings
        )
        assert all(warning["code"] == "reference.operation_impact" for warning in warnings)


if __name__ == "__main__":
    from support.pytest_cli import run

    raise SystemExit(run(__file__))
