#!/usr/bin/env python3
"""Focused checks; test sources define the current verification responsibilities."""

import runpy
import shutil
import sys
from functools import partial as _bind_framework_callback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import io
import venv
from contextlib import redirect_stderr
from unittest import TestCase

import import_guard as _imports_import_guard
import pytest
import support.import_model_fixtures as _imports_support_import_model_fixtures
import task_contract_runtime
import validation.loop as _imports_validation_loop
from import_guard import require_import_changes
from model.adapters.task import edit_write_context
from model.sources import load_model
from support import blueprint_loop_fixtures as loop_checks
from support.import_model_fixtures import (
    dependency_fixture,
)
from support.it_case_receipt import it_case
from support.model_sources import write_model
from support.worktree_task_fixtures import (
    EXAMPLE_TASK_ID,
    SCRIPT,
    Path,
    cli,
    finish_contract,
    fixture,
    git,
    json,
    os,
    patch,
    retained,
    start,
    start_direct,
    subprocess,
    sys,
    tasks,
    tempfile,
    wt,
)
from support.worktree_task_fixtures import (
    contract as contract,
)
from utils.aws_mappings import mapping_alias
from validation import loop
from validation.findings import Findings
from validation.task import TaskValidation
from worktree import worktree_pr as pr

from model import prepare_edit, publish_edit

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


def _task_diff_survives_base_rewrite():
    with fixture() as root:
        target, state = start(root, files=("file.txt", "added.txt"))
        (target / "file.txt").unlink()
        (target / "added.txt").write_text("task\n", encoding="utf-8")
        git(target, "add", "-A")
        git(target, "commit", "-qm", "task changes")
        expected = {"file.txt", "added.txt"}
        assert wt.committed_task_paths(target, state["task_file"]) == expected
        git(root, "commit", "--amend", "--no-edit", "-qm", "rewritten base")
        assert git(root, "rev-parse", "HEAD^{tree}") == git(
            target, "rev-parse", state["start"] + "^{tree}"
        )
        assert wt.committed_task_paths(target, state["task_file"]) == expected
        (root / "unrelated.txt").write_text("base\n", encoding="utf-8")
        git(root, "add", "unrelated.txt")
        git(root, "commit", "-qm", "advance base")
        assert wt.committed_task_paths(target, state["task_file"]) == expected
        git(target, "checkout", "--detach", state["start"])
        with pytest.raises(wt.Blocked, match="symbolic-ref|branch changed"):
            wt.committed_task_paths(target, state["task_file"])


@it_case
def check_implement_rebases_on_latest_base():
    _task_diff_survives_base_rewrite()
    with fixture() as root:
        target, state = start(root)
        (root / "upstream.txt").write_text("latest base\n", encoding="utf-8")
        git(root, "add", "upstream.txt")
        git(root, "commit", "-qm", "independent base change")
        latest = git(root, "rev-parse", "HEAD")
        result = wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
        assert result["status"] == "ok"
        assert result["candidate"] == latest == git(target, "rev-parse", "HEAD")
        assert wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)["status"] == "ok"
    check = TestCase()
    with fixture() as root:
        target, state = start(root)
        contract_path = target / state["task_file"]
        text = (
            contract_path.read_text(encoding="utf-8")
            .replace("`governance`", "`infrastructure`")
            .replace(
                "- Task status:", "- Infrastructure phase: `implement`\n- Task status:"
            )
            .replace("`framework`", "`dev/team/iam`")
        )
        contract_path.write_text(text, encoding="utf-8")
        (target / "file.txt").write_text("task change\n", encoding="utf-8")
        (root / "upstream.txt").write_text("latest base\n", encoding="utf-8")
        git(root, "add", "upstream.txt")
        git(root, "commit", "-qm", "independent base change")
        latest = git(root, "rev-parse", "HEAD")
        _, _, path, state = wt.load(root, EXAMPLE_TASK_ID)
        with check.assertRaises(wt.NeedsSync):
            wt._prepare_commit(root, path, state, target)
        process = subprocess.run(
            [
                sys.executable,
                "-B",
                str(SCRIPT),
                "sync-latest-base",
                "--repository-root",
                str(root),
                "--task-id",
                EXAMPLE_TASK_ID,
                "--expected-base",
                latest,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        result = json.loads(process.stdout)
        check.assertEqual(result["status"], "needs_validation")
        check.assertEqual(
            wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)["candidate"],
            result["candidate"],
        )
        _, _, path, state = wt.load(root, EXAMPLE_TASK_ID)
        check.assertEqual(wt._prepare_commit(root, path, state, target), latest)
        git(root, "merge", "--ff-only", state["branch"])
        check.assertEqual((root / "file.txt").read_text(), "task change\n")
        check.assertEqual((root / "upstream.txt").read_text(), "latest base\n")
        check.assertEqual(git(root, "show", "-s", "--format=%P", "HEAD"), latest)


def _interrupt_after_rebase(original, target, *args, **kwargs):
    result = original(target, *args, **kwargs)
    if "rebase" in args and result.returncode == 0:
        raise RuntimeError("simulated interruption after rebase")
    return result


def _advance_base_after_rebase(original, root, target, *args, **kwargs):
    result = original(target, *args, **kwargs)
    if "rebase" in args and result.returncode == 0:
        (root / "upstream2.txt").write_text("base 2\n")
        git(root, "add", "upstream2.txt")
        git(root, "commit", "-qm", "base 2")
    return result


def _fail_rebase(original, target, *args, **kwargs):
    if "rebase" in args:
        return subprocess.CompletedProcess(args, 1, "", "simulated failure")
    return original(target, *args, **kwargs)


@it_case
def check_latest_base_linear_repeated():
    check = TestCase()
    with fixture() as root:
        git(root, "config", "core.logAllRefUpdates", "false")
        lines = [f"line {number}\n" for number in range(30)]
        (root / "file.txt").write_text("".join(lines))
        git(root, "add", "file.txt")
        git(root, "commit", "-qm", "shared baseline")
        target, state = start_direct(root)
        task_lines = lines.copy()
        task_lines[2] = "first task edit\n"
        (target / "file.txt").write_text("".join(task_lines))
        _, _, path, state = wt.load(root, EXAMPLE_TASK_ID)
        wt._prepare_commit(root, path, state, target, prepare_only=True)
        task_lines[3] = "second task edit\n"
        (target / "file.txt").write_text("".join(task_lines))
        git(target, "add", "file.txt")
        git(target, "commit", "-qm", "second task commit")
        old_head = git(target, "rev-parse", "HEAD")
        state.update(tip=old_head, commit=old_head, verified=True)
        wt.save(path, state)
        for step in (1, 2):
            lines[24 + step] = f"base {step}\n"
            task_lines[24 + step] = lines[24 + step]
            (root / "file.txt").write_text("".join(lines))
            git(root, "add", "file.txt")
            git(root, "commit", "-qm", f"base {step}")
            latest = git(root, "rev-parse", "HEAD")
            expected_tree = git(target, "merge-tree", "--write-tree", old_head, latest)
            result = wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
            check.assertEqual(result["status"], "needs_validation")
            head = result["candidate"]
            check.assertEqual(git(target, "rev-parse", head + "^{tree}"), expected_tree)
            check.assertEqual(
                git(target, "rev-list", "--count", latest + ".." + head), "2"
            )
            check.assertEqual(
                git(target, "rev-list", "--merges", latest + ".." + head), ""
            )
            check.assertEqual((target / "file.txt").read_text(), "".join(task_lines))
            check.assertEqual(git(target, "reflog", "show", "HEAD"), "")
            check.assertEqual(
                git(target, "log", "--reverse", "--format=%s", latest + ".." + head).splitlines(),
                [git(target, "show", "-s", "--format=%s", old_head + "^"), "second task commit"],
            )
            _, _, _, saved = wt.load(root, EXAMPLE_TASK_ID)
            check.assertEqual(
                (saved["tip"], saved["commit"], saved["validation_base"]),
                (head, head, latest),
            )
            check.assertNotIn("latestBaseSync", saved)
            if step == 1:
                old_commits = git(
                    target, "rev-list", "--reverse", state["start"] + ".." + old_head
                ).splitlines()
                forged_first = git(
                    target,
                    "commit-tree",
                    latest + "^{tree}",
                    "-p",
                    latest,
                    "-m",
                    "forged intermediate",
                )
                forged_last = git(
                    target,
                    "commit-tree",
                    head + "^{tree}",
                    "-p",
                    forged_first,
                    "-m",
                    "same final tree",
                )
                check.assertEqual(
                    git(target, "rev-parse", forged_last + "^{tree}"), expected_tree
                )
                with check.assertRaisesRegex(wt.Blocked, "intended replay"):
                    wt.verify_rebase_commits(
                        target,
                        old_commits,
                        [forged_first, forged_last],
                        state["start"],
                        latest,
                    )
            check.assertEqual(
                wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)["status"], "ok"
            )
            old_head = head
        git(root, "merge", "--ff-only", state["branch"])
        check.assertEqual(git(root, "rev-parse", "HEAD"), head)

    with fixture() as root:
        target, state = start_direct(root)
        (target / "file.txt").write_text("candidate\n")
        (root / "upstream1.txt").write_text("base 1\n")
        git(root, "add", "upstream1.txt")
        git(root, "commit", "-qm", "base 1")
        first_base = git(root, "rev-parse", "HEAD")
        with patch.object(
            wt, "git", side_effect=_bind_framework_callback(_advance_base_after_rebase, wt.git, root)
        ):
            result = wt.sync_latest_base(root, EXAMPLE_TASK_ID, first_base)
        latest = git(root, "rev-parse", "HEAD")
        check.assertEqual(result, {"status": "needs_sync", "base": latest})
        _, _, _, saved = wt.load(root, EXAMPLE_TASK_ID)
        candidate = git(target, "rev-parse", "HEAD")
        check.assertEqual((saved["tip"], saved["validation_base"]), (candidate, first_base))
        check.assertNotIn("latestBaseSync", saved)
        result = wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
        check.assertEqual(result["status"], "needs_validation")
        check.assertEqual(git(target, "rev-list", "--count", latest + "..HEAD"), "1")
        check.assertEqual(wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)["status"], "ok")
        check.assertEqual(git(target, "rev-parse", "HEAD"), result["candidate"])

    with fixture() as root:
        target, state = start_direct(root)
        (target / "file.txt").write_text("candidate\n")
        (root / "upstream.txt").write_text("base\n")
        git(root, "add", "upstream.txt")
        git(root, "commit", "-qm", "base")
        latest = git(root, "rev-parse", "HEAD")
        with patch.object(
            wt, "git", side_effect=_bind_framework_callback(_fail_rebase, wt.git)
        ):
            with check.assertRaisesRegex(wt.Blocked, "base rebase failed"):
                wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
        head = git(target, "rev-parse", "HEAD")
        with check.assertRaisesRegex(wt.Blocked, "outcome is unknown"):
            wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
        check.assertEqual(git(target, "rev-parse", "HEAD"), head)
        check.assertIn("latestBaseSync", wt.load(root, EXAMPLE_TASK_ID)[3])


@it_case
def check_latest_base_rejects_old_merge_history():
    check = TestCase()
    with fixture() as root:
        target, state = start(root, files=("file.txt", "upstream.txt"))
        (target / "file.txt").write_text("task\n")
        _, _, path, state = wt.load(root, EXAMPLE_TASK_ID)
        wt._prepare_commit(root, path, state, target, prepare_only=True)
        (root / "upstream.txt").write_text("base\n")
        git(root, "add", "upstream.txt")
        git(root, "commit", "-qm", "first base")
        git(target, "merge", "--no-ff", "--no-edit", git(root, "rev-parse", "HEAD"))
        head = git(target, "rev-parse", "HEAD")
        state.update(tip=head, commit=head, verified=True)
        wt.save(path, state)
        (root / "upstream2.txt").write_text("base 2\n")
        git(root, "add", "upstream2.txt")
        git(root, "commit", "-qm", "second base")
        with check.assertRaisesRegex(wt.Blocked, "not linear"):
            wt.sync_latest_base(root, EXAMPLE_TASK_ID, git(root, "rev-parse", "HEAD"))
        check.assertEqual(git(target, "rev-parse", "HEAD"), head)


