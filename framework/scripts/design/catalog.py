"""Design catalogs: retain CFn schemas and add pinned API design contracts."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import json_intrinsics as _imports_json_intrinsics
import utils.aws_catalogs as _imports_utils_aws_catalogs
import utils.aws_mappings as _imports_utils_aws_mappings
import utils.aws_schemas as _imports_utils_aws_schemas
import utils.cloudformation.schema as _dependency_cloudformation_schema
from contracts.model import MODEL_PENDING_DEPLOY
from model.reference_nodes import is_reference, parse
from services.macie.design import MACIE_JOB as MACIE_JOB
from services.macie.display import job_errors, job_rule_inputs
from services.quicksight.design import QUICKSIGHT_GROUP as QUICKSIGHT_GROUP
from services.route53.display import (
    ALIAS_ZONE_PROPERTY,
    RECORD_PROPERTY,
    endpoint_dns_operand,
)
from utils.cloudformation.schema import (
    CloudFormationSchemaCatalog,
    object_property_schemas,
)
from utils.input_cache import input_select, input_text, memoized
from utils.json_format import strict_json
from utils.property_path import definition_path


@memoized
def design_material_files(root: Path) -> list[Path]:
    definition_root = _imports_utils_aws_mappings.definition_root
    root = definition_root(root)
    return sorted(
        [
            *_dependency_cloudformation_schema.material_files(root),
            *input_select(root / "framework/materials/api", "*.properties"),
        ]
    )


def property_paths_with_parents(paths: set[str]) -> set[str]:
    """Include each dotted ancestor and array container without changing inputs."""
    present = set()
    for path in paths:
        path = definition_path(path)
        while path:
            present.update((path, path.removesuffix("[]")))
            path = path.rpartition(".")[0]
    return present


def _project_item(node, value):
    """None diagnostics means the caller still needs to validate a concrete value."""
    if not _imports_json_intrinsics.intrinsic(value):
        return value, None
    projected = _imports_json_intrinsics.project_document(value)
    if projected != MODEL_PENDING_DEPLOY and not _imports_json_intrinsics.intrinsic(
        projected
    ):
        return projected, None
    actual = _imports_json_intrinsics.result_type(value)
    expected = node.get("type")
    allowed = expected if isinstance(expected, list) else [expected]
    if actual == "integer" and "number" in allowed:
        return value, []
    if actual and expected and actual not in allowed:
        return value, [f"must be {expected}"]
    # Projection owns unresolved diagnostics. No literal constraints are proven yet.
    return value, []


class DesignSchemaCatalog(CloudFormationSchemaCatalog):
    def __init__(self, root: Path, *, definitions=None) -> None:
        ApiSchemas = _imports_utils_aws_schemas.ApiSchemas
        super().__init__(root, definitions=definitions)
        self.api_schemas = ApiSchemas(self.definitions)

    def schema(self, resource_type: str) -> dict:
        if resource_type in self.api_schemas:
            schema = self.api_schemas[resource_type]
            if formal := schema.get("cloudFormationType"):
                provider = super().schema(formal)
                # Keep API Model identity fields alongside formal CFn output semantics.
                return {
                    **schema,
                    **{
                        key: provider[key]
                        for key in ("readOnlyProperties", "primaryIdentifier")
                    },
                }
            return schema
        return super().schema(resource_type)

    def cloudformation_type(self, resource_type: str) -> str:
        if resource_type in self.api_schemas:
            formal = self.api_schemas[resource_type].get("cloudFormationType")
            if not formal:
                raise ValueError(
                    f"{resource_type}: CloudFormation unsupported; implementation remains incomplete if this resource is in scope"
                )
            return super().schema(formal)["typeName"]
        return super().schema(resource_type)["typeName"]

    def required_design_properties(self, resource_type: str) -> set[str]:
        return self.required_properties(resource_type) & selected_properties(
            self.root, resource_type
        )

    def literal_errors(
        self, resource_type: str, property_path: str, raw_value: str
    ) -> list[str]:
        if raw_value.lstrip().startswith("{"):
            alias_zone = f"{resource_type}.{property_path}" == ALIAS_ZONE_PROPERTY
            try:
                value = strict_json(raw_value) if alias_zone else json.loads(raw_value)
            except ValueError:
                value = None
            if is_reference(value):
                parse(value)
                return []  # Resolved attribute types are checked by the Model reference validator.
            if alias_zone and endpoint_dns_operand(value, field_index=0) is not None:
                return []  # The expression text is not the Hosted Zone ID.
        if resource_type not in self.api_schemas:
            return super().literal_errors(resource_type, property_path, raw_value)
        node = self.property_schema(resource_type, property_path)
        try:
            value = raw_value if node.get("type") == "string" else json.loads(raw_value)
        except ValueError:
            return [f"{property_path}: must be {node.get('type')}"]
        return self.api_value_errors(resource_type, node, value, property_path)

    def typed_literal_errors(self, resource_type, property_path, value):
        if is_reference(value):
            parse(value)
            return []
        if _imports_json_intrinsics.intrinsic(value):
            node = self.property_schema(resource_type, property_path)
            value, errors = _project_item(node, value)
            if errors is not None:
                return errors
        return super().typed_literal_errors(resource_type, property_path, value)

    def _item_errors(self, node, value, resource_type, property_path):
        if is_reference(value):
            parse(value)
            return []
        if (
            f"{resource_type}.{property_path}" == RECORD_PROPERTY + "[]"
            and node.get("type") == "string"
            and endpoint_dns_operand(value) is not None
        ):
            return []  # The Model reference validator checks the producer.
        value, errors = _project_item(node, value)
        if errors is not None:
            return errors
        return super()._item_errors(node, value, resource_type, property_path)

    def api_value_errors(
        self, resource_type: str, node: dict, value, path: str
    ) -> list[str]:
        """Validate the JSON Schema subset used by the pinned API snapshot."""
        node = self._resolve(self.schema(resource_type), node)
        value, errors = _project_item(node, value)
        if errors is not None:
            return [f"{path}: {error}" for error in errors]
        expected = node.get("type")
        if is_reference(value):
            parse(value)
            return []  # This structural layer has no producer scope; do not guess its type.
        types = {
            "string": str,
            "integer": int,
            "boolean": bool,
            "array": list,
            "object": dict,
        }
        if expected and type(value) is not types[expected]:
            return [f"{path}: must be {expected}"]
        errors = []
        if "enum" in node and value not in node["enum"]:
            errors.append(f"{path}: must be one of {node['enum']}")
        if (
            "oneOf" in node
            and sum(
                not self.api_value_errors(resource_type, branch, value, path)
                for branch in node["oneOf"]
            )
            != 1
        ):
            errors.append(f"{path}: must satisfy exactly one alternative")
        if isinstance(value, str):
            if (
                path in self.schema(resource_type)["properties"]
                and value.lower()
                in {"n/a", "none", "not-used", "not used", "unset", "unused", "未使用"}
                and value not in node.get("enum", [])
            ):
                errors.append(
                    f"{path}: omit unused optional properties instead of sentinel values"
                )
            if "pattern" in node and re.search(node["pattern"], value) is None:
                errors.append(f"{path}: must match {node['pattern']}")
            bounds = ("minLength", "maxLength", len(value))
        elif isinstance(value, list):
            bounds = ("minItems", "maxItems", len(value))
            for index, item in enumerate(value):
                errors.extend(
                    self.api_value_errors(
                        resource_type, node["items"], item, f"{path}[{index}]"
                    )
                )
        elif isinstance(value, dict):
            bounds = ("minProperties", "maxProperties", len(value))
            for key in node.get("required", []):
                if key not in value:
                    errors.append(f"{path}.{key}: required property missing")
            for key, item in value.items():
                if "propertyNames" in node:
                    errors.extend(
                        self.api_value_errors(
                            resource_type, node["propertyNames"], key, f"{path} key"
                        )
                    )
                for child in object_property_schemas(node, key):
                    if child is False:
                        errors.append(f"{path}.{key}: unknown property")
                    elif isinstance(child, dict):
                        errors.extend(
                            self.api_value_errors(
                                resource_type, child, item, f"{path}.{key}"
                            )
                        )
        else:
            bounds = ("minimum", "maximum", value)
        lower, upper, size = bounds
        if lower in node and size < node[lower]:
            errors.append(f"{path}: {lower} must be >= {node[lower]}")
        if upper in node and size > node[upper]:
            errors.append(f"{path}: {upper} must be <= {node[upper]}")
        return errors

    job_errors = job_errors
    job_rule_inputs = job_rule_inputs


@memoized
def selected_properties(root: Path, resource_type: str) -> set[str]:
    catalogs_for = _imports_utils_aws_catalogs.catalogs_for
    return set(catalogs_for(root).selected(resource_type))


def api_snapshot_errors(root: Path, *, catalog=None) -> list[str]:
    definition_root = _imports_utils_aws_mappings.definition_root
    root = definition_root(root)
    directory = root / "framework/materials/api"
    files = sorted(input_select(directory, "*"))
    try:
        catalog = catalog or DesignSchemaCatalog(root)
        expected_files = {
            "Macie_ClassificationJob.json",
            "Macie_ClassificationJob.properties",
            "QuickSight_Group.json",
            "QuickSight_Group.properties",
        }
        if {path.name for path in files} != expected_files:
            return ["API design catalog files differ from the registered API snapshots"]
        if input_text(
            root / "framework/materials/api-catalog.sha256", encoding="utf-8"
        ) != _dependency_cloudformation_schema.manifest_text(root, files):
            return ["API design catalog checksum mismatch"]

        schema = catalog.schema(MACIE_JOB)
        source = schema["source"]
        if (
            schema["resourceType"] != MACIE_JOB
            or schema["cloudFormationType"] is not None
        ):
            return [
                "Macie Job must be an API design type without a CloudFormation type"
            ]
        if catalog.canonical_type(MACIE_JOB) in catalog.resource_types:
            return [
                "Macie Job API and CloudFormation catalogs overlap; explicit migration required"
            ]
        if (
            source["operation"] != "CreateClassificationJob"
            or source["apiVersion"] != "2020-01-01"
            or not re.fullmatch(r"[0-9a-f]{64}", source["modelSha256"])
        ):
            return ["invalid Macie API snapshot provenance"]
        if (
            schema["identifierOutputs"] != ["jobId"]
            or {"clientToken", "jobArn"} & schema["properties"].keys()
        ):
            return [
                "Macie catalog must separate jobId from runtime token and generated ARN"
            ]
        selected = input_text(
            directory / "Macie_ClassificationJob.properties", encoding="utf-8"
        ).splitlines()
        expected = [
            f"{MACIE_JOB}.{key}=" + ("IDENTIFIER_OUTPUT" if key == "jobId" else "")
            for key in sorted(schema["properties"])
        ]
        if len(selected) != len(expected) or set(selected) != set(expected):
            return ["Macie API selection list does not match its design schema"]
        for key in schema["properties"]:
            catalog.property_schema(MACIE_JOB, key)

        schema = catalog.schema(QUICKSIGHT_GROUP)
        source = schema["source"]
        expected_properties = {
            "AwsAccountId": {
                "type": "string",
                "minLength": 12,
                "maxLength": 12,
                "pattern": r"^[0-9]{12}$",
            },
            "Namespace": {
                "type": "string",
                "maxLength": 64,
                "pattern": r"^[a-zA-Z0-9._-]*$",
            },
            "GroupName": {
                "type": "string",
                "minLength": 1,
                "pattern": r"[\u0020-\u00FF]+",
            },
            "Description": {"type": "string", "minLength": 1, "maxLength": 512},
            "Arn": {"type": "string"},
            "PrincipalId": {"type": "string"},
        }
        if (
            schema["resourceType"] != QUICKSIGHT_GROUP
            or schema["cloudFormationType"] != "AWS::QuickSight::Group"
            or catalog.cloudformation_type(QUICKSIGHT_GROUP) != "AWS::QuickSight::Group"
        ):
            return ["QuickSight Group must resolve to its formal CloudFormation type"]
        if schema["identityProperties"] != ["AwsAccountId", "Namespace", "GroupName"]:
            return [
                "QuickSight Group identity must be AwsAccountId + Namespace + GroupName"
            ]
        if (
            schema["properties"] != expected_properties
            or schema["required"] != ["AwsAccountId", "Namespace", "GroupName"]
            or schema["additionalProperties"] is not False
        ):
            return [
                "QuickSight Group schema differs from the official API fields and constraints"
            ]
        if schema["identifierOutputs"] != ["Arn", "PrincipalId"]:
            return ["QuickSight Group identifier outputs must be Arn and PrincipalId"]
        if (
            source["operation"] != "CreateGroup"
            or source["readOperations"] != ["ListGroups", "DescribeGroup"]
            or source["updateOperation"] != "UpdateGroup"
            or source["deleteOperation"] != "DeleteGroup"
            or source["apiVersion"] != "2018-04-01"
            or source["modelSha256"]
            != "2c2fe286859ba2014551f49f60fc4ab3be90df17ae2632472b7912c14b774175"
        ):
            return [
                "QuickSight Group lifecycle, discovery, or source provenance is incomplete"
            ]
        selected = input_text(
            directory / "QuickSight_Group.properties", encoding="utf-8"
        ).splitlines()
        expected = [
            "QuickSight.Group.AwsAccountId=",
            "QuickSight.Group.Namespace=",
            "QuickSight.Group.GroupName=",
            "QuickSight.Group.Description=",
            "QuickSight.Group.Arn=IDENTIFIER_OUTPUT",
            "QuickSight.Group.PrincipalId=IDENTIFIER_OUTPUT",
        ]
        if selected != expected:
            return [
                "QuickSight Group selection list or display order differs from its design schema"
            ]
        for key in schema["properties"]:
            catalog.property_schema(QUICKSIGHT_GROUP, key)
    except (OSError, KeyError, ValueError, TypeError) as error:
        return [f"API design snapshot cannot be loaded: {error}"]
    return []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--repository-root", type=Path, default=Path(__file__).resolve().parents[3]
    )
    parser.add_argument("--write-lock", action="store_true")
    parser.add_argument(
        "--cloudformation-type",
        nargs="+",
        help="Resolve a selected design type; reject API-only and unknown types",
    )
    args = parser.parse_args()
    if args.write_lock:
        files = sorted(
            input_select(args.repository_root / "framework/materials/api", "*")
        )
        (args.repository_root / "framework/materials/api-catalog.sha256").write_text(
            _dependency_cloudformation_schema.manifest_text(
                args.repository_root, files
            ),
            encoding="utf-8",
        )
    try:
        catalog = DesignSchemaCatalog(args.repository_root)
        errors = api_snapshot_errors(args.repository_root, catalog=catalog)
    except (OSError, KeyError, ValueError, TypeError) as error:
        errors = [f"API design snapshot cannot be loaded: {error}"]
    if not errors and args.cloudformation_type:
        multiple = len(args.cloudformation_type) > 1
        for resource_type in args.cloudformation_type:
            try:
                resolved = catalog.cloudformation_type(resource_type)
                print(f"{resource_type}: {resolved}" if multiple else resolved)
            except (KeyError, ValueError) as error:
                message = str(error)
                errors.append(
                    f"{resource_type}: {message}"
                    if multiple and resource_type not in message
                    else message
                )
    print("API design catalog: " + ("FAIL" if errors else "PASS"))
    for error in errors:
        print(f"- {error}")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
