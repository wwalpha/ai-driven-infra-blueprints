---
name: implement
description: Use for approved-Model IaC implementation or IaC-only corrections and local static validation.
---

Select the workflow using [Workflow selection](../../../framework/rules/task-contract.md#workflow-selection). Read `framework/prompts/codex/03_implement.md` at the repository root in full and execute only its contents as the authoritative text. Treat input following the Skill invocation as human input to the workflow. If the prompt file does not exist, stop without changing the repository. The prompt's Read section selects required rules.

After the prompt, batch independent reads by dependency. For a scoped CloudFormation comparison:

1. Select by **field** or **resource name** using `python3 -B framework/scripts/model/cli.py`. Run from the target repository root with repository-relative paths. Use known service entries directly. Batch independent targets and the IaC key lookup in one shell call when the key is known.
   - First or unique property: `find <entry> <field> --property --limit 1`. Check total, type and CloudFormation identity. For dev/stg comparison run this same field query for both entries together in one shell call. Match the final Resources key after the last hyphen, never the environment-specific full cfn-logicalId. If the first keys differ, request only the missing counterpart with `cfn:<Resources-key>`. Page when necessary. Reuse returned values and locations. Never fetch them again.
   - Named CloudFormation resource: go directly to `resource <entry> cfn:<Resources-key> --property <field>` in each environment. Repeat the flag for multiple fields. This exact key selects one resource and returns its identity and values together. Skip name searches. Never pool substring matches such as a key and its alias.
   - Do not guess prefixes, array markers or optional fields. If a leaf is ambiguous, use the exact formal path from the Model. Confirm each environment independently.
2. Batch `template-users <template-path>`, the relevant IaC block and any returned references with `resource <entry> <typed-logicalId> --identity-only` in their own environments. Stop read-only discovery when the comparison is supported. Do not repeat queries, expand groups unnecessarily or run formal completion steps for advice alone. Preserve the full preflight and static checks for formal implementation.

Run `template-users` from the repository root with a **repository-relative** path starting `infra/cloudformation/templates/`. Offline queries need no arbitrary selection among concurrent ordinary Tasks. Preserve explicit selectors and stop on an unresolved IMPORT scope.

For read-only CloudFormation comparisons, stop based on the actual dependencies.

- Locate a known key once with `rg -n '^  <ResourcesKey>:' <target-template-directory>` for standard two-space YAML. Skip discovery for known paths. Never OR the key with a common field. Batch `template-users` with the single resource block, ending before the next key. For example, use `awk '/^  <ResourcesKey>:/ {show=1; print NR,$0; next} show && /^([^[:space:]#]|  [^[:space:]#])/ {exit} show {print NR,$0}' <template>` after substituting the key. Use the equivalent scoped read for other formats.
- For an unconditional literal, the block and its consumers establish the current shared value. Stop here. Describe any proposed environment split as unverified. Do not inspect unrelated parameters or conditions to design a hypothetical implementation.
- For a reference or condition, batch only the referenced inputs across the returned parameter paths. Use defaults only for omitted inputs. Reuse confirmed evidence. If evidence is incomplete, resolve the missing dependency before deciding. Keep formal checks for actual implementation.
