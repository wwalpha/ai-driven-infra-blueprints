"""DataZone reads use explicit domain/project identifiers."""

from typing import Any

from model.adapters.aws import Unresolved, execution_account, one

APIS = {
    ("datazone", "get_project"),
    ("datazone", "get_domain"),
    ("datazone", "list_domains"),
}
SDK_OPERATIONS = {
    "DataZone.Project": "get_project",
    "DataZone.Domain": "get_domain",
    "DataZone.Owner": "list_entity_owners",
    "DataZone.ProjectMembership": "list_project_memberships",
    "DataZone.Connection": "get_connection",
    "DataZone.EnvironmentBlueprintConfiguration": "get_environment_blueprint_configuration",
    "DataZone.DataSource": "get_data_source",
    "DataZone.Environment": "get_environment",
    "DataZone.EnvironmentProfile": "get_environment_profile",
}
CLOUDCONTROL_RESOURCE_TYPES = {"DataZone.PolicyGrant"}


def sensitive(prop: str) -> bool:
    return False


def fetch(ctx: Any, resource: Any, getter: str) -> dict[str, Any]:
    raise ValueError("DataZone has no adapter getter")


def member_detail(ctx, resource, operation):
    record = resource.provider_record()
    owner = operation == "list_entity_owners"
    inputs = {"domainIdentifier": record["DomainIdentifier"]}
    if owner:
        inputs.update(
            entityType=record["EntityType"], entityIdentifier=record["EntityIdentifier"]
        )
        actor, identifier = record["OwnerType"], record["OwnerIdentifier"]
    else:
        inputs["projectIdentifier"] = record["ProjectIdentifier"]
        actor, identifier = (
            record["MemberIdentifierType"].removesuffix("_IDENTIFIER"),
            record["MemberIdentifier"],
        )
    if actor not in {"USER", "GROUP"} or not identifier:
        raise Unresolved("unconfirmed DataZone user or group")
    key = "owners" if owner else "members"
    matches = []
    for item in ctx.pages("datazone", operation, **inputs)[key]:
        details = item if owner else item["memberDetails"]
        if details.get(actor.lower(), {}).get(actor.lower() + "Id") == identifier:
            matches.append(item)
    return {key: [one(matches, "datazone." + operation)]}


def fetch_sdk(ctx: Any, resource: Any, operation: str) -> dict[str, Any]:
    if operation == "get_domain":
        domain_id = resource.current("Id")
        if not domain_id:
            name = resource.value("Name")
            account = execution_account(ctx.target)
            domain = one(
                [
                    item
                    for item in ctx.pages("datazone", "list_domains").get("items", [])
                    if item.get("name") == name
                    and item.get("managedAccountId") == account
                ],
                "datazone.list_domains",
            )
            domain_id = domain.get("id")
            if not domain_id:
                raise Unresolved("DataZone domain has no confirmed Id")
        return ctx.call("datazone", operation, identifier=domain_id)
    if ctx.import_mode or ctx.standalone:
        return ctx.call(
            "datazone",
            operation,
            domainIdentifier=resource.value("DomainIdentifier"),
            identifier=resource.value("Id"),
        )
    if operation in {"list_entity_owners", "list_project_memberships"}:
        return member_detail(ctx, resource, operation)
    key = {
        "get_connection": "ConnectionId",
        "get_environment_blueprint_configuration": "EnvironmentBlueprintId",
    }.get(operation, "Id")
    domain, identifier = resource.current("DomainId"), resource.current(key)
    if identifier and not domain and resource.rows_for("DomainIdentifier"):
        domain = resource.value("DomainIdentifier")
    if not identifier or not domain:
        record = resource.provider_record()
        domain, identifier = record.get("DomainId"), record.get(key)
    if not domain or not identifier:
        raise Unresolved("missing confirmed DataZone domain or " + key)
    inputs = {"domainIdentifier": domain, "identifier": identifier}
    if operation == "get_connection":
        inputs["withSecret"] = False
    if operation == "get_environment_blueprint_configuration":
        inputs["environmentBlueprintIdentifier"] = inputs.pop("identifier")
    detail = ctx.call("datazone", operation, **inputs)
    if (
        detail.get("domainId") != domain
        or detail.get(key[0].lower() + key[1:]) != identifier
    ):
        raise Unresolved("DataZone response identity mismatch")
    return detail
