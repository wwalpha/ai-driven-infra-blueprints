#!/usr/bin/env python3
"""Offline Unified Studio Model publication, Views and CloudFormation comparison."""

import io
import json
import os
import sys
import tempfile
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from comparison import Comparison
from model.adapters.task import edit_write_context
from model.cli import main as model_main
from model.format import split
from model.sources import candidate_source_sets, edit_base
from support.it_case_receipt import it_case
from support.model_sources import write_model
from support.publication_fixtures import git_revision, publication_repository
from support.repository_fixtures import fixture, git
from support.repository_fixtures import start as start_repository
from task_contract_core import start
from utils.script_loader import module
from validation import change

from model import dependency_index, load_model, publish_candidates, sources

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


TARGET = "dev/123456789012"
ACCOUNT = "123456789012"
REGION = "ap-northeast-1"
MODEL = Path("model") / TARGET
DESIGN = Path("docs/designs") / TARGET
SERVICES = ("datazone", "iam")


def ref(kind, attribute, number=1):
    return {
        "$modelRef": {
            "logicalId": f"{kind.replace('.', '_')}_{number:03d}",
            "attribute": attribute,
        }
    }


def get(logical, attribute):
    return {"Fn::GetAtt": [logical, attribute]}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def policy(domain_arn, project_id, domain_id, connection_id):
    principal_arn = {
        "Fn::Sub": [
            "arn:aws:iam::123456789012:role/project-${Project}-${Connection}",
            {"Project": project_id, "Connection": connection_id},
        ]
    }
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "datazone.amazonaws.com"},
                "Action": "sts:AssumeRole",
                "Condition": {
                    "ArnEquals": {"aws:SourceArn": domain_arn},
                    "StringEquals": {
                        "sts:ExternalId": project_id,
                        "secretsmanager:ResourceTag/AmazonDataZoneDomain": domain_id,
                    },
                    "ArnLike": {"aws:PrincipalArn": principal_arn},
                },
            }
        ],
    }


def model_service(service, resources):
    counts = Counter(kind for kind, *_ in resources)
    values = {
        "display.service.title": f"# {service} 詳細設計",
        f"desired.service.{service}.serviceId": service,
        f"desired.service.{service}.ownedCatalogResourceTypes": ",".join(counts),
        "desired.service.identity.lastAllocated": encoded(counts),
    }
    allocated = Counter()
    for number, (kind, logical, settings, outputs) in enumerate(resources, 1):
        allocated[kind] += 1
        rid = f"{number:03d}"
        prefix = f"desired.resource.{rid}."
        internal = f"{kind.replace('.', '_')}_{allocated[kind]:03d}"
        values.update(
            {
                prefix + "resourceType": kind,
                prefix + "logicalId": internal,
                prefix + "anchor": "resource-" + internal,
                prefix + "cfn-logicalId": "fixture-" + logical,
                f"display.resource.{rid}.comment": "テスト用のリソース",
            }
        )
        rows = [
            (prop, ref(kind, prop, allocated[kind]), current)
            for prop, current in outputs.items()
        ]
        settings = settings.items() if isinstance(settings, dict) else settings
        rows.extend((prop, value, None) for prop, value in settings)
        for index, (prop, value, current) in enumerate(rows, 1):
            row = f"{rid}-{index:03d}"
            base = f"desired.row.{row}."
            values[base + "property"] = f"{kind}.{prop}"
            values[base + "comment"] = "テスト用の設定値"
            if prop == "AssumeRolePolicyDocument":
                values[base + "value"] = (
                    "[信頼ポリシー](iam/iam-role-001-trust-policy.json)"
                )
                values[base + "document"] = encoded(value)
            else:
                values[base + "value"] = (
                    "`" + (value if isinstance(value, str) else encoded(value)) + "`"
                )
            if current is not None:
                values[f"observed.row.{row}.value"] = current
    return values


