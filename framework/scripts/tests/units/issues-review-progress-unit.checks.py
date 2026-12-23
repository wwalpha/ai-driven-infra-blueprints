#!/usr/bin/env python3
"""Review progress mechanics; naming/Human/diagnostic semantics stay in their own UTs."""

import ast
import io
import json
import os
import runpy
import subprocess
import sys
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from copy import deepcopy
from functools import partial
from pathlib import Path
from typing import Any
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest
from issues import cli as issues_cli
from issues import review_cli, review_progress
from issues.artifact import validate_artifact
from issues.materials import rule_section
from issues.reader import read_scan_artifact
from issues.records import identifier
from issues.review import naming_decision, review_names
from issues.review_progress import ReviewController, encoded
from support.issues_review_progress_fixtures import cli as process_cli
from support.issues_review_progress_fixtures import controller, finish, submission
from support.issues_scan_fixtures import (
    review_for,
    snapshot_artifact,
    stamp_naming_scan,
)
from support.pytest_cli import run
from utils.json_format import fingerprint

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


def invoke_cli(command, **kwargs):
    stdout, stderr = io.StringIO(), io.StringIO()
    main = review_cli.main if "review" in command else issues_cli.main
    with (
        patch.object(sys, "argv", command[2:]),
        patch.dict(os.environ, kwargs.get("env", os.environ)),
        redirect_stdout(stdout),
        redirect_stderr(stderr),
    ):
        code = main()
    return subprocess.CompletedProcess(
        command, code, stdout.getvalue(), stderr.getvalue()
    )


cli = partial(process_cli, runner=invoke_cli)


@contextmanager
def review_lock(active, path, *, read_only):
    TestCase().assertTrue(read_only)
    active.append(path)
    try:
        yield
    finally:
        active.pop()


def load_under_lock(active, load):
    TestCase().assertEqual(len(active), 1)
    return load()


def named_artifact(tmp_path, count=23):
    data = snapshot_artifact(tmp_path / "repository")
    data["naming"]["names"] = [
        dict(
            id=f"name-{i}",
            service="s3",
            resource=str(i),
            resourceType="S3.Bucket",
            property="S3.Bucket.BucketName",
            value="`bucket`",
            resourceMode="CREATE",
        )
        for i in range(count)
    ]
    stamp_naming_scan(data)
    return data


def check_controller_validates_naming_once(tmp_path):
    data = named_artifact(tmp_path, 100)
    for name in data["naming"]["names"]:
        name.update(
            resourceType="IAM.Role",
            property="RoleName",
            resourceMode="IMPORT",
            provider_checked=True,
            value_available=True,
            value="arbitrary",
        )
    stamp_naming_scan(data)
    assert all(
        name["decision"]["status"] == "AUTO_PASS" for name in data["naming"]["names"]
    )
    with (
        patch("issues.review.naming_decision", wraps=naming_decision) as decide,
        patch("issues.artifact.review_names", wraps=review_names) as review_names_call,
    ):
        review = controller(tmp_path, data)
        assert decide.call_count == 100
        assert review_names_call.call_count == 1
        assert not review._base["naming"]
        ReviewController(review.root, review.artifact_path, review.path)
        assert decide.call_count == 200
        assert review_names_call.call_count == 2
    data = named_artifact(tmp_path, 1)
    data["naming"]["names"][0]["decision"]["status"] = "AUTO_PASS"
    review.artifact_path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="incomplete Naming Scan"):
        ReviewController(review.root, review.artifact_path, review.path)


def check_controller_pending_naming_order(tmp_path):
    data = named_artifact(tmp_path, 3)
    names = data["naming"]["names"]
    for name in names:
        name.update(
            resourceType="IAM.Role",
            property="RoleName",
            resourceMode="IMPORT",
            provider_checked=True,
            value_available=True,
            value="arbitrary",
        )
    names[1]["provider_errors"] = ["synthetic provider constraint"]
    names[2]["provider_checked"] = False
    stamp_naming_scan(data)
    assert [name["decision"]["status"] for name in names] == [
        "AUTO_PASS",
        "VIOLATION_CANDIDATE",
        "REVIEW_REQUIRED",
    ]
    expected = [name["id"] for name in review_names(data)]
    assert (
        list(controller(tmp_path, data)._base["naming"])
        == expected
        == ["name-1", "name-2"]
    )


@pytest.mark.parametrize(
    "fault",
    [
        "all_missing",
        "partial_missing",
        "null",
        "wrong_type",
        "suffix",
        "target",
        "target_type",
        "item_context",
        "context_id",
        "context_missing",
        "naming_missing",
        "duplicate",
    ],
)
def check_incomplete_naming_scan_rejected(tmp_path, fault):
    data = named_artifact(tmp_path, 2)
    names = data["naming"]["names"]
    if fault == "all_missing":
        for name in names:
            del name["decision"]
    elif fault == "partial_missing":
        del names[0]["decision"]
    elif fault == "null":
        names[0]["decision"] = None
    elif fault == "wrong_type":
        names[0]["decision"] = "AUTO_PASS"
    elif fault == "suffix":
        del data["naming_context"]["target_context"]["suffix"]
        data["naming_context_id"] = identifier(data["naming_context"])
    elif fault == "target":
        data["target"] = "other"
    elif fault == "target_type":
        data["naming_context"]["target_context"] = None
        data["naming_context_id"] = identifier(data["naming_context"])
    elif fault == "item_context":
        names[0]["naming_context_id"] = "wrong"
    elif fault == "context_id":
        data["naming_context_id"] = "wrong"
    elif fault == "context_missing":
        del data["naming_context"]
    elif fault == "naming_missing":
        del data["naming"]
    else:
        names.append(deepcopy(names[0]))
    with pytest.raises(ValueError, match="incomplete Naming Scan.*rescan and Review"):
        validate_artifact(data)
    if fault not in {"context_missing", "naming_missing"}:
        path = tmp_path / "scan.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(
            ValueError, match="incomplete Naming Scan.*rescan and Review"
        ):
            read_scan_artifact(path)


