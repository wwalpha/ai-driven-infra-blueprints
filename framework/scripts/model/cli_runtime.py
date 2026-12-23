"""Execute parsed Model commands; CLI help needs no editing/rendering runtime."""

import json
import sys
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path

import task_contract_core as _imports_task_contract
from task_contract_core import model_operation, selected_task
from utils.file_operations import atomic_files
from utils.script_loader import module
from utils.source_reads import FileReads

import model.dependency_index as dependency_index
from model import prepare_edit, publish_candidates, publish_edit, render_model
from model.files import find_page, read_resources, template_users, trace_model
from model.format import owner, patch, validate_blocks
from model.identity import COUNTERS, allocate, preserve_allocation
from model.importing.scope import offline_query
from model.pull_review import build
from model.references import incoming as reference_incoming
from model.references import incoming_many
from model.scoped_query import compare, reference_targets
from model.sources import (
    candidate_source_sets,
    candidate_sources,
    edit_base,
    list_models,
    load_model,
    raw_model,
    safe,
    scope_for,
)


def allocate_candidate(args):
    scope = scope_for(args.model)
    directory = args.candidate.absolute()
    safe(Path(directory.anchor), directory)
    root = scope.root.resolve()
    if (
        directory.is_relative_to(root)
        or root.is_relative_to(directory)
        or any((path / ".git").exists() for path in (directory, *directory.parents))
    ):
        raise ValueError("Model properties candidate must be outside the repository")

    reads = FileReads()
    saved = reads.kind(scope.path) != "missing"
    before = raw_model(scope, reads) if saved else edit_base(scope.path, reads)
    _, candidate = candidate_sources(scope.root, directory, before)
    values, locations = validate_blocks(candidate.documents)
    keys = [f"desired.resource.{number}.logicalId" for number in args.resource]
    for number, key in zip(args.resource, keys, strict=True):
        if before.authoritative.get(key):
            raise ValueError("cannot reallocate a saved logicalId: " + number)
    allocated = allocate(values, args.resource)
    if saved:
        preserve_allocation(before.authoritative, allocated)

    owners = {owner(key, values): path for key, (path, _) in locations.items()}
    updates = {}
    for key in [*keys, COUNTERS]:
        path = owners.get(owner(key, values))
        if path is None:
            if len(candidate.parts) != 1:
                raise ValueError("split Model candidate needs a service block for " + key)
            path = candidate.parts[0]
        updates.setdefault(path, {})[key] = allocated[key]
    output = {
        directory / path.relative_to(scope.root): patch(candidate.documents[path], changes)
        for path, changes in updates.items()
    }
    if args.write_candidate:
        _, current = candidate_sources(scope.root, directory, before)
        if current.files != candidate.files:
            raise ValueError("Model candidate changed during allocation")
        reads.verify()
        atomic_files(output)
    return {
        "status": "updated" if args.write_candidate else "preview",
        "allocations": [
            {"resource": number, "logicalId": allocated[key]}
            for number, key in zip(args.resource, keys, strict=True)
        ],
        "lastAllocated": json.loads(allocated[COUNTERS]),
        "paths": [str(path) for path in output],
    }


def edit_candidates(args, root):
    scopes = [scope_for(path) for path in args.model]
    identities = {(scope.environment, scope.target, scope.service) for scope in scopes}
    if any(scope.root != root for scope in scopes) or len(identities) != len(scopes):
        raise ValueError("Model edit requires distinct services from one repository")
    task_file = _imports_task_contract.normalize_selector(args.task_file)
    task_adapter = module("model/adapters/task.py", "model.adapters.task")
    with selected_task(root, task_file), _imports_task_contract.task_reads(root):
        task = _imports_task_contract.task_snapshot(root, task_file, live=True)
        operation = model_operation(task.text)
        if operation is not None:
            if operation.action == "model-delete":
                if not identities <= operation.scopes:
                    raise ValueError(
                        "Model candidate is outside the authorized service set"
                    )
            elif len(scopes) != 1:
                raise ValueError("dedicated Model operation requires one service")
            with task_adapter.source_write_context(
                root, task_file, snapshot=task
            ) as context:
                baselines = [raw_model(scope, context.snapshot) for scope in scopes]
                sources = candidate_source_sets(
                    root, args.candidate, baselines, reads=context.snapshot
                )
                if operation.action == "model-delete":
                    return publish_candidates(sources, context)
                before = baselines[0]
                plan = prepare_edit(before, sources[before.scope.path], context)
                return publish_edit(plan, context)
        with task_adapter.edit_write_context(
            root, identities, task_file, snapshot=task
        ) as context:
            baselines = [edit_base(scope.path, context.snapshot) for scope in scopes]
            sources = candidate_source_sets(
                root, args.candidate, baselines, reads=context.snapshot
            )
            return publish_candidates(sources, context)


