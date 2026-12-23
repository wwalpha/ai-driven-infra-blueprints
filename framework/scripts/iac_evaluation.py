"""Local expression evaluation over supplied inputs and bounded lookups.

Symbol and stack output lookups may load tracked local inputs.
AWS/deploy mode deliberately retains its existing narrower evaluation contract.
"""

import re
from functools import partial as _bind_framework_callback

from contracts.model import (
    CFN_LOGICAL_ID_KEY,
    MODEL_PENDING_DEPLOY,
    MODEL_UNSET,
    RESOURCE_TYPE_KEY,
)
from services.reference_engine import REFERENCES
from services.registry import REGISTRY
from utils.cloudformation.format import intrinsic_shape_error
from utils.cloudformation.inputs import Blocked, resolve_value
from utils.comparison_rows import MISSING, select
from utils.iac_values import Expression, ResourceReference, cfn_resource_identity


def _callback_Evaluation_evaluate_replace(
    resolved, seen, self, stack, substitutions, /, match
):
    key = match.group(1)
    if key.startswith("!"):
        return "${" + key[1:] + "}"
    if key in substitutions:
        child = self.evaluate(stack, substitutions[key], seen)
    else:
        child = self.evaluate(
            stack, {"Fn::GetAtt": key} if "." in key else {"Ref": key}, seen
        )
    child = self.substitution(stack, child, seen)
    resolved[key] = child
    return child if isinstance(child, str) else match.group(0)


class ParameterValue(str):
    """A scalar from an active Ref, retained only for local handoff comparison."""

    def __new__(cls, value, stack, key):
        result = super().__new__(cls, value)
        result.stack, result.key = stack, key
        return result