def check_incomplete_naming_cli_preserves_files(tmp_path):
    data = named_artifact(tmp_path, 2)
    review = controller(tmp_path, data)
    review.initialize()
    review_file = tmp_path / "review.json"
    review_file.write_text(json.dumps(review_for(data)), encoding="utf-8")
    directory = review.root / "issues/dev/123456789012"
    directory.mkdir(parents=True)
    files = [
        review.path,
        *(
            directory / name
            for name in ("issues.md", "iac-issues.md", "human-confirmations.yaml")
        ),
    ]
    for path in files[1:]:
        path.write_text("original", encoding="utf-8")
    before = {path: path.read_bytes() for path in files}
    del data["naming"]["names"][0]["decision"]
    review.artifact_path.write_text(json.dumps(data), encoding="utf-8")
    script = Path(__file__).resolve().parents[2] / "issues_scan.py"
    common = [sys.executable, "-B", str(script), "--repository-root", str(review.root)]
    for args in (
        [
            "review",
            "status",
            "--artifact",
            str(review.artifact_path),
            "--state",
            str(review.path),
        ],
        ["detail", "--artifact", str(review.artifact_path), "--section", "naming"],
        ["save", "--artifact", str(review.artifact_path), "--review", str(review_file)],
    ):
        result = invoke_cli(
            common + args, capture_output=True, text=True, encoding="utf-8", check=False
        )
        assert result.returncode == 2
        assert (
            "incomplete Naming Scan: invalid or missing decision; explicit rescan and Review required"
            in result.stderr
        )
        assert {path: path.read_bytes() for path in files} == before
    data["naming"]["names"] = []
    assert validate_artifact(data) == []
    review.artifact_path.write_text(json.dumps(data), encoding="utf-8")
    assert read_scan_artifact(review.artifact_path).artifact == data


def naming_controller(tmp_path, count=23):
    review = controller(tmp_path, named_artifact(tmp_path, count))
    review.initialize()
    review.submit(submission(review.next_batch()))
    return review


@pytest.mark.parametrize("namespaces", [("S3",), ("S3", "SQS")])
def check_real_naming_rules_shared_with_complete_twenty_item_batch(
    tmp_path: Path, namespaces: tuple[str, ...]
) -> None:
    root = Path(__file__).resolve().parents[4]
    data = named_artifact(tmp_path, 20)
    common = root / "framework/rules/aws-resource-naming.md"
    rules = {
        "common": [
            dict(
                path=common.relative_to(root).as_posix(),
                text="\n\n".join(
                    rule_section(common.read_text(encoding="utf-8"), heading)
                    for heading in (
                        "## Scope",
                        "## General rules",
                        "## Name tag policy",
                    )
                ),
            )
        ]
    }
    for namespace in (*namespaces, "EC2"):
        path = root / f"framework/rules/aws-resource-naming/{namespace}.md"
        rules[namespace] = [
            dict(
                path=path.relative_to(root).as_posix(),
                text=path.read_text(encoding="utf-8"),
            )
        ]
    for i, name in enumerate(data["naming"]["names"]):
        namespace = namespaces[i % len(namespaces)]
        name["value"] = None
        name["resourceType"] = namespace + (
            ".Bucket" if namespace == "S3" else ".Queue"
        )
    data["naming_context"] = dict(
        target_context=dict(environment="dev", awsAccountId="123456789012"),
        review_policy="Review every applicable rule and fixed component",
        rules=rules,
    )
    stamp_naming_scan(data)
    review = controller(tmp_path, data)
    review.initialize()
    while review.status()["next_section"] == "naming_context":
        review.submit(submission(review.next_batch()))
    batch = review.next_batch(limit=20)
    assert 0 < len(batch["items"]) <= 20
    assert len(encoded(batch).encode("utf-8")) <= 32768
    full_batch = review.next_batch(limit=20, max_bytes=65536)
    assert full_batch == batch
    reviewed = 0
    while review.status()["next_section"] == "naming":
        batch = review.next_batch(limit=20, max_bytes=65536)
        assert len(encoded(batch).encode("utf-8")) <= 32768
        kinds = {
            ref for material in batch["items"] for ref in material["naming_rule_refs"]
        }
        shared = batch["naming_context"]
        assert shared == dict(
            data["naming_context"], rules={k: v for k, v in rules.items() if k in kinds}
        )
        for material in batch["items"]:
            kind = material["item"]["resourceType"].partition(".")[0]
            assert material["naming_rule_refs"] == ["common", kind]
            assert "naming_context" not in material
        for items in shared["rules"].values():
            for rule in items:
                assert (
                    encoded(batch).count(json.dumps(rule["text"], ensure_ascii=False))
                    == 1
                )
        reviewed += len(batch["items"])
        review.submit(submission(batch))
    assert reviewed == 20


def revision_for(
    review: ReviewController, section: str, key: str, **updates: Any
) -> dict[str, Any]:
    previous = review.inspect(section, key)
    return dict(
        scan_id=previous["scan_id"],
        section=section,
        id=key,
        expected_digest=previous["result_digest"],
        reason="New evidence corrects the earlier judgment",
        result=dict(previous["result"], reason="Corrected judgment", **updates),
    )


def revision_controller(tmp_path: Path) -> ReviewController:
    data = named_artifact(tmp_path, 2)
    data["ordinary"] = [dict(id="known", service="s3", message="Proven diagnostic")]
    data["judgments"] = [dict(id="note", service="s3", kind="note")]
    data["human_confirmations"]["confirmations"] = [
        dict(
            id="human",
            service="s3",
            fact="application=app",
            scope=dict(resource="0", property="Name"),
            exceptions=[],
            evidence="Human fact",
        )
    ]
    stamp_naming_scan(data)
    review = controller(tmp_path, data)
    review.initialize()
    finish(review)
    return review


@pytest.mark.parametrize(
    "section,key",
    [
        ("naming_context", None),
        ("human_confirmations", "human"),
        ("naming", "name-0"),
        ("judgments", "note"),
        ("diagnostics", "known"),
        ("additions", "final"),
    ],
)
def check_explicit_revision_revalidates_and_preserves_other_results(
    tmp_path: Path, section: str, key: str | None
) -> None:
    review = revision_controller(tmp_path)
    key = key or review.identity["naming_context_id"]
    before = json.loads(review.path.read_text(encoding="utf-8"))["state"]["results"]
    request = revision_for(
        review,
        section,
        key,
        issues=[dict(service="s3", message="Corrected current finding")],
        unverified=[dict(service="s3", check="manual", reason="Remaining scope")],
    )
    status = review.revise(request)
    after = json.loads(review.path.read_text(encoding="utf-8"))["state"]["results"]
    assert after[section][key] == request["result"]
    for name, results in before.items():
        for other_id, result in results.items():
            if (name, other_id) != (section, key) and name != "additions":
                assert after[name][other_id] == result
    checkpoint = review.path.read_bytes()
    assert review.revise(request) == status and review.path.read_bytes() == checkpoint
    if section != "additions":
        assert status["next_section"] == "additions" and not status["exportable"]
        with pytest.raises(ValueError, match="incomplete"):
            review.export(tmp_path / "review.json")
        finish(review)
    review.export(tmp_path / "review.json")
    exported = json.loads((tmp_path / "review.json").read_text(encoding="utf-8"))
    assert len(exported) == 9
    assert exported["issues"] == request["result"]["issues"]
    assert exported["unverified"] == request["result"]["unverified"]


