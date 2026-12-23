"""Offline AWS Service Reference access levels for comparison, independent of adapters."""

import json
import re
from functools import cache
from importlib import import_module
from pathlib import Path
from types import MappingProxyType

from utils.json_format import policy_json, strict_json


def access_level(properties):
    if not all(
        properties.get(key) is False
        for key in ("IsWrite", "IsPermissionManagement", "IsTaggingOnly")
    ):
        return "Denied"
    if properties.get("IsList") is True:
        return "List"
    if properties.get("IsList") is False:
        return "Data" if properties.get("IsDataPlane") else "Read"
    return "Unknown"


SECRET_OUTPUT = re.compile(
    r"(?:password|credentials|secret|accesskeyid|secretaccesskey|privatekey|sessiontoken|"
    r"clientsecret|refreshtoken|accesstoken|authorizationtoken|apikey|basicAuthCredentials|"
    r"accountpassword|artifactcredentials|authtoken|streamkey|connectionstring|unlockcode)$",
    re.I,
)


def exposes_credentials(shapes, output):
    """Check nested modeled output fields without retrieving any live values."""
    pending = [output]
    seen = set()
    while pending:
        name = pending.pop()
        if not name or name in seen:
            continue
        seen.add(name)
        shape = shapes[name]
        for key, member in shape.get("members", {}).items():
            child = shapes[member["shape"]]
            if SECRET_OUTPUT.fullmatch(key) and child["type"] in {"string", "blob"}:
                return True
            pending.append(member["shape"])
        for field in ("member", "value"):
            if field in shape:
                pending.append(shape[field]["shape"])
    return False


def sensitive_operations():
    botocore = import_module("botocore")
    loader = (
        import_module("botocore.session").get_session().get_component("data_loader")
    )
    for service in loader.list_available_services("service-2"):
        model = loader.load_service_model(service, "service-2")
        for name, op in model["operations"].items():
            api = service + "." + botocore.xform_name(name)
            if exposes_credentials(model["shapes"], op.get("output", {}).get("shape")):
                yield api


def compile_reference(documents):
    """Join Boto3 operations to all IAM actions, rejecting conflicting definitions."""
    actions = {}
    operations = {}
    for doc in documents:
        for action in doc.get("Actions", []):
            key = doc["Name"], action["Name"]
            level = access_level(action.get("Annotations", {}).get("Properties", {}))
            actions[key] = level if actions.get(key, level) == level else "Unknown"
    for doc in documents:
        for op in doc.get("Operations", []):
            refs = [(a["Service"], a["Name"]) for a in op.get("AuthorizedActions", [])]
            if not refs:
                refs = [(doc["Name"], op["Name"])]
            for sdk in op.get("SDK", []):
                if sdk["Package"] != "Boto3":
                    continue
                api = sdk["Name"] + "." + sdk["Method"]
                # These reads never submit a role. PassRole is conditional in IAM.
                levels = {
                    actions.get(ref, "Unknown")
                    for ref in refs
                    if not (
                        api
                        in {
                            "cloudcontrol.get_resource",
                            "cloudcontrol.list_resources",
                            "glue.get_job",
                        }
                        and ref == ("iam", "PassRole")
                    )
                }
                level = (
                    "List"
                    if levels == {"List"}
                    else ("Read" if levels and levels <= {"Read", "List"} else "Denied")
                )
                operations[api] = (
                    level if operations.get(api, level) == level else "Denied"
                )
    for api in sensitive_operations():
        # These reads have enforced request switches or return only redacted metadata.
        if api in {
            "datazone.get_connection",
            "glue.get_connection",
            "glue.get_connections",
            "codebuild.batch_get_projects",
            "glue.get_job",
        }:
            continue
        if api in operations:
            operations[api] = "Denied"
    return dict(sorted(operations.items()))


