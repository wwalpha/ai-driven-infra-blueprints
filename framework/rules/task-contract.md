# Task Contract Rules
Model correction does not require the old Model to be valid or unchanged. IMPORT Resources may be acquired repeatedly and updated or corrected. Safety is determined by Task change authority, necessary Human consent and the final Model integrity. IMPORT acquisition/registration remains exclusive to `/import`; `/aws-pull` additionally permits read-only comparison of existing CREATE Resources before its approved Model-only Task; ordinary `/update` may correct only the Resources and fields explicitly requested by the Human, without AWS acquisition authority. Dedicated merge/delete/retarget and value-preserving operations retain their own raw-value preservation checks.

Use the common transitions below. For a dedicated operation read its linked section in [Model contracts](task-contract-model.md). Consult [recovery and exclusions](task-contract-recovery.md) only for a correction or an explicit exception.

## Dedicated import boundary

For `/import`, [IMPORT configuration authority](model-information.md#import-configuration-authority)
replaces the design validation/completion rules below: source and display transactions
are separate, and issues runs only when explicitly requested. Other workflows retain these rules.

## Task transition

Before choosing a prompt, read [Workflow selection](#workflow-selection).
For changes, also read [Selection and publication](#selection-and-publication),
[Task registration](#task-registration), [Common transitions](#common-transitions),
[Conditional transitions](#conditional-transitions), [Task boundary](#task-boundary)
and [Acceptance contract](#acceptance-contract), even when linked only here.
Read-only investigation/chat-only consultation needs no contract. Execute only the
selected workflow and active Human scope.

## Selection and publication

Humans select worktrees for concurrent tasks and IMPORT. Use the selected Task status, scope and Modified files.
Finish edits before generation/validation; resume only after it exits. No concurrent
input, contract or output edits in that worktree, except the command's planned saves.
Read-only review is allowed; parallel edits need a separate Human-selected worktree.

Use guarded publication APIs with the publication lock and per-service rollback.
For ordinary generation, the final all-target comparison must confirm unchanged consumed
inputs, required file sets and selected contract before any save, even for unchanged outputs. On change,
report paths, preserve external edits and stop all saves without automatic retry.
Publish only changed generated outputs. IMPORT/other authority writers retain their
own publication checks; this is no continuous concurrent-edit guarantee.

## Workflow selection

Select the Skill **before searching project data**. Open its known path `.agents/skills/<skill>/SKILL.md` directly. For a scoped lookup, the first Model content read is a targeted query from the selected prompt. Do not start with repository listings, recursive searches or full properties dumps. If the entry is unknown, list only `model/<environment>/<target-directory>/*.properties`. Batch independent reads in one tool call and reuse their output.

Select from the Human's request before loading a prompt. IaC-only work loads implement without reading `05_update.md`. Model design changes cannot be performed by implement. Retain update branches and AWS authorization boundaries.

| Request | Skill |
| --- | --- |
| Implement IaC from approved Model | implement |
| Correct IaC without changing Model, including Model/IaC mismatches on the IaC side | implement |
| Change Model and IaC locally without AWS | update Model-only first, then stop. Implement requires a separate request against the approved Model |
| Change Model design values | applicable update branch |
| Regenerate Markdown/JSON after a Framework display change with unchanged Models | service-scoped `migration` with exact generated outputs in Modified files and Allowed paths |
| Reflect an explicitly requested Model change into IaC and AWS | update infrastructure branch |
| Deploy only | deploy |
| Approved IaC correction after Deploy failure | implement as an independent Task |

## Task registration

- Types: `initialization`, `design`, `infrastructure`, `scenario-test`, `governance`, `catalog-maintenance`, `migration`. The active prompt is the change contract, not permanent design authority.
- For managed Worktree Tasks, use the generated Task ID and returned `tasks/<task-id>.md`. Register the Task contract as the first repository change with the requested type/target/Goal. Preserve other contracts and uncommitted changes; clean without a contract is idle.
- Status: `running`/`suspend`/`completed`. `## Modified files` lists exact paths within Allowed paths for this contract, new files, generated outputs, parts and deletions. No globs, directories or other Task contracts.
- When the child specifies registration use only that procedure. Otherwise register with `task_contract.py --task-file tasks/<task-name>.md --source <external-contract-file>`. Select per process with `BLUEPRINT_TASK_FILE` or `--task-file`; selection is mandatory for Task execution with multiple running Tasks. Standalone offline Model CLI queries (`find`, `resource`, `trace`, `read`, `incoming`, `render`, `template-users`) may inspect without selecting a Task when none of the concurrent running Tasks is an IMPORT workflow. Explicit selectors and IMPORT restrictions still apply. This grants no write or AWS authority. Before changing a necessary new path, update Modified files/Allowed paths and refresh with the same selector.
- For managed Framework governance copy the [required template](#managed-framework-example). Include the current contract in both path lists.

## Managed Worktree resume

Only for a retained allocation of this same Task, match the returned Task ID, branch and lifecycle record.
Use prior Create or Setup evidence for the surviving primary, Worktree, task_file and Python readiness.
Inspect only missing evidence for this Task. Stop if identity or state is uncertain. A new Deploy always starts fresh.
Use the first matching row below. Step numbers refer to [Worktree steps](../../.agents/skills/worktree/SKILL.md#create-and-execute).

| Evidence | Next action |
| --- | --- |
| Merged | Step 6 if cleaned. Otherwise report remaining resources without repeating merge or cleanup. |
| Suspended, blocked, failed setup or unresolved external operation | Stop normal execution. Follow authorized recovery only. Never auto-resume or resubmit. |
| PR already published | Use only explicitly requested PR operations. |
| Ready allocation, no contract yet | Step 2. |
| Registered, explicitly requested PR selection pending | Select in step 2 before validation. Skip registration. |
| Completed but unmerged, or all pre-integration requirements met for the same candidate | Step 5 if managed integration applies. Follow pending sync or revalidation first. |
| Running with edits finished | Step 4 for outstanding checks and completion only. |
| Running with work remaining | Step 3. |

Preserve the selected integration mode. Reuse only results for unchanged inputs and dependencies.
Do not re-register unchanged contracts. Refresh required scope changes through the authorized procedure.

## Common transitions

- For managed Tasks use the [completion table](../../.agents/skills/worktree/SKILL.md#complete-and-integrate). When finalize or complete-on-pass owns completion, skip the separate `--complete` command.
- For independent completion finish requested work, successful final validation under [Validation policy](loop-engineering.md#validation-policy), all Requirement ID Acceptance checks and workflow completion conditions before `task_contract.py --task-file tasks/<task-name>.md --complete`. IMPORT retains its scope, Model and Acceptance checks; contract retention follows Task boundary.
- For a standalone Task, on a stopping check error suspend only the explicitly selected Task. `## Suspension reason` must name the check, file, concrete error and necessary external log path; keep only the current reason. The loop suspends after all checks finish or children stop, including precheck failures. Staged status changes apply only to the snapshot.
- For Worktree Skill-managed Tasks, preserve the current Task status, Worktree, branch, contract and changes on check failure; report errors and incomplete checks. Do not automatically suspend, resume or recover. Correct and revalidate only under the existing Task authority and Validation rules. If ownership is uncertain, do not change Task status.
- For standalone Tasks outside the loop, suspend unresolved stopping errors with `task_contract.py --task-file tasks/<task-name>.md --suspend-reason '<concrete problem>'`. Preserve other contracts/changes; do not repair unrelated failures. Safely resolved operation errors may continue under [Self recovery](task-contract-recovery.md#self-recovery).
- While suspended, do not run generation, deploy or loops. `task_contract.py --task-file tasks/<task-name>.md --resume` performs read-only Scope preflight; success sets running/clears the reason, failure retains status/reason. Autonomous resume requires [Self recovery](task-contract-recovery.md#self-recovery); other Human approval boundaries remain. It also refreshes a running Task.
- Read-only calls may select no contract; updates need a selected current contract. Different type/target/Goal means a new Task; saving a chat-only design needs a new `design` Task before writing.
- Do not change type/phase during retry, start another Task after success, automatically proceed to scenarios after infrastructure changes, or repair failed tests by changing design/IaC or redeploying. Follow [Retry and stop](#retry-and-stop).

## Conditional transitions

Before operating, read applicable rows in addition to Common transitions.
If applicability is unknown, read the section before omitting it.

| Condition | Required read |
| --- | --- |
| Any Issues report save | [Issues report publication](#issues-report-publication) |
| Independent Deploy or CloudFormation completion | [Deploy task transitions](#deploy-task-transitions) |
| Framework-only governance/catalog-maintenance/migration with `framework` Validation scope | [Framework final candidates](#framework-final-candidates) |
| IMPORT acquisition/publication/completion | [Dedicated import boundary](#dedicated-import-boundary) |
| Operation/check failure, retry or resume | [Self recovery](task-contract-recovery.md#self-recovery) and [Retry and stop](#retry-and-stop) |

## Issues report publication

Retain Scope checks, atomic publication and rollback.
Save only issues.md/iac-issues.md; ignore `iac-issues.state.json` without updating or deleting it.

Service-scoped report-only issues `migration` follows [Snapshot and publication](issues-investigation.md#snapshot-and-publication)
in the selected checkout. Standalone saving requires no Worktree. When explicitly
combined with `/worktree`, apply the same report-only rules in the managed Worktree.
Do not collect/compare HEAD, commits, worktree, index or untracked changes for
validation/completion or attribute other Tasks' changes to it. Retain
contract/scope/Acceptance, report destination Allowed paths and whole-target Snapshot/Review integrity.
Input changes during/after scanning require no stop, rescan or renewed review.
Ordinary Tasks retain Git/input safety rules. Any explicitly selected Worktree
integration happens after report-only completion and follows the normal
[Worktree integration checks](../../.agents/skills/worktree/SKILL.md#complete-and-integrate).

## Deploy task transitions

A new independent `/deploy` first uses the Worktree Skill Create and successful Python Setup, then registers its explicit Task contract in the returned Worktree with the returned Task ID.
SDK completion requires settled request evidence, saved Observed and required Views,
local validation and Task Acceptance. Preserve AWS FAIL as a separate result.
Direct CLI keeps its own scoped evidence and local completion procedure. Legacy
Git recovery and other Task integration remain separate.


## Framework final candidates

Use the [Framework row](../../.agents/skills/worktree/SKILL.md#complete-and-integrate) for managed Framework-only Tasks.
No Consumer tuple is required. Finalize validates and completes the exact candidate before local FF integration or explicit PR publication.

## Explicit PR integration

Only a Human request for a PR selects Worktree `finalize --create-pr`; append `--draft`
for initial Draft publication. Local FF Merge → automatic Cleanup remains the default.
Existing completion, validation and scope checks apply before initial
publication. The verified candidate is published without local-base merge or cleanup;
`integrationMode: "pr"` and publication intent retain candidate/base/Task/repository identity,
PR number/URL, GitHub state and separate Draft state. Plain finalize preserves the selected integration mode and Draft status.

For an explicitly requested PR, select PR mode before Task validation using the existing
Worktree lifecycle; selection records intent without inspecting or synchronizing the base.
PR creation and updates do not require the base to match the validated baseline; GitHub
handles conflicts and merge conditions. The same Task/Worktree may explicitly `pr-update`:
validate a new descendant candidate,
retain old published HEAD/new candidate in the update intent, and use ordinary FF Push
only when the remote HEAD equals the expected old HEAD. No force Push, published-history
rebase, new PR or cleanup follows Push. Remote drift or an unconfirmed creation without a
matching PR requires review. A recorded create intent prevents a second create request.
`pr-ready`/`pr-draft`, `pr-merge`, `pr-status` and `pr-close` are independent explicit tools.
Confirmed GitHub merge (including squash/rebase) triggers guarded automatic Cleanup through
merge/status, using PR identity and GitHub result rather than original-commit ancestry.
Failed/unknown merges retain state. Close retains the Worktree and remote branch; after
Cleanup a PR number/URL may be supplied to `pr-close --pr`.

Explicit `cleanup --task-id` discards the owned local Worktree, registration, branch and
management state regardless of merge, PR or Task status and dirty/uncommitted/ignored files.
Ownership, symlink and competing-operation locks remain mandatory. A missing checkout with unprovable registration stops removal. Partial removal retains the lifecycle record and reports remaining resources. Deploy evidence outside the Worktree is retained. Automatic post-merge
cleanup retains its cleanliness and ownership checks. Cleanup never
changes PRs, remote branches, other Tasks, shared Python or AWS. `branch-delete --branch` takes one explicitly named `codex/worktree/*` ref without Task state and relies on Git to protect branches in use.

Deploy rejects Worktree PR mode. See [Worktree PR publication](../../.agents/skills/worktree/SKILL.md#explicit-pr-publication).

## Task boundary

- [Service source authority](model-templates.md) applies to every Task type. Declare
  exact properties entrance/parts and generated Markdown/JSON paths before writing.
  Include changed environment/target/services and actually changed generated Consumer
  outputs in Validation scope. Read-only reference dependencies do not require whole-service
  quality validation or write authority. Read-only producer discovery never expands Allowed paths, Deployment
  scope or AWS permission. Validate final identities and references; only dedicated operations require preservation outside their declarations.
  Infrastructure observation writers patch only permitted observed Row values in the same
  properties. Destroy cannot change desired/display/reference design. Infrastructure
  update keeps Human intended-design inputs immutable; retain generated-view equality
  and unambiguous deployment-target handoff checks.

- `design`: Edit explicit environment/service properties candidates and generate
  docs/designs through the shared guarded APIs, then finish after classified validation.
  IMPORT acquisition and acquired add/refresh/bind/replace remain exclusive to /import. /aws-pull may use read-only CREATE acquisition before Model-only saves, with direct confirmed identifier writes and separately approved settings writes. Explicit ordinary IMPORT corrections use the guarded Model edit API.
  Do not proceed to IaC, AWS mutation or scenarios.
- `infrastructure`: Read the approved design, perform only explicitly authorized IaC,
  checks and deploy/apply. CloudFormation Deploy synchronizes current permitted observations/generated views regardless of attempt success; other phases retain their success rules. Independent destroy changes only explicit designed Stacks, post-success
  observations, corresponding generated Markdown/JSON and its Task. IaC, desired/display/
  reference design, scenarios and results must not change. Explicit /destroy scope
  authorizes that action without a second confirmation. Infrastructure update treats
  Human intended design as immutable input.

- `scenario-test`: Create/update only `tests/scenarios/**` and `tests/results/<scenario-id>/<environment>/<target-directory>/`. After test failure, do not proceed to design changes, IaC repair, redeploy, or remediation task creation/execution.
- `initialization`, `governance`, `catalog-maintenance`, `migration`: Execute only the active prompt's Allowed paths and explicit scope; do not proceed to another task.
- Do not automatically create or execute a scenario-test task even when infrastructure behavior changes.
- Only scenario-test tasks may change `tests/scenarios/**` and scenario results under `tests/results/**`.
- An explicitly requested audit-log archive uses a `migration` Task. Declare each audit log and its exact environment/target/service Validation scope. The corresponding standalone audit test must exist. This exception saves existing real audit evidence; it never authorizes AWS execution during generation or validation, mock logs, or scenario records.
- `/model-test` generation is an offline migration (framework implementation: governance), writing only `tests/<environment>/<target-directory>/<service>.py`. Human manual execution of these standalone read-only audits writes a log under `tests/results/<environment>/<target-directory>/<service>.log`, replacing the previous log for that service; these are audit evidence, not scenario records. Environment directory names in results are reserved for audits. Generation and automated validation never execute AWS or save mock logs in the repository.
- Do not save non-scenario task validation/deployment results under `tests/results/**`. As a rule, verification output belongs only in the completion report.
- Place only independent contracts in `tasks/`; do not save task history or evidence. Task status is `running`, `suspend`, or `completed`. The current stop reason may be recorded in a suspended contract. Change only this contract to completed after the required final validation succeeds under [Validation policy](loop-engineering.md#validation-policy). Retain suspended contracts for resume; retain completed contracts only while their uncommitted diffs remain, and delete them when the diff disappears.
- Track earlier scenario evidence versions in Git history; do not add directories per execution or timestamp.

## Model-only IMPORT operation contract

Read [Model-only IMPORT operation contract](task-contract-model.md#model-only-import-operation-contract).

## Standalone Model reference retarget

Read [Standalone Model reference retarget](task-contract-model.md#standalone-model-reference-retarget).

## Value-preserving Model refactor

Read [Value-preserving Model refactor](task-contract-model.md#value-preserving-model-refactor).

## Deploy contract permissions

CloudFormation Deploy leaves authoritative templates, parameters and artifact sources fixed. The current Task can authorize guarded AWS recovery through `Runtime recovery`. Deploy write authority covers the permitted observations, generated views and its Task contract. IaC corrections use a separate authorized Implement Task.

## Acceptance contract

The active task's `## Required changes` must have unique Requirement IDs, with one or more checks mapped to each same ID in `## Acceptance checks`.

```md
- [R1] 実施内容
- [R1] `changed:path/to/file`
```

Only `changed:`, `exists:`, `absent:`, and validator-registered `check:` are permitted Acceptance checks. Reject arbitrary commands, unregistered checks, checks without a corresponding Requirement ID, and Requirement IDs without checks.

When generation and final Validation run separately, use `exists:` or `absent:`
for required View paths. Declare `check:framework.generated-service-model` only
when the selected invocation performs integrated generation or explicit View
synchronization validation. Acceptance consumes that invocation's result in Change
Validation. A required check without a completed result fails.
The `framework.policy-tables` check retains policy document quality validation
in a read-only Change Validation run.

## Self recovery

Read [Self recovery](task-contract-recovery.md#self-recovery).

## Retry and stop

- Automatic correction for the same active task, task type, and logical failure class is limited to 3 iterations.
- Stop if the same error occurs twice consecutively without material progress.
- Do not fix missing human input by inventing values.
- Stop on unresolved out-of-scope file changes. An LLM-owned operation error may be repaired first under Self recovery; preserve other changes, verify scope while suspended, and do not resume or proceed while a scope violation remains.
- Treat unapproved delete/replacement as waiting for human confirmation with an explanation, not as failure or automatic retry. If not approved, stop without executing deploy/apply.
- Stop if `framework/materials/aws/` differs from the baseline.
- Do not suppress failing checks to obtain a pass.

Human review that uniformly stops every deployment after validate/plan is not required. Plan-specific human confirmation for unapproved delete/replacement and Codex sandbox/OS permission control are separate mechanisms; operations requiring permission follow platform control regardless of repository rules.

## Task Acceptance exclusions

Read [Task Acceptance exclusions](task-contract-recovery.md#task-acceptance-exclusions).

## Managed Framework example

For managed Framework governance extract the Markdown block below into a fresh external file. Do not reconstruct the lists by hand.
From the Worktree root on macOS/Linux run this command, then edit only the placeholders in the printed file before registration.

```sh
contract_dir=$(mktemp -d) || exit 1
contract="$contract_dir/contract.md"
awk '/^## Managed Framework example$/ {section=1} section && /^```md$/ {copying=1; next} copying && /^```$/ {exit} copying {print}' framework/rules/task-contract.md > "$contract"
printf '%s\n' "$contract"
```

On Windows copy the same Markdown block literally without fences using a single-quoted PowerShell here-string.
Replace placeholders in place. Preserve headings, bullets, backticks, `governance`, `running` and `framework` exactly.

1. Replace both `tasks/<task-id>.md` entries with the returned `task_file`. Keep the surrounding backticks on every path in both lists. Keep the contract out of Acceptance checks.
2. Replace every `<changed-file>` with the same exact repository-relative path. For additional files duplicate the path entry in both lists and add corresponding checks.
3. Fill the goal and requested change. For additional requirements pair each new ID with its own checks.

Register this source once. Exit 0 completes registration. For other Task types use the child contract.

```md
## Task contract

- Task type: `governance`
- Task status: `running`

## Goal

<requested outcome>

## Validation scope

- `framework`

## Allowed paths

- `tasks/<task-id>.md`
- `<changed-file>`

## Modified files

- `tasks/<task-id>.md`
- `<changed-file>`

## Required changes

- [R1] <requested change>

## Acceptance checks

- [R1] `changed:<changed-file>`
```
