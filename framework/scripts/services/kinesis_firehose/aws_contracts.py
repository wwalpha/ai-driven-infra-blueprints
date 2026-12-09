"""Offline data-firehose adapter fixtures."""

from copy import deepcopy
from pathlib import Path
from typing import Any

from model.importing import cli, inventory
from model.importing.adapter_contract_cases.core import (
    clear_fetch,
    failure_branches,
    fixture_context,
    fixture_properties,
    fixture_resource,
)
from model.importing.adapter_contract_cases.fake_sdk import DirectCalls


class FirehoseCalls(DirectCalls):
    mode = "normal"

    def pages(self, api: str, operation: str, **inputs: Any) -> dict[str, Any]:
        self.request(api, operation, inputs)
        if self.error:
            raise self.error
        if (api, operation, inputs) != ("firehose", "list_delivery_streams", {}):
            raise ValueError("Firehose inventory scope differs")
        return self.response(
            api,
            operation,
            {"DeliveryStreamNames": ["fixture"], "HasMoreDeliveryStreams": False},
        )

    def call(self, api: str, operation: str, **inputs: Any) -> dict[str, Any]:
        self.request(api, operation, inputs)
        if self.error:
            raise self.error
        if (api, operation) != (
            "firehose",
            "describe_delivery_stream",
        ) or inputs not in (
            {"DeliveryStreamName": "fixture"},
            {
                "DeliveryStreamName": "fixture",
                "ExclusiveStartDestinationId": "destination-1",
            },
        ):
            raise ValueError("Firehose name or continuation differs")
        result = deepcopy(self.payload)
        if self.mode in {"legacy", "extended-with-legacy", "http-backup"}:
            dest = result["Destinations"][0]
            body = dest.pop("ExtendedS3DestinationDescription")
            legacy = dict(body)
            legacy.pop("ErrorOutputPrefix")
            if self.mode == "http-backup":
                dest["HttpEndpointDestinationDescription"] = {
                    "S3BackupMode": "FailedDataOnly",
                    "S3DestinationDescription": legacy,
                }
            else:
                dest["S3DestinationDescription"] = legacy
                if self.mode == "extended-with-legacy":
                    dest["ExtendedS3DestinationDescription"] = body
        elif self.mode in {
            "missing-bucket",
            "missing-role",
            "invalid-s3",
            "invalid-logging",
        }:
            destination = result["Destinations"][0]
            body = destination["ExtendedS3DestinationDescription"]
            if self.mode == "invalid-s3":
                destination["ExtendedS3DestinationDescription"] = []
            elif self.mode == "invalid-logging":
                body["CloudWatchLoggingOptions"] = []
            else:
                body.pop("BucketARN" if self.mode == "missing-bucket" else "RoleARN")
            # Deliberately pass malformed AWS data through to exercise the adapter.
            return {"DeliveryStreamDescription": result}
        elif self.mode == "multiple":
            result["Destinations"] *= 2
        elif self.mode in {"empty", "missing-continuation"}:
            result["Destinations"] = []
            result["HasMoreDestinations"] = self.mode == "missing-continuation"
        elif self.mode in {"pagination", "repeat"}:
            result["HasMoreDestinations"] = (
                self.mode == "repeat" or "ExclusiveStartDestinationId" not in inputs
            )
            if self.mode == "pagination" and "ExclusiveStartDestinationId" in inputs:
                result["Destinations"] = []
        return self.response(api, operation, {"DeliveryStreamDescription": result})


def check_destination_captures(ctx, fake, record, properties):
    failures = {
        "http-backup": "UnsupportedDestinationType",
        "missing-bucket": "InvalidDestinationResponse",
        "missing-role": "InvalidDestinationResponse",
        "invalid-s3": "InvalidDestinationResponse",
        "invalid-logging": "InvalidDestinationResponse",
    }
    for mode in ("legacy", "extended-with-legacy", *failures):
        fake.mode = mode
        clear_fetch(ctx)
        captured = cli.normalize_records(ctx, "data-firehose", [record])[0]["properties"]
        if mode in failures:
            expected = {
                "status": "unavailable",
                "reason": failures[mode],
                "errorCode": failures[mode],
            }
            if not all(captured[prop] == expected for prop in properties):
                raise ValueError("Firehose unavailable acquisition differs: " + mode)
            continue
        prefix = "KinesisFirehose.DeliveryStream.S3DestinationConfiguration."
        for field, value in (
            ("Prefix", ""),
            ("CloudWatchLoggingOptions.Enabled", False),
        ):
            result = captured[prefix + field]
            actual = result.get("value")
            if (
                result["status"] != "captured"
                or not isinstance(actual, type(value))
                or actual != value
            ):
                raise ValueError("Firehose false or empty value was lost: " + field)
        error_prefix = captured[prefix + "ErrorOutputPrefix"]
        if mode == "legacy" and error_prefix["status"] != "missing":
            raise ValueError("An omitted S3 property must be missing")
        if mode == "extended-with-legacy" and (
            error_prefix["status"] != "captured" or error_prefix["value"] != "errors/"
        ):
            raise ValueError("Extended S3 must take precedence over its legacy view")


