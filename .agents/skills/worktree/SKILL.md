---
name: worktree
description: Run a repository change task in an isolated linked Git worktree, then fast-forward merge its validated result into the latest local base by default. Publish a PR only when the Human explicitly requests one for that Task. Read-only investigation, analysis and review usually need no worktree.
---

# Isolated task execution

Use `/worktree <task-name> <child skill/task and inputs>` when explicitly selected or required by the workflow.
The child owns scope, permissions, approvals and completion. Read-only review normally stays in the selected checkout.
For `/import` use the Human-selected checkout and [Import procedure](../../../framework/prompts/codex/08_import.md).
Default exit is local fast-forward merge and automatic cleanup. Only an explicit request to publish this Task selects [PR mode](#explicit-pr-publication).

## Read before execution

Read [Task transition](../../../framework/rules/task-contract.md#task-transition) including its common and applicable conditional reads, the selected child instructions and [Validation policy](../../../framework/rules/loop-engineering.md#validation-policy).
Count unchanged sections already read for this Task. Revisit them when inputs, dependencies or scope change.
Read [stop conditions](../../../framework/rules/task-contract.md#retry-and-stop) once. Use exception sections only on the indicated branch. Stop on missing authority or unclear required references.

## Create and execute

**1. Create — original repository root.** Keep this surviving root for lifecycle commands. Review only uncommitted inputs needed by the child.
Apply [Sandbox permissions](#sandbox-permission-approval-and-continuation). A Codex attachment alone does not prove allocation.
Reuse only a matching Task ID, branch and lifecycle record. Leaves use their parent. Otherwise run once with a lower-kebab-case name.

```console
python3 -B framework/scripts/worktree-cli.py create --task-name <name>
```

Continue only on exit 0, `status: ok` and `python_setup.status: ready`. Keep `task_id`, `task_file`, `worktree`, `base` and `start` from the result.
On any failure go to [Failures and cleanup](#failures-and-cleanup). Never create a replacement for a retained Task.

**2. Register — returned Worktree root.** Complete child preflight. Prepare the [contract](../../../framework/rules/task-contract.md#task-registration) outside the repository.
Use the returned `task_file` for `<task-file>`. Register it as the first repository change. On resume select the same existing contract.

```console
python3 -B framework/scripts/worktree-cli.py run -B framework/scripts/task_contract.py --task-file <task-file> --source <external-contract>
```

On success proceed to 3. For explicit PR publication [select PR mode](#explicit-pr-publication) first. On rejection use [Failures and cleanup](#failures-and-cleanup).

### Run Python in the Worktree

**3. Execute — Worktree root.** Bring over only reviewed Human inputs needed by this Task. Never copy another contract.
Follow the child workflow within registered paths. Refresh the contract before adding a path. Review the diff including new files.
Use `--task-file <task-file>` or set `BLUEPRINT_TASK_FILE` per process. Run Python and environment tools through `run` (Windows launcher `py -3`).

```console
python3 -B framework/scripts/worktree-cli.py run -B <script> <arguments>
python3 -B framework/scripts/worktree-cli.py run --command <tool> <arguments>
```

### Contract and validation

**4. Test — Worktree root.** Select the [validation row](../../../framework/rules/loop-engineering.md#validation-policy) from actual dependencies.
For text only, run `git diff --check` and review changes and references. For code run related UTs, necessary IT and applicable static checks.
If impact is unclear, identify dependencies before choosing tests. Follow the child’s generation, approval and completion requirements.
On failure use [Failures and cleanup](#failures-and-cleanup). On success use the matching row below. Dedicated workflows take precedence.

## Complete and integrate

| Task | Before step 5 in the Worktree |
| --- | --- |
| Framework-only governance, catalog-maintenance or migration with `framework` scope | Leave running. Finalize validates and completes the candidate. |
| Managed Model-only update including import-retarget | Finish required View publication and checks. Leave running. Only the parent finalizes. |
| Infrastructure or implement using complete-on-pass | Run the command below once. PASS includes completion. |
| Deploy or Import | Follow the dedicated workflow including its own completion and integration boundaries. |
| Explicit Worktree with Issues | Finish the [report-only procedure](../../../framework/rules/issues-investigation.md#scope-and-responsibilities) and complete before integration. |
| Other managed changes | Complete under the child rules after required checks. |

```console
python3 -B framework/scripts/worktree-cli.py run -B framework/scripts/blueprint-loop.py --mode task --complete-on-pass --task-file <task-file>
```

**5. Finalize — original root.** After the selected row succeeds, proceed directly without asking for integration mode.
For PR use [PR publication](#explicit-pr-publication) instead. For local integration the primary checkout must hold the clean base.

```console
python3 -B framework/scripts/worktree-cli.py finalize --task-id <task-id>
```

| Local result | Next action |
| --- | --- |
| Exit 0, `ok`, `merged` set and `cleaned: true` | Step 6 |
| `needs_sync` even with exit 0 | [Synchronize](#base-synchronization-and-revalidation), then return to 5 |
| Blocked, incomplete or unexpected result | [Failures and cleanup](#failures-and-cleanup) |

**6. Report and finish.** Report changes, executed and omitted checks with reasons, Acceptance, merged SHA and cleanup result (or PR URL and retained Worktree). Stop.

### Checks delegated to the CLI

Use successful results as evidence. Do not routinely list branches, remotes, Worktrees, Tasks or locks, inspect lifecycle JSON, probe Python packages or reconfirm cleanup with Git.
The helper checks ownership, collisions, setup, exact paths, candidate and base identity, locks and safe cleanup.
Do not manually fetch, pull, stage, commit, merge, remove the checkout or delete branches during normal execution.
Inspect only affected state for required inputs, explicit recovery, conflicts or inconsistent results.

## Sandbox permission approval and continuation

For lifecycle operations account for the Git common directory, linked administration/index, primary `.worktrees` metadata, checkout and shared Python writes.
Reuse the assessment while destinations, symlinks and policy remain unchanged. Reassess new destinations. Obtain required platform approvals for each operation.
Request native permission initially for known protected writes. If uncertain use the ordinary invocation. Never probe by writing.
For a confirmed sandbox denial with no changes, request native escalation and retry at most once. Stop on partial or unknown state. Never bypass guards.

## Base synchronization and revalidation

From the original root use the last reviewed base SHA (initially `start`) and the full SHA returned in `needs_sync`.
Confirm the Task and candidate from existing evidence. Review the first command’s output before running the second. Inspect history and relevant diffs if paths alone cannot establish impact or history was rewritten.

```console
git diff --name-status <previous-base-sha> <reported-base-sha>
python3 -B framework/scripts/worktree-cli.py sync-latest-base --task-id <task-id> --expected-base <reported-base-sha>
```

Local sync replays proven linear Task history. On `needs_validation` apply [revalidation](../../../framework/rules/loop-engineering.md#revalidation-after-sync) in the Worktree.
For Issues rerun the read-only report loop on the completed Task. After PASS or unchanged `ok`, return to 5 using the reviewed SHA as the next baseline.
Stop on persistent churn, conflict, interrupted sync, unexpected HEAD or unknown outcome. Preserve the candidate. Never reset or abort automatically.

## Failures and cleanup

Report the error, incomplete checks, Task ID and retained resources. Keep status, contract, branch, Worktree and candidate. Never automatically suspend, amend or discard.
Apply [retry limits](../../../framework/rules/task-contract.md#retry-and-stop) and [self recovery](../../../framework/rules/task-contract.md#self-recovery) before corrections.

| Condition | Action |
| --- | --- |
| Sandbox denial | Follow the permission procedure above. |
| Own contract omission | Correct the external source within scope and register again for the same Task. |
| Test or validation failure | Stop integration. Report the failing check. Only authorized fixes may proceed to affected checks and final validation. |
| Setup failure | Keep allocation. Report setup error before explicit maintenance. |
| Busy lock, unknown ownership, conflict or unclear failure | Stop for review. Never delete locks or edit lifecycle metadata. |
| Merge succeeded but cleanup failed | Report merge and remaining resources. Do not merge again or invoke destructive cleanup. |

Only on explicit disposal authority use `cleanup --task-id <task-id>` from the original root. This discards even uncommitted and ignored files.
Use `branch-delete --branch codex/worktree/<task-id>` only for one explicitly named orphan without Task state. See [ownership and disposal](../../../framework/rules/task-contract.md#explicit-pr-integration).

### Explicit shared Python maintenance

Stop active Tasks and Python children before maintenance or canonical requirements changes. Use only primary requirements.
Resolve conflicting versions through normal integration. Never install globally or run a relocated venv. Preserve unknown or broken environments for review.
For a reviewed rebuild preserve the owned old directory outside the metadata and Worktree tree first. From a surviving updated checkout run
`python3 -B framework/scripts/worktree-cli.py setup --task-id <task-id>` for the existing unmerged Task. Require the step 1 readiness result.
See [PDF dependencies](../../../README.md#pdf-dependencies) for export-only native checks.

For Windows temporary-directory deletion `WinError 5`, confirm the existing primary `.worktrees` supports temporary file operations.
Set `$env:TMPDIR`, `$env:TEMP` and `$env:TMP` to its absolute path in each affected PowerShell process before `run`.

## Explicit PR publication

Follow [PR integration](../../../framework/rules/task-contract.md#explicit-pr-integration). Deploy cannot use PR mode.
From the original root run the first command after registration before validation and the second at step 5. Append `--draft` only for initial Draft creation.

```console
python3 -B framework/scripts/worktree-cli.py pr-select --task-id <task-id>
python3 -B framework/scripts/worktree-cli.py finalize --task-id <task-id> --create-pr
```

Use authenticated `gh` and the verified origin. Never override pre-push hooks or force push. On success report `prPublication.url`, number and state. Keep Worktree and branch.
Do not synchronize local base for publication. Stop on uncertain push or creation and reconcile intent with GitHub before another operation.

### Independent PR operations

Use `python3 -B framework/scripts/worktree-cli.py <operation> --task-id <task-id>` only for the requested action.
Operations are `pr-update`, `pr-ready`, `pr-draft`, `pr-status`, `pr-close` and `pr-merge` (default squash, optional `--merge-method merge|rebase`).
After cleanup use `pr-close --pr <number-or-url>` without Task ID. Close never deletes the remote branch or cleans up.
Only for an explicitly selected remote sync use `pr-sync-base --expected-base <reviewed-remote-sha>` with Task ID.
On a recorded PR merge conflict resolve and commit in that Worktree under authorized scope, retry the same sync and revalidate before `pr-update`. Preserve published history.

## Reviewed fresh governance base sync

Only when explicitly requested before tests, review the exact local base diff and reconcile overlapping candidates first.
With no staged changes or Task commits use `python3 -B framework/scripts/worktree-cli.py sync-base --task-id <task-id> --expected-base <reviewed-sha>`.
PR selection alone is allowed before publication or candidate verification. Preserve external backups and stop on interruption or unexpected changes.

## Task Acceptance with unrelated Model FAILs

Only [individually approved exclusions](../../../framework/rules/task-contract.md#task-acceptance-exclusions) can leave Acceptance passing with pre-existing Model failures.
Report raw Validation, required checks, Acceptance, approved IDs/reasons and unapproved failures separately.
