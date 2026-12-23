# Derived views and generation

## Policy derived views

- Retain policy/configuration JSON bodies as compact JSON in each service model's `desired.row.*.document`. Existing document links in `desired.row.*.value` identify the documents in the Model. Generate collapsed JSON directly from the Model; the generated Markdown is a display and does not become a design input.
- Do not duplicate in the model the generated ResourceName/Comment table in the resource listing or displays within `<!-- policy-tables:start -->`–`<!-- policy-tables:end -->` and IAM's `<!-- iam-policy-tables:start -->`–`<!-- iam-policy-tables:end -->`. Do not save policy anchors, headings, collapsed JSON displays, Statement tables, or configuration tables as `desired.note.*` or additional resources.
- Omit separate Property/JSON/Version/Id metadata rows from derived displays for all services. Continue retaining the original configuration row's property and JSON link in the model, and Version/Id in the authoritative `desired.row.*.document`.
- When changing policies, update model `document` first, then generate and validate the folded JSON in Markdown with the integrated task loop (`--write`). Independent read-only validation rejects mismatches between the Model projection and the Markdown.

## CloudFormation deployment policy

StackName normally omits numbers. The following are optional examples using numbers to distinguish multiple stacks with the same purpose. Model entry IDs `001`/`002` and StackName numbers are independent; do not append entry IDs to names.

```properties
desired.deployment.maxConcurrentStacks=2
desired.stack.001.name=cfn-stack-app-dev-job-01
desired.stack.001.template=job.yaml
desired.stack.001.parameters=job-01.json
desired.stack.001.deployOrder=10
display.stack.001.comment=日次集計jobを配置するstack
desired.stack.002.name=cfn-stack-app-dev-job-02
desired.stack.002.template=job.yaml
desired.stack.002.parameters=job-02.json
desired.stack.002.deployOrder=10
display.stack.002.comment=月次集計jobを配置するstack
```

- Use StackName as identity; do not combine separate stacks with the same template. Parameter files are stack-specific.
- The effective value when `MaxConcurrentStacks` is omitted is 1. Generated Markdown retains the effective value in hidden HTML comment `<!-- max-concurrent-stacks: N -->`, preserving restoration to the formal model value and mismatch detection. Specify it explicitly in new designs.
- Each stack requires a human-confirmed `DeployOrder`, validated by generation/validation/controller. Do not infer it from listing order. An explicit design/migration task changes the authoritative inputs while retaining existing entry IDs, names, templates, parameters, and comments, then generates and validates Markdown with the integrated write loop.
- The same DeployOrder and the same Template are allowed. Do not add `DependsOn`, `AfterStack`, `DependsOnStack`, or `Dependencies`.
- Display in ascending numeric DeployOrder, then ascending string StackName; No. is a sequential display number. Do not change model entry IDs or comment membership through sorting.

Deploy checks the Model dependency index and only the current execution slots' known Observed owners/consumers before delivery or ChangeSet creation, then checks ChangeSet removals before execution. The index and first-used Model snapshots are checked once per process through the shared session cache; saved READY state does not replace these checks. Physical identifiers and actual Outputs remain post-success checks. Bootstrap a missing index offline with `python framework/scripts/model/cli.py index --repository-root <project-root>`; Deploy never rebuilds it.

Canonical Model publication updates owner/reference metadata for desired changes and only file revisions for Observed changes, in the same rollback-protected transaction. Unchanged index content is not rewritten. Direct file edits outside the guarded Model publication API cannot guarantee index freshness: first-used snapshots are compared with the index, but newly added owners or incoming references in otherwise unselected Models cannot be detected completely without a full scan. After such edits, explicitly rebuild the index offline before Deploy; the index alone does not prove freshness.

### Resource-level CloudFormation identity

Resources created with CloudFormation retain confirmed `<StackName>-<template Resources key>` in the service model's own `desired.resource.<番号>.cfn-logicalId`. Split at the last hyphen, retaining hyphens within StackName. Template resource IDs cannot contain hyphens. Example:

```properties
desired.resource.005.resourceType=S3.Bucket
desired.resource.005.cfn-logicalId=cfn-stack-venusinf-dev-s3-cde-AuditLogBucket
desired.resource.005.logicalId=S3_Bucket_001
desired.service.identity.lastAllocated={"S3.Bucket":1}
```

The stack listing is generated from the same-target `cloudformation-stacks.properties`, retaining each fixed Stack ID and placementName.

Resource identity uses immutable typed logicalId; saved Resource references use original Markdown links and independent saved anchors. See [Resource logical identity](../docs/model-identity.md) for allocation, references and anchor preservation. Ordinary corrections validate the final entry/Row/Stack IDs and layout; dedicated operations preserve fields outside their explicit authority. Resource anchors are independent saved authority and are used by the common resolver to select producer Resources. Resource declarations select producerLogicalId; Stack/context selectors are unchanged.

CloudFormation CREATE resources with formal CFn types require explicit cfn-logicalId even when logicalId is present. Do not extend that requirement to IMPORT, Terraform or design-only types. Ordinary resolution has no old-ID/PascalCase fallback. Ambiguity is not permission to infer a mapping.

Markdown is a generated view and cannot be imported as Model authority. Preserve names, settings, observed values and their absence; do not derive identity from names, labels or display order.

## Properties-first updates and display generation

1. Before saving, check whether naming rules exist for resources to create, catalog selections, types/constraints, and unconfirmed values.
2. Update all confirmed environment-specific service properties first. Normally use `desired.service.*`, `desired.resource.*`, formal property `desired.row.*`, and required `observed.row.*`.
3. Validate changed Properties and their rule inputs; new Resources require all mandatory Properties. Generate selected Views independently of full Model quality. Generation retains required structure/reference/artifact checks, successful services and failed services' existing outputs; report actual generation failures separately from saved Model state. Do not restore Models from Markdown.
4. Before saving, compute reference warnings on the final candidate stage, including the selected service's own links and retained incoming links. Preserve generated views when possible. Reference-only generation inability retains saved views and reports the affected View generation state and scope; it neither cancels source saves nor requires a repair Task. Actual write failures retain service rollback/journal recovery and dependent revalidation; preserve unrelated successful saves and return nonzero for real failures.
5. For a managed ordinary Model-only correction, generate required Views once with `sync-model.py --write`, explicitly selecting the Task and required Change Impact scope. Review the diff and related checks, then invoke Worktree finalize on the running Task; its final candidate Change Validation is mandatory. For a standalone Design Task, run `python -X utf8 framework/scripts/blueprint-loop.py --mode task --write --task-file tasks/<task-name>.md`: common preconditions, all-target candidate generation/content validation, one all-target pre-save input comparison, publication, then output-dependent task/Acceptance checks execute in that validator process. No post-save regeneration, full readback/content validation or full input rescan is required. Independent read-only loops/validators retain saved-view equality checks. Do not overwrite properties or add Full Validation to ordinary Model corrections.

Retain the H1 title (including `# ...`) in `display.service.title`. Write resource functions, purposes, and roles in Japanese in `display.resource.<番号>.comment`. For types without name properties, derive the resource type as the display name if exactly 1 independent resource of that type exists within the same service and neither a selected Name tag nor an existing confirmed display label exists. In this case, do not require `display.resource.<番号>.label` or duplicate the type name into label. Use `### <catalog-resource-type>` for detail headings, the resource type for listings/ordinary reference links, and the saved anchor. Retain human-confirmed display names distinguishing multiple resources of the same type, or existing confirmed display names, in `display.resource.<番号>.label`. Even with type-name display, retain model entry numbers and immutable logicalIds; do not infer IaC IDs from type names. This does not apply to omitted name properties or missing mandatory Name tags. Generate display names for types with name properties from formal row values; do not duplicate them. `display.*` is display input; do not add it to catalog AWS properties or IaC settings. Use existing 3-digit formats for resource and row numbers.

