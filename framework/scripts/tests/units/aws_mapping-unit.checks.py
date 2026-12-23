#!/usr/bin/env python3
"""Focused checks; test sources define the current verification responsibilities."""

import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as _CallbackState

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from threading import Barrier, Event

import aws_mapping_catalog
import aws_mapping_catalog as _imports_aws_mapping_catalog
import aws_mapping_compare
import pytest
import utils.aws_mappings as providers
import utils.mapping_runtime as _mapping_runtime
import utils.mapping_types as _mapping_types
from botocore.session import get_session
from support.aws_mapping_fixtures import (
    BASELINE,
    CHANNEL,
    RECORDER,
    ROOT,
    FrozenInstanceError,
    Path,
    TemporaryDirectory,
    astuple,
    aws_mapping,
    display_rows,
    hashlib,
    input_scope,
    json,
    m,
    module,
    patch,
    sys,
)
from support.pytest_cli import run
from utils.aws_catalogs import Catalogs
from utils.aws_mappings import Mappings, mapping_alias, mappings_for, owners
from utils.aws_schemas import Schemas
from utils.aws_sdk import Sdk
from utils.function_wrapper import BoundCallback as _bind_framework_callback
from utils.input_cache import memo_table

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


def check_payload_selection():
    mapping = aws_mapping.registry(ROOT, "config")
    original_fields = mapping.fields
    role = "arn:aws:iam::123456789012:role/aws-service-role/config.amazonaws.com/AWSServiceRoleForConfig"
    recorder = {
        "name": "recorder-fixture",
        "roleARN": role,
        "recordingGroup": {
            "allSupported": False,
            "includeGlobalResourceTypes": True,
            "resourceTypes": ["AWS::S3::Bucket", "AWS::EC2::VPC"],
            "exclusionByResourceTypes": {"resourceTypes": []},
            "recordingStrategy": {"useOnly": "ALL_SUPPORTED_RESOURCE_TYPES"},
        },
        "recordingMode": {
            "recordingFrequency": "CONTINUOUS",
            "recordingModeOverrides": [
                {
                    "description": "first",
                    "recordingFrequency": "DAILY",
                    "resourceTypes": ["AWS::EC2::VPC"],
                },
                {
                    "description": "second",
                    "recordingFrequency": "CONTINUOUS",
                    "resourceTypes": ["AWS::S3::Bucket"],
                },
            ],
        },
    }
    channel = {
        "name": "channel-fixture",
        "s3BucketName": "fixture-bucket",
        "s3KeyPrefix": "config/",
        "configSnapshotDeliveryProperties": {"deliveryFrequency": "TwentyFour_Hours"},
        "s3KmsKeyArn": "arn:aws:kms:ap-northeast-1:123456789012:key/fixture",
        "snsTopicARN": "arn:aws:sns:ap-northeast-1:123456789012:fixture",
    }

    # Read every catalog leaf, including excluded fields; preserve SDK types/array grouping.
    payloads = {"recorder": recorder, "channel": channel}
    extracted = {
        key: m.select(payloads[prop.field.getter], prop.field.path)
        for key, prop in mapping.properties.items()
    }
    assert extracted[CHANNEL + ".S3KeyPrefix"] == "config/"
    assert (
        extracted[CHANNEL + ".ConfigSnapshotDeliveryProperties.DeliveryFrequency"]
        == "TwentyFour_Hours"
    )
    assert extracted[RECORDER + ".RecordingGroup.AllSupported"] is False
    assert extracted[
        RECORDER + ".RecordingMode.RecordingModeOverrides[].ResourceTypes"
    ] == [["AWS::EC2::VPC"], ["AWS::S3::Bucket"]]
    assert (
        m.select({}, mapping.properties[CHANNEL + ".S3KeyPrefix"].field.path)
        == m.MISSING
    )
    assert m.select({"s3KeyPrefix": None}, "s3KeyPrefix") is None
    assert m.select({"s3KeyPrefix": ""}, "s3KeyPrefix") == ""
    shown = [
        prop.name
        for key, prop in mapping.properties.items()
        if key.startswith(CHANNEL + ".") and prop.show
    ]
    assert shown == ["Name", "S3BucketName"]
    assert mapping.properties[RECORDER + ".RoleARN"].name == "RoleName"
    assert all(
        not prop.show and not prop.include
        for key, prop in mapping.properties.items()
        if key not in original_fields
    )


