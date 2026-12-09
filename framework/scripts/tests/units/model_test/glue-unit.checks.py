"""Offline Glue audit projection, formal references and redacted standalone output."""

import json
import sys
from datetime import datetime, timezone
from functools import partial as _bind_framework_callback
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from aws_mapping_compare import comparison
from support.model_sources import write_model
from support.model_test_references import ReferenceFixture
from support.model_test_runner import CLI, generated, load_fixture, prepare, snapshot
from support.pytest_cli import run

from model import audit as generator

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


SECRET_ARN = "arn:aws:secretsmanager:ap-northeast-1:123456789012:secret:fixture-AbCd12"
SECRET_PROP = "Glue.Connection.ConnectionInput.AuthenticationConfiguration.SecretArn"
ATHENA_PROP = "Glue.Connection.ConnectionInput.AthenaProperties"
CONNECTION_PROPERTIES = "Glue.Connection.ConnectionInput.ConnectionProperties"


def glue_snapshot(
    root, observed=SECRET_ARN, attribute="Arn", duplicate=False, connection_properties=None
):
    project = load_fixture("audit/base")[0]["project"]
    (root / "project.json").write_text(json.dumps(project), encoding="utf-8")
    properties = {
        "CatalogId": "123456789012",
        "ConnectionInput.Name": "fixture-connection",
        "ConnectionInput.ConnectionType": "JDBC",
        "ConnectionInput.AthenaProperties": {"workgroup": "primary"},
        "ConnectionInput.AuthenticationConfiguration.SecretArn": ReferenceFixture.ref(
            "SecretsManager_Secret_001", attribute
        ),
    }
    if connection_properties is not None:
        properties["ConnectionInput.ConnectionProperties"] = connection_properties
    consumer = ReferenceFixture.model("Glue.Connection", "Glue_Connection_001", properties)
    producer = ReferenceFixture.model(
        "SecretsManager.Secret",
        "SecretsManager_Secret_001",
        {
            "Name": "fixture",
            "Id": ReferenceFixture.ref("SecretsManager_Secret_001", "Id"),
        },
    )
    if observed is not None:
        producer["observed.row.001-002.value"] = "`" + observed + "`"
    if duplicate:
        for key, value in list(producer.items()):
            if key.startswith(("desired.resource.001.", "desired.row.001-001.")):
                producer[key.replace(".001", ".002", 1)] = value
        producer["desired.resource.002.logicalId"] = "SecretsManager_Secret_002"
        producer["desired.resource.002.anchor"] = "fixture-other"
        producer["desired.resource.002.cfn-logicalId"] = "fixture-Other"
        producer["desired.service.identity.lastAllocated"] = json.dumps(
            {"SecretsManager.Secret": 2}
        )
    write_model(root / "model/dev/cde/glue.properties", consumer)
    write_model(root / "model/dev/cde/secrets-manager.properties", producer)
    before = {p: p.read_bytes() for p in (root / "model").rglob("*.properties")}
    # Any attempted subprocess during generation is a test failure, including AWS CLI.
    with patch("subprocess.run", side_effect=AssertionError("offline generation")):
        source, _, _ = generator.generate(root, "dev", "cde", "glue")
    embedded = snapshot(source)
    assert {p: p.read_bytes() for p in before} == before
    assert "dev/cde/secrets-manager" not in embedded["models"]
    return source, embedded


def glue_cli(athena=None, secret=SECRET_ARN):
    connection = {
        "Name": "fixture-connection",
        "ConnectionType": "JDBC",
        "AuthenticationConfiguration": {"SecretArn": secret},
        "ConnectionProperties": {"PASSWORD": "secret-value-never-print"},
    }
    if athena is not None:
        connection["AthenaProperties"] = athena
    return CLI({("glue", "get-connection"): {"Connection": connection}})


@pytest.mark.parametrize("attribute", ["Arn", "Id"])
def test_glue_confirmed_secret_reference(tmp_path, attribute):
    source, snapshot = glue_snapshot(tmp_path, attribute=attribute)
    row = snapshot["referenceRows"]["dev/cde/glue"]["001-005"]
    assert (row["status"], row["value"]) == ("resolved", SECRET_ARN)
    namespace = generated(source, tmp_path)
    cli = glue_cli({"workgroup": "primary"})
    _, _, records = namespace["audit"](snapshot, None, cli)
    assert {r["propertiesKey"]: r["status"] for r in records} == {
        "Glue.Connection.CatalogId": "match",
        "Glue.Connection.ConnectionInput.Name": "match",
        "Glue.Connection.ConnectionInput.ConnectionType": "match",
        ATHENA_PROP: "match",
        SECRET_PROP: "match",
    }
    assert [(api, args) for api, args, _ in cli.calls] == [
        (("sts", "get-caller-identity"), {}),
        (
            ("glue", "get-connection"),
            {
                "CatalogId": "123456789012",
                "Name": "fixture-connection",
                "HidePassword": True,
            },
        ),
    ]


