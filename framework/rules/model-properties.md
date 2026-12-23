# Properties and grouping

## Properties format

### File size and service index

Follow [properties v2](../docs/model-format-2.md) for headers, whole-block parts,
strict JSON continuation and discovery. Initial conversion targets about600 lines;
a giant Resource may exceed600 lines in its own part. Ordinary edits preserve part names,
order, retained block placement and Row order. Append Resources without repartitioning.
Observation updates patch only their values and preserve unrelated bytes.
Use framework/scripts/model/cli.py edit with an external complete properties candidate and explicit Task;
generate Markdown/JSON separately through the existing validation pipeline.

```console
python3 -B framework/scripts/model/cli.py find model/<environment>/<target-directory>/<service-id>.properties '<logical-id-or-property-key>'
python3 -B framework/scripts/model/cli.py resource model/<environment>/<target-directory>/<service-id>.properties '<resource-number-or-logical-id>'
```

Use `python3 -B framework/scripts/model/cli.py find <service.properties> <short-or-formal-name> --property --limit 5` for property discovery. For example, pass `MaxWorkers` directly or `RetentionInDays --property --limit 1` for the first match. The result includes resource identity, matching row keys, values and source lines. Check `total` (matching rows) and use `--offset` for additional pages. Confirm the intended type and resource before editing.

Use `python3 -B framework/scripts/model/cli.py resource <service.properties> <logicalId> --identity-only` to map a reference to a CloudFormation resource without expanding its children. Identify the service from target entry filenames, for example `security-group.properties` for EC2 security groups. Avoid broad repository searches. Read long required texts in consecutive ranges.

For targeted reads, run `python3 -B framework/scripts/model/cli.py resource <service.properties> <local-selector> --property '<formal-property>'` (repeat the flag for related fields). Use the exact full property, including array markers, from the target Model. The result includes source paths, lines, resource identity and matching rows. Use `trace` directly for a known key or derived origin. Avoid redundant reads when the source line and value are already present. Expand to the unfiltered group for required context or validation. Limit discovery to relevant repository paths. Avoid parent-directory searches.

For CloudFormation run `python3 -B framework/scripts/model/cli.py template-users infra/cloudformation/templates/<alias>/<file>.yaml` from the repository root (omit the alias segment for unaliased targets). Use the returned parameter paths directly. An empty list means no declared match. Confirm missing mappings before proceeding. This read does not evaluate conditions or grant write access.

Resolve selectors separately in each target. Confirm the local typed logicalId and property before tracing its exact key. Use trace for source files/lines and derived origins. find returns matching locations;
resource returns one exact number/logicalId's authoritative group and source
locations, including parent/child/siblings, desired/display/observed/documents/references
and service metadata/notes. Unknown/ambiguous selectors fail. Do not write an extracted
subset or runtime projection back over the Model. Read required producers separately;
do not use generated Markdown as a fallback or expand every service into chat context.
Retain one generated Markdown per service, Change Validation for updates and explicit Full Validation for independent scans. Read the final
diff; extraction alone is not schema/reference/generated-equality validation.

Restore `Config.ConfigurationRecorder.RoleName`, `EC2.RouteTableId`, `S3.Bucket.BucketEncryption.BucketKeyEnabled`, `S3.Bucket.BucketEncryption[].KMSMasterKeyID`, `S3.Bucket.BucketEncryption[].SSEAlgorithm`, and `S3.Bucket.LifecycleConfiguration.Rules[].NoncurrentVersionExpirationDays` used in Markdown configuration tables to formal properties through `framework/mappings/aws/<service>.yaml display.name` and save them in models. Do not save display names as model properties. Omit heading resource-type prefixes in Property columns.

Do not generate hidden `CodeCommit.Repository.RepositoryId` properties in models; also exclude them from identifier output reference detection. Retain RepositoryName and typed `$modelRef` references in desired. Do not change the catalog.

Restore CodePipeline `Stages[N]` and `Actions[M]`, including single actions, to formal `Stages[]`/`Actions[]` in models, retaining original row order and membership per stage/action. Combine consecutive `Configuration.<Key>` rows of the same action into one formal `CodePipeline.Pipeline.Stages[].Actions[].Configuration` property, generating Value as a JSON object of original string values. Store confirmed AWS setting values under the corresponding JSON object keys and track Resource relationships with external reference metadata; do not restore them to CFn import expressions or Export names. Combine each key's Japanese comments with key names in occurrence order. Do not save display-only indexes or per-key Configuration properties as model properties. Do not rewrite original Markdown during generation.

