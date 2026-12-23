# Batch review, resume and lint

## Batch Review execution and resume

Execute the whole flow: Prepare → Scan + Progress → Review Init → Next → LLM Review →
submission JSON → Validate → Submit → Status → repeat for every batch while incomplete →
Export → existing Save → post-save Local Loop → report. Run `issues_scan.py prepare` to obtain
external paths; use `scan --progress <progress>` and `scan-status --progress <progress>`
to inspect execution. Heartbeats report process liveness, not forward progress. Use
`prepare --workspace <existing-external-directory>` to recover the same paths without changing
its checkpoint. On resume reuse the Scan and checkpoint and start with `review status`.
Use `issues_scan.py review init|next|page|confirm-page|validate|submit|status|inspect|revise|export` with the same external
`--artifact` and `--state` paths. See [commands and batch format](../../../../framework/rules/issues-review.md#review-controller).

- A valid Scan artifact allows Review even when Scan returns diagnostic FAIL/exit 1
  or processing ERROR/exit 2. Distinguish the command exit code from artifact creation
  failure; check the artifact through `review init`. Retain failed/unexecuted scope.
- `next` selects at most 20 pending IDs by default, in dependency order: Naming
  Context (target/policy plus every rule material), Human Confirmations, Naming,
  Judgments, Diagnostic Decisions, final additional Issues/Unverified confirmation.
  Owner assignments determine the exact Diagnostic Decision set. Do not reassign
  Python-proven owners or re-review mechanically validated IaC records without a
  judgment requirement.
- Read every returned item and its applicable rules/evidence. Related Human facts
  accompany Naming/diagnostics; other already reviewed facts have an artifact detail
  reference. Retrieve supporting material when needed, including after resuming;
  a shared reference does not excuse an unperformed judgment.
- Each Naming batch includes complete applicable rules and target/policy in shared
  `naming_context`, once per namespace. Resolve each item's `naming_rule_refs` there
  and check applicability within that batch, including mixed Resource Types. Earlier
  context Review or retrieval alone does not establish that an item was reviewed;
  judge it from the complete current batch, without relying on session memory.
- Output is bounded in UTF-8 bytes. Normal items follow Next → Review → Validate → Submit. An oversized single item is issued alone with `page_count` and `material_digest`; retrieve each zero-based page with `review page --section <section> --id <id> --batch-id <batch_id> --page-index <index>`. Read each complete page, then explicitly run `review confirm-page` with those arguments and its `--material-digest` and `--page-digest`. Retrieval alone does not confirm it. Pages are JSON text fragments; concatenate in order and decode JSON to reconstruct the complete original Batch, including shared Naming Context. Validate and Submit reject any unconfirmed page.
- Resume with the same Scan/checkpoint: `status` shows missing pages, and `next` reissues the same paged Batch without losing confirmations. A stale Batch or digest mismatch is rejected: inspect Status and reacquire the current Batch/page; never reuse old confirmations. Preserve the checkpoint and Scan.
- Explicitly judge every expected ID with reason/evidence and current Issues or
  Unverified information. Submit each complete batch immediately to checkpoint it.
  Run `review validate --artifact <scan> --state <checkpoint> --submission <submission>` before every Submit. Fix only the indicated submission errors; retain the checkpoint. A rejected/incomplete batch advances no IDs. Reacquiring a smaller batch replaces
  the outstanding Batch ID; submit that current batch. Identical resubmission is
  idempotent; different judgments cannot overwrite accepted results implicitly.
- Correct a mistaken accepted judgment explicitly: `review inspect --section <section>
  --id <id>` shows the current result and `result_digest`; use `review revise
  --revision <external-json>` with that Scan/Section/ID, `expected_digest`, a nonempty
  correction `reason` and complete replacement `result`. Normal Submit must never
  overwrite accepted IDs. A different current digest rejects a conflicting change;
  resending an already-applied result is idempotent. No revision history is saved.
- After revision, inspect Status and re-review the pending dependencies with Next →
  Review → Validate → Submit → Status. Owner changes invalidate only affected Diagnostic
  Decisions; unrelated accepted results remain. Final confirmation returns to pending
  when its inputs change. Its previous Issues/Unverified remain as `previous_result`
  in the final batch: recheck and explicitly retain, correct or remove those findings.
  Always Export again after correction, even when Status stays complete. Use the new
  Export for Save; never reuse an earlier Export. Continue through Save and post-save
  validation, without stopping because the remaining workload is large.
- Run `status` after each Submit. Continue until every section is complete; workload
  alone never justifies stopping before Review, Export, Save and post-save checks.
  The LLM's decision to stop early is not normal completion. Never register an ID
  as reviewed merely because it was fetched or to make Export pass.
- On session resume, first run `status` against the same Scan/checkpoint, then `next`
  for pending IDs. Accepted results persist in an atomic checkpoint outside the
  repository; retain both temporary files. Do not rescan, discard Review or compare
  current Model/IaC/Markdown/Git because inputs changed. The digest only binds the
  checkpoint to the original Scan artifact.
- Only a concrete continuation-blocking failure permits stopping. Report its exact
  cause, completed counts and remaining sections/IDs; preserve the checkpoint.
  Corruption, Scan mismatch, stale batches and conflicting judgments are explicit
  errors. Do not replace a mismatched/corrupt checkpoint or fabricate decisions.
- When complete, `export` invokes the existing full `review_snapshot()` validation.
  Pass the exported nine-field Review JSON to existing `save`; incomplete Review
  has no partial-report save path. Run the existing post-save Local Loop and retain
  saved reports on its failure, reporting publication and validation separately.

The controller preserves progress and supports resumption across sessions; it does
not restart a Copilot/agent session forcibly terminated by its platform. External
agent startup/scheduling is outside this workflow. OS temporary-file cleanup can
remove checkpoints, so retain the selected external files while resumption is needed.

## Immutable Snapshot and local lint

Apply the [local IMPORT handoff rules](../../../../framework/rules/issues-comparison.md#existing-import-parameter-handoffs) to active Parameter Refs and unique cross-stack exports. Compare validated recorded identifiers only on proven paths. Review remaining waits by producer, Model key, pointer and missing evidence. Keep AWS verification and design approval separate.

The scan emits only version 6. Use the Review Controller described above after Scan; do not process a large combined `detail` dump or construct reviewed-ID lists from retrieval alone. Export retains the exact Scan/context and all reviewed ID sets, current diagnostic assignments/decisions, additional current issues and unverified scope. Python-proven single-Service owners require no LLM reassignment. Ambiguous owners require evidence for an assigned Service or an explicit unresolved reason; unknown cause stays unverified even after owner assignment. Follow the [complete Review and Human file contract](../../../../framework/rules/issues-scan.md#commands-and-complete-review). Unsupported artifacts and extra/old Review fields are rejected. There is no partial-result saving API.

Keep comparison categories separate: `deferred` means reference comparison is on hold, `excluded` means outside the current comparison, `uncompared` means resolution/comparison could not complete, and `error` means a processing/evaluation failure. For validated IMPORT references subject to the existing handoff checks, `unobserved` and `awaiting_handoff` are deferred; `pending_deploy` is excluded. Deferred/excluded records remain in the artifact but receive no Issue ID and do not enter Issue counts. Deferred contributes to partial; pending_deploy does not contribute to uncompared, partial or repair-required counts. Its normal Markdown display is a dedicated exclusion count; causes remain available through explicit detail. Follow the existing [classification and aggregation contract](../../../../framework/rules/issues-comparison.md#comparison-coverage).

For CloudFormation comparison only, catalog API-only `Macie.ClassificationJob` is excluded. Report its count separately from PENDING_DEPLOY and retrieve the reason through excluded detail. Keep all API Model and Markdown checks. This establishes no API implementation, AWS existence or configuration match. Exclusions alone mean no compared records. Other resources retain their existing classifications.

Raw cfn-lint is planned from explicit selected CREATE Stack/template mappings independently of comparison success; lint each distinct template and declared Stack parameter file pair per region/policy. Scan checks CloudFormation Environment on the same pairs against the selected Target’s effective environment (`envAlias` when present, otherwise `environment`), even for condition-only references and matched properties. Review violations as Stack input diagnostics independently of IaC differences. Keep the actual file values for comparison and lint. IMPORT/API-only/Terraform are not_applicable. Respect effective HOME/cwd/Metadata configuration and offline schema selection. Missing/excluded/unmapped/unexecuted coverage remains unverified. Concrete owned template Errors become ordinary candidates; common/multiple/unknown ownership requires judgment and diagnostic_assignments. Proven scope-external resource diagnostics do not fail selected services. E0000 needs concrete decode provenance; I/O/internal failures and E0001/2/3 default to processing errors. Warning and Informational stay separate and non-numbered. Suppressed syntax diagnostics still leave downstream rule coverage incomplete.

Use validation_status ERROR/FAIL/INCOMPLETE/CHECKED separately from iac_status, review_required, lint coverage and publication_status. scan returns 2 for processing/input failures, 1 for ordinary/unassigned Error, otherwise 0. A saved artifact with processing errors reports SAVED and exit 2; preservation of acquired results does not make processing successful. Warning/Info or coverage-only do not promote to ordinary issues.

Retrieve bounded summary channels through detail for full coverage; do not ask for all raw diagnostics on stdout. Save the reviewed artifact without comparing current inputs or lint dependencies. Machine notices are scope-marked, non-numbered and generated only from the current Scan. Human confirmations come exclusively from the separate file. After saving, run `blueprint-loop.py --mode local --task-file tasks/<task-name>.md`
without `--write`, `--all` or `--staged`. For an `issues_save_only()` Task this checks
only the report save contract using existing Task/save authority checks: explicit
services, running or completed status, Required changes/Allowed paths/Modified files, both readable
report files and exact `exists:` Acceptance checks for both. Publication still requires running status; completed status permits read-only revalidation after completion, and suspended tasks are rejected. Do not rerun generic
scope/input presence, Model/design/display/IaC validation, Scan, cfn-lint, AWS or Git
diff checks. Snapshot/Review/publication guards remain at save time. Treat
publication_status, Scan validation_status and post_save_validation_execution as separate
information; save returns NOT_STARTED plus the command until Local Loop executes, without publishing a Validation result. A valid save
may be SAVED / Scan FAIL / post-save PASS; processing errors still return 2.
Retain saved reports if post-save validation fails. See [issues investigation](../../../../framework/rules/issues-comparison.md#offline-cfn-lint-and-coverage) for the complete contract.