@it_case
def check_latest_base_sync_retains_conflict():
    with fixture() as root:
        target, state = start(root)
        (target / "file.txt").write_text("candidate\n")
        (root / "file.txt").write_text("upstream\n")
        git(root, "add", "file.txt")
        git(root, "commit", "-qm", "conflicting base")
        latest = git(root, "rev-parse", "HEAD")
        with TestCase().assertRaises(wt.Blocked):
            wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
        assert (target / "file.txt").read_text() == "candidate\n"
        assert git(root, "rev-parse", "HEAD") == latest
        assert tasks.status((target / state["task_file"]).read_text()) == "running"


@it_case
def check_rewritten_base_replay_content():
    for scenario in ("different-lines", "same-change", "conflict", "interrupted"):
        with fixture() as root:
            original = "first\nmiddle\nlast\n"
            (root / "file.txt").write_text(original, encoding="utf-8")
            (root / "delete.txt").write_text("delete\n", encoding="utf-8")
            git(root, "add", ".")
            git(root, "commit", "-qm", "old base")
            if scenario == "interrupted":
                git(root, "config", "core.logAllRefUpdates", "false")
            target, state = start_direct(root, files=("file.txt", "new.txt", "delete.txt"))
            (target / "file.txt").write_text("task\nmiddle\nlast\n", encoding="utf-8")
            (target / "new.txt").write_text("new\n", encoding="utf-8")
            (target / "delete.txt").unlink()
            finish_contract(target, state)
            _, _, lifecycle, saved = wt.load(root, EXAMPLE_TASK_ID)
            wt._prepare_commit(root, lifecycle, saved, target, prepare_only=True)
            committed = git(target, "rev-parse", "HEAD")
            assert committed != state["start"]
            git(
                root,
                "commit",
                "--amend",
                "--no-edit",
                "--allow-empty",
                "-qm",
                "rewrite",
            )
            base_content = {
                "different-lines": "first\nmiddle\nbase\n",
                "same-change": "task\nmiddle\nlast\n",
                "conflict": "base\nmiddle\nlast\n",
                "interrupted": "first\nmiddle\nbase\n",
            }[scenario]
            (root / "file.txt").write_text(base_content, encoding="utf-8")
            git(root, "add", "file.txt")
            git(root, "commit", "-qm", "base change")
            latest = git(root, "rev-parse", "HEAD")
            if scenario == "conflict":
                with pytest.raises(wt.Blocked, match="conflict"):
                    wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
                assert (target / "file.txt").read_text(
                    encoding="utf-8"
                ) == "task\nmiddle\nlast\n"
                assert (target / "new.txt").read_text(encoding="utf-8") == "new\n"
                assert not (target / "delete.txt").exists()
                continue
            if scenario == "interrupted":
                with (
                    patch.object(
                        wt,
                        "git",
                        side_effect=_bind_framework_callback(
                            _interrupt_after_rebase, wt.git
                        ),
                    ),
                    pytest.raises(RuntimeError, match="simulated interruption"),
                ):
                    wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
                pending = wt.load(root, EXAMPLE_TASK_ID)[3]
                assert pending["latestBaseSync"]["head"] == pending["tip"] == committed
                assert git(target, "reflog", "show", "HEAD") == ""
                assert (target / "new.txt").read_text(encoding="utf-8") == "new\n"
                head = git(target, "rev-parse", "HEAD")
                with pytest.raises(wt.Blocked, match="outcome is unknown"):
                    wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
                assert git(target, "rev-parse", "HEAD") == head != committed
                task_file = target / state["task_file"]
                original_task = task_file.read_text()
                edited = original_task + "\nTask edited after interruption\n"
                task_file.write_text(edited)
                with pytest.raises(wt.Blocked, match="outcome is unknown"):
                    wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
                assert git(target, "rev-parse", "HEAD") == head
                assert task_file.read_text() == edited
                task_file.write_text(original_task)
                (target / "file.txt").write_text("unexpected candidate\n")
                git(target, "add", "file.txt")
                git(target, "commit", "-qm", "unexpected candidate")
                unexpected = git(target, "rev-parse", "HEAD")
                with pytest.raises(wt.Blocked, match="outcome is unknown"):
                    wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
                retained(root, target, state, latest)
                assert git(target, "rev-parse", "HEAD") == unexpected
                assert task_file.read_text() == original_task
                assert wt.load(root, EXAMPLE_TASK_ID)[3] == pending
                continue
            result = wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
            assert result["status"] == "needs_validation"
            expected = (
                "task\nmiddle\nbase\n"
                if scenario == "different-lines"
                else base_content
            )
            assert (target / "file.txt").read_text(encoding="utf-8") == expected
            assert (target / "new.txt").read_text(encoding="utf-8") == "new\n"
            assert not (target / "delete.txt").exists()
            assert git(target, "merge-base", "--is-ancestor", latest, "HEAD") == ""
            assert git(target, "diff", "--name-only", latest, "HEAD").splitlines() == (
                ["delete.txt", "file.txt", "new.txt"]
                if scenario == "different-lines"
                else ["delete.txt", "new.txt"]
            )


@it_case
def check_ordinary_rewritten_base_sync():
    for empty, conflict in ((False, False), (True, False), (False, True)):
        with fixture() as root:
            initial = git(root, "rev-parse", "HEAD")
            (root / "old.txt").write_text("old base\n")
            git(root, "add", "old.txt")
            git(root, "commit", "-qm", "old base")
            target, state = start(root, files=("file.txt", "new.txt"))
            if not empty:
                (target / "file.txt").write_text("task\n")
                (target / "new.txt").write_text("new task file\n")
            finish_contract(target, state)
            git(root, "reset", "--hard", initial)
            (root / "upstream.txt").write_text("rewritten\n")
            if conflict:
                (root / "file.txt").write_text("conflict\n")
            git(root, "add", ".")
            git(root, "commit", "-qm", "rewritten base")
            latest = git(root, "rev-parse", "HEAD")
            _, _, path, saved = wt.load(root, EXAMPLE_TASK_ID)
            with TestCase().assertRaises(wt.NeedsSync):
                wt._prepare_commit(root, path, saved, target)
            if conflict:
                with TestCase().assertRaises(wt.Blocked):
                    wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
                assert (target / "file.txt").read_text() == "task\n"
                assert target.exists()
                continue
            result = wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)
            assert result["status"] == ("ok" if empty else "needs_validation")
            assert (target / "upstream.txt").read_text() == "rewritten\n"
            assert not (target / "old.txt").exists()
            assert git(target, "rev-parse", "HEAD" if empty else "HEAD^") == latest
            if not empty:
                assert (target / "new.txt").read_text() == "new task file\n"
            result = cli(root, "finalize")
            assert result["cleaned"] and not target.exists()
            assert git(root, "rev-parse", "HEAD") == result["merged"]


@it_case
def check_base_advance_after_validation():
    with fixture() as root:
        (root / "framework").mkdir()
        (root / "framework/example.py").write_text("initial\n")
        git(root, "add", "framework/example.py")
        git(root, "commit", "-qm", "framework fixture")
        target, state = start(root, files=("framework/example.py",))
        (target / "framework/example.py").write_text("candidate\n")
        _, _, path, state = wt.load(root, EXAMPLE_TASK_ID)
        wt._prepare_commit(root, path, state, target, prepare_only=True)
        text = (target / state["task_file"]).read_text()
        candidate = wt.FinalCandidate(
            target,
            target,
            state["task_file"],
            text,
            state["start"],
            state["tip"],
            frozenset(),
            frozenset(),
        )
        (root / "upstream.txt").write_text("new\n")
        git(root, "add", "upstream.txt")
        git(root, "commit", "-qm", "base advanced")
        with TestCase().assertRaises(wt.NeedsSync):
            wt.merge_validated_candidate(wt._ValidatedCandidate(candidate, 0))
        with patch("sys.stdout", new_callable=io.StringIO) as notice:
            wt._integrate_model(root, EXAMPLE_TASK_ID)
        assert notice.getvalue().strip() == "NEEDS_SYNC=" + git(
            root, "rev-parse", "HEAD"
        )
        assert tasks.status((target / state["task_file"]).read_text()) == "running"
        assert git(target, "rev-parse", "HEAD") == state["tip"]


@it_case
def check_sync_base_preserves_candidate():
    with fixture() as root:
        target, state = start(root, files=("file.txt",))
        old = state["start"]
        (root / "file.txt").write_text("upstream\n")
        (root / "upstream.txt").write_text("inherited\n")
        git(root, "add", ".")
        git(root, "commit", "-qm", "reviewed upstream")
        latest = git(root, "rev-parse", "HEAD")
        (target / "file.txt").write_text("upstream\nreviewed candidate\n")
        saved = wt.sync_base(target, EXAMPLE_TASK_ID, latest)
        assert (
            saved["start"] == old and saved["tip"] == saved["validation_base"] == latest
        )
        assert saved["commit"] is None and git(target, "rev-parse", "HEAD") == latest
        assert (target / "file.txt").read_text() == "upstream\nreviewed candidate\n"
        assert (target / "upstream.txt").read_text() == "inherited\n"
        assert tasks.status((target / state["task_file"]).read_text()) == "running"
        finish_contract(target, state)
        assert cli(root, "finalize")["cleaned"]


@it_case
def check_unpublished_pr_intent_base_sync_preserves_candidate():
    with fixture() as root:
        target, state = start(root, files=("file.txt",))
        old = state["start"]
        (target / "file.txt").write_text("candidate\n")
        (root / "upstream.txt").write_text("reviewed upstream\n")
        git(root, "add", "upstream.txt")
        git(root, "commit", "-qm", "reviewed upstream")
        latest = git(root, "rev-parse", "HEAD")
        with patch.object(
            wt, "_finalize", return_value={"status": "needs_sync", "base": latest}
        ):
            assert pr.finalize(root, EXAMPLE_TASK_ID)["status"] == "needs_sync"
        _, _, path, before = wt.load(root, EXAMPLE_TASK_ID)
        assert before["integrationMode"] == "pr" and "prPublication" not in before
        with pr.publication_lock(path), pytest.raises(wt.Blocked, match="busy"):
            wt.sync_base(root, EXAMPLE_TASK_ID, latest)
        saved = wt.sync_base(root, EXAMPLE_TASK_ID, latest)
        assert saved["integrationMode"] == "pr" and "prPublication" not in saved
        assert (
            saved["start"] == old and saved["tip"] == saved["validation_base"] == latest
        )
        assert saved["commit"] is None and not saved["verified"]
        assert (target / "file.txt").read_text() == "candidate\n"
        assert (target / "upstream.txt").read_text() == "reviewed upstream\n"
        assert tasks.status((target / state["task_file"]).read_text()) == "running"

    for key in (
        "prPublication",
        "prUpdate",
        "githubMerged",
        "verified",
        "latestBaseSync",
        "setup-lock",
        "python_setup",
    ):
        with fixture() as root:
            target, _ = start(root, files=("file.txt",))
            (target / "file.txt").write_text("candidate\n")
            _, _, path, state = wt.load(root, EXAMPLE_TASK_ID)
            state["integrationMode"] = "pr"
            if key == "setup-lock":
                path.with_suffix(".setup-lock").mkdir()
            else:
                state[key] = (
                    {}
                    if key in {"prPublication", "prUpdate", "githubMerged"}
                    else {"status": "failed"}
                    if key == "python_setup"
                    else True
                )
            wt.save(path, state)
            before = path.read_bytes()
            with pytest.raises(wt.Blocked, match="PR Task intent is immutable"):
                wt.sync_base(root, EXAMPLE_TASK_ID, git(root, "rev-parse", "HEAD"))
            assert (
                path.read_bytes() == before
                and (target / "file.txt").read_text() == "candidate\n"
            )


