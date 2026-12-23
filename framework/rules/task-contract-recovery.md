# Task recovery and acceptance exceptions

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
