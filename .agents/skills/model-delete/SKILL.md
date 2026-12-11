---
name: model-delete
description: Delete explicit Model Resources in a batch under the existing parent update contract.
---

# model-delete

## Read and input boundary

Read the parent Task, [Model delete sources](../../../framework/rules/task-contract.md#model-delete-sources),
[service sources](../../../framework/rules/model-templates.md), and
[Reference diagnostics](../../../framework/rules/model-information.md#reference-diagnostics).
Use its explicit managed Worktree and running design /update Task selector. AWS API
execution and deploy/apply are forbidden. Work from the normalized deletion sources
or, after the transfer and retarget steps of an IMPORT merge, its normalized merge sources.

## Investigate and prepare

Select all registered deletion sources by default. Use an explicitly selected subset
when the parent needs separate batches. All selected Resources must belong to the same
environment and target. Support explicit CREATE, implicit CREATE and IMPORT.

Read `model.sources.raw_model` with a shared read context to preserve raw fields, source
locations and producer anchors. Required operation fields must be parseable and the
fixed IDs unambiguous. Old semantic validity is not a prerequisite.

Use `model.references.incoming_many` with the selected snapshots and fixed IDs, or call
the existing CLI through [Run Python in the Worktree](../worktree/SKILL.md#run-python-in-the-worktree).
Repeat `--producer` for IDs in other selected services.

```console
python3 framework/scripts/worktree-cli.py run -B framework/scripts/model/cli.py incoming <service.properties> <fixed-ID> <fixed-ID> --producer <other.properties> <fixed-ID>
```

Keep resolved usages and warnings, and inspect the exact consumer field, JSON pointer,
occurrence, format and source position. Syntax, scope and I/O errors stop the batch.
The LLM chooses the exact Resources and related changes. Usages owned by Resources
in the selected batch disappear with their owners and need no intermediate repair.
For retained Resources, follow the parent's Model reference changes and Model dependency
detach records. Report usages from surviving common settings and obtain any missing
decision within the parent authority. Keep unresolved diagnostics visible.

Use `model.operations.delete_resources(snapshot, fixed_ids)` to prepare owned
record removals together for each service. The helper uses `model.format.patch`.
Apply explicitly registered repairs to the relevant candidate documents. Keep the
entrance, retained Resource/Row/reference IDs, allocation counters, observations and
unrelated bytes. Retain part names and order even when removing an empty part.

## Publish and return

For a model-delete parent, pass the selected service entrances and complete external
properties candidates to the existing Model edit CLI. Include changed consumer
services in that same publication when required by the registered repairs.

```console
python3 framework/scripts/worktree-cli.py run -B framework/scripts/model/cli.py edit <service.properties> <other.properties> --candidate <external-directory> --task-file <parent-task>
```

The CLI obtains one dedicated `source_write_context` and calls `publish_candidates`.
For an IMPORT merge parent, the existing single-service `prepare_edit` and
`publish_edit` path saves the prepared removals under its dedicated source context.
Every batch uses one candidate overlay, Change Validation and Journal transaction.
A failed batch rolls back its own writes and preserves prior successful batches.
Keep the parent running for unfinished batches and use a fresh context for each save.

Return the selected and completed addresses, saved paths, findings and any failure
to the parent. The parent generates required views and finalizes once after all
batches complete. Do not modify parent authority or save a separate execution history.