@input_scope
def check_v3_registry():
    types, supported, identities, getters, apis = set(), set(), 0, 0, []
    properties, definitions, metadata = {}, {}, {}
    paths = sorted((ROOT / "framework/mappings/aws").glob("*.yaml"))
    assert len(paths) == 51
    for path in paths:
        document = aws_mapping.yaml_read(path.read_text(encoding="utf-8"))
        assert type(document["version"]) is int and document["version"] == 3
        mapping = aws_mapping.registry(ROOT, path.stem)
        runtime = aws_mapping.runtime_registry(ROOT, path.stem)
        runtime_properties = _imports_aws_mapping_catalog.runtime_properties
        assert (
            runtime.properties
            == aws_mapping.Registry(
                ROOT, path.stem, document, runtime_properties(ROOT, path.stem, document)
            ).properties
        )
        assert dict(runtime.getters) == dict(mapping.getters)
        assert runtime.identities == mapping.identities
        assert mapping.resource_types == document["resourceTypes"].keys()
        assert not types & mapping.resource_types
        types.update(mapping.resource_types)
        properties[path.stem] = {
            r: v["properties"] for r, v in document["resourceTypes"].items()
        }
        definitions[path.stem] = document["getters"]
        adapter_getters = {
            name: tuple(value["resources"])
            for name, value in mapping.getters.items()
            if value["kind"] == "adapter"
        }
        assert mapping.adapter_resource_types == {
            r for resources in adapter_getters.values() for r in resources
        }
        if path.stem not in m.SERVICES:
            assert not mapping.adapter_resource_types and not mapping.identities
            continue
        adapter = m.service_module(path.stem)
        assert all(
            not hasattr(adapter, name)
            for name in ("RESOURCE_TYPES", "IDENTITIES", "GETTERS")
        )
        metadata[path.stem] = {
            "RESOURCE_TYPES": sorted(mapping.adapter_resource_types),
            "IDENTITIES": {
                r: astuple(value) for r, value in mapping.identities.items()
            },
            "GETTERS": adapter_getters,
            "APIS": sorted(adapter.APIS),
        }
        supported.update(mapping.adapter_resource_types)
        identities += len(mapping.identities)
        getters += len(adapter_getters)
        apis.extend(adapter.APIS)
    assert (
        len(types),
        len(supported),
        identities,
        getters,
        len(apis),
        len(set(apis)),
    ) == (204, 53, 51, 66, 89, 88)
    stack = m.service_module("cloudformation-stacks")
    assert stack.STACK_TYPE == "CloudFormation.Stack"
    assert all(
        not hasattr(stack, name) for name in ("RESOURCE_TYPES", "IDENTITIES", "GETTERS")
    )
    metadata["cloudformation-stacks"] = {
        "RESOURCE_TYPES": ("CloudFormation.Stack",),
        "IDENTITIES": {},
        "APIS": sorted(stack.APIS),
    }
    tgw_properties = {
        "EC2.TransitGateway": {
            "Id",
            "AmazonSideAsn",
            "Description",
            "DnsSupport",
            "DefaultRouteTableAssociation",
            "DefaultRouteTablePropagation",
            "AutoAcceptSharedAttachments",
            "VpnEcmpSupport",
        },
        "EC2.TransitGatewayRouteTable": {
            "TransitGatewayRouteTableId",
            "TransitGatewayId",
        },
        "EC2.TransitGatewayRoute": {
            "TransitGatewayRouteTableId",
            "DestinationCidrBlock",
            "TransitGatewayAttachmentId",
            "Blackhole",
        },
        "EC2.TransitGatewayRouteTableAssociation": {
            "TransitGatewayRouteTableId",
            "TransitGatewayAttachmentId",
        },
        "EC2.TransitGatewayRouteTablePropagation": {
            "TransitGatewayRouteTableId",
            "TransitGatewayAttachmentId",
        },
    }
    assert sum(map(len, tgw_properties.values())) == 18
    baseline_properties = deepcopy(properties)
    # Check additions separately before comparing the pre-existing registry snapshot.
    for kind in ("EC2.VPCEndpointService", "EC2.VPCEndpointServicePermissions"):
        getter = "provider-" + kind.lower().replace(".", "-")
        definition = definitions["ec2"].pop(getter)
        assert definition["identifier"] == ["/properties/ServiceId"]
        assert definition["resourceType"] == kind
        fields = baseline_properties["ec2"].pop(kind)
        for path, field in fields.items():
            assert field["model"]["include"] and field["display"]["show"]
            if path == "ContributorInsightsEnabled":
                assert field["access"] == ["write-only"] and "aws" not in field
            else:
                assert field["aws"] == {
                    "getter": getter,
                    "path": path,
                    "normalize": "set"
                    if path in {
                        "SupportedRegions",
                        "SupportedIpAddressTypes",
                        "AllowedPrincipals",
                        "TransitGatewayAttachmentAllowedPrincipals",
                    }
                    else "typed",
                }
    for resource, paths in {
        "Listener": "DefaultActions LoadBalancerArn Port Protocol",
        "LoadBalancer": "Name Type Scheme SecurityGroups[] Subnets[] EnforceSecurityGroupInboundRulesOnPrivateLinkTraffic IpAddressType",
        "TargetGroup": "Name TargetType Targets[].Id Targets[].Port Targets[].AvailabilityZone Port Protocol VpcId",
    }.items():
        fields = baseline_properties["elastic-load-balancing-v2"][
            "ElasticLoadBalancingV2." + resource
        ]
        for path in paths.split() + ["Tags[].Key", "Tags[].Value"]:
            field = fields[path]
            assert field["model"]["include"] and field["display"]["show"]
            field["model"]["include"] = field["display"]["show"] = False
    auto_mount = baseline_properties["sagemaker"]["SageMaker.Domain"][
        "DefaultUserSettings.AutoMountHomeEFS"
    ]
    assert auto_mount["model"]["include"] is True
    assert auto_mount["display"]["show"] is True
    auto_mount["model"]["include"] = False
    auto_mount["display"]["show"] = False
    home_efs = baseline_properties["sagemaker"]["SageMaker.Domain"].pop(
        "HomeEfsFileSystemCreation"
    )
    assert home_efs == {
        "model": {"include": True},
        "display": {"show": True, "name": "HomeEfsFileSystemCreation"},
        "access": ["read-write"],
        "aws": {
            "getter": "provider-sagemaker-domain",
            "path": "HomeEfsFileSystemCreation",
            "normalize": "typed",
        },
    }
    trigger = baseline_properties["glue"].pop("Glue.Trigger")
    trigger_getter = definitions["glue"].pop("provider-glue-trigger")
    assert trigger_getter["identifier"] == ["/properties/Name"]
    assert trigger["StartOnCreation"]["source"]["classification"] == "local_metadata"
    assert all(
        definition["aws"]
        == {
            "getter": "provider-glue-trigger",
            "path": prop,
            "normalize": "typed",
        }
        for prop, definition in trigger.items()
        if prop != "StartOnCreation"
    )
    for prop, sdk_path in (
        (
            "EncryptionConfiguration.CloudWatchEncryption.KmsKeyArn",
            "EncryptionConfiguration.CloudWatchEncryption.KmsKeyArn",
        ),
        (
            "EncryptionConfiguration.S3Encryptions[].KmsKeyArn",
            "EncryptionConfiguration.S3Encryption[].KmsKeyArn",
        ),
    ):
        field = baseline_properties["glue"]["Glue.SecurityConfiguration"][prop]["aws"]
        assert field == {"getter": "base", "path": sdk_path, "normalize": "kms_arn"}
        field["normalize"] = "kms"
    for leaf in (
        "InputTransformer.InputPathsMap",
        "InputTransformer.InputTemplate",
        "RoleArn",
    ):
        path = f"Targets[].{leaf}"
        prop = baseline_properties["eventbridge"]["Events.Rule"][path]
        assert prop["model"]["include"] is True
        assert prop["display"]["show"] is True
        prop["model"]["include"] = False
        prop["display"]["show"] = False
        field = prop["aws"]
        assert field == {"getter": "targets", "path": path, "normalize": "typed"}
        field["getter"] = "provider-events-rule"
    namespace = baseline_properties["codepipeline"]["CodePipeline.Pipeline"][
        "Stages[].Actions[].Namespace"
    ]
    assert namespace["model"]["include"] is True
    assert namespace["display"]["show"] is True
    assert namespace["aws"] == {
        "getter": "base",
        "path": "stages[].actions[].namespace",
        "normalize": "typed",
    }
    namespace["model"]["include"] = False
    namespace["display"]["show"] = False
    namespace["aws"].update(
        getter="provider-codepipeline-pipeline", path="Stages[].Actions[].Namespace"
    )
    image_uri = baseline_properties["lambda"]["Lambda.Function"]["Code.ImageUri"]
    assert image_uri["model"]["include"] is True
    assert image_uri["aws"] == {
        "getter": "base",
        "path": "Code.ImageUri",
        "normalize": "typed",
    }
    image_uri["model"]["include"] = False
    image_uri["aws"]["getter"] = "sdk-lambda-function"
    dns = baseline_properties["quicksight"]["QuickSight.VPCConnection"]["DnsResolvers"][
        "aws"
    ]
    assert dns == {"getter": "vpc", "path": "DnsResolvers", "normalize": "typed"}
    dns["getter"] = "provider-quicksight-vpcconnection"
    set_identifier = baseline_properties["route53"]["Route53.RecordSet"][
        "SetIdentifier"
    ]
    assert set_identifier["model"]["include"] is True
    assert set_identifier["aws"] == {
        "getter": "record",
        "path": "SetIdentifier",
        "normalize": "typed",
    }
    set_identifier["model"]["include"] = False
    set_identifier["aws"]["getter"] = "provider-route53-recordset"
    settings = baseline_properties["lake-formation"].pop(
        "LakeFormation.DataLakeSettings"
    )
    admins = settings["Admins[].DataLakePrincipalIdentifier"]
    assert admins["model"]["include"] is True
    assert admins["display"]["show"] is True
    assert admins["aws"]["path"] == "DataLakeAdmins[].DataLakePrincipalIdentifier"
    assert settings["MutationType"]["source"]["classification"] == "local_metadata"
    assert (
        definitions["lake-formation"].pop("sdk-lakeformation-datalakesettings")[
            "operation"
        ]
        == "get_data_lake_settings"
    )
    del baseline_properties["lake-formation"]["LakeFormation.Resource"]
    del definitions["lake-formation"]["sdk-lakeformation-resource"]
    assert metadata.pop("sagemaker") == {
        "RESOURCE_TYPES": [],
        "IDENTITIES": {},
        "GETTERS": {},
        "APIS": [("sagemaker", "describe_space")],
    }
    assert metadata["lake-formation"]["APIS"] == [
        ("lakeformation", "describe_resource"),
        ("lakeformation", "get_data_lake_settings"),
        ("lakeformation", "list_resources"),
    ]
    del metadata["lake-formation"]
    assert metadata.pop("datazone") == {
        "RESOURCE_TYPES": [],
        "IDENTITIES": {},
        "GETTERS": {},
        "APIS": [
            ("datazone", "get_domain"),
            ("datazone", "get_project"),
            ("datazone", "list_domains"),
        ],
    }
    namespace = baseline_properties["quicksight"]["QuickSight.Group"]["Namespace"]
    assert namespace.pop("aws") == {
        "getter": "group-namespace",
        "path": "Namespace",
        "normalize": "typed",
    }
    namespace["source"] = {
        "kind": "model",
        "location": "desired row Namespace; describe_group request input",
        "constraint": "Existing fetch copies this verified request input; it is not an AWS response property.",
        "classification": "local_metadata",
    }
    account = baseline_properties["quicksight"]["QuickSight.Group"]["AwsAccountId"]
    assert account.pop("aws") == {
        "getter": "group-namespace",
        "path": "AwsAccountId",
        "normalize": "typed",
    }
    account["source"] = {
        "kind": "model",
        "location": "desired row AwsAccountId; describe_group request input",
        "constraint": "Existing fetch copies this verified request input; it is not an AWS response property.",
        "classification": "local_metadata",
    }
    del definitions["quicksight"]["group-namespace"]
    del metadata["quicksight"]["GETTERS"]["group-namespace"]
    metadata["quicksight"]["RESOURCE_TYPES"].remove("QuickSight.Group")
    connection = baseline_properties["datazone"]["DataZone.Connection"]
    glue_input = "Props.GlueProperties.GlueConnectionInput."
    connection_settings = {
        "AwsLocation.AccessRole",
        "AwsLocation.AwsAccountId",
        "AwsLocation.AwsRegion",
        "Configurations[].Classification",
        "Description",
        "DomainIdentifier",
        "Name",
        "ProjectIdentifier",
        glue_input + "AuthenticationConfiguration.AuthenticationType",
        glue_input + "AuthenticationConfiguration.KmsKeyArn",
        glue_input + "ConnectionType",
        glue_input + "Name",
        glue_input + "PhysicalConnectionRequirements.SecurityGroupIdList[]",
        glue_input + "PhysicalConnectionRequirements.SubnetId",
        glue_input + "ValidateForComputeEnvironments[]",
        "Scope",
    }
    assert not any(item["model"]["include"] for item in connection.values())
    assert {
        name for name, item in connection.items() if item["display"]["show"]
    } == connection_settings
    for name in connection_settings:
        connection[name]["display"]["show"] = False
    domain_id = baseline_properties["datazone"]["DataZone.Domain"]["Id"]["aws"]
    assert domain_id == {
        "getter": "sdk-datazone-domain",
        "path": "id",
        "normalize": "typed",
    }
    domain_id.update(getter="provider-datazone-domain", path="Id")
    domain_version = baseline_properties["datazone"]["DataZone.Domain"][
        "DomainVersion"
    ]["aws"]
    assert domain_version == {
        "getter": "sdk-datazone-domain",
        "path": "domainVersion",
        "normalize": "typed",
    }
    domain_version.update(getter="provider-datazone-domain", path="DomainVersion")
    root_unit = baseline_properties["datazone"]["DataZone.Domain"].pop("RootDomainUnitId")
    assert root_unit["access"] == ["read-only"]
    assert root_unit["aws"] == {
        "getter": "sdk-datazone-domain", "path": "rootDomainUnitId", "normalize": "typed",
    }
    profile = baseline_properties["datazone"]["DataZone.ProjectProfile"]
    for prop in profile.values():
        assert prop["model"]["include"] is True and prop["display"]["show"] is True
        prop["model"]["include"] = prop["display"]["show"] = False
    domain_unit = profile["DomainUnitIdentifier"]
    assert domain_unit.pop("source")["classification"] == "sdk_unavailable"
    domain_unit["aws"] = {
        "getter": "sdk-datazone-projectprofile",
        "path": "domainUnitId",
        "normalize": "typed",
    }
    definitions["datazone"]["sdk-datazone-projectprofile"] = {
        "kind": "sdk",
        "service": "datazone",
        "operation": "get_project_profile",
        "result": "$",
        "resourceType": "DataZone.ProjectProfile",
    }
    grant = baseline_properties["datazone"].pop("DataZone.PolicyGrant")
    assert set(grant) == {
        "GrantId", "DomainIdentifier", "EntityIdentifier", "EntityType",
        "PolicyType", "Detail", "Principal",
    }
    assert all(item["model"]["include"] and item["display"]["show"] for item in grant.values())
    assert grant["Detail"]["aws"]["normalize"] == "json"
    assert "aws" not in grant["Principal"]
    assert grant["Principal"]["source"]["classification"] == "local_metadata"
    assert definitions["datazone"].pop("provider-datazone-policygrant")["identifier"] == [
        "/properties/DomainIdentifier", "/properties/GrantId", "/properties/EntityIdentifier",
        "/properties/EntityType", "/properties/PolicyType",
    ]
    metadata["quicksight"]["APIS"].remove(("quicksight", "describe_group"))
    table_id = baseline_properties["glue"]["Glue.Table"]["Id"]
    assert table_id["model"]["include"] and table_id["source"] == {
        "kind": "provider-output",
        "location": "CloudFormation Glue.Table Id",
        "constraint": "Glue GetTable returns Name, CatalogId and DatabaseName but does not return the CloudFormation Id.",
        "classification": "sdk_unavailable",
    }
    del table_id["source"]
    table_id["aws"] = {"getter": "base", "path": "Name", "normalize": "typed"}
    for kind, selected in tgw_properties.items():
        actual = properties["ec2"][kind]
        assert {
            name for name, prop in actual.items() if prop["model"]["include"]
        } == selected, kind
        assert {
            name for name, prop in actual.items() if prop["display"]["show"]
        } == selected, kind
        for name in selected:
            assert actual[name]["model"]["include"] is True, (kind, name)
            assert actual[name]["display"]["show"] is True, (kind, name)
            # Restore only the two authorized flags in a test-local copy for the original hash.
            baseline_properties["ec2"][kind][name]["model"]["include"] = False
            baseline_properties["ec2"][kind][name]["display"]["show"] = False
    bucket_properties = baseline_properties["s3"]["S3.Bucket"]
    for field in (
        "AllowedHeaders",
        "AllowedMethods",
        "AllowedOrigins",
        "ExposedHeaders",
    ):
        key = f"CorsConfiguration.CorsRules[].{field}"
        prop = bucket_properties.pop(key)
        assert prop["model"] == {"include": True}
        display = key.replace("ExposedHeaders", "ExposeHeaders")
        assert prop["display"] == {"show": True, "name": display}
        assert prop["access"] == ["read-write"]
        assert prop["aws"] == {
            "getter": "provider-s3-bucket",
            "path": key,
            "normalize": "typed",
        }

    replication = {
        name: prop
        for name, prop in properties["s3"]["S3.Bucket"].items()
        if name.startswith("ReplicationConfiguration.")
    }
    assert len(replication) == 21
    for name, prop in replication.items():
        assert prop["model"]["include"] is True and prop["display"]["show"] is True
        assert prop["aws"]["getter"] == "replication"
        baseline = baseline_properties["s3"]["S3.Bucket"][name]
        baseline["aws"]["getter"] = "provider-s3-bucket"
        baseline["model"]["include"] = baseline["display"]["show"] = False
    policy_id = baseline_properties["sqs"]["SQS.QueuePolicy"]["Id"]["source"]
    assert policy_id["constraint"] == (
        "CloudFormation Fn::GetAtt Id is a provider-assigned ID; SQS GetQueueAttributes "
        "returns the policy document but cannot independently verify this ID."
    )
    policy_id["constraint"] = (
        "SQS has no independent QueuePolicy resource ID; GetQueueAttributes returns only the queue policy document."
    )
    notifications_path = (
        "NotificationConfiguration.EventBridgeConfiguration.EventBridgeEnabled"
    )
    notifications = baseline_properties["s3"]["S3.Bucket"][notifications_path]["aws"]
    assert notifications == {
        "getter": "notifications",
        "path": "EventBridgeEnabled",
        "normalize": "typed",
    }
    notifications.update(getter="provider-s3-bucket", path=notifications_path)
    for leaf in ("Event", "Function"):
        path = f"LambdaConfigurations[].{leaf}"
        key = "NotificationConfiguration." + path
        prop = baseline_properties["s3"]["S3.Bucket"][key]
        assert prop["model"]["include"] and prop["display"]["show"]
        assert prop["aws"] == {
            "getter": "notifications",
            "path": path,
            "normalize": "typed",
        }
        prop["aws"].update(getter="provider-s3-bucket", path=key)
        prop["model"]["include"] = prop["display"]["show"] = False
    scheduler_input = baseline_properties["eventbridge"]["Scheduler.Schedule"][
        "Target.Input"
    ]
    assert scheduler_input["model"]["include"] and scheduler_input["display"]["show"]
    scheduler_input["model"]["include"] = scheduler_input["display"]["show"] = False
    assert definitions["s3"].pop("notifications") == {
        "kind": "adapter",
        "resources": ["S3.Bucket"],
    }
    assert metadata["s3"]["GETTERS"].pop("notifications") == ("S3.Bucket",)
    metadata["s3"]["APIS"].remove(("s3", "get_bucket_notification_configuration"))
    assert definitions["s3"].pop("replication") == {
        "kind": "adapter",
        "resources": ["S3.Bucket"],
    }
    assert metadata["s3"]["GETTERS"].pop("replication") == ("S3.Bucket",)
    metadata["s3"]["APIS"].remove(("s3", "get_bucket_replication"))
    plan_id = baseline_properties["guardduty"]["GuardDuty.MalwareProtectionPlan"][
        "MalwareProtectionPlanId"
    ]["aws"]
    assert plan_id["getter"] == "provider-guardduty-plan"
    plan_id["getter"] = "plan"
    assert definitions["guardduty"].pop("provider-guardduty-plan") == {
        "kind": "cloudcontrol",
        "service": "cloudcontrol",
        "operation": "get_resource",
        "result": "ResourceDescription.Properties",
        "resourceType": "GuardDuty.MalwareProtectionPlan",
        "identifier": ["/properties/MalwareProtectionPlanId"],
    }
    for name in ("Tags[].Key", "Tags[].Value"):
        field = baseline_properties["guardduty"]["GuardDuty.MalwareProtectionPlan"][
            name
        ]["aws"]
        assert field["getter"] == "plan"
        field["getter"] = "provider-guardduty-malwareprotectionplan"
    definitions["guardduty"]["provider-guardduty-malwareprotectionplan"] = {
        "kind": "cloudcontrol",
        "service": "cloudcontrol",
        "operation": "get_resource",
        "result": "ResourceDescription.Properties",
        "resourceType": "GuardDuty.MalwareProtectionPlan",
        "identifier": ["/properties/MalwareProtectionPlanId"],
    }
    project_id = baseline_properties["codebuild"]["CodeBuild.Project"]["Id"]
    assert project_id["model"]["include"] is True
    assert project_id["display"]["show"] is False
    project_id["display"]["show"] = True
    assert "AvailabilityZone" not in properties["ec2"]["EC2.Instance"]
    assert set(baseline_properties["ssm"].pop("SSM.ServiceSetting")) == {
        "SettingId",
        "SettingValue",
    }
    assert definitions["ssm"].pop("provider-ssm-servicesetting")["identifier"] == [
        "/properties/Arn"
    ]
    for name in (
        "CloudConnector",
        "Document",
        "OpsItem",
        "Parameter",
        "ResourceDataSync",
        "ResourcePolicy",
    ):
        assert baseline_properties["ssm"].pop("SSM." + name)
        assert definitions["ssm"].pop("provider-ssm-" + name.lower())["identifier"]
    rotation = baseline_properties["secrets-manager"]["SecretsManager.RotationSchedule"]
    for field in ("Key", "Value"):
        display = rotation[f"ExternalSecretRotationMetadata[].{field}"]["display"]
        assert display["name"] == (
            f"SecretsManager.Secret.RotationSchedule.Metadata[].{field}"
        )
        display["name"] = (
            f"SecretsManager.Secret.RotationSchedule.ExternalSecretRotationMetadata[].{field}"
        )
    days = rotation["RotationRules.AutomaticallyAfterDays"]["display"]
    assert days["name"] == "AutomaticallyAfterDays"
    days["name"] = "RotationRules.AutomaticallyAfterDays"
    secret = rotation["SecretId"]["display"]
    assert secret["show"] is False
    secret["show"] = True
    vpn = baseline_properties["ec2"].pop("EC2.VPNGateway")
    assert set(vpn) == {
        "VPNGatewayId",
        "AmazonSideAsn",
        "Type",
        "Tags[].Key",
        "Tags[].Value",
    }
    assert all(
        value["model"]["include"] and value["display"]["show"] for value in vpn.values()
    )
    assert definitions["ec2"].pop("provider-ec2-vpngateway")["identifier"] == [
        "/properties/VPNGatewayId"
    ]
    cidr = baseline_properties["vpc"].pop("EC2.VPCCidrBlock")
    assert set(cidr) == {
        "Id",
        "Ipv6NetmaskLength",
        "Ipv6CidrBlockNetworkBorderGroup",
        "Ipv4NetmaskLength",
        "Ipv6Pool",
        "Ipv6IpamPoolId",
        "Ipv6CidrBlock",
        "AmazonProvidedIpv6CidrBlock",
        "VpcId",
        "CidrBlock",
        "Ipv4IpamPoolId",
    }
    assert all(
        value["model"]["include"] and value["display"]["show"]
        for value in cidr.values()
    )
    assert definitions["vpc"].pop("provider-ec2-vpccidrblock")["identifier"] == [
        "/properties/Id",
        "/properties/VpcId",
    ]
    association = baseline_properties["vpc"].pop("EC2.GatewayRouteTableAssociation")
    assert set(association) == {"AssociationId", "GatewayId", "RouteTableId"}
    assert all(
        value["model"]["include"] and value["display"]["show"]
        for value in association.values()
    )
    assert association["GatewayId"]["access"] == ["create-only"]
    assert association["RouteTableId"]["access"] == ["read-write"]
    assert association["AssociationId"]["access"] == ["read-only"]
    assert definitions["vpc"].pop("provider-ec2-gatewayroutetableassociation")[
        "identifier"
    ] == ["/properties/GatewayId"]
    assert (
        metadata["vpc"]["IDENTITIES"].pop("EC2.GatewayRouteTableAssociation")[0]
        == "provider-ec2-gatewayroutetableassociation"
    )
    for resource in (
        "ContainerAssociation",
        "TLSInspectionConfiguration",
        "VpcEndpointAssociation",
    ):
        kind = f"NetworkFirewall.{resource}"
        getter = f"provider-networkfirewall-{resource.lower()}"
        selected = baseline_properties["network-firewall"].pop(kind)
        assert definitions["network-firewall"].pop(getter) == {
            "kind": "cloudcontrol",
            "service": "cloudcontrol",
            "operation": "get_resource",
            "result": "ResourceDescription.Properties",
            "resourceType": kind,
            "identifier": [f"/properties/{resource}Arn"],
        }
        assert all(
            definition["aws"] == {"getter": getter, "path": prop, "normalize": "typed"}
            for prop, definition in selected.items()
        )
    ram = baseline_properties.pop("ram")
    assert len(ram) == 6 and sum(map(len, ram.values())) == 24
    ram_getters = definitions.pop("ram")
    assert ram_getters["provider-ram-permissionassociation"]["identifier"] == [
        "/properties/ResourceShareArn",
        "/properties/PermissionArn",
    ]
    for field in (
        ram["RAM.PermissionAssociation"]["Replace"],
        *(
            ram["RAM.ResourceShare"][prop]
            for prop in ("PermissionArns", "Principals", "ResourceArns", "Sources")
        ),
    ):
        assert field["access"] == ["write-only"]
        assert field["source"]["classification"] == "local_metadata"
        assert "aws" not in field
    prop = "BlockPublicAccessStates.InternetGatewayBlockMode"
    field = baseline_properties["vpc"]["EC2.Subnet"].pop(prop)
    assert field["access"] == ["read-only"]
    assert field["aws"] == {"getter": "base", "path": prop, "normalize": "typed"}
    firehose = baseline_properties["data-firehose"]["KinesisFirehose.DeliveryStream"]
    prefix = "HttpEndpointDestinationConfiguration."
    http = {path: firehose[path] for path in firehose if path.startswith(prefix)}
    assert len(http) == 22
    for path, field in http.items():
        assert field["model"]["include"] and field["display"]["show"]
        assert field["aws"] == {
            "getter": "destination",
            "path": path,
            "normalize": "arn" if path.endswith("ARN") else "typed",
        }
        del firehose[path]
    # Environment mappings add CodePipeline SDK fields and expose ECS/Lambda values.
    for values, expected in [
        (
            baseline_properties,
            "5256494896426d21fefb9ae08fa4dedabf26ccb1e22b27cc89c487953b7c7c1d",
        ),
        (
            definitions,
            "73157c1420bb35fed8540f4892c4060cf3f0dff66d4d8c9febe8bec4dcef217b",
        ),
        (metadata, "6ddf2190bf6c29c9615b5fad44deb27f8b33007f9fd8b4596be89630da10869b"),
    ]:
        actual = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
        assert actual == expected, (actual, expected)
    print(
        "YAML v3/environment baseline: PASS (50 files, 187 types, 53 adapter types, 50 identities, 65 adapter getters; 18 TGW include/show changes explicit; properties/getters/metadata/API sets pinned)"
    )