During display validation, expand the single-row display `CodeBuild.Project.Environment.Variables[N].<Name>` into 3 formal `EnvironmentVariables[].Name`, `Type`, and `Value` rows of the same array element. For literals, use Type=PLAINTEXT and retain Value as-is. For resource links, restore Type from the hidden `codebuild-variable-type` marker at the start of `Description`. Retain Value resource links, confirmed display-text names/selectors, and literal `:` losslessly; do not convert to identifier output references or separate into observed. Do not save display-only `Variables.<Name>` or Type markers in models.

CodeBuild `Environment.EnvironmentVariables[].Value` with `Type=PLAINTEXT` must be a literal string. Markdown Resource links and structured `$modelRef` references are blocking ERRORs in both CREATE and IMPORT, regardless of producer type, attribute, existence or Model/IaC equality. Plain ARN/URL strings remain literals. The validator reports the Model/design path, Resource, variable Name, Type and Property; Issues saves these as numbered CodeBuild issues in `issues.md`. A missing display Type marker means PLAINTEXT and does not permit a Resource link. Never change Type or convert links automatically.

IaC GetAtt/Ref/ImportValue/Sub use their actual return semantics. Alias and Key identities and attributes remain distinct. Unproven targets, attributes and exports remain uncompared; an Export name literal is not its exported value.

During display validation, restore one-resource-per-row displays of `CodeBuild.Project.VpcConfig.Subnets[N]`/`SecurityGroupIds[N]` to multiple rows of formal `VpcConfig.Subnets`/`VpcConfig.SecurityGroupIds`, respectively, retaining resource links and order. Do not save display-only `N` as a model property.

Apply Subnet listing `[N]` displays commonly to all targets in `detailed-design.md`. Replace formal property suffix `[]` only for display, and restore per-element resource-link rows to multiple rows of the same formal property. Retain existing per-element separation rules for desired logical references and observed current identifiers; do not change order or row membership.

Split existing JSON arrays, single literals of properties ending in `[]`, and Secrets Manager comma-separated strings into per-element rows only for display. Generate `<!-- subnet-list-source: <元valueをJSON文字列でescapeした値> -->` at the start of the first display row's `Description`. Escape characters that break HTML comments/tables. Validation parsers verify equality of all displayed elements and comments using original values recorded in markers and restore exactly one original row. Retain model values, whitespace, presence/absence of backticks, desired/observed, and row numbers in their saved format. Markers are display-only; do not save them in models or notes. Do not require markers as human design inputs or overwrite authoritative inputs from Markdown.

During display validation, expand the single-row `GuardDuty.Detector.Features[N].<Name>` display into 2 formal `Features[].Name` and `Features[].Status` rows of the same array element. Do not save display-only `Features.<Name>` in models. Also number each level of `Features[].AdditionalConfiguration[]` in displays while retaining formal properties in models.

During display validation, expand one-recording-target-per-row displays of `CloudTrail.Trail.EventSelectors[M].DataResources[N].S3`/`.Lambda` into formal `EventSelectors[].DataResources[].Type` and `EventSelectors[].DataResources[].Values` while retaining row order. Retain the corresponding AWS resource type in `Type` and target resource links in `Values` for individual resource selections. If `.S3` Value is backtick-enclosed `All current and future S3 buckets`, generate `Type` as `AWS::S3::Object` and `Values` as JSON array `["arn:aws:s3"]` in desired. This ARN prefix is a design recording target; do not save it in observed. Do not save display-only selections, `N`, or abbreviated Type names as model properties/values.

Use UTF-8 `.properties` files. Output desired and observed in separate namespaces within one service model.

```properties
# Authoritative design values; Markdown is generated from these properties.
desired.service.vpc.serviceId=vpc
desired.service.vpc.ownedCatalogResourceTypes=EC2.VPC,EC2.Subnet
desired.resource.001.resourceType=EC2.VPC
desired.resource.001.logicalId=EC2_VPC_001
desired.service.identity.lastAllocated={"EC2.VPC":1}
desired.row.001-001.property=EC2.VPC.VpcId
desired.row.001-001.value=[vpc-app-dev](#vpc-vpc-app-dev)
desired.row.001-001.comment=VPCを一意に識別するID
observed.row.001-001.property=EC2.VPC.VpcId
observed.row.001-001.value=vpc-0123456789abcdef0
observed.row.001-001.comment=VPCを一意に識別するID
desired.row.001-002.property=EC2.VPC.CidrBlock
desired.row.001-002.value=10.1.0.0/16
desired.row.001-002.comment=VPCで使用するIPv4アドレス範囲
desired.row.001-003.property=EC2.VPC.Name
desired.row.001-003.value=vpc-app-dev
desired.row.001-003.comment=VPCを識別するNameタグの値
desired.note.001.text=実装注記: 必要最小限の注記
```

