# Direct CLI recovery and observations

## Interruption and independent recovery

Retain Task-local input manifest, original request arguments/digests, StackId,
ChangeSet name/ID, Create/Execute tokens, reviewed contents/consent and raw AWS
responses privately outside Git. These are CLI evidence, not SDK Journal/progress
or new cross-method coordination. Never persist credentials or secret values.

On resume recheck fixed inputs and caller context, then directly read StackStatus,
ChangeSet Status/ExecutionStatus, complete root Stack Events and matching
ClientRequestToken, plus any unfinished operation. For a lost Create response,
inspect the original unique ChangeSet name and Stack, rather than create another.
For a lost Execute response, reconcile the original ChangeSet and original token
events before considering anything else. IN_PROGRESS means observe, not resend.
An old COMPLETE, AVAILABLE, ChangeSetNotFound, timeout or absence of an event alone
does not settle an uncertain submission. Missing identity/evidence, incomplete
reads, a replaced Stack or uncertain outcome stops new mutation and retains tracking.
Never unconditionally reissue the change or recover via SDK Journal/Controller.

Concurrent SDK/CLI mutations of the same Stack are outside the guarantee; there is
no shared lock. Detect a competing active ChangeSet execution/Stack operation,
unexpected identity/content or token events and stop new CLI mutations. Drain only
requests proven to be this Task's. Absence of visible conflict is not atomic exclusion.

## Observations, validation and publication

Keep AWS result, current Stack, Model save, View generation, Snapshot Validation,
Git publication and Task status independent. A successful AWS deploy cannot turn
missing/failed local work into PASS; a failed attempt may have a consistent saved
Snapshot. Active/uncertain requests retain tracking and prevent Task completion.

Direct CLI DescribeStacks/ListStackResources and needed scoped resource reads
collect verified Outputs, PhysicalResourceId or scoped read-only API observations under existing observation rules. Match explicit
cfn-logicalId, formal types, active Conditions and Rows. Use only identity-verified acquisition sources; hidden/generated ARNs, IMPORT identities and secrets are
not persisted. Confirmed uncreated/deleted uses PENDING_DEPLOY; unavailable means
remove the old observed Row value, never UNKNOWN/lastKnownValue. Retain/DELETE_SKIPPED
does not prove destruction. Account for every required resource/Row and incoming
reference before saving; stop for ambiguous or out-of-scope writes.

Existing non-AWS functions `model.observed.observed_outputs` and
`publish_observed_candidates` can prepare/publish the exact observed-only candidate
with fixed input bytes, explicit Row allowlist and the real Task/publication guard.
Do not replace them with direct properties writes. They are local Model utilities,
not an AWS executor. Generate affected Views through `sync-model.py`; run the
existing scoped Snapshot/Task validator and task loop as required by Validation
policy. Preserve Desired/reference/placement metadata, unknown absence and permitted
bytes; never save runtime projections as authority. A generation failure retains
the Model and successful Views and blocks completion for stale required Views.

After the LLM confirms all AWS requests settled and every required observation,
View and scoped task-loop check succeeded, complete through the local Task validator:

```sh
python -B framework/scripts/task_contract.py --task-file tasks/<task-id>.md --complete
```

The CLI completion branch uses its selected local Task and scoped Model/View
validation. An SDK-bound Task cannot switch methods. While AWS is active or uncertain
or approval is pending, keep tracking the original request. Local Python validation
does not establish AWS success or settle CLI requests. Report AWS, Model, Views,
Validation and Task status separately. Do not use SDK sync or progress for CLI recovery.

AWS command arguments follow the official CLI references for
[CreateChangeSet](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/create-change-set.html),
[DescribeChangeSet](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/describe-change-set.html),
[ExecuteChangeSet](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/execute-change-set.html),
[PutObject](https://docs.aws.amazon.com/cli/latest/reference/s3api/put-object.html) and
[HeadObject](https://docs.aws.amazon.com/cli/latest/reference/s3api/head-object.html).
