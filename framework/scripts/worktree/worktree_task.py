#!/usr/bin/env python3
"""Create and integrate isolated task worktrees; preserve work on every failure."""

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager, nullcontext, redirect_stderr, redirect_stdout
from dataclasses import dataclass
from pathlib import Path

import task_contract_core as tasks
from contracts.repository import PROJECT_FILENAME
from utils import cli_deploy
from utils.file_operations import sha
from utils.script_loader import module

from worktree import worktree_python as python_env
from worktree import worktree_state
from worktree.worktree_state import (
    Blocked as Blocked,
)
from worktree.worktree_state import NeedsSync as NeedsSync
from worktree.worktree_state import changed_paths as changed_paths
from worktree.worktree_state import committed_task_paths as committed_task_paths
from worktree.worktree_state import (
    git as git,
)
from worktree.worktree_state import (
    load as load,
)
from worktree.worktree_state import (
    metadata_directory as metadata_directory,
)
from worktree.worktree_state import (
    repository as repository,
)
from worktree.worktree_state import (
    state_path as state_path,
)
from worktree.worktree_state import subprocess_bytes as subprocess_bytes
from worktree.worktree_state import task_start_commit as task_start_commit
from worktree.worktree_state import task_worktree as task_worktree


def needs_sync(base):
    return {"status": "needs_sync", "base": base}


def paths(root, *args):
    return worktree_state.paths(root, *args, runner=git)


def idle_git(root):
    return worktree_state.idle_git(root, runner=git)


def output(root, *args):
    return worktree_state.output(root, *args, runner=git)


def branch_exists(root, branch):
    return (
        git(
            root, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False
        ).returncode
        == 0
    )


def base_branch(root, task_branch):
    # Only repository-local configuration counts; init.defaultBranch is not a base.
    explicit = git(
        root, "config", "--local", "--get", "blueprint.baseBranch", check=False
    ).stdout.strip()
    remote = "" if explicit else git(
        root, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", check=False
    ).stdout.strip()
    preferred = explicit or (
        remote.removeprefix("refs/remotes/origin/") if remote else ""
    )
    names = (preferred,) if preferred else ("main", "master")
    refs = ["refs/heads/" + name for name in names]
    if any(c in preferred for c in "*?["):
        raise Blocked("configured base branch does not exist locally")
    task_ref = "refs/heads/" + task_branch
    lines = output(root, "for-each-ref", "--format=%(refname) %(objectname)", *refs, task_ref)
    available = dict(line.split(" ", 1) for line in lines.splitlines())
    for name, ref in zip(names, refs, strict=True):
        if ref in available:
            return name, available[ref], task_ref in available
    if preferred:
        raise Blocked(f"configured base branch does not exist locally: {preferred}")
    raise Blocked("no configured base, main or master branch exists")


def save(path, state):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


@contextmanager
def lifecycle_lock(primary):
    # One short Git integration at a time; AWS locking remains separate.
    directory = metadata_directory(primary)
    directory.mkdir(parents=True, exist_ok=True)
    lock = directory / "lifecycle.lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise Blocked(
            f"worktree lifecycle busy; retain work for review: {lock}"
        ) from None
    try:
        yield
    finally:
        lock.rmdir()


def _new_worktree(primary, task_name, creation):
    for attempt in range(20):
        task_id = f"{task_name}-{secrets.randbelow(1_000_000):06d}"
        state_file = state_path(primary, task_id)
        branch = f"codex/worktree/{task_id}"
        if attempt == 0:
            base, start, collision = base_branch(primary, branch)
        else:
            collision = branch_exists(primary, branch)
        target = primary / ".worktrees" / task_id
        task_file = f"tasks/{task_id}.md"
        if any(
            path.exists() or path.is_symlink()
            for path in (
                state_file, state_file.with_suffix(".tmp"),
                state_file.with_suffix(".setup-lock"), state_file.with_suffix(".pr-lock"),
                target, primary / task_file,
            )
        ) or collision or output(
            primary, "ls-tree", "--name-only", start, "--", task_file
        ):
            continue
        if git(primary, "check-ignore", "--quiet", str(target), check=False).returncode:
            raise Blocked("/.worktrees/ must be ignored before creating nested worktrees")
        creation.update(
            task_name=task_name, task_id=task_id, branch=branch, worktree=str(target),
            primary=str(primary), task_file=task_file, lifecycle=str(state_file),
        )
        # A stale registration is rejected by Git before a detached add writes anything.
        # Using -b here would create the branch before Git checks that registration.
        result = git(primary, "worktree", "add", "--detach", str(target), start, check=False)
        if result.returncode:
            registered = re.search(
                r"^fatal: '([^\x00]+?)' is (?:a missing but already registered worktree;|already registered as a worktree)",
                result.stderr,
                re.M,
            )
            if (
                registered
                and Path(registered[1]).resolve() == target
                and not target.exists()
                and not target.is_symlink()
            ):
                creation.clear()
                continue
            raise Blocked(f"git worktree add failed: {result.stderr.strip() or result.stdout.strip()}")
        git(target, "switch", "-c", branch)
        return state_file, {
            key: value for key, value in creation.items() if key != "lifecycle"
        } | dict(base=base, start=start, tip=start, commit=None, verified=False, merged=None)
    raise Blocked(f"could not reserve a Task ID for {task_name} after 20 collisions")


def create(where, task_name):
    _, common, primary = repository(where)
    state_path(primary, task_name)  # Apply the same lower-kebab-case rule as Task IDs.
    creation = {}
    try:
        with lifecycle_lock(primary):
            state_file, state = _new_worktree(primary, task_name, creation)
            state_file.parent.mkdir(exist_ok=True)
            save(state_file, state)
        return setup(primary, state["task_id"], created=(common, state_file))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, KeyboardInterrupt) as error:
        if isinstance(error, KeyboardInterrupt):
            error = Blocked("worktree creation interrupted")
        error.creation = creation
        raise error


def setup(where, task_id, *, created=None):
    if created is None:
        root, common, path, _ = load(where, task_id)
    else:
        root = where
        common, path = created
    # Per-task setup serialization does not hold the common Git lifecycle mutex.
    lock = path.with_suffix(".setup-lock")
    try:
        lock.mkdir()
    except FileExistsError:
        raise Blocked("Python setup busy; retain work and retry") from None
    try:
        with lifecycle_lock(root):
            root, common, path, state = load(root, task_id, resolved=(root, common))
            target = worktree_state.local_checkout(root, common, state, setup=True).root
            if state.get("integrationMode") == "pr":
                raise Blocked(
                    "PR Task retains its registered environment; setup refused"
                )
            if state["merged"]:
                raise Blocked("merged worktree awaits cleanup; setup refused")
            previous = state.get("python_setup", {})
            state["python_setup"] = {"status": "setting-up"}
            save(path, state)
        try:
            state["python_setup"] = python_env.setup(target, previous, primary=root)
        except (Exception, KeyboardInterrupt) as error:
            message = (
                f"{type(error).__name__}: {str(error) or 'Python setup interrupted'}"
            )
            state["python_setup"] = {"status": "failed", "error": message}
            save(path, state)
            raise Blocked(
                f"Python setup failed; worktree retained: {message}"
            ) from error
        save(path, state)
        return state
    finally:
        lock.rmdir()


def reload_task(root, common, task_id):
    """Reuse the primary location only. Always reread the lifecycle under its lock."""
    if common is None:
        return load(root, task_id)
    if root.resolve() != root or not root.is_dir():
        raise Blocked("primary checkout changed during the operation")
    if common != root / ".git":
        current = load(root, task_id)
        if current[:2] != (root, common):
            raise Blocked("primary repository changed during the operation")
        return current
    if (
        common.is_symlink() or not common.is_dir() or (common / "commondir").exists()
        or not (common / "HEAD").is_file() or not (common / "objects").is_dir()
    ):
        raise Blocked("primary Git directory changed during the operation")
    return load(root, task_id, resolved=(root, common))


