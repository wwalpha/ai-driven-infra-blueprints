# Task Contract Rules
Model correction does not require the old Model to be valid or unchanged. IMPORT Resources may be acquired repeatedly and updated or corrected. Safety is determined by Task change authority, necessary Human consent and the final Model integrity. IMPORT acquisition/registration remains exclusive to `/import`; `/aws-pull` additionally permits read-only comparison of existing CREATE Resources before its approved Model-only Task; ordinary `/update` may correct only the Resources and fields explicitly requested by the Human, without AWS acquisition authority. Dedicated merge/delete/retarget and value-preserving operations retain their own raw-value preservation checks.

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

Select from the Human's request before loading a prompt. IaC-only work loads implement without reading `05_update.md`. Model design changes cannot be performed by implement. Retain update branches and AWS authorization boundaries.

| Request | Skill |
| --- | --- |
| Implement IaC from approved Model | implement |
| Correct IaC without changing Model, including Model/IaC mismatches on the IaC side | implement |
| Change Model design values | applicable update branch |
| Regenerate Markdown/JSON after a Framework display change with unchanged Models | service-scoped `migration` with exact generated outputs in Modified files and Allowed paths |
| Reflect an explicitly requested Model change into IaC and AWS | update infrastructure branch |
| Deploy only | deploy |
| Approved IaC correction after Deploy failure | implement as an independent Task |

## Task registration