def candidate_values(*, confirmed):
    pending = None if confirmed else "PENDING_DEPLOY"
    domain = ref("DataZone.Domain", "Id")
    root_unit = ref("DataZone.Domain", "RootDomainUnitId")
    project = ref("DataZone.Project", "Id")
    role = ref("IAM.Role", "Arn")
    datazone = model_service(
        "datazone",
        [
            (
                "DataZone.Domain",
                "Domain",
                {
                    "DomainVersion": "V2",
                    "Name": "dzdm-fixture-dev",
                },
                {
                    "Id": pending or "dzd_domain",
                    "RootDomainUnitId": pending or "rootunit",
                },
            ),
            (
                "DataZone.EnvironmentBlueprintConfiguration",
                "Tooling",
                {
                    "DomainIdentifier": domain,
                    "EnvironmentBlueprintIdentifier": "tooling",
                    "EnabledRegions[]": REGION,
                },
                {
                    "DomainId": pending or "dzd_domain",
                    "EnvironmentBlueprintId": pending or "tooling",
                },
            ),
            (
                "DataZone.PolicyGrant",
                "Grant",
                {
                    "DomainIdentifier": domain,
                    "EntityIdentifier": root_unit,
                    "EntityType": "DOMAIN_UNIT",
                    "PolicyType": "CREATE_PROJECT_FROM_PROJECT_PROFILE",
                    "Detail": {
                        "CreateProjectFromProjectProfile": {
                            "ProjectProfiles": [
                                ref("DataZone.ProjectProfile", "Identifier")
                            ],
                        }
                    },
                    "Principal": {
                        "Project": {
                            "ProjectGrantFilter": {
                                "DomainUnitFilter": {
                                    "DomainUnit": root_unit,
                                    "IncludeChildDomainUnits": True,
                                },
                            }
                        }
                    },
                },
                {"GrantId": pending or "Grant01234"},
            ),
            (
                "DataZone.ProjectProfile",
                "Profile",
                {
                    "Name": "dzpp-fixture-dev-tooling",
                    "DomainIdentifier": domain,
                    "DomainUnitIdentifier": root_unit,
                    "EnvironmentConfigurations[].AwsRegion.RegionName": REGION,
                    "EnvironmentConfigurations[].EnvironmentBlueprintId": ref(
                        "DataZone.EnvironmentBlueprintConfiguration",
                        "EnvironmentBlueprintId",
                    ),
                    "EnvironmentConfigurations[].Name": "Tooling",
                },
                {"Identifier": pending or "profile"},
            ),
            (
                "DataZone.Project",
                "Project",
                {
                    "DomainIdentifier": domain,
                    "DomainUnitId": root_unit,
                    "Name": "dzprj-fixture-dev-tooling",
                    "ProjectProfileId": ref("DataZone.ProjectProfile", "Identifier"),
                    "ProjectExecutionRole": role,
                },
                {"DomainId": pending or "dzd_domain", "Id": pending or "project"},
            ),
            (
                "DataZone.Connection",
                "Connection",
                {
                    "DomainIdentifier": domain,
                    "ProjectIdentifier": project,
                    "Name": "dzcn-fixture-dev-tooling",
                    "Props.IamProperties.RoleArn": role,
                },
                {
                    "DomainId": pending or "dzd_domain",
                    "ConnectionId": pending or "connection",
                },
            ),
        ],
    )
    trust = policy(
        ref("DataZone.Domain", "Arn"),
        project,
        domain,
        ref("DataZone.Connection", "ConnectionId"),
    )
    if confirmed:
        trust["Statement"][0]["Condition"]["ArnLike"]["aws:PrincipalArn"] = {
            "Fn::Join": [
                "",
                [
                    f"arn:aws:iam::{ACCOUNT}:role/project-",
                    project,
                    "-",
                    ref("DataZone.Connection", "ConnectionId"),
                ],
            ]
        }
    iam = model_service(
        "iam",
        [
            (
                "IAM.Role",
                "Role",
                {
                    "RoleName": "fixture-dev-ToolingRole",
                    "AssumeRolePolicyDocument": trust,
                },
                {},
            )
        ],
    )
    if not confirmed:
        # Exercise both explicit pending output and a formal output with no observation.
        del datazone["observed.row.001-002.value"]
    return datazone, iam