def integration_task(target, state, *, checkout=None, local=None, history=None):
    text = tasks.read_task_snapshot(target, state["task_file"], live=True).text
    if local is not None:
        checkout = local.checkout
    if checkout is None:
        task_start_commit(target, state["task_file"])
    elif checkout.root != target:
        raise Blocked("selected task does not match managed worktree")
    elif local is None:
        boundary = worktree_state.task_boundary(state)
        pair = boundary, checkout.head
        if history is None or pair not in history:
            start = worktree_state._task_history(
                target, state["task_file"], state, merge_base=False, head=checkout.head
            )
            # Only immutable object IDs are reusable within a single publication.
            if history is not None and start == boundary and all(
                re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", oid) for oid in pair
            ):
                history.add(pair)
    current = tasks.status(text)
    if current != "completed":
        raise Blocked(f"task must be completed for integration; current status: {current}")
    return text


def _ruff_cache_dirs(target):
    target = Path(target)
    candidates = []
    for walk_root, names, _ in os.walk(target, topdown=True, followlinks=False):
        for name in tuple(names):
            candidate = Path(walk_root) / name
            if name == ".ruff_cache":
                if candidate.is_dir() and not candidate.is_symlink():
                    candidates.append(candidate)
                names.remove(name)
    if not candidates:
        return []
    tracked = paths(target, "ls-files", "-z")
    roots = [cache.relative_to(target).parts for cache in candidates]
    return [
        cache
        for cache, root in zip(candidates, roots, strict=True)
        if not any(Path(path).parts[: len(root)] == root for path in tracked)
    ]


def _without_ruff_cache(target, values, caches=None):
    values = set(values)
    if not any(".ruff_cache" in Path(value).parts for value in values):
        return values
    if caches is None:
        caches = _ruff_cache_dirs(target)
    roots = [cache.relative_to(target).parts for cache in caches]
    return {
        value
        for value in values
        if not any(Path(value).parts[: len(root)] == root for root in roots)
    }


def base_worktree(root, state):
    _, _, primary = repository(root)
    if output(primary, "branch", "--show-current") != state["base"]:
        raise Blocked("local base must be checked out in the primary worktree")
    idle_git(primary)
    if git(primary, "status", "--porcelain", "--untracked-files=all").stdout:
        raise Blocked(
            f"base worktree is dirty: {primary}; task commit/worktree retained"
        )
    return primary


def ancestor(root, commit, branch):
    return (
        git(
            root,
            "merge-base",
            "--is-ancestor",
            commit,
            f"refs/heads/{branch}",
            check=False,
        ).returncode
        == 0
    )


def cleanup_progress(
    root: Path, path: Path, state: dict, phase: str, reason: str | None = None,
    *, directory: Path | None = None,
) -> dict:
    target = Path(state["worktree"])
    if directory is None and target.is_dir():
        try:
            _, common = worktree_state._repository_identity(root)
            directory = worktree_state.task_git_directory(common, target)
        except (OSError, ValueError):
            pass  # An unknown registration must be reported as unknown.
    return {
        "phase": phase,
        "stop_reason": reason,
        "remaining": {
            "worktree": target.exists() or target.is_symlink(),
            "git_registration": None if directory is None else directory.exists(),
            "branch": branch_exists(root, state["branch"]),
            "task_state": path.exists(),
        },
    }


def cleanup_state(root, path, state, *, discard=False):
    phase = "verify_merge"
    directory = None
    try:
        if not discard:
            if state.get("githubMerged"):
                if state.get("prPublication", {}).get("prState") != "MERGED":
                    raise Blocked("automatic cleanup requires a confirmed PR merge")
            else:
                if not state["merged"] or not ancestor(
                    root, state["merged"], state["base"]
                ):
                    raise Blocked("cleanup requires a verified successful merge")
                if state["commit"] and state["commit"] != state["merged"] and not ancestor(
                    root, state["commit"], state["base"]
                ):
                    raise Blocked(
                        "base no longer contains the task commit; cleanup refused"
                    )
        phase = "verify_worktree"
        target = Path(state["worktree"])
        if target.is_symlink() or target.parent.is_symlink():
            raise Blocked("task worktree path is a symlink; cleanup refused")
        if path.with_suffix(".setup-lock").exists():
            raise Blocked("Python setup busy; cleanup refused")
        if not target.is_dir():
            raise Blocked("missing worktree; exact Git registration cannot be verified")
        _, common = worktree_state._repository_identity(root)
        current = worktree_state.local_checkout(root, common, state, setup=discard)
        directory = worktree_state.task_git_directory(common, target)
        if any(
            not (directory / name).is_file() or (directory / name).is_symlink()
            for name in ("HEAD", "index")
        ) or any(directory.rglob("*.lock")):
            raise Blocked("task worktree Git HEAD/index is unavailable, redirected or locked")
        ref = f"refs/heads/{state['branch']}"
        checkout = output(root, "for-each-ref", "--format=%(worktreepath)", ref)
        if checkout and Path(checkout).resolve() != target:
            raise Blocked("task branch is used by another worktree; cleanup refused")
        tip = current.head
        if not discard:
            if tip != state["tip"] or (
                not state.get("githubMerged")
                and tip not in (state["merged"], state["commit"])
                and not ancestor(root, tip, state["base"])
            ):
                raise Blocked("temporary branch changed or is unmerged; cleanup refused")
            integration_task(target, state, checkout=current)
            cache_dirs = _ruff_cache_dirs(target)
            changed = _without_ruff_cache(target, current.changes, cache_dirs)
            if changed:
                raise Blocked("task worktree is dirty; cleanup refused")
            ignored = _without_ruff_cache(
                target,
                paths(
                    target,
                    "ls-files",
                    "--others",
                    "--ignored",
                    "--exclude-standard",
                    "-z",
                ),
                cache_dirs,
            )
            extras = {
                p
                for p in ignored
                if p != state["task_file"]
                and not ("__pycache__" in Path(p).parts and p.endswith(".pyc"))
            }
            if extras:
                raise Blocked(
                    "ignored files need preservation before cleanup: "
                    + ", ".join(sorted(extras))
                )
            for cache in cache_dirs:
                shutil.rmtree(cache)
        phase = "remove_worktree"
        git(root, "worktree", "remove", *(["--force"] if discard else []), str(target))
        phase = "remove_branch"
        git(root, "branch", "-D", state["branch"])
        phase = "verify_removal"
        remaining = cleanup_progress(root, path, state, phase, directory=directory)["remaining"]
        if any(remaining[key] for key in ("worktree", "git_registration", "branch")):
            raise Blocked("local cleanup is incomplete; retain Task state for review")
        phase = "remove_state"
        path.unlink()
        return {
            **state,
            "cleaned": True,
            "cleanup": cleanup_progress(root, path, state, "complete", directory=directory),
        }
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
        error.cleanup = {"phase": phase, "stop_reason": str(error)}
        try:
            error.cleanup = cleanup_progress(root, path, state, phase, str(error), directory=directory)
        except (OSError, ValueError, KeyError, TypeError) as inspection_error:
            error.cleanup["inspection_error"] = str(inspection_error)
        raise


def cleanup(where, task_id):
    return _cleanup(where, task_id, discard=True, publication_held=False)


def automatic_cleanup(where, task_id, *, publication_held=False):
    return _cleanup(where, task_id, discard=False, publication_held=publication_held)


def _cleanup(where, task_id, *, discard, publication_held):
    root, _, path, _ = load(where, task_id)
    publication = module("worktree/worktree_pr.py", "worktree.worktree_pr")
    lock = nullcontext() if publication_held else publication.publication_lock(path)
    with lock, lifecycle_lock(root):
        root, _, path, state = load(root, task_id)
        return cleanup_state(root, path, state, discard=discard)


