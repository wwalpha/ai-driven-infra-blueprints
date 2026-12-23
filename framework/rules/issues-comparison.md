# Comparison and offline lint

## Comparison coverage

Desired properties are authoritative. Use validated recorded identifiers only as reference evidence. Never use generated Markdown as desired authority. Use CloudFormation formal catalog types, `cfn-logicalId`, stack models, per-stack parameters, and target context. Only explicit `cfn-logicalId` and declared Stack mappings establish CREATE correspondence; do not infer unconfirmed mappings. Read only reference-target model information for external services; do not expand investigation scope.

Supported scope: literals, values with confirmed schema types, nested objects/ordered arrays, JSON documents/policies, Ref/GetAtt resource identities and attributes, parameters/defaults, Condition/If/Equals/And/Or/Not, parameter/pseudo-only Sub/Join, Select/Split/FindInMap, formal independent children, and inline children with unique parent Refs. Retain formal conversion of model `.Name` to Name tags and exclusions such as S3.Region/identifier outputs. Unselected settings present only in IaC are not violations. Tag arrays use formal key matching. IAM policy Statement arrays and ManagedPolicy role attachments compare without order while retaining duplicates; other arrays retain order and duplicates. ManagedPolicy Roles includes proven attachments through same-stack Role.ManagedPolicyArns. CodeBuild environment references require the explicit variable Type and a supported producer contract; secret selectors and KMS aliases retain their identity. Compare the whole object/document when specified as a whole.

For formal references, validate the receiving leaf, Producer type, unique active Stack
mapping and Ref/GetAtt return attribute. The same symbolic Resource and permitted
attribute suffice without a physical ARN. Apply this to DataZone domain and blueprint
roles, Connection access and Glue role/KMS/network fields, and LakeFormation admins.
Keep unresolved leaf paths and reasons, IMPORT handoff states and independent sibling
differences. Retain masking for dynamic secret references.

ProjectProfile EnvironmentConfigurations may use explicit nested projections for
multiple parents. Flat ParameterOverrides require one parent Name, a Name per child,
complete selected columns and consistent Model numbering. Keep duplicate names,
order, counts and omitted optional fields. Ambiguous membership stays uncompared.
Never derive membership from IaC or persist comparison indexes.

For SQS Queue KmsMasterKeyId distinguish KeyId, KeyArn, AliasName and AliasArn.
Resolve ImportValue through one active Export in scope using each Stack's own
parameters and Conditions, then evaluate Output.Value (KMS Key Ref returns KeyId).
An Export name alone cannot establish identity.

Other local KMS comparison contracts include Athena WorkGroup result encryption
(`KeyArn`, `KeyId`, or `AliasName`), Logs LogGroup `KmsKeyId`, Glue SecurityConfiguration S3/CloudWatch
`KmsKeyArn`, and CodePipeline ArtifactStore encryption key ID (the latter three accept
`AliasArn` only). Check both Model and IaC forms before comparing values. A prohibited
form is a difference even on both sides; different forms are never equivalent. Keep
same-form physical values unconfirmed when local inputs cannot prove them. Alias ARN
derivation uses the explicitly mapped alias name and its owning stack context, not a
fictional CloudFormation Alias GetAtt attribute. This does not apply new KMS rules to
other services, IAM permission resources, or arbitrary CodeBuild environment strings.
Local ARN comparison also supports explicitly named Logs LogGroups, CodeBuild Projects,
and default-bus EventBridge Rules, including concrete Sub/Split/Select expressions.
SQS QueuePolicy Model GetAtt resolves only through its current stack's validated resource
mapping and supported attributes; missing/inactive resources and cross-stack guesses
remain uncompared. These local contracts do not enable AWS or deployment evaluation.

Uncompared: Terraform (no existing reliable local mapping/evaluator), Transform, ImportValue with unresolved lookup or expression, unknown attributes/nonunique mappings, unsupported expressions, and unconfirmed values/types. This is not a configuration marking all resources unsupported. IMPORT itself is not generated; absent IaC is not missing. Explicit missing CREATE templates/resources/properties are non-blocking differences. Input syntax/read/save failures are errors, not success.

### Existing IMPORT parameter handoffs

For local comparison only, retain each validated `$modelRef` to an IMPORT identifier
until comparison of the corresponding active CREATE property. Require the formal
Stack, template, logical ID, resource type, producer attribute and receiving
contract. Preserve Model key and JSON Pointer through nested projections and the
existing ordered, keyed or unordered comparison. Only the active IaC expression
can supply evidence. A literal, a similar name or an identifier found elsewhere
cannot.

