---
name: worktree
description: Run a repository change task in an isolated linked Git worktree, then fast-forward merge its validated result into the latest local base by default. Publish a PR only when the Human explicitly requests one for that Task. Read-only investigation, analysis and review usually need no worktree.
---

# Isolated task execution

Use `/worktree <task-name> <child skill/task and inputs>` when explicitly selected or required by the workflow.
The child owns scope, permissions, approvals and completion. Read-only review normally stays in the selected checkout.
For `/import` use the Human-selected checkout and [Import procedure](../../../framework/prompts/codex/08_import.md).
Default exit is local fast-forward merge and automatic cleanup. Only an explicit request to publish this Task selects [PR mode](references/pull-request.md#explicit-pr-publication).

## Read before execution

Read [Task transition](../../../framework/rules/task-contract.md#task-transition) including its common and applicable conditional reads, the selected child instructions and [Validation policy](../../../framework/rules/loop-engineering.md#validation-policy).
Count unchanged sections already read for this Task. Revisit them when inputs, dependencies or scope change.
Read [stop conditions](../../../framework/rules/task-contract.md#retry-and-stop) once. Use linked exception sections only on the indicated branch. Stop on missing authority or unclear required references.

## Create and execute

**1. Create — original repository root.** Keep a surviving checkout for lifecycle commands. If resuming inside the Task Worktree use its recorded primary as the original root.
Apply [Sandbox permissions](#sandbox-permission-approval-and-continuation). A Codex attachment alone does not prove allocation.
Leaves use their parent. For the same existing Task follow [resume routing](../../../framework/rules/task-contract.md#managed-worktree-resume).
Before creating a new Task, perform only the child’s source-checkout checks.
- Implement — [compare Model and IaC](../../../framework/prompts/codex/03_implement.md) first. If no diff, finish the child static checks and stop before create.
- Infrastructure update — [validate and retain the Human design diff](../../../framework/prompts/codex/05_update.md#validate-human-design-diff) in the source checkout. Preserve original files.

Then run once with a lower-kebab-case name.

```console
python3 -B framework/scripts/worktree-cli.py create --task-name <name>
```

Continue only on exit 0, `status: ok` and `python_setup.status: ready`. Keep `task_id`, `task_file`, `worktree`, `base` and `start` from the result.
On any failure go to [Failures and cleanup](references/recovery.md#failures-and-cleanup). Never create a replacement for a retained Task.

**2. Register — returned Worktree root.** Finish child preflight using verified source evidence for infrastructure update. Do not expect uncommitted inputs in a fresh Worktree. Honor a child no-change exit without registration.
Use exactly one registration route.

- Existing contract → [resume routing](../../../framework/rules/task-contract.md#managed-worktree-resume). Skip initial registration.
- Child-specific registration → use only that procedure. For [SDK Deploy](../deploy/SKILL.md#sdk-preparation) prepare, review and use `deploy_preparation.py --register`.
- Otherwise → generic registration below.

**Generic registration only — Worktree root.** Prepare the [contract](../../../framework/rules/task-contract.md#task-registration) outside the repository.
For managed Framework governance (including README edits), **extract the [required template](../../../framework/rules/task-contract.md#managed-framework-example) using its command**. Do not retype it.
Every path in both lists must have literal backticks, e.g. `` - `README.md` ``. A bare path is invalid even if the file exists.
Use the returned `task_file` for `<task-file>`. Register it as the first repository change.

```console
python3 -B framework/scripts/worktree-cli.py run -B framework/scripts/task_contract.py --task-file <task-file> --source <external-contract>
```

A successful registration is sufficient. For normal execution never add `task_contract.py --check`, `--check-resume-scope` or `--resume`.
Use only the documented recovery procedure for a real suspension or an authorized contract refresh.
On rejection use [Failures and cleanup](references/recovery.md#failures-and-cleanup). On success go to 3 for local integration.

**Explicit PR only — original root.** After registration and before validation select PR mode. Deploy cannot use PR mode.

```console
python3 -B framework/scripts/worktree-cli.py pr-select --task-id <task-id>
```

On success return to the Worktree for 3. Selection does not publish.

### Run Python in the Worktree

**3. Execute — Worktree root.** Bring over reviewed inputs only if authorized by the child. For infrastructure update transfer only the registered design diff after registration. Stop if it cannot be preserved exactly. Implement forbids copying dirty source-checkout inputs. Never copy another contract.
Follow the child workflow within registered paths. Refresh the contract before adding a path.
Use `--task-file <task-file>` or set `BLUEPRINT_TASK_FILE` per process. Run Python and environment tools through `run` (Windows launcher `py -3`).

```console
python3 -B framework/scripts/worktree-cli.py run -B <script> <arguments>
python3 -B framework/scripts/worktree-cli.py run --command <tool> <arguments>
```

### Contract and validation

**4. Test — Worktree root.** Select the [validation row](../../../framework/rules/loop-engineering.md#validation-policy) from actual dependencies.
Review the diff including new files once. Reuse review of unchanged inputs. For text only, run `git diff --check` and verify references. For code run related UTs, necessary IT and applicable static checks.
If impact is unclear, identify dependencies before choosing tests. Follow the child’s generation, approval and completion requirements.
On failure use [Failures and cleanup](references/recovery.md#failures-and-cleanup). On success use the matching row below. Dedicated workflows take precedence.

## Complete and integrate

| Task | Before step 5 in the Worktree |
| --- | --- |
| Framework-only governance, catalog-maintenance or migration with `framework` scope | Leave running. Finalize validates and completes the candidate. |
| Managed Model-only update including import-retarget | Finish required View publication and checks. Leave running. Only the parent finalizes. |
| Managed implement | Run the implement command below once. PASS includes completion. |
| Infrastructure update | Run [Verify and finish](../../../framework/prompts/codex/05_update.md#verify-and-finish) once. After PASS use [independent completion](../../../framework/rules/task-contract.md#common-transitions) if still running. Skip the implement command. |
| Deploy or Import | Use dedicated completion. Enter 5 only for managed integration required by the child. Otherwise finish under child rules. |
| Explicit Worktree with Issues | Finish the [report-only procedure](../../../framework/rules/issues-investigation.md#scope-and-responsibilities) and complete before integration. |
| Other managed changes | Complete under the child rules after required checks. |

**Managed implement only — Worktree root.** Skip if already completed by this command.

```console
python3 -B framework/scripts/worktree-cli.py run -B framework/scripts/blueprint-loop.py --mode task --complete-on-pass --task-file <task-file>
```

**5. Finalize — original root.** After the selected row succeeds, proceed directly without asking for integration mode.
For selected PR mode use [PR publication](references/pull-request.md#explicit-pr-publication) instead. For local integration the primary checkout must hold the clean base. If blocked by original edits, preserve them and report the blocker. Never stash or discard them automatically.

```console
python3 -B framework/scripts/worktree-cli.py finalize --task-id <task-id>
```

| Local result | Next action |
| --- | --- |
| Exit 0, `ok`, `merged` set and `cleaned: true` | Step 6 |
| `needs_sync` even with exit 0 | [Synchronize](references/recovery.md#base-synchronization-and-revalidation), then return to 5 |
| Blocked, incomplete or unexpected result | [Failures and cleanup](references/recovery.md#failures-and-cleanup) |

**6. Report and finish.** Report changes, executed and omitted checks with reasons, Acceptance, merged SHA and cleanup result (or PR URL and retained Worktree). Stop.

### Checks delegated to the CLI

Use successful results as evidence. Do not routinely list branches, remotes, Worktrees, Tasks or locks, inspect lifecycle JSON, probe Python packages or reconfirm cleanup with Git.
The helper checks ownership, collisions, setup, exact paths, candidate and base identity, locks and safe cleanup.
Do not manually fetch, pull, stage, commit, merge, remove the checkout or delete branches during normal execution.
Inspect only affected state for required inputs, explicit recovery, conflicts or inconsistent results.

## Sandbox permission approval and continuation

For lifecycle operations account for the Git common directory, linked administration/index, primary `.worktrees` metadata, checkout and shared Python writes.
Within this Task reuse the assessment without probing while destinations, symlinks and policy remain unchanged. Reassess new destinations. Obtain required platform approvals for each operation.
Request native permission initially for known protected writes. If uncertain use the ordinary invocation. Never probe by writing.
For a confirmed sandbox denial with no changes, request native escalation and retry at most once. Stop on partial or unknown state. Never bypass guards.

## Base synchronization and revalidation

Read [Base synchronization and revalidation](references/recovery.md#base-synchronization-and-revalidation).

## Failures and cleanup

Read [Failures and cleanup](references/recovery.md#failures-and-cleanup).

### Explicit shared Python maintenance

Read [Explicit shared Python maintenance](references/recovery.md#explicit-shared-python-maintenance).

## Explicit PR publication

Read [Explicit PR publication](references/pull-request.md#explicit-pr-publication).

### Independent PR operations

Read [Independent PR operations](references/pull-request.md#independent-pr-operations).

## Reviewed fresh governance base sync

Read [Reviewed fresh governance base sync](references/recovery.md#reviewed-fresh-governance-base-sync).

## Task Acceptance with unrelated Model FAILs

Read [Task Acceptance with unrelated Model FAILs](references/recovery.md#task-acceptance-with-unrelated-model-fails).
