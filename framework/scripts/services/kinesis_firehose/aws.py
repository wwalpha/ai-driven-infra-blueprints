"""data-firehose: selected properties -> read-only SDK responses; inputs in fetch()."""

from urllib.parse import urlsplit

from model.adapters.aws import AcquisitionError, Unresolved, one

DESCRIBE = "firehose.describe_delivery_stream"
APIS = {("firehose", "describe_delivery_stream")}
S3 = "S3DestinationDescription"
EXTENDED_S3 = "ExtendedS3DestinationDescription"
HTTP = "HttpEndpointDestinationDescription"
HTTP_CONFIGURATION = "HttpEndpointDestinationConfiguration"


def sensitive(prop):
    return False


def primary_destination(destination):
    if not isinstance(destination, dict):
        raise AcquisitionError(DESCRIBE, "InvalidDestinationResponse")
    kinds = {key for key in destination if key.endswith("DestinationDescription")}
    if EXTENDED_S3 in kinds:
        kinds.discard(S3)  # AWS also returns the legacy S3 view of Extended S3.
    if len(kinds) != 1:
        raise AcquisitionError(DESCRIBE, "InvalidDestinationResponse")
    kind = kinds.pop()
    if kind == HTTP:
        return {HTTP_CONFIGURATION: http_settings(destination[kind])}
    if kind in {S3, EXTENDED_S3}:
        return s3_settings(destination[kind])
    raise AcquisitionError(DESCRIBE, "UnsupportedDestinationType")


def s3_settings(settings):
    if (
        not isinstance(settings, dict)
        or any(
            not isinstance(settings.get(key), str) or not settings[key].strip()
            for key in ("BucketARN", "RoleARN")
        )
        or any(
            key in settings and not isinstance(settings[key], dict)
            for key in (
                "BufferingHints",
                "CloudWatchLoggingOptions",
                "EncryptionConfiguration",
            )
        )
    ):
        raise AcquisitionError(DESCRIBE, "InvalidDestinationResponse")
    return settings


def http_settings(settings):
    if not isinstance(settings, dict) or any(
        key in settings and not isinstance(settings[key], dict)
        for key in (
            "BufferingHints",
            "CloudWatchLoggingOptions",
            "ProcessingConfiguration",
            "RequestConfiguration",
            "RetryOptions",
            "SecretsManagerConfiguration",
        )
    ):
        raise AcquisitionError(DESCRIBE, "InvalidDestinationResponse")
    endpoint = settings.get("EndpointConfiguration")
    url = endpoint.get("Url") if isinstance(endpoint, dict) else None
    try:
        target = urlsplit(url) if isinstance(url, str) else None
        if (
            target is None
            or target.scheme != "https"
            or not target.hostname
            or target.username is not None
            or "?" in url
            or "#" in url
            or any(char.isspace() for char in url)
        ):
            raise ValueError
    except ValueError:
        raise AcquisitionError(DESCRIBE, "InvalidDestinationResponse") from None
    secret = settings.get("SecretsManagerConfiguration")
    if secret is not None and (
        type(secret.get("Enabled")) is not bool
        or (secret["Enabled"] and not secret.get("SecretARN"))
    ):
        raise AcquisitionError(DESCRIBE, "InvalidDestinationResponse")
    # The read API never supplies credentials needed to recreate the endpoint.
    # Project only named endpoint fields and exclude arbitrary request attributes.
    request = settings.get("RequestConfiguration", {})
    return {
        **{
            key: settings[key]
            for key in (
                "BufferingHints",
                "CloudWatchLoggingOptions",
                "ProcessingConfiguration",
                "RetryOptions",
                "RoleARN",
                "S3BackupMode",
                "SecretsManagerConfiguration",
            )
            if key in settings
        },
        "EndpointConfiguration": {
            key: endpoint[key] for key in ("Name", "Url") if key in endpoint
        },
        "RequestConfiguration": {"ContentEncoding": request["ContentEncoding"]}
        if "ContentEncoding" in request
        else {},
        "S3Configuration": s3_settings(settings.get("S3DestinationDescription")),
    }


def fetch(ctx, r, getter):
    name = r.value("DeliveryStreamName")
    record = ctx.call("firehose", "describe_delivery_stream", DeliveryStreamName=name)[
        "DeliveryStreamDescription"
    ]
    if getter == "base":
        return record
    destinations = list(record.get("Destinations", []))
    seen = set()
    while record.get("HasMoreDestinations"):
        if not record.get("Destinations"):
            raise Unresolved("destination continuation is missing")
        continuation = record["Destinations"][-1]["DestinationId"]
        if continuation in seen:
            raise Unresolved("destination continuation repeated")
        seen.add(continuation)
        record = ctx.call(
            "firehose",
            "describe_delivery_stream",
            DeliveryStreamName=name,
            ExclusiveStartDestinationId=continuation,
        )["DeliveryStreamDescription"]
        destinations.extend(record.get("Destinations", []))
    return primary_destination(one(destinations, DESCRIBE))


SDK_OPERATIONS = {"KinesisFirehose.DeliveryStream": "describe_delivery_stream"}


def fetch_sdk(ctx, r, operation):
    ctx.fetch(
        r, "destination"
    )  # Validate the complete paginated destination selection.
    return ctx.call(
        "firehose", operation, DeliveryStreamName=r.value("DeliveryStreamName")
    )