@pytest.mark.parametrize(
    "fault",
    [
        "digest",
        "scan",
        "section",
        "id",
        "reason",
        "result-id",
        "result",
        "issues",
        "unverified",
        "extra",
    ],
)
def check_revision_conflict_or_invalid_payload_is_atomic(
    tmp_path: Path, fault: str
) -> None:
    review = revision_controller(tmp_path)
    request = revision_for(review, "naming", "name-0")
    if fault == "digest":
        request["expected_digest"] = "0" * 64
    elif fault in {"scan", "section", "id"}:
        request["scan_id" if fault == "scan" else fault] = "unknown"
    elif fault == "reason":
        request["reason"] = " "
    elif fault == "result-id":
        request["result"]["id"] = "name-1"
    elif fault == "result":
        request["result"]["reviewed"] = False
    elif fault in {"issues", "unverified"}:
        request["result"][fault] = [dict(service="outside", message="Invalid")]
    else:
        request["extra"] = "unexpected"
    before = review.path.read_bytes()
    with pytest.raises(ValueError):
        review.revise(request)
    assert review.path.read_bytes() == before


def check_revision_atomic_replace_and_full_validation_failure(tmp_path: Path) -> None:
    review = revision_controller(tmp_path)
    request = revision_for(review, "additions", "final")
    before = review.path.read_bytes()
    with (
        patch(
            "issues.review_progress.validate_review",
            side_effect=ValueError("invalid final Review"),
        ),
        pytest.raises(ValueError, match="invalid final"),
    ):
        review.revise(request)
    assert review.path.read_bytes() == before
    with (
        patch(
            "utils.file_operations.os.replace", side_effect=OSError("rename failure")
        ),
        pytest.raises(OSError),
    ):
        review.revise(request)
    assert review.path.read_bytes() == before
    review.revise(request)
    stale = deepcopy(request)
    stale["result"]["reason"] = "Conflicting writer"
    before = review.path.read_bytes()
    with pytest.raises(ValueError, match="conflict"):
        review.revise(stale)
    assert review.path.read_bytes() == before


def check_revision_invalidates_pending_batch_and_preserves_final_findings(
    tmp_path: Path,
) -> None:
    review = revision_controller(tmp_path)
    issue = dict(service="s3", message="Existing final finding")
    review.revise(revision_for(review, "additions", "final", issues=[issue]))
    before = review.path.read_bytes()
    inspected = review.inspect("additions", "final")
    assert review.path.read_bytes() == before and inspected["result"]["issues"] == [
        issue
    ]
    # Cumulative validation also covers findings retained in other results.
    with pytest.raises(ValueError, match="duplicate"):
        review.revise(revision_for(review, "naming", "name-0", issues=[issue]))
    assert review.path.read_bytes() == before
    review.revise(revision_for(review, "naming", "name-0"))
    stale = submission(review.next_batch())
    review.revise(revision_for(review, "naming", "name-1"))
    before = review.path.read_bytes()
    with pytest.raises(ValueError, match="stale"):
        review.submit(stale)
    assert review.path.read_bytes() == before
    batch = review.next_batch()
    assert batch["items"][0]["previous_result"]["issues"] == [issue]
    stale["results"] = [dict(batch["items"][0]["previous_result"], reviewed=True)]
    review.submit(stale)
    output = tmp_path / "review.json"
    review.export(output)
    assert json.loads(output.read_text(encoding="utf-8"))["issues"] == [issue]


@pytest.mark.parametrize(
    "initial,new", [(None, "s3"), ("s3", "sqs"), ("s3", None), ("s3", "s3")]
)
def check_owner_revision_invalidates_only_affected_decisions(
    tmp_path: Path, initial: str | None, new: str | None
) -> None:
    data = snapshot_artifact(
        tmp_path / "repository",
        services=("s3", "sqs"),
        ordinary=[dict(id="known", service="s3", message="Known diagnostic")],
    )
    data["judgments"] = [
        dict(id=key, message="Needs owner", service=None, cause_kind="input_invalid")
        for key in ("owner", "other-owner")
    ]
    review = controller(tmp_path, data)
    review.initialize()
    review.submit(submission(review.next_batch()))
    batch = submission(review.next_batch())
    if initial is None:
        batch["results"][0]["assignment"] = dict(
            status="unresolved", reason="Owner unknown"
        )
    review.submit(batch)
    finish(review)
    final = revision_for(
        review,
        "additions",
        "final",
        issues=[dict(service="s3", message="Retain final finding")],
    )
    review.revise(final)
    previous = json.loads(review.path.read_text(encoding="utf-8"))["state"]["results"]
    assignment = (
        dict(status="unresolved", reason="Owner unknown")
        if new is None
        else dict(status="assigned", service=new, evidence="New source evidence")
    )
    request = revision_for(review, "judgments", "owner", assignment=assignment)
    status = review.revise(request)
    current = json.loads(review.path.read_text(encoding="utf-8"))["state"]["results"]
    assert current["diagnostics"] == {
        k: v
        for k, v in previous["diagnostics"].items()
        if k != "owner" or initial == new
    }
    assert current["judgments"]["other-owner"] == previous["judgments"]["other-owner"]
    assert current["naming_context"] == previous["naming_context"]
    assert current["additions"]["final"] == dict(
        previous["additions"]["final"], reviewed=False
    )
    assert not status["exportable"]
    with pytest.raises(ValueError, match="incomplete"):
        review.export(tmp_path / "review.json")
    batch = review.next_batch()
    if new is not None and initial != new:
        assert batch["section"] == "diagnostics" and batch["expected_ids"] == ["owner"]
        assert batch["items"][0]["item"]["service"] == new
        review.submit(submission(batch))
        batch = review.next_batch()
    assert batch["section"] == "additions"
    assert batch["items"][0]["previous_result"] == current["additions"]["final"]
    result = submission(batch)
    result["results"] = [dict(batch["items"][0]["previous_result"], reviewed=True)]
    review.submit(result)
    review.export(tmp_path / "review.json")
    exported = json.loads((tmp_path / "review.json").read_text(encoding="utf-8"))
    assert len(exported) == 9 and exported["issues"] == final["result"]["issues"]
    assert {d["id"] for d in exported["diagnostic_decisions"]} == (
        {"known", "other-owner", "owner"} if new else {"known", "other-owner"}
    )


def check_inventory_context_order_and_fetch_is_not_review(tmp_path):
    data = named_artifact(tmp_path, 23)
    data["naming_context"] = dict(
        target_context=dict(environment="dev"),
        rules=dict(S3=[dict(path="rules/s3.md", text="rule body")]),
    )
    stamp_naming_scan(data)
    review = controller(tmp_path, data)
    status = review.initialize()
    assert status["sections"]["naming_context"]["total"] == 2
    assert status["sections"]["naming"]["remaining"] == 23
    batch = review.next_batch()
    assert [m["item"].get("rule") for m in batch["items"]][1] == data["naming_context"][
        "rules"
    ]["S3"][0]
    assert review.status() == status == review.initialize()
    review.submit(submission(batch))
    batch = review.next_batch()
    assert batch["section"] == "naming" and len(batch["items"]) == 20
    review.submit(submission(batch))
    assert review.status()["sections"]["naming"] == dict(
        total=23, reviewed=20, remaining=3, pending_dependency=False
    )
    assert len(review.next_batch()["items"]) == 3


