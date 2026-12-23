"""Read-only evidence for selected Model fields, producer identities and shared stacks."""

import re
from pathlib import Path

from utils.cloudformation.format import decode_file
from utils.cloudformation.inputs import Blocked, load_template_inputs
from utils.source_reads import FileReads

from model.core import entries, literal
from model.files import read_resources, template_users
from model.identity import Resolver
from model.reference_nodes import nodes
from model.sources import Scope, load_model, safe, scope_for, target_for


def reference_targets(path, records):
    """Keep resolution in the consumer scope and emit identities, never producer values."""
    scope = scope_for(path)
    resolver = Resolver(scope.root)
    targets = {}
    for key, (_, _, raw) in records.items():
        if not key.startswith("desired.row.") or not key.endswith((".value", ".document")):
            continue
        for node in nodes(literal(raw)):
            if node.logical_id in targets:
                continue
            snapshot, number, resource = resolver.resolve_logical(node.logical_id, scope)
            targets[node.logical_id] = {
                "service": snapshot.scope.service,
                "model": str(snapshot.scope.path.relative_to(scope.root)),
                "number": number,
                "type": resource["resourceType"],
                "cfn": resource.get("cfn-logicalId"),
            }
    return targets


def _template(scope, stack):
    stacks = Scope(scope.root, scope.environment, scope.target, "cloudformation-stacks")
    snapshot = load_model(stacks.path)
    names = [item["template"] for _, item in entries(snapshot.authoritative, "desired.stack.")
             if item["name"] == stack]
    if len(names) != 1 or Path(names[0]).name != names[0]:
        raise ValueError("expected a single declared template for " + stack)
    target, _ = target_for(stacks, FileReads())
    return Path("infra/cloudformation/templates") / (target.get("alias") or "") / names[0]


def _leaf(properties, path, locations):
    """Follow the declared property hierarchy, refusing ambiguous array positions."""
    value = properties
    for token in path.split("."):
        name = token.removesuffix("[]")
        if not isinstance(value, dict) or name not in value:
            raise ValueError("unresolved template field " + path)
        line = locations[id(value)][name]
        value = value[name]
        if name != token:
            if not isinstance(value, list) or len(value) != 1:
                raise ValueError("array requires explicit item mapping: " + path)
            value = value[0]
    return value, line


def _protected(name):
    return re.search(r"password|credential|accesskey|secretstring|secretbinary|privatekey|token|authorization|username", name, re.I)


def _evidence(document, parameters, properties, path, locations):
    if _protected(path):
        raise ValueError("protected property")
    value, line = _leaf(properties, path, locations)
    item = {"line": line}
    if isinstance(value, dict) and set(value) == {"Ref"}:
        name = value["Ref"]
        definition = document.get("Parameters", {}).get(name)
        if not isinstance(definition, dict) or definition.get("NoEcho") or _protected(name) or name not in parameters:
            raise ValueError("protected or unresolved parameter for " + path)
        item["parameter"] = name
        value = parameters[name]
    if not isinstance(value, (str, bool, int, float)) or "{{resolve:" in str(value):
        raise ValueError("requires scoped manual comparison: " + path)
    return dict(item, value=value)


def _environment(scope, key, fields, cache):
    records = read_resources(scope.path, ["cfn:" + key], fields=fields)
    identity = {k.split(".")[-1]: v[2] for k, v in records.items() if k.startswith("desired.resource.")}
    stack = identity["cfn-logicalId"].rsplit("-", 1)[0]
    template = _template(scope, stack)
    root = scope.root
    if template not in cache:
        users = template_users(root, template)
        locations = {}
        document, errors = decode_file(root / template, locations=locations)
        if errors or not isinstance(document, dict) or document.get("Transform"):
            raise ValueError("unresolved template " + str(template))
        cache[template] = users, document, locations
    users, document, locations = cache[template]
    selected = [user for user in users if (user["environment"], user["target"], user["stack"])
                == (scope.environment, scope.target, stack)]
    if len(selected) != 1:
        raise ValueError("ambiguous stack mapping for " + stack)
    parameters = root / selected[0]["parameters"]
    safe(root, parameters)
    resource = document["Resources"][key]
    if not isinstance(resource, dict):
        raise ValueError("invalid template resource")
    kind = identity["resourceType"]
    if "Condition" in resource or resource["Type"] != "AWS::" + kind.replace(".", "::"):
        raise ValueError("conditional or mismatched resource " + key)
    try:
        _, inputs = load_template_inputs(root / template, parameters, document=document)
    except Blocked as error:
        raise ValueError("unresolved stack inputs for " + stack) from error
    evidence = {}
    for name, (_, _, field) in records.items():
        if not name.startswith("desired.row.") or not name.endswith(".property"):
            continue
        if field in evidence or not field.startswith(kind + "."):
            raise ValueError("ambiguous Model field " + field)
        path, line, raw = records[name.removesuffix(".property") + ".value"]
        evidence[field] = {
            "model": {"file": str(path.relative_to(root)), "line": line, "value": literal(raw)},
            "iac": _evidence(document, inputs, resource["Properties"], field[len(kind)+1:], locations),
        }
    return {"template": str(template), "parameters": selected[0]["parameters"],
            "logicalId": identity["logicalId"], "fields": evidence}


def compare(path, selectors, fields, environment):
    """Return authored Model and local IaC evidence, without asserting equivalence."""
    scope = scope_for(path)
    if len(selectors) != 1 or not selectors[0].startswith("cfn:") or not fields:
        raise ValueError("--compare requires one cfn: key and --property")
    if environment in ("", ".", "..", scope.environment) or Path(environment).name != environment:
        raise ValueError("expected a distinct environment name")
    other = Scope(scope.root, environment, scope.target, scope.service)
    cache = {}
    result = {s.environment: _environment(s, selectors[0][4:], fields, cache) for s in (scope, other)}
    if result[scope.environment]["fields"].keys() != result[environment]["fields"].keys():
        raise ValueError("different Model field paths across environments")
    return {"environments": result, "consumers": {
        str(template): [u["environment"] + "/" + u["target"] + "/" + u["stack"] for u in users]
        for template, (users, _, _) in cache.items()
    }}
