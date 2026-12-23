# Import selection and candidate preparation

Follow the prerequisites and return to [phase order](../08_import.md#phase-order) after this step.

## Continuous chat selection (LLM-owned)

Match fixed Resource IDs using confirmed physical identities, including composite
components and Mapping aliases. Name, CIDR, VPC, AZ, similarity, parent, order or singleton
scope alone never proves identity. For ambiguity list all plausible candidates with
fixed IDs, type, physical ID, Name and relevant settings, plus add and excluded. Explain
recommendations and uncertainty; do not hide candidates to fit a small question widget.
Ask one Resource at a time and accept a stable ID as free text when necessary.

- Same physical ID on IMPORT: propose refresh or excluded; do not duplicate-add.
- Different ID of the same IMPORT type: offer add, explicit replace target, or excluded.
- Existing IMPORT physical ID unknown: offer explicit bind to its fixed ID, add or excluded,
  showing duplicate risk. Unknown is not proof that acquisition is a new Resource.
- Same physical ID on CREATE: protect it; neither overwrite nor duplicate-add nor convert.
- Multiple matches: ask for missing facts. Never choose an overwrite target by similarity.
- No existing Resources: propose every managed addition, all captured values and planned
  fixed IDs. Distinguish an empty inventory from failed/unsupported acquisition.

Example: a subnet with Name/CIDR matching001 but physical ID unknown may recommend001
with an explicit bind risk. List002/003/004, new and excluded too. Do not call the Name/CIDR
match proof of identity.

The LLM accumulates actual answers by acquired record ID with action, fixed destination,
reason, basis and bind/replace before state. Echo each answer, then ask the next unanswered
record. Corrections replace only the named answer, retaining unaffected decisions while
invalidating its old Review/approval. Detect competing assignments to one Model ID.
Never default an unanswered record to add/excluded or publish on the Human's behalf.

Checkpoint partial answers outside the repo with model.importing.approval.checkpoint.
It validates answers but chooses no next question/default. Save checkpoint.json next to
the acquisition with the existing external-file API. Resume verifies session/baseline:

```console
python3 -B framework/scripts/model/cli.py import resume --environment <environment> --target <target> --service <service> --evidence <acquisition.json> --task-file tasks/<task-name>.md
```

Convert decided answers into selection.json resources/excluded/unreflected. Exclusions
have no action field. Explicitly retain Property omissions and unavailable values.
Unresolved whole records can appear diagnostically but cannot authorize publication.

Selection may also contain `limitations`, an explicit list of objects with exactly
record, property, reasonCode, treatment and reason. Present every unobservable/withheld/not_returned
Property, Mapping/API evidence, existing-value presence, proposed treatment, Before/After
handling and residual risk in the same full Review. `retain_existing` is only for unchanged
Rows of an existing IMPORT Resource; it never creates an AWS observation.
`omit_unobserved` is only for an absent optional Property of a new Resource. Required
Properties, existing Rows and Identity cannot be waived. Only confirmed unobservable, withheld or not_returned capture contracts qualify; local_metadata alone, AccessDenied and missing Getters
never qualify. Python rechecks each proposal against acquisition, Model and Mapping.

`not_returned` requires a successful Cloud Control Get whose Identifier agrees with
List/request and whose Properties primary identifier independently agrees. The entire
returned structure must match the supported provider schema, and only a final optional
Property may be absent. The Mapping/getter/path/identity proof is part of the private
acquisition; Selection cannot create it. Current support covers direct root Properties
without transforms. SDK/Adapter Getters, nested/array Paths, and ambiguous/unresolved
provider schema structures fail closed for retention. Identity, required Properties,
AccessDenied, failed retrieval and Mapping errors never qualify. Explicit Human consent
to the full bound Review remains required. Approved retention permits completion while
allPropertiesObserved remains false.

A limited inventory means complete enumeration/Identity with only evidenced property
limitations; it does not mean all values were observed. Failed, permission_denied,
unsupported and requires_filter remain unfinished. not_modelled is explicit scope exclusion,
not AWS-confirmed empty. QueuePolicy records retain unknown original grouping. For a
single-queue candidate, the Resource selection may explicitly contain
`structure: {"queues": ["<acquired Queue URL>"], "reason": "<Human structural decision>"}`.
Never infer or merge groups from identical policies; property limitations cannot resolve
structure. A multi-queue original grouping requires separate Human design input and is
not reconstructed by this inventory.

## Agent selection and source edits

Prepare ordinary properties under the returned external candidates directory, mirroring
model/environment/target/service.properties and all its parts. The repository is unchanged.
Retain canonical reference and placementName fields; never serialize runtime values.
Accumulate all selected Resources before the one service save. No per-Resource source save.

add uses new fixed Resource/Row IDs, shared typed logicalId/counters and IMPORT mode. refresh retains the
same physical identity. bind requires an existing IMPORT Resource with unknown previous
physical identity, a valid acquired identity and no other owner. replace requires a known,
different prior physical identity on the explicitly selected existing IMPORT Resource.
Bind/replace selection records include before.identity and the digest of the complete
model.operations.operation_values(before.authoritative, fixed_id). Never substitute the
runtime projection for that baseline. CREATE and duplicate physical identity are protected.

Preserve existing entry IDs/logicalIds, type/mode, cfn identity, parent relationships, placement,
Row ownership/Property and unacquired settings. Only captured values/observations may
change; keep native JSON types and array order. Add captured Rows where necessary without
reassigning old IDs. Nonselected Resources and service metadata remain unchanged.
There is no implicit delete, transfer, retarget, detach or CREATE conversion.

## Selected-resource references

References describe actual saved text, not regeneration instructions. Raw name uses the
producer's desired name; identifier uses its observed Row; display follows existing rules.
Do not use grouped KMS Key/Alias display as a raw name. Use declared consumerKey/pointer/
text/occurrence/kind/scope/fixed producer/format/Property/labelPolicy and context dependency.
Keep a fixed refid and all literal affixes. Preserve direct links as independent usages
when they disagree with metadata. Semantic mismatch is WARNING; malformed ownership,
position, JSON, I/O and scope remain errors.

Producers and incoming consumers are read-only. Bind/replace includes same-target incoming
impact in Review without calling a CREATE mutation guard. Do not edit/generate them or
add their Models to Allowed paths. A separate explicitly authorized operation is required
for any related reference repair.