def _callback_check_registry_cache_cached(root, /):
    first = aws_mapping.registry(root, "config")
    assert aws_mapping.registry(root, "config") is first
    assert first.identities[RECORDER] == aws_mapping.Identity(
        "recorder", "name", None, "Name"
    )
    for mutate in (
        lambda: setattr(first.identities[RECORDER], "id_path", "other"),
        lambda: first.identities.__setitem__(RECORDER, None),
        lambda: first.getters["recorder"].__setitem__("resources", ()),
        lambda: setattr(first, "service", "other"),
    ):
        with pytest.raises((FrozenInstanceError, AttributeError, TypeError)):
            mutate()
    assert isinstance(first.getters["recorder"]["resources"], tuple)
    return first


def check_registry_cache():
    with TemporaryDirectory() as directory:
        root = Path(directory)
        cached = (input_scope)(
            _bind_framework_callback(_callback_check_registry_cache_cached, root)
        )
        with (
            patch.object(
                _mapping_types, "yaml_read", wraps=aws_mapping.yaml_read
            ) as read,
            patch.object(
                aws_mapping_catalog,
                "catalog_properties",
                wraps=aws_mapping_catalog.catalog_properties,
            ) as compile,
        ):
            first = cached()
            assert read.call_count == compile.call_count == 1
            assert cached() is not first
            assert read.call_count == compile.call_count == 1
            assert cached().properties is first.properties


