"""Runtime source embedded into each generated file; requires only Python stdlib."""

import argparse
import copy
import io
import json
import re
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache as _runtime_lru_cache
from functools import partial as _bind_framework_callback
from functools import partialmethod
from itertools import groupby
from pathlib import Path
from types import ModuleType, SimpleNamespace

from contracts.model import (
    MODEL_REF_KEY,
    REFERENCE_LOGICAL_ID_KEY,
    RESOURCE_LOGICAL_ID_KEY,
)
from contracts.target import AWS_REGION_KEY

compile = _runtime_lru_cache(maxsize=128)(compile)


def _callback_engine_load_model(m, snapshot, /, path):
    address = path.relative_to(m.ROOT / "model").with_suffix("").as_posix()
    if address not in snapshot["models"]:
        raise m.Unresolved("producer Design is absent from audit snapshot: " + address)
    values = snapshot["models"][address]
    return SimpleNamespace(
        values=values,
        locations={key: (Path("embedded") / path.name, 0) for key in values},
    )


def _callback_engine_resolve_json(self, m, original_resolve, /, value, norm="typed"):
    if m.is_reference(value):
        raise m.Unresolved(
            "Design reference unresolved: missing generated row resolution"
        )
    if isinstance(value, dict) and "Fn::GetAtt" in value:
        item = value["Fn::GetAtt"]
        attribute = (
            item[1]
            if isinstance(item, list) and len(item) == 2
            else item.partition(".")[2]
            if isinstance(item, str)
            else None
        )
        if len(value) != 1 or attribute != "Arn":
            raise m.Unresolved(
                "unsupported GetAtt attribute; only Arn has a confirmed identity mapping"
            )
    return original_resolve(self, value, norm)


def contains_reference(value):
    if isinstance(value, dict):
        return MODEL_REF_KEY in value or any(
            contains_reference(v) for v in value.values()
        )
    if isinstance(value, list):
        return any(contains_reference(v) for v in value)
    if isinstance(value, str) and value.strip("`").lstrip().startswith(("{", "[")):
        try:
            return contains_reference(json.loads(value.strip("`")))
        except ValueError:
            return False
    return False


def row_resolution(snapshot, resource, row):
    address = (
        resource.model.path.relative_to(resource.ctx.root / "model")
        .with_suffix("")
        .as_posix()
    )
    return snapshot["referenceRows"].get(address, {}).get(row.get("auditRowId"))


def resolution_error(resolved):
    if resolved["status"] != "resolved":
        producer = resolved.get("producer")
        detail = (
            (producer["logicalId"] + "." + producer["attribute"] + ": ")
            if producer
            else ""
        )
        return detail + (resolved["reason"] or resolved["status"])
    if contains_reference(resolved["value"]):
        return "generated value still contains a Design reference"
    return None


def _callback_engine_resource_init(self, original_init, /, *args):
    original_init(self, *args)
    self.rows = [(rid, {**row, "auditRowId": rid}) for rid, row in self.rows]


def validate_design_value(m, snapshot, row, value):
    schema = snapshot["schemas"].get(row["property"])
    if schema:
        values = m.normalize_literals(row["property"], value, m.value_shape(row)).values
        for element in values:
            errors = m.native_type_errors(schema, element)
            if errors:
                raise m.Unresolved("candidate Property " + errors[0])
            if isinstance(element, list) and "items" in schema:
                for index, item in enumerate(element):
                    errors = m.native_type_errors(schema["items"], item)
                    if errors:
                        raise m.Unresolved(
                            f"candidate Property item {index} " + errors[0]
                        )
                    if (
                        "enum" in schema["items"]
                        and item not in schema["items"]["enum"]
                    ):
                        raise m.Unresolved(
                            f"candidate Property item {index} has invalid value"
                        )
            if isinstance(element, (int, float)) and not isinstance(element, bool):
                if "minimum" in schema and element < schema["minimum"]:
                    raise m.Unresolved("candidate Property below minimum")
                if "maximum" in schema and element > schema["maximum"]:
                    raise m.Unresolved("candidate Property above maximum")


def _callback_engine_parse(self, snapshot, m, original_parse, /, row, norm="typed"):
    resolved = row_resolution(snapshot, self, row)
    if resolved is not None:
        reason = resolution_error(resolved)
        if reason:
            raise m.Unresolved("Design reference unresolved: " + reason)
        value = resolved["value"]
        materialized = dict(row)
        validate_design_value(m, snapshot, row, value)
        if "document" in row:
            materialized["document"] = json.dumps(value, ensure_ascii=False)
        else:
            raw = (
                value
                if isinstance(value, str)
                else json.dumps(value, ensure_ascii=False)
            )
            materialized["value"] = "`" + raw + "`"
    elif contains_reference(row.get("document", row["value"])):
        raise m.Unresolved(
            "Design reference unresolved: missing generated row resolution"
        )
    else:
        materialized = row
    parsed = original_parse(self, materialized, norm)
    validate_design_value(m, snapshot, row, parsed)
    return parsed