def check_batch_size_bytes_and_oversize_item(tmp_path):
    review = naming_controller(tmp_path)
    first = review.next_batch(limit=1)
    size = len(encoded(first).encode("utf-8"))
    batch = review.next_batch(limit=20, max_bytes=size)
    assert len(batch["items"]) == 1 and len(encoded(batch).encode("utf-8")) <= size
    paged = review.next_batch(max_bytes=size - 1)
    assert paged["id"] == "name-0"
    assert paged["page_count"] >= 1
    assert review.status()["sections"]["naming"]["reviewed"] == 0


def check_judgment_batches_respect_effective_limit(tmp_path):
    data = snapshot_artifact(tmp_path / "repository")
    data["judgments"] = [
        dict(
            id=f"judgment-{i}",
            service="s3",
            kind="human-components/exceptions",
            materials="日本" * 2048,
        )
        for i in range(5)
    ]
    review = controller(tmp_path, data)
    review.initialize()
    while review.status()["next_section"] != "judgments":
        review.submit(submission(review.next_batch()))
    seen = []
    sizes = []
    while review.status()["next_section"] == "judgments":
        batch = review.next_batch(max_bytes=65536)
        sizes.append(len(encoded(batch).encode("utf-8")))
        assert sizes[-1] <= 32768, sizes[-1]
        seen.extend(batch["expected_ids"])
        review.submit(submission(batch))
    assert len(sizes) > 1
    assert seen == [f"judgment-{i}" for i in range(5)]
    assert review.status()["sections"]["judgments"]["reviewed"] == 5


def check_large_pages_resume_confirmation_and_complete(tmp_path):
    data = named_artifact(tmp_path, 1)
    data["naming_context"]["review_policy"] = "日本語🙂" * 18000
    data["naming_context"]["notes"] = ["注記" + str(i) + "x" * 500 for i in range(142)]
    stamp_naming_scan(data)
    review = controller(tmp_path, data)
    review.initialize()
    batch = review.next_batch()
    assert batch["page_count"] > 1
    with pytest.raises(ValueError, match="incomplete Review"):
        review.export(tmp_path / "incomplete.json")
    base = dict(section=batch["section"], key=batch["id"], batch_id=batch["batch_id"])
    resumed = ReviewController(review.root, review.artifact_path, review.path)
    with patch.object(review_progress, "pages", wraps=review_progress.pages) as render:
        first_page = resumed.page(**base, page_index=0)
        assert render.call_count == 1
    fragments = [first_page] + [
        review.page(**base, page_index=i) for i in range(1, batch["page_count"])
    ]
    assert all(len(encoded(page).encode("utf-8")) <= 32768 for page in fragments)
    assert all(
        fragments[i]["position"]["end"] == fragments[i + 1]["position"]["start"]
        for i in range(len(fragments) - 1)
    )
    original = json.loads("".join(page["content"] for page in fragments))
    assert (
        original["items"][0]["item"]["context"]["review_policy"]
        == data["naming_context"]["review_policy"]
    )
    assert (
        original["items"][0]["item"]["context"]["notes"]
        == data["naming_context"]["notes"]
    )
    result = submission(original)
    for validate in (True, False):
        with pytest.raises(ValueError, match="unconfirmed"):
            review.submit(result, validate_only=validate)
    first = fragments[0]
    with pytest.raises(ValueError, match="digest"):
        review.page(
            **base,
            page_index=0,
            confirm=True,
            material_digest="bad",
            page_digest=first["page_digest"],
        )
    with pytest.raises(ValueError, match="unknown"):
        review.page(**base, page_index=len(fragments))
    with pytest.raises(ValueError, match="mismatch"):
        review.page(**dict(base, batch_id="stale"), page_index=0)

    for page in (first, first):
        review.page(
            **base,
            page_index=page["page_index"],
            confirm=True,
            material_digest=page["material_digest"],
            page_digest=page["page_digest"],
        )
    assert review.status()["paging"]["confirmed_pages"] == 1
    resumed = ReviewController(review.root, review.artifact_path, review.path)
    assert resumed.next_batch()["confirmed_pages"] == 1
    assert resumed.next_batch(max_bytes=65536)["batch_id"] == batch["batch_id"]
    for page in fragments[1:]:
        review.page(
            **base,
            page_index=page["page_index"],
            confirm=True,
            material_digest=page["material_digest"],
            page_digest=page["page_digest"],
        )
    assert review.submit(result, validate_only=True)["valid"]
    review.submit(result)
    assert "paging" not in review.status()
    while not review.status()["complete"]:
        next_batch = review.next_batch()
        if "page_count" in next_batch:
            target = dict(
                section=next_batch["section"],
                key=next_batch["id"],
                batch_id=next_batch["batch_id"],
            )
            remaining_pages = [
                review.page(**target, page_index=i)
                for i in range(next_batch["page_count"])
            ]
            for page in remaining_pages:
                review.page(
                    **target,
                    page_index=page["page_index"],
                    confirm=True,
                    material_digest=page["material_digest"],
                    page_digest=page["page_digest"],
                )
            next_batch = json.loads(
                "".join(page["content"] for page in remaining_pages)
            )
        review.submit(submission(next_batch))
    review.export(tmp_path / "complete.json")


def check_142_human_notes_page_as_one_judgment(tmp_path):
    data = snapshot_artifact(tmp_path / "repository")
    notes = ["注記 " + str(i) + "x" * 500 for i in range(142)]
    data["judgments"] = [
        dict(
            id="notes",
            service="s3",
            kind="human-components/exceptions",
            materials=notes,
        )
    ]
    review = controller(tmp_path, data)
    review.initialize()
    while review.status()["next_section"] != "judgments":
        review.submit(submission(review.next_batch()))
    batch = review.next_batch()
    assert batch["expected_ids"] == ["notes"]
    args = dict(section="judgments", key="notes", batch_id=batch["batch_id"])
    parts = [review.page(**args, page_index=i) for i in range(batch["page_count"])]
    reconstructed = json.loads("".join(part["content"] for part in parts))
    assert reconstructed["items"][0]["item"]["materials"] == notes
    assert all(len(encoded(part).encode("utf-8")) <= 32768 for part in parts)
    with pytest.raises(ValueError, match="unconfirmed"):
        review.submit(submission(reconstructed))
    for part in parts:
        review.page(
            **args,
            page_index=part["page_index"],
            confirm=True,
            material_digest=part["material_digest"],
            page_digest=part["page_digest"],
        )
    review.submit(submission(reconstructed))
    assert review.status()["sections"]["judgments"]["reviewed"] == 1


