"""Read shared worktree identity and lifecycle state without Python setup dependencies."""

import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from utils.git_changes import collect_working_paths, read_paths


class Blocked(ValueError):
    pass


class NeedsSync(Exception):
    """The base advanced; the caller must synchronize and reassess validation."""

    def __init__(self, base):
        self.base = base
        super().__init__("base advanced; synchronize and reassess validation")


def git(root, *args, check=True, timeout=None, batch_input=None):
    # Never route commands through an inherited worktree/private index or prompt.
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    environment.update(
        GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true", GIT_SEQUENCE_EDITOR="true", LC_ALL="C"
    )
    result = subprocess.run(
        ["git", *map(str, args)],
        cwd=root,
        env=environment,
        capture_output=True,
        input=batch_input,
        encoding="utf-8" if batch_input is None else None,
        timeout=timeout,
    )
    if check and result.returncode:
        raise Blocked(
            f"git {args[0]} failed: {result.stderr.strip() or result.stdout.strip()}"
        )
    return result


def output(root, *args, runner=None):
    runner = runner or git
    return runner(root, *args).stdout.strip()


def _checkout_identity(where: Path) -> tuple[Path, Path, Path]:
    values = output(
        where,
        "rev-parse",
        "--show-toplevel",
        "--is-bare-repository",
        "--path-format=absolute",
        "--git-common-dir",
        "--absolute-git-dir",
    ).splitlines()
    # A newline in a path makes the batched output ambiguous.
    if len(values) != 4:
        values = [
            output(where, "rev-parse", "--show-toplevel"),
            output(where, "rev-parse", "--is-bare-repository"),
            output(where, "rev-parse", "--path-format=absolute", "--git-common-dir"),
            output(where, "rev-parse", "--absolute-git-dir"),
        ]
    root, bare, common, directory = values
    root = Path(root).resolve()
    if bare != "false":
        raise Blocked("a non-bare Git repository is required")
    return root, Path(common).resolve(), Path(directory).resolve()


def _repository_identity(where: Path) -> tuple[Path, Path]:
    root, common, _ = _checkout_identity(where)
    return root, common


def repository(where: Path) -> tuple[Path, Path, Path]:
    root, common, git_dir = _checkout_identity(where)
    if git_dir == common:
        return root, common, root
    if common.name != ".git" or not common.parent.is_dir():
        raise Blocked("cannot identify the primary checkout from the Git common directory")
    primary, primary_common = _repository_identity(common.parent)
    if primary != common.parent or primary_common != common:
        raise Blocked("Git common directory does not identify a primary checkout")
    return root, common, primary


def metadata_directory(primary):
    directory = primary / ".worktrees" / ".blueprint"
    for path in (directory.parent, directory, directory / "tasks"):
        if path.is_symlink():
            raise Blocked(f"worktree metadata must not use symlinks: {path}")
    return directory


def state_path(primary, task_id):
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", task_id):
        raise Blocked("task-id must use the existing lower-kebab-case task naming rule")
    return metadata_directory(primary) / "tasks" / f"{task_id}.json"


def load(where, task_id, *, resolved=None):
    """Reuse only the lock location. Always read lifecycle data from disk."""
    if resolved is None:
        _, common, primary = repository(where)
    else:
        primary, common = resolved
    return _load(primary, common, task_id)


def load_candidate(where, state):
    root, common = _repository_identity(where)
    primary, primary_common = (
        (root, common)
        if Path(where) == Path(state["primary"])
        else _repository_identity(Path(state["primary"]))
    )
    if primary_common != common or primary != Path(state["primary"]):
        raise Blocked("task worktree belongs to another repository")
    return _load(primary, common, state["task_id"])


def _load(primary: Path, common: Path, task_id: str) -> tuple[Path, Path, Path, dict]:
    path = state_path(primary, task_id)
    if path.is_symlink() or not path.is_file():
        raise Blocked(f"task lifecycle state must be an owned regular file: {path}")
    state = json.loads(path.read_text(encoding="utf-8"))
    if (
        state["task_id"] != task_id
        or state["branch"] != f"codex/worktree/{task_id}"
        or state["task_file"] != f"tasks/{task_id}.md"
        or state.get("base") == state["branch"]
        or state["primary"] != str(primary)
        or Path(state["worktree"]) != primary / ".worktrees" / task_id
    ):
        raise Blocked("task lifecycle state does not match this repository")
    # Cleanup can remove the caller's checkout; control Git from a surviving root.
    return primary, common, path, state


def paths(root, *args, runner=None):
    return read_paths(root, *args, runner=runner or git)


