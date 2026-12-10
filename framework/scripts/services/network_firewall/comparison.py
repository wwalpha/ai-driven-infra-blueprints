"""Static NetworkFirewall comparison methods; container rules include their recursive contents."""

from comparison.methods import UNORDERED, properties

RULES = {
    "NetworkFirewall.ContainerAssociation": properties(
        scalars="ContainerAssociationName Type Description Tags[].Key Tags[].Value",
        objects="Tags[]",
        tags="Tags",
    ),
    "NetworkFirewall.Firewall": properties(
        objects="""
            AvailabilityZoneMappings[]
            SubnetMappings[]
            Tags[]
        """,
        ordered="""
            AvailabilityZoneMappings
            EnabledAnalysisTypes
            SubnetMappings
        """,
        scalars="""
            AvailabilityZoneChangeProtection
            AvailabilityZoneMappings[].AvailabilityZone
            DeleteProtection
            Description
            FirewallName
            FirewallPolicyArn
            FirewallPolicyChangeProtection
            SubnetChangeProtection
            SubnetMappings[].IPAddressType
            SubnetMappings[].SubnetId
            Tags[].Key
            Tags[].Value
            TransitGatewayId
            VpcId
        """,
        tags="""
            Tags
        """,
    ),
    "NetworkFirewall.FirewallPolicy": properties(
        objects="""
            FirewallPolicy
            FirewallPolicy.PolicyVariables
            FirewallPolicy.PolicyVariables.RuleVariables
            FirewallPolicy.StatefulEngineOptions
            FirewallPolicy.StatefulEngineOptions.FlowTimeouts
            FirewallPolicy.StatefulRuleGroupReferences[]
            FirewallPolicy.StatefulRuleGroupReferences[].Override
            FirewallPolicy.StatelessCustomActions[]
            FirewallPolicy.StatelessCustomActions[].ActionDefinition
            FirewallPolicy.StatelessCustomActions[].ActionDefinition.PublishMetricAction
            FirewallPolicy.StatelessCustomActions[].ActionDefinition.PublishMetricAction.Dimensions[]
            FirewallPolicy.StatelessRuleGroupReferences[]
            Tags[]
        """,
        ordered="""
            FirewallPolicy.StatefulDefaultActions
            FirewallPolicy.StatefulRuleGroupReferences
            FirewallPolicy.StatelessCustomActions
            FirewallPolicy.StatelessCustomActions[].ActionDefinition.PublishMetricAction.Dimensions
            FirewallPolicy.StatelessDefaultActions
            FirewallPolicy.StatelessFragmentDefaultActions
            FirewallPolicy.StatelessRuleGroupReferences
        """,
        scalars="""
            Description
            FirewallPolicy.EnableTLSSessionHolding
            FirewallPolicy.StatefulEngineOptions.FlowTimeouts.TcpIdleTimeoutSeconds
            FirewallPolicy.StatefulEngineOptions.RuleOrder
            FirewallPolicy.StatefulEngineOptions.StreamExceptionPolicy
            FirewallPolicy.StatefulRuleGroupReferences[].DeepThreatInspection
            FirewallPolicy.StatefulRuleGroupReferences[].Override.Action
            FirewallPolicy.StatefulRuleGroupReferences[].Priority
            FirewallPolicy.StatefulRuleGroupReferences[].ResourceArn
            FirewallPolicy.StatelessCustomActions[].ActionDefinition.PublishMetricAction.Dimensions[].Value
            FirewallPolicy.StatelessCustomActions[].ActionName
            FirewallPolicy.StatelessRuleGroupReferences[].Priority
            FirewallPolicy.StatelessRuleGroupReferences[].ResourceArn
            FirewallPolicy.TLSInspectionConfigurationArn
            FirewallPolicyName
            Tags[].Key
            Tags[].Value
        """,
        tags="""
            Tags
        """,
    ),
    "NetworkFirewall.LoggingConfiguration": properties(
        objects="""
            LoggingConfiguration
            LoggingConfiguration.LogDestinationConfigs[]
            LoggingConfiguration.LogDestinationConfigs[].LogDestination
        """,
        ordered="""
            LoggingConfiguration.LogDestinationConfigs
        """,
        scalars="""
            EnableMonitoringDashboard
            FirewallArn
            FirewallName
            LoggingConfiguration.LogDestinationConfigs[].LogDestinationType
            LoggingConfiguration.LogDestinationConfigs[].LogType
        """,
    ),
    "NetworkFirewall.RuleGroup": properties(
        objects="""
            RuleGroup
            RuleGroup.ReferenceSets
            RuleGroup.ReferenceSets.IPSetReferences
            RuleGroup.RuleVariables
            RuleGroup.RuleVariables.IPSets
            RuleGroup.RuleVariables.PortSets
            RuleGroup.RulesSource
            RuleGroup.RulesSource.RulesSourceList
            RuleGroup.RulesSource.StatefulRules[]
            RuleGroup.RulesSource.StatefulRules[].Header
            RuleGroup.RulesSource.StatefulRules[].RuleOptions[]
            RuleGroup.RulesSource.StatelessRulesAndCustomActions
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.CustomActions[]
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.CustomActions[].ActionDefinition
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.CustomActions[].ActionDefinition.PublishMetricAction
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.CustomActions[].ActionDefinition.PublishMetricAction.Dimensions[]
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[]
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.DestinationPorts[]
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.Destinations[]
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.SourcePorts[]
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.Sources[]
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.TCPFlags[]
            RuleGroup.StatefulRuleOptions
            SummaryConfiguration
            Tags[]
        """,
        ordered="""
            RuleGroup.RulesSource.RulesSourceList.TargetTypes
            RuleGroup.RulesSource.RulesSourceList.Targets
            RuleGroup.RulesSource.StatefulRules
            RuleGroup.RulesSource.StatefulRules[].RuleOptions
            RuleGroup.RulesSource.StatefulRules[].RuleOptions[].Settings
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.CustomActions
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.CustomActions[].ActionDefinition.PublishMetricAction.Dimensions
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.Actions
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.DestinationPorts
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.Destinations
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.Protocols
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.SourcePorts
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.Sources
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.TCPFlags
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.TCPFlags[].Flags
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.TCPFlags[].Masks
            SummaryConfiguration.RuleOptions
        """,
        scalars="""
            Capacity
            Description
            RuleGroup.RulesSource.RulesSourceList.GeneratedRulesType
            RuleGroup.RulesSource.RulesString
            RuleGroup.RulesSource.StatefulRules[].Action
            RuleGroup.RulesSource.StatefulRules[].Header.Destination
            RuleGroup.RulesSource.StatefulRules[].Header.DestinationPort
            RuleGroup.RulesSource.StatefulRules[].Header.Direction
            RuleGroup.RulesSource.StatefulRules[].Header.Protocol
            RuleGroup.RulesSource.StatefulRules[].Header.Source
            RuleGroup.RulesSource.StatefulRules[].Header.SourcePort
            RuleGroup.RulesSource.StatefulRules[].RuleOptions[].Keyword
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.CustomActions[].ActionDefinition.PublishMetricAction.Dimensions[].Value
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.CustomActions[].ActionName
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].Priority
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.DestinationPorts[].FromPort
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.DestinationPorts[].ToPort
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.Destinations[].AddressDefinition
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.SourcePorts[].FromPort
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.SourcePorts[].ToPort
            RuleGroup.RulesSource.StatelessRulesAndCustomActions.StatelessRules[].RuleDefinition.MatchAttributes.Sources[].AddressDefinition
            RuleGroup.StatefulRuleOptions.RuleOrder
            RuleGroupName
            Tags[].Key
            Tags[].Value
            Type
        """,
        tags="""
            Tags
        """,
    ),
    "NetworkFirewall.TLSInspectionConfiguration": properties(
        scalars="TLSInspectionConfigurationName Description Tags[].Key Tags[].Value",
        objects="TLSInspectionConfiguration Tags[]",
        tags="Tags",
    ),
    "NetworkFirewall.VpcEndpointAssociation": properties(
        scalars="""
            FirewallArn VpcId Description
            SubnetMapping.IPAddressType SubnetMapping.SubnetId
            Tags[].Key Tags[].Value
        """,
        objects="SubnetMapping Tags[]",
        tags="Tags",
    ),
}

RULES["NetworkFirewall.ContainerAssociation"][
    "ContainerMonitoringConfigurations"
] = UNORDERED
RULES["NetworkFirewall.ContainerAssociation"][
    "ContainerMonitoringConfigurations[].AttributeFilters"
] = UNORDERED
RULES["NetworkFirewall.TLSInspectionConfiguration"][
    "TLSInspectionConfiguration.ServerCertificateConfigurations[].ServerCertificates"
] = UNORDERED
