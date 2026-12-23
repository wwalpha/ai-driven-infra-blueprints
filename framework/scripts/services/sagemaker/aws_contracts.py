"""Exercise the composite Space selector and mapped SDK settings offline."""

from model.importing.adapter_contract_cases.core import (
    direct_resource,
    failure_branches,
    fixture_properties,
)


def space_fixture(root, mapping, properties):
    kind = "SageMaker.Space"
    inputs = {"DomainId": "d-abcdefgh1234", "SpaceName": "fixture"}
    spec = {
        "InstanceType": "ml.t3.medium",
        "SageMakerImageArn": "arn:aws:sagemaker:ap-northeast-1:123456789012:image/fixture",
    }
    settings = {
        "AppType": "JupyterLab",
        "SpaceManagedResources": "ENABLED",
        "JupyterLabAppSettings": {"DefaultResourceSpec": spec},
    }
    ctx, fake, resource = direct_resource(
        root,
        mapping,
        kind,
        "sagemaker",
        "describe_space",
        inputs,
        "$",
        inputs,
        {**inputs, "SpaceSettings": settings},
        identifier="d-abcdefgh1234|fixture",
    )
    values = {
        "SpaceSettings.AppType": "JupyterLab",
        "SpaceSettings.SpaceManagedResources": "ENABLED",
        **{
            "SpaceSettings.JupyterLabAppSettings.DefaultResourceSpec." + key: value
            for key, value in spec.items()
        },
    }
    items = fixture_properties(
        ctx,
        resource,
        mapping,
        properties,
        kind,
        {path: (path, "typed", value) for path, value in values.items()},
        ["normal", "missing-selector", "access-denied"],
    )
    rows = resource.rows.copy()
    for selector in inputs:
        resource.rows[:] = rows
        failure_branches(
            ctx,
            fake,
            resource,
            mapping,
            properties[0],
            "sagemaker.describe_space",
            selector,
        )
    return items


CONTRACTS = (
    (
        ("SageMaker.Space", "sdk-sagemaker-space"),
        space_fixture,
        "sagemaker.describe_space",
        ("DomainId", "SpaceName"),
    ),
)
