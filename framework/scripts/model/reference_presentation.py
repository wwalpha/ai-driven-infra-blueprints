"""Position-bound Resource links for display only; never an execution projection."""

import html
import json
import re
from dataclasses import dataclass
from functools import partial

import json_intrinsics
from contracts.model import RESOURCE_LOGICAL_ID_KEY, RESOURCE_TYPE_KEY
from contracts.repository import DESIGNS_DIRECTORY
from design import reference_labels
from services.reference_engine import REFERENCES
from services.registry import REGISTRY

import model.files as files
import model.identity as identity
import model.projection as projection
import model.references as references
import model.render as render
import model.sources as sources
from model.core import LINK, literal
from model.reference_nodes import (
    context_at,
    nodes,
    project,
    receiving_property,
    reference_document,
    resolve,
)

POLICY_FORMATS = REGISTRY.design_tables.get("POLICY_FORMATS", {})


@dataclass(frozen=True)
class Position:
    row_id: str
    source_field: str
    pointer: str


@dataclass(frozen=True)
class Reference:
    position: Position
    value: object
    link: str | None


def input_strings(value):
    """Include decoded JSON strings so authored escapes cannot impersonate markers."""
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from input_strings(child)
    elif isinstance(value, list):
        for child in value:
            yield from input_strings(child)
    elif isinstance(value, str):
        yield value
        raw = literal(value)
        if raw.lstrip().startswith(("{", "[")):
            try:
                decoded = json.loads(raw)
            except ValueError:
                return
            yield from input_strings(decoded)


