# Observed Values Rules
Model correction does not require the old Model to be valid or unchanged. IMPORT Resources may be acquired repeatedly and updated or corrected. Safety is determined by Task change authority, necessary Human consent and the final Model integrity. IMPORT acquisition/registration remains exclusive to `/import`; `/aws-pull` additionally permits read-only comparison of existing CREATE Resources before its approved Model-only Task; ordinary `/update` may correct only the Resources and fields explicitly requested by the Human, without AWS acquisition authority. Dedicated merge/delete/retarget and value-preserving operations retain their own raw-value preservation checks.


## Dedicated import boundary

For `/import`, [IMPORT configuration authority](model-information.md#import-configuration-authority)
replaces the design validation/completion rules below: source and display transactions
are separate, and issues runs only when explicitly requested. Other workflows retain these rules.


## AWS comparison reads

For /aws-check and /aws-pull use the shared comparator. Keep the requested environment,
target, services and resources, configured profile, execution account and region fixed.
The API service can differ from the Model service. This does not authorize inventory of
unrelated resources, credentials, IAM changes, AWS mutation, execution or deployment.
Verify caller identity first. Never work around a denial with a different profile or transport.

The comparator uses the offline [AWS access reference](../scripts/aws_read_access.json)
and [request checks](../scripts/aws_read_access.py) on single and paginated requests.
Use AWS Read/List metadata and confirmed request selectors. Reject unknown or conflicting
metadata, mutation, permission management, execution, sensitive data and unsafe options.
Do not request secret material, echo raw responses or persist credentials, tokens or signed URLs.
Report the failed operation and sanitized cause. Missing selectors and failed reads are incomplete.

For a pending CREATE primary identifier, resolve the fixed placement through the same target's
Stack Model. Confirm the deployed stack name, logical ID, type, stable status and physical ID.
Use that ID for Cloud Control GetResource. Check the returned type, identifier, ordered schema
components and known values. List selectors must select exactly one matching record.
Never save a guessed component, name-only match, ambiguous identity or raw physical ID.
Only a confirmed Mapping output can enter an existing self-referencing identifier Row.
Keep snapshot and publication checks, ARN restrictions and separate settings approval.
The check workflow never saves Model changes. IMPORT and standalone audit scopes remain separate.

## Identifier lifecycle

[Service Model templates](model-templates.md) defines the authoritative inputs.
Persist actual observations in environment/service properties; runtime Models
restore property/comment from desired metadata. Markdown and external JSON are generated outputs.

- Observed values are the minimum necessary machine-readable values obtained from the current deployment, not scenario evidence.
- Environment/service observed.row.*.value is the authority for observed values; generate detailed design catalog `IDENTIFIER_OUTPUT` rows and all references from it.
- `scenario-test` tasks may read runtime Models and authoritative source inputs but must not change them.
- Collect only values needed for follow-up configuration, links, connections, operations, and future task inputs.
- Valid examples include actually needed VPC IDs, Subnet IDs, Route Table IDs, Security Group IDs, EC2 Instance IDs, private/public IPs, DNS names, endpoint addresses, and hosted zone IDs.
- Do not save reference-derived generated ARNs in Model authority or `observed.*`. This does not prohibit ARNs resolved from formal Model references in generated Markdown/JSON Views or change existing permitted Human-specified/acquired ARN inputs.
- ARNs may be obtained transiently when AWS APIs require them.
- `QuickSight.Group.Arn` is an ARN output and is excluded through `HIDDEN_PROPERTIES`: retain its catalog marker for transient `QuickSight.DataSource.Permissions[].Principal` references, but never persist its value as a Model row or display it as an identifier row. Use the Group resource link and `GroupName` display label for the reference; generated Principal JSON may contain its resolved ARN.
- Human-provided design ARNs such as AWS managed-policy ARNs are not observed values and may remain in `desired.*` as necessary design inputs.
- Generated fields whose current values do not yet exist must be `PENDING_DEPLOY`; Markdown link display text for all properties referencing that identifier must also be `PENDING_DEPLOY`.
- `PENDING_DEPLOY` is prohibited for CIDR items such as `CidrBlock`, `DestinationCidrBlock`, and `CidrIp` in both detail tables and resource overviews. Display confirmed CIDRs even before deploy; ask the human if unconfirmed. The same applies to reference link display values and arrays, with no exception even for CIDRs marked as identifier outputs in the catalog. Retain PENDING_DEPLOY allowance for generated IDs such as `VpcId`.
- Retain current physical values only while resources currently exist. For replacement, reflect only new values in identifier output rows and all references.
- Do not transcribe past values into scenario evidence.
- Do not assume old IDs are current based only on old result files.

## Local mapping validation

For [local Issues comparison](issues-investigation.md#existing-import-parameter-handoffs), a validated IMPORT observation may be compared transiently with the active Parameter value after proving the path. Missing and pending observations retain their separate phases. Never copy the observation into desired values, acquire new observations or infer AWS state from this proof.

- For child resources integrated into parent model rows without identity, resolve mappings from the parent type/parentProperty in `resource-layout.json` and the template's valid parent Ref. Validate the parent's CREATE classification, formal type, explicit cfn-logicalId, and child setting row existence; require Validation scope for deploy/observation operations; reject duplicate ownership of same-type children under the same parent. Do not require independent resource metadata or identifier rows for children or collect their physical IDs. Stop without guessing if parent references are unresolved or mismatched.
- Exclude `HIDDEN_PROPERTIES` not saved in models, such as `CodeCommit.Repository.RepositoryId`, from mandatory identifier row/Outputs validation and observed collection. Retain validation of other identifiers.
- Since Ref/Id return ARNs for `SecretsManager.Secret.Id` and `SecretsManager.RotationSchedule.Id`, existing `HIDDEN_PROPERTIES` exclude them from non-ARN identifier collection, mandatory Outputs, propagation, and display. The catalog `IDENTIFIER_OUTPUT` marker alone does not establish a persistable non-ARN identifier. RotationSchedule retains existing anchor/logical-id metadata and the formal SecretId parent logical reference; do not require Id rows. SecretId display uses the parent's confirmed Name; do not save reference-derived ARNs or fictitious IDs in Model authority, or add hidden identifier rows. Retain template Ref/GetAtt/ImportValue and transient ARN use at API time.
- `LakeFormation.Resource.Id`, `LakeFormation.PrincipalPermissions.PrincipalIdentifier`, and `LakeFormation.PrincipalPermissions.ResourceIdentifier` are likewise hidden from identifier collection, required rows and Outputs, propagation, and display because their values may contain ARNs. Preserve existing Model rows without collecting or rewriting them; retain CloudFormation Ref/GetAtt/ImportValue and resource ownership independently.

The CloudFormation controller directly matches each model resource's `cfn-logicalId=<StackName>-<Resources key>` using common implement/deploy validation in `model/adapters/observed.py`. Do not use a separate mapping table. Resource correspondence requires explicit cfn-logicalId and Stack identity. Exclude resources with direct IDs from name searches; do not fill invalid/missing IDs by fallback. Evaluate Conditions using stack-specific parameters/defaults and account/region/StackName; exclude false resources from matching, identifier validation, and ownership decisions. Stop for unresolved, cyclic, or non-boolean conditions. Stop with `AMBIGUOUS_OBSERVED_MAPPING` for mapped CREATE classification, formal type, uniqueness, or catalog row/declared Output/actual mismatches. Do not infer mappings from names, file order, or past physical IDs.

Local implement preflight needs no Task contract and validates only the explicit environment/target-directory/StackNames, including services outside an active Task Validation scope. This read-only exception does not extend to ordinary mapping, observed writes or destroy. Target-local ownership metadata reads do not authorize other Stacks or all-service quality validation.

Local implement preflight excludes formal resource types whose Model resources are all IMPORT without cfn-logicalId, including identity-free settings of an excluded parent. These resources require no creation mapping or identifier Outputs. Mixed CREATE/IMPORT types and unknown types retain strict mapping checks; explicit cfn-logicalId on IMPORT remains invalid. Conditions and integrated parent references are still checked. Deploy, deletion and observed synchronization retain full template ownership checks; local exclusion does not authorize creating or deleting IMPORT resources.

Confirm declared Output Value is the target logical resource's Ref or GetAtt of the corresponding formal attribute. A complete, valid Output remains usable if an optional additional API is denied or times out; an actual disagreement between confirmed sources remains unconfirmed. Compare only Parameters needed for identity evidence and Conditions, and never expose NoEcho values. Lambda Permission observations require a unique statement tied to its confirmed function, qualifier and Sid; unresolved expressions remain unconfirmed. Establish observation sources independently for each row: use PhysicalResourceId only when its equivalence is established, or a verified read-only service or Cloud Control getter with unambiguous resource identity. A missing Output is not evidence of a missing resource; report unsupported or unconfirmed acquisition without guessing. Reject generated ARNs.

## Collection and propagation

- Patch permitted observed.row.*.value fields first and regenerate Markdown with `framework/scripts/sync-model.py` for current CloudFormation Deploy observations regardless of attempt result; other infrastructure phases retain their success condition or read-only retrieval of existing resources selected by the human in a `design` task.
- The explicit Model-only `/update` merge/delete branch may transfer already recorded observations or remove only the selected IMPORT observations, under its exact-diff guard; it performs no retrieval.
- Also treat `Macie.ClassificationJob.jobId` and `QuickSight.Group.PrincipalId` as persistable API catalog `IDENTIFIER_OUTPUT` values. In authorized design retrieval, use `DescribeClassificationJob` or `DescribeGroup` after the required human selection. Do not expand discovery to CFn Outputs or stack resources; do not persist Macie response `jobArn`, statistics, or execution status.
- Existing-resource retrieval directly reflects differences only for chatbot-selected properties into detailed design desired values and necessary non-ARN generated identifiers into observed values. Do not change unselected properties or resources.
- For `/aws-pull`, directly save confirmed identifiers of the selected service's existing CREATE Resources from the same read-only acquisition under a scoped Model-only Task. The settings Review and its approval apply to desired changes. Preserve existing observations when acquisition or identity is unconfirmed.

Retrieve IMPORT settings and update their observed values only via the authorized import design workflow. Collection and output addition from CloudFormation/Terraform below apply only to CREATE; do not migrate to Stack/state management or change AWS settings for IMPORT.
- CloudFormation identifies target resources by detailed stack design StackName and the executed template's LogicalId, matching service detailed designs. Stop without guessing if mappings are ambiguous. Obtain necessary non-ARN identifiers from confirmed stack Outputs, equivalent stack resource `PhysicalResourceId`, or a verified read-only AWS getter associated with that resource. Confirm equality when multiple sources provide the same value; report mismatches without saving them. Even if multiple stacks use the same template/LogicalId, reflect them in separate design resource rows.
- Terraform obtains necessary non-sensitive identifiers from root module `output`. Read state resource attributes read-only only when target outputs are absent; confirm equality if both are available for the same resource.
- CloudFormation Outputs support explicit stack dependencies and external reference contracts; do not require or add them solely for Model observation. Preserve declared Outputs and Export/ImportValue validation. Terraform retains its output and read-only state rules.
- Map retrieved identifiers to formal catalog `IDENTIFIER_OUTPUT` properties. Stop without guessing unless the mapping is unique.
- After updating producer identifiers, regenerate affected reference displays. Do not infer an already executed Consumer resource setting from a changed Producer. Preserve its independently observed setting. Generation updates Markdown link display text. Do not change reference source `Description`, link target paths, or anchors.
- After updates, regenerate Markdown and use the validator to confirm equality of identifier outputs and all references. Do not save reference-derived generated ARNs in Model authority or `observed.*`, secrets in any output, or old physical IDs as current observations.

Plan all updates and reference propagation and check task scope before writing observed only, then generate/validate per service with existing sync-model. Do not write models if ambiguity exists. On generation failure, retain models as the authority and retry synchronization in the same session.

Observed synchronization uses the same mappings validated before deploy and reconfirms them on resume with the immutable input guard and common validation. For Remove, validate the change set's formal type and mapping before execution even if the new template Condition is false or the resource is absent. Do not infer new owners during post-deletion synchronization; return identifiers and references to PENDING_DEPLOY only when physical destruction by Delete/Snapshot is confirmed. Retain them and stop for Retain/unknown policies.

For a Remove omitted from the new template with no current Model owner, SDK Deploy
verifies the old Stack resource against the ChangeSet's Stack ID, logical ID, formal type,
and physical ID before approval review and again before execution. Require Delete/Snapshot
and retain explicit ChangeSet approval. A present, invalid or ambiguous Model claim retains
strict mapping validation. The old resource has no Model write destination. Confirm the
removal through execution-bound evidence and use the destination Stack's own mapping and
AWS observations for any Model updates.

## Destroy synchronization

- After destroy, return identifier output rows and all references to `PENDING_DEPLOY` and regenerate Markdown.
- Track obsolete physical IDs and past values in Git history, CloudFormation/Terraform, and AWS deployment history.

Explicit Stack destroy retains the existing rule: after destroy, return identifier output rows and all references to `PENDING_DEPLOY` and regenerate Markdown. Retained/DELETE_SKIPPED resources are reported; this does not introduce different identifier semantics for Stack destroy. The Remove/update retention rules above remain unchanged.

Before deletion, `model.adapters.observed.destroy_plan()` resolves explicit model-owned cfn-logicalId, catalog non-ARN identifier rows, incoming references and exact observation-bearing properties/generated Markdown/JSON paths using shared parsers/reference scanning. CREATE designs lacking cfn-logicalId may remain unimplemented: when their non-ARN observed output identifiers are absent or PENDING_DEPLOY, report them in unmappedResources and exclude them from ownership and synchronization. Resource logicalId alone is not CloudFormation ownership evidence; do not infer a mapping or live absence. A resolved observed output identifier without cfn-logicalId remains a stop. Reject ambiguous ownership, out-of-target references, out-of-scope paths before mutation. No templates/parameters or deploy mapping path are used. Declare all possible paths first.

`sync_destroyed()` uses this saved plan and batches only stacks proven DELETE_COMPLETE by pinned session identity/deletion evidence. Fresh ALREADY_ABSENT, failed and unexecuted stacks never reset identifiers. Write observed only after success; preserve desired/display values, comments, links and anchors. Generate affected services once per batch. If generation fails, retain authoritative models and resume the same session; do not repeat completed deletion. Never persist generated ARNs or AWS execution state in models.

## Compact observation persistence

Store actual `observed.row.*.value` only. Runtime Models restore property/comment from
desired metadata and preserve every observed value without desired-value substitution.
An absent observed.row.<id>.value means unobserved. Distinguish empty string and PENDING_DEPLOY; do not create observation sidecars.
JSON/read errors, orphan rows and unknown states remain errors. Required observation
checks never treat unobserved as success. Keep the existing no-generated-ARN rule and
atomic publication/rollback; do not regenerate metadata or empty files during sync.

## Observation publication

Explicit Deploy sync reports every Stack resource: UPDATED, MATCHED, NO_IDENTIFIER,
reasoned EXCLUDED, or UNCONFIRMED. observedSynced means the current observation has
been represented, including removal of values that cannot be confirmed; it never
certifies AWS success. Conditions, retained/deleted resources, hidden ARN identifiers, proven static
Export scaffolds and integrated children keep their existing selection rules. An
unmapped selected resource or unvisited required row blocks completion; unavailable
identifiers remove the old observed value and are reported as unconfirmed. Update count alone is never evidence of complete synchronization.

Observation publication uses the shared Model API with an explicit Row allowlist.
Preserve non-observed fields, reference metadata, fixed placement and unrelated bytes.
General synchronization cannot change IMPORT physical identity. Model/display saves are
separate transactions. Deploy advances only permitted observations after checking the
complete snapshot; it never rebaselines concurrent design changes.

## Current Deploy Snapshot

Keep Stack status, identity and reasons in existing Deploy execution management. Retrieve current AWS state when needed; do not save Stack execution state in the Stack Model.

Confirmed non-ARN identifiers use the existing observed Row. Proven uncreated/deleted
resources use PENDING_DEPLOY. Unconfirmed identifiers delete that Row value; never store
the string UNKNOWN or lastKnownValue. Missing Outputs are not absence; use only verified resource or API acquisition evidence; failed/incomplete API pages are not a complete
inventory. An absent Stack does not prove retained resources absent. DELETE_COMPLETE
history alone does not prove current physical existence.

Unknown identifiers do not reuse saved link labels or cached values as confirmed IDs.
Structurally valid unresolved references remain distinct from broken targets/types.
Desired remains unchanged. Source publication is atomic and precedes View generation;
a View failure retains the saved Model and successful service outputs. Retry local
generation/validation/Git without repeating AWS or demanding historical success.