Specify resource and row numbers in authoritative Model inputs. Validate deterministic output order with saved-view comparison. Exclude `## リソース一覧` tables from Model inputs for all services as human-readable generated guides. Markdown property rows follow materials properties row order, omitting unselected/hidden items. Markdown retains model row order; do not move names or identifiers back to the beginning. Retain existing special display positions for design-only `.Name` and `S3.Bucket.Region`. Match `S3.Bucket` heading identifiers to BucketName; retain internal logicalId from hidden metadata. Missing identity markers are not permission to infer logicalId from BucketName. For identity-free grouped `S3.BucketPolicy.PolicyDocument` and formal `EC2.SubnetRouteTableAssociation.RouteTableId` displayed as `EC2.RouteTableId` in Markdown, do not create independent `desired.resource.*`; reflect them into the containing parent's `desired.row.*` with formal Property names. Resolve omitted `S3.BucketPolicy.Bucket` and `EC2.SubnetRouteTableAssociation.SubnetId` from containing parents; do not generate `EC2.SubnetRouteTableAssociation.Id` in models. For catalog `IDENTIFIER_OUTPUT` rows, save a typed self `$modelRef` with the explicit returned attribute in desired; keep confirmed current values or `PENDING_DEPLOY` only in the same row's observed value. Attribute/property aliases use the common registered map (for example SecurityGroup GroupId → Model Id). Retain Alias references as typed nodes to the Alias itself. Never write Markdown display labels or links back to authority. Policy JSON bodies are authoritative in document. Validate JSON syntax, native types, array order, AWS document constraints and generated content directly; do not generate a derived runtime document hash. Import approval, Deploy current-run input guards/unfinished-operation journals and file delivery integrity retain their separate SHA-256 evidence.

Follow [observed-values](observed-values.md) for identifier states and saving conditions.

Detailed-design generation commands:

```console
python framework/scripts/sync-model.py --write --environment <environment> --alias <alias>
# aliasなしの場合:
python framework/scripts/sync-model.py --write --environment <environment> --aws-account-id <aws-account-id>
```

## API-backed resources

- Include `framework/materials/api/*.properties` in the same catalog loading. Generate registered API resource types, including `Macie.ClassificationJob` and `QuickSight.Group`, logical IDs, anchors, and all design rows into existing `desired.*`.
- Determine API outputs from each catalog's `IDENTIFIER_OUTPUT`; retain logical references to self-anchors in desired and current non-ARN identifiers or `PENDING_DEPLOY` in observed. Ordinary Markdown links referencing API identifiers also use existing identifier reference processing. QuickSight Group `Arn` is hidden from persisted model rows; `PrincipalId` is a persisted non-ARN output.
- Retain inline JSON object/array values as-is, and retain existing paths for JSON artifacts. Do not add `clientToken`, `jobArn`, CFn mapping information, or creator information to models.
- For `bucketDefinitions`-type Macie Jobs, `bucketDefinitions` within model `desired.row.*.document` is authoritative for Job/account/bucket mappings. Generate folded `S3JobDefinition` JSON and bucket mapping tables from model `desired.row.*.document`; do not save tables themselves as `desired.note.*` or additional resources. Models retain existing JSON links. Retain `scoping` as selected configuration within JSON; do not generate mapping tables for `bucketCriteria`-type Jobs.
- Do not use API resources' presence in service models to determine whether they can be created with CFn or are implemented. Resolve implementation availability from resource types to corresponding catalogs/schemas. QuickSight `Permissions[].Principal` may reference a Group anchor; the link represents its ARN output without persisting the derived ARN in Model authority. A resolved Principal ARN may be saved in generated JSON while Group `Arn` remains hidden from Model rows and identifier displays.

## Grouping