@it_case
def check_success_and_empty():
    for case in ("pass", "settings", "nonpython", "ruff", "head", "config", "environment"):
        _check_python_quality_publication("local", case)
    for empty in (False, True):
        with fixture() as root:
            before = git(root, "rev-parse", "HEAD")
            target, state = start(root, files=("file.txt", "追加 file.txt"))
            if not empty:
                (target / "file.txt").write_text("task\n", encoding="utf-8")
                (target / "追加 file.txt").write_text("new\n", encoding="utf-8")
            else:
                (target / "file.txt").write_text("staged, then canceled\n")
                git(target, "add", "file.txt")
                (target / "file.txt").write_text("original\n")
            finish_contract(target, state)
            wt.integration_task(target, state)
            result = cli(
                target, "finalize"
            )  # CLI uses the task cwd, not the helper's location.
            assert result["cleaned"]
            assert not wt.branch_exists(root, state["branch"])
            assert git(root, "status", "--porcelain") == ""
            assert git(root, "rev-list", "--count", "HEAD") == ("1" if empty else "2")
            assert bool(result["commit"]) != empty
            if empty:
                assert git(root, "rev-parse", "HEAD") == before
            else:
                assert (root / "file.txt").read_text() == "task\n"
                assert (root / "追加 file.txt").read_text() == "new\n"
                assert (
                    git(root, "log", "-1", "--format=%s")
                    == "task(example-000000): completed task"
                )
                assert not wt.paths(root, "ls-files", "-z", "tasks")
    with fixture() as root:
        target, state = start(root)
        task_path = target / state["task_file"]
        text = task_path.read_text(encoding="utf-8").replace(
            "- Task type: `governance`",
            "- Task type: `infrastructure`\n- Infrastructure phase: `deploy`",
        )
        task_path.write_text(tasks.set_status(text, "completed"), encoding="utf-8")
        (target / "file.txt").write_text("deploy result\n", encoding="utf-8")
        result = cli(target, "finalize")
        assert result["cleaned"] and result["merged"] == result["commit"]
        assert (root / "file.txt").read_text(encoding="utf-8") == "deploy result\n"
    print("Normal/zero-change lifecycle: PASS")


@it_case
def check_finalize_line_endings():
    check = TestCase()
    content = b"task\r\n"
    with fixture() as root:
        rules = "blank-at-eol,blank-at-eof,space-before-tab"
        git(root, "config", "core.whitespace", rules)
        target, state = start(root)
        (target / "file.txt").write_bytes(content)
        finish_contract(target, state)
        result = cli(root, "finalize")
        check.assertTrue(result["cleaned"])
        check.assertEqual((root / "file.txt").read_bytes(), content)
        check.assertEqual(git(root, "config", "core.whitespace"), rules)


@it_case
def check_same_name_creates_distinct_task_ids():
    with fixture() as root:
        first = cli(root, "create", "same-name", suffix=0)
        target = Path(first["worktree"])
        (target / "file.txt").write_text("keep earlier work\n", encoding="utf-8")
        second = cli(target, "create", "same-name")
        assert first["task_id"] == "same-name-000000"
        assert second["task_name"] == first["task_name"] == "same-name"
        assert second["task_id"] != first["task_id"]
        suffix = second["task_id"].removeprefix("same-name-")
        assert len(suffix) == 6 and suffix.isascii() and suffix.isdecimal()
        for state in (first, second):
            identity = state["task_id"]
            checkout = Path(state["worktree"])
            assert checkout == root / ".worktrees" / identity
            assert state["task_file"] == f"tasks/{identity}.md"
            assert state["branch"] == f"codex/worktree/{identity}"
            assert wt.repository(checkout) == (checkout, root / ".git", root)
        assert wt.repository(root) == (root, root / ".git", root)
        assert (target / "file.txt").read_text() == "keep earlier work\n"


    with fixture() as root:
        stale = root / ".worktrees/same-name-000000"
        git(root, "worktree", "add", "--detach", str(stale), "HEAD")
        saved = stale.with_name("saved-stale")
        stale.rename(saved)
        registration = root / ".git/worktrees/same-name-000000/gitdir"
        before = registration.read_bytes()
        with (
            patch.object(wt.secrets, "randbelow", side_effect=[0, 42]),
            patch.object(wt.python_env, "setup", return_value={"status": "ready"}),
        ):
            created = wt.create(root, "same-name")
        assert created["task_id"] == "same-name-000042"
        assert registration.read_bytes() == before and saved.is_dir()
        assert not wt.branch_exists(root, "codex/worktree/same-name-000000")


@it_case
def check_metadata_storage():
    with fixture() as root:
        target, first = start(root, "one")
        other, second = start(target, "two")
        directory = root / ".worktrees/.blueprint"
        path = directory / f"tasks/{first['task_id']}.json"
        sibling = directory / f"tasks/{second['task_id']}.json"
        assert wt.load(target, first["task_id"])[2] == path
        assert wt.load(other, first["task_id"])[2] == path
        assert json.loads(path.read_text(encoding="utf-8"))["worktree"] == str(target)
        assert sibling.is_file()
        with wt.lifecycle_lock(root):
            lock = directory / "lifecycle.lock"
            assert lock.is_dir()
        cli(other, "setup", first["task_id"])
        sibling_before = sibling.read_bytes()
        finish_contract(target, first)
        assert cli(target, "finalize", first["task_id"])["cleaned"]
        assert sibling.read_bytes() == sibling_before and other.is_dir()
        cli(root, "setup", second["task_id"])
        finish_contract(other, second)
        assert cli(root, "finalize", second["task_id"])["cleaned"]
        assert directory.is_dir()


@it_case
def check_normal_model_final_candidate():
    for base_change in ("advance", "rewrite", "same-tree"):
        _check_normal_model_final_candidate(base_change)


def _callback_normal_model_candidate(root, options, *, final_candidate):
    assert tasks.status((root / final_candidate.task_file).read_text()) == "running"
    with tasks.selected_task(root, final_candidate.task_file):
        require_import_changes(
            root, final_candidate.changed_paths, final_candidate=final_candidate
        )
    return 0


def _check_normal_model_final_candidate(base_change="advance"):
    relative = "model/stg/cde/service-a.properties"
    with fixture() as root:
        dependency_fixture(root)
        git(root, "add", "model", "project.json")
        git(root, "commit", "-qm", "Model fixture")
        target, state = start(root, files=(relative,))
        task = target / state["task_file"]
        text = (
            task.read_text()
            .replace("`governance`", "`design`")
            .replace(
                "- Task status:",
                "- Workflow: `update`\n- AWS API execution: `forbidden`\n- deploy/apply: `forbidden`\n- Task status:",
            )
            .replace("- `framework`", "- `stg/cde/service-a`\n- `stg/cde/service-b`")
        )
        invalid = text.replace("- deploy/apply:", "- Deploy/apply:")
        task.write_text(invalid)
        source = target / relative
        source.write_text(source.read_text() + "\n# ordinary correction\n")
        base_head = git(root, "rev-parse", "HEAD")
        task_head = git(target, "rev-parse", "HEAD")
        with TestCase().assertRaisesRegex(
            wt.Blocked, "Model-only Task contract invalid"
        ):
            wt._finalize(root, EXAMPLE_TASK_ID)
        assert git(root, "rev-parse", "HEAD") == base_head
        assert git(target, "rev-parse", "HEAD") == task_head
        assert task.read_text() == invalid and tasks.status(invalid) == "running"
        assert target.is_dir()
        task.write_text(text)
        task_contract_runtime.refresh(target, state["task_file"])
        _, _, lifecycle, saved = wt.load(root, EXAMPLE_TASK_ID)
        wt._prepare_commit(root, lifecycle, saved, target, prepare_only=True)
        candidate = git(target, "rev-parse", "HEAD")
        for _ in range(2):
            result = wt.sync_latest_base(root, EXAMPLE_TASK_ID, base_head)
            assert result["status"] == "ok" and result["candidate"] == candidate
            assert git(target, "rev-parse", "HEAD") == candidate
        source.write_text(source.read_text() + "# additional correction\n")
        assert (
            wt.sync_latest_base(root, EXAMPLE_TASK_ID, base_head)["status"]
            == "needs_validation"
        )
        (target / "file.txt").write_text("outside scope\n")
        with pytest.raises(wt.Blocked):
            wt.sync_latest_base(root, EXAMPLE_TASK_ID, base_head)
        with pytest.raises(
            wt.Blocked, match="outside the exact task contract.*file.txt"
        ):
            wt.prepare_integration(root, EXAMPLE_TASK_ID)
        (target / "file.txt").write_text("original\n")
        source.write_text(source.read_text() + "# committed correction\n")
        git(target, "add", relative)
        git(target, "commit", "-qm", "additional Task correction")
        assert git(target, "rev-parse", "HEAD") != saved["tip"]
        committed = git(target, "rev-parse", "HEAD")
        result = wt.sync_latest_base(root, EXAMPLE_TASK_ID, base_head)
        assert result["status"] == "needs_validation" and result["candidate"] == committed
        assert wt.sync_latest_base(root, EXAMPLE_TASK_ID, base_head)["status"] == "ok"
        source.write_text(source.read_text() + "# uncommitted correction\n")
        if base_change != "advance":
            git(root, "commit", "--amend", "-qm", "rewritten Model base")
        if base_change != "same-tree":
            (root / "upstream.txt").write_text("latest\n")
            git(root, "add", "upstream.txt")
            git(root, "commit", "-qm", "advance base")
        latest = git(root, "rev-parse", "HEAD")
        with mapping_alias(SCRIPT.parents[2], target):
            with TestCase().assertRaises(wt.NeedsSync):
                wt.prepare_integration(root, EXAMPLE_TASK_ID)
            assert (
                wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)["status"]
                == "needs_validation"
            )
            candidate = wt.prepare_integration(root, EXAMPLE_TASK_ID)
            assert candidate.base_commit == latest
            assert (
                "# committed correction\n# uncommitted correction\n"
                in source.read_text()
            )
            assert wt.task_start_commit(target, state["task_file"]) == latest
            assert wt.committed_task_paths(target, state["task_file"]) == {relative}
            assert tasks.final_model_task(
                text, wt.integration_changed_paths(target, state["task_file"])
            )
            validate = _callback_normal_model_candidate
            with pytest.raises(wt.Blocked, match="validation failed"):
                wt.merge_validated_candidate(wt._ValidatedCandidate(candidate, 1))
            with patch.object(loop, "run_loop", side_effect=validate) as checked:
                result = wt.validate_final_candidate(candidate)
                checked.assert_called_once()
            assert (
                wt.merge_validated_candidate(result)["merged"]
                == candidate.candidate_head
            )
            assert tasks.status(task.read_text()) == "completed"
            assert git(root, "rev-parse", "HEAD") == candidate.candidate_head
            assert wt.cleanup(root, EXAMPLE_TASK_ID)["cleaned"]


