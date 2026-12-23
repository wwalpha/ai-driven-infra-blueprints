# Loop Engineering Rules

Validation follows the change classification below. “Each change” means each coherent logical change set within the active task, not each editor save.

Start with [Validation policy](#validation-policy). For a required loop follow [execution](loop-execution.md#local-loop-execution), then the applicable [completion rules](loop-completion.md). Read [regression and cache procedures](loop-regression.md) only when selected by the policy.

## Dedicated import boundary

For `/import`, [IMPORT configuration authority](model-information.md#import-configuration-authority)
replaces the design validation/completion rules below: source and display transactions
are separate, and issues runs only when explicitly requested. Other workflows retain these rules.

## Task boundary

[task-contract](task-contract.md) is the authority for contracts, stopping, and resuming.

## Local loop

Read [Task transition](task-contract.md#task-transition), [Acceptance contract](task-contract.md#acceptance-contract), and [Selection and publication](task-contract.md#selection-and-publication). Read [Validation policy](#validation-policy) to classify the work. If a loop is required, read [Local loop execution](loop-execution.md#local-loop-execution); for Model changes also read [Change Validation and Full Model Validation](loop-execution.md#change-validation-and-full-model-validation). If Framework regression applies, read [Framework regression](loop-regression.md#framework-regression). If classification, OS or execution form is uncertain, resolve it before omitting a required section; if it cannot be resolved, stop.

The OS-independent entrypoint is `framework/scripts/blueprint-loop.py`. In examples,
`python` means a Python 3 launcher: use `py -3` on Windows or `python3` on Unix-like
systems when needed. In managed worktrees, follow [Run Python in the Worktree](../../.agents/skills/worktree/SKILL.md#run-python-in-the-worktree) for Python examples and standalone checks/pytest. After requirements change, run `python3 -B framework/scripts/worktree-cli.py setup --task-id <task-id>` from a surviving checkout with the ordinary launcher, using the returned Task ID.

## Validation policy

This section is the single authority for development checks and final validation across
AGENTS, Skills, Prompts and task completion sections. Their local-loop instructions apply
when the classification requires a loop. Choose from actual dependencies and behavior,
not directory names alone; inspect callers, imports, shared fixtures, registered template
consumers and affected outputs before narrowing. Use the broadest applicable row for a
mixed change. Task contracts, Acceptance requirements, and
phase-specific schema, generation, IaC, AWS and approval checks remain mandatory where
applicable; a lightweight documentation check is not evidence that these runtime checks ran.
Generated design Markdown/JSON is validated with its authoritative Model inputs, not
classified as an independent documentation edit. When a loop is required, read [Local loop](#local-loop) and its conditional mandatory reads. If classification, OS or execution form is uncertain, resolve it before omitting a required section; otherwise stop.

| Change | Required final validation |
| --- | --- |
| Markdown, Skill or Prompt text only | `git diff --check`, diff review and necessary reference/description checks; no local loop or regression |
| Isolated test fixture only | Tests consuming that fixture |
| Individual service properties or parts | Target service validation and affected saved-reference consumers |
| Individual module with proven bounded impact | Related tests and validation of the affected scope |
| Shared Framework logic | Dependency-selected UTs and necessary related IT cases; scoped validator |
| Validation infrastructure or execution control | Related selection/runner tests plus scoped validator |
| Unknown impact | Stop for missing dependency evidence; identify related feature tests before validation |

### Managed Worktree checks

Use the table above for development checks and the [completion table](../../.agents/skills/worktree/SKILL.md#complete-and-integrate) for the final command.
When finalize owns candidate validation, do not run the same scoped validator, loop, completion or publication Quality check separately.
For text-only changes the agent runs the lightweight checks above. Finalize still applies its built-in candidate checks.
Read [Validation scope](loop-execution.md#validation-scope) for scoped validation and the [conflict procedure](loop-regression.md#conflict-resolution-and-reproducible-validation) for staged or conflict-resolved inputs.
Read [Local loop](#local-loop) when running a loop. Reuse confirmed reads within the same Task.

Only after base synchronization use [revalidation after sync](#revalidation-after-sync).

For code, fixture, runtime or regression work read [Selecting related checks](#selecting-related-checks).
Read [Python Quality](#python-quality-before-worktree-publication) when Python, requirements, quality configuration or its workflow changes.
For all changes report checks and omissions with reasons. Finish each authorized phase before the next. Never start an unrequested phase.

## Selecting related checks

Normal changes use proven callers, imports and fixtures to identify related local tests; sharing a module never by itself requires all IT. Explicit release validation may separately request all UT/IT. During development, run directly related tests first. After a failure and a material fix,
rerun the failed test or affected service; for a fixture fix, run its consuming tests.
Do not run Full after each correction, repeat unchanged results, or retry Full with known
failures left unfixed. If dependencies need investigation, directly invoke the relevant existing UT
`framework/scripts/tests/units/<name>.checks.py` entrypoints or installed pytest test nodes during
repair. CI runs all UT on pushes and PRs and all UT/IT on main/master; local narrowing does not replace a required final Full or prove unknown impact safe.
For bounded final validation, run these tests and the existing Project scoped loop or
standalone scoped validator:

```console
python3 -B framework/scripts/tests/units/<name>.checks.py
python3 -m pytest -q framework/scripts/tests/units/<suite>.checks.py::<test-node>
python3 framework/scripts/validate-blueprint.py --repository-root . --task-file tasks/<task-name>.md
```

Use pytest only for existing pytest suites and an already available dependency; retain
script entrypoints for other suites. The standalone validator uses the contract's explicit
Validation scope; do not add `--all` or `--repository-wide-iac` for bounded checks.
Local regression discovers all UTs; caches, worker counts and validation scope are retained.
Ordinary Project Tasks treat Framework code and definitions as immutable. Deploy does
not scan/hash Framework definitions or compare them at start, mutation, Observed
synchronization or resume. Task, Model, IaC and current ChangeSet/request checks remain required; historical Journal completion is not a normal Deploy prerequisite. Task/local
loops do not select UT/IT from Framework Git differences; they validate the Project's
Validation scope and Task Contract. Framework development uses dedicated UT entrypoints,
`run_it.py`, Framework IT CI, or explicit Full. CI changed-file selection and its dependency mapping are removed. Explicit Full uses
`blueprint-loop.py --mode full --task-file tasks/<task-name>.md` once after repairs stabilize;
Full does not expand service scope to `all`.

If final Full fails, identify its direct causes, repair within the active task scope,
and rerun failed tests/affected services first. Re-run Full only after those fixes stabilize;
this is an allowed additional final attempt, subject to existing suspension/resume and
retry/stop rules. A failed, interrupted or stale run is never PASS. If inputs change after
successful validation, reassess the affected dependencies and classification before
integration; do not reuse stale success or repeat Full on unchanged inputs.

For human-authorized multi-phase work, each phase completes changes, targeted checks,
its classified final validation, commit, local-main merge and worktree cleanup before
starting the next authorized phase. Full is normally once per phase when required;
text-only phases use lightweight checks. Do not start an unrequested phase or create
another task merely because validation succeeds. Report executed checks, omitted checks
and classification reasons in the completion response; add no permanent reports/logs.

## Python Quality before Worktree publication

Worktree checks the committed candidate before a local fast-forward merge, the
first PR push, or a PR update push when Python sources under `framework/scripts`,
quality configuration, the Python requirements, or the quality workflow change.
The registered Worktree Python runs `framework/scripts/python_quality.py` against
the candidate's isolated checkout. GitHub Actions runs the same entrypoint using
its configured Python and the same Ruff pin. The check covers all of
`framework/scripts` and does not select UTs or ITs. Each attempted push checks
again when applicable. Remote reconciliation of a push that already happened
does not rerun the check.

A quality failure retains the Worktree for correction and prevents publication.
Review the command's diagnostics. After a correction, validate the new candidate
through the same Worktree operation. Requirements that conflict with the primary
shared environment stop publication until the installed environment matches the
candidate. Python interpreter versions can differ between the registered
environment and GitHub Actions, which can affect Python parsing. Direct Git
commands bypass this Worktree gate. Server-side merge enforcement requires
repository rules with a required quality status that is available for every PR.


## Change Validation and Full Model Validation

Read [Change Validation and Full Model Validation](loop-execution.md#change-validation-and-full-model-validation).

## Local loop execution

Read [Local loop execution](loop-execution.md#local-loop-execution).

## Validation scope

Read [Validation scope](loop-execution.md#validation-scope).

## Validation cache

Read [Validation cache](loop-regression.md#validation-cache).

## Framework regression

Read [Framework regression](loop-regression.md#framework-regression).

## Conflict resolution and reproducible validation

Read [Conflict resolution and reproducible validation](loop-regression.md#conflict-resolution-and-reproducible-validation).

## Timing and long-running execution

Read [Timing and long-running execution](loop-regression.md#timing-and-long-running-execution).

## Design task completion

Read [Design task completion](loop-completion.md#design-task-completion).

## Infrastructure task completion

Read [Infrastructure task completion](loop-completion.md#infrastructure-task-completion).

## Infrastructure destroy completion

Read [Infrastructure destroy completion](loop-completion.md#infrastructure-destroy-completion).

## Scenario-test task completion

Read [Scenario-test task completion](loop-completion.md#scenario-test-task-completion).

## Other task completion

Read [Other task completion](loop-completion.md#other-task-completion).

## Retry and stop

Follow [task-contract](task-contract.md#retry-and-stop) for stopping/retry and authorization scope.

When a local loop is required, its PASS displays executed Requirement IDs, Acceptance check count, task type, and framework regression script count. Do not substitute generic validation for that required evidence. For classifications completed without a loop, confirm their required checks and Acceptance requirements; report that no local loop ran.

## Model-only final integration

Read [Model-only final integration](loop-completion.md#model-only-final-integration).

## Validation results and Task Acceptance

Read [Validation results and Task Acceptance](loop-completion.md#validation-results-and-task-acceptance).

## Revalidation after sync

After local or PR synchronization compare the inherited changes and resulting Task edits with the last tested inputs.
Start with changed paths. Inspect relevant diffs, history and consumers when paths alone are insufficient.
Use the broadest matching row. This decision concerns related tests only. Always validate the final candidate through its designated workflow.

| Change since the last successful checks | Action before integration |
| --- | --- |
| No changed paths, or only unrelated documentation or independent tests, with unchanged tested inputs and dependencies | Keep the existing passing results. |
| Task code, overlapping edits or changed behavior | Review the combined change and rerun affected checks. |
| Shared module, fixture, requirements, runner or configuration | Identify affected consumers and rerun their checks. |
| Impact unresolved or results missing | Establish dependencies and run missing checks. Stop if impact remains unknown. |

Reuse the sync review and prior passing whitespace check when tested inputs are unchanged.
A plain `git diff --check` cannot check committed edits. Do not repeat it on a committed candidate.
For finalize-owned validation, finalize checks candidate whitespace. If an independent comparison is required, use `git diff --check <reviewed-base-sha> <candidate-sha>`.

After the affected checks pass, use one route below. For unchanged sync (`ok`) skip this table.
Do not repeat completion, generation, deployment or PR publication to test a candidate.

| Candidate after `needs_validation` | Next action |
| --- | --- |
| Framework or Model-only with finalize-owned checks | Return to step 5 for final validation. |
| Completed implement or infrastructure update | Run the read-only task loop below on the synchronized candidate. On PASS return to step 5. |
| Completed Issues | Rerun the report-only read-only local loop. On PASS return to step 5. |
| Dedicated workflow | Follow its authorized revalidation and integration boundary. Stop if no supported validation route exists. |

For an already published PR, use the selected `pr-update` path instead of initial publication or local merge.
On failure retain the Task and candidate. Never reopen a completed contract to bypass a rejection.

**Completed implement or infrastructure update only — Worktree root**

```console
python3 -B framework/scripts/worktree-cli.py run -B framework/scripts/blueprint-loop.py --mode task --task-file <task-file>
```
