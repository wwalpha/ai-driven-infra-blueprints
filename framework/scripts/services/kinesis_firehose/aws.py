"""data-firehose: selected properties -> read-only SDK responses; inputs in fetch()."""

from model.adapters.aws import AcquisitionError, Unresolved, one

DESCRIBE = "firehose.describe_delivery_stream"
APIS = {("firehose", "describe_delivery_stream")}
S3 = "S3DestinationDescription"
EXTENDED_S3 = "ExtendedS3DestinationDescription"


def sensitive(prop):
    return False


def primary_s3(destination):
    if not isinstance(destination, dict):
        raise AcquisitionError(DESCRIBE, "InvalidDestinationResponse")
    kinds = {key for key in destination if key.endswith("DestinationDescription")}
    if EXTENDED_S3 in kinds:
        kinds.discard(S3)  # AWS also returns the legacy S3 view of Extended S3.
    if len(kinds) != 1:
        raise AcquisitionError(DESCRIBE, "InvalidDestinationResponse")
    kind = kinds.pop()
    if kind not in {S3, EXTENDED_S3}:
        raise AcquisitionError(DESCRIBE, "UnsupportedDestinationType")
    settings = destination[kind]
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
    return primary_s3(one(destinations, DESCRIBE))


SDK_OPERATIONS = {"KinesisFirehose.DeliveryStream": "describe_delivery_stream"}


def fetch_sdk(ctx, r, operation):
    ctx.fetch(
        r, "destination"
    )  # Validate the complete paginated destination selection.
    return ctx.call(
        "firehose", operation, DeliveryStreamName=r.value("DeliveryStreamName")
    )
