"""Properties discovery, immutable raw snapshots and journalled publication."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import tempfile
import threading
from collections.abc import Collection, Iterator
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import MappingProxyType
from typing import Callable, Mapping, NoReturn, TypeAlias

import generation_inputs
import sync_files
import task_contract_core as task_contract
from contracts.repository import DESIGNS_DIRECTORY, PROJECT_FILENAME
from sync_progress import phase, thread_lock
from utils.file_operations import atomic_replace_file
from utils.input_cache import (
    input_is_symlink,
    input_recorder,
    memo_table,
    memoized,
    read_only_inputs,
)
from utils.json_format import exact as exact
from utils.json_format import json_text, strict_json
from utils.project_targets import DeployContextError, select_target
from utils.script_loader import module
from utils.source_reads import CandidateReads as CandidateReads
from utils.source_reads import FileReads as FileReads
from utils.type_contracts import JsonObject
from utils.type_contracts import JsonValue as JsonValue
from validation.diagnostics import InputValidationError

import model.change_scope as change_scope
import model.core as _imports_model_core
import model.importing.scope as _imports_model_importing_scope
import model.references as _imports_model_references
from model.core import SnapshotValues
from model.format import FORMAT, INDEX, PART, Document, parse, validate_blocks

if os.name == "nt":
    import msvcrt
else:
    import fcntl

_locks = {}
_guard = threading.Lock()
_local = threading.local()
_session = ContextVar("model_session_reads", default=None)


@contextmanager
def model_session(reads: FileReads) -> Iterator[FileReads]:
    token = _session.set(reads)
    try:
        yield reads
    finally:
        _session.reset(token)


def session_reads(root: Path) -> FileReads | None:
    reads = _session.get()
    return (
        reads
        if reads is not None and (reads.root == root or root in reads.stages)
        else None
    )


def project_root(root: Path) -> Path:
    """Task contracts belong to the Project, including reads of its temporary stage."""
    root = change_scope.index_root(root)
    shared = session_reads(root)
    return shared.root if shared is not None else root


def model_project_root(
    scope: Scope | str | Path | None = None,
    *args: ReadContext | None,
    path: str | Path | None = None,
    **kwargs: ReadContext | None,
) -> Path:
    scope = path if scope is None else scope
    scope = scope if isinstance(scope, Scope) else scope_for(scope)
    return project_root(scope.root)


def design_project_root(path: Path) -> Path:
    return project_root(path.parents[4])


@contextmanager
def model_stage(root: Path, stage: Path) -> Iterator[None]:
    shared = session_reads(root)
    if shared is not None:
        shared.stages.add(stage)
    try:
        yield
    finally:
        if shared is not None:
            shared.stages.remove(stage)
            shared.contents = {
                p: raw
                for p, raw in shared.contents.items()
                if not p.is_relative_to(stage)
            }
            shared.consumed = {
                key: value
                for key, value in shared.consumed.items()
                if key[0].root != stage
            }
            shared.kinds = {
                p: kind
                for p, kind in shared.kinds.items()
                if not p.is_relative_to(stage)
            }
            shared.selections = {
                key: paths
                for key, paths in shared.selections.items()
                if not key[0].is_relative_to(stage)
            }


ReadContext: TypeAlias = FileReads | CandidateReads | generation_inputs.GenerationInputs

json_read = strict_json


def safe(root: Path, path: Path) -> None:
    if (
        ".." in path.parts
        or not path.is_relative_to(root)
        or any(
            input_is_symlink(p) for p in (path, *path.parents) if p.is_relative_to(root)
        )
    ):
        raise ValueError("unsafe Model source path: " + str(path))


@contextmanager
def publication_lock(
    root: Path,
    *,
    read_only: bool = False,
    recovery_check: Callable[[JsonObject], None] | None = None,
    import_recovery: bool = False,
) -> Iterator[Path]:
    """OS releases the lock on process exit; restore an interrupted batch before reads."""
    key = str(root.resolve())
    with _guard:
        lock = _locks.setdefault(key, threading.RLock())
    with thread_lock(lock):
        depths = getattr(_local, "depths", {})
        _local.depths = depths
        if key in depths:
            yield depths[key]
            return
        directory = Path(tempfile.gettempdir()) / "blueprint-model-publication"
        directory.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(key.encode()).hexdigest()
        journal = directory / (name + ".json")
        with (directory / (name + ".lock")).open("a+b") as stream:
            if os.name == "nt":
                stream.seek(0)
                stream.write(b"0")
                stream.flush()
                stream.seek(0)
                try:
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    with phase("publication-lock", status="lock-wait"):
                        msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK, 1)
            else:
                try:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    with phase("publication-lock", status="lock-wait"):
                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
            depths[key] = journal
            try:
                if journal.is_file():
                    if read_only:
                        raise ValueError(
                            "pending Model publication recovery; read-only analysis stopped"
                        )
                    record = json_read(journal.read_text(encoding="utf-8"))
                    exact(
                        record,
                        {
                            "root",
                            "originals",
                            *({"importOwner"} if "importOwner" in record else set()),
                            *(
                                {"dependencyIndex"}
                                if "dependencyIndex" in record
                                else set()
                            ),
                        },
                        "publication journal",
                    )
                    if record["root"] != key:
                        raise ValueError("publication journal root mismatch")
                    if "importOwner" in record and (
                        not import_recovery or recovery_check is None
                    ):
                        raise ValueError(
                            "pending Import transaction requires authorized recovery"
                        )
                    if recovery_check is not None:
                        recovery_check(record)
                    originals = {}
                    for relative, data in record["originals"].items():
                        candidate = root / relative
                        if Path(relative).is_absolute() or ".." in Path(relative).parts:
                            raise ValueError("unsafe publication journal")
                        safe(root, candidate)
                        originals[candidate] = (
                            None
                            if data is None
                            else base64.b64decode(data, validate=True)
                        )
                    originals.update(_index_original(root, record))
                    sync_files.restore_files(originals)
                    shared = session_reads(root)
                    if shared is not None and "dependencyIndex" in record:
                        shared.dependency_index = None
                        shared.index_checks.clear()
                    _restore_index_revisions(root, record, originals)
                    if memo_table() is not None:
                        memo_table().clear()
                    journal.unlink()
                yield journal
            finally:
                del depths[key]
                if os.name == "nt":
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _index_original(root, record):
    if "dependencyIndex" not in record:
        return {}
    path = module("model/dependency_index.py", "model.dependency_index").location(root)
    return {path: base64.b64decode(record["dependencyIndex"], validate=True)}


def _restore_index_revisions(root, record, originals):
    if "dependencyIndex" in record:
        module("model/dependency_index.py", "model.dependency_index").update(
            root,
            {
                p
                for p, data in originals.items()
                if data is not None and p.is_relative_to(root / "model")
            },
            observed=True,
        )


def _publish_transaction(
    root,
    output,
    obsolete,
    journal,
    *,
    originals=None,
    start=None,
    finish=None,
    import_owner=None,
    observed=False,
):
    """Journal and rollback shared by guarded publication and validated generation plans.

    The caller holds publication_lock and owns authorization/input validation. A supplied
    originals map is the already compared generation plan, including only changed files.
    """
    planned = originals is not None
    if originals is None:
        originals = {
            p: p.read_bytes() if p.is_file() else None
            for p in set(output) | set(obsolete)
        }
    record = {
        "root": str(root.resolve()),
        "originals": {
            p.relative_to(root).as_posix(): None
            if data is None
            else base64.b64encode(data).decode()
            for p, data in originals.items()
        },
    }
    if import_owner is not None:
        record["importOwner"] = import_owner
    model_changes = {
        p for p in set(output) | set(obsolete) if p.is_relative_to(root / "model")
    }
    index = module("model/dependency_index.py", "model.dependency_index")
    shared = session_reads(root)
    if model_changes and index.location(root).is_file():
        index.load(root)
        record["dependencyIndex"] = base64.b64encode(
            index.location(root).read_bytes()
        ).decode("ascii")
        originals = {**originals, **_index_original(root, record)}
    previous_index = None if shared is None else shared.dependency_index
    atomic_replace_file(journal, json_text(record), fsync=True, mode=0o666)
    if memo_table() is not None:
        memo_table().clear()
    try:
        if start is not None:
            start()
        if planned:
            for path, content in output.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8", newline="")
        else:
            sync_files.save_files(output)
        for path in obsolete:
            path.unlink(missing_ok=True)
        if finish is not None:
            finish()
        if model_changes:
            index.update(root, model_changes, observed=observed)
    except Exception:
        sync_files.restore_files(originals)
        if shared is not None:
            shared.dependency_index = previous_index
            shared.index_checks.clear()
        _restore_index_revisions(root, record, originals)
        journal.unlink()
        raise
    finally:
        if memo_table() is not None:
            memo_table().clear()
    journal.unlink()


def publish_generated_views(
    root: Path,
    output: Mapping[Path, str],
    obsolete: Collection[Path],
    journal: Path | None,
    *,
    originals: Mapping[Path, bytes | None],
) -> None:
    """Publish only generated designs using the caller's locked, verified plan."""
    paths = set(output) | set(obsolete)
    if set(originals) != paths:
        raise ValueError("generated publication originals do not match outputs")
    if (
        journal is None
        or getattr(_local, "depths", {}).get(str(root.resolve())) != journal
    ):
        raise ValueError("generated publication requires publication lock")
    for path in paths:
        safe(root, path)
        try:
            parts = path.relative_to(root / DESIGNS_DIRECTORY).parts
        except ValueError:
            raise ValueError(
                "generated path is outside design views: " + str(path)
            ) from None
        if not (
            len(parts) == 3
            and path.suffix == ".md"
            or len(parts) >= 4
            and path.suffix == ".json"
        ):
            raise ValueError("generated path is outside design views: " + str(path))
    _publish_transaction(root, output, obsolete, journal, originals=originals)


