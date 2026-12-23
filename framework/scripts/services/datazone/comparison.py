"""Static DataZone comparison methods; container rules include their recursive contents."""

from collections import Counter

from comparison.contracts import ResourceContract
from comparison.methods import properties
from utils.comparison_rows import Unresolved

from .references import grant_row_contexts


def profile_rows(rows, *, index_rows):
    """Only number flat overrides when one required parent and full columns prove membership."""
    kind = "DataZone.ProjectProfile"
    root = kind + ".EnvironmentConfigurations"
    parent = root + "[]."
    child = parent + "ConfigurationParameters.ParameterOverrides[]."
    selected = [(rid, row) for rid, row in rows if row["property"].startswith(root)]
    counts = Counter(row["property"] for _, row in selected)
    if not any(prop.startswith(child) for prop in counts):
        return rows

    reason = f"array membership unresolved: {child}Name; "
    if counts[parent + "Name"] != 1:
        raise Unresolved(reason + "exactly one parent Name required for flat overrides")
    size = counts[child + "Name"]
    if not size or len(dict(selected)) != len(selected):
        raise Unresolved(
            reason + "unique row identities and an override Name per element required"
        )
    for prop, count in counts.items():
        if not prop.startswith(parent) or count != (
            size if prop.startswith(child) else 1
        ):
            raise Unresolved(reason + f"mixed membership or omitted fields at {prop}")
    # Check the existing Model numbering against independent cardinalities. Never
    # use IaC, values of Name, or display comments to select a parent.
    indexed = index_rows(
        [[rid, row["property"], row["value"], ""] for rid, row in sorted(selected)],
        kind,
    )
    paths = {rid: path for rid, path, _, _ in indexed}
    expected = {
        prop.replace("[]", "[1]", 1).replace("[]", f"[{number}]")
        for prop, count in counts.items()
        for number in range(1, count + 1)
    }
    if set(paths.values()) != expected or len(paths) != len(selected):
        raise Unresolved(reason + "override columns do not identify complete elements")
    return [
        (rid, dict(row, property=paths[rid]) if rid in paths else row)
        for rid, row in rows
    ]