def template():
    domain = {"Ref": "Domain"}
    root_unit = get("Domain", "RootDomainUnitId")
    project, role = get("Project", "Id"), get("Role", "Arn")
    profile = get("Profile", "Identifier")
    data = {
        "Domain": (
            "DataZone::Domain",
            {"DomainVersion": "V2", "Name": "dzdm-fixture-dev"},
        ),
        "Tooling": (
            "DataZone::EnvironmentBlueprintConfiguration",
            {
                "DomainIdentifier": domain,
                "EnvironmentBlueprintIdentifier": "tooling",
                "EnabledRegions": [REGION],
            },
        ),
        "Grant": (
            "DataZone::PolicyGrant",
            {
                "DomainIdentifier": domain,
                "EntityIdentifier": root_unit,
                "EntityType": "DOMAIN_UNIT",
                "PolicyType": "CREATE_PROJECT_FROM_PROJECT_PROFILE",
                "Detail": {
                    "CreateProjectFromProjectProfile": {"ProjectProfiles": [profile]}
                },
                "Principal": {
                    "Project": {
                        "ProjectGrantFilter": {
                            "DomainUnitFilter": {
                                "DomainUnit": root_unit,
                                "IncludeChildDomainUnits": True,
                            },
                        }
                    }
                },
            },
        ),
        "Profile": (
            "DataZone::ProjectProfile",
            {
                "Name": "dzpp-fixture-dev-tooling",
                "DomainIdentifier": domain,
                "DomainUnitIdentifier": root_unit,
                "EnvironmentConfigurations": [
                    {
                        "AwsRegion": {"RegionName": REGION},
                        "EnvironmentBlueprintId": get(
                            "Tooling", "EnvironmentBlueprintId"
                        ),
                        "Name": "Tooling",
                    }
                ],
            },
        ),
        "Project": (
            "DataZone::Project",
            {
                "DomainIdentifier": domain,
                "DomainUnitId": root_unit,
                "Name": "dzprj-fixture-dev-tooling",
                "ProjectProfileId": profile,
                "ProjectExecutionRole": role,
            },
        ),
        "Connection": (
            "DataZone::Connection",
            {
                "DomainIdentifier": domain,
                "ProjectIdentifier": project,
                "Name": "dzcn-fixture-dev-tooling",
                "Props": {"IamProperties": {"RoleArn": role}},
            },
        ),
        "Role": (
            "IAM::Role",
            {
                "RoleName": "fixture-dev-ToolingRole",
                "AssumeRolePolicyDocument": policy(
                    get("Domain", "Arn"),
                    project,
                    domain,
                    get("Connection", "ConnectionId"),
                ),
            },
        ),
    }
    return {
        "Resources": {
            logical: {"Type": "AWS::" + kind, "Properties": settings}
            for logical, (kind, settings) in data.items()
        }
    }


def json_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(encoded(data) + "\n", encoding="utf-8")


def base_inputs(root):
    json_file(
        root / "project.json",
        {
            "projectName": "fixture",
            "targets": [
                {
                    "environment": "dev",
                    "awsAccountId": ACCOUNT,
                    "awsRegion": REGION,
                    "iacEngine": "cloudformation",
                }
            ],
        },
    )
    write_model(
        root / MODEL / "cloudformation-stacks.properties",
        {
            "desired.stack.001.name": "fixture",
            "desired.stack.001.placementName": "fixture",
            "desired.stack.001.template": "fixture.yaml",
            "desired.stack.001.parameters": "fixture.json",
            "desired.stack.001.deployOrder": "1",
            "display.stack.001.comment": "テスト用のスタック",
        },
    )
    json_file(root / "infra/cloudformation/templates/fixture.yaml", template())
    json_file(root / "infra/cloudformation/parameters" / TARGET / "fixture.json", [])
    git(root, "add", ".")
    git(root, "commit", "-qm", "Synthetic comparison inputs")