@pytest.mark.parametrize(
    "observed, status",
    [
        (None, "logical_only"),
        ("PENDING_DEPLOY", "pending_deploy"),
        ("not-an-arn", "unresolved"),
    ],
)
def test_glue_unconfirmed_secret_remains_error(tmp_path, observed, status):
    source, snapshot = glue_snapshot(tmp_path, observed)
    row = snapshot["referenceRows"]["dev/cde/glue"]["001-005"]
    assert row["status"] == status
    assert row["value"] is None
    namespace = generated(source, tmp_path)
    cli = glue_cli({"workgroup": "primary"})
    cli.fail = ("secretsmanager", "describe-secret")
    _, _, records = namespace["audit"](snapshot, None, cli)
    item = next(r for r in records if r["propertiesKey"] == SECRET_PROP)
    assert item["status"] == "design_unresolved"
    assert "Design reference unresolved" in item["reason"]
    assert {api for api, _, _ in cli.calls} <= {
        ("sts", "get-caller-identity"),
        ("glue", "get-connection"),
        ("secretsmanager", "describe-secret"),
    }


@pytest.mark.parametrize(
    "response, actual, fail, expected",
    [
        ({"Name": "fixture", "ARN": SECRET_ARN}, SECRET_ARN, None, "match"),
        (
            {"Name": "fixture", "ARN": SECRET_ARN},
            SECRET_ARN + "other",
            None,
            "difference",
        ),
        ({"Name": "wrong", "ARN": SECRET_ARN}, SECRET_ARN, None, "design_unresolved"),
        (
            {"Name": "fixture", "ARN": SECRET_ARN},
            SECRET_ARN,
            ("secretsmanager", "describe-secret"),
            "design_unresolved",
        ),
    ],
)
def test_glue_runtime_secret_identity(tmp_path, response, actual, fail, expected):
    source, snapshot = glue_snapshot(tmp_path, observed=None)
    row = snapshot["referenceRows"]["dev/cde/glue"]["001-005"]
    assert row["status"] == "logical_only"
    namespace = generated(source, tmp_path)
    cli = glue_cli({"workgroup": "primary"}, actual)
    cli.responses[("secretsmanager", "describe-secret")] = response
    cli.fail = fail
    _, _, records = namespace["audit"](snapshot, None, cli)
    item = next(r for r in records if r["propertiesKey"] == SECRET_PROP)
    assert item["status"] == expected
    assert any(
        api == ("secretsmanager", "describe-secret") and args == {"SecretId": "fixture"}
        for api, args, _ in cli.calls
    )


@pytest.mark.parametrize(
    "outcome, expected",
    [
        ("match", "match"),
        ("different_url", "difference"),
        ("access_denied", "design_unresolved"),
        ("wrong_identity", "design_unresolved"),
        ("duplicate_name", "design_unresolved"),
    ],
)
def test_glue_nested_sub_secret_reference(tmp_path, outcome, expected):
    reference = ReferenceFixture.ref("SecretsManager_Secret_001", "Arn")
    properties = {
        "SECRET_ID": {"Fn::Sub": ["${Secret}", {"Secret": reference}]},
        "JDBC_CONNECTION_URL": "jdbc:postgresql://fixture/db",
    }
    source, embedded = glue_snapshot(
        tmp_path,
        observed=None,
        duplicate=outcome == "duplicate_name",
        connection_properties=properties,
    )
    assert SECRET_ARN not in source
    cli = glue_cli({"workgroup": "primary"})
    cli.responses[("glue", "get-connection")]["Connection"]["ConnectionProperties"] = {
        "SECRET_ID": SECRET_ARN,
        "JDBC_CONNECTION_URL": properties["JDBC_CONNECTION_URL"]
        + ("-other" if outcome == "different_url" else ""),
    }
    call = ("secretsmanager", "describe-secret")
    cli.responses[call] = {
        "Name": "wrong" if outcome == "wrong_identity" else "fixture",
        "ARN": SECRET_ARN,
    }
    if outcome == "access_denied":
        cli.responses[call] = {
            "$error": json.dumps({"Code": "AccessDenied", "Message": "private detail"})
        }
    namespace = generated(source, tmp_path)
    _, _, records = namespace["audit"](embedded, None, cli)
    record = next(r for r in records if r["propertiesKey"] == CONNECTION_PROPERTIES)
    assert record["status"] == expected, record
    if expected == "design_unresolved":
        assert "Design reference unresolved" in record["reason"]
        assert {
            "access_denied": "AccessDenied",
            "wrong_identity": "does not match the Model",
            "duplicate_name": "no confirmed producer observation",
        }[outcome] in record["reason"], record["reason"]
        assert "private detail" not in record["reason"]
    else:
        assert record["designValue"] == {
            "SECRET_ID": SECRET_ARN,
            "JDBC_CONNECTION_URL": properties["JDBC_CONNECTION_URL"],
        }
    assert SECRET_ARN not in json.dumps(embedded)
    assert [(api, args) for api, args, _ in cli.calls if api[0] == "secretsmanager"] == (
        [] if outcome == "duplicate_name" else [(call, {"SecretId": "fixture"})]
    )
    assert any(api == ("glue", "get-connection") for api, _, _ in cli.calls)