@dataclass(frozen=True)
class Scope:
    root: Path
    environment: str
    target: str
    service: str

    @property
    def path(self) -> Path:
        return (
            self.root
            / "model"
            / self.environment
            / self.target
            / (self.service + ".properties")
        )


def scope_for(path: str | Path) -> Scope:
    path = Path(path).absolute()
    if (
        len(path.parents) < 4
        or path.parents[2].name != "model"
        or path.suffix != ".properties"
    ):
        raise ValueError(
            "Model requires model/<environment>/<target>/<service>.properties"
        )
    return Scope(path.parents[3], path.parents[1].name, path.parent.name, path.stem)


def source_scope(root: Path, file: str | Path) -> Scope:
    """Map only an entrance or a named part to its Model scope, including absent files."""
    file = Path(file)
    relative = file.relative_to(root / "model")
    if len(relative.parts) == 3 and file.suffix == ".properties":
        return scope_for(file)
    if len(relative.parts) == 4 and re.fullmatch(
        r"part-[0-9]{3,}\.properties", file.name
    ):
        return scope_for(file.parent.with_name(file.parent.name + ".properties"))
    raise ValueError("invalid authoritative Model path: " + str(file))


def model_paths(
    root: Path,
    environment: str | None = None,
    alias: str | None = None,
    read_context: ReadContext | None = None,
) -> list[Path]:
    return [
        scope.path
        for scope in list_models(root, read_context)
        if (environment is None or scope.environment == environment)
        and (alias is None or scope.target == alias)
    ]