def _callback_check_baseline_cached():
    first = aws_mapping.registry(ROOT, "config")
    assert aws_mapping.registry(ROOT, "config") is first


def check_baseline():
    expected = {
        kind + "." + prop: m.Field(
            "recorder" if kind == RECORDER else "channel", path, norm, default
        )
        for kind, props in BASELINE.items()
        for prop, (path, norm, default) in props.items()
    }
    assert {
        key: replace(field, default=field.copy_default())
        for key, field in aws_mapping.registry(ROOT, "config").fields.items()
    } == expected
    cached = (input_scope)(_callback_check_baseline_cached)
    cached()
    for kind, props in BASELINE.items():
        rows = [
            [f"001-{i:03}", kind + "." + prop, "`fixture`", ""]
            for i, prop in enumerate(props, 1)
        ]
        shown = display_rows(kind, rows)
        assert [row[1] for row in shown] == [
            "RoleName" if prop == "RoleARN" else prop for prop in props
        ]
        assert [row[0] for row in shown] == [row[0] for row in rows]
    assert m.normalize(None, False, "typed") is False
    assert m.normalize(None, [], "set") == []
    assert m.normalize(None, ["b", "a"], "set") == ["a", "b"]
    assert m.normalize(None, "bucket-fixture", "name") == "bucket-fixture"


