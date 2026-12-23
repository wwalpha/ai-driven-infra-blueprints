# Import publication and display

Follow the prerequisites and return to [phase order](../08_import.md#phase-order) after this step.

## Publication and display

After current full-Review consent, publish using the same scope and evidence:

```console
python3 -B framework/scripts/model/cli.py import publish --environment <environment> --target <target> --service <service> --evidence <acquisition.json> --task-file tasks/<task-name>.md
```

Publish makes no AWS calls. It verifies acquisition/selection/full Review, candidate
syntax/native types, acquired values, identity and CREATE protection, fixed metadata,
nonselected preservation, actual reference after map, Task/worktree/HEAD/scope, original
bytes/absence/file sets and actual producer dependencies. Conflict rejects the whole
service candidate. Unknown/unavailable acquired values do not become empty settings.
Semantic reference warnings do not excuse structural errors or silently change values.

Prepare selected-service views in memory before source save; structural/JSON errors stop.
Reference-only inability reports WARNING and retained/not-generated display status.
Do not add ordinary Import naming/design-wide/generated-equality/loop/test gates.
All Model commands use the shared prepare/publish API, lock, journal and rollback.
Model and dependency index roll back on source transaction failure. No partial Resource save.

Display publication is a separate transaction. Display-only failure retains saved Model
and evidence. Recover without AWS reacquisition, re-Import or renewed unchanged consent:

```console
python3 -B framework/scripts/model/cli.py import recover-display --environment <environment> --target <target> --service <service> --evidence <original-acquisition.json> --task-file tasks/<task-name>.md
```

Recovery requires the Task-start Git baseline to match the acquisition source hashes and file sets, and the saved Model to match the reviewed candidate. If prior ownership cannot be established, stop without modifying displays.
Retain acquisition/Review/checkpoint on pending, dry-run, failure, cancellation or incomplete
display. Remove external sessions only after complete success or explicit termination.
Do not delete journals or fabricate completion receipts. For a successful managed Task,
follow [Complete and integrate](../../../../.agents/skills/worktree/SKILL.md#complete-and-integrate).