def delete_branch(where, branch):
    root, _, primary = repository(where)
    if not branch or not branch.startswith("codex/worktree/"):
        raise Blocked("specify one exact codex/worktree/<task-id> local branch")
    path = state_path(primary, branch.removeprefix("codex/worktree/"))
    path.parent.mkdir(parents=True, exist_ok=True)
    publication = module("worktree/worktree_pr.py", "worktree.worktree_pr")
    with publication.publication_lock(path), lifecycle_lock(primary):
        if path.exists() or path.is_symlink():
            raise Blocked("Task lifecycle exists; use cleanup --task-id instead")
        git(root, "branch", "-D", branch)
        return {
            "deleted_branch": branch,
            "remaining_branch": branch_exists(root, branch),
        }


def _run_model_guard(
    target,
    task_file,
    *,
    sources=None,
    validation_base=None,
):
    runtime = python_env.runtime(target)
    if runtime is None:
        raise Blocked("registered Python runtime is missing; rerun worktree setup")
    interpreter, environment = runtime
    serialized_sources = json.dumps(None)
    if sources is not None:
        serialized_sources = json.dumps(sorted(sources))
    command = [
        str(interpreter),
        "-B",
        "-c",
        f"import sys, json; from pathlib import Path; sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r}); "
        "import task_contract_core as tasks; from import_guard import require_import_changes; "
        "root = Path.cwd()\n"
        "options = {}\n"
        'if sys.argv[2] != "null": options["supplied"] = set(json.loads(sys.argv[2]))\n'
        "with tasks.selected_task(root, sys.argv[1]):\n"
        "    text = tasks.read_task_snapshot(root, sys.argv[1], live=True).text\n"
        "    if '- Workflow: `import`' in tasks.section(text, '## Task contract'):\n"
        "        from task_contract_runtime import check_import\n"
        "        check_import(root, sys.argv[1], supplied=options.get('supplied'), integration=True)\n"
        "    else:\n"
        "        require_import_changes(root, **options)\n"
        "    if '- Workflow: `import`' not in tasks.section(text, '## Task contract') and '## Out-of-task FAIL approvals' in text:\n"
        "        from validation.runner import Validator\n"
        "        validator = Validator(root, tasks.active_scope(root, task_file=sys.argv[1]), cache=False, model_validation='change')\n"
        "        validator.run()\n"
        "        if validator.display_report(): raise ValueError('Task Acceptance FAIL; no integration')\n"
        "    if len(sys.argv) > 3:\n"
        "        from utils.cli_deploy import validate_candidate\n"
        "        validate_candidate(root, sys.argv[1], sys.argv[3])",
        task_file,
        serialized_sources,
        *([validation_base] if validation_base is not None else []),
    ]
    result = subprocess.run(
        command,
        cwd=target,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode:
        error = Blocked(
            f"Model guard failed (exit {result.returncode}); worktree retained\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
        error.diagnostics = {
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
        raise error
    # CLI stdout is reserved for its single JSON result, including successful warnings.
    for stream in ("stdout", "stderr"):
        diagnostic = getattr(result, stream)
        if diagnostic:
            print(
                "Model guard " + stream + ":\n" + diagnostic,
                file=sys.stderr,
                end="" if diagnostic.endswith("\n") else "\n",
            )


def _commit_preconditions(
    target,
    state,
    changed,
    text,
    parsed_operation,
    *,
    scope_paths,
    published_head=None,
    ordinary_model=False,
    checkout=None,
):
    if checkout is None:
        idle_git(target)
    tasks.validate_contract(target, state["task_file"], text)
    if state["commit"] and not state["verified"]:
        raise Blocked(
            "task commit verification failed; review required before any retry"
        )
    declared = tasks.paths_in(text, "## Modified files")
    allowed = tasks.paths_in(text, "## Allowed paths")
    if scope_paths - declared or any(
        not any(tasks.matches(p, pattern) for pattern in allowed) for p in scope_paths
    ):
        outside = sorted(
            scope_paths - declared
            | {
                p
                for p in scope_paths
                if not any(tasks.matches(p, pattern) for pattern in allowed)
            }
        )
        raise Blocked(
            "integration changes are outside the exact task contract: "
            + ", ".join(outside)
        )
    if any(p.startswith("tasks/") for p in changed):
        raise Blocked("contracts must remain ignored; nothing committed")
    head = checkout.head if checkout else output(target, "rev-parse", "HEAD")
    if published_head is not None:
        if not ancestor(target, published_head, state["branch"]):
            raise Blocked("PR update must descend from the published HEAD")
    elif not ordinary_model and head != state["tip"]:
        raise Blocked("unexpected commits on task branch; review required")
    if (
        published_head is None
        and not ordinary_model
        and state["commit"]
        and changed
        and not (state["commit"] == head == state.get("validation_base"))
    ):
        validation_base = state.get("validation_base", state.get("start"))
        framework_candidate = (
            validation_base
            and state["commit"] == head
            and tasks.final_framework_task(text, scope_paths)
            and ancestor(target, validation_base, state["branch"])
        )
        if not framework_candidate and (
            parsed_operation is None or parsed_operation.action != "model-delete"
        ):
            raise Blocked(
                "task changed after commit; rerun its workflow before integration"
            )
    return head


@dataclass(frozen=True)
class LocalChanges:
    common: Path
    checkout: worktree_state.LocalCheckout
    working: set[str]
    total: set[str]


def local_changes(root, common, state, *, checkout=None):
    """Resolve the task boundary once per checkout inspection, before any mutation."""
    checkout = checkout or worktree_state.local_checkout(root, common, state)
    working = _without_ruff_cache(checkout.root, checkout.changes)
    start = worktree_state._task_history(
        checkout.root, state["task_file"], state, merge_base=True, head=checkout.head
    )
    if start == checkout.head:
        return LocalChanges(common, checkout, working, working)
    committed = paths(
        checkout.root, "diff", "--no-renames", "--name-only", "-z", start, checkout.head
    )
    return LocalChanges(common, checkout, working, working | _without_ruff_cache(checkout.root, committed))


def integration_changed_paths(target, task_file):
    return _without_ruff_cache(
        target,
        changed_paths(target) | (committed_task_paths(target, task_file) or set()),
    )


def _block_invalid_model_contract(text, name):
    errors = tasks.model_only_declaration_errors(text, name)
    if errors:
        raise Blocked(
            "Model-only Task contract invalid.\n\n"
            + "\n".join(errors)
            + "\n\nCorrect the existing Task contract and retry finalize. "
            "Keep the Task running and retain its worktree."
        )


def _prepare_commit(
    root,
    path,
    state,
    target,
    *,
    pr_update=False,
    prepare_only=False,
    local=None,
):
    if state.get("baseSyncIntent") or state.get("latestBaseSync"):
        raise Blocked("previous base synchronization did not finish; retain worktree for review")
    changed = local.working if local else _without_ruff_cache(target, changed_paths(target))
    task_id = state["task_id"]
    sync_base = state.get("prUpdate", {}).get("syncBase") if pr_update else None
    model_changes = local.total if local else (
        changed
        | paths(target, "diff", "--no-renames", "--name-only", "-z", sync_base, "HEAD")
        if sync_base
        else integration_changed_paths(target, state["task_file"])
    )
    contract = tasks.read_task_snapshot(target, state["task_file"], live=True).text
    _block_invalid_model_contract(contract, state["task_file"])
    operation = tasks.final_model_task(contract, model_changes)
    parsed_operation = tasks.model_operation(contract)
    ordinary_model = (
        operation
        and parsed_operation is None
        and tasks.model_refactor(contract) is None
        and not pr_update
        and state.get("integrationMode") != "pr"
    )
    head = _commit_preconditions(
        target,
        state,
        changed,
        contract,
        parsed_operation,
        scope_paths=model_changes,
        published_head=state["prUpdate"]["previousCandidate"] if pr_update else None,
        ordinary_model=ordinary_model,
        checkout=local.checkout if local else None,
    )
    if ordinary_model:
        base = state.get("validation_base", state["start"])
        if git(
            target, "merge-base", "--is-ancestor", base, head, check=False
        ).returncode or output(target, "rev-list", "--merges", base + ".." + head):
            raise Blocked(
                f"cannot reconstruct a linear Task candidate: HEAD {head}, base {base}"
            )
    if not local and not pr_update and state.get("integrationMode") != "pr":
        base_worktree(root, state)
    if (
        not pr_update
        and not prepare_only
        and state.get("integrationMode") != "pr"
    ):
        latest = (
            worktree_state.local_checkout(root, local.common, state, base=True).head
            if local else output(root, "rev-parse", f"refs/heads/{state['base']}")
        )
        if latest != state.get("validation_base", state["start"]):
            raise NeedsSync(latest)
    if not operation and (
        "- Workflow: `import`" in tasks.section(contract, "## Task contract")
        or "## Out-of-task FAIL approvals" in contract
        or any(p.startswith("model/") or p == PROJECT_FILENAME for p in model_changes)
    ):
        integration_task(target, state)
        index = output(
            target, "diff", "--cached", "--raw", "--no-abbrev", "--no-renames"
        )
        before = {
            p: (target / p).read_bytes() if (target / p).is_file() else None
            for p in changed
        }
        _run_model_guard(target, state["task_file"])
        changed = _without_ruff_cache(target, changed_paths(target))
        current = tasks.read_task_snapshot(target, state["task_file"], live=True).text
        if (
            output(target, "diff", "--cached", "--raw", "--no-abbrev", "--no-renames")
            != index
        ):
            raise Blocked("task index changed during Model guard; retain worktree")
        if current != contract:
            raise Blocked("task contract changed during Model guard; retain worktree")
        after = {
            p: (target / p).read_bytes() if (target / p).is_file() else None
            for p in changed
        }
        for p in before.keys() | after.keys():
            if p not in before or p not in after or before[p] != after[p]:
                raise Blocked(
                    "task changes changed during Model guard; retain worktree: " + p
                )
        integration_task(target, state)
        head = _commit_preconditions(
            target,
            state,
            changed,
            current,
            parsed_operation,
            scope_paths=model_changes,
            published_head=state["prUpdate"]["previousCandidate"]
            if pr_update
            else None,
            ordinary_model=ordinary_model,
        )
    if changed:
        whitespace = git(target, "config", "--get", "core.whitespace", check=False)
        if whitespace.returncode not in (0, 1):
            raise Blocked("cannot determine Git whitespace checks")
        rules = (
            whitespace.stdout.strip() or "blank-at-eol,blank-at-eof,space-before-tab"
        )
        diff_check = ("-c", "core.whitespace=" + rules + ",cr-at-eol", "diff")
        git(target, *diff_check, "--check")
        git(target, *diff_check, "--cached", "--check")
        literal = [f":(top,literal){p}" for p in sorted(changed)]
        git(target, "add", "--", *literal)
        # Staged edits canceled by working-tree edits are an effective zero-change task.
        changed = paths(target, "diff", "--cached", "--no-renames", "--name-only", "-z")
    if changed:
        tree = output(target, "write-tree")
        message = (
            f"task({task_id}): Model operation candidate"
            if operation
            else f"task({task_id}): completed task"
        )
        git(target, "commit", "-m", message)
        if local:
            # One commit record, then NUL-delimited paths. Do not strip path whitespace.
            record = git(
                target, "diff-tree", "-r", "-z", "--no-renames", "--name-only",
                "--format=%H %P %T", "HEAD", check=False,
            )
            header, separator, names = record.stdout.partition("\0\n")
            revisions = header.split() if separator and not record.returncode else []
            if not revisions:
                # Preserve the actual commit even if the hook produced an empty
                # tree diff or inspection failed. Verification below must fail.
                revisions = [output(target, "rev-parse", "HEAD")]
            actual = set(filter(None, names.split("\0")))
        else:
            revisions = [output(target, "rev-parse", "HEAD")]
        state["commit"] = revisions[0]
        state["tip"] = state["commit"]
        state["verified"] = False
        save(path, state)  # Preserve the task commit before touching the latest base.
        if not local:
            revisions.extend([
                output(target, "rev-parse", "HEAD^"),
                output(target, "rev-parse", "HEAD^{tree}"),
            ])
            actual = paths(target, "diff", "--no-renames", "--name-only", "-z", head, "HEAD")
        if revisions[1:] != [head, tree] or actual != changed:
            raise Blocked("commit differs from the task changes; review required")
        state["verified"] = True
        save(path, state)
    elif ordinary_model and (state["tip"] != head or state["commit"] != head):
        state.update(tip=head, commit=head, verified=True)
        save(path, state)
    if local:
        current = worktree_state.local_checkout(root, local.common, state)
        expected = state["commit"] if changed else head
        if current.head != expected or _without_ruff_cache(target, current.changes):
            raise Blocked("task worktree changed during commit; review required")
        if prepare_only:
            return current.head
        if pr_update:
            state.update(tip=current.head, commit=current.head, verified=True)
            save(path, state)
            return current
        if state.get("integrationMode") == "pr":
            latest = state.get("validation_base", state["start"])
            if latest != head:
                changed = paths(
                    target, "diff", "--no-renames", "--name-only", "-z", latest, current.head
                )
            return latest, current.head, changed
        base = worktree_state.local_checkout(root, local.common, state, base=True)
        if base.head != latest:
            raise NeedsSync(base.head)
        if base.head != head and not ancestor(target, base.head, state["branch"]):
            raise Blocked("recorded base is not an ancestor of the candidate; review required")
        # Reuse the verified commit diff only for this exact pair of revisions.
        if base.head != head:
            changed = paths(
                target, "diff", "--no-renames", "--name-only", "-z", base.head, current.head
            )
        return base.head, current.head, changed
    if _without_ruff_cache(target, changed_paths(target)):
        raise Blocked("task worktree changed during commit; review required")
    if prepare_only:
        return None
    if state.get("integrationMode") == "pr" and not pr_update:
        return state.get("validation_base", state["start"])
    if pr_update:
        # Published history is never rebased during PR updates.
        state.update(tip=output(target, "rev-parse", "HEAD"), verified=True)
        state["commit"] = state["tip"]
        save(path, state)
        return None
    base = base_worktree(root, state)
    latest = output(root, "rev-parse", f"refs/heads/{state['base']}")
    if git(
        target, "merge-base", "--is-ancestor", latest, "HEAD", check=False
    ).returncode:
        raise Blocked(
            "recorded base is not an ancestor of the candidate; review required"
        )
    if _without_ruff_cache(target, changed_paths(target)):
        raise Blocked("task worktree changed before merge; review required")
    base = base_worktree(
        root, state
    )  # Recheck dirty/operation state immediately before merge.
    current_base = output(base, "rev-parse", "HEAD")
    if current_base != latest:
        raise NeedsSync(current_base)
    return latest


class _PythonQualityFailure(Blocked):
    pass


def _require_python_quality(target, candidate, changed) -> bool:
    """Check the committed tree in the registered environment before publication."""
    configs = {
        "pyproject.toml", "ruff.toml", ".ruff.toml", ".gitignore", ".ignore", ".gitattributes",
    }
    triggers = {python_env.REQUIREMENTS, ".github/workflows/python-quality.yml"}
    if not any(
        path in triggers
        or (
            Path(path).name in configs
            and (
                path.startswith("framework/scripts/")
                or Path(path).parent in {Path("."), Path("framework")}
            )
        )
        or (path.startswith("framework/scripts/") and path.endswith(".py"))
        for path in changed
    ):
        return False

    interpreter, environment, identity = python_env.quality_environment(target)
    # Ruff can discover config or sources outside the index in a live worktree.
    with tempfile.TemporaryDirectory(prefix="blueprint-python-quality-") as directory:
        snapshot = Path(directory) / "candidate"
        git(
            target, "clone", "--quiet", "--shared", "--no-checkout", "--", target, snapshot
        )
        git(snapshot, "checkout", "--quiet", "--detach", candidate)
        result = subprocess.run(
            [str(interpreter), "-B", "framework/scripts/python_quality.py"],
            cwd=snapshot,
            env=environment,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.returncode:
            error = _PythonQualityFailure("Python Quality failed; publication refused")
            error.diagnostics = dict(
                returncode=result.returncode, stdout=result.stdout, stderr=result.stderr
            )
            raise error
    if python_env.quality_environment(target) != (interpreter, environment, identity):
        raise Blocked("Python Quality environment changed during validation")
    return True

def finalize(
    where,
    task_id,
    *,
    create_pr=False,
    draft=False,
):
    root, common, path, state = load(where, task_id)
    if (
        create_pr
        and not state["merged"]
        and cli_deploy.is_cli(
            tasks.read_task_snapshot(
                Path(state["worktree"]), state["task_file"], live=True
            ).text
        )
    ):
        raise Blocked("PR publication is unavailable for Deploy tasks")
    if create_pr and state["merged"]:
        raise Blocked(
            "PR publication is unavailable for merged tasks"
        )
    publication = module("worktree/worktree_pr.py", "worktree.worktree_pr")
    with publication.publication_lock(path):
        loaded = reload_task(root, common, task_id)
        state = loaded[3]
        if state["merged"]:
            if create_pr:
                raise Blocked(
                    "PR publication is unavailable for merged tasks"
                )
            return _finalize(root, task_id)
        if create_pr:
            return publication.finalize(
                root, task_id, draft=draft, loaded=loaded
            )
        if state.get("integrationMode") == "pr":
            raise Blocked(
                "Task selected PR publication; use finalize --create-pr"
            )
        return _finalize(root, task_id, loaded=loaded)


def _finalize(where, task_id, *, loaded=None):
    root, common, path, state = loaded or load(where, task_id)
    if not state["merged"]:
        if state.get("python_setup", {}).get("status") != "ready":
            raise Blocked("Python setup is incomplete; retry setup before integration")
        local = local_changes(root, common, state)
        target, changes = local.checkout.root, local.total
        text = tasks.read_task_snapshot(target, state["task_file"], live=True).text
        _block_invalid_model_contract(text, state["task_file"])
        if tasks.final_model_task(text, changes) or tasks.final_framework_task(text, changes):
            interpreter, environment = (
                python_env.runtime(target)
                if state.get("integrationMode") == "pr"
                else python_env.runtime(target, repository=(target, common, root))
            )
            command = [
                str(interpreter),
                "-B",
                "-c",
                f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r}); "
                "from worktree.worktree_task import _integrate_model; "
                "_integrate_model(sys.argv[1], sys.argv[2])",
                str(root),
                task_id,
            ]
            result = subprocess.run(
                command,
                cwd=target,
                env=environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if result.returncode:
                error = Blocked(
                    "final candidate integration failed; worktree retained: "
                    + (result.stderr or result.stdout).strip()
                )
                error.diagnostics = dict(
                    returncode=result.returncode, stdout=result.stdout, stderr=result.stderr
                )
                raise error
            if result.stdout.startswith("NEEDS_SYNC="):
                return needs_sync(result.stdout.removeprefix("NEEDS_SYNC=").strip())
            if state.get("integrationMode") == "pr":
                return reload_task(root, common, task_id)[3]
            # The surviving launcher owns cleanup, after the registered child exits.
            return automatic_cleanup(root, task_id, publication_held=True)
        lines = tasks.section(text, "## Task contract")
        workflows = [line for line in lines if re.match(r"-\s*Workflow\b", line)]
        if len(workflows) <= 1 and tasks.status(text) == "running":
            corrected = re.sub(
                r"(?ms)^## Task contract\n.*?(?=^## |\Z)",
                lambda _: "## Task contract\n"
                + "\n".join(line for line in lines if line not in workflows)
                + "\n- Workflow: `update`\n",
                text,
                count=1,
            )
            if tasks.final_model_task(
                corrected,
                changes,
            ):
                current = (
                    workflows[0].partition(":")[2].strip().strip("`")
                    if workflows
                    else "missing"
                )
                raise Blocked(
                    f"Model-only finalize: set `Workflow: update` (current: {current}), "
                    "and keep task status running."
                )
    with lifecycle_lock(root):
        if path.with_suffix(".setup-lock").exists():
            raise Blocked("Python setup busy; integration refused")
        if state.get("python_setup", {}).get("status") != "ready":
            raise Blocked("Python setup is incomplete; retry setup before integration")
        if state["merged"]:
            return cleanup_state(root, path, state)
        pr = state.get("integrationMode") == "pr"
        if load(root, task_id, resolved=(root, common))[3] != state:
            raise Blocked("lifecycle changed before commit")
        local = local_changes(root, common, state)
        target = local.checkout.root
        integration_task(target, state, local=local)
        latest, expected, model_paths = _prepare_commit(root, path, state, target, local=local)
        contract = tasks.read_task_snapshot(target, state["task_file"], live=True).raw
        direct_cli = cli_deploy.is_cli(contract.decode("utf-8"))
        if (
            any(p.startswith("model/") or p == PROJECT_FILENAME for p in model_paths)
            or b"- Workflow: `import`" in contract
            or b"## Out-of-task FAIL approvals" in contract
            or direct_cli
        ):
            _run_model_guard(
                target,
                state["task_file"],
                sources=model_paths,
                **({"validation_base": latest} if direct_cli else {}),
            )
        if not pr:
            _require_python_quality(target, expected, model_paths)
            _check_local_merge(
                root, common, state, target, expected, latest,
                mismatch="validated candidate or Task changed before publication",
            )
        elif _without_ruff_cache(
            target, worktree_state.working_changes(target, expected_head=expected)
        ):
            raise Blocked("validated candidate or Task changed before publication")
        if tasks.read_task_snapshot(target, state["task_file"], live=True).raw != contract:
            raise Blocked("validated candidate or Task changed before publication")
        if pr:
            return module("worktree/worktree_pr.py", "worktree.worktree_pr").prepare(
                root, path, state, latest, expected, common=common
            )
        _merge_local(root, state, expected)
        state["merged"] = expected
        save(path, state)
        return cleanup_state(root, path, state)


@dataclass(frozen=True)
class FinalCandidate:
    root: Path
    definitions_root: Path
    task_file: str
    task_text: str
    base_commit: str
    candidate_head: str
    changed_paths: frozenset[str]
    scope: frozenset[tuple[str, str, str]]
    deploy_source_root: Path | None = None
    local_repository: tuple[Path, Path] | None = None
    pr_mode: bool = False


@dataclass(frozen=True)
class _ValidatedCandidate:
    candidate: FinalCandidate
    returncode: int


def prepare_integration(where: Path, task_id: str) -> FinalCandidate:
    return _worktree_runtime().prepare_integration(where, task_id)


def validate_final_candidate(candidate: FinalCandidate) -> _ValidatedCandidate:
    return _worktree_runtime().validate_final_candidate(candidate)


def _check_local_merge(
    root, common, state, expected_root, head, base_head, *,
    mismatch="validated candidate/base changed; no merge",
):
    target = worktree_state.local_checkout(root, common, state)
    if (
        target.root != expected_root
        or target.head != head
        or _without_ruff_cache(target.root, target.changes)
    ):
        raise Blocked(mismatch)
    base = worktree_state.local_checkout(root, common, state, base=True)
    if base.head != base_head:
        raise NeedsSync(base.head)


def _merge_local(root, state, expected):
    git(root, "merge", "--ff-only", "--no-autostash", expected)
    if output(root, "rev-parse", "HEAD", "refs/heads/" + state["base"]).splitlines() != [
        expected, expected
    ]:
        raise Blocked("merge result differs from validated candidate")


def merge_validated_candidate(result: _ValidatedCandidate) -> dict:
    """Consume a successful in-call validation, complete status and ff-only merge.

    Rechecks exact HEAD/base/clean state and the validated task body under the
    lifecycle lock. No rebase, regeneration, validation rerun or cleanup here.
    """
    if not isinstance(result, _ValidatedCandidate) or result.returncode:
        raise Blocked("final candidate validation failed; no merge")
    candidate = result.candidate
    task_id = Path(candidate.task_file).stem
    # Reuse only the location of the lock. Both checkout identities and
    # lifecycle contents must be checked after validation, under that lock.
    if candidate.local_repository:
        root, _ = candidate.local_repository
        if root.resolve() != root or not root.is_dir():
            raise Blocked("primary checkout changed during validation")
    else:
        root, _, _, _ = load(candidate.root, task_id)
    with lifecycle_lock(root):
        if candidate.local_repository:
            root, common, path, state = reload_task(root, candidate.local_repository[1], task_id)
            if candidate.pr_mode != (state.get("integrationMode") == "pr"):
                raise Blocked("integration mode changed during validation")
        else:
            root, common, path, state = load(candidate.root, task_id)
        local = state.get("integrationMode") != "pr"
        if local:
            target = candidate.root
            _check_local_merge(root, common, state, target, candidate.candidate_head, candidate.base_commit)
        else:
            checkout = worktree_state.local_checkout(root, common, state)
            target = checkout.root
            if (
                target != candidate.root
                or _without_ruff_cache(target, checkout.changes)
                or checkout.head != candidate.candidate_head
            ):
                raise Blocked("validated candidate/base changed; no merge")
        if paths(target, "ls-files", "-z", "tasks"):
            raise Blocked("contracts must remain ignored; no status commit")
        task_path = target / candidate.task_file
        text = tasks.read_task_snapshot(target, candidate.task_file, live=True).text
        if text != candidate.task_text:
            raise Blocked("validated task contract changed; no merge")
        completed = (
            tasks.set_status(text, "completed")
            if tasks.status(text) == "running"
            else text
        )
        if local:
            if _require_python_quality(target, candidate.candidate_head, candidate.changed_paths):
                _check_local_merge(root, common, state, target, candidate.candidate_head, candidate.base_commit)
        if tasks.read_task_snapshot(target, candidate.task_file, live=True).text != text:
            raise Blocked("validated state changed during task completion; no merge")
        if not local:
            if text != completed:
                tasks.atomic_files({task_path: completed}, staging_directory=target)
            return module("worktree/worktree_pr.py", "worktree.worktree_pr").prepare(
                root, path, state, candidate.base_commit, candidate.candidate_head, common=common
            )
        _merge_local(root, state, candidate.candidate_head)
        state["merged"] = candidate.candidate_head
        save(path, state)
        if text != completed:
            tasks.atomic_files({task_path: completed}, staging_directory=target)
        return state


def _integrate_model(where, task_id):
    """Internal registered-runtime composition; diagnostics remain outside CLI JSON."""
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        prefix="blueprint-model-integration-",
        suffix=".log",
        delete=False,
    ) as log:
        try:
            with redirect_stdout(log), redirect_stderr(log):
                candidate = prepare_integration(Path(where), task_id)
                result = validate_final_candidate(candidate)
                merge_validated_candidate(result)
        except NeedsSync as notice:
            print("NEEDS_SYNC=" + notice.base)
            return
        except (OSError, ValueError, KeyError, TypeError) as error:
            if details := getattr(error, "diagnostics", None):
                print(details["stdout"], file=sys.stdout, end="")
                print(details["stderr"], file=sys.stderr, end="")
            raise Blocked(str(error) + "; integration log: " + log.name) from error


def _linear_history(target, parent, head):
    """Read a pinned range once. Require an exact parent chain, including empty ranges."""
    records = git(
        target, "log", "--reverse", "--no-show-signature", "--no-notes", "-z",
        "--format=%H%x00%P%x00%T%x00%an%n%ae%n%aI%n%B", parent + ".." + head,
    ).stdout
    history = {}
    if records:
        fields = records.removesuffix("\0").split("\0")
        if not records.endswith("\0") or len(fields) % 4:
            raise Blocked("invalid base rebase history")
        for index in range(0, len(fields), 4):
            commit, actual, tree, metadata = fields[index:index + 4]
            if actual != parent:
                raise Blocked("task history is not linear from its recorded base; review required")
            history[commit] = (tree, metadata)
            parent = commit
    if parent != head:
        raise Blocked("base rebase has unexpected commit parents")
    return history


def verify_rebase_commits(
    target, old_commits, new_commits, old_parent, new_parent, *, new_history=None
):
    old_history = _linear_history(target, old_parent, old_commits[-1] if old_commits else old_parent)
    if new_history is None:
        new_history = _linear_history(target, new_parent, new_commits[-1] if new_commits else new_parent)
    if list(old_history) != old_commits or list(new_history) != new_commits:
        raise Blocked("base rebase has unexpected commit parents")
    for old, new in zip(old_commits, new_commits, strict=True):
        # A temporary commit makes Git use the original parent as the merge base.
        synthetic = output(
            target,
            "-c",
            "user.name=Blueprint verification",
            "-c",
            "user.email=blueprint-verification@invalid",
            "-c",
            "commit.gpgsign=false",
            "commit-tree",
            new_parent + "^{tree}",
            "-p",
            old_parent,
            "-m",
            "Rebase verification",
        )
        replay = git(target, "merge-tree", "--write-tree", synthetic, old, check=False)
        if (
            replay.returncode
            or not replay.stdout.splitlines()
            or replay.stdout.splitlines()[0]
            != new_history[new][0]
            or old_history[old][1] != new_history[new][1]
        ):
            raise Blocked("base rebase commit differs from its intended replay")
        old_parent, new_parent = old, new
    return old_parent, new_parent


def sync_latest_base(where, task_id, expected_base):
    """Replay a reviewed local task history onto the latest base without validation."""
    root, _, path, _ = load(where, task_id)
    publication = module("worktree/worktree_pr.py", "worktree.worktree_pr")
    with publication.publication_lock(path):
        with lifecycle_lock(root):
            root, common, path, state = load(root, task_id)
            if (
                state.get("prPublication")
                or state.get("integrationMode") == "pr"
                or state["merged"]
                or state.get("baseSyncIntent")
            ):
                raise Blocked("local base sync requires an ordinary unmerged Task")
            if (
                path.with_suffix(".setup-lock").exists()
                or state.get("python_setup", {}).get("status") != "ready"
            ):
                raise Blocked("Python setup must finish before base sync")
            if state.get("latestBaseSync"):
                raise Blocked("previous base rebase outcome is unknown; retain worktree for review")
            local = local_changes(root, common, state)
            target = local.checkout.root
            latest = worktree_state.local_checkout(root, common, state, base=True).head
            if not expected_base or latest != expected_base:
                raise Blocked("review the exact latest base before sync")
            text = tasks.read_task_snapshot(target, state["task_file"], live=True).text
            if tasks.status(text) not in {"running", "completed"}:
                raise Blocked("base sync requires a running/completed Task")
            if latest == state.get("validation_base", state["start"]):
                ordinary_model = (
                    tasks.final_model_task(text, local.total)
                    and tasks.model_operation(text) is None
                    and tasks.model_refactor(text) is None
                )
                if ordinary_model:
                    head = local.checkout.head
                    unchanged = (
                        not local.checkout.changes
                        and state["tip"] == head
                        and state["commit"] == head
                    )
                    candidate = _prepare_commit(
                        root, path, state, target, prepare_only=True, local=local
                    )
                    return {
                        **state,
                        "status": "ok" if unchanged and candidate == head else "needs_validation",
                        "candidate": candidate,
                    }
                if (
                    local.checkout.changes or local.checkout.head != state["tip"]
                ):
                    raise Blocked("task candidate changed; review required")
                return {
                    **state,
                    "status": "ok",
                    "candidate": state["tip"],
                }
            head = _prepare_commit(root, path, state, target, prepare_only=True, local=local)
            old_base = state.get("validation_base", state["start"])
            commits = list(_linear_history(target, old_base, head))
            synthetic = output(
                target,
                "-c", "user.name=Blueprint verification",
                "-c", "user.email=blueprint-verification@invalid",
                "-c", "commit.gpgsign=false",
                "commit-tree", latest + "^{tree}", "-p", old_base,
                "-m", "Base sync verification",
            )
            tree_result = git(
                target, "merge-tree", "--write-tree", synthetic, head, check=False
            )
            if tree_result.returncode:
                raise Blocked(
                    "base and Task conflict; retain the committed candidate for review"
                )
            tree = tree_result.stdout.splitlines()[0]
            if not re.fullmatch(r"[0-9a-f]{40,64}", tree):
                raise Blocked("cannot determine the base merge tree")
            candidate_paths = paths(
                target, "diff", "--no-renames", "--name-only", "-z", latest, tree
            )
            declared = tasks.paths_in(text, "## Modified files")
            allowed = tasks.paths_in(text, "## Allowed paths")
            if candidate_paths - declared or any(
                not any(tasks.matches(p, pattern) for pattern in allowed)
                for p in candidate_paths
            ):
                raise Blocked(
                    "base merge changes are outside the exact task contract"
                )
            intent = state["latestBaseSync"] = {
                "head": head,
                "oldBase": old_base,
                "commits": commits,
                "base": latest,
                "tree": tree,
                "taskHash": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            }
            save(path, state)
            current = worktree_state.local_checkout(root, common, state)
            if (
                intent["base"] != latest
                or intent["taskHash"]
                != hashlib.sha256(text.encode("utf-8")).hexdigest()
                or tasks.read_task_snapshot(target, state["task_file"], live=True).text
                != text
                or current.changes
            ):
                raise Blocked("base sync intent or Task changed; review required")
            sync_base = intent["base"]
            if current.head != intent["head"]:
                raise Blocked("task HEAD changed before base rebase; retain worktree for review")
            result = git(
                target,
                "-c",
                "rebase.updateRefs=false",
                "rebase",
                "--no-autostash",
                "--no-fork-point",
                "--reapply-cherry-picks",
                "--empty=keep",
                "--onto",
                sync_base,
                intent["oldBase"],
                check=False,
            )
            if result.returncode:
                raise Blocked(
                    "base rebase failed; retain worktree and Git operation for review: "
                    + (result.stderr.strip() or result.stdout.strip())
                )
            current = worktree_state.local_checkout(root, common, state)
            head = current.head
            history = _linear_history(target, sync_base, head)
            commits = list(history)
            tree = history[head][0] if history else output(target, "rev-parse", head + "^{tree}")
            if (
                len(commits) != len(intent["commits"])
                or tree != intent["tree"]
                or current.changes
                or tasks.read_task_snapshot(target, state["task_file"], live=True).text
                != text
            ):
                raise Blocked(
                    "base rebase differs from its recorded intent; review required"
                )
            if (
                intent["oldBase"] != state.get("validation_base", state["start"])
                or intent["head"] != state["tip"]
            ):
                raise Blocked("base rebase intent has unexpected Task history")
            old_parent, new_parent = verify_rebase_commits(
                target, intent["commits"], commits, intent["oldBase"], sync_base, new_history=history
            )
            if old_parent != intent["head"] or new_parent != head:
                raise Blocked("base rebase history differs from its recorded intent")
            current_base = worktree_state.local_checkout(root, common, state, base=True).head
            current = worktree_state.local_checkout(root, common, state)
            if (
                (latest != current_base and git(
                    root, "merge-base", "--is-ancestor", latest, current_base, check=False
                ).returncode)
                or current.head != head
                or current.changes
                or tasks.read_task_snapshot(target, state["task_file"], live=True).text
                != text
            ):
                raise Blocked("base or Task changed during rebase verification")
            state.update(
                tip=head, commit=head, verified=True, validation_base=sync_base
            )
            del state["latestBaseSync"]
            save(path, state)
            if current_base != sync_base:
                return needs_sync(current_base)
            old_tree, old_base_tree, base_tree = output(
                target, "rev-parse", intent["head"] + "^{tree}",
                intent["oldBase"] + "^{tree}", sync_base + "^{tree}",
            ).splitlines()
            unchanged_task = old_tree == old_base_tree and intent["tree"] == base_tree
            return {
                **state,
                "status": "ok" if unchanged_task else "needs_validation",
                "latest_base": sync_base,
                "candidate": head,
            }


def sync_base(where, task_id, expected_base):
    """Explicit fresh-task base FF, preserving reviewed uncommitted paths externally.

    No task commit is created and no own committed history is removed. Overlapping
    candidates must already contain the reviewed upstream changes; their bytes are
    preserved exactly. This is a base update, never a validation/completion receipt.
    """

    root, _, path, state = load(where, task_id)
    pr_mode = state.get("integrationMode") == "pr"
    publication_lock = (
        module("worktree/worktree_pr.py", "worktree.worktree_pr").publication_lock(path)
        if pr_mode
        else nullcontext()
    )
    with publication_lock, lifecycle_lock(root):
        root, common, path, state = load(root, task_id)
        if (state.get("integrationMode") == "pr") != pr_mode:
            raise Blocked("Task integration mode changed before base sync")
        if pr_mode and (
            any(key in state for key in ("prPublication", "prUpdate", "githubMerged"))
            or state.get("verified")
            or state.get("latestBaseSync")
            or path.with_suffix(".setup-lock").exists()
            or state.get("python_setup", {}).get("status") != "ready"
        ):
            raise Blocked("PR Task intent is immutable; base sync refused")
        checkout = worktree_state.local_checkout(root, common, state)
        target = checkout.root
        text = tasks.read_task_snapshot(target, state["task_file"], live=True).text
        tasks.validate_contract(target, state["task_file"], text)
        if tasks.status(
            text
        ) != "running" or "- Task type: `governance`" not in tasks.section(
            text, "## Task contract"
        ):
            raise Blocked("base sync requires the running governance Task")
        base = output(root, "rev-parse", "refs/heads/" + state["base"])
        if not expected_base or base != expected_base:
            raise Blocked("review the exact latest base before sync")
        if (
            state["commit"]
            or state["merged"]
            or state["tip"] != state.get("validation_base", state["start"])
        ):
            raise Blocked(
                "fresh uncommitted tasks only; committed candidates retain normal integration"
            )
        if paths(target, "diff", "--cached", "--name-only", "-z"):
            raise Blocked("preserve/review the staged index before base sync")
        if state.get("baseSyncIntent"):
            raise Blocked("previous base synchronization did not finish; retain worktree for review")
        head = checkout.head
        if (
            head != state["tip"]
            or git(
                target, "merge-base", "--is-ancestor", head, base, check=False
            ).returncode
        ):
            raise Blocked(
                "base sync requires a proven fast-forward from the lifecycle tip"
            )
        changed = checkout.changes
        if changed - tasks.paths_in(
            text, "## Modified files"
        ) or changed - tasks.paths_in(text, "## Allowed paths"):
            raise Blocked("unregistered dirty changes before base sync")
        upstream = paths(
            target, "diff", "--name-only", "--no-renames", "-z", head, base
        )
        overlap = changed & upstream
        backup = Path(tempfile.mkdtemp(prefix="blueprint-base-sync-"))
        files = {}
        blobs = worktree_state.sync_blobs(target, head, base, overlap)
        for number, relative in enumerate(sorted(overlap)):
            actual = tasks.safe_path(target, relative)
            if actual.exists() and not actual.is_file():
                raise Blocked(
                    "base sync requires reviewed existing regular overlapping files"
                )
            raw = actual.read_bytes() if actual.is_file() else None
            file = backup / str(number)
            if raw is not None:
                file.write_bytes(raw)
            files[relative] = {
                "backup": str(file) if raw is not None else None,
                "sha256": hashlib.sha256(raw).hexdigest()
                if raw is not None
                else None,
                "old": hashlib.sha256(blobs[head, relative]).hexdigest(),
                "base": hashlib.sha256(blobs[base, relative]).hexdigest(),
            }
        intent = {
            "head": head,
            "base": base,
            "files": files,
            "contract": hashlib.sha256(text.encode()).hexdigest(),
        }
        state["baseSyncIntent"] = intent
        save(path, state)
        if (
            intent["base"] != base
            or intent["contract"] != hashlib.sha256(text.encode()).hexdigest()
        ):
            raise Blocked("base sync intent/contract changed")
        head = output(target, "rev-parse", "HEAD")
        if head not in {intent["head"], base}:
            raise Blocked("base sync HEAD changed outside its intent")
        for relative, record in intent["files"].items():
            actual = tasks.safe_path(target, relative)
            if (
                record["backup"] is not None
                and sha(Path(record["backup"])) != record["sha256"]
            ) or (sha(actual) if actual.is_file() else None) not in {
                record["sha256"],
                record["old"],
                record["base"],
            }:
                raise Blocked("base sync candidate changed; retain external backup")
        if head == intent["head"]:
            for relative in intent["files"]:
                (target / relative).write_bytes(blobs[head, relative])
            outcome = git(
                target, "merge", "--ff-only", "--no-autostash", base, check=False
            )
            if outcome.returncode:
                for relative, record in intent["files"].items():
                    if record["backup"] is None:
                        (target / relative).unlink(missing_ok=True)
                    else:
                        (target / relative).write_bytes(
                            Path(record["backup"]).read_bytes()
                        )
                raise Blocked(
                    "base fast-forward failed; candidates restored: "
                    + outcome.stderr.strip()
                )
        for relative, record in intent["files"].items():
            if record["backup"] is None:
                (target / relative).unlink(missing_ok=True)
            else:
                (target / relative).write_bytes(Path(record["backup"]).read_bytes())
        if output(target, "rev-parse", "HEAD") != base:
            raise Blocked("base sync result differs from pinned base")
        state["tip"] = base
        state["validation_base"] = base
        state.setdefault("baseSyncs", []).append(state.pop("baseSyncIntent"))
        save(path, state)
        return state


def _worktree_runtime():
    return module("worktree/worktree_runtime.py", "worktree.worktree_runtime")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, epilog="run [Python arguments] or run --command CLI [arguments]: execute in the registered Python environment"
    )
    parser.add_argument(
        "command",
        choices=(
            "create",
            "setup",
            "finalize",
            "cleanup",
            "branch-delete",
            "pr-select",
            "pr-update",
            "pr-sync-base",
            "pr-merge",
            "pr-status",
            "pr-close",
            "pr-draft",
            "pr-ready",
            "sync-base",
            "sync-latest-base",
        ),
    )
    parser.add_argument("--repository-root", type=Path, default=Path.cwd())
    parser.add_argument("--task-name")
    parser.add_argument("--task-id")
    parser.add_argument(
        "--branch", help="One explicit orphan local codex/worktree branch"
    )
    parser.add_argument(
        "--pr", help="Explicit PR number or URL for pr-close after cleanup"
    )
    parser.add_argument(
        "--draft",
        action="store_true",
        help="Create a Draft PR; never changes an existing PR's draft state",
    )
    parser.add_argument(
        "--merge-method", choices=("merge", "squash", "rebase"), default=None
    )
    parser.add_argument(
        "--create-pr",
        action="store_true",
        help="Publish a validated PR only on explicit Human request; retain worktree without local merge",
    )
    parser.add_argument("--expected-base")
    args = parser.parse_args()
    creating = args.command == "create"
    if creating:
        if not args.task_name or args.task_id is not None:
            parser.error("create requires --task-name instead of --task-id")
    elif args.task_name is not None:
        parser.error("--task-name requires create")
    elif args.command == "branch-delete" or args.pr:
        if args.task_id is not None:
            parser.error("branch-delete and explicit --pr do not accept --task-id")
    elif not args.task_id:
        parser.error("--task-id is required for this operation")
    if args.draft and not (args.command == "finalize" and args.create_pr):
        parser.error("--draft requires finalize --create-pr")
    if bool(args.branch) != (args.command == "branch-delete"):
        parser.error("--branch is required only for branch-delete")
    if args.pr and args.command != "pr-close":
        parser.error("--pr requires pr-close")
    if args.merge_method and args.command != "pr-merge":
        parser.error("--merge-method requires pr-merge")
    if args.create_pr and args.command != "finalize":
        parser.error("--create-pr is only valid with finalize")
    if args.expected_base and args.command not in {"sync-base", "sync-latest-base", "pr-sync-base"}:
        parser.error("--expected-base requires a base synchronization command")
    where = args.repository_root
    try:
        if args.command == "branch-delete":
            state = delete_branch(where, args.branch)
        elif args.command.startswith("pr-"):
            publication = module("worktree/worktree_pr.py", "worktree.worktree_pr")
            if args.pr:
                state = publication.close_existing(where, args.pr)
            elif args.command == "pr-select":
                state = publication.select(where, args.task_id)
            elif args.command == "pr-update":
                state = publication.update(where, args.task_id)
            elif args.command == "pr-sync-base":
                state = publication.sync_base(where, args.task_id, args.expected_base)
            else:
                state = publication.operate(
                    where,
                    args.task_id,
                    args.command,
                    method=args.merge_method or "squash",
                )
        elif args.command == "sync-base":
            state = sync_base(where, args.task_id, args.expected_base)
        elif args.command == "sync-latest-base":
            state = sync_latest_base(where, args.task_id, args.expected_base)
        elif args.command == "create":
            state = create(where, args.task_name)
        elif args.command == "finalize":
            state = finalize(where, args.task_id, create_pr=args.create_pr, draft=args.draft)
        elif args.command == "setup":
            state = setup(where, args.task_id)
        elif args.command == "cleanup":
            state = cleanup(where, args.task_id)
        print(json.dumps({"status": "ok", **state}, ensure_ascii=False))
        return 0
    except NeedsSync as notice:
        print(json.dumps(needs_sync(notice.base)))
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, KeyboardInterrupt) as error:
        retained = dict(getattr(error, "creation", {}))
        task_id = retained.get("task_id", args.task_id)
        try:
            if task_id:
                root = Path(retained["primary"]) if retained else where
                try:
                    root, _, retained_path, state = load(root, task_id)
                    retained.update(state)
                    if not hasattr(error, "cleanup") and (
                        args.command == "cleanup"
                        or args.command == "finalize" and retained.get("merged")
                    ):
                        error.cleanup = cleanup_progress(root, retained_path, retained, "preflight", str(error))
                finally:
                    if retained:
                        target = Path(retained["worktree"])
                        retained["remaining_worktree"] = str(target) if target.exists() or target.is_symlink() else None
                        retained["remaining_branch"] = retained["branch"] if branch_exists(root, retained["branch"]) else None
                        contract = target / retained["task_file"]
                        retained["remaining_task_file"] = str(contract) if contract.exists() else None
                        lifecycle = state_path(root, task_id)
                        retained["remaining_lifecycle"] = str(lifecycle) if lifecycle.exists() else None
        except (OSError, ValueError, KeyError, TypeError):
            pass
        print(
            json.dumps(
                {
                    **retained,
                    "status": "blocked",
                    "error": str(error) or type(error).__name__,
                    **({"cleanup": error.cleanup} if hasattr(error, "cleanup") else {}),
                    **(
                        {"diagnostics": error.diagnostics}
                        if hasattr(error, "diagnostics")
                        else {}
                    ),
                },
                ensure_ascii=False,
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