def input_snapshot(
    path: Path, read_context: ReadContext | None = None
) -> dict[Path, bytes | None]:
    return dict(load_model(path, read_context).dependencies)


def source_inputs(path: Path, read_context: ReadContext | None = None) -> set[Path]:
    return set(input_snapshot(path, read_context))


def model_exists(path: Path, read_context: ReadContext | None = None) -> bool:
    scope = scope_for(path)
    reads = read_context or _invocation_reads(scope.root)
    _safe(scope.root, scope.path, reads)
    kind = reads.kind(scope.path)
    if kind not in {"file", "missing"}:
        raise ValueError("invalid Model entrance: " + str(path))
    return kind == "file"


def design_source_digest(path: Path, read_context: ReadContext | None = None) -> str:
    snapshot = load_model(path, read_context)
    authority = {
        key: value
        for key, value in snapshot.authoritative.items()
        if not key.startswith("observed.")
    }
    return hashlib.sha256(
        json.dumps(
            authority,
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def authority_snapshot(
    root: Path,
    environment: str,
    directory: str,
    read_context: ReadContext | None = None,
) -> dict[Path, bytes | None]:
    with task_contract.task_reads(project_root(Path(root).absolute())):
        reads = read_context or FileReads()
        return {
            file: data
            for path in model_paths(root, environment, directory, reads)
            for file, data in load_model(path, reads).dependencies.items()
        }


def _safe(root, path, reads):
    if (
        ".." in path.parts
        or not path.is_relative_to(root)
        or any(
            reads.kind(parent) == "symlink"
            for parent in (path, *path.parents)
            if parent.is_relative_to(root)
        )
    ):
        raise ValueError("unsafe Model path: " + str(path))


@memoized
def _topology(raw):
    return strict_json(raw.decode("utf-8"))


def target_for(scope: Scope, reads: ReadContext) -> tuple[dict[str, str], bytes]:
    for name in (scope.environment, scope.target, scope.service):
        if not name or name in {".", ".."} or "/" in name or "\\" in name:
            raise ValueError("invalid Model scope component")
    project = scope.root / PROJECT_FILENAME
    _safe(scope.root, project, reads)
    raw = reads.read(project)
    if raw is None:
        raise ValueError("Model requires project.json")
    account = re.fullmatch(r"[0-9]{12}", scope.target) is not None
    try:
        target = select_target(
            _topology(raw),
            scope.environment,
            scope.target if account else None,
            None if account else scope.target,
        )
    except DeployContextError as error:
        raise ValueError(str(error)) from error
    return target, raw


def model_parts(path: Path, *, read_context: ReadContext | None = None) -> list[Path]:
    scope = scope_for(path)
    reads = read_context or _invocation_reads(scope.root)
    _safe(scope.root, path, reads)
    directory = path.with_suffix("")
    _safe(scope.root, directory, reads)
    selected_parts = reads.select(directory, "*", recursive=True)
    raw = reads.read(path)
    if raw is None:
        raise FileNotFoundError(path)
    lines = raw.decode("utf-8").splitlines()
    if not lines or lines[0] != FORMAT:
        raise InputValidationError("unsupported Model format: " + str(path))
    parts = []
    if len(lines) > 1 and lines[1] == INDEX:
        for line in lines[2:]:
            if line.startswith(PART):
                name = line[len(PART) :]
                if (
                    re.fullmatch(
                        re.escape(path.stem) + r"/part-[0-9]{3,}\.properties", name
                    )
                    is None
                ):
                    raise InputValidationError("unsafe Model part: " + name)
                part = path.parent / name
                if part in parts:
                    raise InputValidationError("duplicate Model part: " + name)
                _safe(scope.root, part, reads)
                if reads.kind(part) != "file":
                    raise InputValidationError("missing Model part: " + name)
                parts.append(part)
            elif line.strip() and (
                not line.startswith("#")
                or line.startswith(("# model-index:", "# model-format:"))
            ):
                raise InputValidationError("invalid Model index line: " + line)
        if not parts:
            raise InputValidationError("Model index has no parts")
    else:
        _model_document(scope, reads, path)
    extras = set(selected_parts) - set(parts)
    if extras:
        raise InputValidationError(
            "unregistered Model parts: " + ", ".join(str(p) for p in sorted(extras))
        )
    return parts or [path]


@dataclass(frozen=True)
class ModelSnapshot:
    scope: Scope
    authoritative: Mapping[str, str]
    values: Mapping[str, str]
    documents: Mapping[Path, Document]
    locations: Mapping[str, tuple[Path, int]]
    files: Mapping[Path, str]
    dependencies: Mapping[Path, bytes | None]
    parts: tuple[Path, ...]
    warnings: tuple[JsonObject, ...] = ()
    provenance: Mapping[str, JsonObject] = field(default_factory=dict)

    def __post_init__(self):
        for name in ("authoritative", "values"):
            values = getattr(self, name)
            if not isinstance(values, SnapshotValues):
                object.__setattr__(self, name, SnapshotValues(values))

    @property
    def text(self) -> str:
        return "".join(key + "=" + value + "\n" for key, value in self.values.items())

    def _replace(self, **changes):
        return replace(self, **changes)


def runtime_values(authoritative: Mapping[str, str]) -> dict[str, str]:
    """Derived metadata is never a serializer input."""
    memo = None
    cache_key = (runtime_values, id(authoritative))
    if isinstance(authoritative, SnapshotValues):
        memo = memo_table()
        if memo is not None and cache_key in memo:
            return memo[cache_key][1]
    validate_authority = _imports_model_core.validate_authority
    validate_authority(authoritative)
    result = projected_values(authoritative)
    if isinstance(authoritative, SnapshotValues):
        result = SnapshotValues(result)
        if memo is not None:
            memo[cache_key] = (authoritative, result)
    return result


def projected_values(authoritative: Mapping[str, str]) -> dict[str, str]:
    """Project known fields; callers own selection and authority validation."""
    values = {
        key: value
        for key, value in authoritative.items()
        if not key.startswith("desired.reference.")
        and not key.endswith(".placementName")
    }
    for key in authoritative:
        if key.startswith("observed.row."):
            prefix = "desired." + key.removeprefix("observed.").removesuffix("value")
            if prefix + "value" not in authoritative:
                raise ValueError("orphan observed row: " + key)
            for field in ("property", "comment"):
                if prefix + field in authoritative:
                    values[key.removesuffix("value") + field] = authoritative[
                        prefix + field
                    ]
    return values


def _read_model(scope, read_context=None):
    scope = scope if isinstance(scope, Scope) else scope_for(scope)
    require_readable = _imports_model_importing_scope.require_readable
    require_readable(scope.root, scope.path)
    reads = read_context or _invocation_reads(scope.root)
    with publication_lock(scope.root, read_only=True):
        target, project = target_for(scope, reads)
        path = scope.path
        parts = tuple(model_parts(path, read_context=reads))
        files = {
            part: reads.read(part).decode("utf-8")
            for part in dict.fromkeys((path, *parts))
        }
        documents = _model_documents(scope, reads, parts)
        authoritative, locations = validate_blocks(documents)
        authoritative = SnapshotValues(authoritative)
        declarations = _imports_model_references.declarations
        declarations(authoritative)
        values = runtime_values(authoritative)
        return ModelSnapshot(
            scope,
            authoritative,
            values,
            MappingProxyType(documents),
            MappingProxyType(locations),
            MappingProxyType(files),
            MappingProxyType(
                {
                    scope.root / PROJECT_FILENAME: project,
                    **{p: text.encode("utf-8") for p, text in files.items()},
                }
            ),
            parts,
            provenance=MappingProxyType({}),
        )


def _model_snapshots(reads):
    memo = memo_table()
    return (
        reads.models
        if isinstance(reads, FileReads)
        else (
            memo.setdefault((load_model, id(reads)), (reads, {}))[1]
            if memo is not None
            else {}
        )
    )


def _model_document(scope, reads, path):
    permission_context = _imports_model_importing_scope.read_context
    memo = memo_table()
    documents = (
        reads.documents
        if isinstance(reads, FileReads)
        else memo.setdefault((parse, id(reads)), (reads, {}))[1]
        if memo is not None
        else {}
    )
    key = scope, permission_context(scope.root), path
    revision = getattr(reads, "reference_revision", None)
    with reads.lock if isinstance(reads, FileReads) else nullcontext():
        if key not in documents or documents[key][0] is not revision:
            documents[key] = revision, parse(reads.read(path).decode("utf-8"))
        return documents[key][1]


def _model_documents(scope, reads, parts):
    return MappingProxyType(
        {part: _model_document(scope, reads, part) for part in parts}
    )


def _source_snapshot(scope, reads):
    shared = session_reads(scope.root)
    if shared is not None and not isinstance(reads, CandidateReads):
        return shared.source(scope, reads)
    return _read_source_snapshot(scope, reads)


def _read_source_snapshot(scope, reads):
    read_context = _imports_model_importing_scope.read_context
    require_readable = _imports_model_importing_scope.require_readable
    require_readable(scope.root, scope.path)
    models = _model_snapshots(reads)
    key = "source", scope, read_context(scope.root)
    if key not in models:
        models[key] = (
            reads.snapshot(
                (*key, getattr(reads, "reference_revision", None)),
                _read_model,
                scope,
                reads,
            )
            if isinstance(reads, FileReads)
            and read_only_inputs()
            and session_reads(scope.root) is None
            else _read_model(scope, reads)
        )
    return models[key]


@task_contract.task_read_scope(root=model_project_root)
def stack_snapshot(
    path: str | Path, read_context: ReadContext | None = None
) -> ModelSnapshot:
    """Read checked Stack metadata; delivery references belong to the scheduled unit."""
    scope = scope_for(path)
    if scope.service != "cloudformation-stacks":
        raise ValueError("Stack metadata requires cloudformation-stacks.properties")
    return _source_snapshot(scope, read_context or _invocation_reads(scope.root))


@task_contract.task_read_scope(root=model_project_root)
def load_model(
    scope: Scope | str | Path, read_context: ReadContext | None = None
) -> ModelSnapshot:
    scope = scope if isinstance(scope, Scope) else scope_for(scope)
    shared = session_reads(scope.root)
    try:
        if shared is not None and not isinstance(read_context, CandidateReads):
            return shared.load(scope, read_context or shared)
        return _load_model(scope, read_context)
    except InputValidationError as error:
        error.source_path = error.source_path or scope.path
        raise


def _load_model(scope, read_context=None):
    permission_context = _imports_model_importing_scope.read_context
    require_readable = _imports_model_importing_scope.require_readable
    require_readable(scope.root, scope.path)
    reads = read_context or _invocation_reads(scope.root)
    key = scope, permission_context(scope.root)
    models = _model_snapshots(reads)
    # Change Plan reads must collect their own producer metadata and candidate overrides.
    if key in models and not change_scope.active():
        return models[key]
    snapshot = _source_snapshot(scope, reads)
    if (
        isinstance(reads, FileReads)
        and read_only_inputs()
        and session_reads(scope.root) is None
        and not change_scope.active()
    ):
        warnings, dependencies = reads.snapshot(
            (
                "diagnosed",
                *key,
                id(snapshot),
                getattr(reads, "reference_revision", None),
            ),
            _read_diagnostics,
            snapshot,
            reads,
        )
        warnings = tuple(json.loads(warnings))
    else:
        warnings, dependencies = _imports_model_references.diagnose(snapshot, reads)
    result = snapshot._replace(
        warnings=warnings, dependencies=MappingProxyType(dependencies)
    )
    if not change_scope.active():
        models[key] = result
    return result


def _read_diagnostics(snapshot, reads):
    warnings, dependencies = _imports_model_references.diagnose(snapshot, reads)
    return json.dumps(warnings, ensure_ascii=False), MappingProxyType(dependencies)


def fork_model_inputs(
    inputs: Mapping[object, object],
) -> dict[tuple[object, ...], FileReads]:
    """Only byte readers and immutable source snapshots cross worker boundaries."""
    return {
        key: value.fork()
        for key, value in inputs.items()
        if isinstance(key, tuple) and key[0] is FileReads
    }


def _invocation_reads(root):
    selected = change_scope.inputs_for(root)[1]
    if selected is not None:
        return selected
    shared = session_reads(root)
    if shared is not None:
        return shared
    memo = memo_table()
    recorder = input_recorder(root)
    if memo is None:
        return FileReads()
    # Resolving current read authority also acquires this operation's Task snapshot.
    _imports_model_importing_scope.read_context(root)
    if not read_only_inputs() and recorder is None:
        return FileReads()
    # Bytes are permission independent; Model/document keys still enforce read authority.
    key = FileReads, root
    if key not in memo:
        reads = FileReads()
        if recorder is not None:
            reads.models = _model_snapshots(recorder)
            reads.documents = memo.setdefault((parse, id(recorder)), (recorder, {}))[1]
        memo[key] = reads
    return memo[key]


def list_models(
    scope: Scope | str | Path, read_context: ReadContext | None = None
) -> list[Scope]:
    """Discover existing entries only; project targets never create a Model."""
    reads = read_context or FileReads()
    if isinstance(scope, Scope):
        root, environment, target = scope.root, scope.environment, scope.target
    else:
        root, environment, target = Path(scope).absolute(), None, None
    result = []
    with publication_lock(root, read_only=True):
        for path in sorted(reads.select(root / "model", "*/*/*.properties")):
            selected = scope_for(path)
            if (
                environment is not None
                and selected.environment != environment
                or target is not None
                and selected.target != target
            ):
                continue
            _safe(root, path, reads)
            target_for(selected, reads)
            if reads.kind(path) != "file":
                raise ValueError("invalid Model entry: " + str(path))
            result.append(selected)
    return result


class SourceWriteContext:
    """One-use authorized state, issued by the Task adapter after live ownership checks."""

    __slots__ = (
        "_root",
        "_snapshot",
        "_operation",
        "_paths",
        "_closed",
        "_require_current",
        "_start",
        "_finish",
        "_import_owner",
    )

    root = property(lambda self: self._root)
    snapshot = property(lambda self: self._snapshot)
    operation = property(lambda self: self._operation)
    paths = property(lambda self: self._paths)
    closed = property(lambda self: self._closed)

    def __init__(self) -> NoReturn:
        raise TypeError("use model.adapters.task.source_write_context")

    @classmethod
    def _authorized(
        cls,
        root: Path,
        snapshot: generation_inputs.GenerationInputs,
        operation: task_contract.ModelOperation,
        require_current: Callable,
        paths: frozenset[Path],
        *,
        start=None,
        finish=None,
        import_owner=None,
    ):
        context = object.__new__(cls)
        context._root, context._snapshot, context._operation = root, snapshot, operation
        context._require_current, context._paths = require_current, paths
        context._start, context._finish, context._import_owner = (
            start,
            finish,
            import_owner,
        )
        context._closed = False
        return context

    def close(self) -> None:
        self._closed = True
        self.snapshot.close()


def candidate_sources(
    root: Path,
    directory: str | Path,
    before: ModelSnapshot,
) -> tuple[dict[Path, str | None], ModelSnapshot]:
    """Read a complete single-service candidate for existing callers."""
    output = candidate_source_sets(root, directory, (before,))[before.scope.path]
    after = raw_model(before.scope, CandidateReads(FileReads(), output))
    after = after._replace(values=projected_values(after.authoritative))
    return {
        path: text for path, text in output.items() if before.files.get(path) != text
    }, after


def candidate_source_sets(
    root: Path,
    directory: str | Path,
    baselines: Collection[ModelSnapshot],
    *,
    reads: ReadContext | None = None,
) -> dict[Path, dict[Path, str | None]]:
    """Read the complete properties files for exactly the selected services."""
    directory = Path(directory).absolute()
    if ".." in directory.parts or directory.is_symlink():
        raise ValueError("unsafe Model candidate directory: " + str(directory))
    directory = directory.resolve()
    if directory.is_relative_to(root) or root.is_relative_to(directory):
        raise ValueError("Model properties candidate must be outside the repository")
    reads = FileReads() if reads is None else reads
    kind = reads.kind(directory)
    if kind == "missing":
        raise ValueError("Model candidate path does not exist: " + str(directory))
    if kind == "file":
        raise ValueError(
            "Model candidate must be a directory, not a file. Pass an external "
            "candidate directory containing model/<environment>/<target>/<service>.properties."
        )
    if kind != "dir":
        raise ValueError(
            "Model candidate must be an external directory: " + str(directory)
        )
    outputs = {before.scope.path: {} for before in baselines}
    for path in reads.select(directory, "*", recursive=True):
        _safe(directory, path, reads)
        if reads.kind(path) == "dir":
            continue
        destination = root / path.relative_to(directory)
        if reads.kind(path) != "file":
            raise ValueError("unsafe Model candidate file: " + str(path))
        entry = source_scope(root, destination).path
        if entry not in outputs:
            raise ValueError(
                "Model candidate is outside the selected service: " + str(path)
            )
        output = outputs[entry]
        output[destination] = reads.read(path).decode("utf-8")
    for before in baselines:
        output = outputs[before.scope.path]
        if before.scope.path not in output:
            raise ValueError(
                "Model requires a complete properties candidate including its entrance: "
                + str(before.scope.path)
            )
        output.update({path: None for path in before.files if path not in output})
    return outputs


def edit_base(path: Path, reads: ReadContext) -> ModelSnapshot:
    """Record repair inputs as bytes; their old syntax and meaning grant no authority."""
    scope = scope_for(path)
    require_readable = _imports_model_importing_scope.require_readable
    require_readable(scope.root, scope.path)
    _, project = target_for(scope, reads)
    files = {}
    for file in (
        path,
        *reads.select(path.with_suffix(""), "*", recursive=True, kinds=("file",)),
    ):
        _safe(scope.root, file, reads)
        if source_scope(scope.root, file) != scope:
            raise ValueError("invalid Model repair input: " + str(file))
        raw = reads.read(file)
        if raw is not None:
            files[file] = raw.decode("utf-8", errors="surrogateescape")
    return ModelSnapshot(
        scope,
        MappingProxyType({}),
        MappingProxyType({}),
        MappingProxyType({}),
        MappingProxyType({}),
        MappingProxyType(files),
        MappingProxyType(
            {
                scope.root / PROJECT_FILENAME: project,
                path: reads.read(path),
                **{
                    file: text.encode("utf-8", errors="surrogateescape")
                    for file, text in files.items()
                },
            }
        ),
        (),
    )


@task_contract.task_read_scope(root=model_project_root)
def raw_model(
    scope: Scope | str | Path, read_context: ReadContext | None = None
) -> ModelSnapshot:
    """Read preservation/dependency fields without imposing full Model validity."""
    scope = scope if isinstance(scope, Scope) else scope_for(scope)
    reads = read_context or _invocation_reads(scope.root)
    require_readable = _imports_model_importing_scope.require_readable
    permission_context = _imports_model_importing_scope.read_context
    require_readable(scope.root, scope.path)
    models = _model_snapshots(reads)
    key = "raw", scope, permission_context(scope.root)
    if key in models:
        return models[key]
    source = models.get(("source", scope, permission_context(scope.root)))
    if source is not None:
        models[key] = source._replace(values=source.authoritative)
        return models[key]
    base = edit_base(scope.path, reads)
    parts = tuple(model_parts(scope.path, read_context=reads))
    documents = _model_documents(scope, reads, parts)
    values, locations = {}, {}
    for path, document in documents.items():
        for record in document.records:
            if record.key in values:
                raise ValueError("ambiguous raw Model key: " + record.key)
            values[record.key] = record.value
            locations[record.key] = (path, record.line)
    values = SnapshotValues(values)
    result = base._replace(
        authoritative=values,
        values=values,
        documents=MappingProxyType(documents),
        locations=MappingProxyType(locations),
        parts=parts,
    )
    models[key] = result
    return result


def candidate_base(path: Path, reads: ReadContext) -> ModelSnapshot:
    if reads.kind(path) != "missing":
        return load_model(path, reads)
    scope = scope_for(path)

    _, project = target_for(scope, reads)
    reads.read(path)
    if reads.select(path.with_suffix(""), "*", recursive=True):
        raise ValueError("missing Model entrance has unregistered parts: " + str(path))
    return ModelSnapshot(
        scope,
        MappingProxyType({}),
        MappingProxyType({}),
        MappingProxyType({}),
        MappingProxyType({}),
        MappingProxyType({}),
        MappingProxyType({scope.root / PROJECT_FILENAME: project, path: None}),
        (),
    )


def observed_snapshot(
    snapshot: ModelSnapshot, outputs: Mapping[Path, str]
) -> ModelSnapshot:
    """Patch checked snapshots without revalidating byte-identical desired authority."""
    selected = {p: text for p, text in outputs.items() if p in snapshot.documents}
    if not selected:
        return snapshot
    verify = module("model/observed.py", "model.observed").verify_observed_outputs
    verify({p: t.encode("utf-8") for p, t in snapshot.files.items()}, selected)
    documents, files = dict(snapshot.documents), dict(snapshot.files)
    authority, values, locations = (
        dict(snapshot.authoritative),
        dict(snapshot.values),
        dict(snapshot.locations),
    )
    for path, text in selected.items():
        old, new = documents[path], parse(text)
        for key in old.values.keys() | new.values.keys():
            if key.startswith("observed."):
                authority.pop(key, None)
                values.pop(key, None)
                if key.startswith("observed.row."):
                    for field in ("property", "comment"):
                        values.pop(key.removesuffix("value") + field, None)
                locations.pop(key, None)
        for record in new.records:
            locations[record.key] = (path, record.line)
            if record.key.startswith("observed."):
                authority[record.key] = values[record.key] = record.value
                locations[record.key] = (path, record.line)
                prefix = "desired." + record.key.removeprefix("observed.").removesuffix(
                    "value"
                )
                for field in ("property", "comment"):
                    if prefix + field in authority:
                        values[record.key.removesuffix("value") + field] = authority[
                            prefix + field
                        ]
        files[path], documents[path] = text, new
    dependencies = {
        **snapshot.dependencies,
        **{p: t.encode("utf-8") for p, t in selected.items()},
    }
    return snapshot._replace(
        authoritative=MappingProxyType(authority),
        values=MappingProxyType(values),
        documents=MappingProxyType(documents),
        files=MappingProxyType(files),
        locations=MappingProxyType(locations),
        dependencies=MappingProxyType(dependencies),
    )
