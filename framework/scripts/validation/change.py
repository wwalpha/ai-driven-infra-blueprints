"""Change Validation entrypoints; Full Model validation is never called here."""

from functools import partial

import model.projection as _model_validation_projection
import model.validations.change_inputs as _model_validation_change_inputs
from contracts.model import REFERENCE_PENDING_DEPLOY, RESOURCE_TYPE_KEY, key_parts
from contracts.validation import VALIDATION_PASS
from design.catalog import DesignSchemaCatalog
from model.change_scope import change_reads
from model.core import ReferenceResolutionError
from model.identity import Resolver, display_anchor
from model.reference_values import ProducerValues
from services.reference_engine import REFERENCES
from validation.findings import Findings

import model as _model_api
from model import change_plan, reference_snapshot, references

BROKEN_REFERENCES = {
    "producer Model is absent",
    "producer Stack is absent",
    "producer Resource is absent or ambiguous",
    "producer Resource Type differs",
    "producer Property is absent or ambiguous",
    "producer Property does not belong to the expected Resource Type",
    "declared producer differs from the saved link; both meanings are retained",
}


def reference_inputs(snapshot, keys):
    """Keep receiving context and only the selected reference-bearing values."""
    return reference_snapshot(snapshot, keys)


def check_references(snapshot, keys, reads, findings):
    if not keys:
        return
    selected = reference_inputs(snapshot, keys)
    details = {}
    warnings, _ = references.diagnose(
        selected, reads, errors=findings.errors, details=details
    )
    validate_producer_inputs(
        selected, details, reads, findings, context_values=snapshot.authoritative
    )
    for warning in warnings:
        if warning.get("message") in BROKEN_REFERENCES:
            findings.check(
                False,
                f"invalid candidate reference: {snapshot.scope.path}: {warning['message']}",
            )
        else:
            findings.warn(warning)


def validate_plan(root, plan, scope=None, *, definitions_root=None):
    findings = Findings(root)
    if scope is not None and not plan.services <= scope:
        raise ValueError(
            "changed Model services require Validation scope: "
            + ", ".join("/".join(s) for s in sorted(plan.services - scope))
        )
    models = {
        change.after.scope.path: change.after
        for change in plan.changes.values()
        if change.after is not None
    }
    plan.metadata.setdefault("snapshots", {}).update(models)
    models.update(plan.metadata["snapshots"])
    with change_reads(root, plan.reads, models, metadata=plan.metadata):
        for change in plan.changes.values():
            if change.after is None:
                continue
            changed_resources = {
                logical: (number, resource)
                for logical, (number, resource) in change_plan.resource_map(
                    change.after.authoritative
                ).items()
                if logical in change.resources
            }
            anchors = [
                resource.get("anchor", logical)
                for logical, (_, resource) in change_plan.resource_map(
                    change.after.authoritative
                ).items()
            ]
            for _, resource in changed_resources.values():
                anchor = display_anchor(resource)
                if anchors.count(anchor) != 1:
                    raise ValueError("duplicate Resource anchor: " + anchor)
            result = _model_validation_change_inputs.check_change_inputs(
                change.after.scope.path,
                change.after.authoritative,
                root,
                change,
                definitions_root=definitions_root,
            )
            findings.include_diagnostics(result, scope={identity_for(change.after)})
            findings.checks += result.checks
            check_references(change.after, change.reference_keys, plan.reads, findings)
        for snapshot, keys in plan.contracts.values():
            # Incoming references have no permission to validate consumer quality.
            check_references(snapshot, keys, plan.reads, findings)
            selected = reference_inputs(snapshot, keys)
            findings.evaluate(
                "change.incoming-reference",
                {identity_for(snapshot)},
                partial(
                    _model_validation_projection.validate_json_documents,
                    selected.authoritative,
                    snapshot.scope.path,
                    warnings=findings.warnings,
                    reference_values=snapshot.authoritative,
                    context_values=snapshot.authoritative,
                ),
            )

    return findings


def validate_task(
    root,
    changed=None,
    output=None,
    scope=None,
    *,
    base=None,
    contract_file=None,
    definitions_root=None,
):
    plan = change_plan.task_plan(
        root, changed, output=output, base=base, contract_file=contract_file
    )
    findings = validate_plan(root, plan, scope, definitions_root=definitions_root)
    require_complete(findings)
    return findings.warnings


