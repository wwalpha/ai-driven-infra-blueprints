"""Resource Access Manager service registration."""

from ..reference_data import ReferenceTables, ServiceDeclaration
from . import design

DECLARATION = ServiceDeclaration(
    "ram",
    (
        "RAM.Permission",
        "RAM.PermissionAssociation",
        "RAM.PrincipalAssociation",
        "RAM.ResourceAssociation",
        "RAM.ResourceShare",
        "RAM.SourceAssociation",
    ),
    ReferenceTables(),
    design=design,
)
