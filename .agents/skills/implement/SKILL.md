---
name: implement
description: Use for approved-Model IaC implementation or IaC-only corrections and local static validation.
---

Select the workflow using [Workflow selection](../../../framework/rules/task-contract.md#workflow-selection). Read `framework/prompts/codex/03_implement.md` at the repository root in full and execute only its contents as the authoritative text. Treat input following the Skill invocation as human input to the workflow. If the prompt file does not exist, stop without changing the repository. The prompt's Read section selects required rules.

Read the prompt before searching project data. Follow its ordered lookup below the scope selectors. Begin with a target-local resource search, then use `resource --property` for related fields in one call and `resource --identity-only` for reference targets. Batch independent environment lookups. Do not scan Model trees or dump resource groups for discovery. Read long required sections in consecutive ranges without dropping content.

For a read-only comparison, combine target-local searches for independent environments in a single tool call. Then batch confirmed selectors, template consumers and relevant IaC blocks. Resolve each reference using its own environment's identity. Reuse those results for the report. Preserve the full preflight and static checks for formal implementation.
