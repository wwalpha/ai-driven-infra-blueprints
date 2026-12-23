---
name: implement
description: Use for approved-Model IaC implementation or IaC-only corrections and local static validation.
---

Select the workflow using [Workflow selection](../../../framework/rules/task-contract.md#workflow-selection). Read `framework/prompts/codex/03_implement.md` at the repository root in full and execute only its contents as the authoritative text. Treat input following the Skill invocation as human input to the workflow. If the prompt file does not exist, stop without changing the repository. The prompt's Read section selects required rules.

After the prompt, batch independent reads by dependency. For a scoped CloudFormation comparison:

1. Find the Resources key in the relevant template directory. Query `python3 -B framework/scripts/model/cli.py find <entry> <Resources-key> --limit 5` across the selected environments together. Use the local number from each `desired.resource.<number>.cfn-logicalId` match. Neither the stack name nor the Resources key is a Model selector.
2. Batch `template-users <template-path>`, the relevant IaC block and each target's `resource <entry> <number> --property '<formal-field>'`. Repeat the flag only for fields evidenced by the rule. For example, a security-group destination uses `security-group.properties` and `EC2.SecurityGroup.SecurityGroupEgress[].` followed by `IpProtocol`, `FromPort`, `ToPort`, `DestinationSecurityGroupId`. Querying speculative alternatives such as CidrIp fails the entire selection.
3. Batch the returned references with `resource <entry> <typed-logicalId> --identity-only` in their own environments. Check relevant parameters and conditions. Stop read-only discovery when the comparison is supported. Do not repeat queries, expand groups unnecessarily or run formal completion steps for advice alone. Preserve the full preflight and static checks for formal implementation.