def _callback_check_import_and_owners_are_lazy_read(
    original, reads, /, path, *args, **kwargs
):
    reads.append(path)
    return original(path, *args, **kwargs)


def _callback_check_import_and_owners_are_lazy_obtain(barrier, root, /, _):
    barrier.wait(timeout=10)
    return mappings_for(root)


def check_import_and_owners_are_lazy():
    with TemporaryDirectory() as directory:
        root = Path(directory)
        original = Path.read_text
        reads = []
        read = _bind_framework_callback(
            _callback_check_import_and_owners_are_lazy_read, original, reads
        )
        barrier = Barrier(8)
        obtain = _bind_framework_callback(
            _callback_check_import_and_owners_are_lazy_obtain, barrier, root
        )
        with (
            patch.object(Path, "read_text", read),
            patch.object(_mapping_types, "yaml_read") as parse,
        ):
            with ThreadPoolExecutor(max_workers=8) as pool:
                providers = list(pool.map(obtain, range(8)))
            assert all(provider is providers[0] for provider in providers)
            assert owners(root) is owners(root)
            assert owners(root)[RECORDER] == "config"
            assert reads == [ROOT / "framework/mappings/aws/owners.json"]
            parse.assert_not_called()
            with pytest.raises(KeyError):
                owners(root)["Unknown.Resource"]
            with pytest.raises(TypeError):
                owners(root)[RECORDER] = "iam"
            for service in ("unknown", "../config", None):
                with pytest.raises(ValueError, match="unknown Mapping service"):
                    providers[0].get(service)
            assert len(reads) == 1


def _callback_check_runtime_cache_read(original, reads, /, path, *args, **kwargs):
    if path.suffix == ".yaml":
        reads.append(path)
    return original(path, *args, **kwargs)


def _callback_check_runtime_cache_scoped(first, root, /):
    assert aws_mapping.runtime_registry(root, "config") is first
    memo_table().clear()
    assert aws_mapping.runtime_registry(root, "config") is first


def check_runtime_cache():
    with TemporaryDirectory() as directory:
        root = Path(directory) / "first"
        other = Path(directory) / "second"
        original = Path.read_text
        reads = []
        read = _bind_framework_callback(
            _callback_check_runtime_cache_read, original, reads
        )
        with (
            patch.object(Path, "read_text", read),
            patch.object(
                _mapping_types, "yaml_read", wraps=aws_mapping.yaml_read
            ) as parse,
            patch.object(
                _mapping_runtime,
                "runtime_properties",
                wraps=_mapping_runtime.runtime_properties,
            ) as compile,
        ):
            provider = mappings_for(root)
            first = provider.get("config")
            assert (
                provider.get(owners(root)[RECORDER])
                is provider.get(owners(root)[CHANNEL])
                is first
            )
            scoped = (input_scope)(
                _bind_framework_callback(
                    _callback_check_runtime_cache_scoped, first, root
                )
            )
            scoped()
            scoped()
            assert parse.call_count == compile.call_count == 1
            assert mappings_for(root).get("iam").service == "iam"
            assert mappings_for(other).get("config") is not first
            assert parse.call_count == 2
            assert compile.call_count == 3
            assert reads == [
                ROOT / "framework/mappings/aws/config.yaml",
                ROOT / "framework/mappings/aws/iam.yaml",
                ROOT / "framework/mappings/aws/config.yaml",
            ]


def _callback_check_parallel_services_parse(original, parsing, /, content):
    parsing.wait(timeout=10)  # Different services must not hold a common lock.
    return original(content)


def _callback_check_parallel_services_get(provider, start, /, number):
    start.wait(timeout=10)
    return provider.get("config" if number % 2 else "iam")


def check_parallel_services():
    with TemporaryDirectory() as directory:
        root = Path(directory)
        provider = mappings_for(root)
        start, parsing = Barrier(8), Barrier(2)
        original = aws_mapping.yaml_read
        parse = _bind_framework_callback(
            _callback_check_parallel_services_parse, original, parsing
        )
        get = _bind_framework_callback(
            _callback_check_parallel_services_get, provider, start
        )
        with (
            patch.object(_mapping_types, "yaml_read", side_effect=parse) as read,
            patch.object(
                _mapping_runtime,
                "runtime_properties",
                wraps=_mapping_runtime.runtime_properties,
            ) as compile,
        ):
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(get, range(8)))
            assert read.call_count == compile.call_count == 2
        assert all(item is results[number % 2] for number, item in enumerate(results))


