# Design tables and links

## Markdown structure

Saved Markdown consists, in principle, only of H1 titles, `## リソース一覧`, `## リソース詳細`, explicit anchors per resource, resource headings, and resource-detail tables. Security Groups use the attribute-aggregating listings and horizontal rules tables with Direction described below. Resources with policy JSON also have collapsed JSON, Statement tables, or configuration tables generated as described below. Only when tables cannot represent the content may minimal necessary implementation notes be added.

- Descriptive text, including titles, headings, implementation notes, and `Description`, must be written in Japanese. Values whose meanings change if translated, such as formal AWS service/resource/property names, logical IDs, code, and JSON keys, may remain in the original language.
- Place exactly 1 `## リソース詳細` after listings and before the first resource anchor. Place all resource details in this section; separate listings and details at the same H2 level.
- Independently displayed catalog-backed resource headings under the detail section use `### <catalog-resource-type>: <resource-name>`. Only when applying the following type-name displays, use `### <catalog-resource-type>` without `: <resource-name>`. Policy-table headings are H4 under resources; do not use headings at or above resource levels for implementation notes either. Resources merged into parents follow common display contracts described below.
- Only `S3.Bucket` uses `### S3.Bucket: <BucketName>`; heading identifiers must exactly match `S3.Bucket.BucketName` values in the same table.
- For all services, heading `<resource-name>` uses confirmed name properties (`Name`, `BucketName`, `RoleName`, `Scheduler.Schedule.Name`, etc.) or selected `Name` tag values from the same detail table. Do not display internal logical IDs in headings, listing ResourceNames, or reference-link display text. For types without catalog name properties, if neither selected Name tags nor existing confirmed display names exist and exactly 1 independent resource of that type exists in the same service file, use resource types as display names in headings, listings, and ordinary reference links. Do not ask for additional display names; retain saved anchors. Multiple resources of the same type require human-confirmed distinguishable display names; stop if missing. Retain existing confirmed display names/logical IDs. Do not apply this rule to omitted CREATE name properties or missing mandatory Name tags. IMPORT absence of Name tags follows the above exceptions. Do not substitute generated IDs or `PENDING_DEPLOY` for resource names.
- If `KMS.Key` has owning Aliases, use names removing only the leading `alias/` from `KMS.Alias.AliasName` for ResourceNames, detail headings, and ordinary Key reference links, and retain saved Key anchors. For example, display `alias/venus-dev-log-cde` as `venus-dev-log-cde`. With multiple aliases, use human-confirmed `display.resource.*.label` matching one of their names; if missing/mismatched, stop without selecting the first alias. Apply existing display rules to Keys without designed Aliases. Do not change formal AliasName values, Alias own anchors/reference displays, KeyId, or internal logical IDs through this display conversion.
- Retain internal logical IDs in standalone `<!-- resource-logical-id: <logical-id> -->` lines immediately before explicit anchors. Markers may be omitted if headings and IDs are the same confirmed resource name. Type-name displays require markers; do not infer logical IDs from resource types. Do not display markers on-screen; use them only for model logicalId and IaC identification.
- For types without name properties, permit human-confirmed `display.resource.<番号>.label` as display names even if identical to internal logical IDs. Match corresponding authoritative model `desired.resource.<番号>.resourceType`, `logicalId`, and explicit labels against detail headings, applying only to matching resources. Reject reuse of internal IDs due to missing labels. Hidden logical ID markers remain mandatory in this case; anchors retain their saved values, retaining desired logical reference/observed current identifier separation. Do not use this to substitute CREATE name properties/mandatory Name tags or add catalog properties/Name tags. For IMPORT absence of Name tags, display labels alone may be used.
- If `.Name` exists for `EC2.VPC`, `EC2.Subnet`, `EC2.RouteTable`, or `EC2.FlowLog`, resource names must exactly match `.Name` values in the same table. For IMPORT absence, use the above display rules.
- For IMPORT with an unselected, provider-optional name property, use a confirmed display label from the same authoritative resourceType/logicalId. A selected formal name takes precedence; empty, unconfirmed or schema-invalid selected names cannot fall back to labels. Missing provider-required properties, IAM RoleName, CodeBuild Name and CREATE name requirements remain errors. Omitted optional names do not enable type-only display. Labels never create AWS names, tags, IDs or ARNs; preserve saved anchors and hidden authoritative logicalIds.
- Do not specify `Environment`, `AWS account ID`, `AWS region`, `Purpose`, or `Deployment state` as file metadata. Reference relevant authoritative sources in `project.json`, `docs/system-overview.md`, active tasks, and authoritative Model source inputs. Only S3 Bucket placement regions display per-bucket confirmed values in the design-only `S3.Bucket.Region` rows described below.
- Do not create `Design decisions`, `Out of scope`, `Generated values`, or synonymous Japanese sections.
- Write confirmed design values in corresponding resource/component tables.
- Write out-of-scope matters only in active tasks or chat completion reports.

