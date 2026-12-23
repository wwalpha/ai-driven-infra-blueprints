# Base synchronization and recovery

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

Local sync replays proven linear Task history. On `needs_validation` apply [revalidation](../../../../framework/rules/loop-engineering.md#revalidation-after-sync) in the Worktree.
For unchanged tested inputs on a committed Framework candidate, skip plain `git diff --check` and return directly to 5 for candidate validation.
After required checks or unchanged `ok`, return to 5 using the reviewed SHA as the next baseline.
Stop on conflict, interrupted sync, unexpected HEAD or unknown outcome. Preserve the candidate. Never reset or abort automatically.

## Failures and cleanup

Report the error, incomplete checks, Task ID and retained resources. Preserve status and all remaining resources. Never recreate partially removed resources. Never automatically suspend, amend or discard.
Apply [retry limits](../../../../framework/rules/task-contract.md#retry-and-stop) and [self recovery](../../../../framework/rules/task-contract.md#self-recovery) before corrections.

| Condition | Action |
| --- | --- |
| Sandbox denial | Follow the permission procedure above. |
| Own contract omission | For `invalid ## Modified files entry`, fix the quoted path in the external source. Never create a directory to fix syntax. Retry only after correcting the source within scope. |
| Test or validation failure | Stop integration. Report the failing check. Only authorized fixes may proceed to affected checks and final validation. |
| Setup failure | Keep allocation. Report setup error before explicit maintenance. |
| Busy lock, unknown ownership, conflict or unclear failure | Stop for review. Never delete locks or edit lifecycle metadata. |
| Merge succeeded but cleanup failed | Report merge and remaining resources from the result. Inspect only missing or inconsistent evidence. Do not merge again or invoke destructive cleanup. |

Only on explicit disposal authority use `cleanup --task-id <task-id>` from the original root. This discards even uncommitted and ignored files.
Use `branch-delete --branch codex/worktree/<task-id>` only for one explicitly named orphan without Task state. See [ownership and disposal](../../../../framework/rules/task-contract.md#explicit-pr-integration).

### Explicit shared Python maintenance

Stop active Tasks and Python children before maintenance or canonical requirements changes. Use only primary requirements.
Resolve conflicting versions through normal integration. Never install globally or run a relocated venv. Preserve unknown or broken environments for review.
For a reviewed rebuild preserve the owned old directory outside the metadata and Worktree tree first. From a surviving updated checkout run
`python3 -B framework/scripts/worktree-cli.py setup --task-id <task-id>` for the existing unmerged Task. Require the step 1 readiness result.
See [PDF dependencies](../../../../README.md#pdf-dependencies) for export-only native checks.

For Windows temporary-directory deletion `WinError 5`, confirm the existing primary `.worktrees` supports temporary file operations.
Set `$env:TMPDIR`, `$env:TEMP` and `$env:TMP` to its absolute path in each affected PowerShell process before `run`.

## Reviewed fresh governance base sync

Only when explicitly requested before tests, review the exact local base diff and reconcile overlapping candidates first.
With no staged changes or Task commits use `python3 -B framework/scripts/worktree-cli.py sync-base --task-id <task-id> --expected-base <reviewed-sha>`.
PR selection alone is allowed before publication or candidate verification. Preserve external backups and stop on interruption or unexpected changes.

## Task Acceptance with unrelated Model FAILs

Only [individually approved exclusions](../../../../framework/rules/task-contract.md#task-acceptance-exclusions) can leave Acceptance passing with pre-existing Model failures.
Report raw Validation, required checks, Acceptance, approved IDs/reasons and unapproved failures separately.
