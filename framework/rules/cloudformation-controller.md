# Deployment controller and recovery

## Independent controller runs and execution timing

This section's Controller commands, Scheduler, Task-local progress and receipts describe the existing **SDK method**.
They are not CLI execution/recovery dependencies. The fixed-input Snapshot,
Model/Observed/View, Validation and Git integrity requirements still apply to CLI;
its independent procedure and non-AWS completion path are defined above.

### LLM-controlled short operations

Use `cloudformation-deploy.py --action status|advance|sync|checkpoint` from the returned Worktree root, with the same current Task, Target and complete Stack scope.
Only the LLM chooses sync timing and explicit `--sync-stack` names. Do not use Sub Agents,
a background Model writer, fixed-period sync or Python-driven agent control.

- `status` reads current AWS and displays current Stack state, this attempt's result,
  Model save, Snapshot validation and Task status separately.
- `advance` reads current AWS first and advances one bounded poll/prepare/execute turn.
  It keeps DeployOrder and the configured concurrency. A failed Stack does not stop
  independent peers in the same Order. A later Order requires prior Order success;
  saving a failure Snapshot never grants that success.
- `sync` reads the selected current observations, atomically saves permitted Model
  changes, generates available services and validates the local candidate. No separate
  checkpoint command is required.
- `checkpoint` resumes a saved local sync and its validation without a new AWS
  execution or fresh observation; it is not a Git checkpoint or publication.

Sync accepts successful, failed, rolled-back, partially applied, unexecuted, running
and unreadable Stacks. Unexecuted does not mean absent. Consistent observations may
be saved while another Stack is changing; no target-wide quiescence is required.
Generation failures retain saved Model authority and successful service outputs;
stale Views are not claimed current. True structural/reference/scope/View mismatch
blocks completion, retaining the candidate for local recovery without new AWS work.

### Explicit operations

Specify `--action` for each invocation. Use `advance` for a bounded turn and `status` to inspect current requests without saving or publication. Select `sync` for Model saving and `checkpoint` for saved local sync recovery. Select sync before the producer/consumer input handoff. Claimed inputs remain fixed; a later update invocation may claim its newly implemented, previously unused Consumer inputs. This grants no IaC changes to Deploy.

Normal decisions use current scoped DescribeStacks and ChangeSets plus this Task's
fixed inputs. CREATE_COMPLETE / UPDATE_COMPLETE / IMPORT_COMPLETE are successful
current states, but do not prove the current Desired is applied. Build/review the
current ChangeSet. UPDATE_ROLLBACK_COMPLETE permits a subsequent update while
retaining the failed attempt result. UPDATE_ROLLBACK_FAILED and ROLLBACK_COMPLETE
retain AWS's actual operation restrictions. REVIEW_IN_PROGRESS is classified with
current ChangeSet execution, never by suffix alone. Structured absence is ABSENT;
read/permission/network failures are UNKNOWN, never absence.

Keep this Task's original Stack ID, ChangeSet ID and token when a submission reply is lost. Report an uncertain outcome without blind resubmission. A new Deploy uses a new Task and checks current AWS Account, Region, Stack and ChangeSet state, without consulting another Task's local progress. Do not submit new AWS operations while AWS is busy or its state is unknown.

### Local Deploy completion

