# Machine-readable Service Model Rules

Model 更新時は **Change Validation のみ**実行する。Full Validation は Issue Scan や独立した明示的全量検証で使用し、更新の停止判定へ混入させない。変更した Resource / Property / Link と、それらが使用・破壊する参照契約を検証し、無関係な既存エラーを更新の停止理由にしない。読み取り依存先、検証対象、生成対象、Task の書き込み権限を区別する。

Start with Model authority below. Follow the selected workflow’s required sections at their linked destinations.

- For persisted inputs and grouping, use [Properties format](model-properties.md#properties-format) and [Grouping](model-properties.md#grouping).
- For acquired configuration, use [IMPORT configuration authority](model-import.md#import-configuration-authority). This reference grants no acquisition permission.
- For derived output, use [generation](model-display.md#properties-first-updates-and-display-generation) and the applicable [display rules](detailed-design.md#authoritative-sources-and-update-order).

## Model authority

[Service Model sources](model-templates.md) and [properties v2](../docs/model-format-2.md)
define the environment-specific properties authority. Each stored entrance and its parts
contain desired, display, observations and explicit reference meaning. project.json retains
topology/target/Region/profile authority. Runtime Property/comment are
derived and never editable source. Model is the single source of truth; Markdown and JSON
are generated views. Validate Model inputs against the authoritative Model contract,
Mapping, Catalog and Schema before rendering once. Validate generated views for
structure, links, artifacts and consistency, then save or compare them with existing
outputs using the existing generation comparison. Whole-model reverse projection
from Markdown is not required and must not be used as a publication gate.
The field/identity/display rules below apply to canonical Models, runtime projections and generated views according to their respective responsibilities.

Keep Resource relationships in existing formal references such as `$modelRef`. Do not
persist reference-derived generated ARNs as concrete values in Model authority or
`observed.*`; runtime projections never become authority. Human-specified external ARNs,
AWS managed-policy ARNs and formally acquired IMPORT values retain their existing
permission conditions; ARN-shaped text alone does not determine provenance or validity.
Generated Markdown/JSON Views may persist ARNs resolved from formal Model references,
including AWS-required IAM Policy JSON values. Their presence alone is not a storage-rule
violation. Markdown retains existing Resource links/display names rather than requiring
literal ARN display. Preserve `HIDDEN_PROPERTIES` Model exclusions and identifier-row
display restrictions. Never guess unresolved ARNs; retain existing PENDING_DEPLOY and
reference-resolution failure controls. Do not display or save passwords, secrets, tokens,
or credentials in Models or generated Views.

If updating the model fails, do not update Markdown/JSON. The model is authoritative for design values, names, and descriptions.

- Follow [Topology](project-configuration.md#topology) for target directories.
- Place human-readable current designs in `docs/designs/<environment>/<target-directory>/`.
- Store authority in `model/<environment>/<target-directory>/<service-id>.properties` and its indexed parts. Alias takes precedence over awsAccountId; execution account is not a path identifier. Every environment has explicit values.
- CloudFormation stack detailed designs retain each stack's name, template filename, parameter filename, and positive integer `deployOrder` in `desired.stack.*` of `cloudformation-stacks.properties`, and target policy in `desired.deployment.maxConcurrentStacks` (integer 1 or greater). Generate Markdown with the same stem. `DeployOrder` is a formal design value for each stack instance, not template identity or a dependency field. Do not add policy to `project.json`. Generate listing `No.` and retain `Comment` in `display.stack.*.comment`. Stack execution state is kept in existing execution management and current AWS state is retrieved when needed; it is never saved in the Stack Model.
- S3 placement may explicitly approve delegation to bucket default encryption using model-only `desired.resource.<id>.deploymentEncryption=default` on `S3.Bucket`. No other value/resource type is permitted. Omission means explicit encryption headers derived from the selected formal BucketEncryption rows; it never means approval to delegate. Retain confirmed default SSEAlgorithm and, for SSE-KMS, KMSMasterKeyID rows in either mode. Validate this approval directly in the authoritative Model, like model-only CFn identity; do not infer it from Markdown, policy, missing rows, or AWS settings.
- Catalog properties are authoritative for selectable items; model properties are authoritative for desired and observed values. Detailed-design Markdown contains generated displays, including folded JSON.
- Codex saves confirmed designs in environment-specific properties first through the shared Task-authorized Model APIs. Human properties edits are design inputs. Model saving, View generation and final Validation have separate responsibilities: managed ordinary Model-only corrections use `sync-model.py --write` for generation and Worktree finalize for final candidate Change Validation; standalone Design Tasks use the integrated `blueprint-loop.py --mode task --write --task-file tasks/<task-name>.md`. Neither generation path overwrites the Model.
- Generated View publication is restricted to design Markdown and JSON paths; Model authority is saved only through the Task-authorized edit APIs.
- Fail the local loop for Markdown/Model mismatches. Normal pending deployment uses the existing PENDING_DEPLOY projection to finish required generation, comparison and validation; an unresolved required comparison is a reasoned FAIL.
- Ordinary saves validate the corrected Model and affected consumers through the common candidate guard. Do not require the old Model to load or preserve its fields. Missing/ambiguous final reference targets and invalid reference types/Properties block final save/completion/integration; pending observations and saved-text differences remain diagnostics. Dedicated operation leaves may save intermediate sources, but their parent must pass final candidate validation.
- After saving authoritative Model inputs, design tasks generate detailed-design Markdown in the same coherent logical change. When selected existing resources were retrieved read-only, also generate required non-ARN current identifiers in `observed.*`.
- Follow [observed-values](observed-values.md) for current identifier update conditions and propagation.
- The infrastructure `update` phase treats human-changed authoritative service Model inputs as immutable inputs and generates Markdown before deployment. Update observed identifiers and regenerate Markdown only after successful AWS mutations.
- `framework/rules/detailed-design.md` is authoritative for Markdown structure, service grouping, and generated identifier rows.

## Service display inputs

- Derive the `IAM.Role` display name only from confirmed desired rows of formal `IAM.Role.RoleName`, and use it in listings, detail headings, and reference links. Require exactly 1 RoleName row and reject missing, duplicate, empty, or unconfirmed values. Do not substitute Name tags or `display.resource.*.label`; retain internal logical IDs and policy artifact naming.
- Use `## リソース一覧` and `## リソース詳細` as display section boundaries, and generate No. Listing Comments are authoritative in `display.resource.<番号>.comment`; Stack listing Comments are authoritative in `display.stack.<番号>.comment`. Do not treat them as AWS properties. H3 resource headings under the detail section retain display names; identify internal logical IDs from hidden `resource-logical-id` metadata immediately before anchors. For existing formats without markers, the heading identifier can be read as internal identity. Do not output hidden markers to notes or properties; exclude H4 policy tables as derived displays. Do not change resource numbers, anchors, logical IDs, or desired/observed values through heading hierarchy changes alone.

- Retain Name tags for `EC2.VPCEndpoint`/`EC2.Instance` in desired rows using each resource type's formal `Tags[].Key=Name` and corresponding `Tags[].Value`. Do not add design-only `.Name`. Name tags are mandatory for CREATE; reject case differences, missing Values, empty or unconfirmed values, and do not substitute display labels. Listings, headings and ordinary reference link labels use that Value; anchors retain their saved values; retain internal logical IDs in hidden metadata and the separation of existing desired logical references/observed IDs for identifier references. Retain VPC/Subnet/RouteTable/Flow Log .Name displays.

- Retain Security Groups and their Ingress/Egress in `security-group.properties`, and generate `security-group.md`. Use `security-group` for service metadata and anchor prefixes. Do not mix other EC2 resources into this model.
- Retain ConfigurationRecorder RoleName displays and save KDF BucketARN/RoleARN references as typed `$modelRef` nodes; Markdown displays confirmed names of referenced resources. If a referenced IAM role name starts with `AWSService` (example: `AWSServiceRoleForConfig`), do not require an IAM Role design or link; retain the role name literal in the formal ARN property's desired value. Do not change formal ARN properties to name properties or save derived ARNs in Model authority; retain Resource links/names in these Markdown displays. Separate KDF KeyARN into a logical reference to the actual KMS Key in desired and the displayed KeyId/PENDING_DEPLOY in observed according to existing identifier reference rules.

For `Config.ConfigurationRecorder.RoleARN`, an IMPORT resource may retain an acquired,
valid IAM Role ARN with its full partition, account ID, path and role name. Display
that value as `RoleARN`. IAM Role links and permitted `AWSService...` names retain
`RoleName`. CREATE still requires an IAM Role link or permitted service-role name;
direct ARN strings remain forbidden. Determine mode from the authoritative resource,
never from the value's ARN shape. IMPORT literal parameter formatting affects only
the generated display, with one pair of backticks; editing expansion and stored
saved desired values stay unchanged.

## Resource management mode

- Allow only `desired.resource.<nnn>.resourceMode=CREATE` or `IMPORT` for resource-level framework metadata. Reject empty values, alternative spellings, and unknown values. Treat existing resources without a specification as CREATE; do not infer conversion to IMPORT. Explicitly specify the category in new designs.
- CREATE covers new creation and IaC generation based on the framework, retaining existing naming conventions and mandatory Name policy. Do not change to IMPORT merely by retrieving current values after creation.
- IMPORT is the category for incorporating existing resources into design management; retain retrieved, selected actual/current configurations in `desired.row.*` and required actual current identifiers (including acquired non-secret ARNs) in `observed.row.*`. Do not change AWS resources; exclude them from IaC generation. This is not CloudFormation Resource Import/Terraform import.
- Categories are not provenance such as creator, administrator, or externally created status. Retain the contract prohibiting saving provenance.
- Exempt IMPORT from framework-specific naming conventions, coverage, and mandatory Name tags, and retain existing names, configurations, and presence/absence of Name tags. Do not rename, add/change tags, or fill values. Retain provider schema, catalog, row structure, reference, and confirmed-value validation.
- When an IMPORT name property is provider-optional and unselected, its same-resource confirmed `display.resource.<nnn>.label` may supply the display name. Match resourceType/logicalId and hidden identity to that authoritative resource. Selected valid names take precedence; selected empty, unconfirmed or invalid names and missing required properties cannot use this fallback. Retain IAM RoleName, CodeBuild Name, CREATE naming and Name-tag requirements. This does not expand type-only display or generate AWS properties, tags, IDs or ARNs from labels; preserve saved anchors.
- Retain existing VPC/Subnet/RouteTable/Flow Log Name tags in the existing `.Name` and Endpoint/Instance tags in formal Tags rows. For IMPORT without a Name tag, omit that row. Use human-confirmed `display.resource.<nnn>.label` for display only when needed; do not copy it into AWS properties or tags. A single resource of the above 6 types named only by Name tags may use the existing type-name display if no label exists either.
- Retain resourceMode only in authoritative properties; do not generate `resource-mode` comments in Markdown. Ordinary display validation references the same service model by logicalId to obtain the CREATE/IMPORT validation category. Do not mix it into AWS property tables or desired.note. Specify identified grouped children independently using their own logicalIds too. Inline configurations without identity follow their containing resource's category; if a separate category is needed, stop without inferring it.

## Reference diagnostics

Reference existence, changed targets, unresolved/cyclic/ambiguous references, type or
label mismatches and surviving links are WARNING diagnostics in read-only analysis.
Final candidates must resolve Resource/Stack/Model targets and match producer types and
Properties. Missing/ambiguous targets, including surviving links to deleted Resources,
fail ordinary saves, Task completion and integration. Saved name/identifier text differences
and pending observations remain warnings. The old Model is never subject to this final gate.
The LLM uses warning locations and authoritative sources to repair what it can determine
within the authorized scope; ask the Human about undetermined repairs. Repair, warning
acknowledgement and Issue migration do not gate read-only analysis or intermediate leaves.
The final candidate guard still rejects invalid reference targets/types before completion. Do not infer targets or values, add a force/allow-warning flag, or expand authority.

Validate final syntax and Resource/Row/Instance IDs; retain operation targets and non-reference literals in dedicated operations,
observed/acquired values, JSON structure/types, I/O, Task scope, input snapshots and
publication locks mandatory. Compare every JSON leaf and literal prefix/suffix even when
another reference is unresolved. Use typed ReferenceResolutionError at semantic resolution
boundaries; never downgrade generic ValueError/OSError or classify by a reference keyword.

Report stable code/message, known producer/consumer IDs, source line, Model key/Property,
JSON pointer, raw expression, resolution state and known current/previous value. Unknown
values remain unknown. JSON CLI carries warnings in stdout JSON; normal CLI emits WARNING.
Warnings alone exit zero and recur until resolved. Reference analysis returns references,
warnings and complete; incomplete analysis is not proof of no references. Use existing
before/after snapshots to diagnose removed IDs and anchors.

Generate and save Views that can be produced. Model validation and View generation have
separate results: PENDING_DEPLOY is a proven deployment state independent of Validation status. A valid
pending reference does not fail Model validation; validate its target, type and attribute
and execute every independent mandatory Model check. Distinguish unresolved references
from proven pending deployment and reject invalid candidate references. A genuinely
interrupted or unexecuted mandatory check is FAIL with its concrete cause and blocks completion.

When a View requires a normally pending physical value, use the existing PENDING_DEPLOY
projection and finish required generation, comparison and Policy validation. Preserve
pending diagnostics. Retained or not-generated Views do not prove completion. Actual
projection failures, invalid references and interrupted or unexecuted mandatory checks
remain reasoned FAILs and block completion. Do not cache incomplete results.

## IMPORT configuration authority

Read [IMPORT configuration authority](model-import.md#import-configuration-authority).

## Policy derived views

Read [Policy derived views](model-display.md#policy-derived-views).

## CloudFormation deployment policy

Read [CloudFormation deployment policy](model-display.md#cloudformation-deployment-policy).

### Resource-level CloudFormation identity

Read [Resource-level CloudFormation identity](model-display.md#resource-level-cloudformation-identity).

## Properties-first updates and display generation

Read [Properties-first updates and display generation](model-display.md#properties-first-updates-and-display-generation).

## Formal properties and display verification

Read [Formal properties and display verification](model-display.md#formal-properties-and-display-verification).

## Properties format

Read [Properties format](model-properties.md#properties-format).

### File size and service index

Read [File size and service index](model-properties.md#file-size-and-service-index).

## API-backed resources

Read [API-backed resources](model-properties.md#api-backed-resources).

## Grouping

Read [Grouping](model-properties.md#grouping).

## RotationSchedule grouped identity

Read [RotationSchedule grouped identity](model-properties.md#rotationschedule-grouped-identity).

## CloudFormation S3配置

Read [CloudFormation S3配置](model-properties.md#cloudformation-s3配置).

## Narrow DNS and IMPORT preparation references

Route53 CNAME ResourceRecords may retain a desired logical Interface Endpoint link and
its observed DNS value. Validate the DNS against the linked same-target Endpoint
Id and ServiceName; ordinary Endpoint identifier references retain their checks.
Explain the Endpoint with its confirmed Name tag link, separately from the DNS value.

For IMPORT preparation only, Config.ConfigurationRecorder.RoleARN and Firehose
S3DestinationConfiguration BucketARN and RoleARN may use the exact literal `Pending` for unconfirmed references. Do not save dummy ARNs
as observed. CREATE requires normal references; confirmed references, arbitrary ARN
literals and broken links retain normal validation. AWS_OWNED_CMK requires no KeyARN.

## Compact source fields

Observed property/comment are derived from desired metadata; only actual observed
values persist in the same properties. An absent observed.value key means unobserved;
empty string and PENDING_DEPLOY remain distinct. Fixed IDs, composition, placementName
and reference meaning stay explicit. Do not save derived metadata or runtime projections. See [Model source contract](model-templates.md#observations-and-fixed-identities).