def firehose_fixture(root: Path, mapping: Any, properties: list[str]) -> dict[str, Any]:
    dest = {
        "RoleARN": "arn:aws:iam::123456789012:role/fixture",
        "BucketARN": "arn:aws:s3:::fixture-bucket",
        "Prefix": "",
        "ErrorOutputPrefix": "errors/",
        "BufferingHints": {"IntervalInSeconds": 300, "SizeInMBs": 5},
        "CompressionFormat": "GZIP",
        "EncryptionConfiguration": {"NoEncryptionConfig": "NoEncryption"},
        "CloudWatchLoggingOptions": {
            "Enabled": False,
            "LogGroupName": "fixture",
            "LogStreamName": "delivery",
        },
    }
    payload = {
        "DeliveryStreamName": "fixture",
        "DeliveryStreamARN": "arn:aws:firehose:ap-northeast-1:123456789012:deliverystream/fixture",
        "DeliveryStreamStatus": "ACTIVE",
        "DeliveryStreamType": "DirectPut",
        "VersionId": "1",
        "HasMoreDestinations": False,
        "Destinations": [
            {"DestinationId": "destination-1", "ExtendedS3DestinationDescription": dest}
        ],
        "DeliveryStreamEncryptionConfiguration": {"KeyType": "AWS_OWNED_CMK"},
    }
    ctx, fake = fixture_context(root, "data-firehose", FirehoseCalls, payload)
    record = inventory.adapter_inventory(
        ctx, "data-firehose", ("KinesisFirehose.DeliveryStream",)
    )[0]
    resource = fixture_resource(root, ctx, "data-firehose", record)
    getter = mapping.properties[properties[0]].field.getter
    cases = {
        "DeliveryStreamName": ("DeliveryStreamName", "typed", "fixture"),
        "DeliveryStreamType": ("DeliveryStreamType", "typed", "DirectPut"),
        "DeliveryStreamEncryptionConfigurationInput.KeyType": (
            "DeliveryStreamEncryptionConfiguration.KeyType",
            "typed",
            "AWS_OWNED_CMK",
        ),
    }
    for name in (
        "RoleARN",
        "BucketARN",
        "Prefix",
        "ErrorOutputPrefix",
        "CompressionFormat",
    ):
        cases["S3DestinationConfiguration." + name] = (
            name,
            "arn" if name.endswith("ARN") else "typed",
            dest[name],
        )
    for group in ("BufferingHints", "CloudWatchLoggingOptions"):
        for name, value in dest[group].items():
            path = group + "." + name
            cases["S3DestinationConfiguration." + path] = (
                path,
                "name" if name == "LogGroupName" else "typed",
                value,
            )
    items = fixture_properties(
        ctx,
        resource,
        mapping,
        properties,
        "KinesisFirehose.DeliveryStream",
        cases,
        ["normal", "access-denied", "missing-selector"],
    )
    if getter == "destination":
        for mode in ("legacy", "pagination"):
            fake.mode = mode
            clear_fetch(ctx)
            result = resource.module.fetch(ctx, resource, getter)
            if (
                result.get("BucketARN") != dest["BucketARN"]
                or result.get("Prefix") != ""
            ):
                raise ValueError("Firehose destination variant differs")
        for mode in ("multiple", "empty", "missing-continuation", "repeat"):
            fake.mode = mode
            try:
                resource.module.fetch(ctx, resource, getter)
            except (cli.comparator().Unresolved, cli.comparator().AcquisitionError):
                pass
            else:
                raise ValueError("Invalid destination selection was accepted: " + mode)
        check_destination_captures(ctx, fake, record, properties)
        fake.mode = "normal"
        for item in items.values():
            if item["status"] == "verified":
                item["branches"].extend(
                    [
                        "extended-s3",
                        "legacy-s3",
                        "pagination",
                        "ambiguous",
                        "empty",
                        "missing-continuation",
                        "repeated-continuation",
                        "omitted-optional-value",
                        "false-and-empty-values",
                        "extended-with-legacy",
                        "http-with-s3-backup",
                        "invalid-s3-response",
                    ]
                )
    failure_branches(
        ctx,
        fake,
        resource,
        mapping,
        properties[0],
        "firehose.describe_delivery_stream",
        "DeliveryStreamName",
    )
    return items


CONTRACTS = (
    (
        ("KinesisFirehose.DeliveryStream", "base"),
        firehose_fixture,
        "firehose.describe_delivery_stream",
        ("DeliveryStreamName",),
    ),
    (
        ("KinesisFirehose.DeliveryStream", "destination"),
        firehose_fixture,
        "firehose.describe_delivery_stream",
        ("DeliveryStreamName",),
    ),
)