@it_case
def check_registered_normal_model_guard():
    relative = "model/dev/123456789012/iam.properties"
    design_path = "docs/designs/dev/123456789012/iam.md"
    with fixture() as root:
        source = SCRIPT.parents[2]
        loop_checks.make_project_fixture(source, root)
        loop_checks.populate("generated_policy", root)
        parameters = root / "infra/cloudformation/parameters/dev/123456789012"
        parameters.mkdir(parents=True)
        for directory in (parameters, root / "tests/scenarios", root / "tests/results"):
            (directory / ".gitkeep").touch()
        shutil.copytree(source / ".agents", root / ".agents")
        # Requirements select local definitions, so provision the complete Framework.
        shutil.copytree(
            Path(wt.__file__).resolve().parents[2],
            root / "framework",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        requirements = root / wt.python_env.REQUIREMENTS
        requirements.write_text("", encoding="utf-8")
        (root / ".gitignore").write_text((root / ".gitignore").read_text() + ".venv/\n")
        git(root, "add", ".")
        git(root, "commit", "-qm", "synthetic runtime fixture")
        target, state = start(root, files=(relative, design_path))
        contract_path = target / state["task_file"]
        text = (
            contract_path.read_text()
            .replace("`governance`", "`design`")
            .replace(
                "- Task status:",
                "- Workflow: `update`\n- AWS API execution: `forbidden`\n- deploy/apply: `forbidden`\n- Task status:",
            )
            .replace("- `framework`", "- `dev/123456789012/iam`")
            .replace(
                "## Acceptance checks\n",
                "## Acceptance checks\n- [R1] `check:framework.policy-tables`\n",
            )
        )
        contract_path.write_text(text)
        directory = wt.python_env.shared_directory(root)
        directory.mkdir()
        (directory / ".blueprint-owner").write_text(str(directory))
        venv.EnvBuilder(with_pip=False).create(directory)
        interpreter = wt.python_env.python_path(directory)
        site = subprocess.run(
            [
                str(interpreter),
                "-c",
                'import sysconfig; print(sysconfig.get_path("purelib"))',
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        # Reuse installed test dependencies offline; the fixture never invokes pip/setup.
        Path(site, "fixture-dependencies.pth").write_text(
            "\n".join(p for p in sys.path if p.endswith("site-packages")) + "\n"
        )
        probe = root.parent / "guard-probe.json"
        Path(site, "guard_probe.py").write_text(
            """import sys, json, atexit, os
from pathlib import Path
counts = {}
def profile(frame, event, arg):
    if event != 'call': return
    name, file = frame.f_code.co_name, Path(frame.f_code.co_filename).name
    if file in ('references.py', 'sources.py') and name in ('usages', '_read_model', 'raw_model'):
        assert sys.modules['utils.input_cache'].memo_table() is not None
        counts[name] = counts.get(name, 0) + 1
    if (file == 'sync_runtime.py' and name in ('compare_generation', 'prepare_generation')
            or file == 'change.py' and name == 'validate_plan'
            or file == 'render.py' and name in ('generate_markdown', 'generate_files')):
        counts[name] = counts.get(name, 0) + 1
sys.setprofile(profile)
atexit.register(lambda: Path(os.environ['GUARD_PROBE']).write_text(json.dumps(counts)))
""",
            encoding="utf-8",
        )
        Path(site, "guard-probe.pth").write_text(
            "import guard_probe\n", encoding="utf-8"
        )
        (directory / ".blueprint-ready").write_text(str(directory))
        (directory / wt.python_env.APPLIED).write_text(
            wt.python_env.hashlib.sha256(requirements.read_bytes()).hexdigest(),
            encoding="utf-8",
        )
        state["python_setup"] = dict(
            status="ready",
            kind="shared",
            installed=False,
            interpreter=str(interpreter),
            bin=str(interpreter.parent),
        )
        _, _, state_path, _ = wt.load(root, EXAMPLE_TASK_ID)
        wt.save(state_path, state)
        model = target / relative
        values = dict(load_model(model).authoritative)
        values["display.resource.001.comment"] = "実行権限の説明を更新"
        write_model(model, values)
        design = target / design_path
        design.write_text(
            loop_checks.markdown_for(design, load_model(model).values, target),
            encoding="utf-8",
        )
        design.write_text(loop_checks.rendered_design(design), encoding="utf-8")
        finish_contract(target, state)
        environment = {
            **os.environ,
            "BLUEPRINT_TASK_FILE": "tasks/foreign.md",
            "GUARD_PROBE": str(probe),
        }
        parent = [
            sys.executable,
            "-S",
            "-B",
            "-c",
            "import sys, importlib.util; "
            'assert importlib.util.find_spec("pystache") is None; '
            "sys.path.insert(0, sys.argv.pop(1)); "
            "from worktree import worktree_task; raise SystemExit(worktree_task.main())",
            str(SCRIPT.parent),
            "finalize",
            "--repository-root",
            str(root),
            "--task-id",
            EXAMPLE_TASK_ID,
        ]
        result = subprocess.run(
            parent,
            cwd=root,
            env=environment,
            capture_output=True,
            text=True,
            timeout=60,
        )
        response = json.loads(result.stdout)
        assert result.returncode == 0, response
        assert response["cleaned"] and response["merged"]
        counts = json.loads(probe.read_text())
        assert counts["validate_plan"] >= 1 and counts["raw_model"] >= 1, counts
        assert counts.get("compare_generation", 0) == 0, counts
        assert counts.get("prepare_generation", 0) == 0, counts
        assert counts.get("generate_markdown", 0) == 0, counts
        assert counts.get("generate_files", 0) == 0, counts
        assert not target.exists()
        assert wt.python_env.shared_ready(directory)
        assert "実行権限の説明を更新" in (root / relative).read_text(encoding="utf-8")
    print(
        "Ordinary Model guard in registered shared venv with dependency-free parent: PASS"
    )


class PRGitHub:
    """Offline gh responses, with real Git publication to a private bare repository."""

    url = "https://github.com/fixture/repository.git"

    def __init__(self, root, state):
        self.root, self.state = root, state
        self.remote = root.parent / "remote.git"
        git(
            root,
            "clone",
            "--bare",
            "--quiet",
            "--single-branch",
            "--branch",
            state["base"],
            str(root),
            str(self.remote),
        )
        git(root, "remote", "add", "origin", self.url)
        git(Path(state["worktree"]), "remote", "get-url", "origin")
        self.real_git, self.real_run = wt.git, subprocess.run
        self.pr, self.created = None, 0
        self.validations = []

    def git(self, root, *args, **kwargs):
        if "push" in args:
            assert not any(str(arg).startswith("--force") for arg in args)
        return self.real_git(
            root,
            *(str(self.remote) if arg == self.url else arg for arg in args),
            **kwargs,
        )

    def child(self, command, **kwargs):
        if (
            command[0] == str(sys.executable)
            and "-c" in command
            and (
                "from worktree.worktree_task import _integrate_model"
                in command[command.index("-c") + 1]
                or "from worktree.worktree_pr import validate_update"
                in command[command.index("-c") + 1]
            )
        ):
            if (
                "from worktree.worktree_pr import validate_update"
                in command[command.index("-c") + 1]
            ):
                try:
                    pr.validate_update(self.root, self.state["task_id"])
                except wt.Blocked as error:
                    return subprocess.CompletedProcess(command, 1, "", str(error))
            else:
                wt._integrate_model(self.root, self.state["task_id"])
            return subprocess.CompletedProcess(command, 0, "", "")
        return self.real_run(command, **kwargs)

    def validate_update_snapshot(
        self, interpreter, environment, snapshot, task_file, base, head
    ):
        assert git(snapshot, "merge-base", "--is-ancestor", base, head) == ""
        self.validations.append(head)
        return subprocess.CompletedProcess([], 0, "", "")

    def validate(self, root, options, *, final_candidate):
        assert not (self.root / ".worktrees/.blueprint/lifecycle.lock").exists()
        self.validations.append(final_candidate.candidate_head)
        return 0

    def gh(self, target, host, *args):
        assert not (self.root / ".worktrees/.blueprint/lifecycle.lock").exists()
        assert wt.state_path(self.root, self.state["task_id"]).with_suffix(".pr-lock").is_file()
        assert host == "github.com"
        if args[:2] == ("auth", "status"):
            return ""
        if args[:2] == ("repo", "view"):
            return json.dumps(
                dict(
                    url="https://github.com/fixture/repository",
                    nameWithOwner="fixture/repository",
                    viewerPermission="WRITE",
                )
            )
        if args[0] == "api":
            return json.dumps(
                {
                    "commit": {
                        "sha": git(
                            self.remote, "rev-parse", "refs/heads/" + self.state["base"]
                        )
                    }
                }
            )
        if args[:2] == ("pr", "list"):
            return json.dumps([self.pr] if self.pr else [])
        if args[:2] == ("pr", "view"):
            if self.pr and self.pr["state"] != "MERGED":
                self.pr["headRefOid"] = git(
                    self.remote, "rev-parse", "refs/heads/" + self.state["branch"]
                )
            return json.dumps(self.pr)
        if args[:2] == ("pr", "ready"):
            self.pr["isDraft"] = "--undo" in args
            return ""
        if args[:2] == ("pr", "close"):
            self.pr["state"] = "CLOSED"
            return ""
        if args[:2] == ("pr", "merge"):
            assert "--delete-branch" not in args
            assert args[args.index("--match-head-commit") + 1] == self.pr["headRefOid"]
            self.pr["state"] = "MERGED"
            # Squash/rebase merge result deliberately differs from the public candidate.
            self.pr["mergeCommit"] = {"oid": "a" * 40}
            return ""
        assert args[:2] == ("pr", "create"), args
        body = Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8")
        assert EXAMPLE_TASK_ID in body and "Required changes" in body
        self.created += 1
        assert self.created == 1
        self.pr = dict(
            number=7,
            url="https://github.com/fixture/repository/pull/7",
            state="OPEN",
            baseRefName=self.state["base"],
            headRefName=self.state["branch"],
            headRefOid=git(
                self.remote, "rev-parse", "refs/heads/" + self.state["branch"]
            ),
            isCrossRepository=False,
            isDraft="--draft" in args,
        )
        return self.pr["url"] + "\n"


def _quality_subprocess(remote, target, case, calls, command, **kwargs):
    result = remote.child(command, **kwargs)
    if command[-1] != "framework/scripts/python_quality.py":
        return result
    calls.append(result)
    if case == "head":
        git(target, "commit", "--allow-empty", "-qm", "change HEAD after quality")
    if case == "config":
        with (target / "pyproject.toml").open("a", encoding="utf-8") as config:
            config.write("\n# changed after quality\n")
    return result


def _check_python_quality_publication(route, case):
    contents = {
        "ruff": "import unused_module\n",
        "structure": "def outer():\n    def inner():\n        pass\n    inner()\n",
    }
    with fixture() as root:
        scripts = root / "framework/scripts"
        scripts.mkdir(parents=True)
        for name in ("python_quality.py", "python_structure.py", "requirements.txt"):
            shutil.copyfile(SCRIPT.parent / name, scripts / name)
        shutil.copyfile(SCRIPT.parents[2] / "pyproject.toml", root / "pyproject.toml")
        git(root, "add", ".")
        git(root, "commit", "-qm", "quality fixture")
        relative = "framework/scripts/candidate.py"
        if case == "nonpython":
            files = ("file.txt",)
        elif case == "settings":
            files = ("pyproject.toml", "file.txt")
        elif route == "initial":
            files = (relative,)
        else:
            files = (relative, "file.txt")
        target, state = start_direct(root, files=files)
        candidate = target / files[0]
        base = state["start"]
        content = "VALUE = 1\n" if route == "update" else contents.get(case, "VALUE = 2\n")
        if case == "settings":
            content = candidate.read_text(encoding="utf-8") + "\n# quality config change\n"
        candidate.write_text(content, encoding="utf-8")
        finish_contract(target, state)
        remote = PRGitHub(root, state)
        env = wt.python_env.environment(Path(sys.prefix))
        selected = (Path(sys.executable), env)
        calls = []
        with (
            patch.object(wt, "git", side_effect=remote.git),
            patch.object(pr, "gh", side_effect=remote.gh),
            patch.object(wt.python_env, "runtime", return_value=selected),
            patch.object(
                wt.python_env, "quality_environment", return_value=(*selected, ()),
                side_effect=ValueError("registered Python unavailable") if case == "environment" else None,
            ),
            patch.object(
                subprocess, "run",
                side_effect=_bind_framework_callback(_quality_subprocess, remote, target, case, calls),
            ),
            patch.object(pr, "validate_snapshot", side_effect=remote.validate_update_snapshot),
            patch.object(loop, "run_loop", side_effect=remote.validate),
            patch.object(pr, "push_candidate", wraps=pr.push_candidate) as push,
        ):
            if route == "update":
                initial = wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)["tip"]
                assert len(calls) == 1 and calls[0].returncode == 0
                candidate.write_text(contents[case], encoding="utf-8")
                calls.clear()
                push.reset_mock()
                publish = _bind_framework_callback(pr.update, root, EXAMPLE_TASK_ID)
            else:
                publish = _bind_framework_callback(
                    wt.finalize, root, EXAMPLE_TASK_ID, create_pr=route == "initial"
                )
            if case in {"pass", "settings", "nonpython"}:
                assert publish()["cleaned"]
                assert len(calls) == int(case != "nonpython")
                assert (root / files[0]).read_text(encoding="utf-8") == content
                return

            expected = {
                "ruff": "Python Quality failed",
                "structure": "Python Quality failed",
                "head": "candidate or Task changed",
                "config": "candidate or Task changed",
                "environment": "registered Python unavailable",
            }
            with pytest.raises(ValueError, match=expected[case]) as stopped:
                publish()
            retained(root, target, state, base)
            push.assert_not_called()
            saved = wt.load(root, EXAMPLE_TASK_ID)[3]
            assert not saved["merged"]
            pending = "prUpdate" if route == "update" else "prPublication"
            assert "pushIntent" not in saved.get(pending, {})
            if route == "update":
                assert git(remote.remote, "rev-parse", state["branch"]) == initial
                assert saved["prUpdate"]["status"] == "PREPARED"
            if route != "local":
                candidate.write_text("VALUE = 2\n", encoding="utf-8")
                assert publish()["prPublication"]["status"] == "OPEN"
                push.assert_called_once()
            if case in contents:
                output = stopped.value.diagnostics["stdout"]
                assert "candidate.py:" in output
                assert ("F401" if case == "ruff" else "nested-function") in output
            assert len(calls) == (2 if route != "local" else int(case != "environment"))
            if case in {"head", "config"}:
                assert calls[0].returncode == 0



def _push_with_base_advance(advance, scenario, original_push, target, publication):
    if advance == "during":
        root = scenario.root
        base = git(root, "rev-parse", "HEAD")
        newer = git(root, "commit-tree", base + "^{tree}", "-p", base, "-m", "advance during publication")
        git(root, "push", str(scenario.remote.remote), f"{newer}:refs/heads/{scenario.state['base']}")
    original_push(target, publication)


def _check_pr_creation_with_advancing_base():
    for advance in ("during", "conflict", "rewritten", "same-change", "different-lines"):
        with fixture() as root:
            relative = (
                "file.txt"
                if advance in {"same-change", "different-lines"}
                else "framework/scripts/candidate.txt"
            )
            target, state = start_direct(root, files=(relative,))
            source = target / relative
            source.parent.mkdir(parents=True, exist_ok=True)
            content = (
                "original\ntask\n" if advance == "different-lines" else "candidate\n"
            )
            source.write_text(content, encoding="utf-8")
            if advance in {"same-change", "different-lines"}:
                finish_contract(target, state)
            remote = PRGitHub(root, state)
            scenario = PRUpdateScenario(root, state, remote, "creation")
            if advance == "rewritten":
                selected = pr.select(root, EXAMPLE_TASK_ID)
                assert selected["integrationMode"] == "pr"
            if advance == "rewritten":
                git(
                    root,
                    "commit",
                    "--amend",
                    "--no-edit",
                    "--allow-empty",
                    "-qm",
                    "rewritten base",
                )
                assert (
                    wt.task_start_commit(target, state["task_file"]) == state["start"]
                )
                validation = TaskValidation(
                    target, Findings(target), contract_file=state["task_file"]
                )
                assert validation.final_paths() == {relative}
            elif advance in {"same-change", "different-lines"}:
                (root / relative).write_text(
                    content if advance == "same-change" else "base\noriginal\n",
                    encoding="utf-8",
                )
                git(root, "add", relative)
                git(root, "commit", "-qm", "base change")
            elif advance == "conflict":
                scenario.advance(relative, "conflicting base\n")
            local_base = git(root, "rev-parse", "HEAD")
            with (
                patch.object(wt, "git", side_effect=remote.git),
                patch.object(pr, "gh", side_effect=remote.gh),
                patch.object(
                    wt,
                    "base_worktree",
                    side_effect=AssertionError("PR must not inspect base worktree"),
                ),
                patch.object(
                    wt.python_env,
                    "runtime",
                    return_value=(
                        Path(sys.executable),
                        wt.python_env.environment(Path(sys.prefix)),
                    ),
                ),
                patch.object(subprocess, "run", side_effect=remote.child),
                patch.object(loop, "run_loop", side_effect=remote.validate),
                patch.object(
                    pr,
                    "push_candidate",
                    side_effect=_bind_framework_callback(
                        _push_with_base_advance, advance, scenario, pr.push_candidate
                    ),
                ),
            ):
                result = wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)
                assert result["prPublication"]["number"] == 7
                assert (
                    git(target, "merge-base", state["start"], result["tip"])
                    == state["start"]
                )
                if advance == "during":
                    assert wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)[
                        "prPublication"
                    ]["number"] == 7
                assert remote.created == 1
                retained(root, target, state, local_base)
                assert git(remote.remote, "rev-parse", "refs/heads/" + state["branch"]) == result["tip"]
                remote_base = git(remote.remote, "rev-parse", "refs/heads/" + state["base"])
                assert (remote_base != state["start"]) == (advance in {"during", "conflict"})
                assert git(target, "show", f"HEAD:{relative}") == content.rstrip("\n")


