# Local issues investigation

Model 更新時は **Change Validation のみ**実行する。Full Validation は Issue Scan や独立した明示的全量検証で使用し、更新の停止判定へ混入させない。変更した Resource / Property / Link と、それらが使用・破壊する参照契約を検証し、無関係な既存エラーを更新の停止理由にしない。読み取り依存先、検証対象、生成対象、Task の書き込み権限を区別する。

## Scope and responsibilities

Use `framework/scripts/issues_scan.py` for local diagnostics. Models, designs, IaC,
comparison semantics and AWS resources are read-only. Retain mechanical diagnosis,
all-name review, Model/View validation, current IaC comparison, offline cfn-lint,
masking. Issues uses `check_display=False` without generation equality or PASS-cache reuse.
Do not compare Model/saved Markdown display synchronization or register display-only
differences as Issues, including string/link, link-label and JSON/policy presentation.
Retain saved Markdown internal consistency, valid reference destinations and Resource
identity checks independently of display synchronization. Preserve every actual
diagnostic and its ID in the artifact; ordinary Markdown retains every Issue and its formal ID. Dependent checks that cannot execute
retain their concrete reason and scope as FAIL. Proven pending deployment has its own View generation state. Validate Model inputs and typed references
independently; retain existing Markdown link destination/anchor,
resource identity/ownership/naming, schema, CodeBuild PLAINTEXT policy and Model/IaC
checks. Verified IAM and S3 policy JSON is omitted from LLM review. For permission
judgments, consult the corresponding Model policy and design rationale.
Markdown generation/synchronization and the shared Validator's default
`check_display=True` retain strict equality. Never repair Model/IaC, call AWS, deploy or
start another phase from issues execution.

Reports belong to an environment/target, not an individual service. Discover target
membership from its top-level Model entrances and saved service designs without
loading other service bodies. Scan only Human-authorized services, once. The artifact
records `target_services`, selected `services` and exactly one `service_results`
entry per selected service. Publication requires the selected set to equal target
membership. An explicit `unverified` service result requires a reason; failures stay
visible as processing errors and unverified coverage. Missing services refuse the
entire publication without reading the old reports or expanding investigation.

