# CloudFormation Rules

- Follow [Credentials and account](project-configuration.md#credentials-and-account) for account/profile/target selection.

The selected workflow determines which sections apply. For a linked section read its full text at the destination. Reuse it for any repeated reference to the same section.

| Operation | Applicable procedures |
| --- | --- |
| Implement | [Templates and dependencies](cloudformation-implementation.md#template-implementation) and [local checks](cloudformation-deploy.md#local-implementation-validation) |
| Deploy or infrastructure update | [Validation and safeguards](cloudformation-deploy.md#validation-and-execution) plus the selected method below |
| SDK | [Controller, timing and correction](cloudformation-controller.md) |
| Explicit direct CLI | [CLI lifecycle](cloudformation-cli.md) and [recovery and publication](cloudformation-cli-recovery.md) |
| Explicit destroy | [Stack removal](cloudformation-destroy.md) |

These links grant no execution authority. Keep the original method on resume.

## Common rules

- Create, change, and execute CloudFormation only in `infrastructure` tasks.
- Infrastructure task design inputs are approved authoritative model properties entries and required parts/referenced models. Obtain design values from `desired.row.*`, JSON bodies from `desired.row.*.document`, identity/references from metadata such as `desired.resource.*`, and current non-ARN identifiers from `observed.*`. In ordinary deploy, do not additionally read generated service Markdown/service-owned JSON bodies. Resolve saved Markdown Resource links using the common Model resolver and consumer scope; stop for unknown, unmatched, or ambiguous mappings, without generated Markdown body fallback.
- Retain generated artifact existence verification, existing hash monitoring, generated artifact validation by sync-model/local loop, and stop conditions. For explicit display defect/mismatch investigation, only necessary corresponding portions may be read. Classify mismatches using [Deploy failure and runtime recovery](cloudformation-deploy.md#deploy-failure-and-runtime-recovery). Do not change intended design.
- If intended design changes are needed, stop without filling values and report that a separate `design` task is required.
- Use only when the active project and target environment/target directory select CloudFormation.
- Do not interpret disappeared/renamed StackNames in design as existing stack deletion/rename. Decide ending management/deletion under a separate authorized scope with explicit targets/impacts; do not implicitly include it in current deploy/update.
- Manage 1 environment/AWS account with only 1 IaC engine, consistent across aliases sharing an AWS account ID. Also keep engines consistent across targets sharing environment/execution account.
- `AWS::AccountId` used to evaluate local/deploy Conditions, ImportValue, artifact references, and Outputs uses the execution account. Use independent explicit parameters when passing `awsAccountId` into resource names, etc.; do not substitute native pseudo parameters. Actual stack/resource owning accounts are determined by AWS execution destinations.

## Template implementation

Read [Template implementation](cloudformation-implementation.md#template-implementation).

## Standalone IAM Role stacks

Read [Standalone IAM Role stacks](cloudformation-implementation.md#standalone-iam-role-stacks).

## Security Group cycle rules

Read [Security Group cycle rules](cloudformation-implementation.md#security-group-cycle-rules).

## Static Parameter Export

Read [Static Parameter Export](cloudformation-implementation.md#static-parameter-export).

## KMS Key and Alias

Read [KMS Key and Alias](cloudformation-implementation.md#kms-key-and-alias).

## Environment composition and selection

Read [Environment composition and selection](cloudformation-implementation.md#environment-composition-and-selection).

## Cross-stack references

Read [Cross-stack references](cloudformation-implementation.md#cross-stack-references).

## AWS execution context

- Preflight and controllers automatically use target `awsProfile` if present. Pass the same `--profile` and target region to direct AWS CLI too (including validate-template, list/get/describe, and observed value retrieval). Reject explicit profiles differing from settings before execution; do not fall back to another profile after authentication failure.
- Before deploy, match target account/region stacks read-only and confirm designed stack existence, states, parameters, and resource ownership. Distinguish undesigned stacks, same-named stacks differing from design, and designed stacks absent from AWS; do not automatically adopt/change/delete undesigned stacks. Retrieve current stack status from AWS when needed and retain execution state in the existing execution management, not the Stack Model.
- Framework SDK controllers perform authorized operations through `utils/aws/`. In the explicitly selected CLI method, the LLM performs authorized AWS operations directly through AWS CLI under [Direct AWS CLI deployment](cloudformation-cli.md#direct-aws-cli-deployment); do not route that method through a Python Controller or SDK.

## Design coverage and CloudFormation support

- Detailed designs/models also contain CFn-unsupported resources. Resolve formal CFn types for every implementation target resource type with `python framework/scripts/design_catalog.py --cloudformation-type <catalog-resource-type>`. Unknown types or `cloudFormationType: null` are failures; do not invent `AWS::` types merely by resource type string replacement.
- `Macie.Session` uses existing CFn schemas. Treat `Macie.ClassificationJob` as CFn-unsupported; do not include it in CFn templates, Outputs, or `!Ref`.
- `QuickSight.Group` resolves to `AWS::QuickSight::Group`. Retain API Model identity `AwsAccountId`, but implement only `GroupName`, `Namespace` and optional `Description`; CFn uses the execution account. Expose `Arn` and `PrincipalId` through `!GetAtt` when needed; retain hidden-ARN Model rules. The pinned Group provider schema comes from the official `us-east-1` archive because it was absent from the `ap-northeast-1` archive on 2026-11-03. This type mapping does not prove regional availability; confirm the deployment region supports it before deployment.
- If the active task specifies only CFn-supported scope, implement that scope and finish. If API-only resources are requested for implementation, explicitly state them as unimplemented; do not silently narrow scope or call the request complete. Do not automatically add Custom Resources or other engines.
- Even if CFn resources need API resource identifiers, do not generate fictitious `!Ref`. Without approved external input handoff design, report missing dependencies and stop. Do not infer implementation methods from link display current IDs.

## Resource mode boundary

- Only authoritative model resourceMode=CREATE (including unspecified mode) is generated for CloudFormation. Retain IMPORT in detailed designs/properties, outside IaC generation, without AWS resource changes. Do not generate IMPORT in `Resources`. Do not create/execute CloudFormation Resource Import or Import change sets, or migrate existing resources to Stack management.
- IMPORT is a framework design management classification, not CloudFormation import functionality. Do not correct values to framework naming or add/change Name tags.
- Resource implementation, logical ID mappings, identifier references, and Outputs/output generation in this rule apply only to CREATE. Grouped children with independent identities are classified by their own resourceMode. Inline settings follow the containing resource's classification.
- For CREATE references to IMPORT, do not generate fictitious resource references. Without an existing approved handoff design, report what is missing and stop; do not design new external input mechanisms. Do not change external stacks/states owning IMPORT.
- Do not interpret switching already IaC-managed resources to IMPORT as authorization to automatically delete them from templates/configurations or release management. Report impacts and stop when detected.

## Validation and execution

Read [Validation and execution](cloudformation-deploy.md#validation-and-execution).

### Local implementation validation

Read [Local implementation validation](cloudformation-deploy.md#local-implementation-validation).

### Deployment validation and execution

Read [Deployment validation and execution](cloudformation-deploy.md#deployment-validation-and-execution).

### Infrastructure update execution

Read [Infrastructure update execution](cloudformation-deploy.md#infrastructure-update-execution).

## Deploy failure and runtime recovery

Read [Deploy failure and runtime recovery](cloudformation-deploy.md#deploy-failure-and-runtime-recovery).

## Delete and replacement confirmation

Read [Delete and replacement confirmation](cloudformation-deploy.md#delete-and-replacement-confirmation).

## S3 deployment artifacts

Read [S3 deployment artifacts](cloudformation-deploy.md#s3-deployment-artifacts).

### Artifact declarations

Read [Artifact declarations](cloudformation-deploy.md#artifact-declarations).

### Artifact execution

Read [Artifact execution](cloudformation-deploy.md#artifact-execution).

## Direct AWS CLI deployment

Read [Direct AWS CLI deployment](cloudformation-cli.md#direct-aws-cli-deployment).

### Method and local lifecycle

Read [Method and local lifecycle](cloudformation-cli.md#method-and-local-lifecycle).

### Preflight and fixed Snapshot

Read [Preflight and fixed Snapshot](cloudformation-cli.md#preflight-and-fixed-snapshot).

### Order, dependencies and S3 delivery

Read [Order, dependencies and S3 delivery](cloudformation-cli.md#order-dependencies-and-s3-delivery).

### ChangeSet review and execution

Read [ChangeSet review and execution](cloudformation-cli.md#changeset-review-and-execution).

### Interruption and independent recovery

Read [Interruption and independent recovery](cloudformation-cli-recovery.md#interruption-and-independent-recovery).

### Observations, validation and publication

Read [Observations, validation and publication](cloudformation-cli-recovery.md#observations-validation-and-publication).

## Independent controller runs and execution timing

Read [Independent controller runs and execution timing](cloudformation-controller.md#independent-controller-runs-and-execution-timing).

### LLM-controlled short operations

Read [LLM-controlled short operations](cloudformation-controller.md#llm-controlled-short-operations).

### Explicit operations

Read [Explicit operations](cloudformation-controller.md#explicit-operations).

### Local Deploy completion

Read [Local Deploy completion](cloudformation-controller.md#local-deploy-completion).

### Deploy contract correction

Read [Deploy contract correction](cloudformation-controller.md#deploy-contract-correction).

### Deployment execution

Read [Deployment execution](cloudformation-controller.md#deployment-execution).

## Explicit Stack destroy

Read [Explicit Stack destroy](cloudformation-destroy.md#explicit-stack-destroy).

## Scoped CloudFormation reference reads

Deploy delivery, Create and Execute use independent verification boundaries; acquired AWS responses never cross them. Same-boundary Producer reads are shared. Unfinished-operation independence retains the existing Producer→Consumer graph, seeded by scoped Stack Outputs, saved delivery imports and current planned imports. ListImports reads only Exports owned by reached Stacks; shared Producers alone do not create a conflict. Cycles/diamonds are deduplicated; absent, incomplete or changed proof blocks.

DescribeStacks/DescribeStackEvents/GetTemplate/ListExports are limited to 5 req/s and ListImports to 1 req/s per execution Account/Region/API across all Threads and profiles in the process. The common SDK read controller accounts for every page and retry, retries only Throttling with exponential backoff and jitter, and shares the operation deadline. Controlled read SDK clients use one transport attempt; mutation SDK clients use standard retries with up to two total attempts. The slot remains held through transport completion to prevent delayed requests bunching together. Other processes are outside this budget.

Destroy preflight validates scoped StackIds/Outputs and records exportNames; dependency snapshots use those names/owners, never ListExports. Resume compares saved Export ownership/names with fresh scoped Outputs before targeted ListImports. Unknown or changed evidence stops deletion; order, approval and out-of-scope importer guards remain required. Destroy SDK reads use the same in-process Account/Region/API budgets and common retry control. DescribeStackEvents requests each page with a shared deadline until the root DELETE_IN_PROGRESS event or the end, rejecting invalid continuation tokens.

### Explicit final sync candidate

Use CloudFormation `--action sync --final` only when the LLM ends the Task. The full
`--stack` selection matches Task scope; `--sync-stack` selects observations needed now
and may be omitted when all required observations are saved. Ordinary sync retains
running. Final sync validates the local Model, Views and Task Acceptance before setting
Task completed. Validation failure retains the running Task, saved Model and successfully
generated Views. A settled failed AWS attempt remains Deploy FAIL.

`--action checkpoint` resumes an already saved local sync, including its final intent,
without another `--final`, new AWS execution or fresh observation. Keep its saved scope
and intent. It is local save recovery, not a Git checkpoint. Git integration is separate
from local Task completion. Retain current Task request identity and evidence; never
blindly resend an uncertain AWS request.

## DeployOrder selection and synchronization scope

Read [DeployOrder selection and synchronization scope](cloudformation-deploy.md#deployorder-selection-and-synchronization-scope).