def workspace(root):
    base_inputs(root)
    files = [
        str(directory / (service + suffix))
        for directory, suffix in ((MODEL, ".properties"), (DESIGN, ".md"))
        for service in SERVICES
    ]
    target, state = start_repository(root, files=files)
    task_file = state["task_file"]
    path = target / task_file
    path.write_text(
        path.read_text(encoding="utf-8")
        .replace(
            "- Task type: `governance`",
            "- Task type: `design`\n- Workflow: `update`\n"
            "- AWS API execution: `forbidden`\n- deploy/apply: `forbidden`",
        )
        .replace(
            "- `framework`",
            "\n".join(f"- `{TARGET}/{service}`" for service in SERVICES),
        ),
        encoding="utf-8",
    )
    return target, task_file


def selected_revision(root, name):
    if name != "tasks/example.md":
        raise ValueError("different Task has no authority for this fixture: " + name)
    return git_revision(root, name)


def cli(entry, *args, ok=True):
    output, errors = io.StringIO(), io.StringIO()
    with redirect_stdout(output), redirect_stderr(errors):
        result = entry(list(map(str, args)))
    assert (result == 0) == ok, output.getvalue() + errors.getvalue()
    return output.getvalue() if ok else errors.getvalue() + output.getvalue()


def model_cli(root, command, *args, ok=True):
    rooted = [
        root / arg if isinstance(arg, Path) and not arg.is_absolute() else arg
        for arg in args
    ]
    return cli(model_main, command, *rooted, ok=ok)


def candidate_files(candidate, values):
    for service, data in zip(SERVICES, values, strict=True):
        # The external candidate has explicit topology for the fixture author only.
        path = candidate / MODEL / (service + ".properties")
        for part, content in split(path, data).items():
            part.parent.mkdir(parents=True, exist_ok=True)
            part.write_text(content, encoding="utf-8")