def _callback_engine_reference(self, m, snapshot, /, value):
    node = m.parse_model_reference(value)
    address = self.model.path.relative_to(m.ROOT / "model").parts[:2]
    matches = [
        resource
        for name in snapshot["models"]
        if Path(name).parts[:2] == address
        for resource in self.ctx.model(
            m.ROOT / "model" / (name + ".properties")
        ).resources
        if resource.spec[RESOURCE_LOGICAL_ID_KEY] == node.logical_id
    ]
    if len(matches) != 1:
        raise m.Unresolved("Design reference has no unique producer in audit snapshot")
    return matches[0]


def engine(snapshot):
    """Bind copied comparison code to immutable, embedded Model/Mapping inputs."""
    m = ModuleType("audit_comparison")
    sys.modules[m.__name__] = m
    exec(compile(snapshot["engine"], "<existing-comparator>", "exec"), m.__dict__)
    m._imports_iac_values = m
    m._imports_model_importing_inventory = m
    m.comparator = lambda: m
    provider_inventory = SimpleNamespace(
        schema=snapshot["cloudControlSchemas"].__getitem__
    )
    m.inventory_for = lambda ctx: provider_inventory
    m.SERVICES = tuple(snapshot["adapters"])
    adapters = {}
    for name, source in snapshot["adapters"].items():
        adapter = ModuleType("audit_" + name.replace("-", "_"))
        adapter.__dict__["_audit_comparison"] = m
        exec(compile(source, "<adapter:" + name + ">", "exec"), adapter.__dict__)
        adapters[name] = adapter
    m.service_module = adapters.__getitem__
    m.model_paths = lambda root, environment, directory: [
        root / "model" / (name + ".properties")
        for name in snapshot["models"]
        if name.rsplit("/", 1)[0] == environment + "/" + directory
    ]

    load_model = _bind_framework_callback(_callback_engine_load_model, m, snapshot)

    original_resolve = m.Resource.resolve_json
    m.Resource.resolve_json = partialmethod(
        _callback_engine_resolve_json, m, original_resolve
    )
    m.Resource.__init__ = partialmethod(
        _callback_engine_resource_init, m.Resource.__init__
    )
    m.Resource.reference = partialmethod(_callback_engine_reference, m, snapshot)
    m.Resource.parse = partialmethod(
        _callback_engine_parse, snapshot, m, m.Resource.parse
    )
    m.load_model = load_model
    m.DesignSchemaCatalog = lambda root: SimpleNamespace(
        property_schema=lambda kind, path: snapshot["schemas"][kind + "." + path]
    )
    m.catalog_outputs = lambda root, kind: snapshot["outputs"].get(kind, [])
    mappings = {}
    for name, data in snapshot["mappings"].items():
        props = {
            key: SimpleNamespace(**{**prop, "field": m.Field(**prop["field"])})
            for key, prop in data["properties"].items()
        }
        mapping = SimpleNamespace(
            getters=data["getters"],
            identities={
                key: SimpleNamespace(**value)
                for key, value in data["identities"].items()
            },
        )
        mappings[name] = (mapping, props)
    m.Context.comparison = lambda self, service: mappings[service]
    projection = ModuleType("audit_projection")
    projection.module = lambda *args: m
    exec(
        compile(snapshot["projection"], "<existing-mapping-projection>", "exec"),
        projection.__dict__,
    )
    mapped = ModuleType("aws_mapping_compare")
    mapped._imports_model_importing_inventory = m
    mapped.select, mapped.module, mapped.project = (
        m.select,
        projection.module,
        projection.project,
    )
    exec(
        compile(snapshot["mapped"], "<existing-mapping-value>", "exec"), mapped.__dict__
    )
    sys.modules[mapped.__name__] = mapped
    m._imports_aws_mapping_compare = mapped
    return m