def check_paged_progress_survives_unrelated_revision_and_rejects_corruption(tmp_path):
    data = named_artifact(tmp_path, 1)
    data["naming_context"]["rules"] = {"S3": [{"path": "rule", "text": "大" * 30000}]}
    stamp_naming_scan(data)
    review = controller(tmp_path, data)
    review.initialize()
    first = review.next_batch(limit=1)
    review.submit(submission(first))
    batch = review.next_batch()
    base = dict(section=batch["section"], key=batch["id"], batch_id=batch["batch_id"])
    page = review.page(**base, page_index=0)
    review.page(
        **base,
        page_index=0,
        confirm=True,
        material_digest=page["material_digest"],
        page_digest=page["page_digest"],
    )
    review.revise(revision_for(review, "naming_context", first["expected_ids"][0]))
    assert review.next_batch()["confirmed_pages"] == 1
    envelope = json.loads(review.path.read_text(encoding="utf-8"))
    envelope["state"]["pending"]["paging"]["confirmed"]["0"] = "wrong"
    envelope["digest"] = fingerprint(envelope["state"])
    review.path.write_text(encoded(envelope), encoding="utf-8")
    before = review.path.read_bytes()
    with pytest.raises(ValueError, match="corrupt Review page confirmation"):
        review.status()
    assert review.path.read_bytes() == before


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "duplicate",
        "unknown",
        "batch",
        "unreviewed",
        "reason",
        "evidence",
        "issues",
        "unverified",
        "extra",
        "unissued",
    ],
)
def check_invalid_batch_is_atomic_and_retryable(tmp_path, fault):
    review = naming_controller(tmp_path)
    batch = review.next_batch(limit=2)
    result = submission(batch)
    if fault == "missing":
        result["results"].pop()
    elif fault == "duplicate":
        result["results"][1] = deepcopy(result["results"][0])
    elif fault == "unknown":
        result["results"][0]["id"] = "unknown"
    elif fault == "batch":
        result["batch_id"] = "wrong"
    elif fault == "unissued":
        envelope = json.loads(review.path.read_text())
        envelope["state"]["pending"] = None
        envelope["digest"] = fingerprint(envelope["state"])
        review.path.write_text(encoded(envelope), encoding="utf-8")
    elif fault == "unreviewed":
        result["results"][0]["reviewed"] = False
    elif fault in {"reason", "evidence"}:
        result["results"][0][fault] = ""
    elif fault in {"issues", "unverified"}:
        result["results"][1][fault] = [
            dict(service="outside", check="test", reason="bad")
        ]
    else:
        result["results"][0]["assignment"] = {}
    before = review.path.read_bytes()
    with pytest.raises(ValueError):
        review.submit(result, validate_only=True)
    assert review.path.read_bytes() == before
    with pytest.raises(ValueError):
        review.submit(result)
    assert review.path.read_bytes() == before
    assert review.status()["sections"]["naming"]["reviewed"] == 0
    if fault != "unissued":
        review.submit(submission(batch))
        assert review.status()["sections"]["naming"]["reviewed"] == 2


def check_reordered_batch_results_and_human_context_references(tmp_path):
    data = named_artifact(tmp_path, 2)
    data["human_confirmations"]["confirmations"] = [
        dict(
            id="related",
            service="s3",
            fact="application=app",
            scope=dict(resource="0", property="S3.Bucket.BucketName"),
            exceptions=[],
            evidence="Human confirmed",
        ),
        dict(
            id="unrelated",
            service="s3",
            fact="different setting",
            scope=dict(resource="999", property="Other"),
            exceptions=[],
            evidence="Human confirmed",
        ),
    ]
    review = controller(tmp_path, data)
    review.initialize()
    for _ in range(2):
        review.submit(submission(review.next_batch()))
    batch = review.next_batch(limit=2)
    assert [h["id"] for h in batch["items"][0]["human_confirmations"]] == ["related"]
    assert not batch["items"][1]["human_confirmations"]
    assert (
        batch["items"][0]["reviewed_human_context"]["section"] == "human_confirmations"
    )
    result = submission(batch)
    result["results"].reverse()
    review.submit(result)
    assert review.submit(result)["sections"]["naming"]["reviewed"] == 2
    finish(review)
    output = tmp_path / "review.json"
    review.export(output)
    assert json.loads(output.read_text())["reviewed_names"] == ["name-0", "name-1"]


def reject_additions(artifact, additions, rule_index=None):
    if additions:
        raise ValueError("invalid structured Naming Issue")
    return []


def check_invalid_shared_validation_never_advances_results(tmp_path):
    review = naming_controller(tmp_path, 1)
    batch = review.next_batch()
    before = review.path.read_bytes()
    result = submission(batch)
    result["results"][0]["issues"] = [dict(service="s3", message="Current finding")]
    with (
        patch(
            "issues.review_progress.review_additions",
            side_effect=reject_additions,
        ),
        pytest.raises(ValueError, match="name-0"),
    ):
        review.submit(result)
    assert review.path.read_bytes() == before
    review.submit(submission(batch))
    batch = review.next_batch()
    before = review.path.read_bytes()
    with (
        patch(
            "issues.review_progress.validate_review",
            side_effect=ValueError("final review invalid"),
        ),
        pytest.raises(ValueError, match="final review invalid"),
    ):
        review.submit(submission(batch))
    assert review.path.read_bytes() == before and not review.status()["complete"]
    review.submit(submission(batch))


def check_retry_idempotence_overwrite_and_stale_batch(tmp_path):
    review = naming_controller(tmp_path)
    batch = review.next_batch(limit=2)
    stale = submission(batch)
    batch = review.next_batch(limit=1)
    with pytest.raises(ValueError, match="stale"):
        review.submit(stale, validate_only=True)
    with pytest.raises(ValueError, match="stale"):
        review.submit(stale)
    result = submission(batch)
    status = review.submit(result)
    before = review.path.read_bytes()
    assert review.submit(result) == status and review.path.read_bytes() == before
    altered = deepcopy(result)
    altered["results"][0]["reason"] = "another judgment"
    with pytest.raises(ValueError, match="overwrite"):
        review.submit(altered)
    assert review.path.read_bytes() == before


