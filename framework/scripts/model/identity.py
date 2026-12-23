"""Fixed service-local Resource identities and internal, scope-checked addresses."""

import json
import posixpath as _imports_posixpath
import re

import design.catalog as _imports_design_catalog
import utils.aws_catalogs as _imports_utils_aws_catalogs
from contracts.model import RESOURCE_LOGICAL_ID_KEY, RESOURCE_TYPE_KEY
from services.reference_engine import REFERENCES
from services.registry import REGISTRY
from utils.input_cache import scan_cache

import model.change_scope as change_plan
import model.dependency_index as dependency_index
import model.environment_values as environment_values
import model.importing.scope as _imports_model_importing_scope
import model.sources as _imports_model_sources
from model.core import COUNTERS as COUNTERS
from model.core import (
    FrameworkUnsupportedError,
    ModelNeedsFixError,
    ReferenceResolutionError,
    entries,
    resource_groups,
    structural_entries,
)
from model.core import counters as counters
from model.core import prefix as prefix
from model.core import resource_index as resource_index
from model.core import resource_link as resource_link
from model.core import sequence as sequence
from model.format import LINKS, link_scope
from model.reference_nodes import parse


def allocate(values, resource_ids):
    """Prepare explicit additions in caller-selected order; publish the returned map once."""
    result, state = dict(values), counters(values)
    resources = dict(entries(values, "desired.resource."))
    selected = tuple(resource_ids)
    if len(selected) != len(set(selected)):
        raise ValueError("duplicate allocation selection")
    for number in selected:
        resource = resources[number]
        if resource.get(RESOURCE_LOGICAL_ID_KEY):
            raise ValueError("cannot reallocate a saved logicalId: " + number)
        kind = resource[RESOURCE_TYPE_KEY]
        state[kind] = state.get(kind, 0) + 1
        result[f"desired.resource.{number}.logicalId"] = (
            f"{prefix(kind)}_{state[kind]:03d}"
        )
    result[COUNTERS] = json.dumps(state, sort_keys=True, separators=(",", ":"))
    resource_index(result)
    return result


def preserve_allocation(before, after):
    old, new = counters(before), counters(after)
    for kind, number in old.items():
        if new.get(kind, -1) < number:
            raise ValueError("lastAllocated cannot decrease or disappear: " + kind)
    previous = dict(structural_entries(before, "desired.resource."))
    current = dict(structural_entries(after, "desired.resource."))
    resource_index(
        {
            key: value
            for key, value in after.items()
            if key == COUNTERS
            or key.startswith("desired.resource.")
            and key.endswith((".resourceType", ".logicalId"))
        }
    )
    additions = {}
    for number, resource in current.items():
        if number in previous:
            if resource.get(RESOURCE_LOGICAL_ID_KEY) != previous[number].get(
                RESOURCE_LOGICAL_ID_KEY
            ):
                raise ValueError("saved logicalId cannot change: " + number)
        else:
            kind = resource[RESOURCE_TYPE_KEY]
            serial = sequence(kind, resource.get(RESOURCE_LOGICAL_ID_KEY))
            if serial <= old.get(kind, 0):
                raise ValueError(
                    "logicalId sequence was already allocated: "
                    + resource[RESOURCE_LOGICAL_ID_KEY]
                )
            additions.setdefault(kind, []).append(serial)
    for kind in old.keys() | new.keys():
        expected = old.get(kind, 0) + len(additions.get(kind, ()))
        if new.get(kind, 0) != expected or sorted(additions.get(kind, ())) != list(
            range(old.get(kind, 0) + 1, expected + 1)
        ):
            raise ValueError(
                "allocation state does not match Resource additions: " + kind
            )