class Evaluation:
    def __init__(
        self,
        stack_inputs,
        resources,
        property_schema,
        symbol,
        import_value,
        local_comparison,
        resource_schema,
        defer_select=None,
        *,
        get_stack_output=None,
    ):
        self.stack_inputs, self.resources = stack_inputs, resources
        self.property_schema, self.symbol, self.import_value = (
            property_schema,
            symbol,
            import_value,
        )
        self.local_comparison = local_comparison
        self.resource_schema = resource_schema
        self.defer_select = defer_select
        self.get_stack_output = get_stack_output

    def symbolic_schema(self, value, *, element=False):
        if isinstance(value, ResourceReference):
            service, identity = value["$resource"]
            kind = self.resources[service][identity][RESOURCE_TYPE_KEY]
            if (
                REFERENCES.return_type(kind, value["$attribute"]) is not None
                and not element
            ):
                return {"type": REFERENCES.return_type(kind, value["$attribute"])}
            if not element and (
                value["$attribute"] == REFERENCES.ref_attribute(kind)
                or REFERENCES.arn_shape(kind) is not None
                and value["$attribute"] == REFERENCES.formal_attribute(kind, "Arn")
            ):
                return {"type": "string"}
            return self.property_schema(
                kind, value["$attribute"] + ("[]" if element else "")
            )
        if isinstance(value, Expression):
            if value.operation == "Select":
                node = self.symbolic_schema(value.operands[1], element=True)
                return node.get("items", {}) if element else node
            if value.operation == "Split":
                return (
                    {"type": "string"} if element else {"type": "array", "minItems": 1}
                )
            if value.operation in {"Join", "Sub"} and not element:
                return {"type": "string"}
        return {}

    def selected_arn_attribute(self, items, index):
        """Only opted-in ARN paths whose components cannot contain slashes qualify."""
        if not isinstance(items, Expression) or items.operation != "Split":
            return None
        delimiter, source = items.operands
        if delimiter != "/" or not isinstance(source, ResourceReference):
            return None
        service, identity = source["$resource"]
        kind = self.resources[service][identity][RESOURCE_TYPE_KEY]
        shape = REFERENCES.arn_shape(kind)
        if not shape or source["$attribute"] != REFERENCES.formal_attribute(kind, "Arn"):
            return None
        field = REGISTRY.comparison_contract(kind).arn_path_attribute
        fields, template, patterns = shape
        if not field or isinstance(fields, str) or field not in fields:
            return None
        placeholders = set(re.findall(r"\{([^{}]+)\}", template))
        if placeholders != {"partition", "region", "account", *patterns} or set(
            fields.values()
        ) != set(patterns):
            return None
        parts = template.split("/")
        if index >= len(parts) or parts[index] != "{" + fields[field] + "}":
            return None
        # A literal prefix and positive alphanumeric character classes only.
        # Reject unfamiliar patterns rather than guessing their delimiter behavior.
        if any(
            not re.fullmatch(
                r"(?:[a-z0-9-]|\[(?:a-z|A-Z|0-9)+-?\](?:\+|\{[0-9,]+\})?)+",
                pattern,
            )
            for pattern in patterns.values()
        ):
            return None
        return ResourceReference({"$resource": source["$resource"], "$attribute": field})

    def string_operand(self, value):
        if isinstance(value, str):
            return True
        if isinstance(value, (Expression, ResourceReference)):
            node = self.symbolic_schema(value)
            if "type" not in node:
                raise Blocked("reference/expression string type is unproven")
            return node["type"] == "string"
        return False

    def substitution(self, stack, value, seen, *, preserve=True):
        if isinstance(value, ResourceReference):
            service, identity = value["$resource"]
            attribute = value["$attribute"]
            resource = self.resources[service][identity]
            if not resource.get(CFN_LOGICAL_ID_KEY):
                raise Blocked("resource substitution requires explicit cfn-logicalId")
            name, logical = cfn_resource_identity(resource[CFN_LOGICAL_ID_KEY])
            token = ("resource", name, logical, attribute)
            if token in seen:
                raise Blocked(
                    f"cyclic resource substitution: {name}/{logical}.{attribute}"
                )
            document, _, _ = self.stack_inputs[name]
            if document.get("Transform"):
                raise Blocked("Transform requires external evaluation")
            properties = document["Resources"][logical].get("Properties", {})
            setting = REFERENCES.return_property(
                resource[RESOURCE_TYPE_KEY], attribute, attribute
            )
            explicit = select(properties, setting)
            readonly = "/properties/" + setting.replace(
                ".", "/"
            ) in self.resource_schema(resource[RESOURCE_TYPE_KEY]).get(
                "readOnlyProperties", ()
            )
            # Local comparison retains Producer evidence until the shared literal resolver runs.
            arn = attribute == REFERENCES.formal_attribute(
                resource[RESOURCE_TYPE_KEY], "Arn"
            )
            if (
                explicit == MISSING
                or self.local_comparison
                and (readonly or preserve and arn)
            ):
                if self.string_operand(value):
                    return value
                raise Blocked(
                    f"resource substitution has no explicit string property: {logical}.{attribute}"
                )
            if self.local_comparison:
                bound = self.symbol(name, logical, None)
                if bound["$resource"] != value["$resource"]:
                    raise Blocked("resource substitution correspondence is unproven")
            resolved = self.evaluate(name, explicit, seen | {token})
            if setting != attribute and not self.string_operand(resolved):
                raise Blocked(
                    f"resource substitution requires a proven string property: {logical}.{setting}"
                )
            result = self.substitution(
                name, resolved, seen | {token}, preserve=preserve
            )
            return value if self.local_comparison and preserve else result
        if isinstance(value, Expression) and self.string_operand(value):
            return value
        if type(value) in (int, float):
            return str(value)
        if not isinstance(value, str):
            raise Blocked("Sub variable is not a proven local string")
        return value

    def evaluate(self, stack, value, seen=frozenset()):
        document, parameters, pseudo = self.stack_inputs[stack]
        unresolved = {MODEL_PENDING_DEPLOY, MODEL_UNSET, "TODO", "TBD", "未確定"}
        condition_parameters = (
            {
                key: item
                for key, item in parameters.items()
                if not (isinstance(item, str) and item in unresolved)
            }
            if ("comparison-unresolved",) in seen
            else parameters
        )
        if (
            ("comparison-unresolved",) in seen
            and isinstance(value, str)
            and value in unresolved
        ):
            raise Blocked("comparison input is unresolved")
        if isinstance(value, list):
            return [
                item
                for item in (self.evaluate(stack, child, seen) for child in value)
                if item != {"$noValue": True}
            ]
        if not isinstance(value, dict):
            # Preserve JSON scalar types across readers.
            if isinstance(value, str):
                return str(value)
            if isinstance(value, bool):
                return bool(value)
            if isinstance(value, int):
                return int(value)
            if isinstance(value, float):
                return float(value)
            return value
        if isinstance(value, ResourceReference):
            if ("export-name",) in seen:
                raise Blocked("Export name depends on a resource/import")
            return value
        if (
            any(key == "Ref" or key.startswith("Fn::") for key in value)
            and len(value) != 1
        ):
            raise ValueError("intrinsic must contain exactly one function")
        if len(value) == 1:
            key, arg = next(iter(value.items()))
            if (
                ("comparison-unresolved",) in seen
                and key == "Ref"
                and isinstance(arg, str)
                and isinstance(parameters.get(arg), str)
                and parameters[arg] in unresolved
            ):
                raise Blocked("comparison input is unresolved")
            error = intrinsic_shape_error(key, arg)
            if error:
                raise ValueError(f"invalid {key}: {error}")
            if ("export-name",) in seen and (
                key in {"Fn::GetAtt", "Fn::ImportValue", "Fn::GetStackOutput"}
                or key == "Ref"
                and arg not in parameters | pseudo
            ):
                raise Blocked("Export name depends on a resource/import")
            if (
                self.local_comparison
                and ("parameter-origin",) in seen
                and ("export-name",) not in seen
                and key == "Ref"
                and arg in parameters
                and arg not in pseudo
                and arg in document.get("Parameters", {})
                and arg not in document.get("Resources", {})
            ):
                item = parameters[arg]
                if isinstance(item, str):
                    return ParameterValue(item, stack, arg)
                if isinstance(item, list) and all(isinstance(v, str) for v in item):
                    return [ParameterValue(v, stack, arg) for v in item]
            if key == "Ref" and arg not in parameters | pseudo:
                if arg.startswith("AWS::"):
                    raise Blocked(f"unresolved pseudo parameter: {arg}")
                return self.symbol(stack, arg)
            if key == "Fn::GetAtt":
                logical, attribute = arg.split(".", 1) if isinstance(arg, str) else arg
                return self.symbol(stack, logical, attribute)
            if key == "Fn::If":
                if not isinstance(arg, list) or len(arg) != 3:
                    raise ValueError("invalid Fn::If")
                condition = resolve_value(
                    {"Condition": arg[0]},
                    condition_parameters,
                    pseudo,
                    conditions=document.get("Conditions", {}),
                )
                return self.evaluate(stack, arg[1 if condition else 2], seen)
            if key == "Fn::Select":
                if not isinstance(arg, list) or len(arg) != 2:
                    raise ValueError("invalid Fn::Select")
                index, items = (self.evaluate(stack, child, seen) for child in arg)
                if isinstance(index, str) and index.isdigit():
                    index = int(index)
                if self.local_comparison and (
                    isinstance(index, Expression)
                    or isinstance(index, ResourceReference)
                ):
                    raise Blocked("Select index is unproven")
                if type(index) is not int or index < 0:
                    raise ValueError("invalid Select operands")
                if self.local_comparison and isinstance(
                    items, (ResourceReference, Expression)
                ):
                    selected = self.selected_arn_attribute(items, index)
                    if selected is not None:
                        return selected
                    node = self.symbolic_schema(items)
                    if "type" not in node:
                        raise Blocked(
                            "Select array type is unproven for symbolic operand"
                        )
                    if node["type"] != "array":
                        raise ValueError(
                            "invalid Select operands: symbolic operand is not an array"
                        )
                    if "maxItems" in node and index >= node["maxItems"]:
                        raise ValueError(
                            f"invalid Select operands: index {index} exceeds schema maxItems {node['maxItems']}"
                        )
                    if index >= node.get("minItems", 0):
                        if ("expression-identity",) not in seen:
                            reason = f"Select bounds are unproven: index {index}, symbolic array minItems={node.get('minItems', 0)}"
                            retained = (
                                self.defer_select(
                                    stack, Expression("Select", [index, items]), reason
                                )
                                if self.defer_select
                                else None
                            )
                            if retained is not None:
                                return retained
                            if ("comparison-select",) in seen and self.defer_select:
                                return self.defer_select(
                                    stack,
                                    Expression("Select", [index, items]),
                                    reason,
                                    direct=True,
                                )
                            raise Blocked(reason)
                    return Expression("Select", [index, items])
                if isinstance(items, Expression) and items.operation == "Split":
                    if index != 0:
                        raise Blocked("Select bounds are unproven for symbolic Split")
                    return Expression("Select", [index, items])
                if (
                    not isinstance(items, list)
                    or index >= len(items)
                    or items[index] is None
                ):
                    raise ValueError("invalid Select operands")
                return items[index]
            if key == "Fn::Split":
                if (
                    not isinstance(arg, list)
                    or len(arg) != 2
                    or not isinstance(arg[0], str)
                    or not arg[0]
                ):
                    raise ValueError("invalid Split operands")
                delimiter, text = arg[0], self.evaluate(stack, arg[1], seen)
                if isinstance(text, str):
                    return text.split(delimiter)
                if self.local_comparison and self.string_operand(text):
                    return Expression("Split", [str(delimiter), text])
                raise ValueError("invalid Split operands")
            if key == "Fn::FindInMap" and isinstance(arg, list) and len(arg) == 3:
                mapping, first, second = self.evaluate(stack, arg, seen)
                try:
                    return self.evaluate(
                        stack, document["Mappings"][mapping][first][second], seen
                    )
                except (KeyError, TypeError) as error:
                    raise Blocked("unresolved FindInMap") from error
            if key == "Fn::ImportValue":
                if self.local_comparison:
                    return self.import_value(stack, arg, seen)
                raise Blocked("ImportValue handoff cannot be established locally")
            if key == "Fn::GetStackOutput" and self.get_stack_output is not None:
                return self.get_stack_output(stack, arg, seen)
            if key == "Fn::Sub" and self.local_comparison:
                text, variables = (
                    (arg, {})
                    if isinstance(arg, str)
                    else arg
                    if isinstance(arg, list) and len(arg) == 2
                    else (None, None)
                )
                if not isinstance(text, str) or not isinstance(variables, dict):
                    raise ValueError("invalid Fn::Sub")
                substitutions = parameters | pseudo | variables
                resolved = {}
                replace = _bind_framework_callback(
                    _callback_Evaluation_evaluate_replace,
                    resolved,
                    seen,
                    self,
                    stack,
                    substitutions,
                )
                concrete = re.sub(r"\$\{([^}]+)\}", replace, text)
                if (
                    ("parameter-origin",) in seen
                    and re.fullmatch(r"\$\{([^}]+)\}", text)
                    and len(resolved) == 1
                ):
                    key, child = next(iter(resolved.items()))
                    if key not in variables and key in parameters:
                        return self.evaluate(stack, {"Ref": key}, seen)
                    return child
                if all(isinstance(child, str) for child in resolved.values()):
                    return concrete
                if re.fullmatch(r"\$\{([^}]+)\}", text) and len(resolved) == 1:
                    return next(iter(resolved.values()))
                return Expression("Sub", [str(text), resolved])
            if key == "Fn::Join" and self.local_comparison:
                if (
                    not isinstance(arg, list)
                    or len(arg) != 2
                    or not isinstance(arg[0], str)
                ):
                    raise ValueError("invalid Fn::Join")
                delimiter, parts = str(arg[0]), self.evaluate(stack, arg[1], seen)
                if not isinstance(parts, list):
                    raise ValueError("invalid Join operands")
                if len(parts) == 1 and isinstance(parts[0], ParameterValue):
                    return parts[0]
                if all(isinstance(part, str) for part in parts):
                    return delimiter.join(parts)
                if not all(self.string_operand(part) for part in parts):
                    raise ValueError("invalid Join operands")
                return Expression("Join", [delimiter, parts])
            if key == "Fn::Sub" and isinstance(arg, list):
                if (
                    len(arg) != 2
                    or not isinstance(arg[0], str)
                    or not isinstance(arg[1], dict)
                ):
                    raise ValueError("invalid Fn::Sub")
                variables = {
                    key: self.evaluate(stack, child, seen)
                    for key, child in arg[1].items()
                }
                variables = {
                    key: str(child) if type(child) in (int, float) else child
                    for key, child in variables.items()
                }
                value = {"Fn::Sub": [arg[0], variables]}
            if key == "Ref" or key.startswith("Fn::") or key == "Condition":
                return resolve_value(
                    value,
                    {
                        k: str(v) if type(v) in (int, float) else v
                        for k, v in parameters.items()
                    }
                    if key == "Fn::Sub"
                    else condition_parameters,
                    pseudo,
                    conditions=document.get("Conditions", {}),
                )
        return {
            key: item
            for key, item in (
                (key, self.evaluate(stack, child, seen)) for key, child in value.items()
            )
            if item != {"$noValue": True}
        }
