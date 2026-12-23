# Regression, caching and reproducible runs

## Validation cache

Do not save warning-bearing or incomplete results as count-only PASS cache records.
Keep their warnings/unverified scope visible on rerun. Reuse normal complete caches
only within the existing invocation input context (or an explicitly caller-owned PassCache
outside that context). Cache instances inside the context share successful results; leaving
it discards them, including when the same instance is used in a later invocation.

Successful catalog/service results are invocation-local, never persistent PASS files;
the external cache-directory option remains an in-memory namespace with its path guard.
Framework definitions are immutable during ordinary Project execution; definition edits
require fresh relevant providers in Framework development. Include mutable Project and
referenced inputs and file sets in invalidation; never rely on mtime alone. Reference-target
reads for invalidation do not expand service quality scope. Issue scans and report-only
Issue validation do not reuse PASS caches or apply input-change guards; retain execution
time and confirmed/unverified scope in their artifacts, without an input fingerprint.

For new inputs, changed contents, added/deleted files, missing cache entries, unknown dependencies, or symlinks, do not reuse successful results; revalidate within explicit scope. For ordinary Tasks, input changes during validation are FAIL; do not save that service's result. Issue scans do not stop for input changes and publish no PASS cache records. Run task contracts, Requirement/Acceptance, change scope, project topology, model part structure, scope-wide resource ownership/stack duplication, IaC/deploy safety checks, and Git diff checks every time. Do not infer scope from changed paths or fall back to out-of-scope overall validation. Caches do not replace current AWS values, change sets, plans, or account/region confirmation.

`--fresh` disables successful-result reuse. `--mode full` and `--all` also validate fresh. Invocation-local Model rows and input/path reuse is used even in fresh runs and does not carry over to the next execution.

Definition edits require a new process or fresh relevant providers; validation/adapter
code changes require a new Mapping validation lifetime. SDK factories and data-path
configuration are fixed when constructing an SDK provider. Arbitrary documents passed to
`catalog_properties` are validated; public schema views isolate mutable resource data.

Display reused/executed service counts and include reused validation counts in successful counts.
Do not terminate validation exceeding 60 seconds and call it PASS.

Integrated write reuses current-run candidate results, not service PassCache; never
regenerate or read saved outputs to create a service cache. Retain Catalog PASS only after
the input comparison succeeds. `--fresh` disables retained PASS reuse, not current-run
deduplication.

## Framework regression

Ordinary `task` / `local` loops, including staged snapshots, do not
automatically run Framework regression for changed files or missing Validation scope.
Explicit `full` / `--all` runs all UTs and no IT, retaining validator scope and safety
checks. Framework development runs related dedicated UTs and necessary
IT cases under Validation policy. CI runs all UT on pushes and PRs and all UT/IT on main/master.

