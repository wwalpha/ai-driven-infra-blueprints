---
name: import
description: Acquire once, let any LLM agent ask and checkpoint Human chat selections (including explicit bind), present the complete normalized Review, and obtain explicit Human final consent in chat before one service publication. Follow 08_import for the conversational consent and Review integrity boundary, pre-save checks and sequential single-service workflow. Never directly edit generated design Markdown/JSON.
---

Start at the repository root. Open [`framework/prompts/codex/08_import.md`](../../../framework/prompts/codex/08_import.md) and read its common instructions.
For each service follow [Phase order](../../../framework/prompts/codex/08_import.md#phase-order). Open only the current phase under
`framework/prompts/codex/import/`. The Skill directory contains only this entry point.

Treat Skill arguments as inputs. The prompt and its selected phase documents define the workflow.
Stop if a required reference is missing. Reuse unchanged rules already read in this execution.
Do not skip Review or infer consent on resume. All agents use the same prompt and ordinary chat. Product-specific question widgets are optional.
No IDE, agent SDK or operating system is required by the Import approval contract.

Examples:

```text
/import --environment dev --service config --target cde
/import --environment stg --service security-hub --target non-cde
/import --environment dev --service config --target cde --dry-run
/import --environment dev --service config --target cde --no-profile
```

Environment and Service are required: ask the Human when either is missing. Multiple
services use separate single-service Tasks/acquisitions/publications in the LLM-selected
order; do not introduce a Python batch controller. See 08_import for all decisions.
Use the Human-selected Worktree under [Task and acquisition](../../../framework/prompts/codex/08_import.md#task-and-acquisition).

Resource references retain their original Markdown label, relative path and fragment. Resolve with consumer scope through the common Model saved-anchor resolver; use fixed Resource numbers and typed logicalIds internally. Preserve independent saved anchors and desired links during IMPORT/observed updates. New anchors reuse `design_layout.resource_anchor()` and confirmed naming rules. No URI conversion or inferred consumer restoration.

Follow [JSON settings](../../../framework/rules/model-information.md) and
[Resource identity](../../../framework/docs/model-identity.md): JSON stores AWS configuration
values without Markdown Resource links, including `$resource`. Reuse external
`desired.reference.*` metadata with `format=identifier` and JSON Pointers for confirmed
non-ARN identifiers. Never guess IDs, automatically migrate existing Models, or replace
ARN selectors by saved generated ARNs; report unsupported cases. Keep Resource/artifact
links outside JSON bodies.