def address(scope, resource, *, consumer_scope=None, label=None):
    """Build only explicitly requested new links, using the saved Resource anchor."""
    posixpath = _imports_posixpath
    destination = "/".join((scope.environment, scope.target, scope.service + ".md"))
    filename = scope.service + ".md"
    if consumer_scope is not None:
        filename = (
            ""
            if scope == consumer_scope
            else posixpath.relpath(
                destination,
                "/".join((consumer_scope.environment, consumer_scope.target)),
            )
        )
    return f"[{label or resource[RESOURCE_LOGICAL_ID_KEY]}]({filename}#{resource['anchor']})"


def parse_reference(value, scope):
    match = resource_link(value)
    if not match:
        raise ValueError("invalid Markdown Resource reference: " + str(value))
    producer = link_scope(scope.environment, scope.target, scope.service, match[2])
    return (*producer.split("/"), match[3])


def reference_tokens(text):
    for match in LINKS.finditer(text):
        if resource_link(match[0]):
            yield match


def display_anchor(resource):
    anchor = resource.get("anchor")
    if not anchor:
        raise ReferenceResolutionError("Resource has no saved anchor")
    if (
        not isinstance(anchor, str)
        or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", anchor) is None
    ):
        raise ValueError("invalid Resource anchor: " + str(anchor))
    return anchor


def anchor_index(values):
    """Retain ambiguous anchors for semantic diagnostics, without guessing identities."""
    result = {}
    for number, resource in structural_entries(values, "desired.resource."):
        anchor = resource.get("anchor")
        if anchor:
            result.setdefault(anchor, []).append((number, resource))
    return result


def select_anchor(index, anchor, reference):
    matches = index.get(anchor, ())
    if len(matches) != 1:
        raise ReferenceResolutionError(
            "Resource anchor is absent or ambiguous", reference=reference
        )
    return matches[0]