@it_case
def check_pr_publication():
    _check_python_quality_publication("initial", "structure")
    _check_pr_creation_with_advancing_base()
    for framework in (False, True):
        with fixture(branch="release") as root:
            git(root, "config", "blueprint.baseBranch", "release")
            relative = "framework/scripts/candidate.txt" if framework else "file.txt"
            target, state = start(root, files=(relative,))
            source = target / relative
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text("PR candidate\n", encoding="utf-8")
            if not framework:
                finish_contract(target, state)
            base = git(root, "rev-parse", "HEAD")
            remote = PRGitHub(root, state)
            with (
                patch.object(wt, "git", side_effect=remote.git),
                patch.object(pr, "gh", side_effect=remote.gh),
                patch.object(
                    wt.python_env,
                    "runtime",
                    return_value=(
                        Path(sys.executable),
                        wt.python_env.environment(Path(sys.prefix)),
                    ),
                ),
                patch.object(subprocess, "run", side_effect=remote.child),
                patch.object(loop, "run_loop", side_effect=remote.validate),
            ):
                with patch.object(
                    sys,
                    "argv",
                    [
                        "worktree_task.py",
                        "finalize",
                        "--repository-root",
                        str(root),
                        "--task-id",
                        EXAMPLE_TASK_ID,
                        "--create-pr",
                    ],
                ):
                    with patch("sys.stdout", new_callable=io.StringIO) as output:
                        code = wt.main()
                        assert code == 0, output.getvalue()
                    published = json.loads(output.getvalue())
                assert (
                    published["status"] == "ok"
                    and published["prPublication"]["prState"] == "OPEN"
                )
                assert (
                    published["merged"] is None
                    and published["prPublication"]["number"] == 7
                )
                assert remote.created == 1
                assert len(remote.validations) == int(framework)
                assert tasks.status((target / state["task_file"]).read_text()) == "completed"
                assert (
                    wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)["prPublication"]["url"]
                    == remote.pr["url"]
                )
                assert remote.created == 1 and len(remote.validations) == int(framework)
                retained(root, target, state, base)
                assert (
                    git(remote.remote, "rev-parse", "refs/heads/" + state["base"])
                    == base
                )
                assert (
                    git(remote.remote, "rev-parse", "refs/heads/" + state["branch"])
                    == published["tip"]
                )
                assert git(root, "status", "--porcelain") == ""


@it_case
def check_explicit_disposal_and_orphans():
    for status in ("running", "suspend", "completed"):
        with fixture() as root:
            target, state = start(root)
            peer, peer_state = start(root, "other")
            peer_path = wt.load(root, peer_state["task_id"])[2]
            peer_before = peer_path.read_bytes()
            (target / "file.txt").write_text("unmerged commit\n", encoding="utf-8")
            git(target, "add", "file.txt")
            git(target, "commit", "-qm", "review change")
            if status == "suspend":
                tasks.suspend(target, state["task_file"], "unfinished Task")
            elif status == "completed":
                finish_contract(target, state)
            (target / "file.txt").write_text("dirty\n", encoding="utf-8")
            (target / "untracked.txt").write_text("discard\n", encoding="utf-8")
            (target / "secret.bin").write_bytes(b"ignored discard")
            shared_marker = wt.python_env.shared_directory(root) / "keep.txt"
            shared_marker.parent.mkdir(parents=True, exist_ok=True)
            shared_marker.write_text("shared environment", encoding="utf-8")
            before = git(root, "rev-parse", "HEAD")
            result = cli(root, "cleanup")
            assert result["cleaned"] and not any(
                result["cleanup"]["remaining"].values()
            )
            assert peer.exists() and peer_path.read_bytes() == peer_before
            assert shared_marker.read_text(encoding="utf-8") == "shared environment"
            assert git(root, "rev-parse", "HEAD") == before
            git(root, "branch", "codex/worktree/orphan")
            assert not wt.delete_branch(root, "codex/worktree/orphan")[
                "remaining_branch"
            ]
            in_use = "codex/worktree/in-use"
            git(root, "worktree", "add", "-b", in_use, str(root / ".worktrees/in-use"))
            with pytest.raises(wt.Blocked, match="used by worktree|checked out"):
                wt.delete_branch(root, in_use)
            assert wt.branch_exists(root, in_use)


def _check_automatic_cleanup_ruff_cache():
    with fixture() as root:
        with (root / ".gitignore").open("a", encoding="utf-8") as rules:
            rules.write("/nested/.ruff_cache/\n")
        git(root, "add", ".gitignore")
        git(root, "commit", "-qm", "ignore nested Ruff cache")
        target, state = start_direct(root)
        (target / "file.txt").write_text("changed\n", encoding="utf-8")
        finish_contract(target, state)
        caches = [target / name / "entry" for name in (".ruff_cache", "nested/.ruff_cache")]
        for cache in caches:
            cache.parent.mkdir(parents=True)
            cache.write_text("cache", encoding="utf-8")
        unknown = target / "secret.bin"
        unknown.write_text("preserve", encoding="utf-8")
        result = cli(root, "finalize", success=False)
        assert "ignored files need preservation" in result["error"]
        _, _, lifecycle, saved = wt.load(root, state["task_id"])
        assert saved["merged"] == git(root, "rev-parse", "HEAD")
        assert git(target, "rev-parse", "HEAD") == saved["merged"]
        assert wt.branch_exists(root, state["branch"])
        assert all(cache.read_text(encoding="utf-8") == "cache" for cache in caches)
        assert unknown.read_text(encoding="utf-8") == "preserve"

        unknown.unlink()
        unknown = target / "unknown.txt"
        unknown.write_text("preserve", encoding="utf-8")
        with pytest.raises(wt.Blocked, match="dirty"):
            wt.automatic_cleanup(root, state["task_id"])
        assert wt.load(root, state["task_id"])[3] == saved
        assert wt.branch_exists(root, state["branch"])
        assert all(cache.read_text(encoding="utf-8") == "cache" for cache in caches)
        assert unknown.read_text(encoding="utf-8") == "preserve"
        unknown.unlink()
        result = wt.automatic_cleanup(root, state["task_id"])
        assert result["cleaned"] and not target.exists()
        assert not wt.branch_exists(root, state["branch"])
        assert not lifecycle.exists()


