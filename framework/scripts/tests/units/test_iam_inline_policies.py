"""Exercise role-owned CloudFormation policy attachments with offline stack inputs."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest
from comparison import Comparison
from model.adapters.observed import MappingError, preflight, resolve_resources
from support.model_sources import allocate_fixture, write_model
from support.pytest_cli import run
from utils.cloudformation.inputs import load_template_inputs

TARGET = {
    "environment": "dev",
    "alias": "cde",
    "awsAccountId": "123456789012",
    "awsRegion": "ap-northeast-1",
    "iacEngine": "cloudformation",
}
STACKS = ("ad-pii", "ad-standard")
TRUST = {"Version": "2012-10-17", "Statement": []}
CONNECTION = {
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "ReadConnection",
            "Effect": "Allow",
            "Action": ["glue:GetConnection", "glue:GetConnections"],
            "Resource": "*",
        },
        {
            "Sid": "ReadSecret",
            "Effect": "Allow",
            "Action": "secretsmanager:GetSecretValue",
            "Resource": ["*"],
        },
    ],
}


def _role(logical, *, condition=None, direct=False):
    role = {
        "Type": "AWS::IAM::Role",
        "Properties": {
            "RoleName": {"Fn::Sub": "${AWS::StackName}-" + logical},
            "AssumeRolePolicyDocument": TRUST,
        },
    }
    if condition:
        role["Condition"] = condition
    if direct:
        role["Properties"]["Policies"] = [
            {"PolicyName": "Direct", "PolicyDocument": CONNECTION}
        ]
    return role


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def _model_resource(values, number, stack, logical, kind, settings):
    prefix = f"desired.resource.{number}."
    values[prefix + "resourceType"] = kind
    values[prefix + "cfn-logicalId"] = f"{stack}-{logical}"
    for index, (property_name, value) in enumerate(settings, 1):
        row = f"desired.row.{number}-{index:03d}."
        values[row + "property"] = f"{kind}.{property_name}"
        values[row + "value"] = (
            f"`{json.dumps(value) if not isinstance(value, str) else value}`"
        )
        values[row + "comment"] = "fixture"
    return allocate_fixture(values, [number])


@pytest.fixture
def department(project_workspace):
    root = project_workspace
    _write_json(root / "project.json", {"projectName": "fixture", "targets": [TARGET]})
    source = root / "model/dev/cde/iam.properties"
    template = root / "infra/cloudformation/templates/cde/department.yaml"
    policy_document = {
        **CONNECTION,
        "Statement": [
            CONNECTION["Statement"][1],
            {
                **CONNECTION["Statement"][0],
                "Action": list(reversed(CONNECTION["Statement"][0]["Action"])),
                "Resource": ["*"],
            },
        ],
    }
    document = {
        "Parameters": {"DataClass": {"Type": "String"}},
        "Conditions": {
            "Pii": {"Fn::Equals": [{"Ref": "DataClass"}, "pii"]},
            "Standard": {"Fn::Not": [{"Condition": "Pii"}]},
            "Enabled": {"Fn::Or": [{"Condition": "Pii"}, {"Condition": "Standard"}]},
            "Disabled": {"Fn::Not": [{"Condition": "Enabled"}]},
        },
        "Resources": {
            "Studio": _role("Studio", direct=True),
            "PiiExecution": _role("PiiExecution", condition="Pii"),
            "StandardExecution": _role("StandardExecution", condition="Standard"),
            "Existing": _role("Existing", direct=True),
            "Auxiliary": _role("Auxiliary"),
            "ConnectionGrant": {
                "Type": "AWS::IAM::Policy",
                "Condition": "Enabled",
                "Properties": {
                    "Roles": {
                        "Fn::If": [
                            "Enabled",
                            [
                                {"Ref": "Studio"},
                                {
                                    "Fn::If": [
                                        "Pii",
                                        {"Ref": "PiiExecution"},
                                        {"Ref": "AWS::NoValue"},
                                    ]
                                },
                                {
                                    "Fn::If": [
                                        "Standard",
                                        {"Ref": "StandardExecution"},
                                        {"Ref": "AWS::NoValue"},
                                    ]
                                },
                            ],
                            {"Ref": "AWS::NoValue"},
                        ]
                    },
                    "PolicyName": {"Fn::Sub": "Connection-${DataClass}"},
                    "PolicyDocument": policy_document,
                },
            },
            "DisabledGrant": {
                "Type": "AWS::IAM::Policy",
                "Condition": "Disabled",
                "Properties": {"Roles": [{"Ref": "UnknownRole"}]},
            },
            "Managed": {
                "Type": "AWS::IAM::ManagedPolicy",
                "Properties": {
                    "Description": "Managed",
                    "PolicyDocument": policy_document,
                },
            },
        },
    }
    values = {"desired.service.iam.serviceId": "iam"}
    stack_values = {"desired.deployment.maxConcurrentStacks": "1"}
    parameter_files = {}
    for index, stack in enumerate(STACKS, 1):
        data_class = stack.split("-")[1]
        parameter_files[stack] = (
            root / f"infra/cloudformation/parameters/dev/cde/{stack}.json"
        )
        _write_json(
            parameter_files[stack],
            [{"ParameterKey": "DataClass", "ParameterValue": data_class}],
        )
        stack_values.update(
            {
                f"desired.stack.{index:03d}.{key}": value
                for key, value in {
                    "name": stack,
                    "template": template.name,
                    "parameters": parameter_files[stack].name,
                    "deployOrder": "1",
                }.items()
            }
        )
        execution = "PiiExecution" if data_class == "pii" else "StandardExecution"
        for offset, role in enumerate(
            ("Studio", execution, "Existing", "Auxiliary"), 1
        ):
            settings = [("RoleName", f"{stack}-{role}")]
            for applies, name in (
                (role in {"Studio", execution}, f"Connection-{data_class}"),
                (role in {"Studio", "Existing"}, "Direct"),
            ):
                if applies:
                    settings.extend(
                        [
                            ("Policies[].PolicyName", name),
                            ("Policies[].PolicyDocument", CONNECTION),
                        ]
                    )
            values = _model_resource(
                values,
                f"{5 * (index - 1) + offset:03d}",
                stack,
                role,
                "IAM.Role",
                settings,
            )
        values = _model_resource(
            values,
            f"{5 * index:03d}",
            stack,
            "Managed",
            "IAM.ManagedPolicy",
            [("Description", "Managed"), ("PolicyDocument", CONNECTION)],
        )
    write_model(source, values)
    write_model(source.with_name("cloudformation-stacks.properties"), stack_values)
    _write_json(template, document)
    return root, source, values, template, document, parameter_files


def _differences(root):
    return [
        record
        for record in Comparison(root, "dev", "cde", ["iam"]).run()
        if record["category"] not in {"matched", "equivalent", "excluded"}
    ]


def test_two_stacks_compare_and_map_mixed_role_policies(department):
    root, _, _, template, document, parameter_files = department
    _, mapped = preflight(root, "dev", "cde", list(STACKS))
    expected = {
        "ad-pii": {
            "Studio": "001",
            "PiiExecution": "002",
            "Existing": "003",
            "Auxiliary": "004",
            "Managed": "005",
        },
        "ad-standard": {
            "Studio": "006",
            "StandardExecution": "007",
            "Existing": "008",
            "Auxiliary": "009",
            "Managed": "010",
        },
    }
    assert {
        name: {key: entry[1] for key, entry in mapped[name].items()} for name in STACKS
    } == expected

    templates = {
        name: load_template_inputs(template, parameter_files[name]) for name in STACKS
    }
    units = [{"name": name} for name in STACKS]
    _, deploy_mapped = resolve_resources(
        root,
        "dev",
        "cde",
        templates,
        units,
        {name: set(document["Resources"]) for name in STACKS},
        target=TARGET,
        check_scope=False,
    )
    assert deploy_mapped == mapped
    assert _differences(root) == []


@pytest.mark.parametrize(
    ("failure", "message"),
    [
        ("missing", "target missing, inactive or wrong type: Missing"),
        ("wrong type", "target missing, inactive or wrong type: Managed"),
        ("inactive", "target missing, inactive or wrong type: StandardExecution"),
        ("duplicate", "duplicate inline policy Role target: Studio"),
        ("literal", "Roles requires a local IAM Role Ref"),
        ("users", "Users cannot be represented on IAM.Role"),
        ("missing Model", "cfn-logicalId matches=0"),
        ("duplicate Model", "cfn-logicalId matches=2"),
        ("imported Model", "cfn-logicalId requires CREATE"),
    ],
)
def test_reject_unproven_attachment(department, failure, message):
    root, source, values, template, document, parameter_files = department
    props = document["Resources"]["ConnectionGrant"]["Properties"]
    if failure == "missing Model":
        del values["desired.resource.001.cfn-logicalId"]
    elif failure == "duplicate Model":
        values["desired.resource.004.cfn-logicalId"] = "ad-pii-Studio"
    elif failure == "imported Model":
        values["desired.resource.001.resourceMode"] = "IMPORT"
    elif failure == "users":
        props["Users"] = ["user"]
    else:
        props["Roles"]["Fn::If"][1].append(
            {
                "missing": {"Ref": "Missing"},
                "wrong type": {"Ref": "Managed"},
                "inactive": {"Ref": "StandardExecution"},
                "duplicate": {"Ref": "Studio"},
                "literal": "ad-pii-Studio",
            }[failure]
        )
    write_model(source, values)
    _write_json(template, document)
    with pytest.raises(MappingError, match=message):
        preflight(root, "dev", "cde", list(STACKS))
    stack = STACKS[0]
    with pytest.raises(MappingError, match=message):
        resolve_resources(
            root,
            "dev",
            "cde",
            {stack: load_template_inputs(template, parameter_files[stack])},
            [{"name": stack}],
            {stack: {"ConnectionGrant"}},
            target=TARGET,
            check_scope=False,
        )
    assert any(message in item["reason"] for item in _differences(root))


@pytest.mark.parametrize(
    ("failure", "resources", "reason"),
    [
        ("fewer roles", {"002", "007"}, "property missing"),
        ("more roles", {"004", "009"}, ""),
        ("name", {"001", "002", "006", "007"}, ""),
        ("document", {"001", "002", "006", "007"}, ""),
        ("duplicate direct", {"001", "006"}, "duplicate input key"),
        ("duplicate policy", {"001", "002", "006", "007"}, "duplicate input key"),
    ],
)
def test_reject_policy_comparison_mismatch(department, failure, resources, reason):
    root, _, _, template, document, _ = department
    definitions = document["Resources"]
    policy = definitions["ConnectionGrant"]
    props = policy["Properties"]
    if failure == "fewer roles":
        props["Roles"] = [{"Ref": "Studio"}]
    elif failure == "more roles":
        props["Roles"]["Fn::If"][1].append({"Ref": "Auxiliary"})
    elif failure == "name":
        props["PolicyName"] = "WrongName"
    elif failure == "document":
        props["PolicyDocument"] = {
            **props["PolicyDocument"],
            "Statement": [
                *props["PolicyDocument"]["Statement"],
                {
                    "Sid": "Unexpected",
                    "Effect": "Allow",
                    "Action": "s3:GetObject",
                    "Resource": "*",
                },
            ],
        }
    elif failure == "duplicate direct":
        definitions["Studio"]["Properties"]["Policies"][0]["PolicyName"] = props[
            "PolicyName"
        ]
    else:
        definitions["OtherConnectionGrant"] = policy
    _write_json(template, document)
    differences = _differences(root)
    assert {item["resource"] for item in differences} == resources, differences
    assert all(item["property"].startswith("IAM.Role.Policies") for item in differences)
    assert any(reason in item["reason"] for item in differences)


def test_reject_duplicate_direct_policies_without_model_rows(department):
    root, source, values, template, document, _ = department
    policies = document["Resources"]["Existing"]["Properties"]["Policies"]
    policies.append(policies[0])
    _write_json(template, document)
    write_model(
        source,
        {
            key: value
            for key, value in values.items()
            if not key.startswith(("desired.row.003-", "desired.row.008-"))
        },
    )
    differences = _differences(root)
    assert {item["resource"] for item in differences} == {"003", "008"}
    assert all(
        "duplicate input key: PolicyName" in item["reason"] for item in differences
    )


if __name__ == "__main__":
    raise SystemExit(run(__file__))