## Resource overview

Each detailed design file places exactly 1 `## リソース一覧` immediately after service metadata. The listing extends until immediately before the next `## リソース詳細`, excluding resource anchors, detail tables, and policy tables.

- Within listings, place one `### <catalog-resource-type>` and table per catalog resource type with detail blocks. Do not create independent listings for grouped child resource types.
- Use 3-column `No. | ResourceName | Comment` tables, displaying 1 resource per row. `No.` is sequential from 1 within each resource-type table. Display corresponding detail-heading identifiers in `ResourceName` as same-file links; briefly describe resource functions, purposes, and roles in Japanese in `Comment`. If multiple resources of a type exist, distinguish each row's purpose. Do not use sentences merely repeating resource types or ResourceNames as Comments, such as `セキュリティグループ（VULNERABILITYSCANCDESECURITYGROUP01）の設定`. Verify Security Group purposes from detailed GroupDescription, communication rules, and consumers; do not infer if unknown. List all detail blocks without duplicates.
- Do not display configuration values, generated IDs, or policy links in listings; retain them in corresponding resource detail blocks. Listings are human-readable guides: generate ResourceName from model name rows, confirmed display labels, or the above type-name display rules, and Comment from `display.resource.*.comment`. Do not duplicate generated tables themselves in models.

