"""network-firewall service registration."""

from ..reference_data import ServiceDeclaration
from .references import REFERENCES

DECLARATION = ServiceDeclaration(
    "network-firewall",
    (
        "NetworkFirewall.ContainerAssociation",
        "NetworkFirewall.Firewall",
        "NetworkFirewall.FirewallPolicy",
        "NetworkFirewall.LoggingConfiguration",
        "NetworkFirewall.RuleGroup",
        "NetworkFirewall.TLSInspectionConfiguration",
        "NetworkFirewall.VpcEndpointAssociation",
    ),
    REFERENCES,
    package="network_firewall",
)
