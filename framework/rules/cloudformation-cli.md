# Direct CLI deployment

## Direct AWS CLI deployment

### Method and local lifecycle

Select CLI explicitly before preparation; keep that choice on interruption/resume.
The LLM invokes AWS CLI directly through its execution tool, reads each JSON result
and chooses the next bounded operation. No Python subprocess wrapper, boto3/botocore
API, Controller, SDK Scheduler/Journal or shared AWS lock participates. Do not add
a shared backend/interface/state/lock or silently fall back to SDK. AWS CLI's own
bundled implementation does not authorize importing its Python internals.

New Deploys first use the Worktree Skill's Create and successful Python Setup; the returned root and Task ID are used throughout the Task. For Deploy-related Python commands, follow [Deploy local entry](../../.agents/skills/deploy/SKILL.md#local-entry). CLI AWS execution invokes AWS CLI directly and needs no Python SDK.
Existing non-AWS Model/generation/validation/Git utilities remain usable. CLI Task
completion uses the ordinary `task_contract.py --complete` local validator rather
than SDK local progress/final-save receipts. Task completion and any later Git integration are separate.
These local branches perform no AWS retrieval, submission, scheduling or recovery;
the LLM remains responsible for all AWS decisions and unsettled-request tracking.
Do not call SDK `sync`/`checkpoint`, manufacture SDK receipts, edit
lifecycle metadata or change the Task phase to complete CLI. SDK-bound lifecycle
state cannot be converted to CLI; preserve the original Task and request evidence.

### Preflight and fixed Snapshot

1. Confirm AWS CLI v2 availability and required command options using local help.
   Use the configured profile (omit only when genuinely unset), explicit target
   Region and expected execution account under project configuration. Verify STS;
   never change credentials after failure. A missing CLI/option or mismatched
   profile/account/Region stops before mutation.
2. Register/select the same infrastructure/deploy Task in the returned Worktree.
   Confirm allowed AWS actions, exact StackNames, Model/View output paths and
   destructive-change consent. Before fixing the Snapshot, record the following
   Task context from the configured target and verified STS response; Partition
   is the partition component of the caller ARN, not a guessed Region prefix.
   Local Model reference projection checks account/Region and uses this confirmed
   Partition without loading SDK endpoint metadata. Missing/mismatched fields stop.

   ```md
   - Deploy execution method: `cli`
   - CLI AWS account: `<verified-execution-account>`
   - CLI AWS region: `<configured-target-region>`
   - CLI AWS partition: `<verified-caller-arn-partition>`
   ```

   Resolve StackName/template/parameters/DeployOrder/
   MaxConcurrentStacks from authoritative stack properties, and verify generated
   stack-design equality. Do not infer these from filenames or generated labels.
3. Fix the start Snapshot: Task, project/target, desired Model/parts/references,
   stack inventory, IaC, parameters and declared artifact bytes/file sets. Retain
   a hash manifest and immutable execution copies outside the repository. Recheck
   against those inputs before every mutation and after any interruption; only
   authorized observation/View/status saves may differ. Preserve original hashes
   across those saves; changes or missing evidence stop, never silently rebaseline.
4. Decode templates/parameters with existing local, non-AWS utilities; check
   required/default/unknown parameters, Conditions, Model ownership and CREATE-only
   boundaries. ValidateTemplate does not validate supplied parameter values against
   all constraints or replace local Model/provider-schema/mapping checks. Review
   current scoped Stacks, resources, ChangeSets, Outputs and required Exports.
   UNKNOWN is not ABSENT. `REVIEW_IN_PROGRESS` requires ChangeSet inspection.
   Detect conflicting active/uncertain AWS operations before any new submission.

Examples below use shell arrays (bash/zsh). Replace every placeholder with confirmed
values; define the referenced IDs/paths/tokens only after the relevant checks. These
are individual LLM operations, not a script to run through unattended. Keep JSON
stdout, structured errors and exit status separate in private Task-local evidence
outside Git. Do not display secret parameters, credentials or sensitive Outputs.
For any failed direct AWS CLI call, keep its exit status and classify the captured stderr
offline with `python3 -B framework/scripts/utils/aws/diagnostics.py < "$aws_stderr"`.
Use its `code`, `failureCategory` and `classificationSource` to report the failure.

