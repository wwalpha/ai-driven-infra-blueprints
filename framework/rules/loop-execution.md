# Scoped validation and loop execution

## Change Validation and Full Model Validation

For Model updates use **Change Validation only**. Use Full Validation for Issue Scan or independent explicit full validation, not the update stop decision. Validate changed Resources, Properties and Links and their affected reference contracts; unrelated existing errors do not block the update. Distinguish read dependencies, validation targets, generation targets and Task write authority.

Change Validation compares changed service snapshots by logicalId and formal
Property/occurrence to determine affected references and Views. Old Model validity is
not a save prerequisite; unreadable old authorities retain raw comparison fields. A
missing before snapshot for an existing Model is an error, not a Full-validation fallback.
Issue Scan uses independent Full validation of every current Resource, Property and Link
in scope without Task/Git differences or prior PASS results. Both retain naming, schema,
required-property, policy and reference checks.

Task/local loops and Task completion use Change Validation. After separately run
generation succeeds, the final read-only Validation checks the Task Contract,
Allowed paths and Modified files, changed Models and Resource/Reference contracts,
Acceptance, and applicable IaC rules. It does not regenerate or byte-compare Views.
Read-only explicit `full`
loops retain scoped Full Model checks and all UT regression. An independent validator
can select `--model-validation full`; `--all` retains its explicit repository scope.
Full Model validation with `--write` is rejected. Final candidates always use Change
Validation, including when their caller requests regression.

Reference discovery uses current index entries or structural discovery without Full
quality validation or persistent index writes. Incomplete reference metadata retains its source, reason and identifiable target/attribute;
stop only when its relationship to a changed producer cannot be ruled out. Unrelated
existing reference quality errors do not block saves. Deploy retains its
sealed-index and Snapshot checks; missing metadata needs no manual update preparation.
Producer reads validate
only the required attributes/context. Read-only producers need no additional write rights
or quality scope. Consumers join generation only when their reference inputs change;
actual changed output paths still require Modified files, Allowed paths and publication
scope. Generation projects the Model without revalidating Model/View quality or requiring
resolved physical values. Unresolved references retain their existing declarations;
Task/path/JSON ownership, Snapshot and publication integrity remain mandatory.
Model save and partial View synchronization have separate
results; incomplete generation does not complete a Task. Snapshot, publication-lock,
input-comparison, atomic-save/rollback and Import/Deploy authority boundaries remain.

## Local loop execution

For standalone ordinary Model edits use one command:

```console
python -X utf8 framework/scripts/blueprint-loop.py --mode task --write --task-file tasks/<task-name>.md
```

For ordinary managed Model-only /update, use `sync-model.py --write` to validate Model
and Reference inputs, generate and validate the required Change Impact and Task-scope
Views, and publish them. Confirm successful publication, review the diff and run related checks, then invoke
worktree `finalize` on the running Task. Finalize runs the final candidate Change
Validation and completes the Task; do not run the write loop or a separate final
validation/`--complete` first. Use `--scope <environment/target/service>` (repeatable),
or `--environment` plus `--alias` or `--aws-account-id` and repeatable `--service`.
Dedicated Model operations retain their generation APIs; standalone and infrastructure
flows retain their own validation paths.

For View-only `migration`, declare the exact generated Markdown/JSON paths in
Modified files and Allowed paths, with their service addresses in Validation scope.
The task loop includes those services in generation with `--write` and in saved
View equality validation without it, including when the Model change plan is empty.
Use the existing Models as read-only inputs.

Explicit `--write` passes generation to the leading validator. Under the publication lock,
compare consumed inputs, file sets and selected contract before any save; changed inputs or
common integrity failures stop all saves. Save only changed projected bytes. Unresolved
Issues and pending references do not block ordinary View projection; Deploy retains strict
readiness checks. Preserve successful services' outputs alongside failed services' artifacts;
report technical generation failures. Model/IaC checks remain required. Output-dependent
Acceptance checks use the final changed paths, and content Acceptance runs independently
after publication without rolling back Views for quality findings. Unknown check IDs or
undefined stages fail before saving. I/O failure rolls back only the affected service;
a retained recovery journal stops publication. Generation does not perform post-save quality
readback or regeneration.

