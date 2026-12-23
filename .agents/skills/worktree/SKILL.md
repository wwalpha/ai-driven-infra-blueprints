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
On any failure go to [Failures and cleanup](#failures-and-cleanup). Never create a replacement for a retained Task.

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
On rejection use [Failures and cleanup](#failures-and-cleanup). On success go to 3 for local integration.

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
On failure use [Failures and cleanup](#failures-and-cleanup). On success use the matching row below. Dedicated workflows take precedence.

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
For selected PR mode use [PR publication](#explicit-pr-publication) instead. For local integration the primary checkout must hold the clean base. If blocked by original edits, preserve them and report the blocker. Never stash or discard them automatically.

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
Within this Task reuse the assessment without probing while destinations, symlinks and policy remain unchanged. Reassess new destinations. Obtain required platform approvals for each operation.
Request native permission initially for known protected writes. If uncertain use the ordinary invocation. Never probe by writing.
For a confirmed sandbox denial with no changes, request native escalation and retry at most once. Stop on partial or unknown state. Never bypass guards.

## Base synchronization and revalidation

Allow three consecutive local syncs per integration attempt. If step 5 requests a fourth, stop before diff or sync and report the changing SHAs.
`needs_sync` is separate from correction retries. From the original root use the last reviewed base SHA (initially `start`) and the full SHA returned in `needs_sync`.
Confirm the Task and candidate from existing evidence. Review changed paths before synchronizing. Inspect history and relevant diffs if paths alone cannot establish impact or history was rewritten.

```console
git diff --name-status <previous-base-sha> <reported-base-sha>
```

After review synchronize from the original root.

```console
python3 -B framework/scripts/worktree-cli.py sync-latest-base --task-id <task-id> --expected-base <reported-base-sha>
```

Local sync replays proven linear Task history. On `needs_validation` apply [revalidation](../../../framework/rules/loop-engineering.md#revalidation-after-sync) in the Worktree.
For unchanged tested inputs on a committed Framework candidate, skip plain `git diff --check` and return directly to 5 for candidate validation.
After required checks or unchanged `ok`, return to 5 using the reviewed SHA as the next baseline.
Stop on conflict, interrupted sync, unexpected HEAD or unknown outcome. Preserve the candidate. Never reset or abort automatically.

## Failures and cleanup

Report the error, incomplete checks, Task ID and retained resources. Preserve status and all remaining resources. Never recreate partially removed resources. Never automatically suspend, amend or discard.
Apply [retry limits](../../../framework/rules/task-contract.md#retry-and-stop) and [self recovery](../../../framework/rules/task-contract.md#self-recovery) before corrections.

| Condition | Action |
| --- | --- |
| Sandbox denial | Follow the permission procedure above. |
| Own contract omission | For `invalid ## Modified files entry`, fix the quoted path in the external source. Never create a directory to fix syntax. Retry only after correcting the source within scope. |
| Test or validation failure | Stop integration. Report the failing check. Only authorized fixes may proceed to affected checks and final validation. |
| Setup failure | Keep allocation. Report setup error before explicit maintenance. |
| Busy lock, unknown ownership, conflict or unclear failure | Stop for review. Never delete locks or edit lifecycle metadata. |
| Merge succeeded but cleanup failed | Report merge and remaining resources from the result. Inspect only missing or inconsistent evidence. Do not merge again or invoke destructive cleanup. |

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
Keep PR mode on resume. Selection belongs to step 2.
**Step 5 only — original root.** After required checks publish the initial PR. Append `--draft` only for a requested Draft.

```console
python3 -B framework/scripts/worktree-cli.py finalize --task-id <task-id> --create-pr
```

Use authenticated `gh` and the verified origin. Never override pre-push hooks or force push. On success go to 6 with `prPublication.url`, number and state. Keep Worktree and branch.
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