@cache
def reference():
    return MappingProxyType(
        strict_json(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
    )


# IAM Read also includes execution, authentication and data extraction operations.
UNSAFE = re.compile(
    r"^(?:admin_initiate|assume|apply|cancel|chat|complete|converse|create|deliver|download|execute|"
    r"export|generate|invoke|prepare|receive|request|start|stop|subscribe|test|transact|validate|verify|"
    r"batch_execute|batch_invoke|batch_start|decrypt|sign|send|run|put|update|delete|rotate|reset|"
    r"batch_detect|compare_faces|probe|render|forecast|calculate|query|scan|select|retrieve|phone|predict|recognize|synthesize|translate|detect|simulate|evaluate|analyze|classify|infer)(?:_|$)"
    r"|password|credential|token|private_key|access_key|secret_value|secret_string|session_key|"
    r"stream_key|unlock_code|verification_code|registration_code|embed_url|upload_url|download_url|signed_url|artifact_url|user_pool_client|device_code|signing_key|api_key|auth_code|presigned|login_link|federation|ssh_key|connection_string|"
    r"^get_(?:parameter(?:s|_history|s_by_path)?|user_data|console_output|object|records|item|"
    r"compute_access|instance_access|data_access|job_details|third_party_job_details|usage_plan_key|usage_plan_keys|console_screenshot|session|query_results|log_events|template|environment_variables|authorization|keys|secret)$"
)
SENSITIVE = re.compile(
    r"password|token|secret(?:string|binary|value|accesskey)?$|accesskeyid|credential|privatekey|"
    r"authorization|username|apikey|clientsecret|sessionkey|presigned|userdata",
    re.I,
)


@cache
def comparison_operations():
    return frozenset(
        (s, op) for s, op in (api.split(".") for api in reference()) if permitted(s, op)
    )


def permitted(service, operation):
    if (service, operation) == ("sts", "get_caller_identity"):
        return reference().get("sts.get_caller_identity") == "Read"
    return (
        reference().get(service + "." + operation) in {"Read", "List"}
        and not UNSAFE.search(operation)
        and service not in {"sts", "sso", "sso-oidc", "cognito-identity"}
    )


def require_read(service, operation, inputs):
    if (service, operation) not in comparison_operations():
        raise ValueError(
            "API outside verified read-only scope (unknown, unsafe or sensitive): "
            + service
            + "."
            + operation
        )
    if service == "cloudcontrol" and operation in {"get_resource", "list_resources"}:
        name = inputs.get("TypeName", "")
        if (
            not re.fullmatch(r"AWS::[A-Za-z0-9]+::[A-Za-z0-9]+", name)
            or name
            in {
                "AWS::SSM::Parameter",
                "AWS::IAM::AccessKey",
                "AWS::IAM::ServiceSpecificCredential",
                "AWS::ApiGateway::ApiKey",
                "AWS::CloudFormation::CustomResource",
            }
            or "TypeVersionId" in inputs
        ):
            raise ValueError("Unsafe or unclassified Cloud Control type")
    if (
        (
            service == "ec2"
            and operation == "describe_instance_attribute"
            and inputs.get("Attribute") == "userData"
        )
        or any(
            k.lower()
            in {
                "rolearn",
                "withdecryption",
                "includesecret",
                "includevalue",
                "includevalues",
                "showsecret",
                "withsecret",
                "reveal",
                "includepassword",
            }
            and v is not False
            for k, v in inputs.items()
        )
        or (
            service == "glue"
            and operation in {"get_connection", "get_connections"}
            and inputs.get("HidePassword") is not True
        )
        or (
            service == "datazone"
            and operation == "get_connection"
            and inputs.get("withSecret") is not False
        )
    ):
        raise ValueError("Unsafe AWS read parameters")


def safe_payload(value):
    """Discard secret-bearing response members before caching or Mapping projection."""
    if isinstance(value, list):
        return [safe_payload(item) for item in value]
    if isinstance(value, dict):
        label = value.get("Name", value.get("name", value.get("Key", value.get("key"))))
        mask_value = isinstance(label, str) and SENSITIVE.search(
            re.sub("[^a-zA-Z]", "", label)
        )
        return {
            key: safe_payload(item)
            for key, item in value.items()
            if not (mask_value and key.lower() == "value")
            if key in {"NextToken", "nextToken"}
            or not (
                SECRET_OUTPUT.fullmatch(re.sub("[^A-Za-z]", "", key))
                or re.search(
                    r"secretstring|secretbinary|secretvalue|secretaccesskey|connectioncredentials|"
                    r"token$|password$|privatekey$|clientsecret$|apikey$|^authorization$|userdata$",
                    re.sub("[^A-Za-z]", "", key),
                    re.I,
                )
            )
        }
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        try:
            obj = policy_json(value)
        except ValueError:
            return value
        safe = safe_payload(obj)
        return value if safe == obj else json.dumps(safe)
    if isinstance(value, str) and re.search(
        r"X-Amz-(?:Signature|Security-Token)=|BEGIN [A-Z ]*PRIVATE KEY", value, re.I
    ):
        return "[REDACTED]"
    return value
