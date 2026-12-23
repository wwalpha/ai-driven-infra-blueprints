---
name: implement
description: Use for approved-Model IaC implementation or IaC-only corrections and local static validation.
---

Select the workflow using [Workflow selection](../../../framework/rules/task-contract.md#workflow-selection). Read `framework/prompts/codex/03_implement.md` at the repository root in full and execute only its contents as the authoritative text. Treat input following the Skill invocation as human input to the workflow. If the prompt file does not exist, stop without changing the repository. The prompt's Read section selects required rules.

For Model discovery follow the prompt's bounded search procedure. Prefer `resource --property` for fields and `resource --identity-only` for reference targets (including security groups with children). Read long required sections in consecutive ranges to prevent output loss.