def task_start_commit(root, task_file):
    """Return the recorded Task diff boundary, independent of the current base."""
    _, common, primary = repository(root)
    path = state_path(primary, Path(task_file).stem)
    managed = root.resolve().parent == primary / ".worktrees"
    if not path.exists():
        if managed:
            raise Blocked("managed worktree task lifecycle state missing")
        return None
    _, _, _, state = _load(primary, common, Path(task_file).stem)
    if Path(state["worktree"]).resolve() != root.resolve():
        if managed:
            raise Blocked("selected task lifecycle belongs to another worktree")
        return None
    if state["task_file"] != task_file:
        raise Blocked("selected task does not match managed task_file")
    checkout = local_checkout(primary, common, state, setup=True)
    return _task_history(root, task_file, state, merge_base=True, head=checkout.head)


def task_boundary(state):
    boundary = state.get("validation_base", state["start"])
    if state.get("integrationMode") == "pr":
        boundary = state.get("prUpdate", {}).get(
            "syncBase", state.get("prPublication", {}).get("baseCommit", boundary)
        )
    return boundary


def _task_history(root, task_file, state, *, merge_base, head=None):
    boundary = task_boundary(state)
    if head and boundary == head:
        return head
    start = boundary
    if not head or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", boundary):
        start = output(root, "rev-parse", "--verify", boundary + "^{commit}")
    if git(root, "merge-base", "--is-ancestor", start, head or "HEAD", check=False).returncode:
        raise Blocked("task lifecycle start is not an ancestor of HEAD")
    return start


def committed_task_paths(root, task_file):
    """Committed Task changes relative to its recorded boundary, including all paths."""
    start = task_start_commit(root, task_file)
    return (
        None
        if start is None
        else paths(root, "diff", "--no-renames", "--name-only", "-z", start, "HEAD")
    )


_OPERATIONS = (
    "MERGE_HEAD",
    "CHERRY_PICK_HEAD",
    "REVERT_HEAD",
    "rebase-merge",
    "rebase-apply",
    "sequencer",
)
_OPERATION_ARGS = tuple(arg for name in _OPERATIONS for arg in ("--git-path", name))


def idle_operations(root, *, runner=None):
    names = _OPERATIONS
    resolved = output(
        root, "rev-parse", "--path-format=absolute", *_OPERATION_ARGS, runner=runner
    ).splitlines()
    # Newlines in a Git directory make the batched output ambiguous.
    if len(resolved) != len(names):
        resolved = [
            output(
                root,
                "rev-parse",
                "--path-format=absolute",
                "--git-path",
                name,
                runner=runner,
            )
            for name in names
        ]
    _check_operations(resolved)


def _check_operations(resolved):
    for name, value in zip(_OPERATIONS, resolved, strict=True):
        path = Path(value)
        if path.exists():
            raise Blocked(f"unfinished Git operation: {name}; worktree retained")


def idle_git(root, *, runner=None):
    idle_operations(root, runner=runner)
    if paths(root, "diff", "--name-only", "--diff-filter=U", "-z", runner=runner):
        raise Blocked("unresolved index conflicts; worktree retained")


def changed_paths(root):
    return set(collect_working_paths(root, runner=git).all_paths)


def task_git_directory(common, target):
    """Verify both pointers of the exact checkout's Git registration."""
    gitfile = target / ".git"
    admin = common / "worktrees"
    if (
        target.is_symlink()
        or target.parent.is_symlink()
        or gitfile.is_symlink()
        or not gitfile.is_file()
        or admin.is_symlink()
    ):
        raise Blocked("task worktree Git registration is missing or redirected")
    pointer = gitfile.read_text(encoding="utf-8").removesuffix("\n")
    if not pointer.startswith("gitdir: "):
        raise Blocked("task worktree has an invalid Git pointer")
    directory = target / pointer.removeprefix("gitdir: ")
    if (
        directory.resolve().parent != admin
        or directory.is_symlink()
        or not directory.is_dir()
    ):
        raise Blocked("task worktree belongs to another repository")
    directory = directory.resolve()
    backlink = directory / "gitdir"
    locked = directory / "locked"
    if (
        backlink.is_symlink()
        or not backlink.is_file()
        or (directory / backlink.read_text(encoding="utf-8").removesuffix("\n")).resolve()
        != gitfile
        or locked.exists()
        or locked.is_symlink()
    ):
        raise Blocked("task worktree Git registration is locked or mismatched")
    return directory


def task_worktree(root, state):
    _, common = _repository_identity(root)
    return local_checkout(root, common, state, setup=True).root


@dataclass(frozen=True)
class LocalCheckout:
    root: Path
    head: str
    changes: frozenset[str]


