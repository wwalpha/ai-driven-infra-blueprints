# Issue reports and repair handoff

## Output

- Do not record work/completion reports or execution history such as “調査しました”, “保存しました”, or “検証PASS” in issue-list Markdown; report them only in chat. Also remove existing work reports from the scope being updated. Retain Scan execution time, confirmed/unverified scope, and diagnostics necessary as problem evidence. Show notices as target/check/reason text, without JSON expansion or internal metadata. Show a processing failure recorded in both channels once under processing errors; retain incomplete status. Information details remain in the artifact.
- For ordinary `issues.md`, use `環境／alias` as H2 and service names as H3, followed by numbered lists. Without an alias, use `環境／AWS account ID` as H2.
- Start numbering at 1 for each service block and state one problem per item. Do not create empty blocks.
- Briefly and specifically state the target resource/property and what is inconsistent/missing/unconfirmed for each problem. Attach its undecided point only when necessary judgments can be confirmed.
- Keep every ordinary Issue and its formal `<!-- issue-id: ... -->` under its Service heading; do not truncate the list. Internal diagnostic IDs remain available through artifact detail. Do not add special output for the disabled display synchronization check.
- Use paths relative to the saved file for issue evidence links. Put line numbers in display text, such as `[athena.md:20](../../../docs/designs/dev/cde/athena.md)`, rather than in link targets. Retain Scan-time source paths and positive line numbers without rereading current input files; do not save absolute paths. Enclose link targets in `<...>` if paths contain spaces.
- Add remedies/priorities when requested; limit output to the list when only an issue list is requested.

### IaC classification summary

- Use Python's bounded cause/action summary; do not reread/reaggregate all records or paste the whole `iac-issues.md` into chat. Use the Review Controller below to review every required ID before saving; `detail --offset --limit` remains available for supporting evidence.
- Both Markdown files are generated anew from the same reviewed whole-target Snapshot; no previous results, Human prose or service blocks are carried forward.
- See [IaC report grouping and publication](../../../../framework/rules/issues-comparison.md#iac-report-grouping-and-publication) for limits, omission counts, temporary artifact detail, masking and publication safety. Saving leaves `iac-issues.state.json` unchanged.

Output example (`issues/dev/cde/issues.md`):

```markdown
# 問題一覧

Scan実行日時: 2026-09-30 12:00:00 Asia/Tokyo
対象Service: macie
今回の検証: ローカルScanとLLM Review済み（AWS未検証）

## dev／cde

### macie

1. Macie Job / Bucket: 個人情報用bucketの参照先が未確定。 根拠: [macie.md:20](../../../docs/designs/dev/cde/macie.md)。 <!-- issue-id: 0123456789abcdef0123456789abcdef -->
2. Macie Job / Bucket: 部門別bucketの参照先が未確定。 <!-- issue-id: fedcba9876543210fedcba9876543210 -->

```

Save `dev／non-cde` problems to `issues/dev/non-cde/issues.md` in the same format.

## IaC Issue handoff to repair tasks

IaC Markdown shows nonzero classification counts and at most 20 Issues in existing report order;
omission counts appear only when needed. Omission never means resolved or out of scope.
It does not prescribe which side to repair. Retrieve every Issue with the existing
`issues_scan.py detail --section iac_issues --artifact <path> --offset 0 --limit 50`.
For a subsequent explicitly authorized repair task, use each `ISSUE-<id>` with the same
external artifact and `detail --section iac --issue-id ISSUE-<id> --artifact <path> --offset 0 --limit 50`;
advance offset until all Issues and members are inspected. Artifact overview examples
are display limits, never repair scope limits. Confirm evidence before selecting Model/IaC
changes and recompare all members afterward. Interrupted/uncompared records remain
unverified. If the temporary artifact is gone, obtain a separately authorized new Scan
and complete Review as needed; add no persistent sidecar. Ordinary `issues.md` retains
all Issue IDs for issue-fix. Do not start Model/IaC repair from this investigation skill.
