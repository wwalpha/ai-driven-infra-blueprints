# Pull request operations

## Explicit PR publication

Follow [PR integration](../../../../framework/rules/task-contract.md#explicit-pr-integration). Deploy cannot use PR mode.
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