def reference_result(m, snapshot, resource, item):
    prop = item["propertiesKey"]
    if (
        prop in {"SQS.QueuePolicy.Id", "LakeFormation.Resource.Id"}
        and item["status"] == "sdk_unavailable"
    ):
        return item
    rows = resource.rows_for(prop)
    if (
        resource.kind == "CodePipeline.Pipeline"
        and ".Stages[]." in item["propertiesKey"]
    ):
        paths = snapshot.get("pipelineIndexedRows", {}).get(resource.number, {})
        missing = [rid for rid, _ in rows if rid not in paths]
        if missing:
            return {
                **item,
                "status": item["status"]
                if item["status"] in {"resource_missing", "acquisition_failed"}
                else "design_unresolved",
                "designValue": None,
                "reason": "array membership unresolved for row IDs "
                + ", ".join(missing)
                + ": Stage Name, Action Name and ActionTypeId.Category must identify membership",
            }
    resolutions = [row_resolution(snapshot, resource, row) for _, row in rows]
    kms_arn = (
        snapshot["mappings"][resource.model.service]["properties"]
        .get(prop, {})
        .get("field", {})
        .get("norm")
        == "kms_arn"
    )
    if (
        not kms_arn
        and not any(resolutions)
        and not any(
            contains_reference(row.get("document", row["value"])) for _, row in rows
        )
    ):
        return item
    reasons = list(
        dict.fromkeys(
            resolution_error(resolved)
            if resolved
            else "missing generated row resolution"
            for (_, row), resolved in zip(rows, resolutions, strict=True)
            if resolved
            and resolution_error(resolved)
            or resolved is None
            and contains_reference(row.get("document", row["value"]))
        )
    )
    if reasons:
        reason = "Design reference unresolved: " + "; ".join(reasons)
        if item.get("reason") and reason not in item["reason"]:
            reason += "; " + item["reason"]
        return {
            **item,
            "status": item["status"]
            if item["status"] in {"resource_missing", "acquisition_failed"}
            or item["status"] == "pending_identifier"
            and all(r and r["status"] == "pending_deploy" for r in resolutions)
            else "design_unresolved",
            "designValue": None,
            "reason": reason,
        }
    if (
        item["propertiesKey"] == "SecretsManager.RotationSchedule.SecretId"
        and item["status"] in {"match", "difference"}
        and len(resolutions) == 1
        and resolutions[0]
        and resolutions[0].get("producer", {}).get("secretName")
    ):
        try:
            actual = resource.ctx.fetch(resource, "rotation").get("ARN")
            if not isinstance(actual, str) or not actual:
                raise ValueError("Secret ARN missing from response")
            expected = resolutions[0]["value"]
            return {
                **item,
                "awsValue": actual,
                "status": "match" if expected == actual else "difference",
            }
        except (
            m.AcquisitionError,
            m.Unresolved,
            ValueError,
            TypeError,
            AttributeError,
        ):
            return {
                **item,
                "status": "acquisition_failed",
                "reason": "Secret identity unavailable",
            }
    if item["status"] in {"match", "difference"} or (
        kms_arn
        and item["status"] == "design_unresolved"
        and item["designValue"] is None
    ):
        return item
    # Display available design evidence without another AWS call.
    expected = {}
    try:
        for (rid, row), resolved in zip(rows, resolutions, strict=True):
            value = (
                resolved["value"]
                if resolved
                else m.typed_value(row, row["value"], snapshot["schemas"].get(prop, {}))
            )
            validate_design_value(m, snapshot, row, value)
            if kms_arn:
                value = m.normalize(None, value, "kms_arn")
            (m.project if m.value_shape(row) == "projection" else m.put_row)(
                expected,
                snapshot.get("pipelineIndexedRows", {})
                .get(resource.number, {})
                .get(rid, prop),
                value,
            )
        value = m.select(m.canonical(expected), prop)
    except (m.Unresolved, ValueError, TypeError, KeyError) as error:
        return {
            **item,
            "status": item["status"]
            if item["status"] in {"resource_missing", "acquisition_failed"}
            else "design_unresolved",
            "designValue": None,
            "reason": "Design reference projection failed: "
            + str(error)
            + "; "
            + item.get("reason", ""),
        }
    return {
        **item,
        "designValue": "[REDACTED]"
        if resource.module.sensitive(prop)
        else m.redacted(value),
    }


SENSITIVE = re.compile(
    r"password|secret|token|credential|privatekey|accesskey|authorization", re.I
)