class Presentation:
    """Carry typed positions through existing, lossless service display transforms."""

    def __init__(self, values, path, root, *, reference_values=None):
        self.values, self.root = values, root
        self.scope = sources.scope_for(
            (root / "model" / path.relative_to(root / DESIGNS_DIRECTORY)).with_suffix(
                ".properties"
            )
        )
        self.resolver = projection.reference_resolver(
            values if reference_values is None else reference_values, self.scope, root
        )
        self.references = {}
        for rows in files.resource_row_index(values).values():
            for rid, row in rows:
                prop = row["property"]
                rules = REGISTRY.presentation(
                    ".".join(prop.split(".")[:2])
                ).document_reference_rules
                for field in ("value", "document"):
                    if field not in row:
                        continue
                    raw, structured = references._json(
                        f"desired.row.{rid}.{field}", row[field]
                    )
                    if not structured:
                        continue
                    resolutions, diagnostics = projection.document_references(
                        raw,
                        resolver=self.resolver,
                        scope=self.scope,
                        property_name=prop,
                        model_key=f"desired.row.{rid}.{field}",
                        context=projection.reference_context_for(
                            values, rid, row, raw, "", root
                        ),
                    )
                    row_nodes = list(nodes(raw, errors=[]))
                    if rules is not None:
                        rules.validate(prop, field, raw, row_nodes, diagnostics)
                    for node in row_nodes:
                        result = resolutions.get(node)
                        position = Position(rid, field, node.pointer)
                        self.references[position] = Reference(
                            position,
                            projection._display_document_value(
                                resolutions, self.resolver, self.scope, root, node
                            ),
                            self.link(
                                node,
                                position=position,
                                field=receiving_property(prop, node.pointer),
                                property_name=prop,
                                context=context_at(
                                    raw,
                                    prop,
                                    node.pointer,
                                    projection.reference_context_for(
                                        values, rid, row, raw, "", root
                                    ),
                                ),
                                result=result,
                            ),
                        )
                    if rules is not None:
                        rules.require_links(
                            prop,
                            field,
                            row_nodes,
                            [
                                self.references[Position(rid, field, node.pointer)].link
                                for node in row_nodes
                            ],
                            diagnostics,
                        )

        inputs = tuple(input_strings(values)) + tuple(
            ref.link for ref in self.references.values() if ref.link
        )
        prefix = "blueprint-reference-"
        while any(prefix in text for text in inputs):
            prefix += "x"
        self._marker_prefix = prefix
        self.markers = {}
        self.marker_links = {}
        self._markers_by_token = {}
        for index, (pos, ref) in enumerate(self.references.items()):
            if not ref.link:
                continue
            token = f"{prefix}{index}-"
            marker = ref.link[:1] + token + ref.link[1:]
            variants = (marker, html.escape(marker, quote=False))
            self.markers[pos] = marker
            self._markers_by_token[token] = variants
            for variant in variants:
                self.marker_links[variant] = ref.link
        self.tokens = tuple(self._markers_by_token)
        self._token_pattern = (
            re.compile(re.escape(prefix) + r"[0-9]+-") if self.tokens else None
        )

    def link(self, node, *, position, result=None, **contract):
        try:
            snapshot, number, resource, _ = resolve(
                node, self.scope, self.resolver, **contract
            )
            terminal = next(
                (
                    part
                    for part in reversed(node.pointer.split("/"))
                    if not part.isdigit()
                ),
                "",
            )
            policy_document = (
                position.source_field == "document"
                and POLICY_FORMATS.get(contract.get("property_name"))
                in {"statement", "wrapped-statement"}
            )
            policy_resource = policy_document and terminal in {
                "Resource",
                "NotResource",
            }
            if (
                snapshot.scope == self.scope
                and number == position.row_id.rpartition("-")[0]
                and not policy_resource
            ):
                return None
            name, _, _ = render.resource_presentation(
                snapshot.authoritative,
                number,
                resource,
                self.root,
                scope=snapshot.scope,
                projection=True,
            )
            displayed = projection._display_document_value(
                {node: result}, self.resolver, self.scope, self.root, node
            )
            kind = resource[RESOURCE_TYPE_KEY]
            attribute = REFERENCES.formal_attribute(kind, node.attribute)
            field = REFERENCES.return_property(kind, attribute, attribute)
            identifiers = projection.identifier_outputs(self.root).get(kind, ())
            shape = REFERENCES.arn_shape(kind)
            components = shape[0] if shape else ()
            components = (components,) if isinstance(components, str) else components
            identifier_arn = (
                shape is not None
                and attribute == REFERENCES.formal_attribute(kind, "Arn")
                and any(kind + "." + part in identifiers for part in components)
                and not (
                    policy_document
                    and result is not None
                    and result.status == "resolved"
                    and name not in {None, kind, resource[RESOURCE_LOGICAL_ID_KEY]}
                )
            )
            if (kind + "." + field in identifiers or identifier_arn) and isinstance(
                displayed, str
            ):
                name = displayed
            name = reference_labels.select(
                self.values,
                position,
                node,
                self.scope,
                self.resolver,
                resource,
                attribute,
                name,
                displayed,
            )
            prop = contract.get("property_name")
            rules = (
                REGISTRY.presentation(
                    ".".join(prop.split(".")[:2])
                ).document_reference_rules
                if prop
                else None
            )
            if rules is not None:
                name = rules.label(
                    contract.get("property_name"),
                    position.source_field,
                    name,
                    displayed,
                    snapshot,
                    number,
                )
            if (
                not name
                or literal(name).lower()
                in {"unset", "unresolved", "tbd", "todo", "未確定"}
                or literal(name).startswith("arn:")
                and (result is None or result.status != "resolved")
            ):
                return None
            identity.display_anchor(resource)
            link = identity.address(
                snapshot.scope, resource, consumer_scope=self.scope, label=literal(name)
            )
            identity.select_anchor(
                identity.anchor_index(snapshot.authoritative), resource["anchor"], node
            )
            return link
        except (ValueError, KeyError):
            return None

    def node_value(self, row_id, field, node):
        position = Position(row_id, field, node.pointer)
        reference = self.references.get(position)
        return self.markers.get(
            position,
            reference.value if reference is not None else reference_document(node),
        )

    def document(self, row_id, field, baseline):
        selected = [
            ref
            for pos, ref in self.references.items()
            if (pos.row_id, pos.source_field) == (row_id, field) and ref.link
        ]
        if not selected:
            return baseline
        key = f"desired.row.{row_id}.{field}"
        raw, _ = references._json(key, self.values[key])
        prop = self.values[f"desired.row.{row_id}.property"]
        projected = projection.execution_document(
            raw, self.root, property_name=prop, scope=self.scope
        )
        marked = project(projected, partial(self.node_value, row_id, field))
        marked = reference_labels.document(
            self.values,
            row_id,
            field,
            raw,
            marked,
            selected,
            self.markers,
            self.scope,
            self.resolver,
        )
        if any(
            (pos.row_id, pos.source_field) == (row_id, field)
            and "/Fn::" in pos.pointer
            and ref.link
            for pos, ref in self.references.items()
        ):
            return marked
        # Display links are not policy/runtime values and must not enter those validators.
        return json_intrinsics.project_document(
            marked, property_name=prop, model_path=self.scope.path
        )

    def rows(self, rows):
        result = []
        for rid, prop, value, comment in rows:
            if any(
                pos.row_id == rid and pos.source_field == "value" and ref.link
                for pos, ref in self.references.items()
            ):
                marked = self.document(rid, "value", None)
                text = (
                    marked
                    if isinstance(marked, str)
                    else json.dumps(marked, ensure_ascii=False)
                )
                value = text if LINK.fullmatch(text) else "`" + text + "`"
            result.append([rid, prop, value, comment])
        return result

    def cell(self, original, marked):
        if original == marked and (
            self._token_pattern is None or self._marker_prefix not in marked
        ):
            return original
        original_parts = re.split(r"(<!--.*?-->)", original)
        marked_parts = re.split(r"(<!--.*?-->)", marked)
        if len(original_parts) != len(marked_parts):
            raise ValueError("reference presentation changed comment structure")
        return "".join(
            self.unmark(displayed)
            if source.startswith("<!--")
            else self.fragment(displayed)
            if self._marker_prefix in displayed
            and (source == displayed or next(self._marker_matches(displayed), None))
            else source
            for source, displayed in zip(original_parts, marked_parts, strict=True)
        )

    def unmark(self, value):
        if self._token_pattern is None or self._marker_prefix not in value:
            return value
        return self._token_pattern.sub(
            lambda match: "" if match[0] in self._markers_by_token else match[0],
            value,
        )

    def _marker_matches(self, text):
        if self._token_pattern is None or self._marker_prefix not in text:
            return
        for token in self._token_pattern.finditer(text):
            start = token.start() - 1
            if start < 0:
                continue
            for marker in self._markers_by_token.get(token[0], ()):
                if text.startswith(marker, start):
                    yield start, marker
                    break

    def fragment(self, value):
        if self._token_pattern is None or self._marker_prefix not in value:
            return value
        result = []
        for span in re.split(r"(`[^`]*`|<code>.*?</code>)", value):
            matches = list(self._marker_matches(span))
            if not matches:
                result.append(span)
                continue
            opening, closing = (
                ("`", "`")
                if span.startswith("`") and span.endswith("`")
                else ("<code>", "</code>")
                if span.startswith("<code>") and span.endswith("</code>")
                else ("", "")
            )
            offset = len(opening)
            for start, marker in matches:
                if start > offset:
                    result.append(opening + span[offset:start] + closing)
                result.append(self.marker_links[marker])
                offset = start + len(marker)
            tail = span[offset : len(span) - len(closing)]
            if tail:
                result.append(opening + tail + closing)
        return "".join(result)

    def lines(self, baseline, marked):
        if len(baseline) != len(marked):
            raise ValueError("reference presentation changed display structure")
        result = []
        for original, displayed in zip(baseline, marked, strict=True):
            if not original.startswith("|"):
                result.append(original)
                continue
            cells = displayed.split("|")
            original_cells = original.split("|")
            if len(cells) != len(original_cells):
                raise ValueError("reference presentation changed table structure")
            result.append(
                "|".join(
                    self.cell(source, cell)
                    for source, cell in zip(original_cells, cells, strict=True)
                )
            )
        return result
