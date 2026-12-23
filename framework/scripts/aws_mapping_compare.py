"""Compile all Mapping properties for Compare without changing acquisition permissions."""

from dataclasses import replace
from types import MappingProxyType

import aws_mapping as _imports_aws_mapping
import model.importing.inventory as _imports_model_importing_inventory
from aws_mapping import Property, registry
from aws_mapping_catalog import project
from aws_read_access import permitted
from contracts.mapping import MAPPING_RESOURCE_TYPE_KEY
from utils.comparison_rows import select
from utils.input_cache import memoized
from utils.script_loader import module

# These five design-only keys deliberately have no Catalog entry.
MODEL_ONLY = frozenset(
    {
        "EC2.VPC.Name",
        "EC2.Subnet.Name",
        "EC2.RouteTable.Name",
        "EC2.FlowLog.Name",
        "S3.Bucket.Region",
    }
)


@memoized
def comparison(root, service):
    return compile_comparison(root, service, registry(root, service))


@memoized
def audit_comparison(root, service):
    """Standalone audit scripts use only their embedded adapters and provider schemas."""
    return compile_comparison(root, service, registry(root, service), audit=True)


def import_comparison(root, service):
    runtime_registry = _imports_aws_mapping.runtime_registry
    return compile_comparison(
        root, service, runtime_registry(root, service), importing=True
    )


def compile_comparison(root, service, mapping, importing=False, *, audit=False):
    m = module("model/adapters/aws.py", "model.adapters.aws")
    adapter = m.service_module(service) if service in m.SERVICES else None
    properties = dict(mapping.properties)
    for key, prop in properties.items():
        field = prop.field
        # Request-input projections retain their established comparison semantics.
        if prop.source != "aws" and field.getter:
            field = replace(field, classification="supported", reason="")
        if field.classification == "supported":
            getter = mapping.getters[field.getter]
            if getter.get("kind") in {"sdk", "cloudcontrol"}:
                api = (getter["service"], getter["operation"])
                if getter["kind"] == "cloudcontrol":
                    supported = importing or (
                        getter[MAPPING_RESOURCE_TYPE_KEY]
                        in getattr(adapter, "CLOUDCONTROL_RESOURCE_TYPES", ())
                        if audit
                        else permitted(*api)
                    )
                else:
                    supported = (
                        api in getattr(adapter, "APIS", ())
                        if importing or audit
                        else permitted(*api)
                    )
                if not supported:
                    field = replace(
                        field,
                        classification="sdk_unavailable",
                        reason=(
                            "Mapping API is outside the existing service read-only allowlist: "
                            if importing or audit
                            else "Unsafe or unclassified Mapping API: "
                        )
                        + ".".join(api),
                    )
                elif getter["kind"] == "sdk" and (
                    getattr(adapter, "SDK_OPERATIONS", {}).get(
                        getter[MAPPING_RESOURCE_TYPE_KEY]
                    )
                    != getter["operation"]
                ):
                    field = replace(
                        field,
                        classification="sdk_unavailable",
                        reason="Mapping has no confirmed resource selector in the existing adapter",
                    )
        properties[key] = replace(prop, field=field)
    for key in MODEL_ONLY:
        if key in getattr(adapter, "MODEL_FIELDS", {}):
            field = getattr(adapter, "MODEL_FIELDS", {})[key]
            properties[key] = Property(
                field, False, False, key.rsplit(".", 1)[-1], "model"
            )
    return mapping, MappingProxyType(properties)


def value(ctx, resource, mapping, prop, key):
    """Fetch via existing input selectors, then apply the YAML result/path/transform."""
    field = prop.field
    getter = mapping.getters.get(field.getter, {})
    if getter.get("kind") == "cloudcontrol":
        cloudcontrol_value = _imports_model_importing_inventory.cloudcontrol_value
        cache_key = (resource.model.path, resource.number, field.getter)
        response = (
            ctx.fetch(resource, field.getter)
            if cache_key in ctx.fetch_cache
            else cloudcontrol_value(ctx, resource, getter)
        )
        return response, project(prop, response)
    if getter.get("kind") == "sdk":
        api = (getter["service"], getter["operation"])
        if ctx.import_mode and (
            api not in resource.module.APIS or api not in ctx.allowed
        ):
            raise ValueError("Mapping API is outside the read-only allowlist")
        response = ctx.fetch(resource, field.getter, getter)
        payload = (
            response if getter["result"] == "$" else select(response, getter["result"])
        )
        # A collection of resources requires one confirmed selection. Property arrays
        # (for example S3 Rules[]) retain their members and their association.
        path = key.removeprefix(resource.kind + ".")
        extra = getter["result"].count("[]") + field.path.count("[]") - path.count("[]")
        if extra > 0 and isinstance(payload, list):
            m = module("model/adapters/aws.py", "model.adapters.aws")
            payload = m.one(payload, ".".join(api))
        if isinstance(payload, list):
            return response, [project(prop, item) for item in payload]
        return response, project(prop, payload)
    response = ctx.fetch(resource, field.getter)
    if (
        key == "CodePipeline.Pipeline.Stages[].Actions[].Namespace"
        and "stages" in response
    ):
        # Validate the source structure before treating an omitted leaf as optional.
        stages = response.get("stages")
        if not isinstance(stages, list) or not stages:
            raise ValueError("GetPipeline stages must be a nonempty array")
        for stage in stages:
            actions = stage.get("actions") if isinstance(stage, dict) else None
            if not isinstance(actions, list) or not actions:
                raise ValueError("GetPipeline actions must be a nonempty array")
            for action in actions:
                if not isinstance(action, dict) or (
                    "namespace" in action and not isinstance(action["namespace"], str)
                ):
                    raise ValueError(
                        "GetPipeline namespace must be a string when present"
                    )
    return response, project(prop, response)