@it_case
def check_pr_update_and_operations():
    _check_python_quality_publication("update", "ruff")
    _check_automatic_cleanup_ruff_cache()
    for ending in (
        "close",
        "cleanup-first",
        "external",
        "merge",
    ):
        with fixture() as root:
            with (root / ".gitignore").open("a", encoding="utf-8") as ignored:
                ignored.write(".ruff_cache/\n")
            git(root, "add", ".gitignore")
            git(root, "commit", "-qm", "ignore Ruff cache")
            target, state = start_direct(root, files=("framework/scripts/candidate.txt",))
            remote_base = state["start"]
            if ending in {"external", "merge"}:
                cache = target / "nested/.ruff_cache/entry"
                cache.parent.mkdir(parents=True)
                cache.write_text("cache", encoding="utf-8")
            source = target / "framework/scripts/candidate.txt"
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text("initial\n", encoding="utf-8")
            remote = PRGitHub(root, state)
            with (
                patch.object(wt, "git", side_effect=remote.git),
                patch.object(pr, "gh", side_effect=remote.gh),
                patch.object(
                    wt.python_env,
                    "runtime",
                    return_value=(
                        Path(sys.executable),
                        wt.python_env.environment(Path(sys.prefix)),
                    ),
                ),
                patch.object(subprocess, "run", side_effect=remote.child),
                patch.object(loop, "run_loop", side_effect=remote.validate),
                patch.object(
                    pr, "validate_snapshot", side_effect=remote.validate_update_snapshot
                ),
            ):
                published = wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True, draft=True)
                old = published["tip"]
                assert published["prPublication"]["isDraft"] and target.exists()
                if ending == "close":
                    assert wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)[
                        "prPublication"
                    ]["isDraft"]
                    assert not pr.operate(root, EXAMPLE_TASK_ID, "pr-ready")["prPublication"][
                        "isDraft"
                    ]
                    assert pr.operate(root, EXAMPLE_TASK_ID, "pr-draft")["prPublication"][
                        "isDraft"
                    ]
                    scenario = PRUpdateScenario(root, state, remote, "conflict")
                    scenario.advance("framework/scripts/candidate.txt", "conflicting base\n")
                    remote_base = git(root, "rev-parse", "HEAD")
                    assert remote_base != state["start"]
                    source.write_text("review revision\n", encoding="utf-8")
                    updated = pr.update(root, EXAMPLE_TASK_ID)
                    assert (
                        updated["prPublication"]["number"] == 7 and remote.created == 1
                    )
                    assert (
                        updated["tip"] != old
                        and target.exists()
                        and updated["merged"] is None
                    )
                    assert git(target, "merge-base", old, updated["tip"]) == old
                    assert remote.validations == [old, updated["tip"]]
                    assert git(root, "rev-parse", "HEAD") == remote_base
                    assert git(
                        remote.remote, "rev-parse", "refs/heads/" + state["branch"]
                    ) == updated["tip"]
                    assert git(
                        remote.remote, "show", updated["tip"] + ":framework/scripts/candidate.txt"
                    ) == "review revision"
                    assert (
                        pr.operate(root, EXAMPLE_TASK_ID, "pr-close")["prPublication"][
                            "prState"
                        ]
                        == "CLOSED"
                    )
                    assert target.exists()
                    assert wt.cleanup(root, EXAMPLE_TASK_ID)["cleaned"]
                    assert (
                        pr.close_existing(root, "7")["prPublication"]["state"]
                        == "CLOSED"
                    )
                elif ending == "cleanup-first":
                    assert wt.cleanup(root, EXAMPLE_TASK_ID)["cleaned"]
                    assert (
                        pr.close_existing(root, remote.pr["url"])["prPublication"][
                            "state"
                        ]
                        == "CLOSED"
                    )
                elif ending == "external":
                    remote.pr.update(state="MERGED", mergeCommit={"oid": "b" * 40})
                    assert pr.operate(root, EXAMPLE_TASK_ID, "pr-status")["cleaned"]
                else:
                    assert pr.operate(root, EXAMPLE_TASK_ID, "pr-merge", method=ending)[
                        "cleaned"
                    ]
                assert not target.exists()
                assert not wt.branch_exists(root, state["branch"])
                assert not wt.state_path(root, state["task_id"]).exists()
                assert wt.branch_exists(remote.remote, state["branch"])
                assert (
                    git(remote.remote, "rev-parse", "refs/heads/" + state["base"])
                    == remote_base
                )

    _check_pr_update_recovery_and_base()
    _check_pr_conflict_resolution_update()


def _check_pr_update_recovery_and_base():
    for mode in ("repair", "remote", "interrupted", "rewrite", "postpush-dirty", "push-foreign"):
        _check_pr_update_scenario(mode)

    # Exercise the actual snapshot validator using tracked, synthetic project inputs.
    with fixture() as root:
        source = SCRIPT.parents[2]
        shutil.copytree(
            source / "framework",
            root / "framework",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        shutil.copytree(source / ".agents", root / ".agents")
        for name in ("AGENTS.md", "README.md"):
            shutil.copyfile(source / name, root / name)
        for name in ("docs/designs", "infra", "tests/scenarios", "tests/results"):
            directory = root / name
            directory.mkdir(parents=True, exist_ok=True)
            (directory / ".gitkeep").touch()
        (root / "docs/system-overview.md").write_text("# Fixture\n", encoding="utf-8")
        git(root, "add", ".")
        git(root, "commit", "-qm", "synthetic framework")
        git(root, "checkout", "-qb", "candidate")
        marker = "framework/scripts/pr-validator-fixture.txt"
        (root / marker).write_text("candidate\n", encoding="utf-8")
        git(root, "add", marker)
        git(root, "commit", "-qm", "candidate")
        candidate = git(root, "rev-parse", "HEAD")
        git(root, "checkout", "-q", "main")
        (root / "base-only.txt").write_text("base\n", encoding="utf-8")
        git(root, "add", "base-only.txt")
        git(root, "commit", "-qm", "base advance")
        base = git(root, "rev-parse", "HEAD")
        tree = git(root, "merge-tree", "--write-tree", base, candidate).splitlines()[0]
        merged = git(
            root,
            "commit-tree",
            tree,
            "-p",
            base,
            "-p",
            candidate,
            "-m",
            "temporary integration",
        )
        git(root, "checkout", "--quiet", "--detach", merged)
        (root / "tasks").mkdir(exist_ok=True)
        (root / "tasks/example.md").write_text(
            contract("example", [marker]), encoding="utf-8"
        )
        assert git(root, "diff", "--name-only", base, merged) == marker
        result = pr.validate_snapshot(
            Path(sys.executable),
            wt.python_env.environment(Path(sys.prefix)),
            root,
            "tasks/example.md",
            base,
            merged,
        )
        assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-1000:]


class PRUpdateScenario:
    def __init__(self, root, state, remote, mode):
        self.root, self.state, self.remote, self.mode = root, state, remote, mode
        self.real_push = pr.push_candidate

    def advance(self, path, content):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")
        git(self.root, "add", path)
        git(self.root, "commit", "-qm", "base advance")
        git(
            self.root,
            "push",
            str(self.remote.remote),
            "HEAD:refs/heads/" + self.state["base"],
        )

    def validate(self, interpreter, environment, snapshot, task_file, base, head):
        result = self.remote.validate_update_snapshot(
            interpreter, environment, snapshot, task_file, base, head
        )
        assert (
            git(snapshot, "diff", "--name-only", base, head)
            == "framework/scripts/candidate.txt"
        )
        if self.mode == "repair":
            if len(self.remote.validations) == 2:  # Initial publication and first update.
                return subprocess.CompletedProcess([], 1, "", "validation failed")
            self.advance("base.txt", "advanced during candidate validation\n")
        return result

    def push_then_interrupt(self, target, publication):
        self.real_push(target, publication)
        raise wt.Blocked("simulated interruption after push")

    def failed_push(self, target, publication):
        if self.mode == "push-foreign":
            tree = git(self.root, "rev-parse", "HEAD^{tree}")
            foreign = git(self.root, "commit-tree", tree, "-m", "foreign")
            git(
                self.root,
                "push",
                str(self.remote.remote),
                foreign + ":refs/heads/test-third",
            )
            git(
                self.remote.remote,
                "update-ref",
                "refs/heads/" + self.state["branch"],
                foreign,
            )
        raise wt.Blocked("push outcome unknown")

    def push_then_dirty(self, target, publication):
        self.real_push(target, publication)
        self.advance("after-push.txt", "later base\n")
        (target / "framework/scripts/candidate.txt").write_text(
            "local edit\n", encoding="utf-8"
        )
        with (target / self.state["task_file"]).open("a", encoding="utf-8") as task:
            task.write("\nLocal task edit\n")


def _interrupt_merge(remote, /, where, *args, **kwargs):
    result = remote.git(where, *args, **kwargs)
    if args[0] == "merge" and "--no-ff" in args:
        raise wt.Blocked("simulated interruption after merge")
    return result


@it_case
def check_pr_remote_base_only_sync():
    with patch.object(sys, "argv", [str(SCRIPT), "pr-sync-base"]), patch.object(wt, "main", return_value=19) as lifecycle:
        assert runpy.run_path(str(SCRIPT))["main"]() == 19
        lifecycle.assert_called_once_with()
    with fixture() as root:
        target, state = start(root, files=("framework/scripts/candidate.txt",))
        source = target / "framework/scripts/candidate.txt"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("published\n", encoding="utf-8")
        remote = PRGitHub(root, state)
        scenario = PRUpdateScenario(root, state, remote, "remote")
        with (
            patch.object(wt, "git", side_effect=remote.git),
            patch.object(pr, "gh", side_effect=remote.gh) as github,
            patch.object(
                wt.python_env,
                "runtime",
                return_value=(
                    Path(sys.executable),
                    wt.python_env.environment(Path(sys.prefix)),
                ),
            ),
            patch.object(subprocess, "run", side_effect=remote.child),
            patch.object(loop, "run_loop", side_effect=remote.validate),
            patch.object(pr, "validate_snapshot", side_effect=scenario.validate),
        ):
            published = wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)
            old = published["tip"]
            local_before = git(root, "rev-parse", "HEAD")
            upstream = root.parent / "upstream"
            git(root, "clone", "-q", str(remote.remote), str(upstream))
            git(upstream, "config", "user.name", "Fixture")
            git(upstream, "config", "user.email", "fixture@example.invalid")
            (upstream / "base.txt").write_text("remote-only content\n")
            git(upstream, "add", "base.txt")
            git(upstream, "commit", "-qm", "remote-only base")
            git(upstream, "push", "-q", "origin", "HEAD:refs/heads/" + state["base"])
            base = git(upstream, "rev-parse", "HEAD")

            interrupt_merge = _bind_framework_callback(_interrupt_merge, remote)

            with patch.object(wt, "git", side_effect=interrupt_merge):
                with TestCase().assertRaises(wt.Blocked):
                    pr.sync_base(root, EXAMPLE_TASK_ID, base)
            first_merge = git(target, "rev-parse", "HEAD")
            assert git(target, "show", "-s", "--format=%P", "HEAD").split() == [
                old,
                base,
            ]
            (upstream / "next.txt").write_text("later\n")
            git(upstream, "add", "next.txt")
            git(upstream, "commit", "-qm", "remote base advanced again")
            git(upstream, "push", "-q", "origin", "HEAD:refs/heads/" + state["base"])
            later_base = git(upstream, "rev-parse", "HEAD")
            with TestCase().assertRaises(wt.NeedsSync):
                pr.sync_base(root, EXAMPLE_TASK_ID, later_base)
            assert git(target, "rev-parse", "HEAD") == first_merge
            pr.validate_update(root, EXAMPLE_TASK_ID)
            validated = wt.load(root, EXAMPLE_TASK_ID)[3]["prUpdate"]
            assert validated["status"] == "VALIDATED"
            assert validated["candidate"] == first_merge and validated["baseCommit"] == base
            synced = pr.sync_base(root, EXAMPLE_TASK_ID, later_base)
            assert synced["status"] == "needs_validation"
            pending = wt.load(root, EXAMPLE_TASK_ID)[3]["prUpdate"]
            assert (pending["status"], pending["validation"]) == ("PREPARED", "PENDING")
            assert pending["candidate"] == synced["candidate"] != first_merge
            assert {"baseCommit", "integrationTree", "pushIntent"}.isdisjoint(pending)
            assert git(remote.remote, "rev-parse", "refs/heads/" + state["branch"]) == old
            assert git(target, "show", "-s", "--format=%P", "HEAD").split() == [
                first_merge,
                later_base,
            ]
            assert git(root, "rev-parse", "HEAD") == local_before
            updated = pr.update(root, EXAMPLE_TASK_ID)
            assert updated["prPublication"]["candidate"] == synced["candidate"]
            assert remote.validations == [old, first_merge, synced["candidate"]]
            assert remote.created == 1
            with (
                patch.object(wt, "module", return_value=pr),
                patch.object(
                    sys,
                    "argv",
                    [
                        "worktree_task.py",
                        "pr-merge",
                        "--task-id",
                        EXAMPLE_TASK_ID,
                        "--repository-root",
                        str(root),
                    ],
                ),
            ):
                TestCase().assertEqual(wt.main(), 0)
            merge_calls = [
                call
                for call in github.call_args_list
                if call.args[2:4] == ("pr", "merge")
            ]
            TestCase().assertEqual(len(merge_calls), 1)
            TestCase().assertIn("--squash", merge_calls[0].args)
            TestCase().assertEqual(
                merge_calls[0].args[
                    merge_calls[0].args.index("--match-head-commit") + 1
                ],
                synced["candidate"],
            )
            TestCase().assertFalse(target.exists())


