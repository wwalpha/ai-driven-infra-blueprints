# Template implementation and dependencies

## Template implementation

Before selecting additional rules, inspect relevant Model Resources, Stack placement and dependencies, and the existing template’s Resources, Parameters and Outputs; for a new template inspect its authorized planned structure. Read each applicable section; if classification or cycle risk is uncertain, read all potentially applicable sections:

- Roles with no directly using resource: [Standalone IAM Role stacks](#standalone-iam-role-stacks).
- Security Group mutual references or uncertain cycle risk: [Security Group cycle rules](#security-group-cycle-rules).
- Possible Static Parameter Export scaffold in Resources, Parameters and Outputs: [Static Parameter Export](#static-parameter-export).
- KMS Key or Alias resources, or consumers referencing an Alias (including S3): [KMS Key and Alias](#kms-key-and-alias).
- Environment-based naming or selection: [Environment composition and selection](#environment-composition-and-selection).

- Use block style by default for sequences and mappings in YAML CloudFormation templates, including intrinsic function arguments.

  ```yaml
  KmsKeyId: !Sub
    - 'arn:${AWS::Partition}:kms:${AWS::Region}:${AWS::AccountId}:${KmsAliasName}'
    - KmsAliasName: !Ref LogKeyAliasName
  ```

- Use `!` form for every intrinsic function with AWS shorthand. Apply the following exceptions for long form.
  - Permit `Fn::ImportValue: !Sub 'VpcId${Suffix}'`, with `!Sub` on the same line or an indented following line. Also permit `!ImportValue` with a single-key mapping containing `Fn::Sub`, including a substitution variable map, or `Fn::Join` with an empty delimiter to join a fixed PascalCase Export name base with a parameter value. Export bases and parameter names are not fixed. Import names must not depend on resource values, and final Export names must satisfy the existing naming rules. Select the parameter whose value preserves the confirmed Export name.
  - Use outer `Fn::GetStackOutput` when any argument value uses a supported short-form function (`!Base64`, `!FindInMap`, `!If`, `!Join`, `!Select`, `!Sub`, or `!Ref`). The argument map requires `StackName` and `OutputName` and may also contain `Region` and `RoleArn`. This exception applies to the outer function key.

    ```yaml
    SourceArn:
      Fn::GetStackOutput:
        StackName: !Sub 'stack-${Environment}${Suffix}'
        OutputName: BucketArn
    ```

- For `!If`, place the condition name, true value, and false value on separate lines at the same indentation.

  ```yaml
  Value: !If
    - ConditionName
    - TrueValue
    - FalseValue
  ```
- Do not use YAML anchors/aliases or hash merge (`<<:`) in CloudFormation YAML. Explicitly state original values for identical trust policies, IAM/KMS permission Policies, and other setting blocks in each resource. Do not require sharing merely because content is identical; retain per-Role design JSON artifacts and references.
- Under `Resources` in CloudFormation YAML, insert at least 1 blank line between consecutive resources.
- Do not use nested stacks.
- Determine stack/template boundaries by change units, rollback units, dependency direction, and deploy responsibility, not AWS services.
- Default to `1 template = 1 deploy responsibility`, but the same template may serve multiple stack instances. Deploy/update execution units are StackNames in authoritative `cloudformation-stacks.properties`, not template paths.
- CloudFormation template implementation requires stack detailed design from `framework/rules/detailed-design.md`; ordinary Deploy uses approved Model, Template and Parameters without requiring generated design prose. Resolve each stack instance's StackName, template filename, individual parameter filename, DeployOrder, and target MaxConcurrentStacks from authoritative `cloudformation-stacks.properties`. During deploy, `load_units()` validates the authoritative Model directly; saved generated Markdown is not an execution input or readiness condition. Retain existing sync-model/local loop timing for ordinary service generated artifact validation. Template/parameter locations follow this rule's path conventions. Do not infer StackNames from template/parameter filenames alone.
- Do not create standalone templates/stacks owning only CloudWatch Logs resources (`AWS::Logs::*`) and Security Group bodies (`AWS::EC2::SecurityGroup`); include them in templates of using resources. Include IAM Roles in templates of directly using resources in the same target when present.
- Template `Resources` keys (resource logical IDs) and final `Outputs.*.Export.Name` values must be PascalCase. Start with ASCII uppercase and use only ASCII alphanumeric characters afterward; no hyphens, underscores, or spaces. This rule does not apply to non-exported Output keys or AWS-generated physical IDs.
- For detailed design identifier references to CREATE, resolve Model Resource links and their explicit cfn-logicalId and generate `!Ref`. Do not hardcode link display text `PENDING_DEPLOY` or physical IDs into templates.
- Uniquely map models to stack resources with resource `cfn-logicalId=<StackName>-<Resources key>`; use only the trailing CFn resource ID in template `!Ref`, `!GetAtt`, and Outputs. Do not use composite IDs as template keys. Do not change anchors, confirmed resource names, or existing CFn IDs. Stop without guessing for invalid/duplicate mappings or unconfirmed final Export Name values including target-specific parameters. Existing stack logical ID/Export Name changes may delete/recreate resources or disconnect cross-stack references; do not automatically change them merely for naming format.
- Expose values in CloudFormation `Outputs` through logical resource references when required by other stacks or external contracts; do not add Outputs solely for observation synchronization. Generated ARNs are excluded from output collection and observed value persistence.
- Place common templates without aliases in `infra/cloudformation/templates/` and alias-specific templates in `infra/cloudformation/templates/<alias>/`. Share templates for the same alias across environments; do not share across different aliases.
- Place target-specific parameters in `infra/cloudformation/parameters/<environment>/<target-directory>/`. The target directory is the alias if present, otherwise AWS account ID.
- When a template references `Environment`, declare it in template `Parameters` and supply it exactly once in the target parameter file with the [effective environment](project-configuration.md#topology). With `environment=prod` and `envAlias=prd`, use `Environment=prd` under `parameters/prod/<target-directory>/`. Compose names in resource properties/tag values using `!Sub`, `!Join`, `!Ref`, etc., treating it like independent components such as AWS account IDs. Do not change confirmed complete names in detailed designs.

## Standalone IAM Role stacks

- For Roles without directly using resources (such as cross-account switch roles), confirm no same-target design resource directly references the Role and confirm its trust policy Principal; record purpose and AssumeRole sources in design before placing only the Role and associated IAM Policy/ManagedPolicy in a dedicated template/stack. Declare `RolePlacement: standalone` directly under `Metadata` in this template. This declaration expresses design decisions, not proof of nonuse in AWS. A template with InstanceProfile added is not Role-only.

## Security Group cycle rules

- If part of a confirmed Security Group rule set creates mutual references that would cause resource or cross-stack dependency cycles, do not embed that rule set in the original owning templates. Keep Security Group bodies with their using resources, and permit a dedicated template/stack containing only `AWS::EC2::SecurityGroupIngress` and/or `AWS::EC2::SecurityGroupEgress`. Document the dependency reason in stack design, deploy it after all referenced Security Groups, and use confirmed GroupId exports through `!ImportValue` for cross-stack references. Security Group producer stacks must not depend on the rule stack.

## Static Parameter Export

- Static Parameter Export templates have one narrow mapping exception, shared by implement/deploy and observed synchronization: the sole Resource is an `AWS::CloudFormation::WaitConditionHandle` declaration containing only `Type`, every Output directly `Ref`s a declared Parameter and defines `Export.Name`, and no explicit Model `cfn-logicalId` or removal applies to the Handle. Outputs must be nonempty. Prove all template expressions independent of the Handle with the existing local intrinsic evaluator, including unused branches/variable-map values; require nonempty locally resolvable Export names. Reject Transform, dependencies, resource/unknown references and unresolvable expressions conservatively. Only a proven scaffold is omitted from mappings and observed synchronization; ordinary mapping uniqueness, CREATE/type checks, integrated children, IMPORT handling and removal protection remain unchanged. Logical IDs, StackNames, environments and aliases do not select this exception.

## KMS Key and Alias

- Even when detailed design tables are integrated, implement CREATE KMS Keys and Aliases as their respective formal CloudFormation resources. Do not generate IMPORT. Retain grouped Alias logicalIds and derived display anchors and set `!Ref` of the Key indicated by `parentReference` in model `parentProperty`. Follow the Model reference target and attribute: use the corresponding Alias reference for an Alias, a KeyId reference for a Key `KeyId`, and a confirmed ARN reference for a Key ARN. This also applies to S3 encryption. Do not automatically convert among Alias, KeyId and ARN. Do not change existing IaC logical IDs solely because display changes.

## Environment composition and selection

- `Environment` may be used in CloudFormation-supported conditions and environment-specific selection, including `Conditions`, Resource and Output `Condition`, `Fn::If`, `Fn::FindInMap`, `Fn::Select`, and `Fn::ForEach`, subject to CloudFormation syntax and placement constraints. Independent feature flags may be used when the design calls for them, but are not required solely to express environment differences.
- Before migrating `envAlias`, check allowed values, Conditions and active branches, Mapping keys, resource names and each producer Export and consumer Import against the new parameter value. Confirm uniqueness and dependencies across affected stacks. Report unresolved or incompatible uses without automatically changing templates, Models or resources.
- Do not include the effective environment as a name component in parameter values other than `Environment` (resource names, prefixes, suffixes, etc.) in target-specific parameter files. For example, compose `app-dev-role` inside templates from `Environment=dev` and `NamePrefix=app`. `NamePrefix=app-dev` is a violation regardless of `Environment` parameter presence. Do not hardcode complete names in templates or embed Environment in other parameters to append it twice.

## Cross-stack references

- [Local Issues comparison](issues-investigation.md#existing-import-parameter-handoffs) can prove an existing IMPORT handoff through a declared Parameter Ref or a unique active Export of that Ref. Resolve both Stacks independently and compare the supplied value. This proof cannot authorize implementation, substitute for Deploy preflight or confirm AWS state.

- Cross-stack references expose only stable values needed downstream, avoiding unnecessary coupling.
- For Implement, identify the formal Model resource and attribute, its unique owning Producer Stack, and the Producer template Output/Export. Resolve the Consumer Export name locally using each target environment's stack parameters, defaults and Conditions, and confirm consistent stack dependencies and DeployOrder in the same account/region. String equality alone does not establish a resource reference. Stop without guessing if ownership, target, name, active Output or dependency is ambiguous or unresolved.
- AWS Export lookup is not an Implement prerequisite: a not-yet-deployed Producer or an observed KeyId of `PENDING_DEPLOY` does not block a confirmed logical reference. Never embed `PENDING_DEPLOY` as a KeyId or infer a physical value. If a necessary Producer Output/Export is missing, add only the necessary definition when authorized by the existing task scope; otherwise stop and report the missing prerequisite. Do not change existing logical IDs or Export names/values merely for naming format.
- Once locally confirmed, reference an Export with `!ImportValue`. For references within strings, pass the import into `!Sub` variable maps or `!Join`. An explicitly selected `Fn::GetStackOutput` reference uses the Producer stack name and Output logical ID. Local comparison uses the declared Producer in the same target and evaluates its active Output against the formal Model resource and attribute. References outside that scope remain unverified. Do not leave physical IDs/generated ARNs as literals or save reference-derived generated ARNs as observed values. Report unmet Deploy prerequisites.
- Deploy uses the existing Export Resolver and Controller to verify AWS Export evidence before ChangeSet creation and again immediately before execution. Confirm Producer StackId, successful status and Outputs, and Export name, value and owner; missing, changed, ambiguous or unavailable evidence is BLOCKED. Deploy in dependency order and do not create a Consumer ChangeSet before an in-scope Producer succeeds. Consumer-only Deploy still verifies the existing Export; unverified AWS state cannot establish Deploy success. Do not expand scope or automatically deploy an external Producer.
