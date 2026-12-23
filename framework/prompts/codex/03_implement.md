# Infrastructure Implementation Prompt

The standalone examples use `python3`. Use the Python 3 launcher configured for the repository. In a managed Worktree, pass the script or module and its arguments to `python3 framework/scripts/worktree-cli.py run`. See [Run Python in the Worktree](../../../.agents/skills/worktree/SKILL.md#run-python-in-the-worktree).

[Service Model sources](../../rules/model-templates.md) define environment-specific properties as authority. Read with the shared Model loader and use `python3 -B framework/scripts/model/cli.py trace <service.properties> <key>` only for missing source locations. Implement must not save or change Model or Observed values; read dependencies grant no write authority.

Follow [task-contract](../../rules/task-contract.md) for contract registration, stopping/resuming.

Use this prompt for an `infrastructure` task converting authoritative model properties, the authority for approved detailed designs, into CloudFormation or Terraform selected in `project.json`, through local static validation. Do not execute AWS APIs, change sets, plans, or deploy/apply. For deploy/apply, use the [Deploy Skill](../../../.agents/skills/deploy/SKILL.md) in a separate task.

Follow [Credentials and account](../../rules/project-configuration.md#credentials-and-account) for common account/profile selection and apply [Policy account selection](../../rules/detailed-design.md#policy-account-selection) for policy-specific conditions.

## User input

- Target environment: `{{project.jsonのenvironment}}`
- Target alias: `{{project.jsonのalias。aliasなしの場合は省略}}`
- Target AWS account: `{{project.jsonの12桁AWS account ID}}`
- Implementation scope: `{{対象の詳細設計fileまたはresource group。複数可。「対象accountの承認済み設計すべて」も可}}`

An IaC removal request or a request to align IaC with the current Model may include [removing IaC resource definitions](#remove-iac-resource-definitions). For either request, the scope can be a service, Stack, template, or Terraform Module. Use the Human's description of the target and scope to locate the definitions. An explicitly limited property or addition request keeps its narrower scope.

## Resolve missing input

Confirm User input before file changes. Treat placeholder, empty, and unknown values as missing; ask only one question per response in the following order.

1. Target environment
2. Target alias (only when the selected environment has multiple targets)
3. Target AWS account
4. Implementation scope

Present only environment, alias, and AWS account candidates belonging to the same target in `project.json`; do not automatically select. Do not ask aliases when an environment has only 1 target. If `project.json` or target approved detailed design authoritative model properties are absent, stop without guessing values.

## Read before changing files

1. `AGENTS.md`
2. [task-contract](../../rules/task-contract.md)
3. `tasks/<task-name>.md` if present. Otherwise treat as idle through read-only preflight and comparison; register only when differing IaC requires changes.
4. `project.json`
5. Runtime Model selector `model/<environment>/<target-directory>/<service>.properties` corresponding to implementation scope (read ranges follow below)
6. [Policy account selection](../../rules/detailed-design.md#policy-account-selection). For CloudFormation, add [CloudFormation stack detailed design](../../rules/detailed-design.md#cloudformation-stack-detailed-design); add related display sections only when changing/investigating design display.
7. `framework/rules/aws-resource-naming.md`
8. [Model authority](../../rules/model-information.md#model-authority), [Resource management mode](../../rules/model-information.md#resource-management-mode), [Properties format](../../rules/model-information.md#properties-format). For generation, add [Properties-first updates and display generation](../../rules/model-information.md#properties-first-updates-and-display-generation); for CloudFormation, add [CloudFormation deployment policy](../../rules/model-information.md#cloudformation-deployment-policy).
9. For the selected engine only, read its introductory text before the first `##` heading and these sections:
   - CloudFormation: [Common rules](../../rules/cloudformation.md#common-rules), [Template implementation](../../rules/cloudformation.md#template-implementation), [Design coverage and CloudFormation support](../../rules/cloudformation.md#design-coverage-and-cloudformation-support), [Resource mode boundary](../../rules/cloudformation.md#resource-mode-boundary), and [Local implementation validation](../../rules/cloudformation.md#local-implementation-validation).
   - Terraform: [Common rules](../../rules/terraform.md#common-rules), [Module and environment inputs](../../rules/terraform.md#module-and-environment-inputs), [Resource mode boundary](../../rules/terraform.md#resource-mode-boundary), and [Local static validation](../../rules/terraform.md#local-static-validation).
10. Observed values: introductory text before the first `##`, [Dedicated import boundary](../../rules/observed-values.md#dedicated-import-boundary), [Identifier lifecycle](../../rules/observed-values.md#identifier-lifecycle), and [Compact observation persistence](../../rules/observed-values.md#compact-observation-persistence). For CloudFormation also read [Local mapping validation](../../rules/observed-values.md#local-mapping-validation).
11. [Local loop](../../rules/loop-engineering.md#local-loop), [Validation scope](../../rules/loop-engineering.md#validation-scope). [Infrastructure task completion](../../rules/loop-engineering.md#infrastructure-task-completion)
12. `framework/materials/aws/*.properties`, `framework/materials/api/*.properties`, and same-named API design schemas relevant to target resources
13. For CloudFormation, `framework/materials/cloudformation-schema/ap-northeast-1/index.json` and target resource provider schemas
- [project-configuration](../../rules/project-configuration.md). For naming checks, [aws-resource-naming](../../rules/aws-resource-naming.md).

For naming rules, additionally read only service files corresponding to target resource type catalog namespaces from the common entry's Service rule lookup. Even for multiple services, read only target namespaces, not the whole naming rule directory at once. Match Catalog resource types/Naming target and patterns in selected service files.

Implement design inputs are only authoritative model properties. Do not read generated `docs/designs/<environment>/<target-directory>/*.md` bodies (including `cloudformation-stacks.md`) at Implement start, IaC generation, or reference resolution, or retrieve values again. If properties lack necessary desired values, resources, references, stack assignments, or human decisions, include them in the pre-implementation deficiency list below and stop because a design task is required. Handle IaC-only removal under [Remove IaC resource definitions](#remove-iac-resource-definitions).

If Implementation scope specifies detailed design `.md` files, treat them as scope selectors. Without reading bodies, map `docs/designs/<environment>/<target-directory>/<service>.md` path/file stem to `model/<environment>/<target-directory>/<service>.properties` in the same environment/target/service and confirm equality with the selected project target. If corresponding models cannot be uniquely identified, stop without guessing.

**Scoped lookup order** (repository root). Use `python3 -B framework/scripts/model/cli.py` with the arguments below. Batch independent reads together. Scope discovery to the target entry, for example `security-group.properties` for EC2 security groups. Do not use recursive content searches, full Model dumps or parent-directory scans for discovery.

Choose the first applicable read below. Use the known service entry directly (`model/<environment>/<target>/<service-id>.properties`, e.g. `ec2.properties`, `security-group.properties`, `cloudwatch-logs.properties`). Do not list files or inspect project configuration for known entries.

- **Named CloudFormation resource, Model + IaC evidence across environments**: one call from the source entry, `resource <entry> cfn:<Resources-key> --property <field> --property <other-field> --compare <other-environment>`. Repeat the property flag for all requested fields. Compare both returned Model and IaC values, parameter names, template consumers and source locations. Stop here when complete. No second environment call, template search, template-users or parameter reread. This covers unconditional scalars, singleton arrays and direct parameter references. For known unsupported conditions or complex expressions use the scoped manual procedure below.
- **Model only**: select a named key with `resource <entry> cfn:<Resources-key>` or a unique type with `resource <entry> type:<Service.Type>` (Model spelling without the AWS prefix, e.g. `type:EC2.VPC`). Append one `--property` per requested field in the same call. Use `.Field` for a property directly on the resource, even if nested properties share its name. For example `--property .Enable` selects only the resource-level Enable and excludes every nested Enable. Never search by a bare leaf for a requested top-level switch. For a requested producer identity add `--resolve-references` to that call. Use returned targets directly, including other services. Never try a producer logicalId against the consumer entry. For incoming references use the local number from the returned records.
- **First match or unknown identity**: use the field lookup below. Never assume a type is unique when the request specifies a first match.

For remaining evidence only:

1. Choose one starting query per target. For a property use `find <entry> <short-name> --property --limit 5` (use 1 for a requested first match). For a CloudFormation Resources key use `resource <entry> cfn:<Resources-key> --property <short-name>` directly. Repeat the flag for multiple fields. Stop on ambiguous keys. Only for other names use `find <entry> <name> --limit 5` without the property flag. Check total and use `--offset` for further pages. Compare type and Resources key in each environment. Batch the same first-field query across the requested environments. Do not look up a full cfn-logicalId from one environment in another.
2. Reuse returned values and source locations. For missing fields use `resource <entry> <local-number> --property <short-name>`, repeating the flag for related fields. Use the exact formal name shown by the Model when the leaf is ambiguous. Never guess the service prefix. Preserve array markers such as `EC2.SecurityGroup.SecurityGroupEgress[].FromPort`. Resolve referenced logical IDs with `resource <entry> <logicalId> --identity-only`. Never transfer numbers across environments.
3. For shared CloudFormation IaC, use `template-users infra/cloudformation/templates/<alias>/<file>.yaml` (omit alias when absent). Pass the repository-relative template path. Use its parameter paths directly and read only the relevant template blocks. Confirm missing mappings. Check conditions and effective values separately.
4. Stop discovery once evidence is sufficient. Report the resource, property, source path and line and applicable generated paths. Expand only for missing dependencies or required checks. Read-only advice does not establish formal validation or authorize edits.

For each shared CloudFormation template, list its consuming environment, target, stack and parameter file from stack declarations before proposing a change. Compare the affected property's effective value before and after for each instance, including conditions and defaults. Flag unresolved inputs and unintended changes outside scope before editing. Prefer an existing target parameter when it isolates the requested change. Discovery grants no additional write or deployment authority.

Verify each stack-specific cfn-logicalId. Use the unfiltered group command below only when the required group context is missing from the targeted results. For a removal target identified in IaC, follow the removal procedure if no current Model entry corresponds to it. Selectors require exact matches for resource number (fixed entry, such as `001`) or immutable typed logicalId; stop on unmatched/ambiguous selections.

```console
python3 -B framework/scripts/model/cli.py resource model/<environment>/<target-directory>/<service>.properties <resource-selector> <another-resource-selector>
```

Retrieve only target resources and parents, children, and siblings in the same group required by existing specifications, and service metadata/notes; do not add custom extraction. Specify one or more selectors in the same command for each Model. Use the same command for single files and split entry indexes; do not load unrelated resources or all parts into context. Service-wide scope may use entire service properties; “対象accountの承認済み設計すべて” may use target service model sets. Split models follow existing `framework/scripts/model/cli.py` entry indexes and part structure; read only required parts.

Limit reads to implementation scope resources/properties and producer properties needed for reference resolution. Use producer `framework/scripts/model/cli.py resource` for additional retrieval too, without expanding change scope. Reading all target Markdown as fallback is prohibited. Do not reread material already confirmed in the same task unless content changes, validation fails, or unresolved dependencies exist.

`<target-directory>` is the selected target's alias if present, otherwise AWS account ID.

Follow AGENTS.md “How to read required rules” for specified section read ranges and conditional rules.

### Conditional rule readings

For cross-stack references, add [Cross-stack references](../../rules/cloudformation.md#cross-stack-references). For declared S3 artifacts, add [Artifact declarations](../../rules/cloudformation.md#artifact-declarations). Deploy/destroy, AWS acquisition, execution state, and observation collection/publication rules belong to their authorized workflows; do not read those sections unconditionally for implement. The unselected engine's details are not required.

Add [Framework regression](../../rules/loop-engineering.md#framework-regression) for framework changes, [Validation cache](../../rules/loop-engineering.md#validation-cache) for validation reuse, and applicable loop diagnostic sections for stops/long execution. Do not additionally read full README or inapplicable sections; retain schema/reference/account/issue/task-specific checks.

## Read-only implementation preflight

After User input, before active contract creation or IaC generation, perform all Check implementation support, Resolve implementation units, and existing IaC matching below read-only. Do not execute AWS APIs, IaC generation, or deploy. Reuse existing schema validation and dependency checks; do not add new validation engines or approval steps.

Identify environment/target/resources, read only required Model properties and existing IaC, and compare their implementation correspondence/diffs first. No-diff confirmation follows the existing read-only checkout path. When a confirmed IaC diff needs an isolated Worktree, follow the existing [Create and execute](../../../.agents/skills/worktree/SKILL.md#create-and-execute) before this preflight's validation steps; run the pre-change preflight inside that Worktree. Reuse confirmed inputs/results only when the Worktree contains the same input bytes, respecting the existing prohibition on copying source-checkout dirty inputs. Reread only for changed inputs, failures or unresolved dependencies. Register the Task as the first repository change only after the deficiency report is clear and an IaC diff is confirmed. A no-diff result runs existing target static checks and finishes without Task registration.

1. From target resource authoritative properties, confirm CREATE/IMPORT, formal CFn types, required properties, and unconfirmed values. Reuse schema validation applicable to properties such as existing `model.validations.schema.validate_required_properties` and `DesignSchemaCatalog.literal_errors` to check type, enum, pattern, length, range, and supplemented AWS character constraints. Do not reuse previous task Validation scope; validate explicit target services and necessary references. Distinguish Japanese display Comments from formal property values; do not automatically translate/replace invalid values.
2. Follow resource/property references in properties, confirm necessary dependency properties, anchors, logical/current identifiers, and handoff values; apply the same schema validation to used properties. Use properties-based reference resolution below and dependency checks in Resolve implementation units; read only necessary resources/properties at reference targets. Do not automatically expand change scope or all-service validation during dependency investigation.
3. For CloudFormation, confirm target resource owning stacks, template/parameter mappings, DeployOrder, and each shared-template stack instance from authoritative stack registration properties. Check correspondence between existing template Resources/Parameters/Outputs/Export/ImportValue and properties desired rows, missing parameter values/defaults, unknown reference targets, and dependency cycles. Absence of not-yet-created new IaC files alone is not a deficiency; unconfirmed placement/input design is. For Terraform, check existing module/environment input/output mappings. For removal or alignment requests, also review the existing definitions under the removal procedure below.
For stacks with existing CloudFormation templates, run common local read-only validation before implementation. It needs no registered Task and does not reject same-Stack services solely for being outside Task Validation scope; ordinary mappings and all change operations retain scope checks. Directly match each resource's `desired.resource.*.cfn-logicalId=<StackName>-<Resources key>`. Do not use separate mapping tables. Use explicit cfn-logicalId for CFn correspondence; logicalId retains its Model identity and reference role. Evaluate Conditions with stack-specific parameters/defaults and collectively report active resource CREATE classification, formal type, mapping, duplicate ownership, identifier rows, declared Outputs, and unsupported observation acquisition contracts. Do not process false resources for mapping; stop for unresolved Conditions. At this stage, absent new templates are not deficiencies; confirm model identifier rows and placement destinations. Apply the preflight diagnostic rules below to the exact definitions identified for removal or an explicitly requested Stack placement change.

```console
python3 -B framework/scripts/model/cli.py observed --environment <environment> --target-directory <target-directory> --stack <StackName> --stack <another-StackName>
```

4. Aggregate diagnostics for all verifiable targets/dependencies and present the deficiency list `対象file | resource（logical ID）/stack | property/parameter | 不足・違反理由` together in one response. State reasons for unreadable targets and continue other checks; do not end the report at the first deficiency. For 0 deficiencies, report that result and implementation target diffs without requiring additional approval. Matching portions need no changes. If all portions match before registering a new Task, perform target IaC static validation once, report no changes needed and finish without creating a Task. If an Implement Task already exists, a no-diff confirmation alone does not complete it; follow its Required changes, Acceptance checks, and Task completion contract. If an ordinary issue needs Model changes, report a separate Model-only repair scope and stop. If Model deficiencies or unconfirmed matters exist, do not implement; identify the separate design task or confirmation required, then stop. Do not edit files during preflight or automatically create/execute another task.

### Remove IaC resource definitions

1. Identify the exact definitions from the requested scope, current IaC and current Model. Use the registered Stack and template resource key for CloudFormation, or the Module and resource address for Terraform. Look up a removal target in IaC even when the current Model has no corresponding entry. For an explicit removal, the request supplies the removal intent. For a Model alignment request, remove only definitions that the scoped comparison establishes are surplus. Ask only if the target or intent is still ambiguous. Git history and a separate retirement record are optional evidence.
2. Confirm that the current Model and remaining IaC can work without the definition. Check references and other instances of a shared template or Module when affected. Remove the resource and any references or settings made obsolete within scope. If the Model still requires the resource, a surviving consumer needs it, or the containing configuration would become invalid, report the concrete blocker. Apply the existing CREATE/IMPORT boundary.
3. Run the existing preflight. For CloudFormation, a mapping diagnostic for the exact confirmed removal (such as `cfn-logicalId matches=0`) is an implementation difference. The same applies to an old definition left by an explicitly requested Stack move with a confirmed destination. Treat all other mapping diagnostics under the normal rules. After Task registration and the edit, run the usual strict local checks on the affected IaC, including shared instances where applicable.

## Create active task contract

As the first repository change, newly register `tasks/<task-name>.md` authorizing only this task's targets.

- Task type is `infrastructure`.
- Infrastructure phase is `implement`.
- State target environment, alias when present, AWS account, implementation scope, and selected IaC engine in the goal.
- Set AWS mutation, AWS API execution, and deploy/apply to `forbidden`.
- In `Required changes`, state only IaC implementation differing in prematching and target static validation with unique Requirement IDs. State unchanged existing IaC as confirmation targets.
- Map `Acceptance checks` to each Requirement ID using `changed:` for IaC files to change and `exists:` for unchanged confirmation targets. Do not omit task-type-specific checks.
- Limit Allowed paths to target IaC files and `tasks/<task-name>.md` only. Changes to detailed designs, models, and scenarios are prohibited.

## Check implementation support

Separately check resources listed in authoritative properties and resources implementable by the selected engine. For CloudFormation, run `python3 framework/scripts/design_catalog.py --cloudformation-type <catalog-resource-type> <another-catalog-resource-type>` once for the types of current Model resources to implement (one type is also accepted); use only successful formal types and stop on any failure. For removal-only changes, no new resource type lookup is needed. `Macie.ClassificationJob` is unsupported by CFn; do not convert it to templates, Outputs, or `!Ref`.

If Jobs are in requested scope, explicitly state them as unimplemented; implementing only supported resources is not completion of the whole request. Tasks already limited to CFn-supported scope may finish within that scope. Do not add Custom Resources, other engines, or API mutation because of unsupported resources.

## Resolve implementation units

Identify necessary templates/modules, parameters, and dependencies from target scope. Reuse existing boundaries/common components; do not create unused resources, future modules, or compatibility layers.

For CloudFormation, follow `1 template = 1 deploy responsibility` in [Template implementation](../../rules/cloudformation.md#template-implementation). Do not mechanically split by AWS service. For dependency cycles, missing parameters, or unknown reference targets, report missing information and stop.
For CloudFormation, read only the target's runtime Model through the logical `model/<environment>/<target-directory>/cloudformation-stacks.properties`. Obtain StackName from existing `desired.stack.*.name`, template filenames from `.template`, individual parameter filenames from `.parameters`, DeployOrder from `.deployOrder`, and MaxConcurrentStacks from `desired.deployment.maxConcurrentStacks`. When omitted, effective MaxConcurrentStacks remains 1 under the existing contract; do not infer DeployOrder. `cloudformation-stacks.md` is a display generated artifact; do not read it as Implement input. Do not convert DeployOrder into IaC resource dependencies or add DependsOn to templates for this feature. Confirm scope resource template placement from approved service properties and existing IaC; if ambiguous, do not create by guessing and report that a design task is required. Even when multiple stacks share a template, confirm per-stack parameters and generated resource/Export name uniqueness.
Include CloudWatch Logs resources and Security Groups in the templates of resources using them; do not create templates containing only them. Include IAM Roles in the template of directly using resources in the same target when present. When no design resource in the same target directly references a Role and purpose/AssumeRole source are confirmed in service properties, place only the Role and associated IAM Policy/ManagedPolicy in a dedicated template and declare `RolePlacement: standalone` directly under `Metadata`. If consumer resources or Role-only stack design are unknown, stop without guessing.

Check `!Ref`, `!GetAtt`, `!Sub`, and resource references in policy/setting strings to target resources. For resources outside the template, identify actual owning stacks, necessary values, and producer Output/Export from properties logical references and existing IaC. Confirm the local reference and dependency conditions in Cross-stack references for each stack instance; implement consumer `!ImportValue` without requiring AWS Export confirmation. An observed `PENDING_DEPLOY` does not block a confirmed logical reference and must never be embedded as a physical value. Add missing producer Output/Export only within authorized scope; otherwise stop and report the prerequisite. Stop if ownership or the local reference cannot be resolved, without expanding scope. Do not execute AWS APIs, ChangeSets or deploy in implement; report unmet Deploy prerequisites.

## Implement and validate

Use only authoritative model properties as machine-readable input of approved designs to implement the selected engine's minimum configuration. Obtain resource settings, tags, Names, policy documents, and identifier references from properties `desired.row.*` (JSON bodies from `.document`); do not retrieve values again from generated Markdown/JSON artifacts.

Reflect tags in properties desired rows into CloudFormation/Terraform unchanged. Do not output `EC2.VPC.Name`, `EC2.Subnet.Name`, `EC2.RouteTable.Name`, or `EC2.FlowLog.Name` as provider properties; convert them to tags with case-sensitive `Name` keys and the same values. Only when the corresponding target resource `.Name` and non-empty value are missing, report that a separate `design` task is required and stop without guessing values.

Resolve structured `$modelRef` Resource references with the common parser/resolver and consumer scope, including parentReference and JSON operands. Read only the referenced Model groups. Resolve through producer Model logicalId and explicit attribute, never display names, anchors or generated Markdown. Preserve explicit receiving attributes and emit engine-native references; never emit an unresolved Resource link, PENDING_DEPLOY or an inferred physical value to IaC. Add only catalog IDENTIFIER_OUTPUT required by consumers to Outputs, without saving generated ARNs.

For CloudFormation:

1. Use `infra/cloudformation/templates/<alias>/` for aliased targets, or common `infra/cloudformation/templates/` for targets without aliases. Place parameter filenames listed in stack properties in `infra/cloudformation/parameters/<environment>/<target-directory>/` and change only individual files. Match template `Resources` logical IDs to service properties resources from each resource's `cfn-logicalId=<StackName>-<Resources key>` across all stack instances. Terraform requires typed Model logicalId but no cfn-logicalId. After generation/changes as well, always run the above `model.adapters.observed` independent common mapping validation. Do not automatically fill missing identifier rows; report Model deficiencies and unsupported observation acquisition contracts; add Outputs only for actual dependency or external reference contracts.
2. Use PascalCase from [Template implementation](../../rules/cloudformation.md#template-implementation) for new `Resources` logical IDs and target-specific final `Outputs.*.Export.Name` values; confirm resource cfn-logicalId mappings, template references, export/import equality, and uniqueness. Insert at least 1 blank line between resources under `Resources`. For consumers with locally confirmed producer exports, replace entire reference values and reference portions within strings with `!ImportValue`. Do not change existing IDs merely for naming format.
3. Decode selected JSON/YAML with the shared CloudFormation decoder and retain independent Model/provider-schema and mapping checks. No template lint command is required.
4. Do not run `aws cloudformation validate-template`, change set creation, or AWS APIs.

For Terraform:

1. Follow [Module and environment inputs](../../rules/terraform.md#module-and-environment-inputs), the authority for placement. Keep existing service file splits and Provider configuration. Gather AWS `resource` definitions and Module inputs in `infra/<target-directory>/terraform/modules/<module>/`; place environment Roots and parameters in `infra/<target-directory>/terraform/<environment>/`. Target-directory is the existing alias or, without an alias, AWS Account ID. Every environment Root for that target-directory calls the shared Modules with normalized local sources such as `../modules/iam`; different aliases/Account IDs use separate Module trees. Do not duplicate Modules by environment or place AWS `resource` blocks in Roots. Preserve other valid Terraform Root constructs and approved input/backend mechanisms; do not require backend.tf or terraform.tfvars unconditionally. Change only approved Modules and Roots; confirm effects on all environments using a changed Module without expanding change scope.
   Place differing values in target `terraform.tfvars` or the existing approved input mechanism. Keep required Root input declarations and Module argument wiring; do not read another environment's tfvars, save plaintext secrets, guess required values, or hardcode environment-specific Module values. Resolve and verify the existing Names/Tags environment input with `effective_environment` as specified in [Module and environment inputs](../../rules/terraform.md#module-and-environment-inputs). Keep `environment` for paths and workspace selection. Do not branch resource structure or behavior on the naming value. Confirm distinct approved Backend/State identities for each environment/target. Preserve existing Module names/resource addresses; stop if State migration would be required.
2. Run `terraform fmt -check`, `terraform init -backend=false` with fresh `TF_DATA_DIR`, and `terraform validate`.
3. Do not run `terraform plan`, `terraform apply`, or AWS APIs. Do not create/save state files or plan binaries.

If static validation fails, investigate root causes. Minimally repair only IaC implementation errors correctable within confirmed design and rerun for at most 3 iterations. Stop if the same error repeats twice without material progress or human decisions/design changes are needed.

## Verify and finish

1. Confirm selected IaC local static validation results. Do not rerun if target IaC, parameters, and dependency inputs have not changed after success.
2. For a Worktree Skill-managed Task, use the infrastructure/implement procedure in [Complete and integrate](../../../.agents/skills/worktree/SKILL.md#complete-and-integrate). For other Tasks, run the configured Python 3 executable with `framework/scripts/blueprint-loop.py --mode task` once and follow the normal completion procedure. The read-only loop runs applicable Model, Reference, IaC, Task Contract, Acceptance and diff checks without regenerating design Views.

Do not add overall validation after successful scoped validation. Rerun only for repairs, new failures, or unresolved concerns; track the same execution on tool wait timeout.

State targets, accounts, regions, engines, changed files, implementation units/dependencies, validation results, retries, and blockers in completion reports. Do not save verification output in the repository.

Do not create or execute AWS APIs, change sets, plans, deploy/apply, observed value updates, scenarios, other targets, or next tasks. Perform deploy/apply only when the human explicitly uses the [Deploy Skill](../../../.agents/skills/deploy/SKILL.md) as a separate task.