JSON bodies and inline JSON objects/arrays must contain meaningful AWS configuration
values, without Markdown Resource links, including `$resource` operands. Reuse external
`desired.reference.*`, `format=identifier` and JSON Pointer metadata for confirmed non-ARN
identifiers; never invent physical IDs or resolve confirmed literals again. Existing
producer integrity, change-impact analysis and warnings still apply. Source publication
and generation reject embedded Resource links with Model, Resource, Property and JSON
Pointer diagnostics. Do not automatically migrate/overwrite existing Models, introduce
new reference syntax, or save reference-derived generated ARNs in Model authority.
Ordinary URLs and legitimate non-Resource JSON strings remain valid. Generated Markdown Resource links and
JSON artifact links remain supported.

For a CNAME `Route53.RecordSet.ResourceRecords`, select Interface Endpoint DNS names
with the existing intrinsic form `Select(1, Split(":", Select(n, $modelRef(DnsEntries))))`.
The typed operand keeps its logicalId and attribute; explicitly save the nonnegative entry index.
Do not use old Resource links or their `valueSelector` metadata. Comparison retains the
CNAME/Interface, Producer identity, same-scope Export/direct correspondence and extraction
proofs. Missing evidence stays uncompared; structural equality never proves runtime bounds
or current AWS values and never persists a generated DNS value.

Rows with JSON links require `desired.row.<番号>.document`; reject duplicate JSON keys, invalid constants, and non-objects. Validate the folded Markdown JSON against the projected document; do not store derived JSON Artifact hashes in the Model or require `artifactSha256`.

Model JSON retains typed `$modelRef` nodes as authority. `design_document()` preserves
authored structure; Model validation owns logical reference contracts. AWS JSON Artifacts
use `generated_document()` and the common Reference Value Resolver in both normal and
strict generation. Resolve confirmed references in objects, arrays and encoded JSON
strings, then apply `execution_document()`; never restore logical nodes in these Artifacts.
Compare saved JSON with this physical projection, not the authored logical document.
Markdown uses authored reference positions and validated logical contracts to generate Resource links independently of physical resolution. Existing Resource metadata and confirmed Observed values determine labels; no display-only Model fields are added. Invalid targets, attributes, types, scopes or saved anchors do not produce normal links. Producer self references are symbolic, use confirmed observations when present and never become physical literals; non-self chains retain cycle and drift diagnostics. Display and generated values never flow back to Model.
Unresolved references prevent the affected service's Artifact publication and report the
service, Producer and cause through Reference Diagnostics; other services continue.
Retained old outputs are not successful current generation. Model Change Validation and
publication remain independent of View generation; do not add a View validation gate or
require physical projection of every non-Artifact Model attribute.
Confirmed desired attributes can derive ARNs without observed values, including CREATE S3
BucketName. CREATE does not imply undeployed. AWS-generated identifiers require measured
values; never infer them. Observed PENDING_DEPLOY means the physical identifier is
unconfirmed, with identical reference resolution for CREATE and IMPORT: generated IDs
and ARNs requiring them are pending_deploy; ARNs derivable from confirmed attributes
remain resolved. PENDING_DEPLOY is invalid in desired values except the Mapping-defined
environment Values below. This does not change
resourceMode ownership, IaC/deploy eligibility or the approved Import acquisition flow.
Reject desired/observed conflicts rather than selecting one silently. Resolution reports
resolved/pending_deploy/unresolved with its cause and never writes values back to authority.
ARN assembly is shared with comparison, with ARN_SHAPES as the sole format definition.