Standalone report-only `migration` runs in the selected checkout without requiring
a Worktree. An explicit `/worktree` combination uses the same report-only rules below.
See [Issues report publication](task-contract.md#issues-report-publication) for the
boundary with Git integration.
`issues_save_only()` retains explicit service scope, Allowed paths, Modified files,
Acceptance and Task status checks. After saving, run `blueprint-loop.py --mode local`
with the selected Task and without `--write`, `--all` or `--staged`. This uses the
existing Task and save-authority checks only: require both report files, exact
`exists:` Acceptance checks for both, explicit services, running or completed status, allowed
report destinations and readable files. Do not run generic scope/input-presence,
Model/design/display/IaC checks, AWS, Scan, cfn-lint or Git diff collection/comparison.
Publication itself still requires running status; completed status is accepted only for read-only revalidation after completion. Suspended tasks are rejected.
Recorded violations and missing Model/design inputs do not fail a valid save contract.
Snapshot/Review and atomic publication guards remain mandatory at save time.
It does not inspect Git changes or watch inputs.
Framework maintenance uses its independent governance/worktree workflow.

## Independent Human confirmations

Before switching a target, the Human must explicitly register required confirmed
facts in `issues/<environment>/<target>/human-confirmations.yaml`. This file is
required even when the list is empty. There is no automatic Markdown migration,
extraction or fallback. Never infer Human facts from naming strings or LLM guesses.
Use the common strict YAML reader; JSON syntax is also valid YAML.

```yaml
version: 2
environment: dev
target: cde
confirmations:
  - id: human-name-1
    service: s3
    fact: Human confirmed the existing bucket name
    scope:
      resource: '001'
      property: S3.Bucket.BucketName
    exceptions:
      - rule: design.service
        diagnostic_id: current-diagnostic-id
        condition: Existing name is allowed for this Resource and Property
    evidence: Explicit Human instruction and its context
```

Every listed field is mandatory; an empty exceptions list is permitted.
IDs are unique, service/environment/target are explicit, scope contains resource and
property as concrete exact identities; `*`, missing and blank identities are rejected.
Each exception has exactly `rule`, `diagnostic_id` and nonempty `condition`: the
Human explicitly permits that condition for that existing diagnostic ID and Rule/Check.
Evidence is nonempty. Unknown fields, duplicate YAML keys and wrong target/version
fail closed. The file contains confirmed facts, scope, exceptions and evidence only;
it never stores Issue history, generated runtime values or a report cache.
Only schema v2 is supported. Report missing or invalid fields and refuse unsupported
data without fallback, automatic migration or deletion of existing Human facts.
Any necessary data switch requires a separate explicitly authorized Task.

Read all confirmations at Scan and review them against current diagnostics. An
exception excludes only a diagnostic whose structured service/resource/property and
Rule/Check match, whose existing ID matches that exception's `diagnostic_id`, and
whose condition was explicitly allowed by the Human. Current reason/evidence must
be nonempty but cannot override identity mismatch or supply missing diagnostic fields.
Identity comparison uses exact existing values, with no guessed aliases or wildcard
expansion. Environment/target come from the validated Scan/Human file. A fact without
an applicable exception cannot suppress a diagnostic. Keep diagnostics with unknown
identities as Issues (or explicitly report a conflict/unverified scope).
Contradiction keeps the diagnostic and records a Human conflict as unverified;
never silently call it resolved. Do not modify or delete a confirmed fact without
Human authorization. New facts require actual Human confirmation and an explicitly
authorized Task file change, not a Review suggestion.

The issues skill reads Human confirmations only. It never rewrites the Human file,
records Issue history, removes related records or writes Review results back to it.
Human fact creation/edit/deletion requires a separately Human-authorized independent
Task with ordinary Task permissions. This workflow adds no Human-file editing API.
Current structured reference diagnostics retain their existing code as Rule, fixed
Resource number from `modelKey` and formal Property only when the Model position
belongs to the diagnosed owner. Cross-Model positions and missing fields stay unknown.

## Diagnostic cause and ownership

Diagnostic.cause_kind is independent of ownership: input_invalid becomes an ordinary
candidate only with a proven selected owner; check_failure remains processing_errors
and unverified; dependency_wait and unclassified remain unverified. Only explicit
InputValidationError and successful rule comparisons prove input violations. Generic
ValueError does not. Model read failures never prove invalid Model contents.
Reference categories retain MODEL_NEEDS_FIX → input_invalid,
FRAMEWORK_UNSUPPORTED → check_failure and unresolved/pending validation → dependency_wait;
validated IMPORT pending_deploy comparison exclusions are unchanged.

Reuse validation.diagnostics.service_scope for canonical single Model/Markdown sources.
Explicit owner/source conflicts, shared or multiple sources and insufficient evidence
require Review; target_path and words in prose never establish ownership. Proven
outside-scope diagnostics remain information and cannot be assigned into selected scope.
Python-proven owners are not submitted for LLM reassignment. cfn-lint retains its
resource-path/Stack-origin ownership proof. Keep ownership evidence and diagnostic IDs
across channels. cause_kind is excluded from Diagnostic.identity; established structured
IDs stay stable. Former string diagnostics gain structured source/check context and new
IDs; old Human exceptions cannot match them by message, guessed Rule or missing identity.

## Commands and complete Review

Read [Commands and complete Review](issues-scan.md#commands-and-complete-review).

## Review Controller

Read [Review Controller](issues-review.md#review-controller).

## Snapshot and publication

Read [Snapshot and publication](issues-publication.md#snapshot-and-publication).

## Input reuse and report detail

Read [Input reuse and report detail](issues-publication.md#input-reuse-and-report-detail).

## Comparison coverage

Read [Comparison coverage](issues-comparison.md#comparison-coverage).

### Existing IMPORT parameter handoffs

Read [Existing IMPORT parameter handoffs](issues-comparison.md#existing-import-parameter-handoffs).

## IaC report grouping and publication

Read [IaC report grouping and publication](issues-comparison.md#iac-report-grouping-and-publication).

## Offline cfn-lint and coverage

Read [Offline cfn-lint and coverage](issues-comparison.md#offline-cfn-lint-and-coverage).

## Status, output and measurements

Read [Status, output and measurements](issues-publication.md#status-output-and-measurements).