```sh
aws --version
deploy_context=(--profile '<configured-profile>' --region '<target-region>' --output json --no-cli-pager)
export AWS_CLI_ERROR_FORMAT=json
aws "${deploy_context[@]}" sts get-caller-identity
aws "${deploy_context[@]}" cloudformation describe-stacks --stack-name "$deploy_stack_name"
aws "${deploy_context[@]}" cloudformation list-change-sets --stack-name "$deploy_stack_name"
aws "${deploy_context[@]}" cloudformation list-stack-resources --stack-name "$deploy_stack_id"
```

Use automatic pagination for complete JSON inventories; never approve a truncated
Changes list, exports, resources or events. A missing/failed page stops dependent
decisions. Structured not-found for the exact identity may prove Stack absence;
AccessDenied, generic ValidationError, non-JSON errors and timeout cannot. Pace reads
within the existing API budgets (5 requests/s for scoped Stack/event/template/export
reads, 1 request/s for ListImports), including CLI pagination/retries. Do not infer
the SDK's in-process limiter protects direct CLI processes.

### Order, dependencies and S3 delivery

The LLM starts only the selected numeric DeployOrder group, ordered by StackName.
Only independent same-Order Stacks may overlap, with RUNNING no greater than
MaxConcurrentStacks; count existing accepted/uncertain requests against that limit.
Reuse a free slot within that group. A failed Stack permits independent same-Order
peers to continue but blocks dependent work and later Orders until required earlier
attempts succeed. On authority/scope/concurrency violation, stop new starts and
observe/drain active requests; do not abandon an accepted request. Serial execution
is safe when independence or capacity cannot be proved.

Resolve active `ImportValue` expressions with the local decoder and current
parameters/Conditions. Perform the AWS side of Export resolution directly: known
Producers use scoped DescribeStacks; unknown owners use only necessary complete
ListExports discovery followed by scoped owner confirmation. Check actual values,
owner StackId and success immediately before consumer Create and again at Execute.
No out-of-scope producer deploy, guessed export or unresolved Transform/Condition.
The SDK AWS-facing resolver is not a CLI backend.