def _callback_check_runtime_full_reuse_obtain(barrier, provider, root, /, number):
    barrier.wait(timeout=10)
    return provider.get("sqs") if number % 2 else aws_mapping.registry(root, "sqs")


def check_runtime_full_reuse():
    with TemporaryDirectory() as directory:
        for order in ("runtime-first", "full-first", "parallel"):
            root = Path(directory) / order
            provider = mappings_for(root)
            barrier = Barrier(8)
            obtain = _bind_framework_callback(
                _callback_check_runtime_full_reuse_obtain, barrier, provider, root
            )
            with patch.object(
                _mapping_types, "yaml_read", wraps=aws_mapping.yaml_read
            ) as parse:
                if order == "runtime-first":
                    runtime, full = (
                        provider.get("sqs"),
                        aws_mapping.registry(root, "sqs"),
                    )
                elif order == "full-first":
                    full, runtime = (
                        aws_mapping.registry(root, "sqs"),
                        provider.get("sqs"),
                    )
                else:
                    with ThreadPoolExecutor(max_workers=8) as pool:
                        results = list(pool.map(obtain, range(8)))
                    runtime, full = results[1], results[0]
                    assert all(results[n] is runtime for n in (1, 3, 5, 7))
                assert parse.call_count == 1
                # Full compilation retains input extraction classification; runtime retains executable fields.
                assert (
                    full.getters == runtime.getters
                    and full.identities == runtime.identities
                )
                key = "SQS.Queue.QueueName"
                assert full.properties[key].field.classification == "local_metadata"
                assert runtime.properties[key].field.classification == "supported"
                assert provider.get("sqs") is runtime


def _callback_check_runtime_failures_read(
    _state_check_runtime_failures_352, /, path, *args, **kwargs
):
    if path.suffix == ".yaml":
        _state_check_runtime_failures_352.reads.append(path)
        if _state_check_runtime_failures_352.fault == "read":
            raise OSError("injected read failure")
    return _state_check_runtime_failures_352.original(path, *args, **kwargs)


def _callback_check_runtime_failures_compile(
    _state_check_runtime_failures_352, /, *args
):
    if _state_check_runtime_failures_352.fault == "runtime":
        raise ValueError("injected runtime failure")
    return _state_check_runtime_failures_352.runtime(*args)


def check_runtime_failures():
    _state_check_runtime_failures_352 = _CallbackState()
    with TemporaryDirectory() as directory:
        for _state_check_runtime_failures_352.fault in ("read", "runtime"):
            root = Path(directory) / _state_check_runtime_failures_352.fault
            provider = mappings_for(root)
            _state_check_runtime_failures_352.original = Path.read_text
            _state_check_runtime_failures_352.reads = []
            read = _bind_framework_callback(
                _callback_check_runtime_failures_read, _state_check_runtime_failures_352
            )
            _state_check_runtime_failures_352.runtime = (
                _mapping_runtime.runtime_properties
            )
            compile = _bind_framework_callback(
                _callback_check_runtime_failures_compile,
                _state_check_runtime_failures_352,
            )
            with (
                patch.object(Path, "read_text", read),
                patch.object(
                    _mapping_types, "yaml_read", wraps=aws_mapping.yaml_read
                ) as parse,
                patch.object(
                    _mapping_runtime, "runtime_properties", side_effect=compile
                ) as build,
            ):
                failure = (
                    OSError
                    if _state_check_runtime_failures_352.fault == "read"
                    else ValueError
                )
                for _ in range(2):
                    with pytest.raises(failure):
                        provider.get("config")
                assert len(_state_check_runtime_failures_352.reads) == 1
                assert parse.call_count == (
                    0 if _state_check_runtime_failures_352.fault == "read" else 1
                )
                assert build.call_count == (
                    1 if _state_check_runtime_failures_352.fault == "runtime" else 0
                )
                if _state_check_runtime_failures_352.fault == "runtime":
                    assert aws_mapping.registry(root, "config").service == "config"
                    assert parse.call_count == 1, (
                        "runtime failure must retain a usable document"
                    )


def _callback_check_full_failure_isolation_failed(catalogs, provider, schemas, sdk, /):
    with pytest.raises(ValueError, match="injected full failure"):
        provider.validated(
            "sns", sdk, schemas, catalogs, aws_mapping_catalog.catalog_properties
        )


def check_full_failure_isolation():
    with TemporaryDirectory() as directory:
        root = Path(directory)
        runtime_provider = mappings_for(root)
        with patch.object(
            _mapping_types, "yaml_read", wraps=aws_mapping.yaml_read
        ) as parse:
            for target in ("sdk_shape", "DesignSchemaCatalog"):
                # Patching validation code changes its lifetime: use fresh instances.
                provider = Mappings(root)
                sdk, schemas, catalogs = Sdk(), Schemas(root), Catalogs(root)
                with patch.object(
                    aws_mapping_catalog,
                    target,
                    side_effect=ValueError("injected full failure"),
                ):
                    failed = _bind_framework_callback(
                        _callback_check_full_failure_isolation_failed,
                        catalogs,
                        provider,
                        schemas,
                        sdk,
                    )
                    input_scope(failed)()
                    runtime = runtime_provider.get("sns")
                    input_scope(failed)()
                    assert runtime_provider.get("sns") is runtime
                fresh = Mappings(root)
                assert (
                    fresh.validated(
                        "sns",
                        Sdk(),
                        Schemas(root),
                        Catalogs(root),
                        aws_mapping_catalog.catalog_properties,
                    ).resource_types
                    == runtime.resource_types
                )
            assert parse.call_count == 1


def check_shared_documents():
    with TemporaryDirectory() as directory:
        first, other = (
            Mappings(Path(directory) / "first"),
            Mappings(Path(directory) / "other"),
        )
        with patch.object(
            _mapping_types, "yaml_read", wraps=aws_mapping.yaml_read
        ) as parse:
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(
                    pool.map(
                        lambda n: (first if n % 2 else other)._document("config"),
                        range(8),
                    )
                )
            assert parse.call_count == 1
            assert first._document("config") is not other._document("config")
            first._document("config")["service"] = "changed"
            assert other._document("config")["service"] == "config"
            fresh = Mappings(Path(directory) / "fresh")
            assert fresh._document("config")["service"] == "config"
            assert parse.call_count == 1
            original_read = providers.input_text
            with patch.object(
                providers,
                "input_text",
                side_effect=lambda path, **kw: original_read(path, **kw) + "\n",
            ):
                changed = Mappings(Path(directory) / "changed")
                assert changed._document("config")["service"] == "config"
            assert parse.call_count == 2, "changed content must be parsed again"
        original = providers.input_text
        # Equal definitions at distinct Framework paths must not share a document.
        with (
            patch.object(
                providers,
                "definition_root",
                return_value=Path(directory) / "framework-owner",
            ),
            patch.object(
                providers,
                "input_text",
                side_effect=lambda path, **kw: original(
                    ROOT / path.relative_to(Path(directory) / "framework-owner"), **kw
                ),
            ),
            patch.object(
                _mapping_types, "yaml_read", wraps=aws_mapping.yaml_read
            ) as parse,
        ):
            distinct = Mappings(Path(directory))
            assert distinct.get("config").root == Path(directory) / "framework-owner"
            assert parse.call_count == 1
        with patch.object(
            _mapping_types,
            "yaml_read",
            side_effect=[
                ValueError("parse failure"),
                aws_mapping.yaml_read(
                    original(ROOT / "framework/mappings/aws/config.yaml")
                ),
            ],
        ) as parse:
            broken = Mappings(Path(directory) / "broken")
            with pytest.raises(ValueError, match="parse failure"):
                broken.get("config")
            assert (
                Mappings(Path(directory) / "healthy").get("config").service == "config"
            )
            for obtain in (
                lambda: broken._document("config"),
                lambda: broken.get("config"),
            ):
                with pytest.raises(ValueError, match="parse failure"):
                    obtain()
            assert parse.call_count == 2


