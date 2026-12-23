# AGENTS.md

**First reads for Model and IaC requests, including dry runs.** Read this file and [Workflow selection](framework/rules/task-contract.md#workflow-selection) before project discovery. The first shell batch may include timing and checkout checks. Do not include directory listings, file searches, Model or template reads in that batch.

Use the requested repository as the working directory for every call. Read Workflow selection once with this portable command, skipping separate heading scans.

```sh
awk '/^## Workflow selection$/ {show=1} show && /^## / && $0 != "## Workflow selection" {exit} show' framework/rules/task-contract.md
```

1. Open the selected Skill directly at `.agents/skills/<skill>/SKILL.md` and follow its prompt reads before data access. For a known choice, read the Skill and its required prompt sections together in that order.
2. Execute the prompt's targeted lookup first. Batch independent target queries. Scope additional reads to the missing evidence. Do not repeat a lookup via raw files or scan the repository for confirmation.
3. A read-only answer reports the actual evidence and any gaps. Do not start a change Task or claim formal completion. Preserve required checks for the requested phase.

Model correction does not require the old Model to be valid or unchanged. IMPORT Resources may be acquired repeatedly and updated or corrected. Safety is determined by Task change authority, necessary Human consent and the final Model integrity. IMPORT acquisition/registration remains exclusive to `/import`; `/aws-pull` additionally permits read-only comparison of existing CREATE Resources before its approved Model-only Task; ordinary `/update` may correct only the Resources and fields explicitly requested by the Human, without AWS acquisition authority. Dedicated merge/delete/retarget and value-preserving operations retain their own raw-value preservation checks.


Operate this repository in Codex with the repository root as the working directory.

## Always applicable rules

- Execute only the active prompt scope; do not automatically proceed to the next phase or another task. Do not infer unconfirmed resources, parameters, or mappings.
- During generation, validation and publication, do not concurrently edit inputs, Task contracts or outputs in the same worktree. Concurrent read-only review is allowed; use a separate worktree for parallel edits. Retain the publication lock and stop all saves if the final input comparison detects changes.
- Register this contract before repository changes. Preserve other tasks' contracts and uncommitted changes.
- Perform AWS mutation and deploy/apply only within the permission scope explicitly stated by the infrastructure contract. Limit design AWS APIs to read-only retrieval of explicitly specified existing resources.
- `framework/materials/aws/` is an immutable catalog that ordinary tasks do not change. `docs/system-overview.md` is a background reference; do not uniformly treat `UNSET` as a blocker.
- Follow [service Model sources](framework/rules/model-templates.md): environment-specific properties v2 are authoritative. Validate the corrected Resource/Row/Stack identity, placementName and references; ordinary corrections do not require old identity or layout invariance. Dedicated operations and observation writers preserve fields outside their authority. Runtime values are derived projections; never save them as authority. Generate Markdown/JSON through the shared guarded APIs. Do not persist reference-derived generated ARNs as concrete values in Model authority or `observed.*`; generated Views may persist ARNs resolved from formal Model references. Retain permitted Human-specified/acquired ARN inputs, hidden-property/identifier display rules, and secret protection; never guess unresolved ARNs.
- Apply [Test and Validation Design Policy](framework/rules/python-code-design.md#test-and-validation-design-policy) when adding or changing Python code, tests, or validators.
- Follow [Validation policy](framework/rules/loop-engineering.md#validation-policy) for development checks and classified final validation; mark completed only after the required checks succeed.
- Apply [Debug read reporting](framework/rules/debug-read-reporting.md) from task start only for tasks whose Human active task instruction explicitly specifies `debug` as the execution mode. For ordinary tasks, do not perform this rule's additional reads, tracking, report generation, or saving; do not save the mode or carry it into the next task.

### Framework Investigation Policy

- Do not investigate Framework internal source code without an explicit Human instruction. Explicitly requested investigation and modification remain permitted within the Task scope.
- In normal execution, use the published Skills, CLIs and APIs.
- When an error occurs, report the issue to the Human; do not automatically start an internal investigation. Follow the existing recovery procedures within their authorized scope.

## Worktree

For every Worktree operation, **read and follow this repository's [Worktree Skill](.agents/skills/worktree/SKILL.md)**.
This includes Codex's **New worktree** option. Use any checkout supplied by Codex as the starting location.

When the selected workflow requires a repository-managed Worktree, follow these steps before registering the Task contract or editing:

1. Reuse a checkout only if its Task ID, task branch, and repository lifecycle record all match the current Task.
   Apply this check to Codex-created checkouts too.
2. If the Task has no registered Worktree, run the Skill's [Create step](.agents/skills/worktree/SKILL.md#create-and-execute)
   from the current repository root, even if Codex already created a worktree for this chat.
3. Confirm that the Skill's Create or Setup result reports `status: ok` and `python_setup.status: ready`.
   Run subsequent Task commands in the reported `worktree` and select the contract using the reported `task_id`.

## Task transition

Select the Skill using [Workflow selection](framework/rules/task-contract.md#workflow-selection) before reading its prompt.

Follow [Selection and publication](framework/rules/task-contract.md#selection-and-publication) for same-worktree editing and generation/validation.

For changes, read [Task transition](framework/rules/task-contract.md#task-transition), including its required common and conditional reads, and register `tasks/<task-name>.md` under [Task registration](framework/rules/task-contract.md#task-registration). Read-only investigation and chat-only consultation require no contract.

## How to read required rules

The following guides you to authoritative sources; it is not a list of files to read in full. Read only the mandatory sections specified by the skill/workflow Read section and conditional sections applicable to the phase/resource. Read a specified section from its heading to immediately before the next heading of the same or higher level (including child sections). If only a file is specified, read it in full. Do not omit specific rules, exceptions, or necessary references; stop if anything is missing or a reference is unclear. Do not reduce mandatory checks or Validation scope because you have not read the body.

- [task-contract](framework/rules/task-contract.md): Contracts for repository changes, Task boundary, Acceptance contract
- [project-configuration](framework/rules/project-configuration.md): target directory, topology, profile, and account determination/validation
- [model-information](framework/rules/model-information.md): Authoritative model, format, generation
- [detailed-design](framework/rules/detailed-design.md): Target resource design/display
- [observed-values](framework/rules/observed-values.md): Current identifier retrieval, saving, propagation
- [cloudformation](framework/rules/cloudformation.md)/[terraform](framework/rules/terraform.md): Procedures specific to the selected engine
- [scenario-testing](framework/rules/scenario-testing.md): Scenario-specific procedures
- [loop-engineering](framework/rules/loop-engineering.md): Validation scope, checks, regression, completion conditions
- [python-code-design](framework/rules/python-code-design.md): Read when newly implementing Python code, substantially changing an existing Python function, or refactoring Python code.