def _check_pr_conflict_resolution_update():
    with fixture() as root:
        relative = "framework/scripts/candidate.txt"
        target, state = start_direct(root, files=(relative,))
        source = target / relative
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("published\n", encoding="utf-8")
        remote = PRGitHub(root, state)
        scenario = PRUpdateScenario(root, state, remote, "remote")
        with (
            patch.object(wt, "git", side_effect=remote.git),
            patch.object(pr, "gh", side_effect=remote.gh),
            patch.object(
                wt.python_env,
                "runtime",
                return_value=(
                    Path(sys.executable),
                    wt.python_env.environment(Path(sys.prefix)),
                ),
            ),
            patch.object(subprocess, "run", side_effect=remote.child),
            patch.object(loop, "run_loop", side_effect=remote.validate),
            patch.object(pr, "validate_snapshot", side_effect=scenario.validate),
        ):
            published = wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)
            old = published["tip"]
            scenario.advance(relative, "conflicting base\n")
            scenario.advance("base-only.txt", "inherited\n")
            base = git(root, "rev-parse", "HEAD")
            remote.pr["mergeable"] = "CONFLICTING"
            assert (
                pr.operate(root, EXAMPLE_TASK_ID, "pr-status")["prPublication"]["mergeable"]
                == "CONFLICTING"
            )
            with pytest.raises(wt.Blocked, match="needs conflict resolution"):
                pr.sync_base(root, EXAMPLE_TASK_ID, base)
            source.write_text("resolved\n", encoding="utf-8")
            git(target, "add", relative)
            unauthorized = target / "base-only.txt"
            unauthorized.write_text("unauthorized change\n", encoding="utf-8")
            git(target, "add", "base-only.txt")
            git(target, "commit", "-qm", "resolve published conflict")
            rejected = git(target, "rev-parse", "HEAD")
            pending = wt.load(root, EXAMPLE_TASK_ID)[3]
            with pytest.raises(wt.Blocked, match="outside the exact Task contract"):
                pr.sync_base(root, EXAMPLE_TASK_ID, base)
            assert git(remote.remote, "rev-parse", "refs/heads/" + state["branch"]) == old
            assert git(target, "rev-parse", "HEAD") == rejected
            assert wt.load(root, EXAMPLE_TASK_ID)[3] == pending
            assert unauthorized.read_text(encoding="utf-8") == "unauthorized change\n"

            git(target, "restore", "--source", base, "--staged", "--worktree", "--", "base-only.txt")
            git(target, "commit", "--amend", "--no-edit")
            merged = git(target, "rev-parse", "HEAD")
            assert merged != rejected
            assert git(target, "show", "-s", "--format=%P", merged).split() == [
                old,
                base,
            ]
            synced = pr.sync_base(root, EXAMPLE_TASK_ID, base)
            assert synced["status"] == "needs_validation"
            remote.pr["mergeable"] = "MERGEABLE"
            updated = pr.update(root, EXAMPLE_TASK_ID)
            assert updated["prPublication"]["mergeable"] == "MERGEABLE"
            assert updated["prPublication"]["candidate"] == merged
            assert updated["prPublication"]["number"] == 7 and remote.created == 1
            assert (
                git(remote.remote, "rev-parse", "refs/heads/" + state["branch"])
                == merged
            )


@it_case
def check_pr_remote_base_rejects_unexpected_commit():
    with fixture() as root:
        target, state = start(root, files=("framework/scripts/candidate.txt",))
        source = target / "framework/scripts/candidate.txt"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("published\n", encoding="utf-8")
        remote = PRGitHub(root, state)
        scenario = PRUpdateScenario(root, state, remote, "remote")
        with (
            patch.object(wt, "git", side_effect=remote.git),
            patch.object(pr, "gh", side_effect=remote.gh),
            patch.object(
                wt.python_env,
                "runtime",
                return_value=(
                    Path(sys.executable),
                    wt.python_env.environment(Path(sys.prefix)),
                ),
            ),
            patch.object(subprocess, "run", side_effect=remote.child),
            patch.object(loop, "run_loop", side_effect=remote.validate),
        ):
            published = wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)
            old = published["tip"]
            source.write_text("unexpected\n", encoding="utf-8")
            git(target, "add", "framework/scripts/candidate.txt")
            git(target, "commit", "-qm", "unexpected commit")
            scenario.advance("base.txt", "remote-only content\n")
            base = git(root, "rev-parse", "HEAD")
            with TestCase().assertRaises(wt.Blocked):
                pr.sync_base(root, EXAMPLE_TASK_ID, base)
            assert (
                git(remote.remote, "rev-parse", "refs/heads/" + state["branch"]) == old
            )


def _check_pr_update_scenario(mode):
    relative = "framework/scripts/candidate.txt"
    with fixture() as root:
        target, state = start_direct(root, files=(relative,))
        source = target / relative
        source.parent.mkdir(parents=True)
        source.write_text("published\n", encoding="utf-8")
        remote = PRGitHub(root, state)
        scenario = PRUpdateScenario(root, state, remote, mode)
        base_ref = "refs/heads/" + state["base"]
        head_ref = "refs/heads/" + state["branch"]

        with (
            patch.object(wt, "git", side_effect=remote.git),
            patch.object(pr, "gh", side_effect=remote.gh),
            patch.object(
                wt.python_env,
                "runtime",
                return_value=(
                    Path(sys.executable),
                    wt.python_env.environment(Path(sys.prefix)),
                ),
            ),
            patch.object(subprocess, "run", side_effect=remote.child),
            patch.object(loop, "run_loop", side_effect=remote.validate),
            patch.object(pr, "validate_snapshot", side_effect=scenario.validate),
        ):
            published = wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)
            old = published["tip"]
            source.write_text("candidate\n", encoding="utf-8")
            if mode == "remote":
                scenario.advance("base.txt", "remote base content\n")
                remote_base = git(remote.remote, "rev-parse", base_ref)
                assert remote_base != state["start"]
                (root / "local.txt").write_text("local only\n", encoding="utf-8")
                git(root, "add", "local.txt")
                git(root, "commit", "-qm", "local advance")
                assert git(root, "rev-parse", "HEAD") != remote_base
            elif mode == "rewrite":
                tree = git(root, "rev-parse", "HEAD^{tree}")
                unrelated = git(root, "commit-tree", tree, "-m", "unrelated base")
                git(root, "push", str(remote.remote), unrelated + ":refs/heads/test-rewrite")
                git(remote.remote, "update-ref", base_ref, unrelated)
                assert git(remote.remote, "rev-parse", base_ref) == unrelated != state["start"]
                assert git(remote.remote, "show", "-s", "--format=%P", unrelated) == ""
            local_base = git(root, "rev-parse", "HEAD")

            if mode in {"interrupted", "push-foreign"}:
                with (
                    patch.object(pr, "push_candidate", side_effect=scenario.failed_push),
                    pytest.raises(wt.Blocked, match="push outcome unknown"),
                ):
                    pr.update(root, EXAMPLE_TASK_ID)
                pending = wt.load(root, EXAMPLE_TASK_ID)[3]
                intent = pending["prUpdate"]
                candidate = intent["candidate"]
                assert intent["status"] == "VALIDATED" and intent["pushIntent"]
                assert intent["previousCandidate"] == old
                assert git(target, "rev-parse", "HEAD") == candidate != old
                actual = git(remote.remote, "rev-parse", head_ref)
                if mode == "push-foreign":
                    assert actual not in {old, candidate}
                    with (
                        patch.object(pr, "push_candidate") as retry_push,
                        pytest.raises(wt.Blocked, match="remote HEAD changed unexpectedly"),
                    ):
                        pr.update(root, EXAMPLE_TASK_ID)
                    retry_push.assert_not_called()
                    retained(root, target, state, local_base)
                    assert wt.load(root, EXAMPLE_TASK_ID)[3] == pending
                    assert git(remote.remote, "rev-parse", head_ref) == actual
                    assert git(target, "rev-parse", "HEAD") == candidate
                    assert source.read_text(encoding="utf-8") == "candidate\n"
                    return
                assert actual == old
                with (
                    patch.object(pr, "push_candidate", side_effect=scenario.push_then_interrupt) as push,
                    pytest.raises(wt.Blocked, match="simulated interruption after push"),
                ):
                    pr.update(root, EXAMPLE_TASK_ID)
                push.assert_called_once()
                assert git(remote.remote, "rev-parse", head_ref) == candidate
                assert wt.load(root, EXAMPLE_TASK_ID)[3] == pending
                with patch.object(pr, "push_candidate") as duplicate_push:
                    updated = pr.update(root, EXAMPLE_TASK_ID)
                duplicate_push.assert_not_called()
                assert remote.validations == [old, candidate]
            elif mode == "repair":
                with pytest.raises(wt.Blocked, match="candidate validation failed"):
                    pr.update(root, EXAMPLE_TASK_ID)
                saved = wt.load(root, EXAMPLE_TASK_ID)[3]
                assert saved["prUpdate"]["status"] == "PREPARED"
                assert git(target, "rev-parse", "HEAD") == saved["prUpdate"]["candidate"]
                assert git(remote.remote, "rev-parse", head_ref) == old
                source.write_text("fixed candidate\n", encoding="utf-8")
                updated = pr.update(root, EXAMPLE_TASK_ID)
                assert remote.validations == [old, saved["tip"], updated["tip"]]
                assert updated["tip"] != saved["tip"]
                local_base = git(root, "rev-parse", "HEAD")
                assert git(remote.remote, "rev-parse", base_ref) == local_base != state["start"]
            elif mode == "postpush-dirty":
                with patch.object(pr, "push_candidate", side_effect=scenario.push_then_dirty):
                    updated = pr.update(root, EXAMPLE_TASK_ID)
                assert source.read_text(encoding="utf-8") == "local edit\n"
                task_text = (target / state["task_file"]).read_text(encoding="utf-8")
                assert task_text.endswith("Local task edit\n")
                assert updated["prPublication"]["candidate"] == updated["tip"] != old
                local_base = git(root, "rev-parse", "HEAD")
                assert git(remote.remote, "rev-parse", base_ref) == local_base != state["start"]
            else:
                updated = pr.update(root, EXAMPLE_TASK_ID)

            assert updated["prPublication"]["number"] == 7 and remote.created == 1
            assert updated["prPublication"]["baseCommit"] == state["start"]
            assert "prUpdate" not in updated and updated["merged"] is None
            assert git(remote.remote, "rev-parse", head_ref) == updated["tip"]
            assert git(target, "merge-base", old, updated["tip"]) == old
            retained(root, target, state, local_base)


