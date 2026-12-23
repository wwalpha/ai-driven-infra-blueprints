# Imported configuration

## IMPORT configuration authority

Model correction does not require the old Model to be valid or unchanged. IMPORT Resources may be acquired repeatedly and updated or corrected. Safety is determined by Task change authority, necessary Human consent and the final Model integrity. IMPORT acquisition/registration remains exclusive to `/import`; `/aws-pull` additionally permits read-only comparison of existing CREATE Resources before its approved Model-only Task; ordinary `/update` may correct only the Resources and fields explicitly requested by the Human, without AWS acquisition authority. Dedicated merge/delete/retarget and value-preserving operations retain their own raw-value preservation checks.

Explicit standalone reference retarget is a separate narrow `/update` exception under
[Standalone Model reference retarget](task-contract.md#standalone-model-reference-retarget).
Only declared existing references may change; both IMPORT producers and every other
setting/identity/observation remain preserved. It grants no acquisition, configuration
transfer/deletion, Subnet association, IaC or AWS permission. Its source save guard proves
the before/candidate comparison as well as final verification after rebase; ordinary
save routes cannot bypass ownership, one-use context, snapshot or publication checks.
The following transfer/removal requirements apply to merge/delete only.

Captured AWS facts are authoritative for the acquired fields of an `/import` transaction; explicit ordinary corrections are authorized by the Human design Task. The dedicated [import
workflow](../prompts/codex/08_import.md) permits user-selected add/refresh/replace/bind from
captured AWS facts. Present the complete normalized Review with concrete IDs, typed
Before/After, references and risks before Human approval of any addition or overwrite.
Python verifies identity, values, nonselected preservation and atomic publication.
The LLM obtains explicit final consent to reflect the complete current Review in ordinary
chat, then edits candidates and invokes existing Python validation/save APIs. Dedicated
Host approval, issuers, Human authentication tokens/signatures and Human-only publishers
are not required. Python verifies change integrity, not the identity or existence of
conversational consent; no `approved=true` flag grants save permission. A regenerated
Review proves content consistency only. The LLM must obtain renewed consent after changes.
Direct CLI execution can bypass dialogue; that is an accepted operating risk.
The LLM owns chat questions, answers, recommendations, corrections and external-session
checkpoints. Python validates their binding and final selections, never orchestrates them.
All Resource answers are required before the one-service transaction; unresolved entries
cannot be silently excluded or partially published.
Explicit final consent must cover the complete current Review before publication;
corrections require a rebuilt full Review and renewed consent; cancellation performs no source save.
Follow existing Worktree validation/merge and Human review of the merged Model.
Explicit Model-only merge/delete uses [update](../prompts/codex/05_update.md#model-only-import-merge-or-deletion).
That design branch requires exact source/destination IDs and verifies the actual diff:
complete source transfer/removal, stable destination identities, unchanged CREATE and
other non-reference consumer values; remaining source references produce warnings. It uses existing source
editing and per-write publication/rollback without AWS or IaC. In a managed worktree,
independent transfer/retarget/delete may save intermediate sources under the running
parent contract; generation is separate and final validation proves the whole operation
after rebase before integration. Declared references alone may be retargeted, retaining
their structural meaning; D→D reevaluation is explicit.
Other-environment inputs may receive necessary value-preserving additions only in this
branch. CREATE retains its existing workflow. Explicit value-preserving dependency detach
uses an ordinary design /update Task for an independent request under
[Value-preserving Model refactor](task-contract.md#value-preserving-model-refactor):
prove preserved non-reference settings/types/structure and shared consumers, report
reference-derived differences and remaining dependencies, and validate the actual rebased candidate before merge.
For a registered model-delete request, related detach/reference repairs instead share
its parent Task, Worktree and final validation/merge. Resource leaves save raw sources
sequentially; only the parent finalizes after all deletions. Unrelated properties,
non-target consumers/environments, fixed identities and observations stay protected.
These dedicated-operation constraints do not restrict the separately authorized ordinary correction branch.

Import verifies target/profile/account/Region, acquisition success and scope, resource
identity, secrets, source ownership, concurrent edits and atomic publication. It does
not decide design correctness or run naming/schema constraints, whole-service
design reference validation, whole-repository candidate copies, generated equality or
local loops. Selected-resource physical references are acquisition consistency checks under [Selected-resource references](../prompts/codex/import/selection.md#selected-resource-references),
using declared receiving contracts and exact same-target producer identities.
The agent edits only changed source candidates outside the repository; publication
checks their syntax and native types without applying unrelated design constraints.
Explicit issues retains those design and consistency checks without requiring AWS.

Bind acquisition, selection and Review to Task, Worktree, target, source baseline and the complete candidate before publication. The private temporary acquisition session contains normalized non-secret records, STS/connection/time, source hashes and the direct consumer set. Explicit final Human consent remains required. Acquisition expires after seven days; future timestamps beyond five minutes are rejected. Review and source digests detect inconsistent inputs, but do not authenticate their author or Human consent.

No completion receipt is retained. Task completion checks scope and Model integrity but cannot independently prove that an authorized published Model was not directly edited afterward. A completely unchanged repeat Publish is an idempotent no-op. Retain acquisition and Review when display recovery is needed. Recovery requires the original acquisition and a Task-start Git baseline matching its original source hashes and file sets; if ownership cannot be proved, stop without changing generated artifacts. Never save raw AWS responses.

Import reflection uses explicit `add`, `refresh`, `replace` and `bind` correspondence in the
existing selection.json. Add requires new fixed IDs and IMPORT mode. Refresh requires
one matching physical ID. Replace requires the Human-selected existing IMPORT ID,
verified previous identity/Model digest and no duplicate destination physical ID.
Bind requires an explicit existing IMPORT ID with unknown physical identity, a matching
before-Model digest, valid acquired identity and no known duplicate owner; its duplicate
risk is reviewed. All overwrite actions preserve Resource entry ID/logicalId/type/mode and existing Row IDs;
only captured Properties and their observations may change or gain rows. Unacquired
Properties, nonselected resources and CREATE remain protected. Unknown or ambiguous
matching never authorizes guessing. No implicit deletion, mode conversion or retargeting.

The LLM reads sources through `load_for_edit`, handles confirmations and executes
ordinary candidate edits one resource at a time. Reuse unchanged Definitions or add
reusable Definitions with necessary inputs/composition; only a selected overwrite
Instance may switch binding Definition. Other consumers, common inputs and other
Environment inputs stay unchanged. Preserve native value types, arrays and formal
references. Use the existing physical Reference Resolver only for captured Properties
of selected resources. Do not infer ARNs, persist reference-derived generated ARNs in Model authority, or persist secrets.

For replace/bind, existing incoming-reference analysis reads registered same-target services
as preservation evidence and returns non-self incoming usages and unresolved analysis as warnings.
It does not edit them or authorize a Model-only operation; transfer/retarget/delete and
value-preserving detach retain their separate contracts. No other Environment is edited.
Acquisition/normalization, Singleton/cache, STS/Region checks, source/evidence hashes,
publication lock, journal and rollback remain the existing mechanisms. Do not add a
batch Python controller or Model update engine. For multiple services, the LLM repeats
independent single-service Tasks/acquisitions/publications sequentially. Acquire once
and publish once per service; no per-resource retrieval/publication loop in Python.

Distinguish an absent service from a zero-resource existing Model. Missing/broken
inputs are errors; an absent service uses an explicit complete properties candidate
and the same guarded source creation transaction.
Dry-run writes no authoritative Model, contract, display or completion receipt.
Follow [IMPORT Property source edits](model-templates.md#import-property-source-edits)
and [08_import](../prompts/codex/import/selection.md#agent-selection-and-source-edits).

Normal `/import` permits explicitly managed additions and confirmed refresh/replace.
Save Model sources
atomically first. Then generate and atomically save only the selected service's
Markdown/JSON. Never directly edit generated design Markdown/JSON or use display edits
as a substitute for Model reflection, including during display-only recovery.
Normal pending deployment uses the existing PENDING_DEPLOY projection and continues
Markdown/JSON generation. Retained or unavailable Views do not prove successful current
generation; unresolved mandatory checks are reasoned FAILs.
Other display failure rolls back only display writes and is exit 3;
it never invalidates completed reflection. Exit 2 includes unreflected items. Report
Model, display and `Design validation: not-run` separately. Stale views can be refreshed
without Model changes. Never auto-run issues or repeat AWS acquisition for display failure.
