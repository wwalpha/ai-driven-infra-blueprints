---
name: implement
description: Use for approved-Model IaC implementation or IaC-only corrections and local static validation.
---

Select the workflow using [Workflow selection](../../../framework/rules/task-contract.md#workflow-selection). Read `framework/prompts/codex/03_implement.md` at the repository root in full and execute only its contents as the authoritative text. Treat input following the Skill invocation as human input to the workflow. If the prompt file does not exist, stop without changing the repository. The prompt's Read section selects required rules.

After the prompt, batch independent reads by dependency. For a scoped CloudFormation comparison:

1. Choose one Model lookup per target, batching independent environments. For a single field run `python3 -B framework/scripts/model/cli.py find <entry> <short-name> --property --limit 5`. Check total, type and stack-specific identity. When this returns the requested value and source, the Model read is complete. Go directly to IaC. Never repeat that field through `resource`, `trace` or raw files.
2. Only for unresolved groups use `find <entry> <Resources-key> --limit 5` then `resource <entry> <number> --property '<formal-field>'` for missing values. Use the local number from `desired.resource.<number>.cfn-logicalId`. Repeat the flag only for evidenced fields. For a security-group destination use `security-group.properties` and `EC2.SecurityGroup.SecurityGroupEgress[].` followed by `IpProtocol`, `FromPort`, `ToPort`, `DestinationSecurityGroupId`. Omit speculative alternatives.
3. Batch `template-users <template-path>`, the relevant IaC block and any returned references with `resource <entry> <typed-logicalId> --identity-only` in their own environments. Stop read-only discovery when the comparison is supported. Do not repeat queries, expand groups unnecessarily or run formal completion steps for advice alone. Preserve the full preflight and static checks for formal implementation.

For read-only CloudFormation comparisons, stop based on the actual dependencies.

- Locate a known key once with `rg -n '^  <ResourcesKey>:' <target-template-directory>` for standard two-space YAML. Skip discovery for known paths. Never OR the key with a common field. Batch `template-users` with the single resource block, ending before the next key. For example, use `awk '/^  <ResourcesKey>:/ {show=1; print NR,$0; next} show && /^([^[:space:]#]|  [^[:space:]#])/ {exit} show {print NR,$0}' <template>` after substituting the key. Use the equivalent scoped read for other formats.
- For an unconditional literal, the block and its consumers establish the current shared value. Stop here. Describe any proposed environment split as unverified. Do not inspect unrelated parameters or conditions to design a hypothetical implementation.
- For a reference or condition, batch only the referenced inputs across the returned parameter paths. Use defaults only for omitted inputs. Reuse confirmed evidence. If evidence is incomplete, resolve the missing dependency before deciding. Keep formal checks for actual implementation.