`--staged --write` and framework-only `--write` are rejected before Model discovery.
`--mode full` does not expand generation scope. On a nonzero integrated validator exit,
start no subsequent UT or Git checks; retain diagnostics and follow the Task failure rules in [Common transitions](task-contract.md#common-transitions).
Read-only loops retain diagnostic aggregation. Without `--write`, the loop and standalone
validator remain read-only; `sync-model.py --write` remains the generation-only
entrypoint. IMPORT's dedicated flow, AWS post-operation verification and independently
invoked validation remain separate purposes. Follow
[Selection and publication](task-contract.md#selection-and-publication) for concurrent editing.

Ordinary local loops use `blueprint-loop.py --mode task` to run common checks over the actual repository, Change Validation for changed inputs within Validation scope, task type checks, task Acceptance checks, and both unstaged/staged `git diff --check`. Changes require an active task and valid Task type. Blocking failure at any layer is FAIL. Existing checks retain their scan scope and record discovered failures as ordinary errors. `--all`, scope `all`, and `--repository-wide-iac` retain their existing scan-scope behavior.

Validate contract Requirement IDs/Acceptance checks on every run according to [Acceptance contract](task-contract.md#acceptance-contract). Before successful final validation under [Validation policy](loop-engineering.md#validation-policy) and `--complete`, finish all requested work under [Task transition](task-contract.md#task-transition) (including its required common and conditional reads).

For a selected report-only issues Task, `--mode local` without `--write`, `--all`
or `--staged` uses the existing `issues_save_only()` predicate and explicitly selects
contract-only validation through `run_validation()` and `Validator`. Validate the
Task requirements/Allowed paths/Modified files, running or completed status, explicit service scope,
actual report destinations and file access with the existing Task and save authority
checks. Both `issues.md` and `iac-issues.md` must exist and have exact `exists:`
Acceptance checks. Publication still requires running status; completed status permits only read-only revalidation. Suspended tasks are rejected. This post-save path does not run generic `check_validation_scope`,
Model/design/display/IaC/AWS checks, Scan, cfn-lint or Git change/diff checks. Missing
Model/design inputs may themselves be the recorded issues. It does not replace or
rerun Snapshot, Review, publication authority or atomic save/rollback checks.
Other Tasks and modes retain ordinary validation; the default Validator is unchanged.

When running a local loop, retain the following checks in its applicable scope. During development and at completion, choose the checks under [Validation policy](loop-engineering.md#validation-policy).

- When changes exist, an active task prompt and valid Task type exist. An unchanged idle state may lack this task's `tasks/<task-name>.md`
- Changed paths are within the Task type boundary and Allowed paths
- For the explicit service-scoped issues report-only `migration` described in [Snapshot and publication](issues-investigation.md#snapshot-and-publication), use `issues_save_only()` without Git change discovery or diff checks. HEAD/commit, worktree/index/untracked and input changes never stop Issue scan, publication or completion. Retain contract/service scope/Acceptance, whole-target Snapshot coverage and actual output Allowed paths (issues.md and iac-issues.md only; Human confirmations are read-only); never attribute another Task's edits to the Issue Task. Other Tasks retain baseline/commit/input checks.
- `tasks/` contains only contracts in `<task-name>.md` format. In idle state, `tasks/` itself may be omitted.
- `framework/materials/aws/` matches `framework/materials/catalog.sha256`
- The Tokyo region CloudFormation provider schema snapshot matches its lock and resolves every property path in `framework/materials/aws/`
- API design catalog/schema fixed snapshots and checksums, selection lists, and CFn-unsupported definitions are consistent. Validate Macie Job types, nested values, conditional requirements, and authoritative models, and reject them in CFn type resolution
- Markdown mapping tables for `bucketDefinitions` Macie Jobs match account, bucket, and order in the same Job's Model JSON; reject missing/duplicate entries or ownership by a different Job. Do not place fixed bucket mapping tables on `bucketCriteria` types
- `framework/rules/resource-layout.json` holds display policies for all CFn/API catalog resources without omissions or extras, and integrated parents, properties, counts, and identification methods are valid. Reject undecided new resources
- Validate grouped child identification, parent membership, schemas, and references; do not lose multiple KMS Aliases or Alias references from S3
- Required directory/file structure exists
- `project.json` matches environment/target directory paths
- The minimum Markdown structure, resource tables, row numbering, and saved explicit anchors defined by `framework/rules/detailed-design.md` are valid
- Service ownership, Markdown/model service metadata, and catalog resource type ownership are consistent; resources from different AWS services are not mixed
- Prohibited topology/state file metadata and design decisions, out-of-scope, and generated-values sections are absent
- Resource table `Description` is written in Japanese
- Resource tables contain no settings outside the properties selection list, and literals satisfy the corresponding CFn provider schema or API design schema type, enum, pattern, length, and range
- Validate policy properties and structured settings against their Model inputs. Confirm that the Markdown has the expected same-file anchors and collapsed JSON, with the correct resource ownership. Separate JSON files and links are legacy outputs.
- If Sid exists in IAM inline policy Statements, it is a string of at most 16 characters; excess length has not been automatically corrected
- IAM Role Model trust and inline policy document identifiers use semantic filenames based on the Role logical ID and explicit `PolicyName`
- Exactly 1 `IAM.Role.RoleName` row exists with a confirmed non-empty literal. Overview ResourceName, detail headings and reference-link labels use RoleName; anchors retain their saved values, not substitutes such as Name tags, display labels, role paths, or internal logical IDs
- Property order in resource setting tables matches materials properties line order. Ignore unselected/hidden items and retain array elements and grouped child membership. Retain special display positions for design-only .Name/S3.Region and horizontal SG display; do not use a separate priority order for names/generated IDs
- CREATE `EC2.VPC`, `EC2.Subnet`, `EC2.RouteTable`, and `EC2.FlowLog` have 1 `.Name` row with a non-empty value matching the resource heading identifier
- CREATE `EC2.VPCEndpoint` / `EC2.Instance` have case-sensitive `Tags[].Key=Name` followed immediately by the corresponding confirmed non-empty `Tags[].Value`, matching overview/heading/ordinary reference link display names. Design validation/generation use the common helper to determine requirements and reject display label substitution
- Single standalone resources of a type without a name property generate type-only detail headings and saved anchors when no selected Name tag or existing label exists. Distinguish overview headings from detail headings; retain hidden logical IDs and desired/observed separation. Do not save derived type names in labels; reject type-name display for multiple resources of the same type, omitted name properties, or missing mandatory CREATE Name tags
- resourceMode is only CREATE/IMPORT; validate unspecified mode as CREATE. Exempt only IMPORT from framework naming coverage, lower-kebab, and mandatory Name policy; do not fill missing Name tags. Obtain classification and resource numbers from Model logicalId indexes, without duplicate Markdown comments; retain schema, catalog, reference, and row structure validation. Check display equality in the explicit synchronization and Full paths
- Read-only reference analysis and intermediate leaves report warnings and retain unavailable Views with their generation state; applicable reference-dependent checks that cannot finish are reasoned FAILs. The common final candidate guard rejects missing/ambiguous Resource targets and invalid types/Properties; pending observations and saved-text differences remain warnings. Validate corrected fields and affected reference contracts using only changed-service before/after comparison snapshots in ordinary saves, Task checks/completion and worktree guards. Framework-only changes perform no Model load.
- Each resource has exactly 1 `CodeBuild.Project.Name` row with a confirmed non-empty literal. Common name validation for design validation/model generation rejects missing, empty, unconfirmed, and duplicate values; Name tags/display labels are not substitutes
- If CloudFormation stack detailed designs exist, validate stack names, template filenames, and parameter filenames, and confirm equality with generated stack models
- No generated ARNs exist in `model/`
- Service template entry indexes and each part are at most 600 lines, without missing parts, invalid references, unregistered parts, or duplicate keys. Validate scope, task boundaries and observed values across all parts as the same service
- Scenario/result structure and metadata are valid
- Formatting/static checks succeed

For tasks affecting runtime inputs or behavior, task-type-specific checks cannot be omitted; confirm at least the following. Text-only tasks use the documentation row of [Validation policy](loop-engineering.md#validation-policy), with contract scope and Required changes reviewed before completion.

- `initialization`: `project.json` changes, and target paths and IaC selection are valid
- `design`: Target authoritative service Model inputs change first. The generation phase validates and saves the Markdown and its folded JSON
- `infrastructure`: IaC changes in the `implement` phase; in the `deploy` phase, deploy does not edit IaC; only exact one-shot verified child commit transitions owned by the current Task may be attributed. In the `update` phase, human-changed authoritative service Model inputs, generated Markdown, and IaC are in the same diff. In `destroy`, only post-success observed models/generated views/active contract may change; no IaC validation. Scenarios are unchanged in all phases
- `scenario-test`: The scenario and current results for the same target change
- `governance`: Framework files other than the active task change
- `catalog-maintenance`: Catalog files and `framework/materials/catalog.sha256` change
- `migration`: Required outputs other than the active task change

## Validation scope

Existing service entrances follow [Model sources](model-templates.md). Source and
observation changes are environment/target/service scoped. Use common properties discovery
and the Change Plan for affected incoming reference contracts. Missing comparison or
dependency inputs are explicit errors; never fall back to target-wide quality checks. Read-only producer discovery never
expands Deployment scope, Allowed paths or AWS permission.

Assemble full properties authority before Model/catalog/schema/view checks. Input guards
retain original bytes, comment-only changes, observation absence, parts sets, project and
actual producer dependencies. Broken authorities stop. Explicit synchronization
validation, including View-only migration, and Full Validation detect stale Views.
[Issues diagnostics](issues-investigation.md#scope-and-responsibilities) skip Model/saved
Markdown display synchronization and generation equality, retaining saved Markdown
internal consistency and independent Model, reference and design-integrity checks.
Observation writers patch only authorized observed.value in the same properties and
preserve desired/display/reference/placementName. This grants no multi-environment deploy.

Import pins one environment/target/service. Its producer/incoming inputs are read-only;
acquisition/source/display completion runs no design validation or local loop. The LLM
owns service iteration and conversational consent. This exception does not apply to
Framework implementation or ordinary design.