def incoming_references(args):
    warnings = []
    if len(args.resource) == 1 and not args.producer:
        snapshot = load_model(args.model)
        records = reference_incoming(snapshot, args.resource[0], warnings=warnings)
        references = [
            {"consumer": str(scope.path), **asdict(usage)} for scope, usage in records
        ]
    else:
        first = scope_for(args.model)
        requested = [(first, rid) for rid in args.resource]
        requested.extend((scope_for(path), rid) for path, rid in args.producer)
        target = first.root, first.environment, first.target
        if any(
            (scope.root, scope.environment, scope.target) != target for scope, _ in requested
        ):
            raise ValueError(
                "incoming producers require the same repository, environment and target"
            )
        reads = FileReads()
        snapshots = {
            scope: raw_model(scope, reads) for scope in {scope for scope, _ in requested}
        }
        grouped = incoming_many(
            ((snapshots[scope], rid) for scope, rid in requested),
            reads,
            warnings=warnings,
        )
        reads.verify()
        references = {
            address: [
                {
                    "consumer": str(record.scope.path),
                    **asdict(record.usage),
                    "classification": record.classification,
                    "source": {"file": str(record.source[0]), "line": record.source[1]}
                    if record.source
                    else None,
                }
                for record in records
            ]
            for address, records in grouped.items()
        }
    return {
        "status": "incomplete" if warnings else "complete",
        "warnings": warnings,
        "references": references,
    }


def execute(args):
    try:
        root = (
            args.repository_root.resolve()
            if args.command in {"list", "index", "template-users"}
            else scope_for(args.model[0] if args.command == "edit" else args.model).root
        )
        query = args.command in {
            "read", "trace", "resource", "find", "render", "incoming", "template-users",
        }
        with _imports_task_contract.task_reads(root), offline_query(root) if query else nullcontext():
            if args.command == "read":
                snapshot = load_model(args.model)
                result = {
                    "scope": [
                        snapshot.scope.environment,
                        snapshot.scope.target,
                        snapshot.scope.service,
                    ],
                    "authoritative": dict(snapshot.authoritative),
                    "files": [str(path) for path in snapshot.files],
                    "warnings": list(snapshot.warnings),
                }
            elif args.command == "pull-review":
                snapshot = raw_model(args.model)
                _, candidate = candidate_sources(snapshot.scope.root, args.candidate, snapshot)
                result = build(snapshot, candidate, args.task_file,
                               json.loads(args.evidence.read_text(encoding="utf-8")))
            elif args.command == "pull-observed":
                pull_observed = module("model/pull_observed.py", "model.pull_observed")
                result = pull_observed.execute(args)
            elif args.command == "allocate":
                result = allocate_candidate(args)
            elif args.command == "edit":
                paths = edit_candidates(args, root)
                result = {"status": "saved", "paths": [str(path) for path in paths]}
            elif args.command == "trace":
                result = trace_model(args.model, args.key)
            elif args.command == "resource" and args.compare is not None:
                result = compare(args.model, args.selector, args.fields, args.compare)
            elif args.command in {"resource", "find"}:
                if args.command == "resource":
                    selected = read_resources(
                        args.model, args.selector, fields=args.fields, identity_only=args.identity_only
                    )
                else:
                    selected, total = find_page(
                        args.model, args.selector, limit=args.limit, offset=args.offset,
                        property_search=args.property_search,
                    )
                result = {
                    key: [str(origin[0]), *origin[1:]]
                    for key, origin in selected.items()
                }
                if args.command == "resource" and args.resolve_references:
                    if not args.fields:
                        raise ValueError("--resolve-references requires --property")
                    result = {"records": result, "targets": reference_targets(args.model, selected)}
                if args.command == "find" and (args.limit is not None or args.property_search):
                    result = {"total": total, "offset": args.offset, "matches": result}
            elif args.command == "render":
                snapshot = load_model(args.model)
                result = {
                    str(path): text
                    for path, text in render_model(snapshot, None).items()
                }
            elif args.command == "incoming":
                result = incoming_references(args)
            elif args.command == "template-users":
                result = template_users(root, args.template)
            elif args.command == "index":
                result = {"indexedModels": len(dependency_index.rebuild(root))}
            elif args.command == "list":
                result = [
                    str(scope.path) for scope in list_models(args.repository_root)
                ]
            print(json.dumps(result, ensure_ascii=False, allow_nan=False))
            return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(
            json.dumps({"status": "failed", "reason": str(error)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