@pytest.mark.parametrize(
    "identifier_mismatch, start_on_creation", [(True, None), (False, False), (False, True)]
)
def test_glue_trigger_cloudcontrol_audit(tmp_path, identifier_mismatch, start_on_creation):
    inputs, _ = load_fixture("audit/base")
    properties = {
        "Name": "fixture-trigger",
        "Type": "SCHEDULED",
        "Description": "expected description",
        "Actions": [{"JobName": "fixture-job"}],
        "Schedule": "cron(0 0 * * ? *)",
    }
    model_properties = dict(properties)
    if start_on_creation is not None:
        model_properties["StartOnCreation"] = start_on_creation
    inputs.update(
        service="glue",
        model=ReferenceFixture.model("Glue.Trigger", "Glue_Trigger_001", model_properties),
    )
    source = prepare(tmp_path, inputs)
    cli = CLI(
        {
            ("cloudcontrol", "get-resource"): {
                "ResourceDescription": {
                    "Identifier": properties["Name"],
                    "Properties": json.dumps(
                        {**properties, "Description": "actual description"}
                    ),
                }
            }
        }
    )
    namespace = generated(source, tmp_path)
    embedded = namespace["SNAPSHOT"]
    if identifier_mismatch:
        embedded["mappings"]["glue"]["getters"]["provider-glue-trigger"]["identifier"] = [
            "/properties/Description"
        ]
    profile, account, records = namespace["audit"](embedded, None, cli)
    cloud_calls = [(api, args) for api, args, _ in cli.calls if api[0] != "sts"]
    if identifier_mismatch:
        assert len(records) == len(properties)
        assert all(r["status"] == "design_unresolved" for r in records), records
        assert not cloud_calls
        return
    expected_status = {
        "Glue.Trigger." + prop: "difference" if prop == "Description" else "match"
        for prop in properties
    }
    key = "Glue.Trigger.StartOnCreation"
    expected_status[key] = "excluded"
    by_property = {r["propertiesKey"]: r for r in records}
    statuses = {prop: r["status"] for prop, r in by_property.items()}
    assert statuses == expected_status
    assert by_property[key]["designValue"] is start_on_creation
    assert by_property[key]["awsValue"] is None
    report, exit_code = namespace["report"](
        embedded, profile, account, records, datetime.now(timezone.utc)
    )
    assert exit_code == 1
    assert (
        "[INFO] Glue.Trigger | fixture-trigger | StartOnCreation\n"
        f"  Design: {json.dumps(start_on_creation)}\n"
        "  Verification: NOT_VERIFIABLE\n"
    ) in report
    assert cloud_calls and all(
        api == ("cloudcontrol", "get-resource")
        and args == {"TypeName": "AWS::Glue::Trigger", "Identifier": properties["Name"]}
        for api, args in cloud_calls
    )


def test_glue_ambiguous_secret_name_remains_error(tmp_path):
    source, snapshot = glue_snapshot(tmp_path, observed=None, duplicate=True)
    row = snapshot["referenceRows"]["dev/cde/glue"]["001-005"]
    assert row["status"] == "logical_only"
    assert not row.get("producer", {}).get("secretName")
    cli = glue_cli({"workgroup": "primary"})
    records = generated(source, tmp_path)["audit"](snapshot, None, cli)[2]
    item = next(r for r in records if r["propertiesKey"] == SECRET_PROP)
    assert item["status"] == "design_unresolved"
    assert all(api != ("secretsmanager", "describe-secret") for api, _, _ in cli.calls)