@it_case
def check_project_profile_details():
    domain = "DataZone.Domain"
    blueprint = "DataZone.EnvironmentBlueprintConfiguration"
    profile = "DataZone.ProjectProfile"
    pending = "PENDING_DEPLOY"
    env = "EnvironmentConfigurations[]"
    override = f"{env}.ConfigurationParameters.ParameterOverrides[]"
    resources = [
        (
            domain,
            "Domain",
            {"Name": "dzdm-fixture-dev"},
            {"Id": pending, "RootDomainUnitId": pending},
        ),
        (
            blueprint,
            "Blueprint",
            {
                "DomainIdentifier": ref(domain, "Id"),
                "EnvironmentBlueprintIdentifier": "tooling",
                "EnabledRegions[]": REGION,
            },
            {"DomainId": pending, "EnvironmentBlueprintId": pending},
        ),
    ]
    for name in ("pii", "standard"):
        settings = [
            ("Name", f"dzpp-fixture-dev-{name}"),
            ("DomainIdentifier", ref(domain, "Id")),
            ("DomainUnitIdentifier", ref(domain, "RootDomainUnitId")),
            ("Status", "ENABLED"),
            ("UseDefaultConfigurations", False),
            (f"{env}.Name", "Tooling"),
            (f"{env}.EnvironmentBlueprintId", ref(blueprint, "EnvironmentBlueprintId")),
            (f"{env}.DeploymentMode", "ON_CREATE"),
            (f"{env}.AwsAccount.AwsAccountId", ACCOUNT),
            (f"{env}.AwsRegion.RegionName", REGION),
        ]
        for number in range(1, 10):
            settings.extend(
                [
                    (f"{override}.Name", f"setting{number}"),
                    (f"{override}.Value", f"{name}-{number}"),
                    (f"{override}.IsEditable", False),
                ]
            )
        resources.append((profile, name.title(), settings, {"Identifier": pending}))

    with fixture() as root:
        json_file(
            root / "project.json",
            {
                "projectName": "fixture",
                "targets": [
                    {
                        "environment": "dev",
                        "alias": "cde",
                        "awsAccountId": ACCOUNT,
                        "awsRegion": REGION,
                        "iacEngine": "cloudformation",
                    }
                ],
            },
        )
        model = write_model(
            root / "model/dev/cde/datazone.properties",
            model_service("datazone", resources),
        )
        source = model.read_bytes()
        git(root, "add", ".")
        git(root, "commit", "-qm", "Synthetic ProjectProfile Model")
        task = "tasks/profile-view.md"
        design = "docs/designs/dev/cde/datazone.md"
        files = f"- `{task}`\n- `{design}`\n"
        start(
            root,
            task,
            "## Task contract\n- Task type: `migration`\n- Task status: `running`\n"
            "## Validation scope\n- `dev/cde/datazone`\n"
            "## Required changes\n- [R1] Generate the ProjectProfile design.\n"
            "## Acceptance checks\n- [R1] `check:framework.generated-service-model`\n"
            f"## Modified files\n{files}## Allowed paths\n{files}",
        )
        sync = module("sync-model.py", "blueprint_sync_model").main
        args = ("--repository-root", root, "--scope", "dev/cde/datazone")
        with patch.dict(os.environ, {"BLUEPRINT_TASK_FILE": task}):
            cli(sync, *args, "--write")
            cli(sync, *args)
        assert model.read_bytes() == source
        view = (root / design).read_text(encoding="utf-8")
        for name in ("pii", "standard"):
            detail = view.split(f"### {profile}: dzpp-fixture-dev-{name}\n")[1]
            rows = [
                line.split(" | ")[1:3]
                for line in detail.split("\n### ", 1)[0].splitlines()
                if line.startswith("| ") and line[2].isdigit()
            ]
            display_env = "EnvironmentConfigurations[1]"
            expected = [
                ["Identifier", "`PENDING_DEPLOY`"],
                ["DomainIdentifier", "[PENDING_DEPLOY](#resource-DataZone_Domain_001)"],
                ["DomainUnitIdentifier", "[PENDING_DEPLOY](#resource-DataZone_Domain_001)"],
                [f"{display_env}.AwsAccount.AwsAccountId", f"`{ACCOUNT}`"],
                [f"{display_env}.AwsRegion.RegionName", f"`{REGION}`"],
            ]
            for number in range(1, 10):
                path = f"{display_env}.ConfigurationParameters.ParameterOverrides[{number}]"
                expected.extend(
                    [
                        [f"{path}.IsEditable", "`false`"],
                        [f"{path}.Name", f"`setting{number}`"],
                        [f"{path}.Value", f"`{name}-{number}`"],
                    ]
                )
            expected.extend(
                [
                    [f"{display_env}.DeploymentMode", "`ON_CREATE`"],
                    [
                        f"{display_env}.EnvironmentBlueprintId",
                        "[PENDING_DEPLOY](#resource-DataZone_EnvironmentBlueprintConfiguration_001)",
                    ],
                    [f"{display_env}.Name", "`Tooling`"],
                    ["Name", f"`dzpp-fixture-dev-{name}`"],
                    ["Status", "`ENABLED`"],
                    ["UseDefaultConfigurations", "`false`"],
                ]
            )
            assert rows == expected, (name, rows)