Accept a declared Parameter Ref with a compatible scalar value from strict Stack
inputs (explicit value or applicable Default). For ImportValue, independently
evaluate the import and Export names in their own Stack contexts, including actual
parameters, pseudo parameters and Conditions. Require a complete search of registered
Stacks in this environment and target, the same partition, execution account and
Region, and exactly one active Export in another Stack. Trace its Output.Value to
the supplying Parameter. Retain only masked evidence in detail. Cycles, unknown
conditions and unsupported expressions remain unresolved. Input and evaluation
errors retain their own classification.

Compare the effective value with the validated recorded identifier only after
proving the path. Equality is `matched` and inequality is `difference`. A missing
handoff leaves the specific leaf deferred. Keep independent differences and the
existing property-level record counts, including one parent record for multiple
matched leaves. A proven path grants no new handoff design, approval, ownership,
Deploy permission or AWS verification. Preserve explicit restrictions and
existing specialized reference contracts.

Keep the comparison categories distinct: `deferred` means reference comparison is on hold; `excluded` means outside the current comparison; `uncompared` means reference resolution/comparison could not complete; `error` means a processing/evaluation failure. Retain existing supported local IMPORT resolution paths. Where validated producer/receiving contracts reach the IMPORT handoff check, select the phase from authoritative observations (not rendered labels):

| Authoritative observation | phase | category |
| --- | --- | --- |
| Identifier observation absent | `unobserved` | `deferred` |
| Identifier observation is `PENDING_DEPLOY` | `pending_deploy` | `excluded` |
| Identifier is valid but the active local handoff is unproven | `awaiting_handoff` | `deferred` |

Invalid identifiers/contracts retain their existing uncompared/error classification; they are not normal waits. All six record categories (`matched`, `difference`, `deferred`, `uncompared`, `error`, `excluded`) remain in the v6 artifact and record counts. Only difference/uncompared/error records enter `iac_issues` and Issue category counts; deferred/excluded records have no Issue ID. `iac_status` priority is error → partial (uncompared or deferred) → differences → complete match → no compared records. Deferred is partial, never matched or complete. `pending_deploy` requires no comparison at present: it contributes neither uncompared/deferred nor partial/repair-required status; excluded-only scope is no compared records, not equality.

Only catalog-confirmed API-only `Macie.ClassificationJob` is explicitly excluded from CloudFormation comparison with reason `CloudFormation非対応のAPI専用Resource`. Count these resources separately from PENDING_DEPLOY in Markdown and retain each in excluded detail without Issue ID or repair action. Exclusions alone give no compared records. Implementation, AWS existence and settings remain unverified. Retain API schema/catalog, required properties, identity, naming, references, bucketDefinitions/S3, scheduleFrequency and Markdown integrity validation. Keep lint not_applicable. Preserve other API and unsupported type classifications.

Normal Markdown shows `PENDING_DEPLOY（比較対象外）` as a dedicated count, separate from the Issue category `CFn非対応・比較対象外`; it omits these excluded records' causes and details. Deduplicate parent/child propagation by consumer service/resource and structured cause for this count; raw excluded record counts remain separate. Retrieve retained causes through `detail --section iac --record-category excluded`; use `--record-category deferred` for deferred records. These record filters cannot be combined with Issue category/ID filters. Deferred/excluded alone do not create ordinary issues or fail scan validation; retain independent ordinary diagnostics, unverified scope and processing errors.

## IaC report grouping and publication

Aggregation runs once over finished comparison records, using dictionaries and deterministic keys. A missing file groups by environment/target, structured cause kind, missing path, and action. Direct missing-template diagnostics and propagated `export-search-incomplete` metadata share that action; these prove comparison search interruption, not direct producer/consumer dependency. Different missing inputs remain separate. Selected direct setting differences group by template, Stack, service/resource/property, difference kind, and response; uncertainty is never merged by prose similarity. Proven missing-template/parameter input actions retain 要対応 / 入力修正; missing inputs that only interrupt reference search remain 比較未完了, without confirming a setting difference. A shared missing-input group retains the direct proven action when it also has unresolved dependent members. Condition-disabled CREATE with unconfirmed design intent remains 要判断. Unresolved Export/Import remains 比較未完了, processing failures remain 処理エラー and unknown difference causes remain 原因未確定; do not promote every difference record to 要修正. CFn非対応・比較対象外 remains available for other unsupported resources. Investigation statuses and unresolved members do not establish equality or completion.

All comparison records (including matched/excluded), unchanged `iac_key` identities, masked field-display information and deterministic Issue-to-record membership belong to the execution's temporary artifact outside the repository. `iac_issues[].members` indexes the original `iac` list. `detail` retrieves category/Issue filters before offset/limit pagination without source reads or comparison. No persistent sidecar, embedded JSON, record restoration, old-result merge, or Markdown digest check.

