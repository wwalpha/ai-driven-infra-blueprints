"""Resource Access Manager comparison methods."""

from comparison.methods import UNORDERED, properties

RULES = {
    "RAM.Permission": properties(
        scalars="Name ResourceType Tags[].Key Tags[].Value",
        objects="PolicyTemplate Tags[]",
        tags="Tags",
    ),
    "RAM.PermissionAssociation": properties(
        scalars="PermissionArn ResourceShareArn Replace",
    ),
    "RAM.PrincipalAssociation": properties(scalars="ResourceShareArn Principal"),
    "RAM.ResourceAssociation": properties(scalars="ResourceShareArn ResourceArn"),
    "RAM.ResourceShare": properties(
        scalars="""
            Name
            AllowExternalPrincipals
            ResourceShareConfiguration.ExclusiveAccountAccess
            ResourceShareConfiguration.RetainSharingOnAccountLeaveOrganization
            Tags[].Key
            Tags[].Value
        """,
        objects="ResourceShareConfiguration Tags[]",
        tags="Tags",
    ),
    "RAM.SourceAssociation": properties(scalars="ResourceShareArn SourceId"),
}

for path in ("PermissionArns", "Principals", "ResourceArns", "Sources"):
    RULES["RAM.ResourceShare"][path] = UNORDERED