[Framework UT](../../.github/workflows/framework-ut.yml) runs all UT on every push and pull request
and supports UT-only manual dispatch
with `framework/scripts/tests/run_it.py --ut-only`. This path returns the UT result before
IT discovery, collection, fixture-bundle creation or execution. PRs also skip Terraform
setup and IT definition comparison. The separate
[Framework IT](../../.github/workflows/framework-it.yml) runs all UT and IT with the default
entrypoint on `main`/`master` pushes and manual dispatch on those branches only. It has
no UT-only execution path.
Python 3.14, existing requirements and at most 2 UT workers remain unchanged. CI has no
changed-file/case selection or path filters. On main/master the IT runner executes every
discovered suite even after UT failure; either failure fails the job.
Existing pytest/direct entrypoints run in independent processes. It continues after suite failures, records PASS/FAIL and duration,
and reconciles runtime verification receipts with independently AST-discovered Python entrypoints.
Each expected pytest function must collect at least one node, and every collected node must pass
exactly once. Direct/helper/module completion and suite ownership remain required. Missing execution,
skips, unknown/duplicate nodes and invalid receipts fail the job. Explicit definition comparison reports
removed/renamed entry IDs and expanded node IDs for review; current-source receipts alone cannot
prove historical test deletion. See [IT discovery](../scripts/tests/README.md#it入口の自動発見と差分レビュー).
Full IT owns one immutable authored fixture bundle and its cleanup; modifying cases
use independent copies. Git/worktree integration tests validate that
functionality; other tests must not initialize Git/worktree environments unnecessarily. Generation events and before/after content/permission fingerprints
verify initialization counts and shared-fixture integrity. No real consumer Model inputs,
AWS credentials or live AWS resources are required. Do not add an extra Full loop.
Optional manual `baseline_ref` on main/master measures before/after once under identical dependencies
and separate fresh caches; normal CI executes only the current revision.
Confirm the current PR check PASS (UT only) before merging. Check IT results after
main/master execution; PR UT success does not prove IT validation. Pending, canceled,
unexecuted or failed CI is not completed validation. Configure the `Framework UT`
job as a required status check in GitHub branch protection/rulesets; repository files
alone do not enable that setting.

- When [Validation policy](loop-engineering.md#validation-policy) requires a scoped loop for design, implement, deploy, update, destroy, scenario/evidence, initialization or target migration, use `python framework/scripts/blueprint-loop.py --mode task`. Retain `validate-blueprint.py` inheriting Validation scope, properties/generated Markdown/JSON equality via its service-scoped `sync-model.py`, active task contracts, task-specific checks, and `git diff --check`.
- Select final regression under [Validation policy](loop-engineering.md#validation-policy). A required Full runs specified-scope validation and every `framework/scripts/tests/units/**/*.checks.py` and `units/**/test_*.py` through their existing Python script entrypoints with at most 2 parallel workers, aggregating diagnostics/failure lists in name order. Keep regression fixtures, mocks and fixed catalog inputs separate from ordinary tasks. Service parameter and typed service integration contracts run in CI; their split unit cases remain local. Reject an empty regression discovery or empty required service case selection; script counts are not coverage.
- Task/local loops retain Git change discovery for Task boundaries and diff checks, but never use those paths to select Framework UT/IT. Framework changes remain subject to Task Contract and Allowed paths restrictions.
- `--mode local` is also valid as the same scoped validation as `task`, except for the report-only issues post-save contract validation described above. Do not add a redundant task run. Explicit `--all` means overall validation plus all regression; scope `all` alone means overall Project validation without automatic Framework regression. `full` alone does not expand actual design scope. Repository-wide IaC checks remain enabled for explicit `full` / `--all`, not because Framework files changed.
- For read-only loops, continue regression and diff checks even if the validator fails; integrated write failures stop follow-up checks as specified in [Local loop execution](loop-execution.md#local-loop-execution). Prevent Python optimization from disabling assertions. Failed/unexecuted selected checks are FAIL.
- Retain existing mandatory CloudFormation deploy context, `aws cloudformation validate-template`, change set/change summary, delete/replacement checks, AWS account/region checks, and Terraform fmt/init/validate/plan/apply procedures according to each phase's rules/prompts. The loop does not replace actual IaC/deployment procedures or combine implement and deploy.

## Conflict resolution and reproducible validation

- Launch with `python -X utf8 framework/scripts/blueprint-loop.py --mode task` is recommended. Even under ordinary launch, the runner restarts in UTF-8 mode and passes `PYTHONUTF8=1` and `PYTHONIOENCODING=utf-8` to child processes. Before validation, confirm Japanese file reads/writes and child process output; do not start regression if this fails. Explicitly specify UTF-8 for text I/O.
- After conflict resolution, stage files to validate and this task's `tasks/<task-name>.md`, then specify `--staged --base <比較元commit>`. Explicitly specify a base commit matching the human's change scope and include incoming changes in the diff against it. Stop on unresolved index conflicts. Ordinary mode continues to validate unstaged/staged/untracked changes.
- Staged mode fixes the base commit, HEAD, and index tree and expands them into an independent Git repository outside the repository to validate that snapshot's runner, contract, and inputs. Do not include original workspace unstaged/untracked files or rewrite the original index. Setting snapshot HEAD to the base makes contracts, changed paths, and diff checks use the same basis. For ordinary Tasks, if original HEAD/index tree changes by completion, exit nonzero as stale; do not treat the old tree's result as a PASS for the latest state. Report-only Issue Tasks retain the saved snapshot result without this final Git/input comparison. This does not lock subsequent edits.
- Every regression test uses explicit synthetic project/Model inputs generated in temporary directories within tests, regardless of repository type or active Validation scope. Do not inspect the executing repository's `project.json` or `model/`, including existence checks, test-case discovery and cache inputs. Necessary framework inputs may be used; do not copy actual consumer issues, projects, models, designs or active tasks into fixtures. This rule does not restrict the selected service validation or ordinary import/issues workflows from reading their authorized inputs. Compare filesystem paths with `Path`; use `as_posix()` only for contract values requiring POSIX notation such as Markdown links.
- Only independent regression scripts run with at most 2 parallel workers; validators and Git diff checks run serially. `--jobs 1` permits serial comparison. Each check owns its temporary fixture and must not write shared workspaces. Run remaining checks after failure; on interruption, stop running child processes.

## Timing and long-running execution

- Each local loop run creates a `blueprint-loop-*` directory in the OS temporary directory outside the repository and displays its absolute path at start. `--log-dir <repository外のdirectory>` may specify the destination parent. Do not overwrite existing logs on concurrent runs/reruns. OS cleanup applies to temporary directories; specify a destination outside the repository when continued retention is needed.
- With `--profile`, measure `validate-blueprint.py` and its `sync-model.py` child using stdlib cProfile; save `.prof` and the top 25 cumulative-time entries in check logs in the same run directory. Also specify `--fresh` for cold validation measurement. Examine per-function breakdowns for fixture copying, catalog reading, generation, and validation. Measurement overhead prevents direct comparison with ordinary execution time. Since thread worker internals are absent from main-thread cProfile measurement, use `--validation-jobs 1` for detailed comparisons.
- Incrementally record UTC time, repository, Python launcher, loop/check PIDs, start/end, per-check/overall elapsed seconds, exit codes, and success/failure in `timing.jsonl`. Use monotonic clocks for durations; run all checks after failure. Save check stdout/stderr directly in per-check `.log` and display it in the terminal when the check finishes.
- If a check runs for 30 seconds or longer, display/save its name, elapsed time, and PID in the terminal and `timing.jsonl` every 30 seconds. This is a liveness indication that the child process has not exited, not a progress percentage or guarantee of extending the Copilot session.
- Agents start the local loop only once and track existing run logs/PIDs. Do not restart merely because tool waiting/tracking times out. Do not change repository inputs until checks finish or launch duplicate loops for the same repository. Do not add focused checks/full loops to unchanged unfinished runs.
- On session disconnection, reread the same active task and confirm the log path shown at start. Confirm `loop_end` success/failure, check exit codes, execution of all checks, and unchanged inputs during validation. Missing `loop_end` means incomplete; heartbeats alone are not PASS. Because PIDs may be reused, also match commands and process start times. Rerun the entire loop only if actual processes have exited without completion records. Do not reuse previous PASS if inputs changed.
- If VS Code Copilot command tracking cannot keep up with long execution, the human runs the same local loop in an ordinary terminal and the agent checks saved logs. Follow README procedures to distinguish settings, session errors, and terminal tracking; do not bypass by omitting validation.
- These timing logs are explicitly permitted local diagnostic output for non-scenario tasks; do not save/commit them under `tasks/` or `tests/results/`.
