"""Resource reads and source traces over the canonical Model reader."""

from pathlib import Path

from contracts.model import RESOURCE_LOGICAL_ID_KEY, RESOURCE_TYPE_KEY
from utils.input_cache import input_scope
from utils.source_reads import FileReads

import model.core as _imports_model_core
import model.format as _imports_model_format
import model.identity as resource_identity
import model.references as _imports_model_references
import model.sources as _dependency_model_sources
from model.core import entries, properties
from model.core import resource_row_index as resource_row_index
from model.reference_nodes import parse


@input_scope
def read_model(path):
    return load_model(path).text


@input_scope
def trace_model(path, key):
    declarations = _imports_model_references.declarations
    snapshot = load_model(path)
    origin = key
    if key not in snapshot.authoritative:
        if key.startswith("observed.row.") and key.endswith((".property", ".comment")):
            origin = key.replace("observed.", "desired.", 1)
    file, line = snapshot.locations[origin]
    result = {
        "key": key,
        "value": snapshot.values[key] if origin != key else snapshot.authoritative[key],
        "file": str(file),
        "line": line,
    }
    if origin != key:
        result["derivedFrom"] = origin
    references = {
        identity: spec
        for identity, spec in declarations(snapshot.authoritative).items()
        if spec["consumerKey"] == origin
    }
    if references:
        result["references"] = references
    return result


def service_model_path(path, base):
    return _dependency_model_sources.source_scope(base.parent, path).path


def model_file_contents(path, text, *, validate=True):
    """Initial layout only; ordinary edits use format.patch and retain existing parts."""
    validate_authority = _imports_model_core.validate_authority
    parse = _imports_model_format.parse
    split = _imports_model_format.split
    values = parse(text).values
    if validate:
        validate_authority(values)
    return split(path, values)


def resource_keys(text: str, selector: str, *, scope=None) -> set[str]:
    """Select one resource's display group and service-wide context without rewriting values."""
    values = properties(text)
    resources = dict(entries(values, "desired.resource."))
    return _group_keys(values, resources, [_resource_number(resources, selector)], scope)


def _resource_number(resources, selector):
    matches = [
        identity
        for identity, resource in resources.items()
        if selector and selector in (identity, resource.get(RESOURCE_LOGICAL_ID_KEY))
    ]
    if len(matches) != 1:
        raise ValueError(
            f"resource selector must match exactly one fixed entry number or logicalId: {selector!r} ({len(matches)} matches)"
        )
    return matches[0]


def _group_keys(values, resources, matches, scope, *, validate_only=False):
    logical = resource_identity.resource_index(values)
    neighbors = {identity: set() for identity in resources}
    resolver = resource_identity.Resolver(scope.root) if scope is not None else None
    for identity, resource in resources.items():
        if "parentReference" not in resource:
            continue
        node = parse(resource["parentReference"])
        if node.logical_id not in logical:
            raise ValueError("grouped parent is absent: " + identity)
        if resolver is None:
            raise ValueError("grouped parent validation requires Model scope")
        field = resource.get("parentProperty")
        if not field:
            raise ValueError("grouped parentProperty is absent: " + identity)
        kind = logical[node.logical_id][1][RESOURCE_TYPE_KEY]
        resolver.validate_attribute(kind, node.attribute, field=field)
        resolver.validate_reference_type(kind, node.attribute, field)
        parent = logical[node.logical_id][0]
        neighbors[identity].add(parent)
        neighbors[parent].add(identity)
    if validate_only:
        return set()
    selected = set()
    pending = matches[:]
    while pending:
        identity = pending.pop()
        if identity not in selected:
            selected.add(identity)
            pending.extend(neighbors[identity] - selected)
    prefixes = ("desired.service.", "display.service.", "desired.note.") + tuple(
        prefix
        for identity in selected
        for prefix in (
            f"desired.resource.{identity}.",
            f"display.resource.{identity}.",
            f"desired.row.{identity}-",
            f"observed.row.{identity}-",
        )
    )
    return {key for key in values if key.startswith(prefixes)}


def _read_number(resources, selector):
    """Resolve a CloudFormation key only for read projections, never for edits."""
    if selector.startswith("type:"):
        kind = selector[5:]
        if kind.startswith("AWS::"):
            kind = kind[5:].replace("::", ".")
        elif kind.startswith("AWS."):
            kind = kind[4:]
        ids = [n for n, item in resources.items() if item.get(RESOURCE_TYPE_KEY) == kind]
        if len(ids) != 1:
            raise ValueError(f"expected one resource of type {kind!r}, found {len(ids)}")
        return ids[0]
    if not selector.startswith("cfn:"):
        return _resource_number(resources, selector)
    key = selector[4:]
    matches = [
        number for number, resource in resources.items()
        if key and resource.get("cfn-logicalId", "").rsplit("-", 1)[-1] == key
    ]
    if len(matches) != 1:
        raise ValueError(f"expected one CloudFormation key {key!r}, found {len(matches)}")
    return matches[0]


@input_scope
def read_resource(model_path: Path, selector: str) -> dict[str, tuple[Path, int, str]]:
    """Return selected group keys with source locations/values; expansion errors propagate."""
    return read_resources(model_path, [selector])