@pytest.mark.parametrize("fault", ["scan", "artifact", "context", "scope"])
def check_scan_identity_mismatch_preserves_checkpoint(tmp_path, fault):
    review = naming_controller(tmp_path)
    data = deepcopy(review.artifact)
    if fault == "scan":
        data["scan_id"] = "b" * 32
    elif fault == "artifact":
        data["executed_at"] = "2026-10-26T00:00:00Z"
    elif fault == "context":
        data["naming_context"] = {"review_policy": "different"}
        data["naming_context_id"] = identifier(data["naming_context"])
    else:
        data["target"] = data["human_confirmations"]["target"] = "other"
    if fault in {"context", "scope"}:
        stamp_naming_scan(data)
    review.artifact_path.write_text(encoded(data), encoding="utf-8")
    before = review.path.read_bytes()
    other = ReviewController(review.root, review.artifact_path, review.path)
    with pytest.raises(ValueError, match="mismatch"):
        other.initialize()
    assert review.path.read_bytes() == before


@pytest.mark.parametrize(
    "fault",
    [
        "syntax",
        "schema",
        "checksum",
        "missing",
        "result",
        "complete",
        "order",
        "pending",
    ],
)
def check_checkpoint_corruption_rejected(tmp_path, fault):
    review = naming_controller(tmp_path)
    data = json.loads(review.path.read_text())
    if fault == "syntax":
        review.path.write_text("{broken", encoding="utf-8")
    else:
        if fault == "schema":
            data["schema"] = True
        elif fault == "checksum":
            data["digest"] = "broken"
        elif fault == "missing":
            data["state"].pop("pending")
        elif fault == "result":
            result = next(iter(data["state"]["results"]["naming_context"].values()))
            result["reviewed"] = False
        elif fault == "complete":
            data["state"]["complete"] = True
        elif fault == "order":
            data["state"]["results"]["additions"] = {"final": {}}
        else:
            data["state"]["pending"] = dict(
                batch_id="bad", section="naming", ids=["missing"]
            )
        if fault != "checksum":
            data["digest"] = fingerprint(data["state"])
        review.path.write_text(encoded(data), encoding="utf-8")
    before = review.path.read_bytes()
    with pytest.raises(ValueError):
        review.status()
    assert review.path.read_bytes() == before


def check_atomic_replace_failure_retains_valid_checkpoint(tmp_path):
    review = naming_controller(tmp_path)
    batch = review.next_batch()
    before = review.path.read_bytes()
    verified = review._verified_bytes
    with (
        patch(
            "utils.file_operations.os.replace",
            side_effect=OSError("injected rename failure"),
        ),
        pytest.raises(OSError),
    ):
        review.submit(submission(batch))
    assert review.path.read_bytes() == before
    assert review._verified_bytes == verified
    assert {p.name for p in tmp_path.iterdir()} == {
        "repository",
        "scan.json",
        "progress.json",
    }
    review.submit(submission(batch))


def check_owner_decision_dependency_and_existing_export(tmp_path):
    data = snapshot_artifact(
        tmp_path / "repository",
        ordinary=[dict(id="known", service="s3", message="Proven diagnostic")],
    )
    data["judgments"] = [
        dict(id=kind, message="Needs owner proof", service=None, cause_kind=kind)
        for kind in (
            "input_invalid",
            "check_failure",
            "dependency_wait",
            "unclassified",
        )
    ]
    review = controller(tmp_path, data)
    review.initialize()
    review.submit(submission(review.next_batch()))
    assert review.next_batch()["section"] == "judgments"
    assert review.status()["sections"]["diagnostics"]["pending_dependency"]
    review.submit(submission(review.next_batch()))
    batch = review.next_batch()
    assert batch["section"] == "diagnostics" and batch["expected_ids"] == [
        "known",
        "input_invalid",
    ]
    assert "assignment" not in submission(batch)["results"][0]
    review.submit(submission(batch))
    finish(review)
    output = tmp_path / "review.json"
    review.export(output)
    exported = json.loads(output.read_text())
    assert set(exported) == set(review_for(data)) and len(exported) == 9
    assert {d["id"] for d in exported["diagnostic_decisions"]} == {
        "known",
        "input_invalid",
    }
    assert set(exported["diagnostic_assignments"]) == {
        j["id"] for j in data["judgments"]
    }


def check_unresolved_owner_creates_no_decision(tmp_path):
    data = snapshot_artifact(tmp_path / "repository")
    data["judgments"] = [
        dict(id="unknown", message="Shared source", cause_kind="input_invalid")
    ]
    review = controller(tmp_path, data)
    review.initialize()
    review.submit(submission(review.next_batch()))
    result = submission(review.next_batch())
    result["results"][0]["assignment"] = dict(
        status="unresolved", reason="No source ownership proof"
    )
    review.submit(result)
    assert review.next_batch()["section"] == "additions"
    finish(review)


def check_completion_validates_once_and_status_rechecks(tmp_path):
    review = naming_controller(tmp_path, 1)
    with patch.object(
        review_progress, "validate_review", wraps=review_progress.validate_review
    ) as validate:
        assert finish(review)["complete"]
        assert validate.call_count == 1
        assert review.status()["exportable"]
        assert validate.call_count == 2


def check_incomplete_export_rejected_and_final_validation_used(tmp_path):
    review = naming_controller(tmp_path)
    output = tmp_path / "review.json"
    with pytest.raises(ValueError, match="incomplete"):
        review.export(output)
    assert not output.exists()
    finish(review)
    with patch(
        "issues.review_progress.validate_review",
        side_effect=ValueError("bad final evidence"),
    ):
        assert not review.status()["exportable"]
    with (
        patch(
            "issues.review_progress.review_snapshot",
            side_effect=ValueError("bad final evidence"),
        ),
        pytest.raises(ValueError, match="bad final evidence"),
    ):
        review.export(output)
    assert not output.exists()
    review.export(output)
    assert json.loads(output.read_text()) == review_for(review.artifact)


@pytest.mark.parametrize(
    "channel", ["naming", "judgments", "human_confirmations", "ordinary"]
)
def check_duplicate_inventory_rejected(tmp_path, channel):
    data = named_artifact(tmp_path, 1)
    if channel == "naming":
        data["naming"]["names"] *= 2
    elif channel == "judgments":
        data["judgments"] = [dict(id="same", kind="note")] * 2
    elif channel == "ordinary":
        data["ordinary"] = [dict(id="same", service="s3", message="bad")] * 2
    else:
        human = dict(
            id="same",
            service="s3",
            fact="fact",
            scope=dict(resource="1", property="Name"),
            exceptions=[],
            evidence="Human",
        )
        data["human_confirmations"]["confirmations"] = [human, human]
    with pytest.raises(ValueError):
        controller(tmp_path, data)