def main():
    for check in (
        check_implement_rebases_on_latest_base,
        check_latest_base_sync_retains_conflict,
        check_ordinary_rewritten_base_sync,
        check_rewritten_base_replay_content,
        check_latest_base_linear_repeated,
        check_latest_base_rejects_old_merge_history,
        check_base_advance_after_validation,
        check_sync_base_preserves_candidate,
        check_unpublished_pr_intent_base_sync_preserves_candidate,
        check_success_and_empty,
        check_finalize_line_endings,
        check_metadata_storage,
        check_same_name_creates_distinct_task_ids,
        check_normal_model_final_candidate,
        check_registered_normal_model_guard,
        check_model_operation_integration,
        check_model_refactor_integration,
        check_framework_final_candidate,
        check_pr_publication,
        check_explicit_disposal_and_orphans,
        check_pr_update_and_operations,
        check_pr_remote_base_only_sync,
        check_pr_remote_base_rejects_unexpected_commit,
    ):
        check()
    print("worktree-task: PASS (normal Git/CLI/candidate/PR integration)")


@it_case
def check_framework_final_candidate():
    relative = ".github/workflows/framework-it.yml"
    with fixture() as root:
        loop_checks.make_project_fixture(SCRIPT.parents[2], root)
        deploy_skill = Path(".agents/skills/deploy/SKILL.md")
        (root / deploy_skill).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SCRIPT.parents[2] / deploy_skill, root / deploy_skill)
        shutil.copytree(
            SCRIPT.parents[1],
            root / "framework",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        for directory in (
            "docs/designs",
            "infra",
            "tests/scenarios",
            "tests/results",
        ):
            (root / directory / ".gitkeep").touch()
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text("name: Framework IT\n")
        git(root, "add", ".")
        git(root, "commit", "-qm", "synthetic Framework fixture")
        target, state = start(root, files=(relative,))
        source = target / relative
        source.write_text(source.read_text() + "\nTask correction\n")
        # Advance the base with a path outside the Task's declarations.
        (root / "upstream.txt").write_text("inherited base\n")
        git(root, "add", "upstream.txt")
        git(root, "commit", "-qm", "advance Framework base")
        latest = git(root, "rev-parse", "HEAD")
        with TestCase().assertRaises(wt.NeedsSync):
            wt.prepare_integration(root, EXAMPLE_TASK_ID)
        assert (
            wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)["status"] == "needs_validation"
        )
        synchronized = git(target, "rev-parse", "HEAD")
        _, _, _, saved = wt.load(root, EXAMPLE_TASK_ID)
        TestCase().assertEqual(saved.get("validation_base"), latest)
        TestCase().assertEqual(saved.get("commit"), synchronized)
        TestCase().assertTrue(
            wt.tasks.final_framework_task(
                (target / state["task_file"]).read_text(), {relative}
            )
        )
        TestCase().assertTrue(wt.ancestor(target, latest, state["branch"]))
        source.write_text(source.read_text() + "Later scoped correction\n")
        candidate = wt.prepare_integration(root, EXAMPLE_TASK_ID)
        TestCase().assertEqual(candidate.base_commit, latest)
        TestCase().assertNotEqual(candidate.candidate_head, synchronized)
        TestCase().assertEqual(git(target, "rev-parse", "HEAD^"), synchronized)
        TestCase().assertIn("Later scoped correction", source.read_text())
        assert candidate.scope == frozenset() and candidate.changed_paths == {relative}
        assert not (target / "project.json").exists()
        assert tasks.status((target / state["task_file"]).read_text()) == "running"
        with patch(
            "model.sources.raw_model",
            side_effect=AssertionError("Framework must not load Models"),
        ):
            result = wt.validate_final_candidate(candidate)
        assert result.returncode == 0
        merged = wt.merge_validated_candidate(result)
        assert (
            merged["merged"]
            == candidate.candidate_head
            == git(root, "rev-parse", "HEAD")
        )
        assert tasks.status((target / state["task_file"]).read_text()) == "completed"
        assert wt.cleanup(root, EXAMPLE_TASK_ID)["cleaned"]
        assert not target.exists()


def _callback_check_model_operation_integration_validate(
    require_import_changes, /, root, options, *, final_candidate
):
    assert not (root.parent / ".blueprint/lifecycle.lock").exists()
    with tasks.selected_task(root, final_candidate.task_file):
        require_import_changes(
            root, final_candidate.changed_paths, final_candidate=final_candidate
        )
    return 0


@it_case
def check_model_operation_integration():
    operation_candidate = _imports_support_import_model_fixtures.operation_candidate
    operation_contract = _imports_support_import_model_fixtures.operation_contract
    operation_fixture = _imports_support_import_model_fixtures.operation_fixture
    action = "import-merge"
    for create_pr in (False, True):
        with fixture() as root:
            operation_fixture(root)
            git(root, "add", "model", "project.json")
            git(root, "commit", "-qm", "model fixture")
            with tempfile.TemporaryDirectory() as directory:
                candidate = Path(directory) / "candidate"
                sources = operation_candidate(root, candidate, action)
                target, state = start(root, files=tuple(sorted(sources)))
                text = (
                    operation_contract(action)
                    + "## Required changes\n- [R1] Apply synthetic Model candidate\n## Acceptance checks\n- [R1] `exists:project.json`\n"
                )
                for heading in ("Modified files", "Allowed paths"):
                    text += (
                        "\n## "
                        + heading
                        + "\n"
                        + "".join(
                            "- `" + name + "`\n"
                            for name in sorted(sources | {state["task_file"]})
                        )
                    )
                text += "\n## Validation scope\n- `dev/cde/vpc`\n- `stg/cde/vpc`\n"
                (target / state["task_file"]).write_text(text)
                task_contract_runtime.refresh(target, state["task_file"])
                for name in sources:
                    shutil.copyfile(candidate / name, target / name)
                with (
                    mapping_alias(SCRIPT.parents[2], target),
                    patch.object(
                        wt.python_env,
                        "runtime",
                        return_value=(
                            Path(sys.executable),
                            wt.python_env.environment(Path(sys.prefix)),
                        ),
                    ),
                ):
                    finish_contract(target, state)
                    require_import_changes = (
                        _imports_import_guard.require_import_changes
                    )
                    loop = _imports_validation_loop
                    validate = _bind_framework_callback(
                        _callback_check_model_operation_integration_validate,
                        require_import_changes,
                    )
                    with patch.object(
                        loop, "run_loop", side_effect=validate
                    ) as checked:
                        if create_pr:
                            base = git(root, "rev-parse", "HEAD")
                            remote = PRGitHub(root, state)
                            with (
                                patch.object(wt, "git", side_effect=remote.git),
                                patch.object(pr, "gh", side_effect=remote.gh),
                                patch.object(
                                    subprocess, "run", side_effect=remote.child
                                ),
                            ):
                                published = wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)
                                assert (
                                    published["merged"] is None and remote.created == 1
                                )
                                assert (
                                    wt.finalize(root, EXAMPLE_TASK_ID, create_pr=True)[
                                        "prPublication"
                                    ]["number"]
                                    == 7
                                )
                            retained(root, target, state, base)
                        else:
                            final = wt.prepare_integration(root, EXAMPLE_TASK_ID)
                            result = wt.validate_final_candidate(final)
                            assert (
                                wt.merge_validated_candidate(result)["merged"]
                                == final.candidate_head
                            )
                            assert wt.cleanup(root, EXAMPLE_TASK_ID)["cleaned"]
                            assert not target.exists()
                        checked.assert_called_once()
    print("Model-only merge final-candidate integration: PASS")


def _callback_check_model_refactor_integration_validate(
    calls, /, root, options, *, final_candidate
):
    calls.append(final_candidate.candidate_head)
    assert not (root.parent / ".blueprint/lifecycle.lock").exists()
    with tasks.selected_task(root, final_candidate.task_file):
        require_import_changes(
            root, final_candidate.changed_paths, final_candidate=final_candidate
        )
    return 0


@it_case
def check_model_refactor_integration():
    dependency_contract = _imports_support_import_model_fixtures.dependency_contract
    dependency_fixture = _imports_support_import_model_fixtures.dependency_fixture
    dependency_refactor = _imports_support_import_model_fixtures.dependency_refactor

    with fixture() as root, tempfile.TemporaryDirectory() as directory:
        dependency_fixture(root)
        git(root, "add", "model", "project.json")
        git(root, "commit", "-qm", "generic Model fixture")
        candidate = Path(directory) / "candidate"
        sources = dependency_refactor(root, candidate)
        target, state = start(root, files=tuple(sorted(sources)))
        text = (
            dependency_contract()
            + "## Required changes\n- [R1] Apply synthetic Model candidate\n## Acceptance checks\n- [R1] `exists:project.json`\n"
        )
        for heading in ("Modified files", "Allowed paths"):
            text += (
                "\n## "
                + heading
                + "\n"
                + "".join(
                    "- `" + name + "`\n"
                    for name in sorted(sources | {state["task_file"]})
                )
            )
        text += "\n## Validation scope\n- `dev/cde/service-a`\n- `dev/cde/service-b`\n- `stg/cde/service-a`\n- `stg/cde/service-b`\n"
        (target / state["task_file"]).write_text(text)
        task_contract_runtime.refresh(target, state["task_file"])
        with (
            mapping_alias(SCRIPT.parents[2], target),
            tasks.selected_task(target, state["task_file"]),
        ):
            output = {target / name: (candidate / name).read_text() for name in sources}
            scope = {("stg", "cde", "service-b")}
            foreign = "tasks/foreign-000000.md"
            tasks.start(target, foreign, text.replace(state["task_file"], foreign))
            with pytest.raises((OSError, ValueError, wt.Blocked), match="foreign"):
                with edit_write_context(target, scope, foreign.replace("/", "\\")):
                    pytest.fail("another Task must not grant write authority")
            (target / foreign).unlink()
            selector = state["task_file"].replace("/", "\\")
            with edit_write_context(target, scope, selector) as context:
                path = next(iter(output))
                publish_edit(
                    prepare_edit(load_model(path, context.snapshot), output, context),
                    context,
                )
            require_import_changes(target)
            assert (
                load_model(target / "model/stg/cde/service-b.properties").values[
                    "desired.row.002-001.value"
                ]
                == "same-name-stg"
            )
            file = root / "model/stg/cde/service-a.properties"
            producer = dict(load_model(file).authoritative)
            producer["desired.row.001-001.value"] = "advanced-name"
            write_model(file, producer)
            git(root, "add", file)
            git(root, "commit", "-qm", "advance producer on base")
            latest = git(root, "rev-parse", "HEAD")
            with TestCase().assertRaises(wt.NeedsSync):
                wt.prepare_integration(root, EXAMPLE_TASK_ID)
            assert (
                wt.sync_latest_base(root, EXAMPLE_TASK_ID, latest)["status"]
                == "needs_validation"
            )
            final = wt.prepare_integration(root, EXAMPLE_TASK_ID)
            assert final.base_commit == latest
            calls = []
            validate = _bind_framework_callback(
                _callback_check_model_refactor_integration_validate, calls
            )
            with patch.object(loop, "run_loop", side_effect=validate):
                with redirect_stderr(io.StringIO()) as warnings:
                    result = wt.validate_final_candidate(final)
                assert (
                    "producer name/identifier differs from saved text"
                    not in warnings.getvalue()
                )
                assert (
                    wt.merge_validated_candidate(result)["merged"]
                    == final.candidate_head
                )
                assert wt.cleanup(root, EXAMPLE_TASK_ID)["cleaned"]
            assert calls == [final.candidate_head]


if __name__ == "__main__":
    main()