@input_scope
def read_resources(
    model_path: Path, selectors: list[str], *, fields: list[str] | None = None, identity_only=False
) -> dict[str, tuple[Path, int, str]]:
    """Return the union of selected resource groups with original source locations."""
    owner = _imports_model_format.owner
    loaded = load_model(model_path.absolute())
    resources = dict(entries(loaded.values, "desired.resource."))
    numbers = [_read_number(resources, selector) for selector in selectors]
    keys = _group_keys(
        loaded.values, resources, numbers, loaded.scope, validate_only=bool(fields) or identity_only
    )
    if identity_only:
        return _identity_records(loaded, numbers)
    if fields:
        return _property_records(loaded, numbers, fields)
    selected = {
        owner(key, loaded.authoritative) for key in keys if key in loaded.authoritative
    }
    return {
        key: (*loaded.locations[key], value)
        for key, value in loaded.authoritative.items()
        if owner(key, loaded.authoritative) in selected
    }


def _identity_records(loaded, numbers):
    result = {}
    for number in numbers:
        for field in ("resourceType", "logicalId", "cfn-logicalId", "resourceMode", "placementName"):
            key = f"desired.resource.{number}.{field}"
            if key in loaded.authoritative:
                result[key] = (*loaded.locations[key], loaded.authoritative[key])
    return result


def _property_records(loaded, numbers, fields):
    """Preserve source records for every matching row and its reference metadata."""
    values = loaded.authoritative
    rows = resource_row_index(values)
    prefixes = []
    for number in numbers:
        prefixes.append(f"desired.resource.{number}.")
        for field in fields:
            if field.startswith("."):
                field = values[f"desired.resource.{number}.resourceType"] + field
            names = {
                row["property"] for _, row in rows[number]
                if "property" in row and field in (row["property"], row["property"].rsplit(".", 1)[-1])
            }
            if len(names) > 1:
                raise ValueError(f"ambiguous property {field!r} on resource {number}: {sorted(names)}")
            matches = [rid for rid, row in rows[number] if row.get("property") in names]
            if not matches:
                raise ValueError(f"resource {number} has no property {field!r}")
            for rid in matches:
                prefixes.extend((f"desired.row.{rid}.", f"observed.row.{rid}."))
    selected = tuple(prefixes)
    references = tuple(
        f"desired.reference.{identity}."
        for identity, spec in entries(values, "desired.reference.")
        if spec["consumerKey"].startswith(selected)
    )
    included = selected + references
    return {
        key: (*loaded.locations[key], value)
        for key, value in values.items()
        if key.startswith(included)
    }


@input_scope
def template_users(root: Path, template: Path):
    """Resolve declared consumers without opening IaC files or scanning unrelated trees."""
    base = Path("infra/cloudformation")
    directory = base / "templates"
    if template.is_absolute():
        template = template.relative_to(root)
    _dependency_model_sources.safe(root, root / template)
    if not template.is_relative_to(directory) or ".." in template.parts or template == directory:
        raise ValueError("expected a path under repository infra/cloudformation/templates/")
    reads = FileReads()
    result = []
    for scope in _dependency_model_sources.list_models(root, reads):
        if scope.service != "cloudformation-stacks":
            continue
        target, _ = _dependency_model_sources.target_for(scope, reads)
        folder = directory / (target.get("alias") or "")
        if template.parent != folder:
            continue
        snapshot = load_model(scope.path, reads)
        for identity, stack in entries(snapshot.authoritative, "desired.stack."):
            if stack["template"] != template.name:
                continue
            parameters = stack["parameters"]
            if not parameters or Path(parameters).name != parameters or parameters == ".." or "\\" in parameters:
                raise ValueError(f"invalid parameter filename for {stack['name']}")
            file, line = snapshot.locations[f"desired.stack.{identity}.template"]
            result.append({
                "environment": scope.environment,
                "target": scope.target,
                "stack": stack["name"],
                "template": str(template),
                "parameters": str(base / "parameters" / scope.environment / scope.target / parameters),
                "file": str(file.relative_to(root)),
                "line": line,
            })
    return result


@input_scope
def find_model(model_path: Path, query: str) -> dict[str, tuple[Path, int]]:
    """Return all matching locations in authoritative source order."""
    return find_page(model_path, query)[0]


@input_scope
def find_page(model_path: Path, query: str, *, limit=None, offset=0, property_search=False):
    """Count every match but retain only the requested page of source locations."""
    if property_search and limit is None:
        limit = 5
    if offset < 0 or (offset and limit is None) or (limit is not None and limit < 1):
        raise ValueError("use a positive --limit and a nonnegative --offset with --limit")
    loaded = load_model(model_path.absolute())
    locations = {}
    total = 0
    for key, value in loaded.authoritative.items():
        if property_search:
            if not key.startswith("desired.row.") or not key.endswith(".property"):
                continue
            if query not in (value, value.rsplit(".", 1)[-1]):
                continue
        elif query not in key + "=" + value:
            continue
        if total >= offset and (limit is None or len(locations) < limit):
            locations[key] = loaded.locations[key]
        total += 1
    if property_search:
        return _matched_rows(loaded, locations), total
    return locations, total


def _matched_rows(loaded, locations):
    """Return only the paged rows, even for repeated properties on one resource."""
    result = {}
    numbers = set()
    for key in locations:
        prefix = key.removesuffix("property")
        numbers.add(_imports_model_format.owner(key, loaded.authoritative)[1])
        for field in ("property", "value"):
            row_key = prefix + field
            if row_key in loaded.authoritative:
                result[row_key] = (*loaded.locations[row_key], loaded.authoritative[row_key])
    result.update(_identity_records(loaded, sorted(numbers)))
    return result


def load_model(scope, read_context=None):
    return _dependency_model_sources.load_model(scope, read_context)


def model_parts(path, *, read_context=None):
    return _dependency_model_sources.model_parts(path, read_context=read_context)