Environment Value positions are defined only by `environment` metadata on AWS Mapping
properties. The common classifier handles CodeBuild PLAINTEXT Values, Lambda Variables
map Values, ECS container Environment Values, CodePipeline direct Values and encoded
Configuration EnvironmentVariables, and Glue's explicitly registered customer-driver /
customer-executor argument Values. Lambda Variables and ECS ContainerDefinitions are
Model-managed, displayed and acquired through their existing provider mappings.
CREATE and IMPORT have identical pending rules; neither mode proves deployment state.
A literal PENDING_DEPLOY with no identified dependency is allowed only in these Values
and retains an unknown-dependency diagnostic. Confirmed reference attributes retain their
real values; never guess IDs or query AWS at Model saving. Names, Types, ordinary IDs/ARNs,
CIDRs, whole JSON objects, secrets references and unrelated arguments gain no exception.
CodeBuild PLAINTEXT Resource links remain forbidden. Typed JSON references remain atomic;
ordinary JSON strings never become references through matching text.

Markdown, authoritative Model JSON and generated design JSON retain these pending Values.
Physical execution JSON requires resolved Values and fails only its owning service through
existing reference diagnostics. Successful design generation is PASS/complete even when
physical values remain unverified; report pending reference diagnostics separately with
their pending state, reasons and scope. Invalid references/definite input errors remain FAIL. A reference
pending deployment never defers/deletes design JSON. Failed services retain saved outputs
while independent successful services continue. Structural Model/artifact comparison,
service ownership, duplicate-definition conflicts and atomic rollback remain required. Desired Model/IaC comparison defers each pending Value
and compares
confirmed siblings, including encoded JSON and quoted Glue assignments. Observations are
not a new comparison source. CloudFormation resolves intrinsic functions in environment
variables during deployment. Literal PENDING_DEPLOY environment values are passed
through as strings.
Unstructured scripts, UserData, Event/Scheduler inputs and SSM parameter payloads have no
blanket environment exception; unproven indirect paths retain their ordinary rules.

Independent AWS configuration/policy JSON has no CloudFormation execution context. The
AWS submission boundary rejects internal Model nodes, nested Fn::*/Ref, unresolved
AWS substitutions and dynamic references, including JSON encoded in strings. CloudFormation
Template/Parameters loading also rejects internal Model nodes (including encoded strings),
while retaining existing CFn expression evaluation contracts. The existing
CFn evaluator may locally resolve supported expressions; unproven expressions retain their
design structure and warning and do not certify AWS readiness. Unresolved Model nodes fail
artifact generation for that service, reporting Model path, consumer/producer logicalId,
attribute, Property, JSON Pointer, status and cause. Other services continue; failed services
retain saved artifacts. Never guess missing values or persist reference-derived generated ARNs in Model authority; resolved ARNs remain valid generated Artifact values.
Generation and policy display use the corresponding projected document;
validate candidates before publication. IAM Resource/NotResource must be strings or arrays
of strings. Legitimate IAM variables such as `${aws:username}` remain literal strings.
CloudFormation templates and their IaC comparison evaluator retain their own semantics.

Human-confirmed `display.resource.<番号>.label` for types without name properties is valid as a display name even if it is the same string as the internal logical ID. The validator matches `desired.resource.<番号>.resourceType`, `logicalId`, and explicit label of the same number against corresponding detail headings. Reject reuse of internal IDs without labels or substitution with labels from other resource types or logical IDs. Retain model entry numbers, saved anchors, and desired/observed namespaces and values. Do not create Name tags, catalog properties, or IaC settings from display labels.

During generation, arrange ordinary properties in catalog row order without changing model row numbers or saved order. Move contiguous groups of the same array while retaining internal element and field order. Track consumption of selected input row IDs in the existing display transformations; allow deliberate multi-row aggregation and exclude Mapping-hidden rows. Reject missing or duplicate consumption without constructing an intermediate Model. Check values and comments with transformation regression tests and saved-output comparison.