def masked(value, key=""):
    if SENSITIVE.search(key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {k: masked(v, k) for k, v in value.items()}
    if isinstance(value, list):
        # Tag/variable maps store sensitive names in Key/Name, outside the Value key.
        return [
            (
                "[REDACTED]"
                if isinstance(v, dict)
                and SENSITIVE.search(str(v.get("Key", v.get("Name", ""))))
                else masked(v)
            )
            for v in value
        ]
    if isinstance(value, str):
        if "{{resolve:" in value:
            return "[REDACTED]"
        raw = value.strip("`")
        if raw.startswith(("{", "[")):
            try:
                parsed = json.loads(raw)
                safe = masked(parsed)
                if safe != parsed:
                    return json.dumps(safe, ensure_ascii=False, sort_keys=True)
            except ValueError:
                pass
    return value


def different_paths(left, right, path="$"):
    if type(left) is not type(right):
        return [path]
    if isinstance(left, dict):
        return [
            p
            for key in sorted(left.keys() | right.keys())
            for p in (
                [path + "." + key]
                if key not in left or key not in right
                else different_paths(left[key], right[key], path + "." + key)
            )
        ]
    if isinstance(left, list):
        return [
            p
            for index in range(max(len(left), len(right)))
            for p in (
                [f"{path}[{index}]"]
                if index >= len(left) or index >= len(right)
                else different_paths(left[index], right[index], f"{path}[{index}]")
            )
        ]
    return [] if left == right else [path]


def attributes(result):
    """Existing acquisition diagnostics group failures; audit rows remain independent."""
    for item in result:
        if item.get("affectedKeys"):
            for prop in item["affectedKeys"]:
                yield {
                    **item,
                    "propertiesKey": prop,
                    "designValue": item.get("designValues", {}).get(prop),
                }
        else:
            yield item


def observed_identifier(raw, literal, confirmed_display_name, confirmed):
    if not isinstance(raw, str) or not confirmed_display_name(raw):
        return None
    value = literal(raw).strip()
    if value.startswith(("[", "{")):
        return None
    try:
        return value if confirmed(value) else None
    except ValueError:
        return None


def identifier_result(m, ctx, resource, item):
    if item["propertiesKey"] not in m.catalog_outputs(m.ROOT, resource.kind):
        return item
    rows = resource.rows_for(item["propertiesKey"])
    if len(rows) != 1:
        return {
            **item,
            "status": "design_unresolved"
            if item["status"] == "identifier"
            else item["status"],
            "designValue": None,
            "reason": "observed identifier is ambiguous"
            if item["status"] == "identifier"
            else item.get("reason", item["status"]),
        }
    rid, row = rows[0]
    raw = resource.model.values.get("observed.row." + rid + ".value")
    if not isinstance(raw, str) or not raw.strip():
        return {
            **item,
            "status": "design_unresolved"
            if item["status"] == "identifier"
            else item["status"],
            "designValue": None,
            "reason": "observed identifier is missing"
            if item["status"] == "identifier"
            else item.get("reason", item["status"]),
        }
    value = observed_identifier(raw, m.literal, m.confirmed_display_name, m.confirmed)
    if value is None:
        if (
            item["status"] == "identifier"
            and m.literal(raw).strip() == "PENDING_DEPLOY"
            and isinstance(item.get("awsValue"), str)
            and item["awsValue"].strip()
        ):
            return {
                **item,
                "status": "pending_identifier",
                "designValue": None,
                "reason": "observed identifier is PENDING_DEPLOY",
            }
        return {
            **item,
            "status": "design_unresolved"
            if item["status"] == "identifier"
            else item["status"],
            "designValue": None,
            "reason": "observed identifier is unresolved or invalid"
            if item["status"] == "identifier"
            else item.get("reason", item["status"]),
        }
    if item["status"] != "identifier":
        return {
            **item,
            "designValue": "[REDACTED]"
            if resource.module.sensitive(item["propertiesKey"])
            else m.redacted(value),
        }
    field = ctx.comparison(resource.model.service)[1][item["propertiesKey"]].field
    try:
        observed_row = {**row, "value": raw}
        observed_row.pop("document", None)
        observed_row.pop("auditRowId", None)
        expected = m.normalize(
            ctx, resource.parse(observed_row, field.norm), field.norm
        )
        actual = m.normalize(ctx, item["awsValue"], field.norm)
        if (
            isinstance(expected, (list, dict))
            or isinstance(actual, (list, dict))
            or actual is None
        ):
            raise ValueError("identifier is not scalar")
        matches = m.stable(expected) == m.stable(actual)
        return {
            **item,
            "status": "match" if matches else "difference",
            "designValue": "[REDACTED]"
            if resource.module.sensitive(item["propertiesKey"])
            else m.redacted(expected),
            "awsValue": "[REDACTED]"
            if resource.module.sensitive(item["propertiesKey"])
            else m.redacted(actual),
            "reason": "" if matches else "value differs",
        }
    except (m.AcquisitionError, m.Unresolved, ValueError, TypeError, KeyError):
        return {
            **item,
            "status": "design_unresolved",
            "designValue": None,
            "reason": "identifier comparison could not be resolved",
        }


def classify_exclusion(m, snapshot, resource, item, *, resource_confirmed=False):
    prop = item["propertiesKey"]
    if item["status"] == "sdk_unavailable" and (
        prop == "SQS.QueuePolicy.Id"
        or prop == "LakeFormation.Resource.Id"
        and resource_confirmed
    ):
        return {**item, "status": "excluded"}
    reason = snapshot.get("exclusions", {}).get(prop)
    if prop == "LakeFormation.Resource.UseServiceLinkedRole":
        reason = (
            "RegisterResource input cannot be recovered from DescribeResource"
            if resource_confirmed
            else None
        )
    if item["status"] not in {"sdk_unavailable", "local_metadata"} or not reason:
        return item
    try:
        values = [resource.parse(row) for _, row in resource.rows_for(prop)]
    except (m.Unresolved, ValueError, TypeError, KeyError) as error:
        return {
            **item,
            "status": "design_unresolved",
            "reason": "invalid sensitive design value"
            if resource.module.sensitive(prop)
            else str(error),
        }
    return {
        **item,
        "status": "excluded",
        "reason": reason,
        "designValue": "[REDACTED]"
        if resource.module.sensitive(prop)
        else m.redacted(values[0] if len(values) == 1 else values),
    }


def glue_compute_compatibility(m, ctx, resource, item):
    if (
        item["propertiesKey"]
        != "Glue.Connection.ConnectionInput.ValidateForComputeEnvironments"
        or item["status"] != "excluded"
    ):
        return item
    start = len(ctx.trace)
    try:
        actual = ctx.fetch(resource, "base").get("CompatibleComputeEnvironments")
    except m.AcquisitionError as error:
        return {
            **item,
            "status": error.status,
            "reason": error.code,
            **m.aws_failure_fields(error),
            "apis": ctx.trace[start:],
        }
    except (m.Unresolved, ValueError, TypeError, KeyError) as error:
        return {**item, "status": "design_unresolved", "reason": str(error)}
    if actual is None:
        return {**item, "reason": "GetConnection omitted CompatibleComputeEnvironments"}
    if not isinstance(actual, list) or not all(
        isinstance(value, str) for value in actual
    ):
        return {
            **item,
            "status": "acquisition_failed",
            "reason": "invalid CompatibleComputeEnvironments response",
        }
    expected = item["designValue"]
    if not isinstance(expected, list) or not all(
        isinstance(value, str) for value in expected
    ):
        return {
            **item,
            "status": "design_unresolved",
            "reason": "invalid compute environment design",
        }
    return {
        **item,
        "status": "match" if set(expected) <= set(actual) else "difference",
        "awsValue": actual,
        "compatibility": True,
        "reason": "required compute environment is not compatible",
        "apis": ctx.trace[start:],
    }


def resolve_endpoint_aliases(m, ctx, snapshot):
    for rows in snapshot["referenceRows"].values():
        for row in rows.values():
            producer = row.get("producer") or {}
            endpoint = producer.get("endpointId")
            if row["status"] not in {"logical_only", "unresolved"} or not endpoint:
                continue
            ref = {
                MODEL_REF_KEY: {
                    REFERENCE_LOGICAL_ID_KEY: producer["logicalId"],
                    "attribute": "DnsEntries",
                }
            }
            hosted_zone = producer.get("hostedZone") is True
            expression = {
                "Fn::Select": [
                    0 if hosted_zone else 1,
                    {"Fn::Split": [":", {"Fn::Select": [0, ref]}]},
                ]
            }
            array = not hosted_zone and row.get("expression") == [expression]
            if row.get("expression") != expression and not array:
                row["reason"] = "unsupported Producer DNS selection"
                continue
            try:
                records = ctx.pages(
                    "ec2", "describe_vpc_endpoints", VpcEndpointIds=[endpoint]
                ).get("VpcEndpoints", [])
                if len(records) != 1 or records[0].get("VpcEndpointId") != endpoint:
                    raise ValueError("Producer absent or ambiguous")
                record = records[0]
                entries = record.get("DnsEntries")
                if (
                    record.get("State") != "available"
                    or record.get("VpcEndpointType") != "Interface"
                ):
                    raise ValueError("Producer is not an available interface endpoint")
                if not isinstance(entries, list) or not entries:
                    raise ValueError("Producer DnsEntries selection is ambiguous")
                if any(
                    not isinstance(entry, dict)
                    or any(
                        not isinstance(entry.get(key), str)
                        or not entry[key]
                        or ":" in entry[key]
                        for key in ("DnsName", "HostedZoneId")
                    )
                    for entry in entries
                ):
                    raise ValueError("Producer DnsEntries is invalid")
                if len(entries) > 1:
                    region = record.get("ServiceRegion") or ctx.target.get("awsRegion")
                    pattern = (
                        re.escape(endpoint)
                        + r"-[a-z0-9]+\.[a-z0-9.-]+\."
                        + re.escape(region if isinstance(region, str) else "")
                        + r"\.vpce\.amazonaws\.com"
                    )
                    names = [
                        entry.get("DnsName") if isinstance(entry, dict) else None
                        for entry in entries
                    ]
                    matches = [
                        i
                        for i, name in enumerate(names)
                        if isinstance(name, str) and re.fullmatch(pattern, name)
                    ]
                    if not region or matches != [0]:
                        raise ValueError("Producer DnsEntries selection is ambiguous")
                value = entries[0]["HostedZoneId" if hosted_zone else "DnsName"]
                row.update(
                    status="resolved", value=[value] if array else value, reason=""
                )
            except (
                m.AcquisitionError,
                m.Unresolved,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
            ) as error:
                row["reason"] = "Producer observation unavailable: " + (
                    str(error)
                    if isinstance(error, ValueError)
                    else type(error).__name__
                )


def describe_secret_arn(m, ctx, producer):
    name = producer["secretName"]
    adapter = m.service_module("secrets-manager")
    resource = SimpleNamespace(kind="SecretsManager.Secret", value=lambda prop: name)
    record = adapter.fetch(ctx, resource, "base")
    arn = record.get("ARN")
    expected = (
        "arn:"
        + producer["partition"]
        + ":secretsmanager:"
        + ctx.target[AWS_REGION_KEY]
        + ":"
        + m.execution_account(ctx.target)
        + ":secret:"
        + name
        + "-"
    )
    if (
        record.get("Name") != name
        or not isinstance(arn, str)
        or not arn.startswith(expected)
        or re.fullmatch(r"[A-Za-z0-9]{6}", arn[len(expected) :]) is None
    ):
        raise m.Unresolved("Secret identity response does not match the Model")
    return arn


def resolve_secret_references(m, ctx, snapshot):
    for rows in snapshot["referenceRows"].values():
        for row in rows.values():
            producer = row.get("producer") or {}
            references = row.get("secretReferences", {})
            if producer.get("secretName"):
                references = {"": producer}
            if row["status"] != "logical_only" or not references:
                continue
            pointer = ""
            try:
                values = {}
                for pointer, producer in references.items():
                    values[pointer] = describe_secret_arn(m, ctx, producer)
                if "" in values:
                    value = values[""]
                else:
                    value = m.project_references(
                        row["expression"], lambda node, values=values: values[node.pointer]
                    )
                row.update(status="resolved", value=value, reason="")
            except (
                m.AcquisitionError,
                m.Unresolved,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
            ) as error:
                detail = (
                    str(error)
                    if isinstance(error, m.Unresolved)
                    else getattr(error, "code", type(error).__name__)
                )
                location = f" at {pointer}" if pointer else ""
                row["reason"] = f"Producer observation unavailable{location}: {detail}"


def audit_resources(model):
    for resource in model.resources:
        resource = copy.copy(resource)
        resource.rows = [
            (rid, row)
            for rid, row in resource.rows
            if row["property"]
            not in {"Lambda.Function.Code.S3Bucket", "Lambda.Function.Code.S3Key"}
        ]
        yield resource


def _audit_paced_cli(gate, next_start, runner, /, command, **kwargs):
    with gate:
        delay = next_start[0] - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        next_start[0] = time.monotonic() + 0.5
    return runner(command, **kwargs)


def _audit_role_records(local, m, target, paced_cli, ctx, model, snapshot, /, resource):
    if not hasattr(local, "ctx"):
        local.ctx = m.Context(m.ROOT, target, cli_runner=paced_cli)
        local.ctx.verified = True
        local.ctx.cache.update(ctx.cache)
    worker = local.ctx
    worker_model = worker.model(model.path)
    selected = copy.copy(
        next(r for r in worker_model.resources if r.number == resource.number)
    )
    selected.rows = resource.rows
    return audit_resource(m, snapshot, worker, selected)


def audit(snapshot, profile=None, cli_runner=None):
    snapshot = copy.deepcopy(snapshot)
    m = engine(snapshot)
    target = dict(snapshot["target"])
    ctx = None
    account, records = "unverified", []
    try:
        selected = m.select_profile(target, profile)
        if selected is not None:
            target["awsProfile"] = selected
        ctx = m.Context(m.ROOT, target, cli_runner=cli_runner)
        account = ctx.verify()
    except Exception as error:
        reason = (
            error.code
            if isinstance(error, (m.AcquisitionError, m.IdentityError))
            else str(error)
            if isinstance(error, (m.Unresolved, ValueError))
            else type(error).__name__
        )
        if ctx is None:
            ctx = m.Context(m.ROOT, snapshot["target"], cli_runner=cli_runner)
        # Account/credential failure stops all resource APIs, but records every attribute.
        model = ctx.model(
            m.ROOT
            / "model"
            / target["environment"]
            / target["directory"]
            / (snapshot["service"] + ".properties")
        )
        for resource in audit_resources(model):
            for prop in dict.fromkeys(row["property"] for _, row in resource.rows):
                records.append(
                    reference_result(
                        m,
                        snapshot,
                        resource,
                        identifier_result(
                            m,
                            ctx,
                            resource,
                            {
                                "resource": resource.spec[RESOURCE_LOGICAL_ID_KEY],
                                "propertiesKey": prop,
                                "status": "acquisition_failed",
                                "reason": reason,
                                **m.aws_failure_fields(error),
                                "designValue": [
                                    row.get("document", row["value"])
                                    for _, row in resource.rows
                                    if row["property"] == prop
                                ],
                                "awsValue": None,
                                "apis": ctx.trace,
                            },
                        ),
                    )
                )
        return m, account, records
    resolve_endpoint_aliases(m, ctx, snapshot)
    resolve_secret_references(m, ctx, snapshot)
    model = ctx.model(
        m.ROOT
        / "model"
        / target["environment"]
        / target["directory"]
        / (snapshot["service"] + ".properties")
    )
    resources = list(audit_resources(model))
    if snapshot["service"] != "iam":
        for resource in resources:
            records.extend(audit_resource(m, snapshot, ctx, resource))
        return m, account, records

    # Limit concurrent CLI processes and their start rate; CLI pagination/retries are internal.
    gate, next_start, local = threading.Lock(), [0.0], threading.local()
    runner = cli_runner or subprocess.run

    paced_cli = _bind_framework_callback(_audit_paced_cli, gate, next_start, runner)
    role_records = _bind_framework_callback(
        _audit_role_records, local, m, target, paced_cli, ctx, model, snapshot
    )

    with ThreadPoolExecutor(max_workers=2) as pool:
        for is_role, group in groupby(resources, key=lambda r: r.kind == "IAM.Role"):
            group = list(group)
            if is_role and len(group) > 1:
                for result in pool.map(role_records, group):
                    records.extend(result)
            else:
                for resource in group:
                    records.extend(audit_resource(m, snapshot, ctx, resource))
    return m, account, records


def _cloudtrail_grouped(type_lists, value_lists):
    if not isinstance(type_lists, list) or not isinstance(value_lists, list):
        raise ValueError("invalid DataResources projection")
    groups = []
    for kinds, entries in zip(type_lists, value_lists, strict=True):
        if not isinstance(kinds, list) or not isinstance(entries, list):
            raise ValueError("invalid DataResources selector")
        group = {}
        for kind, members in zip(kinds, entries, strict=True):
            if (
                not isinstance(kind, str)
                or not isinstance(members, list)
                or any(not isinstance(member, str) for member in members)
            ):
                raise ValueError("invalid DataResources entry")
            group.setdefault(kind, set()).update(members)
        groups.append(group)
    return groups


def cloudtrail_data_resources(items):
    prefix = "CloudTrail.Trail.EventSelectors[].DataResources[]."
    selected = {item.get("propertiesKey"): item for item in items}
    types, values = (selected.get(prefix + name) for name in ("Type", "Values"))
    if (
        not types
        or not values
        or any(
            item["status"] not in {"match", "difference"} for item in (types, values)
        )
    ):
        return

    try:
        desired = _cloudtrail_grouped(types["designValue"], values["designValue"])
        actual = _cloudtrail_grouped(types["awsValue"], values["awsValue"])
    except (TypeError, ValueError):
        return
    types["status"] = (
        "match"
        if [set(g) for g in desired] == [set(g) for g in actual]
        else "difference"
    )
    values["status"] = "match" if desired == actual else "difference"


def audit_resource(m, snapshot, ctx, resource):
    records = []
    try:
        items = list(
            attributes(
                m.compare_resource(
                    ctx,
                    resource,
                    indexed_rows=snapshot.get("cloudtrailIndexedRows", {}).get(
                        resource.number
                    )
                    if resource.kind == "CloudTrail.Trail"
                    else snapshot.get("pipelineIndexedRows", {}).get(resource.number)
                    if resource.kind == "CodePipeline.Pipeline"
                    else None,
                )
            )
        )
        for item in items:
            if item["status"] == "design_unresolved":
                reason = item.get("reason", "")
                item["pendingDeploy"] = (
                    reason.startswith("Design reference unresolved: ")
                    and "REFERENCE_PENDING_DEPLOY" in reason
                    and "REFERENCE_UNRESOLVED" not in reason
                ) or (
                    reason == "design value is unresolved"
                    and any(
                        m.literal(row.get("document", row["value"])) == "PENDING_DEPLOY"
                        for _, row in resource.rows_for(item["propertiesKey"])
                    )
                )
        items = [
            reference_result(
                m, snapshot, resource, identifier_result(m, ctx, resource, item)
            )
            for item in items
        ]
        if resource.kind == "CloudTrail.Trail":
            cloudtrail_data_resources(items)
        failed = any(
            item["status"] in {"acquisition_failed", "resource_missing"}
            for item in items
        )
        resource_confirmed = any(
            item.get("propertiesKey") == "LakeFormation.Resource.ResourceArn"
            and item["status"] == "match"
            for item in items
        )
        for item in items:
            if not failed or item["propertiesKey"] == (
                "Glue.Connection.ConnectionInput.ValidateForComputeEnvironments"
            ):
                item = classify_exclusion(
                    m,
                    snapshot,
                    resource,
                    item,
                    resource_confirmed=resource_confirmed,
                )
                item = glue_compute_compatibility(m, ctx, resource, item)
            records.append(item)
    except Exception as error:
        # Never turn a new upstream dependency or malformed response into a silent skip.
        for prop in dict.fromkeys(row["property"] for _, row in resource.rows):
            records.append(
                reference_result(
                    m,
                    snapshot,
                    resource,
                    identifier_result(
                        m,
                        ctx,
                        resource,
                        {
                            "resource": resource.spec[RESOURCE_LOGICAL_ID_KEY],
                            "propertiesKey": prop,
                            "status": "design_unresolved",
                            "reason": "comparison failed: " + type(error).__name__,
                            "designValue": [
                                row.get("document", row["value"])
                                for _, row in resource.rows
                                if row["property"] == prop
                            ],
                            "awsValue": None,
                            "apis": ctx.trace,
                        },
                    ),
                )
            )
    return records


def _callback_report_line(output, /, value=""):
    print(value, file=output)


def report(snapshot, profile, account, records, timestamp):
    output = io.StringIO()
    line = _bind_framework_callback(_callback_report_line, output)
    target = snapshot["target"]
    line("Executed: " + timestamp.isoformat())
    for label, value in [
        ("Environment", target["environment"]),
        ("Alias", target["directory"]),
        ("Service", snapshot["service"]),
        ("Region", target[AWS_REGION_KEY]),
        ("Account", account),
        ("Design SHA256", snapshot["modelHash"]),
    ]:
        line(f"{label}: {value}")
    line()
    header = output.getvalue()
    output.seek(0)
    output.truncate()
    counts = Counter()
    for item in records:
        state = {
            "match": "OK",
            "difference": "NG",
            "resource_missing": "NG",
            "excluded": "INFO",
        }.get(item["status"], "ERROR")
        pending = item["status"] == "pending_identifier" or (
            item["status"] == "design_unresolved"
            and item.get("pendingDeploy")
            and "REFERENCE_UNRESOLVED" not in item.get("reason", "")
        )
        if pending:
            state = "NG"
        if (
            item["status"] == "resource_missing"
            and item.get("resourceType") == "LakeFormation.Resource"
        ):
            state = "ERROR"
        counts[state] += 1
        prop = item.get("propertiesKey") or "(resource)"
        kind = item.get("resourceType") or ".".join(prop.split(".")[:2])
        name = snapshot.get("names", {}).get(item["resource"], "（名前未設定）")
        attribute = prop.removeprefix(kind + ".")
        if item["status"] == "resource_missing":
            attribute += " (resource missing)"
        line(f"[{state}] {kind} | {name} | {attribute}")
        # Skip the property-name mask for these exact fields; still mask their values.
        mask_key = (
            ""
            if prop
            in {
                "SecretsManager.Secret.Type",
                "SecretsManager.Secret.Description",
                "SecretsManager.RotationSchedule.ExternalSecretRotationRoleArn",
                "SecretsManager.RotationSchedule.RotationRules.AutomaticallyAfterDays",
                "SecretsManager.RotationSchedule.RotationRules.Duration",
            }
            else prop
        )
        expected = (
            "PENDING_DEPLOY" if pending else masked(item.get("designValue"), mask_key)
        )
        actual = masked(item.get("awsValue"), mask_key)
        if prop == "SecretsManager.Secret.Type" and actual == {"absent": True}:
            actual = "-（Typeなし）"
        line("  Design: " + json.dumps(expected, ensure_ascii=False, sort_keys=True))
        line(
            "  Verification: NOT_VERIFIABLE"
            if state == "INFO"
            else "  AWS:    " + json.dumps(actual, ensure_ascii=False, sort_keys=True)
        )
        if item.get("compatibility"):
            line(
                "  Verification: compatibility based on CompatibleComputeEnvironments; creation request not verified"
            )
        if state != "OK":
            line(
                "  Reason: "
                + item.get(
                    "reason", "value differs" if state == "NG" else item["status"]
                )
                .replace("Model reference", "Design reference")
                .replace("producer Model is absent", "producer Design is absent")
            )
        if "failureCategory" in item:
            line(
                f"  AWS failure: {item['failureCategory']} ({item['classificationSource']})"
            )
        if item["status"] == "difference" and not item.get("compatibility"):
            line(
                "  Diff paths: "
                + ", ".join(
                    different_paths(expected, actual) or ["$ (redacted values differ)"]
                )
            )
        line()
    if not records:
        counts["ERROR"] += 1
        line("[ERROR] No selected desired attributes")
    details = output.getvalue()
    output.seek(0)
    output.truncate()
    line("--------------------------------")
    line(f"Total: {sum(counts.values())}")
    for state in ("OK", "NG", "ERROR", "INFO"):
        line(f"{state}: {counts[state]}")
    code = (
        2
        if counts["ERROR"] or not counts["OK"] and not counts["NG"]
        else 1
        if counts["NG"]
        else 0
    )
    line("Result: " + ("FAIL" if code else "PASS"))
    return header + output.getvalue() + "\n" + details, code


def main(argv=None, cli_runner=None, script_path=None):
    SNAPSHOT = globals()["SNAPSHOT"]
    parser = argparse.ArgumentParser(
        description="Read-only audit against embedded Design expectations"
    )
    parser.add_argument("--profile")
    args = parser.parse_args(argv)
    timestamp = datetime.now().astimezone()
    target = SNAPSHOT["target"]
    script = Path(script_path or __file__).resolve()
    # tests/<environment>/<alias>/<service>.py -> tests/results/<environment>/<alias>/
    layout = ("tests", target["environment"], target["directory"])
    tests = (
        script.parents[2]
        if script.parent.parts[-3:] == layout
        else Path.cwd() / "tests"
    )
    directory = tests / "results" / target["environment"] / target["directory"]
    try:
        directory.mkdir(parents=True, exist_ok=True)
        handle = (directory / (SNAPSHOT["service"] + ".log")).open(
            "w", encoding="utf-8", newline="\n"
        )
        with handle:
            _, account, records = audit(SNAPSHOT, args.profile, cli_runner)
            text, code = report(
                SNAPSHOT,
                args.profile or target.get("awsProfile"),
                account,
                records,
                timestamp,
            )
            handle.write(text)
            handle.flush()
            sys.stdout.write(text)
        return code
    except OSError as error:
        print("[ERROR] audit log unavailable: " + type(error).__name__)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
