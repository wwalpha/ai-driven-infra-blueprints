---
name: import
description: Acquire once, let any LLM agent ask and checkpoint Human chat selections (including explicit bind), present the complete normalized Review, and obtain explicit Human final consent in chat before one service publication. Follow 08_import for the conversational consent and Review integrity boundary, pre-save checks and sequential single-service workflow. Never directly edit generated design Markdown/JSON.
---

Start with [08_import](../../../framework/prompts/codex/08_import.md). Read its common instructions and follow [Phase order](../../../framework/prompts/codex/08_import.md#phase-order) for each service.
Treat Skill arguments as inputs. The entry and its selected phase documents are the authoritative workflow.
Stop if a required phase or reference is missing. Do not skip Review or infer consent on resume.
Follow its phase-specific reads; reuse unchanged rules already read in this execution.
The retained `codex/08_import.md` path is shared by GitHub Copilot, Codex, Claude Code
and other agents. Use ordinary agent chat; a product-specific question UI is optional.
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
