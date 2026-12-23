# Import review and consent

Follow the prerequisites and return to [phase order](../08_import.md#phase-order) after this step.

## Full review and Human approval boundary

Create review-input.json with risks for every acquired record. Optional referenceProvenance
is the complete after map keyed by refid, in the shape returned by
model.importing.approval.reference_provenance(snapshot). Omission retains the before map;
an explicit empty map proposes deletion. Never merge the old map back and resurrect
removed references. Determine owners from consumerKey: moves check old and new owners,
deletions check the old owner, and nonselected owners cannot change. Candidate metadata
must exactly match the Review after map. Same saved value with a different producer,
format, Property or label policy still changes the Review.

```console
python3 -B framework/scripts/model/cli.py import review --environment <environment> --target <target> --service <service> --evidence <acquisition.json> --task-file tasks/<task-name>.md
```

Review checks every disposition, candidate and baseline without AWS or source writes,
then saves normalized review.json outside the repo. Present **every acquired record** and
each Resource Type's inventory status to the Human. Include environment/target/service,
account/Region, record ID, physical ID/all composite components, Name or unavailable,
matching status, existing fixed IDs, proposed action and destination ID, all changed
Properties with typed Before/After, additions' full captured fields, reference meaning,
observed values, excluded/unreflected/unavailable settings, risks and incoming impact.
Failed/permission-denied/requires-filter is not empty. Never display/save secrets.

Include each disposition's `changes` and the service-wide `serviceChanges`: every canonical key, Before/After and presence flag, including Row comments and display metadata. Do not reduce the Review to acquired setting values or a change count.

Ask explicitly: 「以上の内容でModelに反映してよろしいですか？」
Offer **全件承認して反映**, **一部修正**, **キャンセル**.
Proceed to Publish only after explicit consent to save the whole current Review.
「確認しました」「了解」, a timeout, a count, correspondence selection or partial approval
is not final save consent. Resolve corrections/exclusions, rebuild and present the complete
Review and obtain renewed explicit final consent whenever content changes. Do not ask
again for unchanged approved content. Cancellation leaves Model sources unsaved and
retains the external session for an explicitly requested resume.

### Conversational consent and Review integrity

The LLM owns final consent. No approved=true permission flag or Host approval integration
is needed. model.importing.approval.review_binding binds Task/worktree/scope, acquisition,
source snapshot, dispositions, Selection limitations, typed candidate values, reference meaning, incoming impact,
Review digest and expiry. Python recomputes it from the actual candidate inside the
publication lock. Digests compare the bound content; temporary evidence uses private file
and directory checks and atomic writes. These do not authenticate Human identity, actual
presentation or consent.
Direct CLI execution can bypass that conversational step; this remains an operating risk,
not a Human authentication guarantee. Do not add an issuer/token/SDK to hide that boundary.
A regenerated Review never proves consent: the LLM must present changed content again.

Current evidence uses acquisition3, Review5, checkpoint2 and binding3, together
with modelFormat2, snapshotVersion2 and referenceMeaningVersion1. Seven-day expiry,
Task/worktree/HEAD/base/scope and exact source/file-set checks remain. Publish refuses
unresolved acquisition or property items before saving; approved limited inventory is allowed.
No completion receipt exists. Completion cannot independently detect later direct Model edits;
a completely unchanged repeat Publish is an idempotent no-op.
After merge the Human also reviews the resulting Model. Do not push or mutate AWS.

Manual agent acceptance is separate from fixtures: present all entries; verify that
「確認しました」 leaves the agent pending; correct one item and inspect a full rebuilt
Review; explicitly choose 全件承認して反映; inspect source/generated changes and
post-merge diff. In a separate authorized session test cancellation and unchanged sources.
Offline Review/publication tests do not prove an actual LLM's conversational behavior.
