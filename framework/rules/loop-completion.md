# Workflow completion and acceptance

## Design task completion

Before design questions, on resume, target changes, before design contract registration, and before saving, run `check-design-naming.py` for all targets as the start gate in `aws-resource-naming.md`, except for the dedicated `/import` workflow (including `--dry-run`). That workflow uses source/acquisition safety checks and separate display generation; design validation is deferred to explicit issues. Do not start/continue ordinary design for unregistered rules, empty patterns, read failures, or unexecuted/failed checks; identify missing resource types/properties and stop before model updates. Follow common naming rules for CREATE/IMPORT and explicit exclusion scope.

1. Update authoritative environment-specific properties inputs specified by the active prompt. Only when existing-resource retrieval is specified, validate read-only AWS context before repository changes and directly reflect differences in selected properties of human-selected resources to current values.
2. For existing-resource retrieval, reflect only necessary non-ARN current identifiers in observed.row.*.value. Do not save secrets, generated ARNs, or resource provenance.
3. Save confirmed design values in the corresponding properties through Change Validation. New Resources require mandatory root properties; existing Resources select only rules related to changed fields and affected reference contracts. Generate and validate required Views through the existing guarded generation path, with its existing handling of unresolved Issues and pending references. Also generate `bucketDefinitions` Macie Job mapping tables from model documents. Retain saved Markdown/JSON for services whose generation fails and save successful services in the same coherent change. Report Model save and View synchronization separately; unresolved required Views prevent Task completion.
4. For ordinary managed Model-only /update, generate with `sync-model.py --write` and invoke finalize as described in [Local loop execution](loop-execution.md#local-loop-execution). For standalone design, run `python -X utf8 framework/scripts/blueprint-loop.py --mode task --write --task-file tasks/<task-name>.md` once to generate and perform final validation. Dedicated operations retain their own generation APIs.
5. Finish the task without changing IaC, AWS mutation, scenarios, or results.

## Infrastructure task completion

Infrastructure task Task contracts must contain exactly 1 `Infrastructure phase`; only `implement`, `deploy`, `update`, or `destroy` are permitted.

`implement` phase:

1. Using approved design and service models as input, create/change only IaC specified by the active prompt.
2. Perform the existing local Model/provider-schema and mapping checks with shared CloudFormation decoding, or `terraform fmt -check`, `terraform init -backend=false`, and `terraform validate` for Terraform.
3. Do not execute AWS APIs, CloudFormation change sets, Terraform plans, deploy/apply, or observed value updates.
4. Run the local loop and finish.

`deploy` phase:

1. Run deterministic preflight with validated IaC. Preserve failure evidence and AWS execution state under [Deploy failure and runtime recovery](cloudformation.md#deploy-failure-and-runtime-recovery). Use a separate authorized Implement Task for IaC corrections.
2. Confirm scope with AWS ValidateTemplate and change sets for CloudFormation; validation and saved plans for Terraform.
3. If no unapproved delete/replacement exists, deploy/apply only targets authorized by the active prompt. If any exists, explain targets, reasons, impacts, and current execution state and wait for human confirmation; after approval, resume in the same task with the same change set or saved plan.
4. For CloudFormation Deploy, save current successful, failed, rolled-back, partial, running, unexecuted or unknown observations through the shared Model writer. Desired stays fixed. Terraform retains its existing success rule.
5. Keep AWS results, Observed, generation, Validation and Task status separate. CloudFormation Deploy completes locally after its AWS requests are settled, required outputs are saved and Validation and Task Acceptance pass. A failed AWS attempt remains FAIL. Keep tracking active or uncertain requests. Do not proceed to scenario tests.

`update` phase:

1. Confirm only uncommitted authoritative service Model inputs manually edited by the human before task start as immutable intended-design input.
2. Generate Markdown from runtime Models, create/change target IaC, and perform local static validation.
3. Run deterministic preflight and confirm change set/plan scope. For unapproved delete/replacement, wait for human confirmation with an explanation; after approval, resume authorized deploy/apply in the same task with the same change set or saved plan.
4. Update model observed values and regenerate Markdown only after successful AWS mutation.
5. Confirm Codex has not changed the human's intended-design diff; after the local loop, finish without proceeding to scenario tests.

## Infrastructure destroy completion

Infrastructure phase `destroy` is an independent CloudFormation Stack workflow:

1. Resolve local ownership/write paths and confirm exact target/account/region/profile/pinned StackIds, protection and nested identity.
2. Validate actual export/import dependencies for the whole scope before any delete.
3. Delete standard stacks in reverse DeployOrder with bounded same-order concurrency; stop starts on failure and drain running stacks.
4. Confirm DELETE_COMPLETE using pinned session evidence; fresh ALREADY_ABSENT is reported separately.
5. Reset only proven deleted stacks' observed identifiers and incoming references to PENDING_DEPLOY, preserving desired inputs.
6. Regenerate affected Markdown/JSON in one batch (partial success permitted, failed/unexecuted unchanged).
7. Run `python framework/scripts/blueprint-loop.py --mode task --task-file <task>` once, then complete only after terminal/sync evidence and PASS.
8. Finish without scenario tests or another task.

Do not require deploy/implement IaC validation in destroy: no cfn-lint, validate-template, change sets, template/parameter/artifact checks, deploy preparation, clean revision check or deployment input guards. The scoped loop retains model/generated equality, task boundary, issue, catalog/schema and common checks; it skips IaC validation. Framework implementation changes follow [Validation policy](loop-engineering.md#validation-policy).

## Scenario-test task completion

1. Create/update scenario definitions and test implementations specified by the active prompt.
2. Run tests against the AWS account corresponding to the specified environment/target directory.
3. Update the same scenario-scoped current results and stable evidence files.
4. Update results not rerun after scenario changes to `STALE` or `NOT_EXECUTED`.
5. Run the local loop and finish without proceeding to failure remediation or another task.

## Other task completion

- `initialization`, `governance`, `catalog-maintenance`, and `migration` select final validation under [Validation policy](loop-engineering.md#validation-policy), validate only active prompt scope and finish.
- Non-scenario tasks must not save verification output under `tests/scenarios/**` or `tests/results/**`. Human-run `/model-test` audit logs follow the separate [Task boundary](task-contract.md#task-boundary) exception; offline mock verification still uses temporary directories outside the repository.
- By default, non-scenario task verification results belong only in Codex completion reports.

## Model-only final integration

Follow [Reference diagnostics](model-information.md#reference-diagnostics). Keep Model
validation and View generation states separate. PENDING_DEPLOY has its own deployment meaning: a valid
logical reference may pass Model validation before its physical value is deployed. Run
all mandatory Change Validation checks, including candidate target, type and attribute
checks; an interrupted or unexecuted mandatory check blocks completion. Preserve pending
warnings and finish required View generation using the existing PENDING_DEPLOY
projection before final Validation. Retained or not-generated Views do not prove completion. Invalid references,
unresolved mandatory checks and actual failures block integration. Do not add Full
Validation to Model updates.

The running /update Model-only parent prepares source and generated views, then finalize
creates its private candidate commit using the reviewed latest local base. If the base advances, synchronize and revalidate before integration. Run the existing
classified read-only final loop once on that candidate. Pass its immutable in-call
FinalCandidate explicitly through run_loop/run_validation/TaskValidation/import checks;
UT selection, Full guard, Acceptance and whitespace checks all use base→candidate.
The final meaning check runs once in TaskValidation, not again through source/view sync.
Standalone complete retains its own check; integration consumes the successful result
for status and merge without another loop. The validation interval holds no lifecycle
lock. Recheck base, HEAD, clean state and exact permitted status transition before merge.
On FAIL retain the candidate, Worktree and Task status. For an authorized model-delete correction, retain the earlier candidate commit and validate the corrected candidate.
No successful deletion leaf invokes final validation. Require every registered deletion
before commit preparation; merge only after the single parent final check succeeds. Cleanup runs in the
surviving ordinary-Python parent after the registered-runtime child exits.

The same final-candidate composition also applies to an explicit
[Value-preserving Model refactor](task-contract.md#value-preserving-model-refactor).
Its ordinary design save guard verifies source candidates; TaskValidation invokes the
refactor meaning check through require_import_changes on the actual latest-base
candidate. Generation remains the existing path, and independent complete retains its
own check. No second pre-finalize final loop or completion is required. Ordinary Model-only design/update changes also use this final-candidate composition when
the contract forbids AWS and deploy/apply and the declared and actual changes are Model
and generated design files only. Other design tasks retain ordinary integration.

The same Model-only final-candidate composition applies to
[Standalone Model reference retarget](task-contract.md#standalone-model-reference-retarget).
Source saves already prove the complete declared retarget and preservation; final
TaskValidation independently proves latest base→candidate after rebase, without transfer
or deletion requirements. Generation uses existing APIs and does not decide meaning.
Retain classified final validation, exact-HEAD merge checks. Do not add
IT as a requirement of this operation, or automatically regenerate/retry on failure.

Framework-only governance/catalog-maintenance/migration tasks with explicit
`framework` Validation scope reuse this final-candidate composition and the existing
Framework scoped loop. Classification checks both declared and actual paths and
excludes Consumer Model, generated design and IaC changes. Framework validation does
not require environment/target/service tuples or load Models. It still executes
Task Scope, type, Acceptance, Framework structure/catalog and candidate whitespace
checks; empty service scope is not a validation bypass. Run related UTs, necessary
IT and applicable static checks through their existing entrypoints under
[Validation policy](loop-engineering.md#validation-policy), reassessing dependencies after rebase. The
scoped loop does not automatically select those tests. Only PASS can complete and
merge the unchanged candidate. Failure retains the candidate and Task status. Other Task types retain their existing validation and completion order.

Managed Task comparisons use the Task creation or verified synchronization boundary,
checking that boundary is an ancestor of Task HEAD independently of the current base.
Include every
committed Task path and working/index/untracked path in classification and scope
checks; never filter changes by Modified files. This same boundary is used by
integration preparation, Task validation and resume so inherited base commits do
not become Task-owned changes after rebase.

## Validation results and Task Acceptance

Final Validation status is exactly PASS or FAIL. PASS requires completion of every
applicable mandatory check and valid logical reference contracts. Invalid input,
exceptions, interruptions, missing dependencies and unexecuted mandatory checks are
FAIL with check_id, scope, concrete reason, known source/Resource/Property, underlying
diagnostics and existing diagnostic IDs. Empty or unspecified reasons are invalid.
An internal not-started check is execution bookkeeping, never a public third status.
Record `metadata.complete` when a handler finishes or exact required child results
prove completion. `started`, PASS alone and execution-suppression flags are not
completion evidence. A complete FAIL remains FAIL. Reuse requires the same candidate
and scope; in-flight reentry is an incomplete FAIL. Aggregate the required children,
including pre-registered, replaced and imported results, without overwriting same-key
failures or inheriting unrelated failures. Do not cache failed or incomplete results.
Register the Task-specific required plan before execution, run its missing checks, and
refuse completion when any required check cannot finish. Inapplicable checks are not
planned; never reclassify a required check merely to avoid failure. Child failures,
interruptions and scopes survive aggregation and candidate changes without overwriting
same-ID results. Duplicate diagnostics do not erase failed check outcomes.

Normal pending_deploy is separate reference information after logical target/type/
attribute validation. Continue required generation, comparison and Policy checks using
the existing PENDING_DEPLOY projection for unavailable physical values. Normal pending
does not defer Views or remove checks/results from the validation plan. Fix a leaked
normal-pending exception at its resolution boundary; an exception that still aborts a
required handler is FAIL, including when pending diagnostics are present. Retained or
unavailable Views are not evidence of completed generation. Required View checks that
cannot execute are FAIL; never discard a failure because it contains pending diagnostics.
Keep service-level partial generation, publication locks and rollback unchanged.

Raw Validation and Task Acceptance are separate. Required corrections and regressions
must be repaired and revalidated to PASS; Human approval cannot bypass them. Only an
unrelated pre-existing Model input FAIL may be excluded from this Task Acceptance after
LLM investigation and the exact Human approval described in
[Task Acceptance exclusions](task-contract.md#task-acceptance-exclusions).
The raw FAIL, reason and ID remain visible. Report raw Validation, required checks,
Task Acceptance, approved out-of-task FAILs and any unapproved FAILs independently.
No global failure allowance, arbitrary skip or automatic path-only exemption exists.