- Types: `initialization`, `design`, `infrastructure`, `scenario-test`, `governance`, `catalog-maintenance`, `migration`. The active prompt is the change contract, not permanent design authority.
- For managed Worktree Tasks, use the generated Task ID and returned `tasks/<task-id>.md`. Register the Task contract as the first repository change with the requested type/target/Goal. Preserve other contracts and uncommitted changes; clean without a contract is idle.
- Status: `running`/`suspend`/`completed`. `## Modified files` lists exact paths within Allowed paths for this contract, new files, generated outputs, parts and deletions. No globs, directories or other Task contracts.
- When the child specifies registration use only that procedure. Otherwise register with `task_contract.py --task-file tasks/<task-name>.md --source <external-contract-file>`. Select per process with `BLUEPRINT_TASK_FILE` or `--task-file`; selection is mandatory with multiple running Tasks. Before changing a necessary new path, update Modified files/Allowed paths and refresh with the same selector.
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
- For standalone Tasks outside the loop, suspend unresolved stopping errors with `task_contract.py --task-file tasks/<task-name>.md --suspend-reason '<concrete problem>'`. Preserve other contracts/changes; do not repair unrelated failures. Safely resolved operation errors may continue under [Self recovery](#self-recovery).
- While suspended, do not run generation, deploy or loops. `task_contract.py --task-file tasks/<task-name>.md --resume` performs read-only Scope preflight; success sets running/clears the reason, failure retains status/reason. Autonomous resume requires [Self recovery](#self-recovery); other Human approval boundaries remain. It also refreshes a running Task.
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
| Operation/check failure, retry or resume | [Self recovery](#self-recovery) and [Retry and stop](#retry-and-stop) |

## Issues report publication

Retain Scope checks, atomic publication/rollback and read-only Human confirmations.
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

The parent uses Task type design, Workflow update, Model operation import-merge or
model-delete, running status during editing, and forbidden AWS API execution/deploy/apply.
Only the canonical operation names import-merge, model-delete, and import-retarget are accepted; unsupported names are rejected.
Deletion permits explicit CREATE, implicit CREATE, and IMPORT Resources; it does not
authorize AWS deletion, deploy, apply, or IaC changes. Merge sources remain IMPORT.
Within merge/delete, transfer/retarget/delete are internal leaves, not new Task types.
Standalone import-retarget follows its separate contract below.
Declare exact sources, generated views, permission paths, requirements and Validation scope.
Do not switch contracts between leaves. The parent alone controls status/completion.

For merge, use nonempty `## Model merge pairs` with JSON object lines containing exactly
source/destination complete environment/target/service/fixed-ID addresses. Sources and
destinations must be unique, disjoint and in one service scope; cycles/chains are rejected.
Optional `## Model reference changes` records contain consumer/field/source/destination,
plus property for value/document, and pointer only for document. parentReference has neither.
The consumer remains in the same environment/target, including explicit other services.
References must match a pair or D→D for a registered destination's derived reevaluation.
Use complete formal numbered Properties and non-root RFC 6901 scalar-leaf pointers.
Unknown/missing/duplicate keys, duplicate sections/positions, empty/malformed declarations,
NaN/Infinity and unconsumed section lines fail closed. Existence, typed
ownership and operation-position overlap are checked against raw before inputs at final
validation. Reference-target mismatch, semantic ambiguity and unused reference declarations
are warnings under [Reference diagnostics](model-information.md#reference-diagnostics). Ordinary Goal prose remains unrestricted.

Declare `## Model delete sources` with one exact address bullet per source. All sources
remain in the same environment/target; multiple services are permitted. No destination
resource or merge pairs are allowed. For example:

```md
## Model delete sources
- `stg/cde/vpc/001`
- `stg/cde/vpc/002`
- `stg/cde/cloudtrail/001`
```

For deletion, optional Model reference changes use the existing record syntax: source
must be a deleted producer, destination a retained same-target producer, and consumer a
retained same-target resource. Optional `Model refactor: value-preserving` plus existing
Model dependency detach records may coexist only with model-delete. Each detach must
name a deleted producer and a retained consumer. Register the exact relevant fields;
unrelated properties/resources, identities and observations remain immutable.
The normalized delete_sources, source_scopes and scopes are shared by authorization
and final checks; the normalized operation carries all delete_sources.
The LLM selects all registered deletions by default or an explicit subset in the
same environment and target. One parent owns one Worktree. A batch may span multiple
authorized services and publishes their raw sources in one transaction. References
owned by Resources in the batch disappear with those owners. Related changes to
retained consumers require the existing reference change or detach declarations.
After all batches succeed, the parent generates required views once and invokes
finalize for the existing final-candidate validation and one merge/cleanup.
Final resources per service must equal original resources minus declared deletions.
Every shared-template consumer is checked for preservation; raw repair Definitions may
be added/rebound only for registered consumers, retaining their fixed Resource/Row maps.
Reference-only diagnostics remain warnings; unrelated changes and malformed Models fail.
Incomplete source removals reject finalize before private commit preparation. A failed
batch rolls back all of its writes and retains earlier successful batches. Failed final validation
retains the parent and candidate without merge. Explicit same-parent resume/repair and
revalidation is allowed for deletion; preserve the prior candidate commit rather than
amending/discarding it. Failed-validation approval cannot bypass deletion final checks.
`task_contract_core.model_operation` returns an immutable `ModelOperation` or
`None` when no operation is declared. Its pairs and references contain immutable
`MergePair` and `ReferenceChange` values, respectively.

Python consumers import contract parsing, shared data types, and the `start` and
`suspend` transitions from `task_contract_core`, and validation-backed Task transitions
such as `refresh`, `resume`, and `complete` from `task_contract_runtime`;
`task_contract.py` remains the Task transition CLI. Validation consumers import
from `validation.runner` or `validation.loop` rather than their CLI wrappers.
Import acquisition operations belong to `model.importing.evidence`,
resource configuration to `model.configuration.resource_configuration`, and
source write authority to `model.adapters.task.source_write_context`.

Managed worktree intermediate saves enforce running Task/worktree ownership, revision,
raw registered paths, scope, syntax and input bytes/file sets without requiring expansion
or complete transfer/deletion. Each batch uses one fresh, one-use context.
Final validation, independent completion and integration still prove the entire operation
against versioned before. Rebase integration uses latest base→candidate, not creation start.
A normal Model-only `/update` declares exactly ``- Task type: `design` ``,
``- Workflow: `update` ``, ``- AWS API execution: `forbidden` ``, and
``- deploy/apply: `forbidden` `` (including case and backticks), once each.
If an existing Task has an invalid declaration, correct its contract in the same
worktree, refresh and validate it, then retry finalize while keeping it running.
The normal Model-only finalize accepts running/completed tasks, validates after private
commit/rebase, then completes only running tasks and merges the exact validated HEAD.
For ordinary design/update, assess the effective committed and uncommitted Task diff
against Modified files and Allowed paths; an older lifecycle tip or commit alone does
not block a linear candidate. Refresh candidate metadata after checking current history
and scope. Latest-base synchronization retains its conflict and replay verification;
final validation and the exact candidate/base checks still precede integration.
No persistent PASS receipt, public skip flag, automatic repair or workflow rollback exists.

## Standalone Model reference retarget

Explicit Human `/update` authorization may use a running design Task with
`Model operation: import-retarget`, forbidden AWS API execution and deploy/apply.
This independent operation has no merge pairs,
setting transfer, deletion, producer reevaluation or Subnet association changes.
Keep every producer/consumer service in Validation scope. Retain naming checks,
exact Modified files/Allowed paths and managed-worktree ownership.
It grants no permission to acquire/refresh/replace IMPORT values or to change IaC/AWS.
Do not disguise a retarget as a merge or combine it with value-preserving refactoring.

```markdown
## Task contract
- Task type: `design`
- Task status: `running`
- Workflow: `update`
- Model operation: `import-retarget`
- AWS API execution: `forbidden`
- deploy/apply: `forbidden`

## Model reference changes
- {"consumer":"stg/cde/vpc-endpoint/001","field":"value","property":"EC2.VPCEndpoint.RouteTableIds[1]","source":"stg/cde/vpc/009","destination":"stg/cde/vpc/022"}
- {"consumer":"stg/cde/vpc-endpoint/001","field":"value","property":"EC2.VPCEndpoint.RouteTableIds[2]","source":"stg/cde/vpc/010","destination":"stg/cde/vpc/023"}
```

Addresses include environment/target/service/fixed Resource ID; use numbered formal
Properties from `operation_rows` for repeated rows, never a bare ambiguous array name.
`field` is `value` or `document`. Document references require a non-root RFC 6901 scalar
leaf `pointer`; JSON array/object value containers may also supply `pointer` (zero-based
JSON array indexes). Complete scalar references only: no partial strings, containers,
wildcards, structural parentReference or rendered-literal substitutions. Unknown/missing
keys, duplicate/overlapping operation positions and invalid operation Resources/Properties
stop. Before-producer mismatch, reference type mismatch and unused semantic declarations
are warnings. Declared operation producers must be distinct existing IMPORT Resources
in the consumer's environment/target. Producers may
not also be edited consumers. CREATE consumers retain ordinary design validation.

Save all declared changes through a fresh one-use
`model.adapters.task.source_write_context` and model.prepare_edit/model.publish_edit.
Source and view publication are separate. Before retarget publication compare the
versioned full authority and candidate using fixed producers and saved occurrences.
Equal names, physical IDs or renderings never establish identity. Preserve undeclared
values/types/structure, fixed Resource/Row IDs, observations, JSON siblings/array order,
reference kind/format/Property/label policy and literal string affixes. Preserve refids,
part names/order/layout, file sets and project bytes. Only the declared occurrence may
change; context and other producers in the same leaf remain unchanged. No new expression
language, unbound selector or generic force/skip path is permitted.

Retain Task revision/ownership, complete input snapshot and file sets, publication lock,
final input comparison before save and per-write journal rollback. Any success/no-op/failure
consumes the context. Keep concurrent edits on conflict; do not retry automatically.
Generate required Markdown/JSON separately with existing generation APIs; direct edits of
generated views are forbidden. Generation does not prove operation completion.

Finalize the running parent using the existing Model-only composition: private commit,
rebase onto latest local base, one classified read-only final candidate validation of
base→candidate, completion and ff-only merge of that exact HEAD, then cleanup. The final
meaning check verifies authorized non-reference preservation and reports reference
mismatches/unused declarations as warnings; it requires
neither setting transfer nor source deletion. Independent complete also verifies meaning.
No failure-approval bypass, automatic regeneration, validation retry, repair or PASS receipt.
A failed candidate remains retained without merge. IT is governed by the active Human
scope; this operation does not introduce an IT completion requirement.

## Value-preserving Model refactor

An explicit dependency detach is a separate ordinary design Task, not a new Model
operation and never combined with import-merge/import-retarget. Deletion-related detach
may instead be registered in the same model-delete parent as specified above. Declare:

```markdown
## Task contract
- Task type: `design`
- Task status: `running`
- Workflow: `update`
- Model refactor: `value-preserving`
- AWS API execution: `forbidden`
- deploy/apply: `forbidden`

## Model dependency detach
- {"consumer":"stg/cde/service-b/002","producer":"stg/cde/service-a/001","key":"desired.row.002-001.value"}
```

Use exact fixed Resource addresses and expanded Model keys returned by the read-only
reference API. Optional `pointer` selects one JSON document scalar leaf (RFC 6901);
without it, the declaration covers that producer's usages at the entire key. Require
nonempty, unique, nonoverlapping declarations; reject unknown keys, malformed sections,
invalid JSON, mixed operations and unconsumed lines. All named Resources must exist.
Report missing-before, remaining-after and undeclared reference differences as warnings;
none makes the original Model operation incomplete. Non-reference changes remain prohibited.

Keep ordinary Modified files, Allowed paths, service Validation scope and naming. Include directly changed consumers and their required reference impact scope.
The guard compares all effective Resource/Property values and types, fixed Resource/Row
composition, resourceMode/type, anchors/Logical IDs, structural metadata,
observations and unchanged consumers across those targets/environments. CREATE
reference changes and structural metadata detach are not authorized by value equality.
Unresolved references report their cause as warnings. This declaration grants no AWS permission.

Save complete properties candidates through ordinary design
model.adapters.task.edit_write_context and the public prepare_edit/publish_edit API.
The shared IMPORT guard verifies before publication; failed comparisons never rewrite
inputs automatically. Related deletion repairs use their limited source context.
Generate views with existing
generation APIs. Keep the Task running and call worktree finalize, which reuses the
Model-only candidate composition: private commit, latest-base rebase, one read-only
final loop on base→candidate, completion and ff-only merge of that exact HEAD, cleanup.
No separate pre-finalize completion/final loop, PASS receipt or new integration engine.
Failure retains the candidate without merge; a failure-approval flag cannot bypass this
refactor's final verification. Ordinary design Tasks without this declaration retain
all existing behavior. Dependency repair/refactor completion is not a prerequisite for
a separately authorized deletion. A deletion Task may change retained Resources only
at the positions registered by its related reference and detach declarations.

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

When an operation error is the LLM's own and can be safely resolved within the
current Task authority, identify the operation and inspect the Git diff, index and
Task baseline before correcting it. Restore only the LLM's own erroneous changes,
including unnecessary files; never discard Human or other Task changes. Correct this
Task's contract omissions or mistakes. Before editing a necessary file, establish that
it is justified by the current Goal and authority, then register its exact path in
Modified files and Allowed paths. Do not expand authority merely to make a check pass.
Validate the contract and actual change scope after repair. If resolved, continue the
same Task with its existing validation and Acceptance checks.

A standalone task/local loop still suspends on failure. Worktree Skill-managed Task loops preserve the current Task status and stop on failure. For an already suspended standalone Task, inspect the recorded
reason and current state. Restore the erroneous changes and register each necessary
file in Modified files and Allowed paths only when justified by the unchanged Task Goal.
Run `task_contract.py --task-file tasks/<task-name>.md --check-resume-scope` for a
read-only contract and Git Scope preflight while still suspended. It uses the normal
Task baseline and scope exceptions, including staged, unstaged and untracked changes;
it does not perform overall quality validation or AWS operations. Ordinary Validator,
generation, deploy and loops remain forbidden while suspended. Only when the preflight
passes, all stopping causes were the LLM's own safely repairable operation errors and
are resolved, and no other blocking condition remains, the LLM may use the existing
`--resume` without Human instruction. Resume repeats the preflight and leaves the
existing status and Suspension reason unchanged if it fails. After resume rerun the
failed checks before completion, then perform the required final validation and
Acceptance checks. Keep the same Task type, Goal and target and do not bypass Retry
limits. A Human approval requirement, AWS or other safety boundary, unresolved check,
unknown ownership or original content, conflict with another Task or Human change, or
work beyond the current authority prevents autonomous resumption. Do not infer approval
from recovery or from a valid contract. No recovery history or approval ledger is recorded.

For a fixed managed CloudFormation Deploy, use
`task_contract.py --task-file tasks/<task-name>.md --correct-deploy-contract <external-candidate.md>`
while suspended to add proven missing owner services to Validation scope and omitted
exact Modified files/Allowed paths. Preserve existing Validation entries. First compare the original
Human request and the actual fixed contract text; the LLM must establish that each added
file was necessary to the original requested observation/generation, not new work. The CLI
checks exact additions against fixed Execution scope, saved execution inputs, existing
service Models and generated artifacts. Same-target non-owner consumers additionally
require retained typed reference evidence and explicit Human consent, recorded with
`--approve-deferred-consumer <environment/target-directory/service>` on this operation.
Other Target consumers cannot be added. Consumer authority permits only proven reference
Rows and necessary Views, never arbitrary observations or Desired changes.
It preserves all other contract content, including type/phase, Goal, environment/Account,
Stack/Resource Execution scope, Requirements/Acceptance, AWS permissions and delete/replacement consent. It does
not approve a request or infer Human consent from matching hashes. Other declaration edits
are outside this narrow correction path.

The fixed text is retained as `deployContract` in the existing managed lifecycle at bind.
Its presence and matching Task digest are mandatory; missing/inconsistent evidence stops.
Never restore it from Git history or substitute the current Task text. The candidate is outside the repository and must
retain the current suspended status/reason. A live contract already containing only those
same additions is also accepted. See [Deploy correction conditions](cloudformation.md#deploy-contract-correction)
for progress, locks and interruption handling. Success keeps the Task suspended, retains
execution evidence and verified pending save candidates, and requires Snapshot validation
again. Missing fixed Resource evidence, unknown manifests, active requests
and unresolved Git/failure evidence stop without erasing progress. Then use the ordinary
`--check-resume-scope` and, only under Self recovery above, `--resume`; rerun failed checks,
final validation and Acceptance. Correction never runs AWS, clears progress or completes a Task.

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

Investigate every FAIL against Goal, Required changes, Allowed paths, concrete Model
differences, the baseline, producer/consumer references and regression risk. Classify
required corrections, new failures and broken reference contracts as repair-required:
fix and revalidate to PASS. When unrelated pre-existing Model failure is evidenced,
the LLM may propose an out-of-task candidate. Unproven relevance remains blocking.
File paths and fixed scopes alone never establish the LLM judgment.

Present each candidate to the Human with diagnostic ID, Model, Check ID, concrete
reason, LLM rationale, before/after and producer/consumer evidence, impact and choices:
approve exclusion for this Task only, include in repair scope, or hold. Do not interpret
“continue” or “implement” as approval. Partial approval leaves every other FAIL blocking.

Use the existing Task contract and transition CLI; do not create a parallel approval
store. `validation.acceptance.unchanged_model_evidence(task, failure)` checks baseline
source/context and reference dependencies, while `candidate(task, dependencies)` binds
exact Task text, candidate bytes, baseline and dependencies. These eligibility guards
are conservative: changed Models, affected contracts, changed dependencies, Framework
regressions, processing failures and incomplete mandatory checks cannot be excluded.
They never replace the LLM investigation or Human decision.

After explicit Human decision, prepare an external JSON list and execute
`task_contract.py --task-file tasks/<id>.md --approve-out-of-task-failures <external.json>`.
Each record contains task, diagnostic_id, reason, check_id, source_path, scope,
dependencies and candidate; assessment contains task_relevance, before_after,
producer_consumer, regression, why_outside_task and risk with concrete evidence.
human_approval contains decision=exclude_this_task_only, the exact diagnostic_id and
reason, and the Human statement naming that diagnostic ID. Generic permission is
insufficient. The CLI saves the current decisions under `## Out-of-task FAIL approvals`;
this is live acceptance authority, not Task history. It preserves other decisions and
suspension; approval itself neither resumes nor completes a Task.

At completion and before/after rebase, compare current raw failures, Task identity,
reasons, candidate differences and dependency evidence with each approval. Changed
cause, target, scope, diff or dependencies requires renewed LLM evaluation and Human
approval. Approval applies only to this Task and only to Acceptance; never rewrite
Model, generated Views, Issues or diagnostic FAILs as PASS or warning. Necessary
Change Validation, affected references, Git/scope/permission/publication and destructive
change safeguards remain mandatory. A Task can have Acceptance PASS while raw
Validation remains FAIL; reports must state both and list accepted and unapproved FAILs.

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