Use the new Worktree and Task ID returned by the Worktree Skill for Preparation, AWS execution, Observed and View synchronization, Validation and Task completion. Python Setup must be ready before Deploy; no past Task or Worktree search or reuse is part of a new Deploy. Run Deploy Python commands as described in [Deploy local entry](../../.agents/skills/deploy/SKILL.md#local-entry). `sync --final` completes the local Task only after settled requests, required saves, Views and Validation. Worktree Skill owns Git integration and Cleanup. A settled failed attempt may complete with Deploy FAIL unchanged; active or uncertain requests prevent completion and retain the Worktree and original execution evidence for same-Task recovery.

A settled request may have an UNKNOWN attempt outcome while its current Snapshot is
saved and validated independently. Never persist UNKNOWN as an identifier. Exact root
Stack events use the original StackId/token; later operations cannot rewrite the attempt.

### Deploy contract correction

The suspended same-Task operation in [Self recovery](task-contract.md#self-recovery)
permits monotone additions only to Validation scope, Modified files and Allowed paths.
Missing owner services must match fixed Execution scope and unique Model ownership of
the saved execution inputs. A Task without fixed Resource evidence is BLOCKED;
no Execution scope is inferred or added. Exact entrances, necessary parts and generated
Markdown/JSON are derived from Model sources, never directory-wide permissions. Existing
observation writers still permit only observed fields; additions grant no Desired or IaC
authority. Preserve all other contract content. Changes to target/Account/Region/Stack, execution
units/templates/parameters/artifacts, permissions or consent require their original Human
authority and cannot be disguised as preparation omissions. The digest comparison in normal
Deploy remains mandatory.

Correction requires the current Python environment, original contract text and readable
saved progress. Existing applicable lifecycle/HEAD/index integrity checks remain in force. It verifies current project target, execution
units, file identities/consumed hashes/unit digests, saved Model inputs, and closed checkpoint
receipts. Current Task operations must be settled: an uncertain submission, active/unknown recorded Stack or active controller stops correction. No AWS read is used to settle operations on this path. Missing progress/input evidence stops.

Pending Observed and generation Intents may be rebound only after checking original Task
bytes, ownership, execution evidence, exact before/after manifests, current bytes, file
selections and corrected output authority. Existing journal recovery verifies its originals
belong to that Intent before restoring an interrupted batch. Candidates are preserved,
never initialized, discarded or unconditionally regenerated. A generation error requires
its retained generation Intent. An unfinished checkpoint without an adopted after/final
candidate may continue when every changed byte is explained by those Intents or a verified
observation patch from its Git source. A fixed after/final candidate, commit intent,
pending/conflicted/final Git publication or unresolved failure evidence
stops for review of the retained evidence first. Failure
evidence is inspected and retained, never implicitly erased. Completed Tasks are not
reopened. Missing/inconsistent proof is BLOCKED with its concrete recovery need.

Same-target reference consumers require explicit Human consent for each service. Review
retained Producer/Consumer/Reference Key/Stack evidence, add exact outputs and Validation
entries to the external candidate, and pass
`--approve-deferred-consumer <environment/target-directory/service>` alongside
`--correct-deploy-contract`. The option records consent; it does not obtain or infer it.
Only matching typed references to selected owners qualify. Consumer updates may remove
stale Observed values on those reference Rows; they cannot save derived ARNs, change
Desired or observe arbitrary Resources outside selected Stacks. `ownerObservedSynced`,
`referenceObservedSynced` and `referenceSynced` are separate: the last requires the Model
barrier and successful generated publication. Deferred records remain after resolution;
`sync-model` alone cannot resolve them.

Other Environment/Account/alias consumers retain exact scope, producer, key and Stack in
Deferred evidence and receive no authority. Typed references resolve within their Target;
cross-target declared dependencies require independent authorized Model synchronization
in the consumer's existing workflow, or Human facts/IMPORT refresh when acquisition is
needed. Present affected Target, key, producer Stack and unconfirmed facts; do not create
or execute a follow-up Task automatically or claim View generation changed Consumer AWS.

The operation holds existing progress, failure-evidence, Model publication and lifecycle locks. It compares candidate, contract, Git/index, project inputs, progress and
temporary template owners again before saving. One rollback batch changes the current
contract, lifecycle identity/text, progress identity, verified closed receipt identities and
matching temporary template ownership, including pending Intent identities. Tokens/results,
input digests, consumed inputs, Snapshot and checkpoint history remain unchanged.
Snapshot validation becomes NOT_RUN. A transient intent in the existing lifecycle protects
multi-file interruption, not a history or approval ledger. Normal Deploy rejects an unfinished
intent. Retry the same correction command with the exact external candidate: only unchanged
inputs and files individually matching recorded before/after bytes permit restoration of
the prior batch and revalidation of the correction. Unknown/concurrent bytes stop and remain
untouched; never hand-edit metadata or remove locks. Ordinary save failures roll back;
unrecoverable interruption retains the intent and evidence for review. Correction does not
resume execution, reissue AWS, erase progress, waive failed checks or complete the Task.
Continue with `--check-resume-scope`, the authorized `--resume` and needed Controller
`sync`/`checkpoint`, using the complete fixed Stack scope. A retained candidate is finished
without collecting it twice. Do not relaunch old `preparation.json` through `--run-controller`
after correction, or `advance`/redeploy successful Stacks as recovery.

### Deployment execution

Use current Task/target/account/Region/profile/scope/input guards before each mutation, original ChangeSet ID/Stack ID and full content re-fetch immediately before Execute, and one stable persisted Token for uncertain submissions. Human approval applies only to the current complete destructive ChangeSet. Hold new starts for actual authority/scope/concurrency violations and drain active requests. A failed Stack leaves independent same-Order peers eligible; later Orders still require their earlier AWS success conditions. The LLM explicitly saves current observations for any outcome and verifies current Output/Export facts. Retain/DELETE_SKIPPED/unknown destruction and integrated children without identifiers never reset identifiers. Do not change IaC, widen scope or infer missing evidence.