def check_cli_commands_external_paths_and_byte_limit(tmp_path):
    review = controller(tmp_path)
    assert cli(review, "init").returncode == 0
    batch = json.loads(cli(review, "next").stdout)
    path = tmp_path / "submission.json"
    path.write_text(encoded(submission(batch)), encoding="utf-8")
    assert cli(review, "submit", "--submission", str(path)).returncode == 0
    assert cli(review, "status").returncode == 0
    assert (
        cli(review, "export", "--review", str(tmp_path / "review.json")).returncode == 2
    )
    assert cli(review, "next", "--max-bytes", "256").returncode == 2
    with pytest.raises(ValueError, match="outside"):
        ReviewController(
            review.root, review.artifact_path, review.root / "checkpoint.json"
        )
    with pytest.raises(ValueError, match="differ"):
        ReviewController(review.root, review.artifact_path, review.artifact_path)
    with pytest.raises(ValueError, match="differ"):
        review.export(review.path)


@pytest.mark.parametrize("value", [[], None, "invalid", "{broken"])
def check_invalid_scan_reports_explicit_error(tmp_path, value):
    review = controller(tmp_path)
    review.artifact_path.write_text(
        value if value == "{broken" else encoded(value), encoding="utf-8"
    )
    result = cli(review, "init")
    assert result.returncode == 2 and "Local issues: ERROR:" in result.stderr
    assert "Traceback" not in result.stderr and not review.path.exists()


def check_cli_inspect_and_revision_contract(tmp_path):
    review = revision_controller(tmp_path)
    inspected = cli(review, "inspect", "--section", "naming", "--id", "name-0")
    assert inspected.returncode == 0, inspected.stderr
    previous = json.loads(inspected.stdout)
    request = revision_for(review, "naming", "name-0")
    assert previous == review.inspect("naming", "name-0")
    path = tmp_path / "revision.json"
    path.write_text(encoded(request), encoding="utf-8")
    revised = cli(review, "revise", "--revision", str(path))
    assert revised.returncode == 0, revised.stderr
    before = review.path.read_bytes()
    assert cli(review, "revise", "--revision", str(path)).returncode == 0
    assert review.path.read_bytes() == before
    request["result"]["reason"] = "Conflicting writer"
    path.write_text(encoded(request), encoding="utf-8")
    assert cli(review, "revise", "--revision", str(path)).returncode == 2
    assert review.path.read_bytes() == before
    assert (
        cli(review, "inspect", "--section", "naming", "--id", "missing").returncode == 2
    )
    finish(review)
    assert (
        cli(review, "export", "--review", str(tmp_path / "review.json")).returncode == 0
    )


def check_process_lock_serializes_checkpoint_updates(tmp_path):
    check = TestCase()
    review = controller(tmp_path)
    review.initialize()
    before = review.path.read_bytes()
    lock = Mock(side_effect=ValueError("lock unavailable"))
    with (
        patch.object(review_progress, "publication_lock", lock),
        pytest.raises(ValueError, match="lock unavailable"),
    ):
        review.next_batch()
    lock.assert_called_once_with(review.path, read_only=True)
    check.assertEqual(review.path.read_bytes(), before)
    active = []
    with (
        patch.object(review_progress, "publication_lock", partial(review_lock, active)),
        patch.object(
            review, "_load", side_effect=partial(load_under_lock, active, review._load)
        ) as load,
    ):
        review.next_batch()
        check.assertEqual(active, [])
        check.assertEqual(load.call_count, 1)


def check_verified_checkpoint_reuse_and_external_changes(tmp_path):
    review = naming_controller(tmp_path, 2)
    with patch.object(
        review, "_validate_result", wraps=review._validate_result
    ) as validate:
        review.status()
        assert validate.call_count == 0
        envelope = json.loads(review.path.read_bytes())
        result = next(iter(envelope["state"]["results"]["naming_context"].values()))
        result["reason"] = "Changed externally"
        envelope["digest"] = fingerprint(envelope["state"])
        review.path.write_text(encoded(envelope), encoding="utf-8")
        review.status()
        assert validate.call_count > 0
        result["reviewed"] = False
        envelope["digest"] = fingerprint(envelope["state"])
        review.path.write_text(encoded(envelope), encoding="utf-8")
        with pytest.raises(ValueError, match="invalid checkpoint"):
            review.status()