def local_checkout(primary, common, state, *, base=False, setup=False):
    """Read one live checkout for a single local decision. Never retain across writes."""
    root = primary if base else Path(state["worktree"])
    directory = common if base else task_git_directory(common, root)
    ref = "refs/heads/" + (state["base"] if base else state["branch"])
    values = output(
        root, "rev-parse", "--show-toplevel", "--is-bare-repository",
        "--path-format=absolute", "--git-common-dir", "--absolute-git-dir",
        *_OPERATION_ARGS, "HEAD^{commit}", ref + "^{commit}", "--symbolic-full-name", "HEAD",
    ).splitlines()
    if len(values) == 7 + len(_OPERATIONS):
        top, bare, shared, admin, *markers, head, tip, branch = values
        identity = Path(top).resolve(), Path(shared).resolve(), Path(admin).resolve()
        _check_operations(markers)
    else:
        # Embedded newlines make the batched paths ambiguous.
        identity = _checkout_identity(root)
        bare = "false"
        idle_operations(root)
        head = output(root, "rev-parse", "--verify", "HEAD^{commit}")
        tip = output(root, "rev-parse", "--verify", ref + "^{commit}")
        branch = output(root, "symbolic-ref", "HEAD")
    if bare != "false" or identity != (root, common, directory) or branch != ref or head != tip:
        if base:
            raise Blocked("local base must be checked out in the primary worktree")
        raise Blocked("task worktree Git identity or branch changed; retain it for review")
    if setup:
        # Setup only needs the conflict guard, not the complete untracked tree.
        if paths(root, "diff", "--name-only", "--diff-filter=U", "-z"):
            raise Blocked("unresolved index conflicts; worktree retained")
        return LocalCheckout(root, head, frozenset())
    changes = working_changes(root, expected_head=head)
    if base and changes:
        raise Blocked(f"base worktree is dirty: {root}; task commit/worktree retained")
    return LocalCheckout(root, head, changes)


def working_changes(root, *, expected_head):
    """Collect the union only. Disable rename folding so both paths stay visible."""
    result = git(
        root, "--no-optional-locks", "status", "--porcelain=v2", "-z",
        "--branch", "--no-ahead-behind", "--no-renames", "--untracked-files=all",
        "--ignore-submodules=none",
    )
    changes = set()
    oid = None
    for line in result.stdout.split("\0"):
        if not line:
            continue
        if line.startswith("# branch.oid "):
            oid = line.removeprefix("# branch.oid ")
            continue
        if line.startswith("# "):
            continue
        if line.startswith("u "):
            raise Blocked("unresolved index conflicts; worktree retained")
        if line.startswith("? "):
            changes.add(line[2:])
        elif line.startswith("1 "):
            changes.add(line.split(" ", 8)[8])
        else:
            raise Blocked("unexpected Git status record; retain worktree for review")
    if oid != expected_head:
        raise Blocked("checkout HEAD changed during inspection; retain worktree for review")
    return frozenset(changes)


def sync_blobs(root, head, base, overlap):
    """Read both versions by object name. Paths and blob data may contain newlines."""
    if not overlap:
        return {}
    keys = [(rev, path) for path in sorted(overlap) for rev in (head, base)]
    request = b"".join(os.fsencode(rev + ":" + path) + b"\0" for rev, path in keys)
    data = git(root, "cat-file", "--batch", "-z", batch_input=request).stdout
    blobs = {}
    offset = 0
    for key in keys:
        end = data.find(b"\n", offset)
        fields = data[offset:end].split()
        if end < 0 or len(fields) != 3 or fields[1] != b"blob" or not fields[2].isdigit():
            raise Blocked("base sync requires reviewed existing regular overlapping files")
        offset = end + 1 + int(fields[2])
        if data[offset:offset + 1] != b"\n":
            raise Blocked("incomplete base sync blob")
        blobs[key] = data[end + 1:offset]
        offset += 1
    if offset != len(data):
        raise Blocked("unexpected base sync blob data")
    return blobs


def subprocess_bytes(root, revision, relative):
    result = subprocess.run(
        ["git", "show", revision + ":" + relative], cwd=root, capture_output=True
    )
    if result.returncode:
        raise ValueError("recorded IaC blob missing")
    return result.stdout


def managed_task_state(root: Path, name: str):
    """Check live Task/worktree ownership; callers bind the returned state to their save."""
    primary, common, _, state = load(root, Path(name).stem)
    if (
        state["task_file"] != name
        or Path(state["worktree"]) != root
        or state["merged"] is not None
    ):
        raise ValueError("source write task/worktree is mismatched or merged")
    if local_checkout(primary, common, state, setup=True).root != root:
        raise ValueError("source write requires its managed worktree")
    return state