S3 example: [S3 resource listing example](detailed-design-samples.md#resource-overview)

## Resource-detail table

Resource-detail tables, except Security Group rules tables described below, use sample headers and alignment rows exactly.

[Resource-detail table header example](detailed-design-samples.md#resource-detail-table)

For resource-detail work, also read the applicable headings in [Resource-specific detail rules](detailed-design-resources.md#resource-specific-detail-rules). Select every affected resource, property, parent, child and reference target, including across services. If applicability is uncertain, read all potentially applicable headings. Mapping `display.name` is the sole source of special property aliases, including Athena WorkGroup, QuickSight DataSource and CloudTrail EventSelectors; retain formal Model properties and apply common array numbering.

| Resource or property | Required additional heading |
| --- | --- |
| Config recorder, Kinesis Firehose or their IAM Role references | [Role and delivery references](detailed-design-resources.md#role-and-delivery-references) |
| CodeCommit repository | [CodeCommit](detailed-design-resources.md#codecommit) |
| CodePipeline pipeline | [CodePipeline](detailed-design-resources.md#codepipeline) |
| Glue job arguments | [Glue](detailed-design-resources.md#glue) |
| CodeBuild project | [CodeBuild](detailed-design-resources.md#codebuild) |
| Any subnet list property, including CodeBuild and Secrets Manager | [Subnet lists](detailed-design-resources.md#subnet-lists) |
| GuardDuty detector | [GuardDuty](detailed-design-resources.md#guardduty) |
| CloudTrail event selectors | [CloudTrail](detailed-design-resources.md#cloudtrail) |
| Events rule | [Events](detailed-design-resources.md#events) |
| S3 bucket or bucket policy | [S3](detailed-design-resources.md#s3) |

- Number rows sequentially from 1 in each table.
- Display arrays using 1-based `[N]` in all services' configuration tables. Include `[1]` even for single elements; continue multiple elements with `[2]`, `[3]`, and onward. Fields in the same object element use the same number; reappearance of a direct field starts the next element. Number each nesting level, such as `LifecycleConfiguration.Rules[1].Transitions[1].StorageClass`, resetting child numbers to 1 when parent elements change. Retain selected items, element order, values, and comments; do not sort across elements by property.
- Items retaining schema array types as JSON arrays also display one element per row. For example, display `SecurityGroupIds=["sg-a","sg-b"]` as `SecurityGroupIds[1]` and `SecurityGroupIds[2]`. Empty arrays have no elements; display containers and `[]` values without numbers. Validate the saved display against the projection generated from the authoritative Model, then use its original properties, values and comments for semantic checks. Keep correspondence only in memory; do not embed array restoration metadata or save display numbers in models.
- For array levels omitted by display aliases, number ancestors remaining in displays. For example, display `BucketEncryption.BucketKeyEnabled` as `BucketEncryption[1].BucketKeyEnabled` and `EventSelectors.IncludeManagementEvents` as `EventSelectors[1].IncludeManagementEvents`. Also number existing abbreviated names and per-key displays, displaying `Environment.Variables[1].<Name>`, `Features[1].<Name>`, etc. Display selected tags as one row per tag, with a property such as `Tags.JobName` and only the tag value in the Value column. Retain the EC2 Instance and VPCEndpoint `Name | value` display. Retain Security Group horizontal-rule and JSON-derived policy-table formats.
- In Property columns, omit owning resource-heading `<catalog-resource-type>.`. Apply the same rule to type-name-only headings. For example, display `CodeBuild.Project.Artifacts.Type` as `Artifacts.Type`. For model/catalog matching, supplement heading resource types to restore formal properties. Rows of other resource types merged into the same table retain formal properties to distinguish membership unless [Related resource display](detailed-design-resources.md#related-resource-display) specifies a shorter prefix. Reject heading-identical resource-type prefixes remaining in Property columns in local validation.
- `framework/materials/aws/<service>_<resource>.properties` row order is authoritative for property display order in resource configuration tables. API resources use `framework/materials/api/*.properties` row order. Skip unselected/hidden items; do not separately move names or generated IDs to the beginning. Change display order by moving properties rows and updating checksums in catalog-maintenance tasks. Do not enforce alphabetical order or introduce separate display-order lists. `framework/mappings/aws/<service>.yaml display.name` is authoritative for special-display-to-formal-property mappings.
- As exceptions, retain existing first-row design-only .Name for VPC/Subnet/RouteTable/Flow Log and first/second-row BucketName/design-only Region for S3.Bucket. Do not change mandatory Name tags, single-row displays, or heading/anchor equality, or add design-only properties to catalogs.
- Generation arranges ordinary properties in catalog order without changing authoritative model row numbers/saved order. Matching maps formal property occurrence order to original model row numbers and validates values/comments/observed. Grouped children retain their configuration membership. Determine array element membership and numbering from the source before applying catalog field order within each element. Keep element order at every nesting level. Retain parent-child membership, identity markers, and IAM PolicyName/PolicyDocument mappings. Retain existing Security Group horizontal listing/rule tables and JSON-generated policy-table formats.
- Prohibit `PENDING_DEPLOY` for CIDR items such as `CidrBlock`, `DestinationCidrBlock`, and `CidrIp` in both detail tables and resource listings. Display confirmed CIDRs even before deployment; ask humans if unconfirmed. Apply the same to reference-link display values and within arrays; do not exempt CIDRs designated as identifier outputs in catalogs. Retain PENDING_DEPLOY allowance for generated IDs such as `VpcId`.
- Multiple resource headings and tables may share 1 file.
- `framework/rules/resource-layout.json` is authoritative for independent resource-detail table displays and merging into parents. Do not infer splitting/merging of unregistered types; stop as a blocker requiring framework maintenance. Resource listing display units follow Resource overview.
- `framework/materials/aws/*.properties` and `framework/materials/api/*.properties` are selection lists of design items permitted in resource-detail tables. `Property` uses spelling without resource-type prefixes, or spelling without prefixes from display names registered in `framework/mappings/aws/<service>.yaml display.name`. Only `EC2.VPC.Name`, `EC2.Subnet.Name`, `EC2.RouteTable.Name`, `EC2.FlowLog.Name`, and `S3.Bucket.Region` are design-only exceptions.
- CloudFormation provider schemas in `framework/materials/cloudformation-schema/ap-northeast-1/` are authoritative for existence, types, `enum`, `pattern`, lengths, ranges, and `required` of CFn-derived selections. Apply `framework/rules/aws-resource-naming.md` patterns to CREATE design-only `.Name`; `S3.Bucket.Region` is a non-empty lower-kebab-case AWS region ID.
- Supplement character constraints absent from fixed schemas in existing literal validation. Match entire values of `IAM.Role.Description` against [official CreateRole pattern](https://docs.aws.amazon.com/IAM/latest/APIReference/API_CreateRole.html) (`[\u0009\u000A\u000D\u0020-\u007E\u00A1-\u00FF]*`), and `EC2.SecurityGroup.GroupDescription` against [official CreateSecurityGroup allowed characters](https://docs.aws.amazon.com/AWSEC2/latest/APIReference/API_CreateSecurityGroup.html) (alphanumeric characters, ASCII spaces, `._-:/()#,@[]+=&;{}!$*`). Do not unify constraints; report files, resources, properties, and violation reasons. Do not apply to display Comments or automatically translate/replace invalid formal property values.
- Do not create non-catalog rows other than the above 5 design-only property types. Generated current identifiers also use the `IDENTIFIER_OUTPUT` catalog properties described below. Place derived documentation fields or implementation information in minimal necessary notes outside tables.
- Do not list all catalog fields; include only selected required design fields.
- Do not put IaC template paths into tables as AWS resource properties. Write implementation notes in prose sections outside tables.
- Omit rows themselves for unused optional properties. However, do not omit `EC2.VPC.Name`, `EC2.Subnet.Name`, `EC2.RouteTable.Name`, `EC2.FlowLog.Name`, S3 Bucket `S3.Bucket.Region`, or mandatory `EC2.VPCEndpoint`/`EC2.Instance` Name tag `Tags[].Key`/`Tags[].Value` for CREATE. IMPORT absence of Name tags may be omitted, but S3.Bucket.Region is required for both modes. Do not create explanatory non-schema properties beyond these or write sentinel values such as `not-used`, `none`, or `UNSET`.
- Do not omit root properties specified in schema `required` and present in properties selection lists.
- Properties missing mandatory items may be retained as design inputs, but do not generate detailed-design Markdown/JSON artifacts, including temporary files. Directly validate authoritative properties; report resources/properties with missing rows, empty or unconfirmed values. Retain existing generated outputs; do not infer or automatically fill values. Proceed to generation only for services with all mandatory items; do not treat tasks with remaining shortages as completed.

`Description` briefly describes in Japanese what the row's `Property` configures, identifies, or controls. Omit repetitions of target resource names evident from headings/`Property`; write only attribute meanings. However, retain names distinguishing referenced resources or communication sources/destinations. For grouped-resource rows too, judge against the resource owning that row's `Property`. Do not write the following.

- Decision states such as `確定済み設計値`, `選択済み`, or `承認済み`
- Decision makers such as `人間が選択した` or `human-selected`
- Descriptions consisting only of classifications such as `共通タグ` or `リソース固有タグ`
- Design value sources, decision processes, update evidence, or verification results
- Descriptions merely rephrasing `Value` without meaning

For example, write `使用するIPv4アドレス範囲` for VPC CIDRs, `埋め込む権限ポリシーの名前` for inline policy names, and `所属するプロジェクトを識別するタグのキー` for project tag keys. Write `一意に識別するID` for `EC2.Subnet.SubnetId` and `配置するAvailability Zone` for `EC2.Subnet.AvailabilityZone`. Retain names for references, such as `所属するVPCのID` for `EC2.Subnet.VpcId` and `通信元として許可するSecurity GroupのID` for `SourceSecurityGroupId`. Do not save update rationale or verification results in detailed designs; follow existing rules for observed values or completion reports.


## Folded JSON in detailed designs

Generate structured settings and policy documents as fenced JSON inside collapsed
`<details>` sections after the owning Resource's configuration table. The Value cell
links to the section in the same Markdown. Generate no separate JSON files or links
to them. Display empty arrays (`[]`) and objects (`{}`) from row values inline in
the Value cell. Preserve existing service-specific displays that project structured inputs
into individual settings or Resource links. Keep every key, value, and array order
in JSON displayed as a document, including Version and Id in policies.

The authoritative input is `desired.row.*.document` or the structured value in
`desired.row.*.value`. Existing Model JSON artifact links continue to identify
documents and supply the Value cell's link labels, with only a trailing `.json`
removed. Structured row values without an artifact link use `JSON` as the link
label. Validate artifact ownership and uniqueness without reading a separate
file. Do not migrate these Model values just to change the display. Resolve
formal references in memory and compare the saved Markdown
against the expected rendering. Do not write resolved ARNs back to the Model or
infer missing identifiers. Preserve existing secret and identifier display rules.

Keep generated sections in the owning Resource's display block. Retain existing
policy anchors, IAM trust and inline policy labels, and the policy document's
schema and statement checks. Inline policy names still come from the immediately
preceding PolicyName row. IAM inline Statement Sid remains limited to 16 characters.

A service-scoped display migration can retire old Model-owned JSON files when
those exact paths are authorized. Preserve unrelated files.

## Links and anchors

- Authoritative Resource references, including `parentReference`, are `$modelRef` objects with exactly `logicalId` and `attribute`. Resolve them structurally through the shared target-local logical identity and attribute/type contracts. Markdown Resource links are not Model inputs.
- Generated Value columns use relative Markdown links with confirmed display names or observed identifiers as labels. Place explicit `<a id="<saved-anchor>"></a>` anchors before headings or at the existing grouped-child marker position. Preserve the logicalId's case. Name changes do not change these anchors.
- Same-type resources with equal names still have different fixed logicalIds. Config Recorder/DeliveryChannel and grouped children use the same typed-ID rule; no name normalization disambiguation is needed.
- Other-file example: `[flow-role](iam.md#iam-flow-role)`. Same-file example: `[flow-log](#vpc-flow-log)`.
- Validate generated file/anchor existence, without treating those links as Model authority. Valid logical references produce links even when physical resolution is logical-only, pending or unresolved. Confirmed identifier outputs use confirmed Observed labels under existing display rules; otherwise use the existing Resource display name, label or logical/type fallback. Never recover arbitrary labels, guess anchors or invent IDs. Missing/ambiguous logicalIds, invalid attributes/types/scopes and missing/invalid/ambiguous saved anchors do not produce normal links.
- IaC generation resolves typed Model references and explicit engine correspondence/attribute. CloudFormation uses cfn-logicalId for Ref/GetAtt; Terraform uses its resource attributes. Do not emit raw Markdown Resource links or display labels into AWS settings. IMPORT targets still require approved existing handoff designs.

### Limited Route53 ImportValue notation

Only `Route53.RecordSet.AliasTarget.HostedZoneId` additionally permits the exact Model
notation `Fn::ImportValue: <ExportBase>${Suffix}`. ExportBase is a fixed PascalCase
name matching `[A-Z][A-Za-z0-9]*`; `${Suffix}` occurs exactly once at the end.
This denotes ImportValue of an Export name composed with Sub, not arbitrary YAML.
Permit the expression alone (optionally backtick-quoted), or as the entire label of an
unquoted file-level link, for example
`[Fn::ImportValue: QuickSightWebsiteInterfaceEndpointHostedZoneId${Suffix}](vpc-endpoint.md)`.
The link destination must be an existing service design in the same target directory,
with a single lower-kebab-case `.md` filename. Reject external/absolute paths, traversal,
queries, fragments, missing files and symlinks escaping that directory. The link is
explanatory; it does not prove Export ownership or return values.

Model input and Markdown validation share this syntax/link check. Reject unknown or
nested functions, empty/whitespace-containing Export bases, missing/repeated/misplaced
Suffix, other variables, malformed substitutions/links, extra text and use of this
notation on other properties. A file-level link for this property must use the exact
permitted expression; ordinary anchor references retain their existing checks.
Do not compare accepted expression text with the provider's HostedZoneId length limit.
Retain provider type/length/enum/pattern checks for ordinary literals. This exception
does not verify Suffix values, Export existence/ownership or resolved return type/length;
IaC and deployment preflight retain those responsibilities and their existing checks.

## Generated values and deployment state

- Place required non-ARN generated current identifiers as formal catalog properties designated `IDENTIFIER_OUTPUT` in `framework/materials/aws/*.properties` at catalog-order positions in corresponding resource tables, rather than independent sections. Do not create synthetic labels such as `VPC ID` or `Subnet ID`.
- Before deploying uncreated resources, identifier output row values are `PENDING_DEPLOY`. For example, `Description` of `EC2.VPC.VpcId` is `一意に識別するID`, expressing only attribute meanings rather than prefixes or retrieval sources.
- Follow [observed-values](observed-values.md) for retrieval, updates, and propagation to all referencing sources; display Comments retain attribute meanings.
- For resources whose ordinary catalog properties such as human-selected names serve as current identifiers, use those properties; do not create duplicate non-`IDENTIFIER_OUTPUT` rows.
- Track old physical values in Git history and AWS/IaC deployment history; do not save them in detailed designs or scenario evidence.
- Runtime Model retains anchor-resolved logical references as `desired.*` and Markdown display text or identifier output values as `observed.*` under the same row keys for identifier output/reference rows.

[Pre-Deploy reference example](detailed-design-samples.md#pending-reference)

[Post-Deploy reference example](detailed-design-samples.md#deployed-reference)

[Resource's own identifier output example](detailed-design-samples.md#identifier-output)

## CloudFormation S3 placement display

Do not generate TemplateBucket/TemplateKeyPrefix `Property | Value` tables. A template bucket may be specified directly or as a same-target S3 Model reference; Artifact buckets retain their existing reference requirement. If model configurations exist, output hidden `<!-- templateBucket: <value> -->`/`<!-- templateKeyPrefix: <value> -->` comments, retaining structural checks and saved-output comparison. Only if artifact mappings exist, generate `## S3配置` and `### 配置ファイル` (`No. | StackName | Resource | Property | Source | Bucket | KeyPrefix`) after Stack listings. No. is sequential display order, Resource is CFn logical ID, and Bucket is a BucketName-displaying same-target S3 design link. This displays deployment inputs, not AWS property tables. Continue omitting Deployment configuration tables displaying MaxConcurrentStacks. Retain existing stack displays without placement specifications. Follow CloudFormation S3配置 in `model-information.md` for authoritative fields/examples.
