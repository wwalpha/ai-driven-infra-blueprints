# Snapshot publication and reporting

## Snapshot and publication

Scan → complete LLM Review → validated immutable Snapshot → deterministic Markdown
rendering → atomic replacement. The frozen Snapshot stores serialized values; caller
mutations cannot alter it. Its execution time comes from Scan, never the save clock.
Ordinary Issue IDs are
deterministic from the current service/diagnostic; service headings and numbered
lists retain explicit service ownership and deterministic Issue IDs.

Neither report is read as an input, merged or used for state decisions. All ordinary Issues, unverified scope, processing errors and warnings come from this
Scan/Review only. Keep information in the artifact rather than expanding it in Markdown.
Render notices as concise target/check/reason text with necessary evidence; do not dump
internal JSON or IDs. A processing failure also recorded as unverified appears once under
processing errors, retaining incomplete status. Warnings remain non-numbered. A zero Issue count with incomplete coverage says検証未完了. Warning
sections remain separate from ordinary numbered Issues.
The generated reports hold no confirmed Human facts as authority and no old IDs,
resolved history, service blocks or verification-target restoration metadata.

Reuse `iac_report()` and the one existing aggregation/index. No second scan,
comparison, lint or regrouping occurs during publication. The same Snapshot renders
the same bytes. Under the shared publication lock, validate running Task and actual
destination paths, then use the common atomic-files transaction for only issues.md
and iac-issues.md. Old bytes are held only for rollback. Any failed
replacement restores all outputs, including a replacement that failed after rename.

Do not fingerprint inputs, compare Git/bytes/file sets, reject input changes or
trigger automatic rescan/review. Keep execution time and confirmed/unverified scope.
Concurrent edits during generation/validation/publication remain prohibited by the
repository operating rule. An explicit future Scan requires its own full Review.

## Input reuse and report detail

Keep invocation-local Model parsing, actual parts/keys/source lines, shared catalog,
schema and expression evaluator. Scan executes read-only service checks without PASS
cache reuse and retains independent diagnostics when Views/services fail. No persistent
snapshot cache, nested parallelism or service subagents. Evidence paths and positive
lines remain Scan-time data; publication does not reread Model/IaC/design sources.
Keep 4-worker maximum and cfn-lint's isolated workers.

The v6 artifact retains complete compact Issue IDs/category/cause/action/repair target/member
counts and its existing bounded overview (16 groups / 10 examples / 10 fields / 160 characters).
Ordinary Markdown retains all Issues, formal Issue IDs, Service H3 headings and evidence;
there is no count limit or display-synchronization-specific diagnostic expansion.
IaC Markdown retains Scan time/scope/status, every nonzero Issue classification count,
record category counts and the dedicated PENDING_DEPLOY exclusion count. Omit zero
categories and empty sections/tables. Show at most 50 compact Issues in existing
report_order, with ID/classification/target/problem only, and omission counts only when
needed (表示50件／全1194件／省略1144件). Do not present repair direction, actions,
field/Condition/value details, deferred examples or CLI instructions in normal Markdown.
Omitted Issues remain unresolved; display limits never change counts or repair scope.
Retrieve all Issues with `detail --section iac_issues --offset 0 --limit 50`, then fetch
members with `detail --section iac --issue-id ISSUE-<id> --offset 0 --limit 50`; page
until total is covered. If the temporary artifact is unavailable, a separately authorized
new Scan and complete Review may be needed. Add no persistent sidecar.
Do not reaggregate or paste the entire report into chat.

## Status, output and measurements

validation_status priority is ERROR (processing, including IaC category=error), FAIL (selected ordinary or unassigned Error), INCOMPLETE (required mechanical/lint checks unexecuted), CHECKED. Keep review_required, iac_status and lint coverage separate. Differences/uncompared only affect iac_status; not_applicable is never lint PASS. Error plus downstream-unexecuted coverage remains FAIL plus incomplete coverage; independent processing errors take ERROR precedence. Separate stage-error counts from affected IaC record counts.

scan exit: processing/input failure 2; ordinary/unassigned Error 1; otherwise 0. Coverage-only/Warning/Info/IaC differences alone do not raise the code. Save errors in authority/review/I/O return 2; successful publication returns 2 when the artifact has processing errors, otherwise 0 even with ordinary issues. stdout includes publication_status=SAVED and validation_status. The save API reports
post_save_validation_execution=NOT_STARTED and post_save_validation_command; it never claims Local
Loop PASS before execution. Record the actual subsequent Local Loop PASS/FAIL separately.
SAVED with Scan FAIL and post-save contract PASS is valid; SAVED with processing errors
still exits 2. Save/CHECKED/exit 0 never means AWS equality or all-range PASS.

warnings/information/unverified/processing_errors summaries expose total, at most five masked/brief previews, omitted counts and paged detail; code lists are bounded. Retain artifact overview limits and external all-Issue/all-member retrieval; normal IaC Markdown lists at most 20 Issues, while ordinary Markdown lists all Issues. Metrics separate mechanical, IaC comparison, aggregation and lint. runner wall_seconds ends after aggregation and excludes CLI JSON/output and LLM time; outer process wall time is a separate measurement. No unmeasured project speedup or worker/default changes.
