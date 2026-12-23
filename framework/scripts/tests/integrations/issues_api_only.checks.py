#!/usr/bin/env python3
"""Focused checks; test sources define the current verification responsibilities."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from issues.aggregate import aggregate
from issues.artifact import detail_payload
from support import issues_scan_fixtures as fixtures
from support.issues_api_only_fixtures import (
    Comparison,
    Counter,
    DesignSchemaCatalog,
    Path,
    cli_exit,
    iac_report,
    iac_summary,
    json,
    summary,
    sys,
    tempfile,
)
from support.it_case_receipt import it_case
from support.model_sources import allocate_fixture, write_model

if not __debug__:
    raise SystemExit("Focused checks require assertions; run without -O")


@it_case
def main_checks():
    with tempfile.TemporaryDirectory(prefix="issues-api-only-") as temporary:
        root = Path(temporary) / "project"
        fixtures.fixture(root, services=("s3",))
        baseline = Comparison(root, "dev", "123456789012", ["s3"]).run()
        assert baseline and any(item["category"] == "matched" for item in baseline), (
            baseline
        )
        assert all(item["category"] in {"matched", "excluded"} for item in baseline), (
            baseline
        )
        baseline_counts = Counter(item["category"] for item in baseline)
        catalog = DesignSchemaCatalog(root)
        # Load actual Model sources, preserve independent Model failures through Review and Save.
        services = ["cloudformation-stacks", "s3", "macie"]
        model = {
            "desired.service.macie.serviceId": "macie",
            "desired.service.macie.ownedCatalogResourceTypes": "Macie.ClassificationJob",
            "display.service.title": "# macie 詳細設計",
        }
        ids = ["001", "002"]
        for number in ids:
            model[f"desired.resource.{number}.resourceType"] = "Macie.ClassificationJob"
        model.update(
            {
                "desired.row.001-001.property": "Macie.ClassificationJob.scheduleFrequency",
                "desired.row.001-001.value": "`invalid`",
                "desired.row.001-001.comment": "fixture",
            }
        )
        fixtures.write(
            root / "docs/designs/dev/123456789012/macie.md", "# macie 詳細設計\n"
        )
        model.update(allocate_fixture(model, ids))
        write_model(root / "model/dev/123456789012/macie.properties", model)
        artifact = fixtures.scan(root, "dev", "123456789012", services, jobs=1)
        jobs = [
            item
            for item in detail_payload(artifact, "iac", record_category="excluded")[
                "items"
            ]
            if item["service"] == "macie"
        ]
        assert {item["resource"] for item in jobs} == set(ids), jobs
        assert all(
            item["issue_id"] is None
            and item["reason"] == "CloudFormation非対応のAPI専用Resource"
            for item in jobs
        )
        assert any(item.get("service") == "macie" for item in artifact["ordinary"]), [
            artifact[k]
            for k in ("ordinary", "judgments", "unverified", "processing_errors")
        ]
        with fixtures.task(root, services):
            paths, snapshot, _ = fixtures.save_scan(
                root, artifact, fixtures.review_for(artifact)
            )
        assert json.loads(snapshot.data)["overview"]["api_only_excluded"] == 2
        assert "API専用Resource（CloudFormation比較対象外） 2件" in paths[1].read_text(
            encoding="utf-8"
        )
        assert "scheduleFrequency" in paths[0].read_text(encoding="utf-8")
        for kind, schema in catalog.api_schemas.items():
            if kind == "Macie.ClassificationJob" or schema.get("cloudFormationType"):
                continue
            comparison = Comparison(root, "dev", "123456789012", ["s3"])
            comparison.resources["s3"]["002"] = {"resourceType": kind}
            records = comparison.run()
            api = next(item for item in records if item["resource"] == "002")
            assert api["category"] == "uncompared", api
            assert api["cause"] == {
                "kind": "cloudformation-unsupported",
                "resource_type": kind,
                "implementation_status": "unverified",
            }, api
            stats = iac_summary(records, "dev", "123456789012", ["s3"])
            assert stats["records"] == dict(
                difference=0,
                deferred=0,
                uncompared=1,
                error=0,
                matched=baseline_counts["matched"],
                excluded=baseline_counts["excluded"],
            ), stats
            assert stats["categories"]["CFn非対応・比較対象外"] == 1, stats
            assert (
                stats["categories"]["処理エラー"]
                == stats["categories"]["原因未確定"]
                == 0
            )
            assert stats["proven_causes"] == 1
            artifact = dict(
                version=6,
                ordinary=[],
                judgments=[],
                naming={"names": []},
                naming_context={},
                **aggregate(records, "dev", "123456789012", ["s3"]),
            )
            assert summary(artifact)["iac_status"] == "partial"
            for selected in (records, [api]):
                report = iac_report("dev", "123456789012", ["s3"], selected)
                assert "今回の判定: partial" in report
                assert (
                    "CFn非対応・比較対象外" in report
                    and "API側の実装状態は未確認" in report
                )
                assert "実装scope" not in report and "必要な操作" not in report
                assert "complete match" not in report and "## 処理エラー" not in report
            cli_exit(root, Path(temporary), artifact, 0)

        for resource in ({"resourceType": "Macie.Unknown"},):
            comparison = Comparison(root, "dev", "123456789012", ["s3"])
            comparison.resources["s3"]["002"] = resource
            records = comparison.run()
            failure = next(item for item in records if item["resource"] == "002")
            assert (
                failure["category"] == "error"
                and failure.get("cause", {}).get("kind") != "cloudformation-unsupported"
            ), failure
            assert (
                iac_summary(records, "dev", "123456789012", ["s3"])["categories"][
                    "処理エラー"
                ]
                == 1
            )
            artifact = dict(
                version=6,
                ordinary=[],
                judgments=[],
                naming={"names": []},
                naming_context={},
                **aggregate(records, "dev", "123456789012", ["s3"]),
            )
            assert summary(artifact)["iac_status"] == "error"
            cli_exit(root, Path(temporary), artifact, 2)

        template_path = root / "infra/cloudformation/templates/shared.yaml"
        original = template_path.read_text(encoding="utf-8")
        template = json.loads(original)
        template["Resources"]["Bucket"]["Properties"]["VersioningConfiguration"][
            "Status"
        ] = "Suspended"
        template_path.write_text(json.dumps(template), encoding="utf-8")
        records = Comparison(root, "dev", "123456789012", ["s3"]).run()
        assert sum(item["category"] == "difference" for item in records) == 1, records
        artifact = dict(
            version=6,
            ordinary=[],
            judgments=[],
            naming={"names": []},
            naming_context={},
            **aggregate(records, "dev", "123456789012", ["s3"]),
        )
        assert summary(artifact)["iac_status"] == "differences"
        cli_exit(root, Path(temporary), artifact, 0)
        template_path.write_text(original, encoding="utf-8")

        artifact = dict(
            version=6,
            ordinary=[],
            judgments=[],
            naming={"names": []},
            naming_context={},
            **aggregate(baseline, "dev", "123456789012", ["s3"]),
        )
        assert summary(artifact)["iac_status"] == "complete match"
        cli_exit(root, Path(temporary), artifact, 0)
    print(
        "API-only IaC classification: PASS (API/unknown/broken/CFn counts, CLI exits, implementation rejection)"
    )


if __name__ == "__main__":
    from support.model_sources import catalog_display

    with catalog_display():
        main_checks()
