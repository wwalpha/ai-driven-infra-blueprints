---
name: export-test-report
description: Export saved /model-test audit logs to Excel with the AWS Blueprint report CLI. Use for generating or regenerating a workbook per Environment and Alias from existing execution logs.
---

# Model Test Excel report export

1. Select existing audit `.log` files within the requested scope. The usual log
   directory is `tests/results/<environment>/<alias>/`. The CLI reads every
   `.log` recursively, including archives, skips symlinks, and groups by log
   metadata. Use an input folder containing only the intended logs. If a shared
   folder mixes audit logs and scenario logs, use an audit-only subtree or stage
   copies of the intended audit logs in a temporary directory, preserving their
   relative paths. Include all selected runs for each target in a single export.
2. Run the public CLI from the repository root. Use the primary checkout's
   `reports/` directory as the default destination and honor an explicitly
   requested output directory. In a managed Worktree, pass the absolute
   `<primary>/reports` path using the `primary` path from Worktree Create or Setup
   so the output survives Worktree cleanup. Reuse the destination on reruns.
   The CLI atomically replaces its existing workbook for the same Environment
   and Alias.

   Pass both directories explicitly and quote paths. In a managed Worktree, insert
   `framework/scripts/worktree-cli.py run` after the Python launcher. Use the
   checkout's [pinned requirements](../../../framework/scripts/requirements.txt)
   and follow [Worktree Python setup](../worktree/SKILL.md#run-python-in-the-worktree)
   for that environment.

   ```console
   python -B framework/scripts/export-test-report.py --input-dir "<input-dir>" --output-dir "./reports"
   ```

   Use saved logs as the source of truth. Keep their contents and location intact.
   Export runs offline. Audit generation and human-run execution are covered
   separately in [Model Test](../model-test/SKILL.md). If there are no logs,
   report the missing input and stop.
3. Report the generated paths and the CLI totals for found, valid, invalid,
   duplicate logs, and generated workbooks. Check a workbook by reopening it
   with `openpyxl.load_workbook()` and confirming the `Summary`, the expected
   service sheets, and their internal links. Use the
   [README workbook rules](../../../README.md#model-test-excel-reports) when
   checking totals or tracing a detail through its Source File and Source Line.
4. Interpret export status separately from the audit Result. On exit `1`, report
   which workbooks were generated and which totals are incomplete. Read stderr
   for unassigned logs and save errors, and check the generated workbooks'
   `Import Status` and `Import Error` for assigned failures and conflicts. On
   exit `2`, report the argument or input error. Audit `FAIL` with
   `Import Status = VALID` represents a successfully imported audit result.