@pytest.mark.parametrize(
    "athena, status",
    [
        ({"workgroup": "primary"}, "match"),
        ({"workgroup": "other"}, "difference"),
        ({}, "difference"),
        (None, "difference"),
    ],
)
def test_glue_athena_sdk_projection(tmp_path, athena, status):
    source, snapshot = glue_snapshot(tmp_path)
    field = snapshot["mappings"]["glue"]["properties"][ATHENA_PROP]["field"]
    assert (field["getter"], field["path"], field["classification"]) == (
        "base",
        "AthenaProperties",
        "supported",
    )
    # Ordinary Compare and the immutable catalog keep their original classification.
    original = comparison(generator.ROOT, "glue")[1][ATHENA_PROP].field
    assert original.classification == "sdk_unavailable"
    assert "cloudcontrol.get_resource" in original.reason
    namespace = generated(source, tmp_path)
    _, _, records = namespace["audit"](snapshot, None, glue_cli(athena))
    item = next(r for r in records if r["propertiesKey"] == ATHENA_PROP)
    assert item["status"] == status


def _unavailable_shape(original, /, shape, path):
    if path == "Connection.AthenaProperties":
        raise ValueError("unknown SDK response path: " + path)
    return original(shape, path)


def test_glue_projection_requires_sdk_shape(tmp_path):
    original = generator._imports_aws_mapping.response_shape

    unavailable = _bind_framework_callback(_unavailable_shape, original)

    with patch.object(generator._imports_aws_mapping, "response_shape", unavailable):
        with pytest.raises(ValueError, match="Connection.AthenaProperties"):
            glue_snapshot(tmp_path)


@pytest.mark.parametrize(
    "observed, secret, code",
    [
        (SECRET_ARN, SECRET_ARN, 0),
        (SECRET_ARN, SECRET_ARN + "-different", 1),
        (None, SECRET_ARN, 2),
        ("PENDING_DEPLOY", SECRET_ARN, 1),  # Explicit pending is NG.
        ("not-an-arn", SECRET_ARN, 2),
    ],
)
def test_glue_standalone_redacts_console_and_log(
    tmp_path, capsys, observed, secret, code
):
    source, _ = glue_snapshot(tmp_path, observed)
    namespace = generated(source, tmp_path)
    script = tmp_path / "tests/dev/cde/glue.py"
    cli = glue_cli({"workgroup": "primary"}, secret)
    cli.fail = ("secretsmanager", "describe-secret")
    assert namespace["main"]([], cli_runner=cli, script_path=script) == code
    text = capsys.readouterr().out
    logs = list((tmp_path / "tests/results/dev/cde").glob("glue.log"))
    assert len(logs) == 1
    assert logs[0].read_text(encoding="utf-8") == text
    assert "[REDACTED]" in text
    for private in (SECRET_ARN, secret, "secret-value-never-print"):
        assert private not in text


KMS_KEY_ID = "mrk-0123456789abcdef0123456789abcdef"
KMS_KEY_ARN = "arn:aws:kms:ap-northeast-1:123456789012:key/" + KMS_KEY_ID
KMS_ALIAS_ARN = "arn:aws:kms:ap-northeast-1:123456789012:alias/fixture"
S3_KEY_ARNS = [KMS_KEY_ARN, KMS_ALIAS_ARN, KMS_KEY_ARN]


def glue_encryption_audit(root, design_cloudwatch):
    glue = ReferenceFixture.model(
        "Glue.SecurityConfiguration",
        "Glue_SecurityConfiguration_001",
        {
            "Name": "fixture-encryption",
            "EncryptionConfiguration.CloudWatchEncryption.KmsKeyArn": design_cloudwatch,
            "EncryptionConfiguration.S3Encryptions[].KmsKeyArn": [
                KMS_KEY_ARN,
                ReferenceFixture.ref("KMS_Alias_002", "Arn"),
                KMS_KEY_ARN,
            ],
        },
    )
    glue["desired.row.001-003.valueShape"] = "projection"
    kms = ReferenceFixture.model(
        "KMS.Key",
        "KMS_Key_001",
        {"KeyId": ReferenceFixture.ref("KMS_Key_001", "KeyId")},
    )
    kms.update(
        {
            "observed.row.001-001.value": KMS_KEY_ID,
            "desired.service.identity.lastAllocated": '{"KMS.Key":1,"KMS.Alias":2}',
            "desired.resource.002.resourceType": "KMS.Alias",
            "desired.resource.002.logicalId": "KMS_Alias_002",
            "desired.resource.002.anchor": "fixture-alias",
            "desired.resource.002.cfn-logicalId": "fixture-Alias",
            "desired.resource.002.parentProperty": "KMS.Alias.TargetKeyId",
            "desired.resource.002.parentReference": json.dumps(
                ReferenceFixture.ref("KMS_Key_001", "KeyId")
            ),
            "desired.row.002-001.property": "KMS.Alias.AliasName",
            "desired.row.002-001.value": "`alias/fixture`",
            "desired.row.002-001.comment": "fixture",
        }
    )
    with patch("subprocess.run", side_effect=AssertionError("offline generation")):
        return generated(
            prepare(
                root,
                {
                    "project": load_fixture("audit/base")[0]["project"],
                    "service": "glue",
                    "model": glue,
                    "models": {"dev/cde/kms": kms},
                },
            ),
            root,
        )


