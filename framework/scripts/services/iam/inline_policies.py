"""Resolve role-owned inline policy attachments in a CloudFormation stack."""

from utils.cloudformation.inputs import Blocked, condition_active, output_value

POLICY_TYPE = "AWS::IAM::Policy"
ROLE_TYPE = "AWS::IAM::Role"
NO_VALUE = {"Ref": "AWS::NoValue"}


def role_targets(document, parameters, pseudo, definition):
    """Prove each effective target using an active same-stack Role Ref."""
    properties = definition.get("Properties", {})
    for key in ("Groups", "Users"):
        value = output_value(document, parameters, pseudo, properties.get(key, []))
        if value != NO_VALUE and (
            not isinstance(value, list)
            or any(
                output_value(document, parameters, pseudo, item) != NO_VALUE
                for item in value
            )
        ):
            raise Blocked(f"inline policy {key} cannot be represented on IAM.Role")

    roles = output_value(document, parameters, pseudo, properties.get("Roles"))
    if not isinstance(roles, list):
        raise Blocked("inline policy Roles requires a list of local IAM Role Refs")
    resources = document.get("Resources", {})
    targets = set()
    for item in roles:
        reference = output_value(document, parameters, pseudo, item)
        if reference == NO_VALUE:
            continue
        if (
            not isinstance(reference, dict)
            or set(reference) != {"Ref"}
            or not isinstance(reference["Ref"], str)
        ):
            raise Blocked("inline policy Roles requires a local IAM Role Ref")
        logical = reference["Ref"]
        role = resources.get(logical, {})
        if role.get("Type") != ROLE_TYPE or not condition_active(
            document, parameters, pseudo, role
        ):
            raise Blocked(
                f"inline policy Role target missing, inactive or wrong type: {logical}"
            )
        if logical in targets:
            raise Blocked(f"duplicate inline policy Role target: {logical}")
        targets.add(logical)
    if not targets:
        raise Blocked("inline policy Roles has no active IAM Role targets")
    return sorted(targets)


def role_with_policies(document, parameters, pseudo, role, attachments):
    """Project policy settings onto the Role without changing the template."""
    properties = role.get("Properties", {})
    direct = output_value(document, parameters, pseudo, properties.get("Policies", []))
    if direct == NO_VALUE:
        direct = []
    if not isinstance(direct, list):
        raise Blocked("IAM Role Policies is not a proven list")

    policies = list(direct)
    for logical, definition in attachments:
        source = definition["Properties"]
        policy = {}
        for key in ("PolicyName", "PolicyDocument"):
            value = output_value(document, parameters, pseudo, source.get(key))
            if value is None or value == NO_VALUE:
                raise Blocked(f"{logical}: inline policy {key} missing")
            policy[key] = source[key]
        policies.append(policy)
    return {**role, "Properties": {**properties, "Policies": policies}}
