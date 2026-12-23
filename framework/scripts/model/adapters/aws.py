#!/usr/bin/env python3
"""Read authoritative models and compare selected settings through read-only AWS CLI calls.

Exit 0: complete match; 1: differences; 2: incomplete (possibly with differences).
--coverage is offline. No AI, CloudFormation template comparison, or model writes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
from collections import Counter, defaultdict
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import cached_property
from functools import partial as _bind_framework_callback
from importlib import import_module
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from urllib.parse import unquote

import aws_mapping_compare as _imports_aws_mapping_compare
import utils.iac_values as _imports_iac_values
import utils.project_targets as _imports_project_targets
from aws_read_access import (
    SENSITIVE,
    comparison_operations,
    require_read,
    safe_payload,
)
from contracts.mapping import MAPPING_RESOURCE_TYPE_KEY
from contracts.model import (
    CFN_LOGICAL_ID_KEY,
    MODEL_PENDING_DEPLOY,
    MODEL_UNSET,
    REFERENCE_PENDING_DEPLOY,
    REFERENCE_UNRESOLVED,
    RESOURCE_LOGICAL_ID_KEY,
    RESOURCE_TYPE_KEY,
    row_has_resource_prefix,
)
from contracts.repository import PROJECT_FILENAME
from contracts.target import AWS_ACCOUNT_ID_KEY, AWS_REGION_KEY
from design.catalog import DesignSchemaCatalog, selected_properties
from design.policy_tables import literal
from services.kms.references import REFERENCES as KMS_REFERENCES
from services.reference_data import arn_pattern
from services.registry import REGISTRY
from task_contract_core import task_read_scope
from utils.aws.client import API_BUDGET_SECONDS, READ_RATES, read_api
from utils.aws.diagnostics import aws_failure_fields, classify_aws_failure
from utils.aws.identity import (
    IdentityError,
    execution_account,
    select_profile,
    verify_account,
)
from utils.aws_catalogs import catalog_outputs
from utils.aws_sdk import aws_runtime
from utils.cloudformation.export_resolution import resolve_exports
from utils.cloudformation.inputs import Blocked
from utils.comparison_rows import MISSING, Unresolved, project, put_row, select
from utils.input_cache import input_scope
from utils.json_format import policy_json
from utils.lazy_definitions import load_once
from validation.diagnostics import InputValidationError

import model.importing.inventory as _imports_model_importing_inventory
from model.core import entries as entries
from model.core import properties as properties
from model.core import require_reference_diagnostics
from model.files import load_model, read_model
from model.literal_values import projection_conflicts, typed_value, value_shape
from model.projection import (
    document_references,
    reference_context_for,
    reference_resolver,
)
from model.reference_nodes import is_reference, nodes
from model.reference_nodes import parse as parse_model_reference
from model.reference_nodes import project as project_references
from model.reference_values import reference_value
from model.sources import model_paths, scope_for

SERVICES = tuple(sorted({"cloudformation-stacks", *REGISTRY.aws_adapters}))
ROOT = Path(__file__).resolve().parents[4]
KMS_ARN_PATTERNS = tuple(
    arn_pattern(KMS_REFERENCES.arn_shapes[kind]) for kind in ("KMS.Key", "KMS.Alias")
)


def service_module(service):
    if service == "cloudformation-stacks":
        return import_module("model.adapters.stacks")
    adapter = REGISTRY.aws_adapters.get(service)
    if adapter is None:
        raise ValueError("unimplemented service: " + service)
    return import_module(adapter.module)


def copy_default(value):
    if isinstance(value, Mapping):
        return {key: copy_default(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [copy_default(item) for item in value]
    return value


@dataclass(frozen=True)
class Field:
    getter: str = ""
    path: str = ""
    norm: str = "typed"
    default: object = None
    classification: str = "supported"
    reason: str = ""

    def copy_default(self):
        return copy_default(self.default)


class AcquisitionError(Exception):
    def __init__(
        self,
        api,
        code,
        status="acquisition_failed",
        request=None,
        *,
        failure_category="unknown",
        classification_source="unknown",
    ):
        self.api, self.code, self.status, self.request = api, code, status, request
        self.failure_category = failure_category
        self.classification_source = classification_source
        super().__init__(code)  # Never include SDK error messages or credentials.


def sdk_error(api, error, request):
    if isinstance(error, AcquisitionError):
        return AcquisitionError(
            api,
            error.code,
            error.status,
            request,
            failure_category=error.failure_category,
            classification_source=error.classification_source,
        )
    code, category, source = classify_aws_failure(error)
    missing = code in {
        "ResourceNotFoundException",
        "ResourceNotFound",
        "EntityNotFoundException",
        "NoSuchEntity",
        "NotFoundException",
        "NoSuchBucket",
        "QueueDoesNotExist",
        "AWS.SimpleQueueService.NonExistentQueue",
        "InvalidInstanceID.NotFound",
        "InvalidVpcID.NotFound",
        "InvalidSubnetID.NotFound",
        "InvalidGroup.NotFound",
        "InvalidSecurityGroupRuleId.NotFound",
        "NoSuchHostedZone",
        "TrailNotFoundException",
        "RepositoryDoesNotExistException",
    }
    return AcquisitionError(
        api,
        code,
        "resource_missing" if missing else "acquisition_failed",
        request,
        failure_category=category,
        classification_source=source,
    )


def one(items, api):
    if not items:
        raise AcquisitionError(api, "ResourceNotFound", "resource_missing")
    if len(items) != 1:
        raise Unresolved("resource selector is ambiguous")
    return items[0]


# Only collections with set/map semantics are reordered. Stages/actions and subnet
# placement in MWAA/QuickSight retain order. Full objects move together, never leaves.
MAP_ARRAYS = {
    "Tags": "Key",
    "HostedZoneTags": "Key",
    "EnvironmentVariables": "Name",
    "Features": "Name",
    "Policies": "PolicyName",
    "BlockDeviceMappings": "DeviceName",
    "Targets": "Id",
    "ExternalSecretRotationMetadata": "Key",
}
SET_ARRAYS = {
    "ManagedPolicyArns",
    "Roles",
    "SecurityGroupIds",
    "SecurityGroupIdList",
    "RouteTableIds",
    "ResourceTypes",
    "ResourceRecords",
    "managedDataIdentifierIds",
    "Actions",
    "ObjectPrefixes",
    "DataResources",
    "EventSelectors",
}


def canonical(value, path=""):
    if isinstance(value, dict):
        result = {key: canonical(item, path + "." + key) for key, item in value.items()}
        if (
            path == ".Macie.ClassificationJob.s3JobDefinition"
            and result.get("scoping") == {}
        ):
            del result["scoping"]
        return result
    if isinstance(value, list):
        items = [canonical(item, path + "[]") for item in value]
        if path == ".S3.Bucket.NotificationConfiguration.LambdaConfigurations":
            return sorted(items, key=stable)
        if path == ".QuickSight.DataSource.Permissions":
            # Keep each grant intact and use the full object to break Principal ties.
            return sorted(
                items,
                key=lambda item: (
                    stable(
                        item.get("Principal", MISSING) if isinstance(item, dict) else item
                    ),
                    stable(item),
                ),
            )
        name = path.rsplit(".", 1)[-1]
        if (
            name in MAP_ARRAYS
            or name in SET_ARRAYS
            or path.endswith("LifecycleConfiguration.Rules")
        ):
            key = MAP_ARRAYS.get(name, "Id")
            return sorted(
                items,
                key=lambda item: stable(
                    item.get(key, MISSING) if isinstance(item, dict) else item
                ),
            )
        return items
    return value


def stable(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )


def _recursive_policy_number(value):
    if isinstance(value, list):
        return sorted([_recursive_policy_number(v) for v in value], key=stable)
    if type(value) not in (str, int, float) or not re.fullmatch(
        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", str(value)
    ):
        raise Unresolved("numeric policy condition requires a finite number")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise Unresolved("numeric policy condition requires a finite number") from None
    sign, digits, exponent = number.as_tuple()
    digits = list(digits)
    if not number:
        sign, digits, exponent = 0, [0], 0
    else:
        while digits[-1] == 0:
            digits.pop()
            exponent += 1
    return {"number": [sign, digits, exponent]}


def _recursive_policy_walk(item, name=""):
    if name == "Condition" and isinstance(item, dict):
        result = {}
        for operator, conditions in item.items():
            if not isinstance(conditions, dict):
                result[operator] = _recursive_policy_walk(conditions, operator)
                continue
            numeric = re.fullmatch(
                r"(?:ForAnyValue:|ForAllValues:)?Numeric(?:Equals|NotEquals|LessThan|LessThanEquals|GreaterThan|GreaterThanEquals)(?:IfExists)?",
                operator,
            )
            result[operator] = {}
            for key, value in conditions.items():
                if not isinstance(value, (list, dict)):
                    value = [value]
                result[operator][key] = (
                    _recursive_policy_number(value)
                    if numeric
                    else _recursive_policy_walk(value, key)
                )
        return result
    if name in {
        "Statement",
        "Action",
        "NotAction",
        "Resource",
        "NotResource",
        "AWS",
        "Service",
        "Federated",
    }:
        values = item if isinstance(item, list) else [item]
        return sorted([_recursive_policy_walk(v) for v in values], key=stable)
    if isinstance(item, dict):
        return {k: _recursive_policy_walk(v, k) for k, v in item.items()}
    if isinstance(item, list):
        return sorted(
            [_recursive_policy_walk(v) for v in item], key=stable
        )  # Condition value arrays are sets.
    return item


def policy(value):
    """IAM policy sets may reorder; paired statement fields remain one object."""
    if isinstance(value, str):
        try:
            value = policy_json(value)
        except json.JSONDecodeError:
            value = policy_json(unquote(value))
    if not isinstance(value, dict):
        raise Unresolved("policy must be a JSON object")
    walk = _recursive_policy_walk
    return walk(value)


def redacted(value):
    """Defence in depth for output: configuration maps can contain credentials."""
    if isinstance(value, dict):
        return {
            key: (
                "[REDACTED]"
                if SENSITIVE.search(re.sub(r"[^a-zA-Z]", "", key))
                else redacted(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redacted(item) for item in value]
    return value


def _callback_Context_client_create(self, service, /):
    Config = aws_runtime().sdk_config
    options = (
        {"config": Config(retries={"total_max_attempts": 1})}
        if self.import_mode or service == "cloudformation"
        else {}
    )
    self.clients[service] = self.session.client(
        service, region_name=self.target[AWS_REGION_KEY], **options
    )
    return self.clients[service]


def authorize(ctx, service, operation, inputs):
    if ctx.import_mode:
        if (service, operation) not in ctx.allowed or operation in {
            "get_secret_value",
            "batch_get_secret_value",
        }:
            raise ValueError("API is outside the IMPORT read-only allowlist")
    else:
        try:
            require_read(service, operation, inputs)
        except ValueError as error:
            raise Unresolved(str(error)) from None
    if not ctx.verified and (service, operation) != ("sts", "get_caller_identity"):
        raise ValueError("AWS account has not been verified")


class Context:
    standalone = False

    def __init__(
        self,
        root,
        target,
        session=None,
        cli_runner=None,
        services=None,
        import_mode=False,
    ):
        self.root, self.target, self.session = (
            Path(root).resolve(),
            deepcopy(target),
            session,
        )
        self.cli_runner = cli_runner
        self.import_mode = import_mode
        self._cache_lock, self._flights = RLock(), {}
        self.metrics = Counter()
        self.clients, self.cache, self.models, self.fetch_cache, self.fetch_trace = (
            {},
            {},
            {},
            {},
            {},
        )
        self.comparisons = {}
        self.export_boundary = {}
        self.verified = False
        self.services = services
        self.catalog = DesignSchemaCatalog(self.root)
        self.trace = []
        self._connection = (stable(self.target), id(self.session), id(self.cli_runner))

    @cached_property
    def import_operations(self):
        allowed = {
            ("sts", "get_caller_identity"),
            ("cloudcontrol", "list_resources"),
            ("cloudcontrol", "get_resource"),
        }
        for service in SERVICES if self.services is None else self.services:
            if service in SERVICES:
                allowed.update(service_module(service).APIS)
        return allowed

    @property
    def allowed(self):
        return self.import_operations if self.import_mode else comparison_operations()

    def client(self, service):
        create = _bind_framework_callback(
            _callback_Context_client_create, self, service
        )
        return self.once(("client", service), create)

    def cli(self, service, operation, inputs, paginate=False):
        self.check_connection()
        authorize(self, service, operation, inputs)
        command = [
            "aws",
            {"s3": "s3api", "config": "configservice"}.get(service, service),
            operation.replace("_", "-"),
            "--region",
            self.target[AWS_REGION_KEY],
            "--output",
            "json",
            "--no-cli-pager",
            "--cli-input-json",
            stable(inputs),
        ]
        if self.target.get("awsProfile"):
            command.extend(["--profile", self.target["awsProfile"]])
        if not paginate:
            command.append("--no-paginate")
        result = (self.cli_runner or subprocess.run)(
            command,
            capture_output=True,
            encoding="utf-8",
            errors="strict",
            timeout=60,
            env={
                **os.environ,
                "AWS_CLI_AUTO_PROMPT": "off",
                "AWS_PAGER": "",
                "AWS_CLI_ERROR_FORMAT": "json",
                "AWS_CLI_OUTPUT_ENCODING": "utf-8",
                **(
                    {"AWS_MAX_ATTEMPTS": "1"}
                    if self.import_mode
                    or (service == "cloudformation" and operation in READ_RATES)
                    else {}
                ),
            },
        )
        if result.returncode:
            error = subprocess.CalledProcessError(
                result.returncode, command[:3], stderr=result.stderr
            )
            raise sdk_error(service + "." + operation, error, None) from None
        if (service, operation) == (
            "s3",
            "get_bucket_notification_configuration",
        ) and result.stdout == "":
            return {}
        response = policy_json(result.stdout)
        if not isinstance(response, dict):
            raise ValueError("AWS CLI response must be a JSON object")
        return response if self.import_mode else safe_payload(response)

    def check_connection(self):
        if (
            stable(self.target),
            id(self.session),
            id(self.cli_runner),
        ) != self._connection:
            raise ValueError("AWS Context connection changed; start a new acquisition")

    def once(self, key, load):
        self.check_connection()
        with self._cache_lock:
            self.metrics["cache_hits" if key in self._flights else "cache_misses"] += 1
        return load_once(self._cache_lock, self._flights, key, load)

    def call(self, service, operation, *, _deadline=None, **inputs):
        authorize(self, service, operation, inputs)
        self.trace.append(
            {"api": service + "." + operation, "inputs": redacted(inputs)}
        )
        return deepcopy(
            self.once(
                ("call", service, operation, stable(inputs)),
                _bind_framework_callback(
                    self._call,
                    service,
                    operation,
                    **inputs,
                    **({"_deadline": _deadline} if _deadline is not None else {}),
                ),
            )
        )

    def _call(self, service, operation, *, _deadline=None, **inputs):
        authorize(self, service, operation, inputs)
        api = service + "." + operation
        key = (service, operation, stable(inputs))
        if key not in self.cache:
            try:
                with self._cache_lock:
                    self.metrics["api_calls"] += 1
                    self.metrics[api] += 1
                send = (
                    _bind_framework_callback(self.cli, service, operation, inputs)
                    if self.session is None
                    else _bind_framework_callback(
                        getattr(self.client(service), operation), **inputs
                    )
                )
                response = (
                    read_api(
                        execution_account(self.target),
                        self.target[AWS_REGION_KEY],
                        operation,
                        send,
                        deadline=_deadline,
                    )
                    if service == "cloudformation" and operation in READ_RATES
                    else send()
                )
                self.cache[key] = (
                    response
                    if self.import_mode or self.session is None
                    else safe_payload(response)
                )
            except Exception as error:
                self.cache[key] = sdk_error(api, error, key)
        result = self.cache[key]
        if isinstance(result, AcquisitionError):
            raise result
        return result

    def pages(self, service, operation, **inputs):
        authorize(self, service, operation, inputs)
        if not self.verified:
            raise ValueError("paginated API is outside verified read-only scope")
        self.trace.append(
            {
                "api": service + "." + operation,
                "inputs": redacted(inputs),
                "pagination": "all",
            }
        )
        return deepcopy(
            self.once(
                ("pages", service, operation, stable(inputs)),
                lambda: self._pages(service, operation, **inputs),
            )
        )

    def fresh_pages(self, service, operation, **inputs):
        self.check_connection()
        fresh = Context(
            self.root,
            self.target,
            self.session,
            self.cli_runner,
            self.services,
            self.import_mode,
        )
        fresh.verified = self.verified
        try:
            return fresh.pages(service, operation, **inputs)
        finally:
            self.trace.extend(fresh.trace)
            self.metrics.update(fresh.metrics)

    def _pages(self, service, operation, **inputs):
        authorize(self, service, operation, inputs)
        if not self.verified:
            raise ValueError("paginated API is outside verified read-only scope")
        key = (service, operation, "pages", stable(inputs))
        api = service + "." + operation
        if key not in self.cache:
            try:
                if (
                    self.session is None
                    and not self.import_mode
                    and not (service == "cloudformation" and operation in READ_RATES)
                ):
                    self.metrics["pagination_requests"] += 1
                    self.cache[key] = self.cli(
                        service, operation, inputs, paginate=True
                    )
                elif (
                    not self.import_mode
                    and not (service == "cloudformation" and operation in READ_RATES)
                    and (client := self.client(service)).can_paginate(operation)
                ):
                    self.cache[key] = safe_payload(
                        client.get_paginator(operation)
                        .paginate(**inputs)
                        .build_full_result()
                    )
                else:
                    result, params, seen = {}, dict(inputs), set()
                    deadline = (
                        time.monotonic() + API_BUDGET_SECONDS
                        if service == "cloudformation" and operation in READ_RATES
                        else None
                    )
                    while True:
                        page = self.call(
                            service,
                            operation,
                            **params,
                            **({"_deadline": deadline} if deadline is not None else {}),
                        )
                        if (
                            service == "cloudformation"
                            and operation in READ_RATES
                            and page.get("NextToken") is not None
                            and (
                                not isinstance(page["NextToken"], str)
                                or not page["NextToken"]
                            )
                        ):
                            raise Unresolved("pagination continuation is invalid")
                        for name, value in page.items():
                            if isinstance(value, list):
                                result.setdefault(name, []).extend(value)
                            else:
                                result[name] = value
                        token_name = next(
                            (
                                name
                                for name in (
                                    "NextToken",
                                    "nextToken",
                                    "Marker",
                                    "NextMarker",
                                )
                                if page.get(name)
                            ),
                            None,
                        )
                        if not token_name:
                            if page.get("IsTruncated") or page.get("HasMoreResults"):
                                raise Unresolved("pagination continuation is missing")
                            break
                        token = page[token_name]
                        if token in seen:
                            raise Unresolved("pagination token repeated")
                        seen.add(token)
                        params[
                            "Marker" if token_name == "NextMarker" else token_name
                        ] = token
                    if service == "cloudformation" and operation in READ_RATES:
                        result.pop("NextToken", None)
                    self.cache[key] = result
            except AcquisitionError as error:
                self.cache[key] = error
            except Exception as error:
                self.cache[key] = sdk_error(api, error, key)
        if isinstance(self.cache[key], AcquisitionError):
            raise self.cache[key]
        return self.cache[key]

    def export_read(self, operation, **arguments):
        if operation == "list_exports":
            return self.pages("cloudformation", operation, **arguments)
        return self.call("cloudformation", operation, **arguments)

    def verify(self) -> str:
        select_profile(self.target)
        execution_account(self.target)
        response = self.call("sts", "get_caller_identity")
        account = verify_account(self.target, response.get("Account"))
        self.verified = True
        return account

    def model(self, path):
        if path.is_symlink():
            raise ValueError("model entrance must not be a symlink")
        path = path.resolve()
        if self.services is not None and (
            path.stem not in self.services
            or path.parent
            != self.root
            / "model"
            / self.target["environment"]
            / self.target["directory"]
        ):
            raise Unresolved(
                "IMPORT reference is outside selected environment/target/service"
                if self.import_mode
                else "reference is outside selected environment/target/service"
            )
        if path not in self.models:
            self.models[path] = Model(self, path)
        return self.models[path]

    def comparison(self, service):
        comparison = _imports_aws_mapping_compare.comparison
        if service not in self.comparisons:
            self.comparisons[service] = comparison(ROOT, service)
        return self.comparisons[service]

    def require_resource_scope(self, resource):
        if (
            not self.import_mode
            and self.services is not None
            and resource.model.service not in self.services
        ) or resource.model.path.parent != self.root / "model" / self.target[
            "environment"
        ] / self.target["directory"]:
            raise Unresolved(
                "producer target context is outside authorized AWS retrieval scope: "
                + str(resource.model.path)
            )

    def fetch(self, resource, getter, definition=None):
        self.require_resource_scope(resource)
        key = ("fetch", resource.model.path, resource.number, getter)
        with self._cache_lock:
            hit = key in self._flights
        try:
            return deepcopy(
                self.once(key, lambda: self._fetch(resource, getter, definition))
            )
        finally:
            if hit:
                self.trace.extend(
                    self.fetch_trace.get(
                        (resource.model.path, resource.number, getter), []
                    )
                )

    def _fetch(self, resource, getter, definition=None):
        self.require_resource_scope(resource)
        key = (resource.model.path, resource.number, getter)
        if key not in self.fetch_cache:
            start = len(self.trace)
            try:
                self.fetch_cache[key] = (
                    resource.module.fetch_sdk(self, resource, definition["operation"])
                    if definition
                    else resource.module.fetch(self, resource, getter)
                )
            except (AcquisitionError, Unresolved) as error:
                self.fetch_cache[key] = error
            self.fetch_trace[key] = self.trace[start:]
        else:
            self.trace.extend(self.fetch_trace[key])
        value = self.fetch_cache[key]
        if isinstance(value, Exception):
            raise value
        return value


class Model:
    def __init__(self, ctx, path):
        self.ctx, self.path, self.service = ctx, path, path.stem
        loaded = load_model(path)
        self.values = loaded.values
        self.locations = {
            key: {"file": str(file), "line": line}
            for key, (file, line) in loaded.locations.items()
        }
        rows = entries(self.values, "desired.row.")
        self.resources = [
            Resource(
                self,
                number,
                spec,
                [(rid, row) for rid, row in rows if rid.startswith(number + "-")],
            )
            for number, spec in entries(self.values, "desired.resource.")
        ]


def _callback_Resource_resolve_json_replace(norm, self, substitutions, /, match):
    key = match.group(1)
    if key.startswith("!"):
        return "${" + key[1:] + "}"
    if key in substitutions:
        return str(substitutions[key])
    return str(
        self.resolve_json({"Fn::GetAtt": key} if "." in key else {"Ref": key}, norm)
    )


class Resource:
    def __init__(self, model, number, spec, rows):
        self.model, self.ctx, self.number, self.spec, self.rows = (
            model,
            model.ctx,
            number,
            spec,
            rows,
        )
        self.kind = spec[RESOURCE_TYPE_KEY]
        if model.service not in SERVICES:
            self.module = SimpleNamespace(
                APIS=frozenset(), sensitive=lambda prop: False
            )
        else:
            self.module = service_module(model.service)

    def rows_for(self, prop):
        full = prop if prop.startswith(self.kind + ".") else self.kind + "." + prop
        return [(rid, row) for rid, row in self.rows if row["property"] == full]

    def current(self, prop):
        rows = self.rows_for(prop)
        if len(rows) != 1:
            return None
        rid, row = rows[0]
        raw = self.model.values.get("observed.row." + rid + ".value")
        if raw is None and not any(nodes(literal(row["value"]))):
            raw = row["value"]
        if raw is None:
            return None
        value = literal(raw)
        return (
            value
            if value
            and value not in {MODEL_PENDING_DEPLOY, MODEL_UNSET}
            and not value.startswith("arn:")
            else None
        )

    def value(self, prop, norm="typed"):
        rows = self.rows_for(prop)
        if len(rows) != 1:
            raise Unresolved("selector requires exactly one confirmed " + prop)
        value = self.parse(rows[0][1], norm)
        if value == "":
            raise Unresolved("selector must not be empty")
        return value

    def optional(self, prop, default=None, norm="typed"):
        return self.value(prop, norm) if self.rows_for(prop) else default

    def parent(self):
        reference = self.spec.get("parentReference")
        if not reference:
            raise Unresolved("grouped resource has no confirmed parent")
        return self.reference(reference)

    def reference(self, value):
        scope = scope_for(self.model.path)
        resolver = reference_resolver(self.model.values, scope, self.ctx.root)
        snapshot, number, _ = resolver.resolve(value, scope)
        model = self.ctx.model(snapshot.scope.path)
        return next(
            resource for resource in model.resources if resource.number == number
        )

    def provider_record(self):
        return _imports_model_importing_inventory.provider_record(self.ctx, self)

    def identity(self, mode="id"):
        self.ctx.require_resource_scope(self)
        if self.model.service == "cloudformation-stacks":
            raise Unresolved("resource has no SDK identity mapping")
        mapping, _ = self.ctx.comparison(self.model.service)
        descriptor = mapping.identities.get(self.kind)
        if not descriptor and (
            self.kind in getattr(self.module, "CLOUDCONTROL_RESOURCE_TYPES", ())
            or (
                not self.ctx.import_mode
                and not self.ctx.standalone
                and any(
                    g.get("kind") == "cloudcontrol"
                    and g.get(MAPPING_RESOURCE_TYPE_KEY) == self.kind
                    for g in getattr(mapping, "getters", {}).values()
                )
            )
        ):
            if mode == "arn":
                raise Unresolved("provider primary identifier cannot supply arn")
            inventory = _imports_model_importing_inventory
            payload = inventory.provider_record(self.ctx, self)
            schema = inventory.inventory_for(self.ctx).schema(self.kind)
            components = [
                inventory.pointer_value(payload, pointer)
                for pointer in schema["primaryIdentifier"]
            ]
            if any(not isinstance(value, str) or not value for value in components):
                raise Unresolved("provider identity is absent")
            return "|".join(components)
        if not descriptor:
            raise Unresolved("resource has no SDK identity mapping")
        getter, idpath, arnpath, nameprop = (
            descriptor.getter,
            descriptor.id_path,
            descriptor.arn_path,
            descriptor.name_property,
        )
        if mode == "name" and nameprop:
            self.ctx.fetch(
                self, getter
            )  # Confirm existence before using the selected name.
            return self.value(nameprop, "string")
        path = arnpath if mode == "arn" else idpath
        if not path:
            raise Unresolved("SDK identity cannot supply " + mode)
        value = select(self.ctx.fetch(self, getter), path)
        if value == MISSING or value is None:
            raise Unresolved("SDK identity is absent")
        return value

    def parse(self, row, norm="typed"):
        raw = row.get("document", row["value"])
        prop = row["property"]
        resource_type = ".".join(prop.split(".")[:2])
        path = prop[len(resource_type) + 1 :]
        try:
            schema = self.ctx.catalog.property_schema(resource_type, path)
            schema_type = schema.get("type")
        except KeyError:
            schema, schema_type = {}, "string"
        if "document" in row:
            value = policy_json(raw)
        else:
            value = literal(raw)
            explicit_empty = (
                value == ""
                and raw.startswith("`")
                and schema_type == "string"
                and not schema.get("minLength", 0)
            )
            if (not value and not explicit_empty) or value in {
                MODEL_UNSET,
                MODEL_PENDING_DEPLOY,
                "未確定",
                "TBD",
                "TODO",
            }:
                raise Unresolved("design value is unresolved")
            if value_shape(row) == "projection" or schema_type != "string":
                value = typed_value(row, raw, schema)
            elif norm in {"json", "policy", "set"}:
                value = policy_json(value)
        if isinstance(value, str) and value.lstrip().startswith("{"):
            try:
                reference = policy_json(value)
            except ValueError:
                reference = None
            if is_reference(reference):
                value = reference
        if any(nodes(value)):
            value = self.confirmed_references(row, value)
        return self.resolve_json(value, norm)

    def confirmed_references(self, row, value):
        scope = scope_for(self.model.path)
        resolver = reference_resolver(self.model.values, scope, self.ctx.root)
        row_id = next((rid for rid, item in self.rows if item is row), None)
        context = (
            reference_context_for(
                self.model.values, row_id, row, value, "", self.ctx.root
            )
            if row_id is not None
            else None
        )
        results, diagnostics = document_references(
            value,
            resolver=resolver,
            scope=scope,
            property_name=row["property"],
            logical_id=self.spec.get(RESOURCE_LOGICAL_ID_KEY),
            context=context,
        )
        require_reference_diagnostics(
            [
                item
                for item in diagnostics
                if item["category"] not in {REFERENCE_PENDING_DEPLOY, REFERENCE_UNRESOLVED}
            ]
        )
        if (
            not self.ctx.import_mode
            and self.spec.get("resourceMode", "CREATE") == "CREATE"
            and self.kind in {"EC2.SecurityGroupIngress", "EC2.SecurityGroupEgress"}
            and row["property"]
            in {
                self.kind + ".GroupId",
                self.kind + ".SourceSecurityGroupId",
                self.kind + ".DestinationSecurityGroupId",
            }
            and is_reference(value)
        ):
            group = self.reference(value)
            if group.kind != "EC2.SecurityGroup":
                raise Unresolved("rule reference must identify a security group")
            return group.identity()
        for result in results.values():
            if result.status != "resolved":
                raise Unresolved(
                    result.reason or "Model reference requires a confirmed AWS value"
                )
        return project_references(value, lambda node: results[node].value)

    def resolve_json(self, value, norm="typed"):
        if is_reference(value):
            scope = scope_for(self.model.path)
            resolver = reference_resolver(self.model.values, scope, self.ctx.root)
            result = reference_value(resolver, scope, parse_model_reference(value))
            if result.status != "resolved":
                raise Unresolved(result.reason or "Model reference is unresolved")
            return result.value
        if isinstance(value, list):
            return [self.resolve_json(item, norm) for item in value]
        if not isinstance(value, dict):
            return value
        if value == {"Ref": "AWS::AccountId"}:
            return self.ctx.call("sts", "get_caller_identity")["Account"]
        if value == {"Ref": "AWS::Region"}:
            return self.ctx.target[AWS_REGION_KEY]
        if "Fn::GetAtt" in value or "Ref" in value:
            item = value.get("Fn::GetAtt", value.get("Ref"))
            logical = item[0] if isinstance(item, list) else item.split(".")[0]
            cfn_resource_identity = _imports_iac_values.cfn_resource_identity
            stack = (
                cfn_resource_identity(self.spec[CFN_LOGICAL_ID_KEY])[0]
                if CFN_LOGICAL_ID_KEY in self.spec
                else None
            )
            matches = []
            for path in model_paths(
                self.ctx.root,
                self.model.path.parent.parent.name,
                self.model.path.parent.name,
            ):
                for resource in self.ctx.model(path).resources:
                    if CFN_LOGICAL_ID_KEY in resource.spec:
                        matched = stack is not None and cfn_resource_identity(
                            resource.spec[CFN_LOGICAL_ID_KEY]
                        ) == (stack, logical)
                    else:
                        matched = False
                    if matched:
                        matches.append(resource)
            if len(matches) != 1:
                raise Unresolved("model logical reference is missing or ambiguous")
            resource = matches[0]
            return resource.identity("arn" if "Fn::GetAtt" in value else "id")
        if "Fn::Sub" in value:
            expression = value["Fn::Sub"]
            substitutions = {}
            if isinstance(expression, list):
                expression, substitutions = expression
                substitutions = self.resolve_json(substitutions, norm)
            # Partition is obtained from verified STS ARN, never inferred from region.
            caller = self.ctx.call("sts", "get_caller_identity")
            substitutions.update(
                {
                    "AWS::AccountId": caller["Account"],
                    "AWS::Region": self.ctx.target[AWS_REGION_KEY],
                    "AWS::Partition": caller["Arn"].split(":")[1],
                }
            )
            replace = _bind_framework_callback(
                _callback_Resource_resolve_json_replace, norm, self, substitutions
            )
            return re.sub(r"\$\{([^}]+)\}", replace, expression)
        if set(value) == {"Fn::Join"}:
            delimiter, parts = value["Fn::Join"]
            parts = self.resolve_json(parts, norm)
            if not isinstance(delimiter, str) or not isinstance(parts, list) or any(
                not isinstance(part, str) for part in parts
            ):
                raise Unresolved("Fn::Join requires confirmed string operands")
            return delimiter.join(parts)
        if "Fn::ImportValue" in value:
            name = self.resolve_json(value["Fn::ImportValue"], norm)
            if not isinstance(name, str) or not name:
                raise Unresolved("Export name must be a nonempty string")
            try:
                return self.ctx.once(
                    ("export", name),
                    _bind_framework_callback(
                        resolve_exports,
                        self.ctx.export_read,
                        {name},
                        boundary=self.ctx.export_boundary,
                    ),
                )[name]["Value"]
            except Blocked as error:
                raise Unresolved(str(error)) from None
        if any(key.startswith("Fn::") for key in value):
            raise Unresolved("unsupported design expression")
        return {key: self.resolve_json(item, norm) for key, item in value.items()}


def normalize(ctx, value, norm):
    if value == MISSING:
        return value
    if norm == "policy" and isinstance(value, list):
        return [normalize(ctx, item, norm) for item in value]
    if norm == "policy":
        return policy(value)
    if isinstance(value, list):
        result = [normalize(ctx, item, norm) for item in value]
        return sorted(result, key=stable) if norm == "set" else result
    if norm == "kms":
        if not isinstance(value, str) or not value:
            raise Unresolved("KMS reference is unresolved")
        return ctx.call("kms", "describe_key", KeyId=value)["KeyMetadata"]["KeyId"]
    if norm == "kms_arn":
        if not isinstance(value, str) or not any(
            re.fullmatch(pattern, value) for pattern in KMS_ARN_PATTERNS
        ):
            raise Unresolved("expected a full KMS key or alias ARN")
        return value
    if norm == "iam_role":
        if not isinstance(value, str) or not value:
            raise Unresolved("IAM role reference is unresolved")
        return (
            value
            if value.startswith("arn:")
            else ctx.call("iam", "get_role", RoleName=value)["Role"]["Arn"]
        )
    if norm == "dns":
        return value.rstrip(".").lower() if isinstance(value, str) else value
    if norm == "log_group_arn":
        return value.removesuffix(":*") if isinstance(value, str) else value
    if norm == "boolean":
        if type(value) is bool:
            return value
        if value in {"true", "false"}:
            return value == "true"
        raise Unresolved("invalid boolean")
    if norm == "number":
        if type(value) is bool:
            raise Unresolved("invalid number")
        return int(value)
    if norm in {"string", "protocol"}:
        text = str(value)
        return (
            {"6": "tcp", "17": "udp", "1": "icmp", "58": "icmpv6"}.get(text, text)
            if norm == "protocol"
            else text
        )
    if norm == "json" and isinstance(value, str):
        return policy_json(value)
    return value


def source(resource, rows):
    return [
        {"key": key, **resource.model.locations[key]}
        for rid, row in rows
        for field in ("value", "document", "valueShape")
        if (key := "desired.row." + rid + "." + field) in resource.model.locations
        and (field != "document" or "document" in row)
    ]


def compare_resource(ctx, resource, *, indexed_rows=None):
    results, failures = [], {}
    grouped = defaultdict(list)
    for rid, row in resource.rows:
        grouped[row["property"]].append((rid, row))
    create_rule = (
        resource.kind in {"EC2.SecurityGroupIngress", "EC2.SecurityGroupEgress"}
        and not ctx.import_mode
        and resource.spec.get("resourceMode", "CREATE") == "CREATE"
    )
    expected, actual, pending = {}, {}, {}
    parsed = []
    mapped_value = _imports_aws_mapping_compare.value
    mapping, property_map = ctx.comparison(resource.model.path.stem)
    outputs = (
        set().union(
            *(catalog_outputs(ROOT, ".".join(prop.split(".")[:2])) for prop in grouped)
        )
        if grouped
        else set()
    )
    for prop, rows in grouped.items():
        sensitive = resource.module.sensitive(prop) or SENSITIVE.search(prop.rsplit(".", 1)[-1])
        item = {
            "resource": resource.spec.get(RESOURCE_LOGICAL_ID_KEY, resource.number),
            "resourceType": resource.kind,
            "parent": resource.spec.get("parentReference"),
            "propertiesKey": prop,
            "modelKeys": ["desired.row." + rid + ".value" for rid, _ in rows],
            "source": source(resource, rows),
            "designValue": "[REDACTED]"
            if sensitive
            else redacted([row["value"] for _, row in rows]),
            "awsValue": None,
            "apis": [],
        }
        definition = property_map.get(prop)
        if definition is None:
            raise ValueError("missing AWS Compare Mapping: " + prop)
        field = definition.field
        rule_path = (
            resource.module.RULE_PATHS.get(prop.removeprefix(resource.kind + "."))
            if create_rule and mapping.getters[field.getter]["kind"] == "cloudcontrol"
            else None
        )
        if field.classification != "supported" and not rule_path:
            results.append(
                {**item, "status": field.classification, "reason": field.reason}
            )
            continue
        if sensitive and not resource.module.sensitive(prop):
            results.append({**item, "status": "sdk_unavailable", "reason": "sensitive field excluded"})
            continue
        if field.norm == "kms_arn":
            item["designValue"] = None
        start = len(ctx.trace)
        try:
            if rule_path:
                response = ctx.fetch(resource, "rule")
                value = select(response, rule_path)
            else:
                response, value = mapped_value(ctx, resource, mapping, definition, prop)
            returned_identifier = isinstance(value, str) and bool(value)
            if prop == "DataZone.Domain.DomainVersion" and (
                value is None or value == MISSING
            ):
                raise AcquisitionError(
                    "datazone.get_domain",
                    "GetDomain response does not confirm domainVersion",
                )
            if value == MISSING:
                value = field.copy_default()
            if resource.kind == "LakeFormation.Resource" and value == MISSING:
                results.append(
                    {
                        **item,
                        "status": "acquisition_failed"
                        if response.get("ListResourcesError")
                        else "sdk_unavailable",
                        "apis": ctx.trace[start:],
                        "reason": (
                            "ListResources failed: " + response["ListResourcesError"]
                            if response.get("ListResourcesError")
                            else "DescribeResource confirmed ResourceArn but omitted WithFederation"
                            if prop == "LakeFormation.Resource.WithFederation"
                            and isinstance(response.get("ResourceInfo"), dict)
                            and response["ResourceInfo"].get("ResourceArn")
                            == resource.value("ResourceArn", "arn")
                            else "DescribeResource did not return this attribute"
                        ),
                    }
                )
                continue
            if resource.kind == "KMS.Alias" and response.get("ParentMismatch"):
                parent = resource.parent()
                results.append(
                    {
                        **item,
                        "status": "difference",
                        "propertiesKey": "desired.resource."
                        + resource.number
                        + ".parentReference",
                        "designValue": parent.identity(),
                        "awsValue": response.get("TargetKeyId"),
                        "apis": ctx.trace[start:],
                        "reason": "alias belongs to a different KMS key",
                    }
                )
            if resource.kind == "Lambda.Function" and prop in {
                "Lambda.Function.Code.S3Bucket",
                "Lambda.Function.Code.S3Key",
            }:
                code = response.get("Code")
                configuration = response.get("Configuration")
                if isinstance(code, dict) and code.get("Error"):
                    raise AcquisitionError("lambda.GetFunction", "CodeRetrievalError")
                if (
                    not isinstance(configuration, dict)
                    or not configuration.get("FunctionName")
                    or not isinstance(code, dict)
                ):
                    raise AcquisitionError(
                        "lambda.GetFunction", "InvalidFunctionResponse"
                    )
                if "ResolvedS3Object" not in code:
                    results.append(
                        {
                            **item,
                            "status": "sdk_unavailable",
                            "apis": ctx.trace[start:],
                            "reason": "GetFunction did not return Code.ResolvedS3Object; the original S3 upload location cannot be recovered from Code.Location",
                        }
                    )
                    continue
                if (
                    not isinstance(code["ResolvedS3Object"], dict)
                    or not isinstance(value, str)
                    or not value
                    or value == MISSING
                ):
                    raise AcquisitionError(
                        "lambda.GetFunction", "InvalidFunctionResponse"
                    )
            tag_property = prop.removeprefix(resource.kind + ".")
            if tag_property in {
                "Tags[].Key",
                "Tags[].Value",
                "HostedZoneTags[].Key",
                "HostedZoneTags[].Value",
            } and isinstance(value, list):
                key_prop = prop.rsplit(".", 1)[0] + ".Key"
                if tag_property.endswith(".Key"):
                    keys = value
                else:
                    key_definition = property_map.get(key_prop)
                    if (
                        key_definition is None
                        or key_definition.field.classification != "supported"
                        or key_definition.field.getter != field.getter
                    ):
                        raise Unresolved(
                            "tag keys unavailable for CloudFormation tag comparison"
                        )
                    _, keys = mapped_value(
                        ctx, resource, mapping, key_definition, key_prop
                    )
                    if keys == MISSING:
                        keys = key_definition.field.copy_default()
                if not isinstance(keys, list) or len(keys) != len(value):
                    raise Unresolved("tag keys and values do not correspond")
                value = [
                    item
                    for key, item in zip(keys, value, strict=True)
                    if not (
                        isinstance(key, str) and key.startswith("aws:cloudformation:")
                    )
                ]
            elif (
                tag_property == "Tags" and isinstance(value, dict) and value != MISSING
            ):
                value = {
                    key: item
                    for key, item in value.items()
                    if not (
                        isinstance(key, str) and key.startswith("aws:cloudformation:")
                    )
                }
            elif tag_property == "Tags" and isinstance(value, list):
                value = [
                    tag
                    for tag in value
                    if not (
                        isinstance(tag, dict)
                        and isinstance(tag.get("Key"), str)
                        and tag["Key"].startswith("aws:cloudformation:")
                    )
                ]
            if prop in outputs:
                if value == MISSING:
                    raise Unresolved("generated identifier is absent from SDK response")
                results.append(
                    {
                        **item,
                        "status": "identifier",
                        "awsValue": redacted(value),
                        **(
                            {"observationKey": f"observed.row.{rows[0][0]}.value"}
                            if returned_identifier
                            and definition.source == "aws"
                            and resource.spec.get("resourceMode", "CREATE") == "CREATE"
                            and len(rows) == 1
                            and not resource.module.sensitive(prop)
                            else {}
                        ),
                        "apis": ctx.trace[start:],
                        "reason": "resource identifier; not a desired configuration value",
                    }
                )
                if (
                    create_rule
                    and resource.kind + ".Description" not in grouped
                    and response.get("Description") is not None
                ):
                    results.append(
                        {
                            **item,
                            "propertiesKey": resource.kind + ".Description",
                            "modelKeys": [],
                            "source": [],
                            "status": "difference",
                            "designValue": None,
                            "awsValue": redacted(response["Description"]),
                            "apis": ctx.trace[start:],
                        }
                    )
                continue
            if field.norm == "kms_arn":
                try:
                    value = normalize(ctx, value, field.norm)
                except Unresolved as error:
                    results.append(
                        {
                            **item,
                            "status": "sdk_unavailable",
                            "reason": "AWS response: " + str(error),
                            "apis": ctx.trace[start:],
                        }
                    )
                    continue
                if value != MISSING and not resource.module.sensitive(prop):
                    item["awsValue"] = redacted(value)
            values = [
                normalize(ctx, resource.parse(row, field.norm), field.norm)
                for _, row in rows
            ]
            if prop in {"Scheduler.Schedule.StartDate", "Scheduler.Schedule.EndDate"}:
                values = [resource.module.normalize_date(item) for item in values]
            parsed.extend(
                (rid, prop, val, row.get("comment", ""), value_shape(row))
                for (rid, row), val in zip(rows, values, strict=False)
            )
            project(
                actual,
                prop,
                value if field.norm == "kms_arn" else normalize(ctx, value, field.norm),
            )
            pending[prop] = {
                **item,
                "apis": ctx.trace[start:],
                "normalization": field.norm,
            }
        except AcquisitionError as error:
            key = error.request or (error.api, error.code, resource.number)
            failure = failures.setdefault(
                key,
                {
                    **item,
                    "status": error.status,
                    "reason": error.code,
                    **aws_failure_fields(error),
                    "propertiesKey": None,
                    "affectedKeys": [],
                    "scope": "selected properties using this request",
                    "apis": ctx.trace[start:] or [{"api": error.api}],
                    "source": [],
                    "modelKeys": [],
                },
            )
            failure["failureId"] = hashlib.sha256(
                stable(key).encode("utf-8")
            ).hexdigest()
            failure["designValue"] = None
            failure.setdefault("designValues", {})[prop] = item["designValue"]
            failure["affectedKeys"].append(prop)
            failure["source"].extend(item["source"])
            failure["modelKeys"].extend(item["modelKeys"])
        except (Unresolved, ValueError, KeyError, TypeError) as error:
            results.append(
                {
                    **item,
                    "status": "design_unresolved",
                    "reason": str(error)
                    if isinstance(error, Unresolved)
                    else "invalid design or SDK value",
                    "apis": ctx.trace[start:],
                }
            )
    # Restore catalog row order; grouping by property above must never reorder arrays.
    parsed.sort(key=lambda row: row[0])
    conflicts = projection_conflicts(resource.rows)
    unresolved = {}
    for rid, prop, value, _, shape in parsed:
        setting = re.sub(
            r"\[(?:\d*)\]", "", prop.removeprefix(resource.kind + ".").split(".", 1)[0]
        )
        try:
            if prop in conflicts or setting in unresolved:
                continue
            if shape == "projection":
                project(expected, prop, value)
            else:
                put_row(expected, (indexed_rows or {}).get(rid, prop), value)
        except Unresolved as error:
            unresolved.setdefault(setting, str(error))
    expected, actual = canonical(expected), canonical(actual)
    for prop, item in pending.items():
        setting = re.sub(
            r"\[(?:\d*)\]", "", prop.removeprefix(resource.kind + ".").split(".", 1)[0]
        )
        if prop in conflicts or setting in unresolved:
            results.append(
                {
                    **item,
                    "status": "design_unresolved",
                    "reason": conflicts.get(prop, unresolved.get(setting)),
                }
            )
            continue
        desired, aws = select(expected, prop), select(actual, prop)
        profile = (
            re.fullmatch(
                r"arn:[a-z0-9-]+:iam::([0-9]{12}):instance-profile/(?:[A-Za-z0-9+=,.@_-]+/)*([A-Za-z0-9+=,.@_-]+)",
                aws,
            )
            if prop == "EC2.Instance.IamInstanceProfile" and isinstance(aws, str)
            else None
        )
        equivalent_profile = bool(
            profile
            and profile.group(1) == execution_account(ctx.target)
            and desired == profile.group(2)
        )
        equivalent_secret_type = (
            prop == "SecretsManager.Secret.Type"
            and desired == "Other type of secret"
            and aws == MISSING
        )
        # Never reveal variable plaintext; retain equality diagnostics only.
        hidden = resource.module.sensitive(prop)
        results.append(
            {
                **item,
                "status": "match"
                if equivalent_profile
                or equivalent_secret_type
                or stable(desired) == stable(aws)
                else "difference",
                "designValue": "[REDACTED]" if hidden else redacted(desired),
                "awsValue": "[REDACTED]" if hidden else redacted(aws),
            }
        )
    return results + list(failures.values())


def targets(root, environment=None, selector=None, all_targets=False):
    resolver = _imports_project_targets
    topology = json.loads((root / PROJECT_FILENAME).read_text(encoding="utf-8"))
    found = []
    seen = set()
    for entry in topology["targets"]:
        name = entry.get("alias", entry[AWS_ACCOUNT_ID_KEY])
        if not all_targets and (
            entry["environment"] != environment or name != selector
        ):
            continue
        key = (entry["environment"], name)
        if (
            key in seen
            or Path(entry["environment"]).name != entry["environment"]
            or entry["environment"] in {".", "..", ""}
        ):
            raise ValueError("duplicate or unsafe topology target")
        seen.add(key)
        target = resolver.load_target(
            root,
            entry["environment"],
            alias=entry.get("alias"),
            account_id=None if "alias" in entry else name,
        )
        target.update(environment=entry["environment"], directory=name)
        found.append(target)
    if not found:
        raise ValueError("no matching topology target")
    return found


def inventory(root, selected_targets, services=None):
    requested = set(services or ())
    found = []
    for target in selected_targets:
        _ = root / "model" / target["environment"] / target["directory"]
        paths = model_paths(root, target["environment"], target["directory"])
        if requested:
            paths = [path for path in paths if path.stem in requested]
        if not paths:
            raise ValueError("no service entrance models for target")
        missing = requested - {path.stem for path in paths}
        if missing:
            raise ValueError(
                "service entrance models are missing for target: "
                + ", ".join(sorted(missing))
            )
        for path in paths:
            found.append((target, path))
    return found


@task_read_scope
@input_scope
def coverage(root, items):
    counts, stack_counts, types, keys, models, problems, details = (
        Counter(),
        Counter(),
        set(),
        set(),
        set(),
        [],
        [],
    )
    adapter_types, comparison_types = {}, {}
    for target, path in items:
        service = path.stem
        models.add((target["environment"], target["directory"], service))
        try:
            if service == "cloudformation-stacks":
                property_map, resource_types = {}, (service_module(service).STACK_TYPE,)
            else:
                comparison = _imports_aws_mapping_compare.comparison
                mapping, property_map = comparison(ROOT, service)
                adapter_types[service] = sorted(mapping.adapter_resource_types)
                resource_types = {".".join(key.split(".")[:2]) for key in property_map}
            comparison_types[service] = sorted(resource_types)
            values = properties(read_model(path))
            for _, resource in entries(values, "desired.resource."):
                types.add((service, resource[RESOURCE_TYPE_KEY]))
                if resource[RESOURCE_TYPE_KEY] not in resource_types:
                    problems.append(
                        {
                            "service": service,
                            "resourceType": resource[RESOURCE_TYPE_KEY],
                            "reason": "unimplemented resource type",
                        }
                    )
            for _, row in entries(values, "desired.row."):
                prop = row["property"]
                rt = ".".join(prop.split(".")[:2])
                types.add((service, rt))
                if (service, prop) in keys:
                    continue
                keys.add((service, prop))
                definition = property_map.get(prop)
                field = definition.field if definition else None
                classification = field.classification if field else "unimplemented"
                counts[classification] += 1
                details.append(
                    {
                        "service": service,
                        "resourceType": rt,
                        "propertiesKey": prop,
                        "classification": classification,
                        "getter": field.getter if field else None,
                        "responsePath": field.path if field else None,
                        "reason": field.reason if field else "no mapping",
                    }
                )
                if (
                    not field
                    or rt not in resource_types
                    or (field.classification == "supported" and not field.getter)
                ):
                    problems.append(details[-1])
                if prop[len(rt) + 1 :] not in selected_properties(
                    ROOT, rt
                ) and not prop.endswith((".Name", ".Region")):
                    problems.append({**details[-1], "reason": "key is outside catalog"})
            if service == "cloudformation-stacks":
                for key in values:
                    if key.startswith("desired."):
                        classification = service_module(service).classify(key)
                        stack_counts[classification] += 1
                        if classification == "unimplemented":
                            problems.append({"service": service, "key": key})
        except (OSError, ValueError, KeyError) as error:
            problems.append({"service": service, "reason": str(error)})
    return {
        "status": "incomplete" if problems else "coverage_complete",
        "services": sorted({s for _, _, s in models}),
        "modelCount": len(models),
        "resourceTypeCount": len(types),
        "keyCount": len(keys),
        "classifications": dict(counts),
        "stackFieldCounts": dict(stack_counts),
        "adapterResourceTypes": adapter_types,
        "comparisonResourceTypes": comparison_types,
        "mappings": sorted(details, key=lambda x: (x["service"], x["propertiesKey"])),
        "problems": problems,
    }


def summarize(results):
    merged, grouped = [], {}
    for item in results:
        if item["status"] == "acquisition_failed" and item.get("failureId"):
            key = (item.get("environment"), item.get("target"), item["failureId"])
            if key not in grouped:
                grouped[key] = dict(
                    item, resource=None, propertiesKey=None, affectedResources=[]
                )
                merged.append(grouped[key])
            group = grouped[key]
            group["affectedResources"].append(
                {
                    "service": item.get("service"),
                    "resource": item["resource"],
                    "keys": item["affectedKeys"],
                    "source": item["source"],
                    "designValues": item.get("designValues", {}),
                }
            )
            group["affectedKeys"] = sorted(
                set(group["affectedKeys"]) | set(item["affectedKeys"])
            )
            group["scope"] = "selected resources/keys sharing one failed SDK request"
        else:
            merged.append(item)
    results = merged
    counts = Counter(item["status"] for item in results)
    incomplete = set(counts) - {
        "match",
        "difference",
        "identifier",
        "local_metadata",
        "resource_missing",
    }
    state = (
        "incomplete"
        if incomplete or not results
        else "different"
        if counts["difference"] or counts["resource_missing"]
        else "matched"
    )
    return {
        "status": state,
        "exitCode": {"matched": 0, "different": 1, "incomplete": 2}[state],
        "counts": dict(counts),
        "results": results,
    }


@task_read_scope
@input_scope
def run(root, items, profile=None, session_factory=None, *, create_only=False):
    # Reject every configured-profile conflict before any AWS retrieval.
    selected_profiles = [select_profile(target, profile) for target, _ in items]
    for target, _ in items:
        execution_account(target)
    selected_resources = {}
    if create_only:
        for _, path in items:
            selected_resources[path] = {
                number
                for number, spec in entries(
                    properties(read_model(path)), "desired.resource."
                )
                if spec.get("resourceMode", "CREATE") == "CREATE"
            }
    comparison = _imports_aws_mapping_compare.comparison
    for service in sorted(
        {path.stem for _, path in items if not create_only or selected_resources[path]}
        - {"cloudformation-stacks"}
    ):
        comparison(ROOT, service)  # Validate all Mapping inputs before AWS retrieval.
    for _, path in items:
        if path.stem != "cloudformation-stacks" and (
            not create_only or selected_resources[path]
        ):
            _, definitions = comparison(ROOT, path.stem)
            for rid, row in entries(properties(read_model(path)), "desired.row."):
                if create_only and not any(
                    row_has_resource_prefix(rid, number)
                    for number in selected_resources[path]
                ):
                    continue
                if row["property"] not in definitions:
                    raise ValueError("missing AWS Compare Mapping: " + row["property"])
    contexts, results = {}, []
    for (target, path), selected in zip(items, selected_profiles, strict=True):
        prefix = {
            "environment": target["environment"],
            "target": target["directory"],
            "service": path.stem,
        }
        if create_only and not selected_resources[path]:
            results.append(
                {
                    **prefix,
                    "resource": None,
                    "propertiesKey": None,
                    "status": "local_metadata",
                    "reason": "no CREATE Resources selected",
                    "apis": [],
                }
            )
            continue
        connection = (target["environment"], target["directory"])
        if connection not in contexts:
            try:
                session = (
                    session_factory(
                        profile_name=selected, region_name=target[AWS_REGION_KEY]
                    )
                    if session_factory
                    else None
                )
                connection_target = dict(target)
                if selected is not None:
                    connection_target["awsProfile"] = selected
                ctx = Context(root, connection_target, session)
                ctx.services = {p.stem for t, p in items if (t["environment"], t["directory"]) == connection}
                ctx.verify()
                contexts[connection] = ctx
            except Exception as error:
                contexts[connection] = error
        ctx = contexts[connection]
        if isinstance(ctx, Exception):
            results.append(
                {
                    **prefix,
                    "resource": None,
                    "propertiesKey": None,
                    "status": "acquisition_failed",
                    "reason": ctx.code
                    if isinstance(ctx, (AcquisitionError, IdentityError))
                    else type(ctx).__name__,
                    **aws_failure_fields(ctx),
                    "affectedKeys": [
                        row["property"]
                        for _, row in entries(
                            properties(read_model(path)), "desired.row."
                        )
                    ],
                    "scope": "entire service; account/credentials were not verified",
                    "apis": [{"api": "sts.get_caller_identity"}],
                }
            )
            continue
        try:
            model = ctx.model(path)
            values = (
                service_module(path.stem).compare(ctx, model)
                if path.stem == "cloudformation-stacks"
                else [
                    item
                    for resource in model.resources
                    if not create_only or resource.number in selected_resources[path]
                    for item in compare_resource(ctx, resource)
                ]
            )
            results.extend({**prefix, **item} for item in values)
        except (OSError, ValueError, KeyError, AcquisitionError) as error:
            results.append(
                {
                    **prefix,
                    "resource": None,
                    "propertiesKey": None,
                    "status": "design_unresolved",
                    "reason": error.code
                    if isinstance(error, AcquisitionError)
                    else "invalid model or SDK response",
                    **(
                        aws_failure_fields(error)
                        if isinstance(error, AcquisitionError)
                        else {}
                    ),
                    "apis": [],
                }
            )
    return summarize(results)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="Repository holding project.json and authoritative model",
    )
    parser.add_argument("--environment")
    parser.add_argument(
        "--target", help="Confirmed alias, or account ID for a target without alias"
    )
    parser.add_argument(
        "--service", action="append", default=[], help="Exact service ID (repeatable)"
    )
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--profile")
    parser.add_argument(
        "--create-only",
        action="store_true",
        help="compare existing CREATE Resources only",
    )
    parser.add_argument(
        "--coverage",
        action="store_true",
        help="Offline key coverage; never invokes AWS CLI",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional JSON result outside model; stdout otherwise",
    )
    args = parser.parse_args(argv)
    if args.all == bool(args.environment or args.target or args.service) or (
        not args.all and not all((args.environment, args.target, args.service))
    ):
        parser.error(
            "use --all alone, or specify --environment, --target and --service together"
        )
    try:
        root = args.root.resolve()
        items = inventory(
            root, targets(root, args.environment, args.target, args.all), args.service
        )
        if args.create_only and any(
            path.stem == "cloudformation-stacks" for _, path in items
        ):
            raise ValueError("CREATE-only pull does not support cloudformation-stacks")
        result = (
            coverage(root, items)
            if args.coverage
            else run(root, items, args.profile, create_only=args.create_only)
        )
        code = (2 if result["problems"] else 0) if args.coverage else result["exitCode"]
    except Exception as error:
        result, code = (
            {
                "status": "incomplete",
                "reason": str(error)
                if type(error) in (ValueError, InputValidationError, IdentityError)
                else type(error).__name__,
            },
            2,
        )
    text = (
        json.dumps(result, ensure_ascii=False, indent=2, default=str, allow_nan=False)
        + "\n"
    )
    if args.output:
        output = args.output.resolve()
        if output.is_relative_to(root) or output.suffix != ".json":
            parser.error("--output must be a .json file outside the repository")
        output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
