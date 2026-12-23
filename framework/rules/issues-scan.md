# Issue scan and review commands

## Commands and complete Review

Apply AGENTS section-reading rules and the issues skill's mandatory naming/display
rules. The following example assumes both named services are the entire target and
Human authorized both. For a smaller requested scope, scan it and report publication
refusal with missing services; do not broaden it automatically.

Prepare an external workspace with `issues_scan.py prepare`, and use the returned paths below.
`prepare --workspace <directory>` reuses an external workspace without modifying its checkpoint.
Progress is optional for existing callers; use `scan-status --progress <path>` to inspect it.
A heartbeat indicates liveness, not actual forward progress.

```console
python3 framework/scripts/issues_scan.py prepare --workspace /tmp/issues-work
python3 framework/scripts/issues_scan.py scan --environment dev --target-directory cde --service s3 --service iam --artifact /tmp/issues-work/scan.json --progress /tmp/issues-work/scan-progress.json
python3 framework/scripts/issues_scan.py review init --artifact /tmp/issues-work/scan.json --state /tmp/issues-work/checkpoint.json
python3 framework/scripts/issues_scan.py review next --artifact /tmp/issues-work/scan.json --state /tmp/issues-work/checkpoint.json --limit 20
# Explicit LLM judgment of every returned ID, then write /tmp/issues-work/submission.json.
python3 framework/scripts/issues_scan.py review validate --artifact /tmp/issues-work/scan.json --state /tmp/issues-work/checkpoint.json --submission /tmp/issues-work/submission.json
python3 framework/scripts/issues_scan.py review submit --artifact /tmp/issues-work/scan.json --state /tmp/issues-work/checkpoint.json --submission /tmp/issues-work/submission.json
python3 framework/scripts/issues_scan.py review status --artifact /tmp/issues-work/scan.json --state /tmp/issues-work/checkpoint.json
# Repeat Next / LLM Review / Validate / Submit / Status until complete, then:
python3 framework/scripts/issues_scan.py review export --artifact /tmp/issues-work/scan.json --state /tmp/issues-work/checkpoint.json --review /tmp/issues-work/review.json
python3 framework/scripts/issues_scan.py --task-file tasks/save-local-issues.md save --artifact /tmp/issues-work/scan.json --review /tmp/issues-work/review.json
```

Register the migration contract before any repository write. Declare all authorized
services and exact report paths, its own Task, Requirement IDs and `exists:` Acceptance.
Keep the read-only Human file out of both path declarations. Complete
final validation under [Validation policy](loop-engineering.md#validation-policy).
Actual validation errors are FAIL, even when diagnostic reports were saved.

Only artifact v6 is supported. Temporary Scan/Review files remain outside the
repository. No old artifact conversion, aliases or alternative partial-result save
API exists. External evidence belongs in the whole Scan's Review `issues`, within
its authorized services; never append partial evidence directly to a target report.

The Review has exactly these keys:

```json
{
  "scan_id": "this Scan ID",
  "reviewed_naming_context_id": "this Scan naming context ID",
  "reviewed_names": ["all Naming IDs other than AUTO_PASS"],
  "reviewed_judgments": ["all judgment IDs"],
  "reviewed_confirmations": ["all Human confirmation IDs"],
  "diagnostic_assignments": {
    "ambiguous diagnostic ID": {"status": "assigned", "service": "service-id", "evidence": "Verified source and Resource"},
    "unresolved diagnostic ID": {"status": "unresolved", "reason": "Shared source has no proven owner"}
  },
  "diagnostic_decisions": [
    {"id": "diagnostic ID", "outcome": "issue", "reason": "Current problem confirmed"}
  ],
  "issues": [],
  "unverified": []
}
```

Scan retains every Naming ID, Provider result, applicable rules and deterministic decision: `AUTO_PASS` (mandatory checks proven), `VIOLATION_CANDIDATE` (evidenced mandatory violation), or `REVIEW_REQUIRED` (evidence missing for an applicable mandatory check). Recommended Pattern differences, optional additions/omissions, unknown optional components and missing source-service guesses alone never require Review. An unresolved mandatory constraint cannot AUTO_PASS.

Review every non-AUTO_PASS naming ID and every judgment/confirmation ID, with no duplicates or sampling. Snapshot and Controller recompute automatic decisions from Scan evidence, reject forged decisions/duplicate IDs and require the exact remaining IDs in `reviewed_names`. Snapshot retains `automatically_reviewed_names` separately; their union with reviewed IDs covers every Scan name. Every Naming entry requires its Scan-generated decision and matching target context; reject incomplete artifacts and require an explicit rescan and Review. Existing machine diagnostics and all Human confirmations remain mandatory even for AUTO_PASS names. Submit
one decision for each current ordinary input violation or owner-assigned input violation.
Assignments cover exactly the owner-ambiguous diagnostic IDs. Python-proven owners require no assignment. Assigned decisions require a selected service and nonempty evidence; unresolved decisions require a nonempty reason and retain their diagnostic ID in unverified. Only input_invalid diagnostics with a proven owner can become ordinary Issues. check_failure remains in processing_errors and unverified; dependency_wait and unclassified remain unverified even after owner assignment. Every ID still requires review. Decisions cover only ordinary input violations and owner-assigned input violations; unresolved diagnostics never become Issues.
`issue` decisions require ID/outcome/reason. `excluded` and `conflict` additionally
require `confirmation_id`, `target: {resource, property}` and current `evidence`.
An exclusion requires the confirmed exception's Rule/diagnostic ID/condition and exact
applicable structured diagnostic scope; Review `target` never supplies missing
diagnostic identity. `issues`
contains additional current LLM findings with service/message and optional relative
source path/positive line, resource/property/rule. Additional Naming Issues use
`rule: "review.naming"`, the exact `naming_item_id`, matching service/resource/property,
`applied_rule`, `violation` and concrete `evidence`. Violation is one of
`required_missing`, `format`, `confirmed_mismatch`, `rule_missing`, or
`provider_constraint`; confirmed mismatches also require `expected` and `actual`.
`format` requires an evidenced applicable mandatory structure or explicit mandatory rule, not recommended Pattern mismatch alone. Confirmed mismatches require a unique, provable component binding; reject invented expected/actual values. Existing diagnostics cannot be duplicated by changing Rule or Source spelling. Inspect required naming IDs and only components present in the applicable pattern. Unknown
semantic components are neither violations nor unverified; never infer their values.
Still report independently verifiable violations and retain CREATE/IMPORT scope.
`unverified` normally contains exactly service/check/reason. For `check: "naming"`,
add `failure_kind` as `input_unavailable`, `read_failure`, or `execution_failure`
and describe the actual incomplete check in reason. Do not claim unexecuted checks succeeded.