@it_case
def check_unified_studio_flow():
    with (
        fixture() as root,
        tempfile.TemporaryDirectory() as temporary,
        publication_repository(selected_revision),
    ):
        target, task = workspace(root)
        candidate = Path(temporary).resolve()
        models = [MODEL / (service + ".properties") for service in SERVICES]
        for confirmed in (False, True):
            candidate_files(candidate, candidate_values(confirmed=confirmed))
            selected = task if confirmed else task.replace("/", "\\")
            result = json.loads(
                model_cli(
                    target,
                    "edit",
                    *models,
                    "--candidate",
                    candidate,
                    "--task-file",
                    selected,
                )
            )
            assert result["status"] == "saved" and len(result["paths"]) == 2, result
            with patch.dict(os.environ, {"BLUEPRINT_TASK_FILE": selected}):
                sync = module("sync-model.py", "blueprint_sync_model").main
                cli(
                    sync,
                    "--repository-root",
                    target,
                    "--write",
                    *(
                        token
                        for service in SERVICES
                        for token in ("--scope", TARGET + "/" + service)
                    ),
                )
            view = (target / DESIGN / "datazone.md").read_text(encoding="utf-8")
            assert "### DataZone.PolicyGrant" in view and "RootDomainUnitId" in view, (
                view
            )
            assert ("PENDING_DEPLOY" in view) is not confirmed, view
            records = Comparison(target, "dev", ACCOUNT, SERVICES).run()
            matched = {
                item["property"] for item in records if item["category"] == "matched"
            }
            assert {
                "DataZone.PolicyGrant.Detail",
                "DataZone.PolicyGrant.Principal",
                "DataZone.PolicyGrant.EntityIdentifier",
                "DataZone.Project.ProjectExecutionRole",
                "DataZone.Project.ProjectProfileId",
                "DataZone.ProjectProfile.EnvironmentConfigurations",
                "DataZone.Connection.Props",
                "IAM.Role.AssumeRolePolicyDocument",
            } <= matched, records
            assert {item["category"] for item in records} == {"matched", "excluded"}, (
                records
            )
            assert_aws_values(target, confirmed=confirmed)
        document = template()
        document["Resources"]["Grant"]["Properties"]["Detail"][
            "CreateProjectFromProjectProfile"
        ]["IncludeChildDomainUnits"] = True
        json_file(target / "infra/cloudformation/templates/fixture.yaml", document)
        assert any(
            item["category"] == "difference"
            and item["property"].startswith("DataZone.PolicyGrant.Detail")
            for item in Comparison(target, "dev", ACCOUNT, SERVICES).run()
        )


def assert_aws_values(target, *, confirmed):
    aws = module("model/adapters/aws.py", "model.adapters.aws")
    context = aws.Context(
        target,
        {
            "environment": "dev",
            "directory": ACCOUNT,
            "awsRegion": REGION,
            "awsAccountId": ACCOUNT,
        },
    )
    grant = next(
        r
        for r in context.model(target / MODEL / "datazone.properties").resources
        if r.kind == "DataZone.PolicyGrant"
    )
    (role,) = context.model(target / MODEL / "iam.properties").resources
    payload = {
        "DomainIdentifier": "dzd_domain",
        "GrantId": "Grant01234",
        "EntityIdentifier": "rootunit",
        "EntityType": "DOMAIN_UNIT",
        "PolicyType": "CREATE_PROJECT_FROM_PROJECT_PROFILE",
        "Detail": {"CreateProjectFromProjectProfile": {"ProjectProfiles": ["profile"]}},
    }
    with patch.object(context, "_call") as call:
        if not confirmed:
            for resource, prop in (
                (grant, "EntityIdentifier"),
                (role, "AssumeRolePolicyDocument"),
            ):
                with TestCase().assertRaises(aws.Unresolved):
                    resource.value(prop)
            call.assert_not_called()
            return
        call.return_value = {
            "Account": ACCOUNT,
            "Arn": f"arn:aws:iam::{ACCOUNT}:role/fixture",
        }
        assert context.verify() == ACCOUNT
        expected = policy(
            f"arn:aws:datazone:{REGION}:{ACCOUNT}:domain/dzd_domain",
            "project",
            "dzd_domain",
            "connection",
        )
        expected["Statement"][0]["Condition"]["ArnLike"]["aws:PrincipalArn"] = (
            f"arn:aws:iam::{ACCOUNT}:role/project-project-connection"
        )
        assert role.value("AssumeRolePolicyDocument") == expected
        assert grant.value("EntityIdentifier") == "rootunit"
        call.reset_mock()
        call.return_value = {"ResourceDescription": {"Properties": encoded(payload)}}
        records = {
            row["propertiesKey"]: row for row in aws.compare_resource(context, grant)
        }
        principal = records["DataZone.PolicyGrant.Principal"]
        assert (
            principal["status"] == "local_metadata" and principal["awsValue"] is None
        ), records
        assert records["DataZone.PolicyGrant.Detail"]["status"] == "match", records
        call.assert_called_once_with(
            "cloudcontrol",
            "get_resource",
            TypeName="AWS::DataZone::PolicyGrant",
            Identifier="dzd_domain|Grant01234|rootunit|DOMAIN_UNIT|CREATE_PROJECT_FROM_PROJECT_PROFILE",
        )


