"""DataZone reference declarations."""

from ..reference_data import ReferenceTables


def grant_row_contexts(rows):
    types = [
        row["value"].strip("`")
        for _, row in rows
        if row["property"] == "DataZone.PolicyGrant.EntityType"
    ]
    return {"EntityIdentifier": {"EntityType": types[0]}} if len(types) == 1 else {}


REFERENCES = ReferenceTables(
    ref_attributes={
        "DataZone.Domain": "Id",
        "DataZone.Connection": "Ref",
        "DataZone.DataSource": "Ref",
        "DataZone.Environment": "Ref",
        "DataZone.EnvironmentBlueprintConfiguration": "Ref",
        "DataZone.EnvironmentProfile": "Ref",
        "DataZone.Owner": "Ref",
        "DataZone.PolicyGrant": "Ref",
        "DataZone.Project": "Ref",
        "DataZone.ProjectMembership": "Ref",
        "DataZone.ProjectProfile": "Ref",
    },
    getatt_attributes={
        "DataZone.Connection": {"ConnectionId"},
        "DataZone.Domain": {"RootDomainUnitId"},
        "DataZone.EnvironmentBlueprintConfiguration": {"EnvironmentBlueprintId"},
        "DataZone.EnvironmentProfile": {"Id"},
        "DataZone.PolicyGrant": {"GrantId"},
        "DataZone.Project": {"Id"},
        "DataZone.ProjectProfile": {"Id", "Identifier"},
    },
    type_forms={
        "DataZone.Connection": {"ConnectionId", "Ref"},
        "DataZone.Domain": {"Arn", "Id", "RootDomainUnitId"},
        "DataZone.Project": {"Id", "Ref"},
    },
    arn_shapes={
        "DataZone.Domain": (
            "Id",
            "arn:{partition}:datazone:{region}:{account}:domain/{id}",
            {"id": r"dzd[-_][a-zA-Z0-9_-]{1,36}"},
        ),
    },
    local_comparison={
        "DataZone.Domain.DomainExecutionRole": {"IAM.Role": ("Arn",)},
        "DataZone.Domain.ServiceRole": {"IAM.Role": ("Arn",)},
        "DataZone.EnvironmentBlueprintConfiguration.ProvisioningRoleArn": {
            "IAM.Role": ("Arn",)
        },
        "DataZone.EnvironmentBlueprintConfiguration.ManageAccessRoleArn": {
            "IAM.Role": ("Arn",)
        },
        "DataZone.Connection.AwsLocation.AccessRole": {"IAM.Role": ("Arn",)},
        "DataZone.Connection.Props.GlueProperties.GlueConnectionInput.ConnectionProperties.ROLE_ARN": {
            "IAM.Role": ("Arn",)
        },
        "DataZone.Connection.Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.KmsKeyArn": {
            "KMS.Key": ("Arn",)
        },
        "DataZone.Connection.Props.GlueProperties.GlueConnectionInput.PhysicalConnectionRequirements.SecurityGroupIdList[]": {
            "EC2.SecurityGroup": ("GroupId",)
        },
    },
    reference_properties={
        "DataZone.Connection.Props.GlueProperties.GlueConnectionInput.PhysicalConnectionRequirements.SubnetId": (
            "EC2.Subnet",
            "SubnetId",
        ),
        "DataZone.Connection.Props.IamProperties.RoleArn": ("IAM.Role", "Arn"),
        "DataZone.Connection.DomainIdentifier": ("DataZone.Domain", "Id"),
        "DataZone.Connection.ProjectIdentifier": ("DataZone.Project", "Id"),
        "DataZone.EnvironmentBlueprintConfiguration.DomainIdentifier": (
            "DataZone.Domain",
            "Id",
        ),
        "DataZone.PolicyGrant.DomainIdentifier": ("DataZone.Domain", "Id"),
        "DataZone.PolicyGrant.Detail.CreateProjectFromProjectProfile.ProjectProfiles[]": (
            "DataZone.ProjectProfile",
            "Identifier",
        ),
        "DataZone.PolicyGrant.Principal.Project.ProjectIdentifier": (
            "DataZone.Project",
            "Id",
        ),
        "DataZone.PolicyGrant.Principal.Project.ProjectGrantFilter.DomainUnitFilter.DomainUnit": (
            "DataZone.Domain",
            "RootDomainUnitId",
        ),
        "DataZone.Project.DomainIdentifier": ("DataZone.Domain", "Id"),
        "DataZone.Project.DomainUnitId": ("DataZone.Domain", "RootDomainUnitId"),
        "DataZone.Project.ProjectExecutionRole": ("IAM.Role", "Arn"),
        "DataZone.Project.ProjectProfileId": ("DataZone.ProjectProfile", "Identifier"),
        "DataZone.ProjectProfile.DomainIdentifier": ("DataZone.Domain", "Id"),
        "DataZone.ProjectProfile.DomainUnitIdentifier": (
            "DataZone.Domain",
            "RootDomainUnitId",
        ),
        "DataZone.ProjectProfile.EnvironmentConfigurations[].EnvironmentBlueprintId": (
            "DataZone.EnvironmentBlueprintConfiguration",
            "EnvironmentBlueprintId",
        ),
    },
    context_properties={
        "DataZone.PolicyGrant.EntityIdentifier": (
            "DataZone.PolicyGrant.EntityType",
            {
                "DOMAIN_UNIT": ("DataZone.Domain", "RootDomainUnitId"),
                "ENVIRONMENT_BLUEPRINT_CONFIGURATION": (
                    "DataZone.EnvironmentBlueprintConfiguration",
                    "EnvironmentBlueprintId",
                ),
                "ENVIRONMENT_PROFILE": ("DataZone.EnvironmentProfile", "Id"),
            },
        ),
    },
    row_contexts={"DataZone.PolicyGrant": grant_row_contexts},
    unproven_document={
        "DataZone.Connection": ("DataZone.Connection.Props.S3Properties.S3Uri",)
    },
)