class Resolver:
    """One logical identity index per immutable target snapshot."""

    def __init__(self, root, reads=None):
        FileReads = _imports_model_sources.FileReads
        self.root, self.reads, self.models, self.indexes = (
            root,
            reads or FileReads(),
            {},
            {},
        )
        self.overrides = dict(change_plan.candidate_snapshots(root, self.reads))
        _, selected_reads, models = change_plan.inputs_for(root)
        if change_plan.read_identity(selected_reads) is change_plan.read_identity(
            self.reads
        ):
            self.overrides.update(models)
        self.models.update(self.overrides)
        self.reference_revision = getattr(self.reads, "reference_revision", None)
        self.logical_indexes = {}
        self.catalog = None

    def refresh(self):
        revision = getattr(self.reads, "reference_revision", None)
        mutable = any(
            not isinstance(
                snapshot.authoritative, _imports_model_sources.SnapshotValues
            )
            for snapshot in self.overrides.values()
        )
        if revision is not self.reference_revision or mutable:
            self.models = dict(self.overrides)
            self.indexes.clear()
            self.logical_indexes.clear()
            self.reference_revision = revision

    def target(self, scope):
        target, _ = _imports_model_sources.target_for(scope, self.reads)
        return target

    def resolve(self, value, scope):
        node = parse(value)
        snapshot, number, resource = self.resolve_logical(node.logical_id, scope)
        self.validate_attribute(resource[RESOURCE_TYPE_KEY], node.attribute)
        return snapshot, number, resource

    def _scan_producers(self, scope, logical_id):
        sources = _imports_model_sources
        cache = scan_cache()
        if cache is None or not isinstance(self.reads, sources.FileReads):
            return sources.list_models(scope, self.reads)
        key = (
            Resolver,
            self.reads,
            scope.environment,
            scope.target,
            _imports_model_importing_scope.read_context(scope.root),
        )
        if key not in cache:
            # Never discard duplicates or preloaded overrides. If an entrance
            # fails, let the ordered resolver attribute the original failure.
            producers = sources.list_models(scope, self.reads)
            index = {}
            try:
                for producer in producers:
                    if producer.service == "cloudformation-stacks":
                        continue
                    with _imports_model_importing_scope.reference_reader(producer.path):
                        raw = sources.raw_model(producer, self.reads)
                    for name in resource_groups(raw.authoritative):
                        index.setdefault(name, []).append(producer)
            except (OSError, ValueError, KeyError, TypeError):
                cache[key] = None
            else:
                cache[key] = index
        index = cache[key]
        if index is None:
            return sources.list_models(scope, self.reads)
        return index.get(logical_id, ())

    def resolve_logical(self, logical_id, scope):
        """Index exactly one environment/target snapshot once, retaining ambiguity."""
        sources = _imports_model_sources
        key = (scope.environment, scope.target, logical_id)
        if key not in self.logical_indexes:
            index = {}
            session = sources.session_reads(self.root)
            changing = change_plan.active()
            scopes = {
                producer.path: producer
                for producer in (
                    session.logical_models(scope, logical_id)
                    if session is not None
                    else dependency_index.change_logical_models(
                        self.root,
                        scope.environment,
                        scope.target,
                        logical_id,
                        self.reads,
                    )
                    if changing
                    else self._scan_producers(scope, logical_id)
                )
            }
            scopes.update(
                {
                    path: snapshot.scope
                    for path, snapshot in self.models.items()
                    if snapshot is not None
                    and snapshot.scope.root == self.root
                    and (snapshot.scope.environment, snapshot.scope.target)
                    == (scope.environment, scope.target)
                }
            )
            for producer in scopes.values():
                producer_index = producer.path, changing
                if (
                    producer.service == "cloudformation-stacks"
                    or producer.path not in self.models
                    and self.reads.kind(producer.path) == "missing"
                ):
                    continue
                try:
                    if producer.path not in self.models:
                        with _imports_model_importing_scope.reference_reader(
                            producer.path
                        ):
                            raw = sources.raw_model(producer, self.reads)
                        groups = resource_groups(raw.authoritative)
                        if not groups.get(logical_id):
                            continue
                        if changing:
                            self.models[producer.path] = raw
                            self.indexes[producer_index] = groups
                        else:
                            with _imports_model_importing_scope.reference_reader(
                                producer.path
                            ):
                                self.models[producer.path] = sources._source_snapshot(
                                    producer, self.reads
                                )
                    snapshot = self.models[producer.path]
                    if snapshot is None:
                        raise FrameworkUnsupportedError(
                            "producer Model is unreadable", targetLogicalId=logical_id
                        )
                    if producer_index not in self.indexes:
                        self.indexes[producer_index] = (
                            resource_groups(snapshot.authoritative)
                            if changing
                            else resource_index(snapshot.authoritative)
                        )
                    found = self.indexes[producer_index].get(logical_id)
                    if changing:
                        resources = found or ()
                    else:
                        resources = (found,) if found else ()
                except ModelNeedsFixError as error:
                    error.diagnostic.update(
                        producerModel=str(producer.path),
                        fixModels=[str(producer.path)],
                    )
                    raise
                for number, resource in resources:
                    index.setdefault(resource.get(RESOURCE_LOGICAL_ID_KEY), []).append(
                        (snapshot, number, resource)
                    )
            self.logical_indexes[key] = index
        matches = self.logical_indexes[key].get(logical_id, ())
        if len(matches) != 1:
            raise ModelNeedsFixError(
                "producer logicalId is absent"
                if not matches
                else "producer logicalId is ambiguous",
                code="MODEL_REF_TARGET_MISSING"
                if not matches
                else "MODEL_REF_TARGET_AMBIGUOUS",
                targetLogicalId=logical_id,
                fixModels=sorted(
                    {str(snapshot.scope.path) for snapshot, _, _ in matches}
                )
                if matches
                else [str(scope.path)],
            )
        return matches[0]

    def validate_attribute(
        self, kind, attribute, *, field=None, context=None, operand=False
    ):
        declared = (REFERENCES.import_targets(field, context) or {}) if field else {}
        if (
            field
            and not declared
            and REFERENCES.context_required_at(field, context)
            and not environment_values.value_property(
                ".".join(field.split(".")[:2]),
                field,
                environment_values.mapping_for(
                    self.root, ".".join(field.split(".")[:2])
                ),
            )
        ):
            receiver = ".".join(field.split(".")[:2])
            policy = (
                REFERENCES.policy(receiver, field, context)
                if receiver in REGISTRY
                else None
            )
            reason = (
                policy.unproven_reason
                if policy and policy.unproven_reason
                else "reference context or receiving property"
            )
            raise FrameworkUnsupportedError(reason + " contract unproven: " + field)
        if declared and kind not in declared:
            raise ModelNeedsFixError(
                "JSON Resource reference type differs from receiving property",
                code="MODEL_REF_TYPE_MISMATCH",
            )
        if not isinstance(attribute, str) or not attribute:
            raise ModelNeedsFixError(
                "JSON Resource attribute must be a nonempty string",
                code="MODEL_REF_INVALID_ATTRIBUTE",
            )
        if self.catalog is None:
            self.catalog = _imports_design_catalog.DesignSchemaCatalog(self.root)
        try:
            self.catalog.schema(kind)
        except KeyError as error:
            raise FrameworkUnsupportedError(
                "Framework unsupported producer ResourceType: " + kind
            ) from error
        returned = REFERENCES.formal_attribute(kind, attribute)
        if (
            declared
            and not operand
            and REFERENCES.formal_attribute(kind, attribute)
            not in {REFERENCES.formal_attribute(kind, form) for form in declared[kind]}
            or not (
                REFERENCES.arn_shape(kind) is not None
                and returned == REFERENCES.formal_attribute(kind, "Arn")
            )
            and returned != REFERENCES.ref_attribute(kind)
            and not REFERENCES.has_getatt(
                kind, returned, self.catalog.schema(kind).get("readOnlyProperties", ())
            )
            and REFERENCES.arn_form(kind, attribute) is None
            and kind + "." + attribute not in REFERENCES.attributes_for(kind)
            and attribute
            not in _imports_utils_aws_catalogs.catalogs_for(self.root).selected(kind)
        ):
            raise ModelNeedsFixError(
                "unsupported JSON Resource attribute: " + kind + "." + attribute,
                code="MODEL_REF_INVALID_ATTRIBUTE",
            )

    def validate_reference_type(self, kind, attribute, field):
        """Typed nodes occupy one complete value under the receiving schema."""
        returned = REFERENCES.formal_attribute(kind, attribute)
        try:
            actual = self.catalog.property_schema(kind, returned).get("type")
        except KeyError:
            actual = REFERENCES.return_type(kind, returned)
            if actual is None and (
                returned == REFERENCES.ref_attribute(kind)
                or REFERENCES.arn_form(kind, attribute) is not None
                or kind + "." + attribute in REFERENCES.attributes_for(kind)
            ):
                actual = "string"
        consumer_kind = ".".join(field.split(".")[:2])
        try:
            expected = self.catalog.property_schema(
                consumer_kind, field.removeprefix(consumer_kind + ".")
            ).get("type")
        except KeyError:
            expected = None
        if environment_values.value_property(
            consumer_kind,
            field,
            environment_values.mapping_for(self.root, consumer_kind),
        ):
            expected = "string"
        actual_types = set(actual if isinstance(actual, list) else [actual])
        expected_types = set(expected if isinstance(expected, list) else [expected])
        if (
            expected is not None
            and (actual is None or not actual_types <= expected_types)
            or expected is None
            and actual is not None
            and "string" not in actual_types
        ):
            raise (
                FrameworkUnsupportedError
                if actual is None or expected is None
                else ModelNeedsFixError
            )(
                "Resource reference type is unproven or differs from receiving property schema",
                code="FRAMEWORK_UNSUPPORTED"
                if actual is None or expected is None
                else "MODEL_REF_TYPE_MISMATCH",
            )
