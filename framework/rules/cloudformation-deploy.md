# Validation and deployment safeguards

## Validation and execution

### Local implementation validation

`implement` phase:

1. Before implementing existing templates and before finishing changes to registered Stack instances, perform local read-only mapping validation with `python -B framework/scripts/model/cli.py observed --environment <environment> --target-directory <target-directory> --stack <StackName>` (repeat `--stack` for each stack). Deployment resolves only resources needed for repair/bootstrap/current Snapshot synchronization. Directly match StackNames/template resource IDs with each resource's `cfn-logicalId`; do not use separate mapping tables. Resource correspondence uses explicit cfn-logicalId and Stack identity. Evaluate Conditions with stack-specific parameters/defaults and account/region/StackName; validate CREATE, formal types, unique mappings, identifier rows, available observation acquisition contracts, declared Outputs, and duplicate ownership only for active resources. Stop on unresolved, cyclic, or non-boolean Conditions; do not include inactive resources in identifier validation/ownership decisions. Do not automatically add identifier rows; aggregate deficiencies per stack. Absent new templates are not pre-implementation deficiencies; confirm model/placement inputs. Classify diagnostics for exact confirmed removals and Stack moves using [Remove IaC resource definitions](../prompts/codex/03_implement.md#remove-iac-resource-definitions). Do not infer ownership from names or physical IDs; all other ambiguous mappings remain blockers. Always rerun strict common validation for surviving affected Stack instances after implementation and stop if any mismatch remains.
2. Retain local Model/provider-schema and selected template consistency checks. No template lint engine is required.
3. Do not execute AWS APIs, `aws cloudformation validate-template`, change sets, or deploy/update.

### Deployment validation and execution

`deploy` phase:

1. Decode explicit templates/parameters with `utils/cloudformation/format.py` and monitor their full bytes/file sets; do not build whole-scope resource mappings.
2. Validate template syntax with `aws cloudformation validate-template`. This command alone does not replace property validation.
3. Create change sets and confirm scope, delete, and replacement.
4. Do not introduce human review uniformly stopping all change sets. Wait for human confirmation with an explanation according to [approval procedure](../prompts/codex/deploy/runbook.md#confirm-unapproved-deletereplacement) only for unapproved delete/replacement.
5. Proceed to execution only if the active prompt authorizes deploy/update, change scope matches it, and delete/replacement is preapproved or approved by the human after change set creation.
6. Preserve and classify failures using [Deploy failure and runtime recovery](#deploy-failure-and-runtime-recovery).

Process only Deployment scope StackNames in numeric DeployOrder ascending order and StackName order within groups. Only stacks in the same DeployOrder group may run concurrently; RUNNING count must be at most MaxConcurrentStacks. Reuse free slots for the same group's queue, not fixed batches. Proceed to the next group only after the required earlier AWS attempts succeed. Observed/Git saving is chosen explicitly and is not an additional Order barrier; actual Consumer input dependencies still apply. Values need not be consecutive. Do not convert DeployOrder to CloudFormation resource `DependsOn` or add dependency fields to stack models.

Immediately before consumer change set creation, interpret `!ImportValue` with the shared CloudFormation decoder, resolve referenced Export names using stack-specific parameters/defaults and account/region, and resolve them through the shared Export resolver. A known Producer is revalidated with scoped `DescribeStacks(StackName=StackId)` Outputs, StackId/status and saved Export value/owner; this path never calls ListExports. Only required names whose Producer remains unknown may share one complete ListExports discovery within that verification boundary; DescribeStacks must then reconfirm each discovered Producer. Missing, ambiguous or changed evidence blocks. Evaluate Conditions; scan only selected `!If` branches and active resources/Outputs. Stop for unresolved, cyclic, or non-boolean conditions; do not require ImportValue in unused branches. Unresolved expressions, absent Exports, and unsuccessful in-scope producers are BLOCKED. Explain incorrect DeployOrder and Import/Export contradictions; do not add out-of-scope producers, change order, or automatically repair IaC/intended design. Consumer-only deploy is permitted if out-of-scope producer Exports already exist. Stop for Transform-dynamically-generated imports that cannot be resolved in advance.

A failure/rollback stops dependent later Orders; independent peers at the same Order may continue. Unapproved delete/replacement blocks that Stack. Distinguish SUCCESS, FAILED, BLOCKED, and NOT_STARTED per StackName. Status API errors are not absence or terminal failure; retain that Stack request and continue independent scoped work. Do not automatically rollback, delete, or redeploy successful stacks. Rollback/delete is permitted only under the failed CREATE cleanup exceptions below.

### Infrastructure update execution

`update` phase:

1. Generate Markdown without changing model properties manually edited by the human before task start.
2. Create/change target templates under the same approved-Model and local validation rules as implement phase.
3. Continue with the same preflight, `aws cloudformation validate-template`, change set checks, execution, and completion confirmation as deploy phase.
4. Permit only target template uncommitted diffs generated in this phase for deploy.

## Deploy failure and runtime recovery

Deploy never edits IaC. Review the current failed Stack and structured AWS errors against the approved Model and exact inputs. Settle unfinished operations and preserve their evidence. Use a separate authorized Implement Task in a normal Worktree for proven IaC defects. After validation and integration, start a new Deploy Task if needed. Unknown causes, authentication or scope errors, design defects and unconfirmed submissions require investigation or Human action.

Runtime bootstrap remains separate and changes no IaC. Preserve original StackId/Token, failed-template Retain/Custom/nested safety, deletion inventory/protection and empty-shell ownership checks. A failed Stack remains FAILED in this Task; never retry it within the same run. Secrets versions and the current Task’s stable Token prevent duplicate initialization after interruption. Never use corrected template policy as authority to delete old resources. A subsequent run accepts latest IaC and creates/evaluates its own ChangeSet; no local hash alone proves AWS application.

## Delete and replacement confirmation

For SDK, `deploy/change_sets.py` owns preparation, content approval and immediate execution checks. For CLI, the LLM performs the same content review and immediate rechecks directly using AWS JSON. Approval identifies the saved ChangeSet and full content digest. Before execution, save StackId, ChangeSetId, changeDigest, clientToken, inputDigest and each change LogicalResourceId/ResourceType/PhysicalResourceId/Action/Replacement/PolicyAction. No Model mapping is required to save this evidence. Fill missing physical identities only from exact AWS resource information; unknown deletion never resets identifiers.

- `Remove`, `Replacement: True`, and `Replacement: Conditional` require confirmation regardless of resource type. If `Action` or `Replacement` values cannot be determined, stop without treating changes as approvable.
- Do not treat unapproved delete/replacement as deployment failure/task completion; wait for human confirmation without executing created change sets.
- After human approval, retrieve the same change set ID again in the same task; execute it only if status is `CREATE_COMPLETE`, execution status is `AVAILABLE`, and approved logical IDs, actions, replacements, and `PolicyAction` match.
- If change sets expired, were recreated, or changed, do not use previous approval; explain new contents and reconfirm.
- Do not execute change sets with approval for only a subset of changes. If template repair, resource retention, or removal from CloudFormation management is needed, stop without IaC changes in the current deploy/update phase.

Stop in the following cases.

- Validation failures without unique repair evidence
- required input missing
- AWS account or region mismatch
- Delete/replacement actions cannot be determined
- Intended design is deficient or needs changes

When the active prompt limits targets, implement phase may process only some templates and deploy phase only some stacks/resources, then finish. Do not automatically proceed to remaining resources, other stacks, or scenario tests.

Follow [observed-values](observed-values.md) for current identifier collection/synchronization regardless of attempt outcome, and [task-contract](task-contract.md), [Validation policy](loop-engineering.md#validation-policy), [Validation scope](loop-engineering.md#validation-scope), and [Infrastructure task completion](loop-engineering.md#infrastructure-task-completion) for task finish. When a loop is required, follow [Local loop](loop-engineering.md#local-loop) and its conditional reads; retain the applicable phase-specific CloudFormation checks above.

## S3 deployment artifacts

### Artifact declarations

SDK方式では`deploy/delivery.py`が実行用copy・object配置を、`deploy/s3_delivery.py`が取得とkey別条件判定を担当する。CLI方式では以下の同じ配送条件をLLMが直接AWS CLIで確認する。Pythonの配送処理をAWS backendとして呼ばない。正本は同targetのcloudformation-stacks.properties。templateBucketは既存バケット名を直接指定するか同target S3 ModelのBucketName参照を指定し、templateKeyPrefixと両方指定または両方省略する。直接指定にS3 Modelは不要。project設定への重複保存は禁止。

artifactはstack/resource/property/source/bucket/keyPrefixを明示する。StackName・template LogicalId・同target S3 linkを使い、file名から推測しない。sourceはinfra/cloudformation/artifacts内の既存fileのみ。directory、外部path、外へ逃げるsymlinkは禁止。複数Resourceの同source共有は可。対応はLambda Function.Code/LayerVersion.Contentの構築済ZIP、Glue Job.Command.ScriptLocation、StepFunctions StateMachine.DefinitionS3Location、ApiGateway RestApi.BodyS3Location。container/nested/Transform/未知propertyへ拡張しない。未宣言S3参照は配置済み参照として維持する。

### Artifact execution

元templateのType/property/bucket/keyPrefixを照合し、parameters/default/Ref/Sub/Join/確定ImportValueで解けない値は停止する。実行copyは宣言propertyのkey/version/URIだけcontent hashへ置換できる。bucket式・他設定・元IaC/parameters/Modelは変更しない。実行byte数でinline<=51,200、S3<=1 MiBを決定し、超過は停止。同じ内容/URLをValidateTemplateとCreateへ渡す。copyは今回runの外部一時directoryへ置く。

producer SUCCESS/observed反映/必要Exportsを確認し、同DeployOrderの全artifact、次に実byte数でS3が必要なtemplateを配置する。全配送確認後に新規Create/Executeへ進むbarrierを維持する。bucket作成は先行groupでinline実行し、同group bootstrap・bucket自動作成・代替bucket・scope拡張は禁止。

Artifactでは同じprofile/Region/期待execution ownerでHeadBucket/GetBucketLocation/GetBucketEncryption/GetBucketPolicyを取得する。S3 Modelの一意なBucket/Region/暗号化を正本とし、AES256またはaws:kmsと設計keyを送る。明示deploymentEncryption=default時だけSSE headerを省略するが、formal暗号化行は必須。既存resolverでKey/current ID/Alias-parentを解決し、DescribeKeyのaccount/Region/Enabled/対称ENCRYPT_DECRYPTを確認する。key ARNは今回runの一時証拠のみ。AWS/policyから設計を補わず、欠損・曖昧・未知条件で停止する。

ArtifactのpolicyはkeyごとにAction/Resource pattern、wildcard principalと暗号化条件StringEquals/NotEquals/Like/NotLike（IfExists含む）/Nullの論理積を評価する。未知の適用条件/principal/variable/否定scopeはINDETERMINATE。一般IAM engineに拡張せず、READ_DENIED/READ_UNCONFIRMED/MISMATCHを区別する。NoSuchBucketPolicyだけpolicyなしと扱う。403/timeout/壊れたpolicyを成功にしない。IAM/SCP/endpoint/実効PutObject・KMS権限は読取だけでPASSにしない。必要objectの実配置が書込確認であり、probe・IAM/KMS/policy緩和・public化は禁止。

Use fresh evidence at group preparation and each Stack Create/Execute boundary; evaluate policy per key. Resolve aliases separately and distinguish the requested key from the verified ARN. Do not treat APIs as an atomic snapshot or reuse evidence across return, approval, resume, repair, input changes or group transitions. Stop on failure; never reuse stale success.

object keyはprefix+SHA256+拡張子。不存在HEAD→IfNoneMatch="*"/checksum/ExpectedBucketOwner付きPutObject（Artifactは設計に従いSSEを指定）→古いHEAD無効化→新しいHEADでchecksum/size/必要versionとArtifactの暗号化を確認する。既存objectは一致時のみ再利用し、不一致/権限欠損で上書きしない。412は新HEAD一致時だけ再利用、409/timeout等の不明結果は上限付き確認/retryとし無条件PUTへ切り替えない。同じ準備内の確認済みobjectは共有し、Create/Execute境界はfresh HEADとする。

Lambda/Layer/definition/template URLで固定versionを消費する場合と、versionless s3 URI/current key消費を区別する。古いVersionIdのHEADをcurrent確認に使わず、hash keyだけで他主体の上書き防止を保証しない。Artifactの配置前に解決済暗号化条件/policy digestを今回run内へ記録し、境界/resumeで変更を検出したら停止する。旧Artifact objectに暗号化証拠がなければ停止。実行入力hash、copy hash、bucket/key/version/checksum、ChangeSetを維持し、変更object/ZIPを旧承認で実行しない。失敗時もpeer drainを維持する。

Template配置ではバケットのModel/Region/暗号化/Policy/KMSを事前照合せず、SSE headerを指定せずバケット既定の暗号化を使用する。HeadObject、checksum、size、ExpectedBucketOwner、条件付きPUTとversion確認は維持する。用途不明の旧記録はArtifactと同じ検証を行う。

ArtifactのexecutorにHeadBucket/Location/Encryption/Policy、ListBucket、GetObject（固定versionはGetObjectVersion）、PutObjectと必要KMS DescribeKey/暗号化/checksum取得権限、consumerの読取権限を設計する。自動付与しない。rollback用の過去artifactを自動削除せず、retention/lifecycleは明示設計による。status/URL/version/checksumをModel/Gitへ保存しない。

## DeployOrder selection and synchronization scope

SDK offline Preparation accepts either repeated `--stack` or inclusive numeric
`--order-from` / `--order-to` bounds. For example, `--order-to 20` selects all designed
Stacks through 20; `--order-from 30 --order-to 50` selects 30 through 50;
`--order-from 40 --order-to 40` selects 40; `--order-from 30` selects 30 and above.
Missing Order numbers are allowed. Mixed selectors, reversed/nonpositive bounds and
an empty selection stop before Task registration. Invalid Stack definitions, including
outside the selection, may stop preparation: errors identify StackName, DeployOrder,
the Model entry and invalid field/value. Only selected execution files are opened.

Preparation discovers owner services using explicit `cfn-logicalId` ownership and the
existing dependency index/mapping resolver. `--service` is optional and checks the
exact discovered set; it cannot add services. The exact StackNames and Resource
ownership (including explicit Model owners eligible for removal) are fixed in the Task. Controller `status`, `advance`, `sync` and `checkpoint`
continue with that complete `--stack` scope; a resumed Task never re-resolves an Order
range or gains more Stacks. Existing Tasks keep their recorded Deployment scope.

Only selected owner observations are patched. Owner service Views and necessary
references within those authorized services are regenerated through guarded APIs.
References from other services are discovered read-only and saved as `deferredConsumers`
in Stack progress, including consumer/key, producer, Stack and separate completion flags.
Those external services gain no Model/View write authority or full-quality validation
unless the same-target limited correction above is explicitly approved.
A service file shared across Orders is read for structure/reference integrity; selected
Resources and actual Model changes receive quality validation. Publication uses Change
Validation plus explicit selected Stack/Resource/identifier/mapping checks, and rejects
observation changes outside selected Resource ownership. View generation remains a separate output step.
Destroy and Import retain their existing propagation and permission checks.

Necessary external producers are not deployed automatically. The existing Export Resolver
checks current required Exports before creating a consumer ChangeSet; selected producers
still require success. Missing/unknown/pending values do not prove a dependency satisfied.
Snapshot, current AWS state checks, change/replacement approval, Order barriers,
same-Order concurrency, partial saves and local sync recovery remain required.
CLI deployment remains independent: the LLM fixes the explicit selected StackNames in
its Task and applies the same Order/dependency boundaries without calling SDK Preparation.