def validate_save(before, after, reads):
    return validate_saves(after.scope.root, ((before, after),), reads)


def validate_saves(root, candidates, reads):
    plan = change_plan.ChangePlan(reads=reads)
    snapshots = plan.metadata["snapshots"] = {}
    for before, after in candidates:
        if before.files and not before.authoritative:
            before = change_plan.comparison_snapshot(before)
        plan.changes[identity_for(after)] = change_plan.compare(
            before if before.files else None, after
        )
        snapshots[after.scope.path] = after
    change_plan.collect_contracts(root, plan)
    findings = validate_plan(root, plan)
    require_complete(findings)
    return findings.warnings


def require_complete(findings):
    if findings.status == VALIDATION_PASS:
        return
    incomplete = [
        f"{result.check_id}: {result.status}; scope={sorted(result.scope or [])}; "
        f"reason={result.metadata['reason']}"
        for result in findings.results.values()
        if result.candidate is findings.candidate and result.status != VALIDATION_PASS
    ]
    incomplete.extend(
        f"{item.get('code', 'validation')}: {item.get('message', 'unverified')}; "
        f"scope={item.get('scope', '')}"
        for item in findings.unverified
    )
    raise ValueError(
        "\n".join([*findings.errors, *incomplete]) or "Model validation incomplete"
    )


def identity_for(snapshot):
    return snapshot.scope.environment, snapshot.scope.target, snapshot.scope.service


def check_producer(evaluate, findings):
    try:
        evaluate()
    except ReferenceResolutionError as error:
        if not error.diagnostics or not all(
            item.get("category") == REFERENCE_PENDING_DEPLOY
            for item in error.diagnostics
        ):
            raise
        findings.warn(error)


def validate_producer_inputs(snapshot, details, reads, findings, *, context_values):
    resolver = Resolver(snapshot.scope.root, reads)
    resolver.catalog = DesignSchemaCatalog(snapshot.scope.root)
    resolver.models.update(details.get("models", {}))
    declarations = references.declarations(snapshot.authoritative)
    checked = set()
    for usage in details.get("usages", ()):
        if (
            usage.producer_kind != "resource"
            or usage.attribute is not None
            or usage.producer_id is None
        ):
            continue
        producer = next(
            (
                model
                for model in resolver.models.values()
                if model is not None
                and "/".join(
                    (model.scope.environment, model.scope.target, model.scope.service)
                )
                == usage.producer_scope
            ),
            None,
        )
        if producer is None:
            continue
        resources = dict(
            _model_api.ModelView(producer.authoritative).structural_resources()
        )
        resource = resources.get(usage.producer_id)
        if resource is None:
            continue
        spec = declarations.get(usage.metadata_id, {})
        prop = snapshot.authoritative.get(
            usage.consumer_key.rsplit(".", 1)[0] + ".property", ""
        )
        context = None
        if _model_api.key_kind(usage.consumer_key) == ("desired", "row"):
            rid = key_parts(usage.consumer_key)[2]
            row = dict(_model_api.ModelView(context_values).all_rows())[rid]
            context = _model_validation_projection.reference_context_for(
                context_values, rid, row, row.get("value"), "", snapshot.scope.root
            )
        forms = (REFERENCES.import_targets(prop, context) or {}).get(
            resource[RESOURCE_TYPE_KEY], ()
        )
        if spec.get("property"):
            forms = (spec["property"].split(".", 2)[-1],)
        if len(forms) != 1:
            continue  # A display-only link grants no authority to infer an output attribute.
        attribute = REFERENCES.formal_attribute(resource[RESOURCE_TYPE_KEY], forms[0])
        key = producer.scope.path, usage.producer_id, attribute
        if key in checked:
            continue
        checked.add(key)
        values = ProducerValues(producer, usage.producer_id, resource, resolver)
        evaluate = (
            partial(values.arn, attribute)
            if attribute
            == REFERENCES.formal_attribute(resource[RESOURCE_TYPE_KEY], "Arn")
            else partial(values.value, attribute)
        )

        findings.evaluate(
            f"change.producer-attribute.{producer.scope.environment}."
            f"{producer.scope.target}.{producer.scope.service}.{usage.producer_id}.{attribute}",
            {identity_for(snapshot)},
            partial(check_producer, evaluate, findings),
        )
