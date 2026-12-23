"""IMPORT waits and normal exclusions within the six comparison categories."""

from dataclasses import dataclass, field

from contracts.model import MODEL_PENDING_DEPLOY, RESOURCE_TYPE_KEY
from design.policy_tables import literal
from services.reference_engine import REFERENCES
from services.registry import REGISTRY
from utils.arn_values import generated_attribute
from utils.cloudformation.inputs import Blocked
from utils.comparison_contract import CATEGORIES as CATEGORIES
from utils.comparison_contract import PHASES
from utils.comparison_contract import validate_cause as validate_cause
from utils.iac_values import Expression

from .reference_evidence import identifier_text

HIDDEN_PROPERTIES = REGISTRY.design_tables.get("HIDDEN_PROPERTIES", frozenset())


class DesiredPendingDeployExcluded(Blocked):
    def __init__(self, consumer_property):
        self.iac_cause = dict(
            kind="desired-value-excluded",
            phase="pending_deploy",
            consumer_property=consumer_property,
        )
        super().__init__("desired value comparison excluded: pending_deploy")


class ImportReferenceDeferred(Blocked):
    def __init__(
        self,
        phase,
        service,
        identity,
        resource_type,
        attribute,
        consumer_property,
        *,
        reason="approved handoff required",
    ):
        if phase not in PHASES:
            raise ValueError("invalid IMPORT deferral phase")
        self.iac_cause = dict(
            kind="import-reference-excluded"
            if phase == "pending_deploy"
            else "import-reference-deferred",
            phase=phase,
            producer=dict(
                service=service,
                resource=identity,
                resourceType=resource_type,
                attribute=attribute,
            ),
            consumer_property=consumer_property,
        )
        super().__init__(
            "IMPORT reference comparison excluded: pending_deploy"
            if phase == "pending_deploy"
            else "IMPORT reference comparison deferred: " + phase + "; " + reason
        )

    def with_reason(self, reason):
        """An unordered comparison may try several candidates for this Model leaf."""
        producer = self.iac_cause["producer"]
        error = ImportReferenceDeferred(
            self.iac_cause["phase"],
            producer["service"],
            producer["resource"],
            producer["resourceType"],
            producer["attribute"],
            self.iac_cause["consumer_property"],
            reason=reason,
        )
        error.model_key = self.model_key
        error.pointer = self.pointer
        return error


@dataclass(frozen=True, eq=False)
class AwaitingParameter(Expression):
    """Keep a validated typed leaf opaque until the comparison pairs it with IaC."""

    wait: ImportReferenceDeferred = field(repr=False, kw_only=True)


def failure_category(error):
    if isinstance(error, DesiredPendingDeployExcluded):
        return "excluded"
    if isinstance(error, ImportReferenceDeferred):
        return (
            "excluded" if error.iac_cause["phase"] == "pending_deploy" else "deferred"
        )
    return "uncompared" if isinstance(error, (Blocked, KeyError)) else "error"


def defer_import_reference(inputs, symbol, resource, consumer_property):
    """Called only after producer and receiving contracts, and existing exceptions, pass."""
    if not inputs.local_comparison or consumer_property is None:
        raise Blocked(
            "IMPORT reference requires a proven receiving contract and approved handoff; no physical ID inference"
        )
    service, identity = symbol["$resource"]
    kind, attribute = resource[RESOURCE_TYPE_KEY], symbol["$attribute"]
    rows = [
        (rid, row)
        for rid, row in inputs.rows[service][identity]
        if row["property"] == kind + "." + attribute
    ]
    if not rows and not (
        kind + "." + attribute in HIDDEN_PROPERTIES
        and generated_attribute(inputs.catalog.schema(kind), attribute)
    ):
        raise Blocked("identifier Property is missing; reference contract is unproven")
    if len(rows) > 1:
        raise Blocked("identifier Property is ambiguous")
    authority = inputs.models[service].authoritative
    key = f"observed.row.{rows[0][0]}.value" if rows else None
    if key not in authority:
        phase = "unobserved"
    elif literal(authority[key]) == MODEL_PENDING_DEPLOY:
        phase = "pending_deploy"
    else:
        observed = identifier_text(inputs, kind, attribute, authority[key])
        classify = REGISTRY.comparison_contract(kind).identifier_format
        if (
            classify
            and REFERENCES.ref_attribute(kind) == attribute
            and classify(observed, inputs.resources) != attribute
        ):
            raise Blocked(
                "attribute_format_unproven: recorded identifier does not match producer attribute"
            )
        phase = "awaiting_handoff"
    error = ImportReferenceDeferred(
        phase, service, identity, kind, attribute, consumer_property
    )
    if phase == "awaiting_handoff":
        error.observed = observed
    raise error