- `framework/rules/resource-layout.json` is authoritative for display relationships. Retain single children without identity, such as S3 BucketPolicy and Subnet Route Table Association, as parent resource rows.
- For children with identity such as KMS Alias, generate independent `desired.resource.<番号>.resourceType`, `logicalId`, `anchor`, and their own `desired.row.*` even within the same Markdown table. Place children after parents in occurrence order. Interpret hidden Markdown markers as structure; retain only Japanese descriptions in row comments.
- Derive KMS Key display names from `AliasName` of Aliases whose membership is verified through `parentReference`, removing the leading `alias/`. If there is 1 alias type, do not save derived display names in labels. If multiple types exist, require confirmed `display.resource.*.label` to match a name derived from one of the aliases. When reading multiple-alias displays in explicit migration, retain the selected display name in label. Do not convert AliasName desired values or KeyId desired/observed.
- Generate child `desired.resource.<番号>.parentProperty=KMS.Alias.TargetKeyId` and `parentReference={"$modelRef":{"logicalId":"KMS_Key_001","attribute":"KeyId"}}`. Restore omitted parent properties from this logical reference; do not fill using physical KeyIds or the first Alias. This is desired membership; do not add observed values.
- Lambda Permissions also retain independent desired resources and their own formal rows. Specify owning Functions through `parentProperty=Lambda.Permission.FunctionName` and `parentReference`, matching formal FunctionName row desired values. Restore Markdown `Permission.*` to formal `Lambda.Permission.*` and restore Id/FunctionName, each comment, and confirmed display names from hidden markers. Retain Id desired logical references/observed current IDs; do not save markers or abbreviated names as model properties.
- Retain child anchors and AliasName as-is in Alias references; do not convert to KeyId or separate into observed namespaces. When moving children, only parentReference points to the new owning parent; retain confirmed logical IDs and anchors.

- During display validation, read Security Group detail table Id, GroupDescription, selected GroupName, VpcId, and the owning SG's hidden security-group-tags metadata only once, and match them against authoritative model values. Map each Tags element to `Tags[].Key` and `Tags[].Value` while retaining order. Generate in order of Id, GroupDescription, selected GroupName, VpcId, and Tags; VPC references also use existing desired logical reference/observed current identifier separation. Do not generate tag metadata comments in desired.note.
- Security Groups without rules also have H3 headings and basic configuration tables; generate identification, VPC references, and selected tags into the same SG model. Do not fill rules or empty rule resources or change the next SG's anchors or membership.
- During display validation, read the single Security Group rule table and map Direction `Inbound`/`Outbound` to Ingress/Egress. Expand independent rules into existing grouped-resource formats and generate `parentProperty=EC2.SecurityGroupIngress.GroupId` or `EC2.SecurityGroupEgress.GroupId` and `parentReference` to containing SGs. Map hidden `rule-id` markers in Direction cells to formal property `Id`; map `security-group-id` markers to `SourceSecurityGroupId` for Inbound and `DestinationSecurityGroupId` for Outbound. Retain reference values losslessly; do not add visible columns or model metadata properties. Rule desired is a logical self-reference; observed is current ID/`PENDING_DEPLOY`. Distinguish multiple uncreated rules by logical IDs and anchors.
- Retain inline rules in the SG's own `EC2.SecurityGroup.SecurityGroupIngress[].<property>`/`SecurityGroupEgress[].<property>`; do not generate independent resources or Ids. Place Inbound then Outbound after SG attributes, in table row order within each direction. Place independent rules afterward in table row order. Keep one inline rule's properties contiguous and always place `IpProtocol` first. The next `IpProtocol` in the same array starts the next element; do not infer membership from presence/absence of optional properties.
- Expand `Port` into the same value for both FromPort/ToPort if single-valued, start/end values if a range, or type/code for ICMP `Type=n, Code=n`. Omit both properties for `—`. Retain expanded results in formal catalog properties of the independent rule itself or under inline rules; do not add a Port property to models.
- Do not generate properties for omitted horizontal-rule cells `—`. Retain reference links and selections; use common parser attribute descriptions for each property's Japanese comments. Do not add display column names such as Direction/Port, Types such as HTTP/HTTPS, rule-table headings, or identity markers to models.

- Map Markdown and properties one-to-one per AWS service ownership boundary, using the same Service ID, relative path, and file stem.
- Match both key and value of `desired.service.<service-id>.serviceId` to the file stem.
- In `desired.service.<service-id>.ownedCatalogResourceTypes`, comma-separate the same resource types as Markdown in the same order.
- Retain Markdown relative paths and explicit anchors of other-service resource references in `desired.*`. Separate physical IDs of identifier output references into `observed.*` of the same row key.
- Do not duplicate other services' values into referencing properties files.
- Existing or human-provided design inputs such as AWS managed-policy ARNs may remain in `desired.*` when needed.
- Default references to stable logical references within the same environment/target directory. Explicitly specify owning AWS accounts and connection methods for cross-account references in human designs; do not infer values.