def glue_encryption_cli(cloudwatch, s3):
    return CLI(
        {
            ("glue", "get-security-configuration"): {
                "SecurityConfiguration": {
                    "Name": "fixture-encryption",
                    "EncryptionConfiguration": {
                        "CloudWatchEncryption": {"KmsKeyArn": cloudwatch},
                        "S3Encryption": [{"KmsKeyArn": arn} for arn in s3],
                    },
                },
            },
        }
    )


@pytest.mark.parametrize(
    "cloudwatch, s3, status, code",
    [
        pytest.param(KMS_KEY_ARN, S3_KEY_ARNS, "OK", 0, id="same-arns"),
        pytest.param(
            KMS_KEY_ARN.replace("ap-northeast-1", "ap-southeast-1"),
            [*S3_KEY_ARNS[:2], KMS_KEY_ARN.replace("123456789012", "999999999999")],
            "NG",
            1,
            id="different-region-or-account",
        ),
        pytest.param(
            KMS_ALIAS_ARN,
            [KMS_ALIAS_ARN, KMS_KEY_ARN, KMS_KEY_ARN],
            "NG",
            1,
            id="different-form-and-array-order",
        ),
        pytest.param(KMS_KEY_ID, ["alias/fixture"], "ERROR", 2, id="non-arns"),
        pytest.param(
            "arn:aws:kms:ap-northeast-1:123456789012:key/invalid",
            ["arn:aws:iam::123456789012:role/fixture"],
            "ERROR",
            2,
            id="malformed-arns",
        ),
    ],
)
def test_glue_kms_arn_comparison_and_log(
    tmp_path, capsys, cloudwatch, s3, status, code
):
    namespace = glue_encryption_audit(tmp_path, KMS_KEY_ARN)
    cli = glue_encryption_cli(cloudwatch, s3)
    script = tmp_path / "tests/dev/cde/glue.py"
    assert namespace["main"]([], cli_runner=cli, script_path=script) == code
    text = capsys.readouterr().out
    assert (tmp_path / "tests/results/dev/cde/glue.log").read_text(
        encoding="utf-8"
    ) == text
    for prop, design, aws in (
        ("CloudWatchEncryption.KmsKeyArn", KMS_KEY_ARN, cloudwatch),
        ("S3Encryptions[].KmsKeyArn", S3_KEY_ARNS, s3),
    ):
        assert (
            f"[{status}] Glue.SecurityConfiguration | fixture-encryption | "
            f"EncryptionConfiguration.{prop}\n"
            f"  Design: {json.dumps(design)}\n"
            f"  AWS:    {json.dumps(aws if code != 2 else None)}\n"
        ) in text
    if code == 2:
        assert (
            text.count("Reason: AWS response: expected a full KMS key or alias ARN")
            == 2
        )
    assert [api for api, _, _ in cli.calls] == [
        ("sts", "get-caller-identity"),
        ("glue", "get-security-configuration"),
    ]


@pytest.mark.parametrize(
    "design",
    [KMS_KEY_ID, ReferenceFixture.ref("KMS_Alias_999", "Arn")],
    ids=["key-id", "unresolved-reference"],
)
def test_glue_kms_unconfirmed_design_displays_only_aws_arn(tmp_path, capsys, design):
    namespace = glue_encryption_audit(tmp_path, design)
    script = tmp_path / "tests/dev/cde/glue.py"
    cli = glue_encryption_cli(KMS_KEY_ARN, S3_KEY_ARNS)
    assert namespace["main"]([], cli_runner=cli, script_path=script) == 2
    assert (
        "[ERROR] Glue.SecurityConfiguration | fixture-encryption | "
        "EncryptionConfiguration.CloudWatchEncryption.KmsKeyArn\n"
        f"  Design: null\n  AWS:    {json.dumps(KMS_KEY_ARN)}\n"
    ) in capsys.readouterr().out
    assert [api for api, _, _ in cli.calls] == [
        ("sts", "get-caller-identity"),
        ("glue", "get-security-configuration"),
    ]


if __name__ == "__main__":
    raise SystemExit(run(__file__))
