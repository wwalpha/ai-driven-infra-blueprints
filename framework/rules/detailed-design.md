# Detailed Design Rules

Model is the single source of truth; Markdown and JSON are generated views.
Validate Model contracts, Mapping, Catalog and Schema before generation. Validate
view structure, links, artifacts and consistency using existing validators, and
compare saved files with generated candidates. Whole-model reverse projection from
Markdown must not be a publication gate. Retain local table normalization and
selected-row consumption checks, including intentional aggregation and hidden rows.

- Follow [Credentials and account](project-configuration.md#credentials-and-account) for account/profile/target selection.


For requested display work follow the relevant sections in [table and link rules](detailed-design-tables.md).
The [resource-detail index](detailed-design-tables.md#resource-detail-table) selects the applicable [resource-specific rules](detailed-design-resources.md#resource-specific-detail-rules).
Keep the original scope and read the linked section whenever the workflow names a heading below.

## Authoritative sources and update order

[Model authority](model-information.md#model-authority) and [Properties-first updates and display generation](model-display.md#properties-first-updates-and-display-generation) are authoritative.

## Task boundary

Follow [Task boundary in task-contract](task-contract.md#task-boundary).

## Resource management mode

Use `desired.resource.<nnn>.resourceMode=CREATE|IMPORT` in `model-information.md`. Unspecified values mean CREATE. Retain actual design values for both CREATE/IMPORT in the same detail tables. Retain resourceMode only in framework metadata of authoritative properties. Do not generate resource-mode/resource-entry comments in Markdown; display validation references Model categories and numbers by logicalId. Do not include them in AWS property tables.

IMPORT retrieves selected AWS actual/current configurations through authorized read-only retrieval and retains them in properties and detailed designs. Save names/values as-is even if they differ from framework naming conventions; do not change AWS resources or include them in IaC generation. This is separate from CloudFormation Resource Import/Terraform import; do not save provenance.

Apply the following mandatory Name policy and naming patterns only to CREATE. If IMPORT has no Name tag, omit rows without making this a blocker or creating tags/provisional values. Display existing names when present; for VPC/Subnet/RouteTable/Flow Log/VPCEndpoint/Instance named by Name tags without names, use human-confirmed display labels or type-name displays for single resources of a type. Do not copy display labels into AWS properties. Retain internal logical IDs, anchors, row order, schema, and reference validation.

## Policy account selection

- Follow [Credentials and account](project-configuration.md#credentials-and-account) for common account selection. The following are policy-specific application examples and validation.
- In VPC Flow Logs trust policies, use the execution account for both `aws:SourceAccount` and account portions of `aws:SourceArn`. For example, if the execution account is `222222222222` and region is `ap-northeast-1`, these are `222222222222` and `arn:aws:ec2:ap-northeast-1:222222222222:vpc-flow-log/*`, respectively. These match Flow Log owning accounts and ARNs ([official AWS specification](https://docs.aws.amazon.com/vpc/latest/userguide/flow-logs-iam-role.html)).
- Match accounts in trust/permissions policy Conditions, `Resource` ARNs, and `Principal` to actual referenced owning/source accounts. Retain accounts of human-explicit cross-account references; do not batch-replace numbers or ARNs in policies. Stop without inferring values if references are unconfirmed.
- In `KeyPolicy` for KMS Keys to CREATE in the same target, use the execution account for both account Principal `arn:aws:iam::<account>:root` enabling IAM permissions and the same target's Macie service-linked role `arn:aws:iam::<account>:role/aws-service-role/macie.amazonaws.com/AWSServiceRoleForAmazonMacie`. If `awsAccountId=111111111111` and `awsExecutionAccountId=222222222222`, account portions of both ARNs are `222222222222`. `Resource: "*"` represents that KMS Key; do not replace it with an account ID ([official KMS specification](https://docs.aws.amazon.com/kms/latest/developerguide/key-policy-default.html), [official Macie specification](https://docs.aws.amazon.com/macie/latest/user/discovery-supported-encryption-types.html)).
- Validate root/Macie role AWS Principals in KMS KeyPolicy Allow Statements from authoritative models before generation and in local loops, whether strings or arrays. If humans explicitly specify Principals differing from execution accounts as cross-account permissions, write connection purposes and `cross-account:<完全なPrincipal ARN>` separated by whitespace in those policy rows' existing `comment`. Exempt only those exact-match Principals; do not interpret explanations containing only account numbers, specifications of other ARNs, or ARN presence itself as cross-account approval. Stop without changing values if unconfirmed. Do not apply this CREATE matching to IMPORT retrieved policies or other Principal types.
- Save policies confirmed in design tasks to authoritative model documents and generate JSON/Markdown. If infrastructure tasks detect mismatches between approved models and execution accounts, report target policies and missing design corrections and stop without implicitly editing models.

## Existing resource configuration

Only when chatbots specify retrieval of current values of existing AWS resources may Codex `design` tasks perform the following.

- Limit retrieval to target AWS services, catalog resource types, and properties confirmed by chatbots. Include detailed-design-only `.Name` properties for `EC2.VPC`, `EC2.Subnet`, `EC2.RouteTable`, and `EC2.FlowLog`, and formal mandatory Name tag `Tags[].Key` and `Tags[].Value` for `EC2.VPCEndpoint`/`EC2.Instance`; do not automatically extend scope to other services, unselected properties of the same resource types, or properties absent from materials.
- Before repository changes, validate `project.json` targets, credential caller accounts, and regions through read-only preflight.
- If target `awsProfile` is configured, use it for preflight and all existing-resource retrieval. Explicitly specify the same `--profile` and target region for AWS CLI, and profile/region for SDKs. Reject explicit profiles differing from configuration; use existing explicit profiles/default credential chains only when unset.
- Prefer AWS Cloud Control API List/Read; use target-service-specific read-only APIs only for unsupported resource types. Stop if AWS-value-to-materials/provider-schema-property mappings are not unique.
- Present resource candidates with only minimal information without secrets, such as primary identifiers; do not confirm retrieval targets until humans select them, even for a single candidate. Primary identifiers that are ARNs may be used temporarily only for resource selection and retrieval.
- After humans select resources, check current values and presence/absence of selected properties and target-resource `Name` tags, then directly apply differences. If Name tags exist, retain them in `.Name` for the preceding 4 types, and in formal `Tags[].Key=Name` and corresponding `Tags[].Value` for `EC2.VPCEndpoint`/`EC2.Instance`. Retain unselected resources/properties in existing files; delete selected optional property rows absent from AWS current values. Stop without inventing values if mandatory `Name` tags are absent for CREATE. For IMPORT, retain absence as-is; use the above display rules if names are absent. If corresponding resource sections do not exist, use `.Name` values as heading identifiers for the above 4 types, retrieved Name tag values for `EC2.VPCEndpoint`/`EC2.Instance`, and confirmed resource names for others. Allocate new typed logicalIds with the shared allocator after Resource correspondence is selected; retain them in hidden display metadata. Apply the following type-name display rules to types without resource names; if there is 1 of that type, use the resource type without asking for display names. Confirm with humans only display names needed to distinguish multiple resources, then create service metadata, anchors, headings, and tables. Do not reallocate existing logicalIds.
- Do not display or save sensitive values such as passwords, secrets, tokens, or credentials. Do not persist reference-derived generated ARNs as concrete values in Model authority or `observed.*`. Generated Markdown/JSON Views may persist ARNs resolved from formal Model references, including AWS-required IAM Policy JSON values; their presence alone is not a storage-rule violation. Keep existing Resource links/display names, hidden-property and identifier-row restrictions; do not require literal ARN display throughout Markdown. Preserve permitted Human-specified external ARNs, AWS managed-policy ARNs and formally acquired IMPORT values. Never guess unresolved ARNs; retain existing PENDING_DEPLOY and reference-failure controls.
- Do not save resource provenance such as creator, administrator, or externally created status in detailed designs or models. Detailed designs retain configurations existing in target environments in the same resource table format.
- Do not proceed to AWS mutations, IaC creation/changes, deploy/apply, or scenarios.
- Apply `resource-layout.json` to the above section creation as well; do not create independent headings for grouped children. Verify membership from selected parent-property current values and designed-parent current identifiers, and reflect within parent tables. Stop if membership is unknown or parent designs are absent; do not extend scope to unselected resources/properties.

## AWS resource naming

- Before design starts, execute Naming rule coverage check in `aws-resource-naming.md`. Immediately after confirming target resource types/modes and before design questions or design contract registration, pass `check-design-naming.py` for all targets. Do not condition on name values or model presence; do not start/continue design if rules are unregistered, unreadable, or unexecuted. Recheck on resume, target changes, optional Name tag selection, and before saving; report missing types/properties and stop.
- Require `CodeBuild.Project.Name` in detailed designs regardless of provider schema optional status. Retain exactly 1 confirmed non-empty literal row per resource; reject missing, empty, unconfirmed, or duplicate values. Do not substitute Name tags, internal logical IDs, or display labels; stop without inferring values if unconfirmed. Determine this through common name validation in design validation and model generation.
- Apply `framework/rules/aws-resource-naming.md` when newly determining human-selected AWS resource names, identifiers, or `Name` tags.
- Do not automatically require `Name` tags even if root-level `Tags` or `HostedZoneTags` exist. Mandatory targets are `EC2.VPC`, `EC2.Subnet`, `EC2.RouteTable`, `EC2.FlowLog`, and `EC2.VPCEndpoint`/`EC2.Instance`. Represent the first 4 types with 1 `.Name` row each in detailed designs.
- `.Name` for the above 4 types is a detailed-design-only property, not a provider schema resource property. Convert it to a tag with case-sensitive `Name` key during IaC implementation; do not create 2 `Tags[].Key=Name` and `Tags[].Value` rows in detailed designs.
- Retain mandatory Name tags of `EC2.VPCEndpoint`/`EC2.Instance` in formal `Tags[].Key=Name` and immediately following corresponding `Tags[].Value`. Reject differently cased keys and missing, empty, or unconfirmed Values; do not substitute display labels. Do not create design-only `.Name`; display Value in listings, headings, and ordinary reference links, retaining saved anchors. Retain internal logical IDs in hidden metadata and existing contracts for identifier-reference desired logical references/observed IDs.
- In generated configuration tables for `EC2.VPCEndpoint`/`EC2.Instance`, combine 2 Name tag rows into 1 `Name | <Tags[].Value>` row. Display Value-side comments; retain Key-side values/comments in hidden `ec2-name-tag` metadata of the same row. This is display abbreviation only; do not add `.Name` to models. Retain original Key/Value rows for other tags.
- Number `EC2.Instance` `BlockDeviceMappings[].<field>` consecutively from `BlockDeviceMappings[1].<field>` in configuration tables. Include `[1]` even for a single element; continue multiple elements with `[2]`, `[3]`, and onward. Each element starts with `DeviceName`; assign the same number to all selected items of the same element, such as Ebs. Retain original element order/values; do not shift numbers based on optional item presence/absence.
- Design `Name` tags for other resources only when humans explicitly specify them. For arrays, write `Name` in `Tags[].Key` or `HostedZoneTags[].Key`, and a non-empty name in the immediately following corresponding `Value` row. For objects, write a JSON object with `Name` key and non-empty value in `Tags`.
- If all naming components are confirmed, derive uniquely from patterns; if any component is unconfirmed, ask humans without inferring values.
- Do not automatically change names retrieved from existing resources or confirmed names in existing detailed designs, even if they differ from conventions.
- If mandatory `Name` tags are absent from existing resources treated as CREATE, stop as a blocker without inventing tag values.
- Verify final names conform to provider schemas and service-specific constraints; do not correct through automatic truncation, hashing, or abbreviation.

## AWS service ownership boundary

The file grouping unit for service resource detailed designs is the AWS service ownership boundary representing responsibilities per human-recognized AWS service, not security boundaries or IAM Permissions Boundaries. One service design file owns only one AWS service. `cloudformation-stacks.md` is exclusively for the above deployment unit.

- Target directories use aliases if configured for targets in `project.json`, otherwise AWS account IDs.
- Place files in `docs/designs/<environment>/<target-directory>/<service-id>.md`.
- Use lower-kebab-case Service IDs matching file stems and corresponding authoritative `model/<environment>/<target-directory>/<service-id>.properties` entrance. Each environment explicitly stores all service values; indexed services retain their registered parts.
- Multiple resource types and instances belonging to the same AWS service may share a file.
- Do not include separate AWS services in the same file merely because they are operationally related. Do not determine grouping solely by CloudFormation resource namespaces.
- Child components may share files with parents only when belonging to the same AWS service. Do not treat resources of other AWS services as child components.
- Place IAM Roles and Policies in IAM service files even when dedicated to consuming services.
- Place CloudWatch Logs resources in CloudWatch Logs service files, rather than source-service files.
- Place VPC Flow Logs in Amazon VPC service files, referencing IAM Roles and Log Groups through cross-file references.
- Separate `EC2.SecurityGroup` and its `EC2.SecurityGroupIngress`/`EC2.SecurityGroupEgress` from `ec2.md`, placing them only in `security-group.md`. Design service ID is `security-group`, corresponding model is `security-group.properties`, and anchors retain saved Model values. Do not mix other resource types into this file; point referencing links to dedicated-file anchors as well.
- Retain inter-service dependencies as structured `$modelRef` objects in authoritative Models. Generate human Markdown links from logicalId, attribute, validated producer scope/type, saved anchors and existing Resource display metadata.
- Do not create empty design files for unused services.
- Design file boundaries and CloudFormation stack/template boundaries are separate concepts.

## CloudFormation stack detailed design

Before creating/updating stacks in CloudFormation targets, create `docs/designs/<environment>/<target-directory>/cloudformation-stacks.md` per target. This is a deployment-unit detailed design, not a service resource, and does not represent `AWS::CloudFormation::Stack` (nested stacks). Confirm stack names, template filenames, stack-specific parameter filenames, per-stack-instance `DeployOrder`, and per-target `MaxConcurrentStacks` here. Do not infer order from template filenames. Propose order from Import/Export, resource ownership, and change/rollback units; if unconfirmable, ask humans in design tasks. Reference `project.json` for accounts/regions; do not save deployment status, StackId/ARN, or history.

Hide `MaxConcurrentStacks` (integer 1 or greater) in rendered Markdown; do not output `## Deployment設定` or configuration tables. Retain effective values in HTML comments `<!-- max-concurrent-stacks: N -->` immediately after titles; validate model equality and integer constraints. Use 6 columns `No. | Deploy<br>Order | StackName | Template | Parameters | Comment` for `## Stack一覧`, displaying DeployOrder headings on 2 lines. `DeployOrder` is a positive integer with unrestricted intervals; equal values mean the same group eligible for parallel execution. Proceed to the next group only after every stack in the smaller group reaches terminal success. Display in ascending numeric DeployOrder, then ascending string StackName. Display 1 stack instance per row; `No.` is sequential from 1, and `Comment` briefly describes stack purposes/roles in Japanese. Generate `Comment` from model `display.stack.*.comment`; do not treat it as an AWS stack property.

[CloudFormation stack detailed design example](detailed-design-samples.md#cloudformation-stack)

Generic validators determine service ownership from the authoritative Model.

- Owned catalog resource types include only resource types present in `framework/materials/aws/*.properties` or `framework/materials/api/*.properties` that this service file owns.
- Multiple service files within the same environment/target directory must not own the same catalog resource type.

## Markdown structure

Read [Markdown structure](detailed-design-tables.md#markdown-structure).

## Resource overview

Read [Resource overview](detailed-design-tables.md#resource-overview).

## Resource-detail table

Read [Resource-detail table](detailed-design-tables.md#resource-detail-table).

## Resource-specific detail rules

Read [Resource-specific detail rules](detailed-design-resources.md#resource-specific-detail-rules).

### Role and delivery references

Read [Role and delivery references](detailed-design-resources.md#role-and-delivery-references).

### CodeCommit

Read [CodeCommit](detailed-design-resources.md#codecommit).

### CodePipeline

Read [CodePipeline](detailed-design-resources.md#codepipeline).

### Glue

Read [Glue](detailed-design-resources.md#glue).

### CodeBuild

Read [CodeBuild](detailed-design-resources.md#codebuild).

### Subnet lists

Read [Subnet lists](detailed-design-resources.md#subnet-lists).

### GuardDuty

Read [GuardDuty](detailed-design-resources.md#guardduty).

### CloudTrail

Read [CloudTrail](detailed-design-resources.md#cloudtrail).

### Events

Read [Events](detailed-design-resources.md#events).

### S3

Read [S3](detailed-design-resources.md#s3).

## API-backed design resources

Read [API-backed design resources](detailed-design-resources.md#api-backed-design-resources).

## Related resource display

Read [Related resource display](detailed-design-resources.md#related-resource-display).

## Security Group rules tables

Read [Security Group rules tables](detailed-design-resources.md#security-group-rules-tables).

## Folded JSON in detailed designs

Read [Folded JSON in detailed designs](detailed-design-tables.md#folded-json-in-detailed-designs).

## Links and anchors

Read [Links and anchors](detailed-design-tables.md#links-and-anchors).

### Limited Route53 ImportValue notation

Read [Limited Route53 ImportValue notation](detailed-design-tables.md#limited-route53-importvalue-notation).

## Generated values and deployment state

Read [Generated values and deployment state](detailed-design-tables.md#generated-values-and-deployment-state).

## CloudFormation S3 placement display

Read [CloudFormation S3 placement display](detailed-design-tables.md#cloudformation-s3-placement-display).

## Narrow DNS and IMPORT preparation references

Route53 CNAME ResourceRecords may retain a desired logical Interface Endpoint link and
its observed DNS value. Validate the DNS against the linked same-target Endpoint
Id and ServiceName; ordinary Endpoint identifier references retain their checks.
Explain the Endpoint with its confirmed Name tag link, separately from the DNS value.

For IMPORT preparation only, Config.ConfigurationRecorder.RoleARN and Firehose
S3DestinationConfiguration BucketARN and RoleARN may use the exact literal `Pending` for unconfirmed references. Do not save dummy ARNs
as observed. CREATE requires normal references; confirmed references, arbitrary ARN
literals and broken links retain normal validation. AWS_OWNED_CMK requires no KeyARN.

For Config IMPORT, a valid acquired IAM Role ARN remains complete in formal
`Config.ConfigurationRecorder.RoleARN` and is displayed under `RoleARN`.
IAM Role links and permitted service-role names retain `RoleName`; CREATE direct
ARN literals are forbidden. Validate ResourceMode from the authoritative Model.

Design Pythonの共通実装は `framework/scripts/design/`、AWSサービス固有の表示・復元は `services/<service>/display.py` に置く。`POLICY_FORMATS` を含むDesign専用固定定義は `services/<service>/design.py` を正本とし、`services/manifest.py` の明示登録を経て `services/registry.py` から取得する。Resource関係の共通契約は引き続き `framework/rules/resource-layout.json` を使う。公開CLIは `framework/scripts/design_catalog.py` と `framework/scripts/policy_tables.py` を維持する。