- Even when changing to resource-name displays, retain existing internal IDs in `desired.resource.*.logicalId` and identifier logical-reference display text from hidden metadata. `desired.resource.*.anchor` retains resource-display-name-derived anchors; retain desired/observed separation. Do not use internal IDs for display links in human-readable Markdown.

Minimal properties format example (confirm names/purposes in target designs):

```properties
desired.service.logs.serviceId=logs
desired.service.logs.ownedCatalogResourceTypes=Logs.LogGroup
desired.resource.001.resourceType=Logs.LogGroup
desired.resource.001.logicalId=FlowLogs
desired.resource.001.anchor=logs-cwlogs-app-dev-flow
desired.row.001-001.property=Logs.LogGroup.LogGroupName
desired.row.001-001.value=cwlogs-app-dev-flow
desired.row.001-001.comment=ログを保存する名前
desired.row.001-002.property=Logs.LogGroup.RetentionInDays
desired.row.001-002.value=30
desired.row.001-002.comment=ログを保持する日数
display.service.title=# CloudWatch Logs 詳細設計
display.resource.001.comment=VPCの通信ログを保存するLog Group
```

## RotationSchedule grouped identity

Display `SecretsManager.RotationSchedule` in the same Markdown table as its parent Secret, but retain independent `desired.resource.*`, confirmed `display.resource.*.label`, display-name-derived anchors, and hidden logical IDs. Require `parentProperty=SecretsManager.RotationSchedule.SecretId` and `parentReference` to the Secret in the same model; formal SecretId desired rows also have the same logical reference exactly once. Id desired retains logical self-references; Id and SecretId observed retain current identifiers/`PENDING_DEPLOY`. Extract Id-row display-name prefixes and identity markers as structural information upon reparsing; do not mix them into attribute comments or desired.note. SecretId is hidden from Markdown; retain its formal Model row, comment and observed value without filling from parent metadata. Limit to a maximum of 1 per parent Secret; do not treat identical `PENDING_DEPLOY` values of different parents as duplicate identity.

## CloudFormation S3配置

Optional settings in `cloudformation-stacks.properties`. Template buckets accept an existing bucket name directly or a typed `$modelRef` to same-target `S3.Bucket.BucketName`; artifact buckets require the typed reference. Resolve confirmed BucketNames only at the execution boundary; generated Markdown artifact cells use the shared reference presentation. The following names/paths are format examples; use human-confirmed values for actual targets.

```properties
desired.deployment.templateBucket=my-existing-cfn-bucket
desired.deployment.templateKeyPrefix=cloudformation/templates/
desired.artifact.001.stack=cfn-stack-app-dev-job
desired.artifact.001.resource=FunctionA
desired.artifact.001.property=Code
desired.artifact.001.source=infra/cloudformation/artifacts/function-a.zip
desired.artifact.001.bucket={"$modelRef":{"logicalId":"S3_Bucket_001","attribute":"BucketName"}}
desired.artifact.001.keyPrefix=lambda/functions/
```

- TemplateBucket/TemplateKeyPrefix may be omitted as a pair. Stop if unset when required for large-template deployment.
- Artifact entries require all 6 fields; reject duplicates for the same stack/resource/property. Multiple entries may use the same source. Explicitly specify different buckets in each entry as well.
- keyPrefix is a relative prefix ending with `/`. Allow only alphanumeric characters, underscores, and hyphens in segments. Sources are repository-relative files; do not specify build commands, directories, credentials, or status.
- Mapping tables represent deployment inputs replacing S3 keys/versions with content hashes. Save per-execution hashes and versions only in sessions outside the repository. S3 models remain authoritative for Artifact bucket configurations and referenced bucket names; a template bucket may be specified directly.
- Do not display TemplateBucket/TemplateKeyPrefix tables in generated Markdown; output to hidden `<!-- templateBucket: <value> -->`/`<!-- templateKeyPrefix: <value> -->` only when configured. Generate mapping tables under `## S3配置` and `### 配置ファイル` only if artifact mappings exist. Validate Stack displays structurally and compare saved outputs with generated candidates. Do not feed Markdown back. Retain existing unconfigured model/Markdown formats.