Generate service-specific abbreviated properties, CodePipeline index/Configuration expansion, CodeBuild variables, GuardDuty Features, CloudTrail recording targets, Security Group horizontal rules, KMS Alias displays within parents, and policy tables from models according to existing display rules. Use local table normalization for existing structural, schema and link checks; never reconstruct a whole Model for equality.

Create/update explicit properties candidates through the shared Model save API. Do not infer IDs, labels, comments or placement from generated views.

## Formal properties and display verification

- CloudFormation string properties use common dynamic-reference validation, including embedded/multiple references. Validate `secretsmanager`, `ssm` and `ssm-secure` syntax before deferring resolved-value constraints (`minLength`, `maxLength`, `pattern`, `enum`, `const`) to deployment. Preserve ordinary literal constraints, property/type/structure checks, and SSM secure-property restrictions in the local utils/cloudformation/schema.py constant. Reject malformed/unknown references and EC2 UserData usage. API-only properties do not acquire CloudFormation reference semantics.
- Offline validation never retrieves secret/parameter values or proves their existence, access permissions or resolved-value constraints. Keep existing Model/property checks and authorized AWS ValidateTemplate; this does not certify all template-level property constraints. This policy does not change source authority, IMPORT guards, publication checks.

The following local display normalizations support table, schema and link validation. They do not reconstruct the whole Model or compare it with authoritative inputs. Do not use Markdown as design input or overwrite formal properties rows in ordinary tasks.

- `Glue.Job.DefaultArguments` and `NonOverridableArguments` retain authoritative JSON objects; expand only displays into per-key rows such as `DefaultArguments["--job-language"]`. Generate `<!-- glue-arguments-source: [<元property>,<元value>,<表示行数>] -->` in the first row, and restore original JSON format, whitespace, key order, string values, and comments losslessly. Check markers against regenerated displays and reject modified keys, values, comments, membership, row counts, and missing markers. Unicode-escape JSON `|`, `<`, and `>` within markers. Display original rows for empty objects; reject non-objects, non-string values, and duplicate keys. Do not save display keys or markers to desired/observed.
- Generate numbered displays of object arrays, nesting, and scalar arrays across all services through common processing. Reappearance of a direct field starts the next object element; reappearance of a child array denotes the next child element of the same parent. Include JSON array expansion and items typed as arrays in schemas whose formal paths lack `[]`. Display empty arrays as containers.
- Keep original Property, Value, Comment, Resource ownership and row order in the authoritative Model. Retain the expected display projection and formal source rows only in memory using the existing Model renderer/reference tables. Compare saved Markdown with that expectation before semantic analysis, then use the original formal rows. Reject gaps, duplicates, 0-based/leading-zero numbers, order or nested-parent violations, missing/extra elements, and changed values/comments/Resource ownership. Never embed array restoration metadata in comments or another persistent file; JSON element displays cannot reconstruct original JSON whitespace/representation. Independent parsers requiring that source must receive the Model or verified source rows, otherwise fail explicitly. Existing self-contained compact scalar diagnostics remain independent; they do not recover original JSON authority. Do not save display numbers to desired/observed.

- Validate consecutive 1-based element numbers in `EC2.Instance` `BlockDeviceMappings[N].<field>` and restore formal `BlockDeviceMappings[].<field>`. Each element starts with `DeviceName`; reject duplicate fields within an element, 0, gaps, reverse order, and leading-zero numbers. Retain model row numbers, order, values, and comments.
- Restore generated `Name` display rows for `EC2.VPCEndpoint`/`EC2.Instance` into 2 formal `Tags[].Key`/`Tags[].Value` rows of the same resource type using `<!-- ec2-name-tag: [<Keyの元の値>,<Keyの元のcomment>] -->` at the comment start and displayed Value/comment. Metadata is a JSON string array; Unicode-escape `|`, `<`, and `>`. Retain case-sensitive Name for Key and reject missing markers, invalid membership, formats, or Keys. Do not save design-only `.Name` or metadata in the model. Retain tags other than Name and absence of Name tags in IMPORT.