`iac-issues.md` is replaced from the current valid artifact only. Never restore old results, human annotations, embedded JSON or out-of-scope Services. Existing `iac-issues.state.json` is ignored even if stale, malformed or inconsistent; do not read, write, migrate or automatically delete it. Do not replace state with another persistent file/cache. Only the two Markdown reports belong to the indivisible save batch; the Human file is read-only. Preserve destination authority, atomic writes and rollback of all outputs on failure. Saving performs no comparison, lint, full regrouping or input freshness checks. Ordinary CREATE/IMPORT logic remain unchanged.

## Offline cfn-lint and coverage

`issues.cfn_lint` plans independently of comparison success and decoded documents. CREATE/default Resources with explicit logical ID and declared Stack contribute raw templates; explicitly selected cloudformation-stacks contributes declared templates. IMPORT/API-only/Terraform are not_applicable. Missing or ambiguous mappings remain unverified without guessed files. Missing explicit templates are input_missing; malformed templates retain raw lint; missing, invalid or unsafe Stack parameter files leave that Stack unverified without stopping other Stacks. Reference-discovered outside templates do not expand the plan. Pass the Stack Model parameter JSON to cfn-lint and retain the parameter-applied run, excluding the additional raw default-value run. Deduplicate by canonical template and parameter paths, requested target region and lint policy, retaining every origin.

For those same explicit template/parameter pairs, run the shared CloudFormation Environment checks independently of property comparison and lint results. Check the declaration when referenced anywhere (including Conditions and Outputs), the single required or supplied value against the selected Target's effective environment (`envAlias` when present, otherwise `environment`), and component mixing in other inputs. Never substitute the expected value into comparison or lint. A matched property does not clear an input violation. Report it as an ordinary diagnostic for selected `cloudformation-stacks`, otherwise require ownership judgment. Keep raw parameter arrays out of Scan artifacts.

`utils.cfn_lint` confines cfn-lint private APIs to its adapter. A single imported helper forks a fresh child per deduplicated template; Windows uses a new Python process. Always reap helper/child, distinguish timeout/abnormal exit/protocol failure, continue independent jobs, and mark remaining jobs not_run when common schema/runtime is unavailable.

Use ConfigMixIn with explicit region/template/Stack parameter file/JSON format, validate conflicts, check effective template selection before Runner.run, and consume its iterator incrementally. Honor HOME/cwd rc precedence, Metadata, merge/rule configuration, parameters and suppression. Record requested/effective regions and effective config fingerprint. Do not invoke Runner.cli, stdin fallback, configured output_file, graph/update/output modes or lint_all batch assumptions. A missing runtime or unavailable required API is a processing error. Record the installed version without rejecting it solely by version number. Do not silently change requirements or deploy policy.

Keep requested/effective regions, configuration provenance and job coverage. Issue scans
do not aggregate lint dependency hashes/file sets or compare them between jobs, at scan
completion or before saving. Provider prerequisites are checked before access; child-only
offline replacements prohibit provider update/download and network access without editing
the installed package. Never persist config/parameter/secret bodies.

A known provider mapping whose schema cannot be read/parsed/constructed is a processing error even when the library absorbs its chained loader exception and yields no matches. Keep acquired matches and incomplete coverage; unknown types and intentional override exclusions retain their ordinary diagnostic provenance.

Normal Error is an ordinary candidate only when ownership is proven. E0000 is ordinary only with concrete parser/scanner/CfnParse/JSON/Unicode/root-type provenance from observing existing YAML/JSON loader calls; keep fallback and Match construction unchanged. I/O/internal/unproven decode failures are processing errors, including suppressed failures. E0001 defaults to processing (transform cause unproven); E0002/E0003, unknown severity and protocol/launch/timeout failures are processing. Iterator completion does not prove downstream rules ran; retain suppressed decode and transform coverage as unverified without promoting suppressed input diagnostics to exit 1/2. Warning/Informational remain separate non-numbered channels and remain outside ordinary numbered issues.

Use diagnostic Resources/logical-ID paths plus explicit origins to prove one selected owner. Common/multiple/unknown owner Errors require judgment and explicit diagnostic_assignments; selected cloudformation-stacks may own common errors. Proven outside-resource findings remain scope-external diagnostics. Never assign to the first service by convenience or confuse a scope-wide failure with an outside resource finding. Retain Rule ID, severity, path, position and provenance. Merge NoEcho defaults/effective parameters and known comparison/Model secrets into redaction before final artifact construction; malformed decode text is withheld. Mask before shortening; reports/detail never restore secret text.