@it_case
def check_invalid_candidates_and_task_selection():
    with (
        fixture() as root,
        tempfile.TemporaryDirectory() as temporary,
        publication_repository(selected_revision),
    ):
        target, task = workspace(root)
        candidate = Path(temporary).resolve()
        models = [MODEL / (service + ".properties") for service in SERVICES]
        datazone, iam = candidate_values(confirmed=False)
        edit = ("edit", *models, "--candidate", candidate)
        principal_key = "desired.row.003-007.value"
        for invalid in (
            {"User": {"UserIdentifier": "fixture"}, "Project": {}},
            {},
            {"User": {"UserIdentifier": 3}},
        ):
            candidate_files(
                candidate,
                ({**datazone, principal_key: "`" + encoded(invalid) + "`"}, iam),
            )
            result = model_cli(target, *edit, "--task-file", task, ok=False)
            assert "oneOf" in result, result
        detail_key = "desired.row.003-006.value"
        candidate_files(
            candidate,
            (
                {**datazone, detail_key: '`{"CreateProject":{},"CreateGlossary":{}}`'},
                iam,
            ),
        )
        assert "oneOf" in model_cli(target, *edit, "--task-file", task, ok=False)
        entity_key = "desired.row.003-003.value"
        candidate_files(
            candidate,
            (
                {
                    **datazone,
                    entity_key: "`" + encoded(ref("DataZone.Domain", "Id")) + "`",
                },
                iam,
            ),
        )
        assert "INVALID_ATTRIBUTE" in model_cli(
            target, *edit, "--task-file", task, ok=False
        )

        document_key = "desired.row.001-002.document"
        bad_values = (
            policy(
                ref("DataZone.Domain", "Id"),
                ref("DataZone.Project", "Id"),
                ref("DataZone.Domain", "Id"),
                ref("DataZone.Connection", "ConnectionId"),
            ),
            policy(
                ref("DataZone.Domain", "Arn"),
                ref("DataZone.Project", "Ref"),
                ref("DataZone.Domain", "Id"),
                ref("DataZone.Connection", "ConnectionId"),
            ),
            policy(
                ref("DataZone.Domain", "Arn"),
                ref("DataZone.Project", "Id"),
                ref("DataZone.Domain", "Arn"),
                ref("DataZone.Connection", "ConnectionId"),
            ),
            policy(
                ref("DataZone.Domain", "Arn"),
                ref("DataZone.Project", "Id"),
                ref("DataZone.Domain", "Id"),
                ref("DataZone.Connection", "DomainId"),
            ),
        )
        direct_id = json.loads(iam[document_key])
        direct_id["Statement"][0]["Condition"]["ArnLike"]["aws:PrincipalArn"] = ref(
            "DataZone.Project", "Id"
        )
        for document in (*bad_values, direct_id):
            candidate_files(
                candidate, (datazone, {**iam, document_key: encoded(document)})
            )
            result = model_cli(target, *edit, "--task-file", task, ok=False)
            assert (
                "MODEL_REF_INVALID_ATTRIBUTE" in result
                or "MODEL_REF_TYPE_MISMATCH" in result
            ), result

        candidate_files(candidate, (datazone, iam))
        contract = target / task
        original = contract.read_text(encoding="utf-8")
        other = "tasks/other.md"
        start(target, other, original.replace(task, other))
        for selector in (
            r"..\tasks\other.md",
            r"tasks\..\other.md",
            "C:/tasks/other.md",
            str(target / task),
        ):
            assert "invalid task selector" in model_cli(
                target, *edit, "--task-file", selector, ok=False
            )
        assert "other" in model_cli(
            target, *edit, "--task-file", r"tasks\other.md", ok=False
        )
        for status in ("suspend", "completed"):
            contract.write_text(
                original.replace("status: `running`", f"status: `{status}`"),
                encoding="utf-8",
            )
            assert model_cli(target, *edit, "--task-file", task, ok=False)
        contract.write_text(
            original.replace(f"- `{models[1].as_posix()}`\n", ""), encoding="utf-8"
        )
        assert "unregistered Model candidate path" in model_cli(
            target, *edit, "--task-file", task, ok=False
        )
        contract.write_text(original, encoding="utf-8")
        (candidate / models[1]).unlink()
        assert "complete properties candidate" in model_cli(
            target, *edit, "--task-file", task, ok=False
        )
        assert all(not (target / path).exists() for path in models)