RULES = {
    "DataZone.Connection": properties(
        objects="""
            AwsLocation
            Configurations[]
            Configurations[].Properties
            Props
            Props.AmazonQProperties
            Props.AthenaProperties
            Props.GlueProperties
            Props.GlueProperties.GlueConnectionInput
            Props.GlueProperties.GlueConnectionInput.AthenaProperties
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.BasicAuthenticationCredentials
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.CustomAuthenticationCredentials
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.AuthorizationCodeProperties
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.OAuth2ClientApplication
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.OAuth2Credentials
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.TokenUrlParametersMap
            Props.GlueProperties.GlueConnectionInput.ConnectionProperties
            Props.GlueProperties.GlueConnectionInput.PhysicalConnectionRequirements
            Props.GlueProperties.GlueConnectionInput.PythonProperties
            Props.GlueProperties.GlueConnectionInput.SparkProperties
            Props.HyperPodProperties
            Props.IamProperties
            Props.LakehouseProperties
            Props.MlflowProperties
            Props.RedshiftProperties
            Props.RedshiftProperties.Credentials
            Props.RedshiftProperties.Credentials.UsernamePassword
            Props.RedshiftProperties.LineageSync
            Props.RedshiftProperties.LineageSync.Schedule
            Props.RedshiftProperties.Storage
            Props.S3Properties
            Props.SparkEmrProperties
            Props.SparkGlueProperties
            Props.SparkGlueProperties.AdditionalArgs
            Props.WorkflowsMwaaProperties
            Props.WorkflowsServerlessProperties
        """,
        ordered="""
            Configurations
            Props.GlueProperties.GlueConnectionInput.PhysicalConnectionRequirements.SecurityGroupIdList
            Props.GlueProperties.GlueConnectionInput.PhysicalConnectionRequirements.SubnetIdList
            Props.GlueProperties.GlueConnectionInput.ValidateForComputeEnvironments
        """,
        scalars="""
            AwsLocation.AccessRole
            AwsLocation.AwsAccountId
            AwsLocation.AwsRegion
            AwsLocation.IamConnectionId
            Configurations[].Classification
            Description
            DomainIdentifier
            EnableTrustedIdentityPropagation
            EnvironmentIdentifier
            Name
            ProjectIdentifier
            Props.AmazonQProperties.AuthMode
            Props.AmazonQProperties.IsEnabled
            Props.AmazonQProperties.ProfileArn
            Props.AthenaProperties.WorkgroupName
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.AuthenticationType
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.BasicAuthenticationCredentials.Password
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.BasicAuthenticationCredentials.UserName
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.KmsKeyArn
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.AuthorizationCodeProperties.AuthorizationCode
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.AuthorizationCodeProperties.RedirectUri
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.OAuth2ClientApplication.AWSManagedClientApplicationReference
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.OAuth2ClientApplication.UserManagedClientApplicationClientId
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.OAuth2Credentials.AccessToken
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.OAuth2Credentials.JwtToken
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.OAuth2Credentials.RefreshToken
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.OAuth2Credentials.UserManagedClientApplicationClientSecret
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.OAuth2GrantType
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.OAuth2Properties.TokenUrl
            Props.GlueProperties.GlueConnectionInput.AuthenticationConfiguration.SecretArn
            Props.GlueProperties.GlueConnectionInput.ConnectionType
            Props.GlueProperties.GlueConnectionInput.Description
            Props.GlueProperties.GlueConnectionInput.MatchCriteria
            Props.GlueProperties.GlueConnectionInput.Name
            Props.GlueProperties.GlueConnectionInput.PhysicalConnectionRequirements.AvailabilityZone
            Props.GlueProperties.GlueConnectionInput.PhysicalConnectionRequirements.SecurityGroupIdList[]
            Props.GlueProperties.GlueConnectionInput.PhysicalConnectionRequirements.SubnetId
            Props.GlueProperties.GlueConnectionInput.PhysicalConnectionRequirements.SubnetIdList[]
            Props.GlueProperties.GlueConnectionInput.ValidateCredentials
            Props.GlueProperties.GlueConnectionInput.ValidateForComputeEnvironments[]
            Props.HyperPodProperties.ClusterName
            Props.IamProperties.GlueLineageSyncEnabled
            Props.IamProperties.RoleArn
            Props.LakehouseProperties.GlueLineageSyncEnabled
            Props.MlflowProperties.TrackingServerArn
            Props.RedshiftProperties.Credentials.SecretArn
            Props.RedshiftProperties.Credentials.UsernamePassword.Password
            Props.RedshiftProperties.Credentials.UsernamePassword.Username
            Props.RedshiftProperties.DatabaseName
            Props.RedshiftProperties.Host
            Props.RedshiftProperties.LineageSync.Enabled
            Props.RedshiftProperties.LineageSync.Schedule.Schedule
            Props.RedshiftProperties.Port
            Props.RedshiftProperties.Storage.ClusterName
            Props.RedshiftProperties.Storage.WorkgroupName
            Props.S3Properties.RegisterS3AccessGrantLocation
            Props.S3Properties.S3AccessGrantLocationId
            Props.S3Properties.S3Uri
            Props.SparkEmrProperties.ComputeArn
            Props.SparkEmrProperties.InstanceProfileArn
            Props.SparkEmrProperties.JavaVirtualEnv
            Props.SparkEmrProperties.LogUri
            Props.SparkEmrProperties.ManagedEndpointArn
            Props.SparkEmrProperties.PythonVirtualEnv
            Props.SparkEmrProperties.RuntimeRole
            Props.SparkEmrProperties.TrustedCertificatesS3Uri
            Props.SparkGlueProperties.AdditionalArgs.Connection
            Props.SparkGlueProperties.GlueConnectionName
            Props.SparkGlueProperties.GlueVersion
            Props.SparkGlueProperties.IdleTimeout
            Props.SparkGlueProperties.JavaVirtualEnv
            Props.SparkGlueProperties.NumberOfWorkers
            Props.SparkGlueProperties.PythonVirtualEnv
            Props.SparkGlueProperties.WorkerType
            Props.WorkflowsMwaaProperties.MwaaEnvironmentName
            Scope
        """,
    ),
    "DataZone.DataSource": properties(
        objects="""
            AssetFormsInput[]
            Configuration
            Configuration.GlueRunConfiguration
            Configuration.GlueRunConfiguration.RelationalFilterConfigurations[]
            Configuration.GlueRunConfiguration.RelationalFilterConfigurations[].FilterExpressions[]
            Recommendation
            Schedule
        """,
        ordered="""
            AssetFormsInput
            Configuration.GlueRunConfiguration.RelationalFilterConfigurations
            Configuration.GlueRunConfiguration.RelationalFilterConfigurations[].FilterExpressions
        """,
        scalars="""
            AssetFormsInput[].Content
            AssetFormsInput[].FormName
            AssetFormsInput[].TypeIdentifier
            AssetFormsInput[].TypeRevision
            Configuration.GlueRunConfiguration.AutoImportDataQualityResult
            Configuration.GlueRunConfiguration.CatalogName
            Configuration.GlueRunConfiguration.DataAccessRole
            Configuration.GlueRunConfiguration.RelationalFilterConfigurations[].DatabaseName
            Configuration.GlueRunConfiguration.RelationalFilterConfigurations[].FilterExpressions[].Expression
            Configuration.GlueRunConfiguration.RelationalFilterConfigurations[].FilterExpressions[].Type
            Configuration.GlueRunConfiguration.RelationalFilterConfigurations[].SchemaName
            ConnectionIdentifier
            Description
            DomainIdentifier
            EnableSetting
            EnvironmentIdentifier
            Name
            ProjectIdentifier
            PublishOnImport
            Recommendation.EnableBusinessNameGeneration
            Schedule.Schedule
            Schedule.Timezone
            Type
        """,
    ),
    "DataZone.Domain": properties(
        objects="""
            SingleSignOn
            Tags[]
        """,
        scalars="""
            Description
            DomainExecutionRole
            DomainVersion
            KmsKeyIdentifier
            Name
            ServiceRole
            SingleSignOn.IdcInstanceArn
            SingleSignOn.Type
            SingleSignOn.UserAssignment
            Tags[].Key
            Tags[].Value
        """,
        tags="""
            Tags
        """,
    ),
    "DataZone.Environment": properties(
        objects="""
            UserParameters[]
        """,
        ordered="""
            GlossaryTerms
            UserParameters
        """,
        scalars="""
            DeploymentOrder
            Description
            DomainIdentifier
            EnvironmentAccountIdentifier
            EnvironmentAccountRegion
            EnvironmentBlueprintIdentifier
            EnvironmentConfigurationId
            EnvironmentProfileIdentifier
            EnvironmentRoleArn
            GlossaryTerms[]
            Name
            ProjectIdentifier
            UserParameters[].Name
            UserParameters[].Value
        """,
    ),
    "DataZone.EnvironmentBlueprintConfiguration": properties(
        objects="""
            GlobalParameters
            ProvisioningConfigurations[]
            ProvisioningConfigurations[].LakeFormationConfiguration
            RegionalParameters[]
            RegionalParameters[].Parameters
        """,
        ordered="""
            EnabledRegions
            ProvisioningConfigurations
            ProvisioningConfigurations[].LakeFormationConfiguration.LocationRegistrationExcludeS3Locations
            RegionalParameters
        """,
        scalars="""
            DomainIdentifier
            EnabledRegions[]
            EnvironmentBlueprintIdentifier
            EnvironmentRolePermissionBoundary
            ManageAccessRoleArn
            ProvisioningConfigurations[].LakeFormationConfiguration.LocationRegistrationExcludeS3Locations[]
            ProvisioningConfigurations[].LakeFormationConfiguration.LocationRegistrationRole
            ProvisioningRoleArn
            RegionalParameters[].Region
        """,
    ),
    "DataZone.EnvironmentProfile": properties(
        objects="""
            UserParameters[]
        """,
        ordered="""
            UserParameters
        """,
        scalars="""
            AwsAccountId
            AwsAccountRegion
            Description
            DomainIdentifier
            EnvironmentBlueprintIdentifier
            Name
            ProjectIdentifier
            UserParameters[].Name
            UserParameters[].Value
        """,
    ),
    "DataZone.Owner": properties(
        objects="""
            Owner
            Owner.Group
            Owner.User
        """,
        scalars="""
            DomainIdentifier
            EntityIdentifier
            EntityType
            Owner.Group.GroupIdentifier
            Owner.User.UserIdentifier
        """,
    ),
    "DataZone.PolicyGrant": properties(
        resource=ResourceContract(
            contexts=grant_row_contexts,
            context_properties={"EntityIdentifier": {"EntityType"}},
        ),
        objects="Detail Principal",
        scalars="DomainIdentifier EntityIdentifier EntityType PolicyType",
    ),
    "DataZone.Project": properties(
        objects="""
            MembershipAssignments[]
            MembershipAssignments[].Member
            ResourceTags[]
            UserParameters[]
            UserParameters[].EnvironmentParameters[]
        """,
        ordered="""
            GlossaryTerms
            MembershipAssignments
            ResourceTags
            UserParameters
            UserParameters[].EnvironmentParameters
        """,
        scalars="""
            Description
            DomainIdentifier
            DomainUnitId
            GlossaryTerms[]
            MembershipAssignments[].Designation
            MembershipAssignments[].Member.GroupIdentifier
            MembershipAssignments[].Member.UserIdentifier
            Name
            ProjectCategory
            ProjectExecutionRole
            ProjectProfileId
            ProjectProfileVersion
            ResourceTags[].Key
            ResourceTags[].Value
            UserParameters[].EnvironmentConfigurationName
            UserParameters[].EnvironmentId
            UserParameters[].EnvironmentParameters[].Name
            UserParameters[].EnvironmentParameters[].Value
        """,
    ),
    "DataZone.ProjectMembership": properties(
        objects="""
            Member
        """,
        scalars="""
            Designation
            DomainIdentifier
            Member.GroupIdentifier
            Member.UserIdentifier
            ProjectIdentifier
        """,
    ),
    "DataZone.ProjectProfile": properties(
        resource=ResourceContract(
            prepare_rows=profile_rows, deferred_rows="EnvironmentConfigurations"
        ),
        objects="""
            EnvironmentConfigurations[]
            EnvironmentConfigurations[].AwsAccount
            EnvironmentConfigurations[].AwsRegion
            EnvironmentConfigurations[].ConfigurationParameters
            EnvironmentConfigurations[].ConfigurationParameters.ParameterOverrides[]
            ProjectResourceTags[]
        """,
        ordered="""
            EnvironmentConfigurations
            EnvironmentConfigurations[].ConfigurationParameters.ParameterOverrides
            ProjectResourceTags
        """,
        scalars="""
            AllowCustomProjectResourceTags
            Description
            DomainIdentifier
            DomainUnitIdentifier
            EnvironmentConfigurations[].AwsAccount.AwsAccountId
            EnvironmentConfigurations[].AwsRegion.RegionName
            EnvironmentConfigurations[].ConfigurationParameters.ParameterOverrides[].IsEditable
            EnvironmentConfigurations[].ConfigurationParameters.ParameterOverrides[].Name
            EnvironmentConfigurations[].ConfigurationParameters.ParameterOverrides[].Value
            EnvironmentConfigurations[].ConfigurationParameters.SsmPath
            EnvironmentConfigurations[].DeploymentMode
            EnvironmentConfigurations[].DeploymentOrder
            EnvironmentConfigurations[].Description
            EnvironmentConfigurations[].EnvironmentBlueprintId
            EnvironmentConfigurations[].Name
            Name
            ProjectResourceTagsDescription
            ProjectResourceTags[].IsValueEditable
            ProjectResourceTags[].Key
            ProjectResourceTags[].Value
            Status
            UseDefaultConfigurations
        """,
    ),
}
