---
name: update
description: Use for explicit Model changes, Model-only operations, or reflecting requested Model changes into IaC and AWS through the existing update branches.
---

Select the workflow using [Workflow selection](../../../framework/rules/task-contract.md#workflow-selection).

**Before any Model or IaC search**, read Common update authority and the selected branch below together. For local Model + IaC without AWS, select ordinary Model-only correction first. Stop before a separate implement Task.

For ordinary correction read the first two sections together once with `awk '/^## / && ++n==3 {exit} {print}' framework/prompts/codex/05_update.md`. Skip the heading scan. Use confirmed target entries directly, e.g. `model/<environment>/<target-directory>/mwaa.properties` or `cloudwatch-logs.properties`.

Run `python3 -B framework/scripts/model/cli.py` at the target repository root with repository-relative paths. Choose the first applicable read below. Use the known service entry directly (`model/<environment>/<target>/<service-id>.properties`, e.g. `ec2.properties`, `security-group.properties`, `cloudwatch-logs.properties`). Do not list files or inspect project configuration for known entries.

- **Named CloudFormation resource, Model + IaC evidence across environments**: one call from the source entry, `resource <entry> cfn:<Resources-key> --property <field> --property <other-field> --compare <other-environment>`. Repeat the property flag for all requested fields. Compare both returned Model and IaC values, parameter names, template consumers and source locations. Stop here when complete. No second environment call, template search, template-users or parameter reread. This covers unconditional scalars, singleton arrays and direct parameter references. For known unsupported conditions or complex expressions use the scoped manual procedure below.
- **Model only**: select a named key with `resource <entry> cfn:<Resources-key>` or a unique type with `resource <entry> type:<Service.Type>` (Model spelling without the AWS prefix, e.g. `type:EC2.VPC`). Append one `--property` per requested field in the same call. Use `.Field` for a property directly on the resource, even if nested properties share its name. For example `--property .Enable` selects only the resource-level Enable and excludes every nested Enable. Never search by a bare leaf for a requested top-level switch. For a requested producer identity add `--resolve-references` to that call. Use returned targets directly, including other services. Never try a producer logicalId against the consumer entry. For incoming references use the local number from the returned records.
- **First match or unknown identity**: use the field lookup below. Never assume a type is unique when the request specifies a first match.

Fallback for first matches or missing evidence only:

- First or unique property: `find <entry> <field> --property --limit 1`. Check total, type, logicalId and any returned CloudFormation key. For IMPORT, the returned resourceMode and logicalId establish management and identity. An absent cfn-logicalId is not a reason to query again. Stop after this result for a simple current-value decision. Run only requested dependency checks such as incoming. For dev/stg comparison run this same field query for both entries together in one shell call. Match the final Resources key after the last hyphen, never the environment-specific full cfn-logicalId. If the first keys differ, request only the missing counterpart with `cfn:<Resources-key>`. Page when necessary. Reuse returned values and locations. Never fetch them again.
- Named CloudFormation resource: go directly to `resource <entry> cfn:<Resources-key> --property <field>` in each environment. Repeat the flag for multiple fields. This exact key selects one resource and returns its identity and values together. Skip name searches. Never pool substring matches such as a key and its alias.
- Do not guess prefixes, array markers or optional fields. If a leaf is ambiguous, use the exact formal path from the Model. Confirm each environment independently.
- For a Model-only lookup, use `incoming <entry> <fixed-number>` when requested, taking the number from `desired.resource.<number>.logicalId`. For shared IaC comparison, batch `template-users <template-path>` and the selected block. Check relevant returned parameter paths. Use local Model numbers or typed logicalIds for subsequent group reads. Skip unrelated consumer searches during read-only comparisons.
- Report the evidence directly. Preserve all required checks for actual changes and formal validation.

Run `template-users` from the repository root with a **repository-relative** path starting `infra/cloudformation/templates/`. Offline queries need no arbitrary selection among concurrent ordinary Tasks. Preserve explicit selectors and stop on an unresolved IMPORT scope.

Manual CloudFormation fallback only when evidence is missing:

- Locate a known key once with `rg -n '^  <ResourcesKey>:' <target-template-directory>` for standard two-space YAML. Skip discovery for known paths. Never OR the key with a common field. Batch `template-users` with the single resource block, ending before the next key. For example, use `awk '/^  <ResourcesKey>:/ {show=1; print NR,$0; next} show && /^([^[:space:]#]|  [^[:space:]#])/ {exit} show {print NR,$0}' <template>` after substituting the key. Use the equivalent scoped read for other formats.
- For an unconditional literal, the block and its consumers establish the current shared value. Stop here. Describe any proposed environment split as unverified. Do not inspect unrelated parameters or conditions to design a hypothetical implementation.
- For a reference or condition, batch only the referenced inputs across the returned parameter paths. Use defaults only for omitted inputs. Reuse confirmed evidence. If evidence is incomplete, resolve the missing dependency before deciding. Keep formal checks for actual implementation.

[Service Model source authority](../../../framework/rules/model-templates.md) applies.
Inspect environment-specific properties; use `model.sources.edit_base` for an invalid repair baseline and validate the corrected candidate through `model.sources.load_model`. For a missing source location only, use
`python3 -B framework/scripts/model/cli.py trace <service.properties> <key>`. Edit desired/display/reference keys
only within the selected Task; authorized observations change only the selected
`observed.row.<id>.value`. Record the entry and actual parts, required incoming
consumers and generated paths in the Task. Read dependencies grant no write scope.
Retain this skill's deployment target and AWS permission boundary.

Read [Common update authority](../../../framework/prompts/codex/05_update.md#common-update-authority) for every branch, then select only the requested branch and its child headings and required references under AGENTS.md's section-reading rule:

- Ordinary Model correction: [Ordinary Model correction](../../../framework/prompts/codex/05_update.md#ordinary-model-correction).
- Value-preserving refactor: [Dependency analysis and value-preserving refactoring](../../../framework/prompts/codex/05_update.md#dependency-analysis-and-value-preserving-refactoring) and its related contract.
- Reference-only change: [Standalone Model reference retarget](../../../framework/prompts/codex/05_update.md#standalone-model-reference-retarget).
- Model-only IMPORT merge/deletion: [Model-only IMPORT merge or deletion](../../../framework/prompts/codex/05_update.md#model-only-import-merge-or-deletion) and the required Model operation skills.
- Explicit infrastructure update: every section from [Check applicability and finish point first](../../../framework/prompts/codex/05_update.md#check-applicability-and-finish-point-first) through [Verify and finish](../../../framework/prompts/codex/05_update.md#verify-and-finish), including conditional references and AWS safety, approval, preflight, deploy/apply and completion requirements.

Treat input following the Skill invocation as human input; do not infer infrastructure authority from an ambiguous request. Model-only branches do not read infrastructure AWS Deploy procedures. If the prompt or a required reference is missing, stop. Within one Task do not unconditionally reread unchanged confirmed material; check additional portions when the classification, inputs or dependencies change or evidence is insufficient.

Model correction does not require the old Model to be valid or unchanged. IMPORT Resources may be acquired repeatedly and updated or corrected. Safety is determined by Task change authority, necessary Human consent and the final Model integrity. IMPORT acquisition/registration remains exclusive to `/import`; `/aws-pull` additionally permits read-only comparison of existing CREATE Resources before its approved Model-only Task; ordinary `/update` may correct only the Resources and fields explicitly requested by the Human, without AWS acquisition authority. Dedicated merge/delete/retarget and value-preserving operations retain their own raw-value preservation checks.

The Model-only branch composes model-transfer, model-retarget and model-delete under
one parent Task; each operation's skill defines its procedure. For managed
Model-only completion, follow [Complete and integrate](../worktree/SKILL.md#complete-and-integrate).

For an explicit Human one-or-more-Resource deletion request, register and validate the
`model-delete` parent. Retain Model safety checks, forbidden AWS/deploy and unchanged
issue inventories. Apply [Reference diagnostics](../../../framework/rules/model-information.md#reference-diagnostics)
to read-only analysis. Final candidates must resolve their references; an invalid old
Model is never a repair/save/finalization blocker.

The separate value-preserving branch uses the shared read-only reference API only for
an explicitly authorized detach; neither ordering nor detach completion gates deletion. It uses an
ordinary design Task for an independent refactor request. When repairing dependencies
of registered deletions, use the model-delete parent with explicit related detach or
reference records. Publish all registered deletions together by default, or use an
explicit subset per batch. Generate, validate and integrate the parent once after all
batches succeed. Never create one Task or Merge per
Resource or require an earlier repair Merge before deletion.

For an explicit standalone reference-only request, use the separate `import-retarget`
branch in 05_update and the standalone Task contract. Call only model-retarget, saving
all declarations together; retain both producers. No merge
pair, transfer/delete or value-preserving detach authority is implied. Generate through
the existing APIs and use the parent Task’s managed integration.

For JSON settings, references or generation, read [Properties-first updates and display generation](../../../framework/rules/model-information.md#properties-first-updates-and-display-generation); for derived Policy/Configuration JSON, also read [Policy derived views](../../../framework/rules/model-information.md#policy-derived-views). Read additional sections required by the selected operation. Follow
[Resource identity](../../../framework/docs/model-identity.md): JSON stores AWS configuration
values without Markdown Resource links, including `$resource`. Reuse external
`desired.reference.*` metadata with `format=identifier` and JSON Pointers for confirmed
non-ARN identifiers. Never guess IDs, automatically migrate existing Models, or replace
ARN selectors by saved generated ARNs; report unsupported cases. Keep Resource/artifact
links outside JSON bodies.

Model 更新時は **Change Validation のみ**実行する。Full Validation は Issue Scan や独立した明示的全量検証で使用し、更新の停止判定へ混入させない。変更した Resource / Property / Link と、それらが使用・破壊する参照契約を検証し、無関係な既存エラーを更新の停止理由にしない。読み取り依存先、検証対象、生成対象、Task の書き込み権限を区別する。