def check_scan_and_returned_material_are_isolated(tmp_path):
    review = naming_controller(tmp_path, 1)
    original = review.artifact
    exposed = review.artifact
    exposed["naming"]["names"].clear()
    batch = review.next_batch()
    batch["items"][0]["item"]["id"] = "modified"
    assert review.artifact == original
    assert review.next_batch()["expected_ids"] == ["name-0"]
    review.artifact_path.write_text(
        encoded(dict(original, executed_at="changed")), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Scan artifact changed"):
        review.status()


def check_review_entrypoint_avoids_scan_imports():
    entry = Path(__file__).resolve().parents[2] / "issues_scan.py"
    check = TestCase()
    tree = ast.parse(entry.read_text(encoding="utf-8"))
    selected = next(
        node
        for node in tree.body
        if isinstance(node, ast.If)
        and ast.unparse(node.test) == "selected.command == 'review'"
    )
    check.assertEqual(
        [node.module for node in selected.body if isinstance(node, ast.ImportFrom)],
        ["issues.review_cli"],
    )
    with (
        patch.object(sys, "argv", [str(entry), "review", "--help"]),
        patch.object(sys, "dont_write_bytecode", sys.dont_write_bytecode),
    ):
        check.assertIs(runpy.run_path(str(entry))["main"], review_cli.main)


def check_invalid_snapshot_material_cannot_complete(tmp_path):
    data = snapshot_artifact(tmp_path / "repository")
    data["service_results"] = [{"status": "unverified", "code": "conflict"}]
    with pytest.raises(ValueError, match=r"service_results\[\].service"):
        controller(tmp_path, data)
    assert not (tmp_path / "progress.json").exists()


def check_validate_is_read_only_and_submit_rechecks(tmp_path):
    review = controller(tmp_path, named_artifact(tmp_path, 2))
    review.initialize()
    batch = review.next_batch()
    result = submission(batch)
    before = review.path.read_bytes()
    assert "submission_contract" in batch
    review.submit(result, validate_only=True)
    assert review.path.read_bytes() == before
    invalid = deepcopy(result)
    del invalid["results"][0]["reason"]
    with pytest.raises(ValueError):
        review.submit(invalid, validate_only=True)
    assert review.path.read_bytes() == before
    review.submit(result)
    assert review.path.read_bytes() != before
    assert review.submit(result, validate_only=True) == {
        "valid": True,
        "batch_id": batch["batch_id"],
        "section": batch["section"],
    }


def check_validate_final_batch_reports_only_validation(tmp_path):
    review = controller(tmp_path)
    review.initialize()
    while review.status()["next_section"] != "additions":
        review.submit(submission(review.next_batch()))
    batch = review.next_batch()
    result = submission(batch)
    before = review.path.read_bytes()
    current = review.status()
    assert not current["complete"] and not current["exportable"]
    assert review.submit(result, validate_only=True) == {
        "valid": True,
        "batch_id": batch["batch_id"],
        "section": "additions",
    }
    assert review.path.read_bytes() == before
    assert review.status() == current
    submission_path = tmp_path / "submission.json"
    submission_path.write_text(json.dumps(result), encoding="utf-8")
    response = cli(review, "validate", "--submission", str(submission_path))
    assert response.returncode == 0
    assert json.loads(response.stdout) == {
        "valid": True,
        "batch_id": batch["batch_id"],
        "section": "additions",
    }
    assert review.path.read_bytes() == before and not review.status()["exportable"]
    assert review.submit(result)["exportable"]


def check_prepare_reuses_external_checkpoint_and_status(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    workspace = tmp_path / "workspace"
    command = [
        "python",
        "-B",
        "issues_scan.py",
        "--repository-root",
        str(root),
        "prepare",
        "--workspace",
        str(workspace),
    ]
    first = invoke_cli(command)
    assert first.returncode == 0
    paths = json.loads(first.stdout)
    checkpoint = Path(paths["state"])
    checkpoint.write_bytes(b"preserve")
    second = invoke_cli(command)
    assert json.loads(second.stdout) == paths
    assert checkpoint.read_bytes() == b"preserve"
    progress = issues_cli.Progress(Path(paths["progress"]))
    progress.start()
    progress.finish("completed")
    status = invoke_cli(
        [
            "python",
            "-B",
            "issues_scan.py",
            "--repository-root",
            str(root),
            "scan-status",
            "--progress",
            paths["progress"],
        ]
    )
    assert json.loads(status.stdout)["status"] == "completed"
    rejected = invoke_cli(
        [
            "python",
            "-B",
            "issues_scan.py",
            "--repository-root",
            str(root),
            "prepare",
            "--workspace",
            str(root / "workspace"),
        ]
    )
    assert rejected.returncode == 2


def check_scan_progress_preserves_other_files_and_reuses_progress(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    artifact = tmp_path / "scan.json"
    checkpoint = tmp_path / "checkpoint.json"
    review = tmp_path / "review.json"
    artifact.write_bytes(b"existing artifact")
    checkpoint.write_bytes(b'{"schema":1,"state":{},"digest":"saved"}')
    review.write_bytes(b'{"scan_id":"saved"}')
    base = ["python", "-B", "issues_scan.py", "--repository-root", str(root)]
    command = base + [
        "scan",
        "--environment",
        "dev",
        "--target-directory",
        "team",
        "--service",
        "s3",
        "--artifact",
        str(artifact),
        "--progress",
    ]
    with patch.object(issues_cli._imports_issues_runner, "scan") as scan:
        for path in (checkpoint, review):
            before = path.read_bytes()
            rejected = invoke_cli(command + [str(path)])
            assert rejected.returncode == 2
            assert path.read_bytes() == before
            assert (
                invoke_cli(base + ["scan-status", "--progress", str(path)]).returncode
                == 2
            )
        scan.assert_not_called()
    assert artifact.read_bytes() == b"existing artifact"
    progress_path = tmp_path / "scan-progress.json"
    progress = issues_cli.Progress(progress_path)
    progress.start()
    progress.finish("completed")
    current = json.loads(progress_path.read_text())
    assert (
        invoke_cli(base + ["scan-status", "--progress", str(progress_path)]).returncode
        == 0
    )
    for missing in (("kind", "version"), ("kind",), ("version",)):
        invalid = {key: value for key, value in current.items() if key not in missing}
        progress_path.write_text(json.dumps(invalid), encoding="utf-8")
        before = {
            path: path.read_bytes()
            for path in (progress_path, artifact, checkpoint, review)
        }
        assert (
            invoke_cli(
                base + ["scan-status", "--progress", str(progress_path)]
            ).returncode
            == 2
        )
        with patch.object(issues_cli._imports_issues_runner, "scan") as scan:
            assert invoke_cli(command + [str(progress_path)]).returncode == 2
            scan.assert_not_called()
        assert {path: path.read_bytes() for path in before} == before
    progress_path.write_text(json.dumps(current), encoding="utf-8")
    with (
        patch.object(
            issues_cli._imports_issues_runner, "scan", return_value={"example": True}
        ),
        patch.object(
            issues_cli._imports_issues_artifact,
            "review_payload",
            return_value={"result": "OK"},
        ),
        patch.object(
            issues_cli._imports_issues_artifact, "scan_exit_code", return_value=0
        ),
    ):
        assert invoke_cli(command + [str(progress_path)]).returncode == 0
    assert json.loads(progress_path.read_text())["kind"] == "issues-scan-progress"
    assert checkpoint.read_bytes() == b'{"schema":1,"state":{},"digest":"saved"}'
    assert review.read_bytes() == b'{"scan_id":"saved"}'


def check_scan_progress_separates_diagnostic_failure_and_execution_failure(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    artifact = tmp_path / "scan.json"
    progress = tmp_path / "scan-progress.json"
    command = [
        "python",
        "-B",
        "issues_scan.py",
        "--repository-root",
        str(root),
        "scan",
        "--environment",
        "dev",
        "--target-directory",
        "team",
        "--service",
        "s3",
        "--artifact",
        str(artifact),
        "--progress",
        str(progress),
    ]
    with (
        patch.object(
            issues_cli._imports_issues_runner, "scan", return_value={"example": True}
        ),
        patch.object(
            issues_cli._imports_issues_artifact,
            "review_payload",
            return_value={"result": "FAIL"},
        ),
        patch.object(
            issues_cli._imports_issues_artifact, "scan_exit_code", return_value=1
        ),
    ):
        result = invoke_cli(command)
    assert result.returncode == 1
    assert json.loads(result.stdout) == {"result": "FAIL"}
    assert json.loads(progress.read_text())["status"] == "completed"
    before = artifact.read_bytes()
    with patch.object(
        issues_cli._imports_issues_runner, "scan", side_effect=ValueError("scan failed")
    ):
        result = invoke_cli(command)
    assert result.returncode == 2 and "scan failed" in result.stderr
    assert json.loads(progress.read_text())["status"] == "failed"
    assert artifact.read_bytes() == before
    with (
        patch.object(
            issues_cli._imports_issues_runner, "scan", return_value={"example": True}
        ),
        patch.object(
            issues_cli._imports_issues_artifact,
            "review_payload",
            return_value={"result": "FAIL"},
        ),
        patch.object(
            issues_cli._imports_issues_artifact, "scan_exit_code", return_value=1
        ),
        patch(
            "issues.progress.atomic_replace_file",
            side_effect=OSError("unwritable progress"),
        ),
    ):
        result = invoke_cli(command)
    assert result.returncode == 1 and json.loads(result.stdout) == {"result": "FAIL"}
    assert "progress write failed" in result.stderr
    assert json.loads(artifact.read_text()) == {"example": True}


if __name__ == "__main__":
    raise SystemExit(run(__file__))