def check_stage_alias():
    with TemporaryDirectory() as directory:
        root = Path(directory) / "source"
        stage = Path(directory) / "stage"
        provider = mappings_for(root)
        with pytest.raises(RuntimeError, match="injected"), mapping_alias(root, stage):
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(
                    pool.map(lambda _: mappings_for(stage).get("config"), range(4))
                )
            assert all(item is provider.get("config") for item in results)
            sibling = Path(str(stage) + "-prefix")
            assert mappings_for(sibling) is not provider
            with (
                pytest.raises(ValueError, match="already has a provider"),
                mapping_alias(root, stage),
            ):
                pass
            raise RuntimeError("injected")
        assert mappings_for(stage) is not provider
        with (
            pytest.raises(ValueError, match="already has a provider"),
            mapping_alias(root, stage),
        ):
            pass
        second = Path(directory) / "short-lived"
        with mapping_alias(root, second):
            assert mappings_for(second) is provider
        assert second not in providers._aliases


def _pause_alias_lookup(original, stage, entered, release, root):
    if root == stage:
        entered.set()
        assert release.wait(timeout=10)
    return original(root)


def _change_alias(context, attempted, register):
    attempted.set()
    if register:
        with context:
            pass
    else:
        context.__exit__(None, None, None)


@pytest.mark.parametrize("register", [True, False])
def check_alias_transition_races(register):
    with TemporaryDirectory() as directory:
        root, stage = Path(directory) / "source", Path(directory) / "stage"
        source = mappings_for(root)
        context = mapping_alias(root, stage)
        if not register:
            context.__enter__()
        entered, release, attempted = Event(), Event(), Event()
        lookup = _bind_framework_callback(
            _pause_alias_lookup, providers._lookup_alias_locked, stage, entered, release
        )
        with (
            patch.object(providers, "_lookup_alias_locked", side_effect=lookup),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            request = pool.submit(mappings_for, stage)
            try:
                assert entered.wait(timeout=10)
                transition = pool.submit(_change_alias, context, attempted, register)
                assert attempted.wait(timeout=10)
            finally:
                release.set()
            provider = request.result(timeout=10)
            if register:
                with pytest.raises(ValueError, match="already has a provider"):
                    transition.result(timeout=10)
                assert provider is mappings_for(stage) and provider is not source
            else:
                transition.result(timeout=10)
                assert provider is source
                assert stage not in providers._instances
        assert stage not in providers._aliases
        assert mappings_for(stage) is not source


def check_provider_failure_lifetime():
    with TemporaryDirectory() as directory:
        root, other = Path(directory) / "failed", Path(directory) / "other"
        error, healthy = ValueError("invalid owners"), object()
        with patch.object(
            providers, "Mappings", side_effect=[error, healthy]
        ) as create:
            for _ in range(2):
                with pytest.raises(ValueError, match="invalid owners"):
                    mappings_for(root)
            assert mappings_for(other) is healthy
            assert create.call_count == 2


def check_readonly_defaults():
    # Field is embedded verbatim into standalone audits; it must need no repo imports.
    generator = module("model/audit.py", "model.audit")
    namespace = {}
    exec(
        "from dataclasses import dataclass\nfrom collections.abc import Mapping\n"
        + generator.definitions(
            ROOT / "framework/scripts/model/adapters/aws.py", ["copy_default", "Field"]
        ),
        namespace,
    )
    assert namespace["Field"](default={"nested": (False, 0, None)}).copy_default() == {
        "nested": [False, 0, None]
    }


def test_scheduler_mapping_and_sdk_projection():
    adapter = m.service_module("eventbridge")
    mapping = aws_mapping.registry(ROOT, "eventbridge")
    properties = {
        key: item
        for key, item in mapping.properties.items()
        if key.startswith("Scheduler.Schedule.")
    }
    assert len(properties) == 43
    assert all(item.field.getter == "schedule" for item in properties.values())
    assert all(
        item.field.path == key.removeprefix("Scheduler.Schedule.")
        for key, item in properties.items()
    )
    shape = (
        get_session()
        .get_service_model("scheduler")
        .operation_model("GetSchedule")
        .output_shape
    )
    for prop in properties.values():
        node = shape
        parent = ""
        for component in prop.field.path.split("."):
            name = component.removesuffix("[]")
            if name == "AwsvpcConfiguration":
                name = "awsvpcConfiguration"
            elif parent in {
                "CapacityProviderStrategy",
                "PlacementConstraints",
                "PlacementStrategy",
            }:
                name = name[0].lower() + name[1:]
            assert name in node.members
            node = node.members[name]
            if component.endswith("[]"):
                assert node.type_name == "list"
                node = node.member
            parent = name
    payload = {
        "StartDate": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "Target": {
            "EcsParameters": {
                "NetworkConfiguration": {
                    "awsvpcConfiguration": {
                        "Subnets": ["a"],
                        "SecurityGroups": ["b"],
                        "AssignPublicIp": "DISABLED",
                    }
                },
                "CapacityProviderStrategy": [
                    {"capacityProvider": "first", "weight": 0, "base": 0},
                    {"capacityProvider": "second", "weight": 1},
                ],
                "PlacementConstraints": [{"type": "memberOf", "expression": ""}],
                "PlacementStrategy": [{"type": "spread", "field": "attribute:zone"}],
            }
        },
    }
    result = adapter.normalize_schedule(payload)
    expected = {
        "NetworkConfiguration.AwsvpcConfiguration.Subnets[]": ["a"],
        "NetworkConfiguration.AwsvpcConfiguration.SecurityGroups[]": ["b"],
        "NetworkConfiguration.AwsvpcConfiguration.AssignPublicIp": "DISABLED",
        "CapacityProviderStrategy[].CapacityProvider": ["first", "second"],
        "CapacityProviderStrategy[].Weight": [0, 1],
        "CapacityProviderStrategy[].Base": [0, m.MISSING],
        "PlacementConstraints[].Type": ["memberOf"],
        "PlacementConstraints[].Expression": [""],
        "PlacementStrategy[].Type": ["spread"],
        "PlacementStrategy[].Field": ["attribute:zone"],
    }
    for path, value in expected.items():
        prop = properties["Scheduler.Schedule.Target.EcsParameters." + path]
        assert aws_mapping_catalog.project(prop, result) == value
    assert result["StartDate"] == adapter.normalize_date("2026-01-01T09:00:00+09:00")
    assert adapter.sensitive("Scheduler.Schedule.Target.Input")


class SchedulerSelector:
    def __init__(self, group=None):
        self.group = group

    def value(self, name):
        assert name == "Name"
        return "job"

    def optional(self, name):
        assert name == "GroupName"
        if self.group == "unresolved":
            raise m.Unresolved("unresolved group")
        return self.group


class SchedulerCalls:
    def __init__(self):
        self.calls = []

    def call(self, service, operation, **inputs):
        self.calls.append((service, operation, inputs))
        return {"Name": inputs["Name"]}


def test_scheduler_group_selection():
    adapter = m.service_module("eventbridge")
    ctx = SchedulerCalls()
    adapter.fetch(ctx, SchedulerSelector(), "schedule")
    adapter.fetch(ctx, SchedulerSelector("default"), "schedule")
    adapter.fetch(ctx, SchedulerSelector("other"), "schedule")
    with pytest.raises(m.Unresolved):
        adapter.fetch(ctx, SchedulerSelector("unresolved"), "schedule")
    assert ctx.calls == [
        ("scheduler", "get_schedule", {"Name": "job"}),
        ("scheduler", "get_schedule", {"Name": "job", "GroupName": "default"}),
        ("scheduler", "get_schedule", {"Name": "job", "GroupName": "other"}),
    ]


class ReplicationResource:
    kind = "S3.Bucket"

    def value(self, name):
        assert name == "BucketName"
        return "source-bucket"


class ReplicationContext:
    root = ROOT
    target = {"awsAccountId": "111111111111", "awsExecutionAccountId": "222222222222"}

    def __init__(self, response):
        self.response = response
        self.calls = []

    def call(self, service, operation, **kwargs):
        self.calls.append((service, operation, kwargs))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@pytest.mark.parametrize(
    "response",
    [
        {"LambdaFunctionConfigurations": [{"Events": ["s3:ObjectCreated:*"]}]},
        {
            "LambdaFunctionConfigurations": [
                {"LambdaFunctionArn": "function", "Events": []}
            ]
        },
        {"LambdaFunctionConfigurations": "invalid"},
        {"ResponseMetadata": {"HTTPStatusCode": 403}},
    ],
)
def test_s3_notifications_invalid_response(response):
    adapter = m.service_module("s3")
    with pytest.raises(m.AcquisitionError, match="InvalidResponse"):
        adapter.normalize_notifications(ROOT, response)


def test_s3_replication_mapping_and_normalization():
    mapping, properties = aws_mapping_compare.comparison(ROOT, "s3")
    replication = {
        k: v
        for k, v in properties.items()
        if k.startswith("S3.Bucket.ReplicationConfiguration.")
    }
    assert len(replication) == 21
    assert all(
        v.field.classification == "supported" and v.field.getter == "replication"
        for v in replication.values()
    )
    raw = {
        "ReplicationConfiguration": {
            "Role": "role",
            "Rules": [
                {
                    "ID": "one",
                    "Destination": {"Bucket": "arn:aws:s3:::destination"},
                    "Filter": {
                        "And": {
                            "Prefix": "a/",
                            "Tags": [
                                {"Key": "a", "Value": "1"},
                                {"Key": "b", "Value": "2"},
                            ],
                        }
                    },
                    "Status": "Enabled",
                },
                {
                    "ID": "two",
                    "Destination": {"Bucket": "arn:aws:s3:::destination"},
                    "Filter": {"Tag": {"Key": "c", "Value": "3"}},
                    "Status": "Disabled",
                },
            ],
        }
    }
    original = deepcopy(raw)
    ctx = ReplicationContext(raw)
    result = m.service_module("s3").fetch(ctx, ReplicationResource(), "replication")
    assert raw == original
    rules = result["ReplicationConfiguration"]["Rules"]
    assert [r["Id"] for r in rules] == ["one", "two"]
    assert (
        rules[0]["Filter"]["And"]["TagFilters"]
        == original["ReplicationConfiguration"]["Rules"][0]["Filter"]["And"]["Tags"]
    )
    assert rules[1]["Filter"]["TagFilter"] == {"Key": "c", "Value": "3"}
    assert ctx.calls == [
        (
            "s3",
            "get_bucket_replication",
            {"Bucket": "source-bucket", "ExpectedBucketOwner": "222222222222"},
        )
    ]
    assert aws_mapping_catalog.project(
        replication["S3.Bucket.ReplicationConfiguration.Rules[].Id"], result
    ) == ["one", "two"]
    assert aws_mapping_catalog.project(
        replication["S3.Bucket.ReplicationConfiguration.Rules[].Filter.TagFilter.Key"],
        result,
    ) == [m.MISSING, "c"]
    assert mapping.getters["replication"]["kind"] == "adapter"


def test_s3_replication_error_classification():
    adapter = m.service_module("s3")
    resource = ReplicationResource()
    absent = m.AcquisitionError(
        "s3.get_bucket_replication", "ReplicationConfigurationNotFoundError"
    )
    assert adapter.fetch(ReplicationContext(absent), resource, "replication") == {}
    for code, status in [
        ("AccessDenied", "acquisition_failed"),
        ("NoSuchBucket", "resource_missing"),
    ]:
        error = m.AcquisitionError("s3.get_bucket_replication", code, status)
        with pytest.raises(m.AcquisitionError) as exc:
            adapter.fetch(ReplicationContext(error), resource, "replication")
        assert exc.value.code == code and exc.value.status == status
    with pytest.raises(m.AcquisitionError) as exc:
        adapter.fetch(
            ReplicationContext({"ReplicationConfiguration": {"Rules": "bad"}}),
            resource,
            "replication",
        )
    assert (
        exc.value.code == "InvalidResponse" and exc.value.status == "acquisition_failed"
    )


@pytest.mark.parametrize(
    "code,status",
    [
        ("ReplicationConfigurationNotFoundError", "acquisition_failed"),
        ("AccessDenied", "acquisition_failed"),
        ("NoSuchBucket", "resource_missing"),
    ],
)
def test_replication_cli_structured_errors(code, status):
    ctx = m.Context(
        ROOT,
        {"awsAccountId": "123456789012", "awsRegion": "us-east-1"},
        services=["s3"],
    )
    ctx.verified = True
    response = _CallbackState(
        returncode=254,
        stdout="",
        stderr=json.dumps({"Code": code, "Message": "secret"}),
    )
    with patch.object(m.subprocess, "run", return_value=response) as process:
        for _ in range(2):
            with pytest.raises(m.AcquisitionError) as caught:
                ctx.call("s3", "get_bucket_replication", Bucket="source-bucket")
            assert caught.value.code == code and caught.value.status == status
            assert "secret" not in str(caught.value)
        assert process.call_count == 1
        assert process.call_args.kwargs["env"]["AWS_CLI_ERROR_FORMAT"] == "json"


def test_replication_cli_success_and_bucket_cache():
    ctx = m.Context(
        ROOT,
        {"awsAccountId": "123456789012", "awsRegion": "us-east-1"},
        services=["s3"],
    )
    ctx.verified = True
    response = _CallbackState(
        returncode=0,
        stdout=json.dumps({"ReplicationConfiguration": {"Role": "role", "Rules": []}}),
        stderr="",
    )
    with patch.object(m.subprocess, "run", return_value=response) as process:
        for bucket in ["one", "one", "two"]:
            assert ctx.call(
                "s3", "get_bucket_replication", Bucket=bucket
            ) == json.loads(response.stdout)
        assert process.call_count == 2


def test_replication_cli_absence_and_unstructured_failure():
    target = {"awsAccountId": "123456789012", "awsRegion": "us-east-1"}
    adapter = m.service_module("s3")
    for stderr, expected in [
        (json.dumps({"Code": "ReplicationConfigurationNotFoundError"}), None),
        ("An error occurred (AccessDenied): secret", "AwsCliError"),
        (json.dumps({"Code": "NoSuchBucket"}), "NoSuchBucket"),
    ]:
        ctx = m.Context(ROOT, target, services=["s3"])
        ctx.verified = True
        response = _CallbackState(returncode=254, stdout="", stderr=stderr)
        with patch.object(m.subprocess, "run", return_value=response) as process:
            if expected is None:
                assert adapter.fetch(ctx, ReplicationResource(), "replication") == {}
            else:
                with pytest.raises(m.AcquisitionError) as caught:
                    adapter.fetch(ctx, ReplicationResource(), "replication")
                assert caught.value.code == expected
            assert (
                json.loads(process.call_args.args[0][-2])["ExpectedBucketOwner"]
                == target["awsAccountId"]
            )


def test_replication_malformed_tag_is_acquisition_failure():
    adapter = m.service_module("s3")
    for filt in ({"Tag": []}, {"And": {"Tags": ["invalid"]}}, {"And": []}):
        payload = {
            "ReplicationConfiguration": {"Role": "role", "Rules": [{"Filter": filt}]}
        }
        with pytest.raises(m.AcquisitionError) as caught:
            adapter.fetch(
                ReplicationContext(payload), ReplicationResource(), "replication"
            )
        assert (
            caught.value.code == "InvalidResponse"
            and caught.value.status == "acquisition_failed"
        )


if __name__ == "__main__":
    raise SystemExit(run(__file__))