@it_case
def check_candidate_input_detection_and_rollback():
    with (
        fixture() as root,
        tempfile.TemporaryDirectory() as temporary,
        publication_repository(selected_revision),
    ):
        target, task = workspace(root)
        candidate = Path(temporary).resolve()
        models = [target / MODEL / (service + ".properties") for service in SERVICES]
        scopes = {("dev", ACCOUNT, service) for service in SERVICES}
        candidate_files(candidate, candidate_values(confirmed=False))
        model_cli(
            target, "edit", *models, "--candidate", candidate, "--task-file", task
        )
        ids = dependency_index.location(target)
        before = {path: path.read_bytes() for path in models}
        index_before = dependency_index.read_sealed(target, ids)
        candidate_files(candidate, candidate_values(confirmed=True))
        external = candidate / MODEL / "iam.properties"
        external.write_text(
            external.read_text(encoding="utf-8") + "# candidate comment\n",
            encoding="utf-8",
        )

        with edit_write_context(target, scopes, task) as context:
            proposals = batch_sources(target, candidate, models, context)
            with patch.object(
                change,
                "validate_saves",
                side_effect=partial(
                    validate_then_edit, change.validate_saves, external
                ),
            ):
                with TestCase().assertRaisesRegex(ValueError, "inputs changed"):
                    publish_candidates(proposals, context)
        assert {path: path.read_bytes() for path in before} == before
        assert dependency_index.read_sealed(target, ids) == index_before

        with edit_write_context(target, scopes, task.replace("/", "\\")) as context:
            proposals = batch_sources(target, candidate, models, context)
            with patch.object(
                sources.sync_files,
                "save_files",
                side_effect=partial(fail_after_first_write, models, before),
            ):
                with TestCase().assertRaisesRegex(
                    OSError, "injected second Model write failure"
                ):
                    publish_candidates(proposals, context)
        assert {path: path.read_bytes() for path in before} == before
        index_after = dependency_index.read_sealed(target, ids)
        assert index_before["models"] == index_after["models"]
        assert all(
            index_after["files"][path.relative_to(target).as_posix()]
            == dependency_index.revision(path)
            for path in models
        )
        assert (
            load_model(models[0]).authoritative["observed.row.001-001.value"]
            == "PENDING_DEPLOY"
        )
        model_cli(
            target, "edit", *models, "--candidate", candidate, "--task-file", task
        )


def batch_sources(target, candidate, models, context):
    baselines = [edit_base(entry, context.snapshot) for entry in models]
    return candidate_source_sets(target, candidate, baselines, reads=context.snapshot)


def validate_then_edit(validate, external, *args):
    result = validate(*args)
    external.write_text(
        external.read_text(encoding="utf-8") + "# concurrent\n", encoding="utf-8"
    )
    return result


def fail_after_first_write(models, before, output):
    path = models[0]
    assert set(output) == set(models)
    path.write_text(output[path], encoding="utf-8")
    assert path.read_bytes() != before[path]
    raise OSError("injected second Model write failure")


if __name__ == "__main__":
    check_project_profile_details()
    check_unified_studio_flow()
    check_invalid_candidates_and_task_selection()
    check_candidate_input_detection_and_rollback()