Apply [S3 deployment artifacts](cloudformation-deploy.md#s3-deployment-artifacts) in full: same-Order artifact
delivery then necessary template delivery must finish before Create/Execute. Fixed
copies may replace only declared artifact keys/versions/URIs. Templates at most
51,200 bytes may be inline; larger ones through 1 MiB require the designed S3
destination. Validate and submit the exact same bytes or pinned URL. Never create
buckets/permissions or build artifacts implicitly.

For Artifact objects, directly inspect HeadBucket, GetBucketLocation, encryption,
key-specific policy and, when applicable, KMS DescribeKey against approved Model.
Stop for denied, unconfirmed, indeterminate or changed evidence. Template objects
retain the existing exception: no bucket Model/Region/encryption/policy/KMS preflight
and no SSE header. Both retain expected owner, checksum, size and version checks.
This is a template-only upload example after proving the key is absent; for an
Artifact add its exact designed SSE/KMS arguments. SHA256 is local hex for the key,
Base64 for the checksum. Do not use ETag as a SHA256 substitute.

```sh
aws "${deploy_context[@]}" s3api head-object --bucket "$deploy_bucket" --key "$deploy_key" --expected-bucket-owner "$deploy_account" --checksum-mode ENABLED
```

Only after confirming absence and recording the fixed delivery intent:

```sh
AWS_MAX_ATTEMPTS=1 aws "${deploy_context[@]}" s3api put-object --bucket "$deploy_bucket" --key "$deploy_key" --body "$deploy_copy" --if-none-match '*' --checksum-sha256 "$deploy_checksum_base64" --expected-bucket-owner "$deploy_account"
aws "${deploy_context[@]}" s3api head-object --bucket "$deploy_bucket" --key "$deploy_key" --expected-bucket-owner "$deploy_account" --checksum-mode ENABLED
```

Fresh HEAD must match checksum/size/required version and Artifact encryption before
Create and Execute, including after approval/resume. Match 412 with a fresh HEAD;
409/timeout require bounded reconciliation, never an unconditional overwrite. Do
not use an old version's HEAD to prove a versionless current-key consumer. Retain
the confirmed bucket/key/version/URL and input/copy hashes in private run evidence,
never Model authority. Stop if policy/encryption/object evidence changes.

### ChangeSet review and execution

For a proven absent Stack use CREATE; for an eligible existing Stack use UPDATE.
Pin StackId as soon as known. Preserve existing stack settings (including service
role, capabilities, tags and rollback settings); include only confirmed required
options. Never use IMPORT or `aws cloudformation deploy`, `create-stack` or
`update-stack` to bypass explicit ChangeSet review. Do not execute a block of
Create/Execute commands without examining the intervening responses.

For an inline template, after local validation and required delivery:

```sh
aws "${deploy_context[@]}" cloudformation validate-template --template-body "file://$deploy_template_copy"
```

Inspect the returned Parameters/Capabilities. For S3 use `--template-url` with the
verified pinned URL for both ValidateTemplate and Create instead of template-body.
Record the unique ChangeSet name, Create client token and exact request/input digest
before submitting. `$deploy_stack_selector` is the confirmed StackName only for a
new CREATE and the pinned StackId for an existing Stack. Append required confirmed
capabilities/role/tags only; do not add a blanket IAM capability.

```sh
AWS_MAX_ATTEMPTS=1 aws "${deploy_context[@]}" cloudformation create-change-set --stack-name "$deploy_stack_selector" --change-set-name "$deploy_change_set_name" --change-set-type "$deploy_change_set_type" --template-body "file://$deploy_template_copy" --parameters "file://$deploy_parameters_copy" --client-token "$deploy_create_token"
```

Inspect the returned StackId/ChangeSet Id; keep the original identities on a lost
response. Poll the same ID until ChangeSet creation settles, with bounded waits:

```sh
aws "${deploy_context[@]}" cloudformation describe-change-set --stack-name "$deploy_stack_id" --change-set-name "$deploy_change_set_id"
```

Review the full Changes and input identity; execution requires `CREATE_COMPLETE`
and `ExecutionStatus=AVAILABLE`. Under [Delete and replacement confirmation](cloudformation-deploy.md#delete-and-replacement-confirmation),
show every LogicalResourceId/ResourceType/PhysicalResourceId/Action/Replacement/
PolicyAction, full content digest and known data/access/availability impact. Obtain
Human approval for all unapproved Remove/Replacement=True/Conditional entries;
unknown actions stop, partial approval cannot execute. Ordinary non-destructive
changes do not require an additional uniform approval. No-change is accepted only
when exact AWS reason and fixed-input comparison prove it, not for arbitrary
`Status=FAILED` or an empty/incomplete Changes response.

Immediately before Execute, re-fetch that same complete ChangeSet and Stack,
compare all approved content, inputs/parameters and delivery/dependency evidence,
check current Task/target/account/Region/authority and absence of competing operations.
Expired/recreated/changed ChangeSets invalidate consent. Record the original Execute
ClientRequestToken and submission intent before sending; do not generate a new token
because a response was lost.

```sh
AWS_MAX_ATTEMPTS=1 aws "${deploy_context[@]}" cloudformation execute-change-set --stack-name "$deploy_stack_id" --change-set-name "$deploy_change_set_id" --client-request-token "$deploy_execute_token"
```

An exit 0/empty Execute response proves submission only. Inspect current StackStatus
and root events scoped by original StackId/token, not a name or status suffix alone:

```sh
aws "${deploy_context[@]}" cloudformation describe-stacks --stack-name "$deploy_stack_id"
aws "${deploy_context[@]}" cloudformation describe-stack-events --stack-name "$deploy_stack_id"
```

Report per-Stack SUCCESS/FAILED/BLOCKED/NOT_STARTED and current state separately.
Confirm this operation's terminal evidence and current Outputs/Exports before
success. CREATE_COMPLETE/UPDATE_COMPLETE predating Execute proves nothing about
this attempt. Rollback is a failed attempt; UPDATE_ROLLBACK_COMPLETE may permit a
later separately reviewed update, not automatic resubmission. ROLLBACK_COMPLETE,
UPDATE_ROLLBACK_FAILED and other failed states retain AWS restrictions. Stop on
failure requiring repair/Human action; do not delete, continue rollback, bootstrap,
initialize secrets or redeploy successful Stacks automatically. SDK runtime cleanup
is not available as a CLI recovery shortcut.

For interruption or post-execution work continue with [CLI recovery and observations](cloudformation-cli-recovery.md) under the same fixed method.
