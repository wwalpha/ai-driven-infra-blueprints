"""Read mapped Space settings using both components of the Space identifier."""

APIS = {("sagemaker", "describe_space")}
SDK_OPERATIONS = {"SageMaker.Space": "describe_space"}


def sensitive(prop):
    return False


def fetch(ctx, resource, getter):
    raise ValueError("SageMaker has no adapter getter")


def fetch_sdk(ctx, resource, operation):
    if operation != "describe_space" or resource.kind != "SageMaker.Space":
        raise ValueError("Unsupported SageMaker SDK read")
    return ctx.call(
        "sagemaker",
        operation,
        DomainId=resource.value("DomainId"),
        SpaceName=resource.value("SpaceName"),
    )
