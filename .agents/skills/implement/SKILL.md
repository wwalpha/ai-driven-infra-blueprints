---
name: implement
description: Use for approved-Model IaC implementation or IaC-only corrections and local static validation.
---

Select the workflow using [Workflow selection](../../../framework/rules/task-contract.md#workflow-selection). Read `framework/prompts/codex/03_implement.md` at the repository root in full and execute only its contents as the authoritative text. Treat input following the Skill invocation as human input to the workflow. If the prompt file does not exist, stop without changing the repository. The prompt's Read section selects required rules.

After the prompt, batch independent reads by dependency. For a scoped CloudFormation comparison:

Run `python3 -B framework/scripts/model/cli.py` at the target repository root with repository-relative paths. Choose the first applicable read below. Use the known service entry directly (`model/<environment>/<target>/<service-id>.properties`, e.g. `ec2.properties`, `security-group.properties`, `cloudwatch-logs.properties`). Do not list files or inspect project configuration for known entries.

- **Named CloudFormation resource, Model + IaC evidence across environments**: one call from the source entry, `resource <entry> cfn:<Resources-key> --property <field> --property <other-field> --compare <other-environment>`. Repeat the property flag for all requested fields. Compare both returned Model and IaC values, parameter names, template consumers and source locations. Stop here when complete. No second environment call, template search, template-users or parameter reread. This covers unconditional scalars, singleton arrays and direct parameter references. For known unsupported conditions or complex expressions use the scoped manual procedure below.
- **Model only**: select a named key with `resource <entry> cfn:<Resources-key>` or a unique type with `resource <entry> type:<Service.Type>` (Model spelling without the AWS prefix, e.g. `type:EC2.VPC`). Append one `--property` per requested field in the same call. Use `.Field` for a property directly on the resource, even if nested properties share its name. For example `--property .Enable` selects only the resource-level Enable and excludes every nested Enable. Never search by a bare leaf for a requested top-level switch. For a requested producer identity add `--resolve-references` to that call. Use returned targets directly, including other services. Never try a producer logicalId against the consumer entry. For incoming references use the local number from the returned records.
- **First match or unknown identity**: use the field lookup below. Never assume a type is unique when the request specifies a first match.

Fallback for first matches or missing evidence only:

- First or unique property: `find <entry> <field> --property --limit 1`. Check total, type and CloudFormation identity. For dev/stg comparison run this same field query for both entries together in one shell call. Match the final Resources key after the last hyphen, never the environment-specific full cfn-logicalId. If the first keys differ, request only the missing counterpart with `cfn:<Resources-key>`. Page when necessary. Reuse returned values and locations. Never fetch them again.
- Named CloudFormation resource: go directly to `resource <entry> cfn:<Resources-key> --property <field>` in each environment. Repeat the flag for multiple fields. This exact key selects one resource and returns its identity and values together. Skip name searches. Never pool substring matches such as a key and its alias.
- Do not guess prefixes, array markers or optional fields. If a leaf is ambiguous, use the exact formal path from the Model. Confirm each environment independently.
- Batch `template-users <template-path>`, the relevant IaC block and any returned references with `resource <entry> <typed-logicalId> --identity-only` in their own environments. Stop read-only discovery when the comparison is supported. Do not repeat queries, expand groups unnecessarily or run formal completion steps for advice alone. Preserve the full preflight and static checks for formal implementation.

Run `template-users` from the repository root with a **repository-relative** path starting `infra/cloudformation/templates/`. Offline queries need no arbitrary selection among concurrent ordinary Tasks. Preserve explicit selectors and stop on an unresolved IMPORT scope.

Manual CloudFormation fallback only when evidence is missing:

- Locate a known key once with `rg -n '^  <ResourcesKey>:' <target-template-directory>` for standard two-space YAML. Skip discovery for known paths. Never OR the key with a common field. Batch `template-users` with the single resource block, ending before the next key. For example, use `awk '/^  <ResourcesKey>:/ {show=1; print NR,$0; next} show && /^([^[:space:]#]|  [^[:space:]#])/ {exit} show {print NR,$0}' <template>` after substituting the key. Use the equivalent scoped read for other formats.
- For an unconditional literal, the block and its consumers establish the current shared value. Stop here. Describe any proposed environment split as unverified. Do not inspect unrelated parameters or conditions to design a hypothetical implementation.
- For a reference or condition, batch only the referenced inputs across the returned parameter paths. Use defaults only for omitted inputs. Reuse confirmed evidence. If evidence is incomplete, resolve the missing dependency before deciding. Keep formal checks for actual implementation.
